"""Platform → Jobs: the job-run wrapper (background/runs.py through diagnostics.log.task_run), the page, Stop / Retry,
totals, the scheduler's jobs step (lost, stuck, failing, forecast), retention and the MCP `jobs` tool."""
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Group, Permission, User
from django.test import TestCase
from django.utils import timezone

from background.models import JobRun, QueuedTask
from console.testing import TwoFactorClient
from diagnostics import log
from platform_admin import jobs


def _run(name='ingest', status=JobRun.OK, ago=timedelta(minutes=5), **extra):
    started = timezone.now() - ago
    return JobRun.objects.create(name=name, status=status, started_at=started,
                                 finished_at=None if status == JobRun.RUNNING else started + timedelta(seconds=3),
                                 ms=None if status == JobRun.RUNNING else 3000, **extra)


class RecorderTests(TestCase):
    def test_success_is_recorded_at_start_and_end_with_its_duration(self):
        with log.task_run('scheduler:covers', trigger='scheduler') as task:
            run = JobRun.objects.get()
            self.assertEqual((run.status, run.trigger, run.finished_at), (JobRun.RUNNING, 'scheduler', None))
            time.sleep(0.02)
            task.detail = '3 covers'
        run.refresh_from_db()
        self.assertEqual((run.name, run.status, run.detail), ('scheduler:covers', JobRun.OK, '3 covers'))
        self.assertGreaterEqual(run.ms, 20)
        self.assertIsNotNone(run.finished_at)
        self.assertIsNotNone(run.cpu_ms)
        self.assertIsNotNone(run.peak_rss_kb)

    def test_failure_and_skip(self):
        with log.task_run('scheduler:watch', reraise=False):
            raise ValueError('the website was down')
        failed = JobRun.objects.get()
        self.assertEqual(failed.status, JobRun.FAILED)
        self.assertIn('ValueError: the website was down', failed.detail)
        self.assertEqual(len(failed.fingerprint), 40)
        with self.assertRaises(RuntimeError):
            with log.task_run('ingest', 'ingest:x'):
                raise RuntimeError('boom')
        self.assertEqual(JobRun.objects.get(key='ingest:x').status, JobRun.FAILED)
        with log.task_run('studio:run', 'studio:9') as task:
            task.skip('not queued')
        self.assertEqual(JobRun.objects.get(key='studio:9').status, JobRun.SKIPPED)

    def test_a_recording_failure_never_breaks_the_job(self):
        with mock.patch('background.models.JobRun.objects.create', side_effect=RuntimeError('db')), \
                mock.patch('diagnostics.log.warning') as warn:
            with log.task_run('scheduler:demo') as task:
                task.detail = 'ran'
        self.assertFalse(JobRun.objects.exists())
        self.assertEqual(warn.call_args[0][0], 'task.job.record_failed')

    def test_push_sends_are_not_recorded(self):
        with log.task_run('push:content'):
            pass
        self.assertFalse(JobRun.objects.exists())

    def test_ai_cost_and_history_land_on_the_job(self):
        from console import history
        from credit import ledger
        from credit.models import AiSpend
        from events.models import Event, Location
        owner = User.objects.create_user('jo', 'jo@example.com', 'pw')
        event = Event.objects.create(name='Fair', event_code='JOBS1', user=owner, start_time=timezone.now())
        place = Location.objects.create(event=event, name='Main stage')
        with log.task_run('scheduler:outer'):
            with log.task_run('ingest', 'ingest:abc', event_id=event.pk, user_id=owner.pk):
                ledger.record(cost=Decimal('0.25'), model='claude-haiku-5-5', input_tokens=100, output_tokens=20)
                history.record(owner, [{'model': 'events.location', 'pk': place.pk, 'op': 'update',
                                        'event': event.pk, 'fields': ['name'],
                                        'before': {'fields': {'name': 'Stage'}}, 'after': {'name': 'Main stage'}}])
        inner, outer = JobRun.objects.get(key='ingest:abc'), JobRun.objects.get(name='scheduler:outer')
        self.assertEqual((inner.ai_cost_usd, inner.ai_calls, inner.input_tokens, inner.output_tokens),
                         (Decimal('0.25'), 1, 100, 20))
        self.assertEqual(outer.ai_cost_usd, Decimal('0.25'))  # an outer job counts what ran inside it
        self.assertEqual(AiSpend.objects.get().job_run, inner.pk)
        self.assertEqual((len(inner.changes), len(outer.changes)), (1, 1))
        self.assertEqual((inner.event_id, inner.user_id), (event.pk, owner.pk))


class PageTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('jobs-admin', 'ja@example.com', 'pw')
        self.client = TwoFactorClient()
        self.client.force_login(self.admin)

    def _client_for(self, user):
        client = TwoFactorClient()
        client.force_login(user)
        return client

    def test_superusers_only(self):
        run = _run(status=JobRun.FAILED, key='task:x')
        staff = User.objects.create_user('jobs-staff', 'js@example.com', 'pw', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_platformsettings'))
        platform_admin = User.objects.create_user('jobs-pa', 'jp@example.com', 'pw', is_staff=True)
        from attnd.permissions import PLATFORM_ADMIN_GROUP, sync_roles
        sync_roles()
        platform_admin.groups.add(Group.objects.get(name=PLATFORM_ADMIN_GROUP))
        organizer = User.objects.create_user('jobs-org', 'jo2@example.com', 'pw')
        for user in (staff, platform_admin, organizer):
            client = self._client_for(user)
            for url in ('/console/platform/jobs/', f'/console/platform/jobs/{run.pk}/'):
                self.assertIn(client.get(url, secure=True).status_code, (302, 403, 404), (user, url))
            for url in (f'/console/platform/jobs/{run.pk}/stop/', f'/console/platform/jobs/{run.pk}/retry/'):
                self.assertIn(client.post(url, secure=True).status_code, (302, 403, 404), (user, url))
        self.assertEqual(QueuedTask.objects.count(), 0)
        self.assertNotIn('Jobs', self._client_for(staff).get('/console/platform/', secure=True,
                                                               follow=True).content.decode())

    def test_list_and_detail(self):
        from events.models import Event
        owner = User.objects.create_user('jobs-owner', 'owner@example.com', 'pw')
        event = Event.objects.create(name='River Fair', event_code='RIVER', user=owner, start_time=timezone.now())
        done = _run(event_id=event.pk, user_id=owner.pk, detail='create · console', ai_cost_usd=Decimal('0.0123'),
                    ai_calls=2, input_tokens=900, output_tokens=100, peak_rss_kb=204800, rss_growth_kb=2048)
        _run(name='studio:run', status=JobRun.RUNNING, ago=timedelta(minutes=50), key='studio:999')
        _run(name='scheduler:watch')  # ok scheduler steps are hidden unless asked
        r = self.client.get('/console/platform/jobs/', secure=True)
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        for text in ('Running now', 'Stuck', 'River Fair (RIVER)', 'owner@example.com', '200 MB', '$0.0123',
                     'Totals per kind', 'AI import / update', 'Scheduler', 'Database connections', 'max_connections'):
            self.assertIn(text, body)
        self.assertNotIn('Scheduler · watch</a><br>', body)
        self.assertIn('Scheduler · watch', self.client.get('/console/platform/jobs/?scheduler=1',
                                                            secure=True).content.decode())
        detail = self.client.get(f'/console/platform/jobs/{done.pk}/', secure=True)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Timeline')
        self.assertContains(detail, '900 in / 100 out')
        self.assertContains(self.client.get('/console/platform/', secure=True, follow=True), 'platform/jobs/')

    def test_stop_and_retry_always_ask(self):
        from agent.registry import registry
        writes = registry()['writes']
        self.assertTrue(writes['stop_job'].confirm)
        self.assertTrue(writes['retry_job'].confirm)
        failed_task = QueuedTask.objects.create(id=uuid.uuid4().hex, task_path='events.tasks.find_place_image',
                                                args=[1], status='FAILED')
        run = _run(name='task:find_place_image', status=JobRun.FAILED, key=f'task:{failed_task.pk}')
        page = self.client.get(f'/console/platform/jobs/{run.pk}/', secure=True).content.decode()
        self.assertIn(f'action="/console/platform/jobs/{run.pk}/retry/"', page)
        self.assertIn('data-confirm="Run this Task', page)
        r = self.client.post(f'/console/platform/jobs/{run.pk}/retry/', secure=True)
        self.assertEqual(r.status_code, 302)
        again = QueuedTask.objects.exclude(pk=failed_task.pk).get()
        self.assertEqual((again.task_path, again.args, again.status), ('events.tasks.find_place_image', [1], 'READY'))

    def test_stop_a_running_import(self):
        from scrape.models import IngestJob
        job = IngestJob.objects.create(kind='create', status=IngestJob.RUNNING, urls=['https://example.com'],
                                       started_at=timezone.now())
        run = _run(status=JobRun.RUNNING, key=f'ingest:{job.pk}')
        self.assertContains(self.client.get(f'/console/platform/jobs/{run.pk}/', secure=True),
                            f'action="/console/platform/jobs/{run.pk}/stop/"')
        self.client.post(f'/console/platform/jobs/{run.pk}/stop/', secure=True)
        job.refresh_from_db()
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertIn('Stopped by', job.error)
        # a finished job can't be stopped
        done = _run(status=JobRun.OK, key=f'ingest:{job.pk}')
        self.client.post(f'/console/platform/jobs/{done.pk}/stop/', secure=True)
        self.assertFalse(jobs.can_stop(done, *jobs.source(done)))


class TotalsAndWatchTests(TestCase):
    def test_totals_per_kind(self):
        for _ in range(3):
            _run(ai_cost_usd=Decimal('0.10'))
        _run(status=JobRun.FAILED)
        _run(ago=timedelta(days=3))
        _run(name='scheduler:watch', ago=timedelta(days=10))  # outside both windows
        day, week = jobs.totals()
        self.assertEqual((day['runs'], day['failed'], day['failure_rate'], day['cost']), (4, 1, 25.0, Decimal('0.3')))
        self.assertEqual(day['ms'], 4 * 3000)
        self.assertEqual(day['rows'][0]['kind'], 'AI import / update')
        self.assertEqual((week['runs'], week['failed']), (5, 1))

    def test_scheduler_health(self):
        _run(name='scheduler:watch', ago=timedelta(minutes=4))
        _run(name='scheduler:covers', ago=timedelta(minutes=40))
        health = jobs.scheduler_health()
        self.assertEqual(health['overdue'], ['covers'])
        self.assertFalse(health['scheduler_overdue'])

    def test_lost_stuck_and_failing(self):
        from scrape.models import IngestJob
        job = IngestJob.objects.create(kind='refresh', status=IngestJob.FAILED)
        lost = _run(status=JobRun.RUNNING, key=f'ingest:{job.pk}')
        stuck = _run(name='scheduler:watch', status=JobRun.RUNNING, ago=timedelta(minutes=20))
        for minutes in (30, 20, 10):
            _run(name='task:find_place_image', status=JobRun.FAILED, ago=timedelta(minutes=minutes), detail='boom')
        with mock.patch('platform_admin.jobs.log') as L:
            result = jobs.watch()
            self.assertEqual((result['lost'], result['stuck'], result['failing']), (1, 1, 1))
            events = [c.args[0] for c in L.error.call_args_list]
            self.assertEqual(events, ['task.job.stuck', 'task.job.failing'])
            self.assertEqual(L.warning.call_args_list[0].args[0], 'task.job.lost')
            again = jobs.watch()  # alerts go out once
            self.assertEqual(again, {})
        lost.refresh_from_db()
        stuck.refresh_from_db()
        self.assertEqual(lost.status, JobRun.LOST)
        self.assertIsNotNone(stuck.alerted_at)

    def test_cost_forecast(self):
        from credit.models import AiLimits, AiSpend
        limits = AiLimits.objects.filter(pk=1).first() or AiLimits(pk=1)
        limits.platform_alert_usd = Decimal('100')
        limits.save()
        now = timezone.now().replace(day=10, hour=12)
        AiSpend.objects.create(feature='import', cost_usd=Decimal('60'), created_at=now - timedelta(days=1))
        c = jobs.cost(now)
        self.assertEqual(c['spent'], Decimal('60'))
        self.assertTrue(c['warning'])
        self.assertFalse(c['passed'])
        self.assertGreater(c['projected'], Decimal('100'))
        with mock.patch('platform_admin.jobs.log') as L:
            self.assertTrue(jobs._forecast(now))
            self.assertFalse(jobs._forecast(now))  # once a month
            self.assertEqual(L.warning.call_count, 1)

    def test_retention(self):
        from diagnostics.purge import purge
        old = _run(ago=timedelta(days=91))
        keep = _run(ago=timedelta(days=89))
        self.assertEqual(purge()['job_runs'], 1)
        self.assertFalse(JobRun.objects.filter(pk=old.pk).exists())
        self.assertTrue(JobRun.objects.filter(pk=keep.pk).exists())


class McpToolTests(TestCase):
    def test_jobs_tool_superusers_only(self):
        from agent import registry
        admin = User.objects.create_superuser('jobs-mcp', 'jm@example.com', 'pw')
        staff = User.objects.create_user('jobs-mcp-staff', 'jms@example.com', 'pw', is_staff=True)
        organizer = User.objects.create_user('jobs-mcp-org', 'jmo@example.com', 'pw')
        self.assertIn('jobs', [d['name'] for d in registry.function_definitions(admin)])
        for user in (staff, organizer):
            self.assertNotIn('jobs', [d['name'] for d in registry.function_definitions(user)])
            self.assertEqual(registry.call_function(user, 'jobs', {}), {'error': 'Not available to you.'})
        run = _run(status=JobRun.FAILED, detail='boom', ai_cost_usd=Decimal('0.5'))
        out = registry.call_function(admin, 'jobs', {})
        self.assertEqual(out['recent'][0]['id'], run.pk)
        self.assertEqual(out['totals'][0]['failed'], 1)
        self.assertIn('db_connections', out)
        one = registry.call_function(admin, 'jobs', {'job_id': run.pk})
        self.assertEqual(one['job']['status'], 'failed')
        self.assertEqual(one['timeline'][0]['text'], 'Started')
        self.assertEqual(registry.call_function(admin, 'jobs', {'job_id': 0}), {'error': 'No such job.'})


class ComponentTests(TestCase):
    """Jobs as components (capabilities phase 6): jobs_overview, job_row and job_detail draw on the pages and as
    chat / MCP cards, superusers only; job_detail offers Stop / Retry when they apply."""

    def setUp(self):
        self.admin = User.objects.create_superuser('jobs-admin', 'ja@example.com', 'pw')

    def test_cards(self):
        from django.http import Http404
        from django.test import RequestFactory

        from console import components as C
        failed_task = QueuedTask.objects.create(id=uuid.uuid4().hex, task_path='events.tasks.find_place_image',
                                                args=[1], status='FAILED')
        failed = _run(name='task:find_place_image', status=JobRun.FAILED, key=f'task:{failed_task.pk}')
        _run(name='studio:run', status=JobRun.RUNNING, ago=timedelta(minutes=50), key='studio:999')
        request = RequestFactory().get('/')
        request.user = self.admin
        for name, ids in (('jobs_overview', {}), ('job_row', {'job_id': failed.pk}),
                          ('job_detail', {'job_id': failed.pk})):
            data = C.load(self.admin, name, ids)
            for surface in ('page', 'chat'):
                self.assertTrue(C.render(name, data, request, surface=surface).strip())
        detail = C.load(self.admin, 'job_detail', {'job_id': failed.pk})
        self.assertEqual([a['name'] for a in detail['actions']], ['retry_job'])
        self.assertEqual(detail['actions'][0]['url'], f'/console/platform/jobs/{failed.pk}/retry/')
        self.assertTrue(detail['actions'][0]['confirm'])
        self.assertEqual(len(C.instances(self.admin, 'job_row', [{}], limit=10)), 2)
        self.assertEqual(C.load(self.admin, 'jobs_overview', {})['running'][0]['kind'], jobs.kind_label('studio:run'))
        staff = User.objects.create_user('jobs-staff', 'js@example.com', 'pw', is_staff=True)
        for name, ids in (('jobs_overview', {}), ('job_detail', {'job_id': failed.pk})):
            with self.assertRaises(Http404):
                C.load(staff, name, ids)
