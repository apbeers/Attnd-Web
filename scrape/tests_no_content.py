"""A source that gives no text (a site that blocks readers, needs a sign-in or is down) is an expected outcome, not an
error (Dec 2, 2026): the job ends with a message saying what to do, `task.ingest.no_content` (warning) is logged, the
task run is `skipped` and no error group opens. A watched refresh backs those pages off. Bugs in our code still open
an error group."""

from datetime import timedelta
from unittest.mock import patch

import httpx
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from diagnostics.models import ErrorGroup, LogRecord, TaskRun
from events.models import Event
from scrape import jobs, watch
from scrape.models import IngestJob, SourcePage
from scrape.service import NoContent, scrape_event

NOTHING = NoContent('No content could be retrieved from that URL.')


@override_settings(DIAGNOSTICS_CAPTURE='sync')
class NoContentJobTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Fest', event_code='EMPTY1', user=self.user,
                                          start_time=timezone.now() + timedelta(days=3),
                                          source_urls=['https://fest.example/'], refresh_schedule=Event.REFRESH_WATCH)

    def run_job(self, job, side_effect=NOTHING):
        with patch('scrape.jobs.scrape_event', side_effect=side_effect):
            jobs.run_job(job.pk)
        job.refresh_from_db()
        return job

    def assert_expected_outcome(self, job, kind):
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertTrue(job.result['no_content'])
        run = TaskRun.objects.get(name='ingest')
        self.assertEqual(run.outcome, 'skipped')
        self.assertIsNone(run.group_id)
        self.assertFalse(ErrorGroup.objects.exists())
        self.assertFalse(LogRecord.objects.filter(level__gte=5).exists())
        record = LogRecord.objects.get(name='task.ingest.no_content')
        self.assertEqual((record.level, record.fields['kind']), (4, kind))

    def test_scrape_event_says_no_content_when_the_site_gives_no_text(self):
        with patch('scrape.service.gather_sources', return_value=''), self.assertRaises(NoContent):
            scrape_event(urls=['https://fest.example/'])

    def test_an_import_from_a_site_that_gives_nothing_says_what_to_do(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, urls=['https://fest.example/'], created_by=self.user)
        job = self.run_job(job)
        self.assert_expected_outcome(job, 'create')
        self.assertIn('gave no text', job.error)
        self.assertIn('paste the event’s details as text', job.error)
        self.assertNotIn('from_prospect_fields', job.error)

    def test_a_prospect_import_names_the_prospect_fallback(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, urls=['https://fest.example/'], created_by=self.user,
                                       trigger=IngestJob.TRIGGER_PROSPECT, testing_only=True)
        job = self.run_job(job)
        self.assertIn('from_prospect_fields', job.error)

    def test_a_refresh_by_hand_changes_nothing_and_says_so(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event, created_by=self.user)
        job = self.run_job(job)
        self.assert_expected_outcome(job, 'refresh')
        self.assertIn('Nothing was changed', job.error)
        self.assertFalse(self.event.changesets.exists())

    def test_a_job_deleted_while_it_runs_ends_quietly(self):
        # A customer-journey cleanup deletes a run's event (and its jobs) while a job of it may still run.
        job = IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event, created_by=self.user)

        def deleted(*args, **kwargs):
            IngestJob.objects.filter(pk=job.pk).delete()
            raise jobs.Abandoned()
        with patch('scrape.jobs.scrape_event', side_effect=deleted):
            result = jobs.run_job(job.pk)
        self.assertEqual(result.pk, job.pk)
        self.assertFalse(IngestJob.objects.filter(pk=job.pk).exists())
        self.assertFalse(ErrorGroup.objects.exists())

    def test_fill_in_details_from_a_silent_site(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_DETAILS, event=self.event, created_by=self.user)
        with patch('scrape.service.gather_sources', return_value=''):
            jobs.run_job(job.pk)
        job.refresh_from_db()
        self.assert_expected_outcome(job, 'details')
        self.assertIn('source_text', job.error)

    def test_a_bug_in_our_code_is_still_an_error(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, urls=['https://fest.example/'], created_by=self.user)
        job = self.run_job(job, side_effect=KeyError('locations'))
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertNotIn('no_content', job.result or {})
        self.assertEqual(TaskRun.objects.get(name='ingest').outcome, 'failed')
        self.assertTrue(ErrorGroup.objects.exists())


class WatchBackoffTests(TestCase):
    """A watched page whose change can't be read backs off instead of queueing an AI update on every check."""

    def setUp(self):
        self.user = User.objects.create_user('w', 'w@example.com', 'pw')
        self.now = timezone.now()
        self.event = Event.objects.create(name='Fest', event_code='EMPTY2', user=self.user,
                                          start_time=self.now + timedelta(hours=2),
                                          source_urls=['https://fest.example/'], refresh_schedule=Event.REFRESH_WATCH)
        self.body = '<html><body><p>Main stage 7pm</p></body></html>'
        self.status = 200
        self.requests = 0

    def http(self):
        def handler(request):
            self.requests += 1
            if self.status != 200:
                return httpx.Response(self.status)
            return httpx.Response(200, text=self.body, headers={'content-type': 'text/html'})
        return httpx.Client(transport=httpx.MockTransport(handler))

    def check(self, minutes):
        with patch('scrape.jobs._start_background'):
            return watch.check_event(self.event, self.now + timedelta(minutes=minutes), client=self.http())

    def run_queued(self):
        job = IngestJob.objects.get(status=IngestJob.QUEUED)
        with patch('scrape.jobs.scrape_event', side_effect=NOTHING):
            jobs.run_job(job.pk)
        job.refresh_from_db()
        return job

    def test_backoff_grows_and_caps_at_a_day(self):
        page = SourcePage(failures=0)
        self.assertEqual(watch.backoff(page), timedelta(0))
        waits = []
        for n in (1, 2, 3, 4, 12):
            page.failures = n
            waits.append(watch.backoff(page))
        self.assertEqual(waits, [timedelta(minutes=30), timedelta(hours=1), timedelta(hours=2), timedelta(hours=4),
                                 timedelta(days=1)])

    def test_an_unreadable_change_backs_off_then_is_read(self):
        self.check(0)  # baseline
        self.body = self.body.replace('7pm', '8pm')
        self.assertTrue(self.check(10)['queued'])
        job = self.run_queued()
        self.assertIn('checks them again later', job.error)
        page = self.event.source_pages.get()
        self.assertEqual((page.failures, page.last_status), (1, watch.READ_FAILED))
        self.assertTrue(page.has_pending_change)  # still to read

        before = self.requests
        self.assertEqual(self.check(30)['checked'], 0)  # 20 minutes after: not due yet (30 min back-off)
        self.assertEqual(self.requests, before)
        result = self.check(45)  # due again: the change is still unread, one more AI update
        self.assertTrue(result['queued'])
        self.run_queued()
        page.refresh_from_db()
        self.assertEqual((page.failures, page.last_status), (2, watch.READ_FAILED))
        self.assertEqual(self.check(90)['checked'], 0)  # now an hour apart
        self.assertTrue(self.check(110)['queued'])

        job = IngestJob.objects.get(status=IngestJob.QUEUED)
        data = {'name': 'Fest', 'locations': [], 'schedule': [], 'notes': '', 'source_pages': []}
        with patch('scrape.jobs.scrape_event', return_value=data):
            jobs.run_job(job.pk)
        page.refresh_from_db()
        self.assertEqual(page.failures, 0)
        self.assertFalse(page.has_pending_change)
        self.assertEqual(self.check(120)['checked'], 1)  # back to every check

    def test_a_page_that_keeps_refusing_is_checked_less_often(self):
        self.check(0)
        self.status = 403
        self.assertEqual(self.check(10)['checked'], 1)
        self.assertEqual(self.check(20)['checked'], 0)
        self.assertEqual(self.check(40)['checked'], 1)
        self.assertEqual(self.event.source_pages.get().failures, 2)
        self.status = 200
        self.assertEqual(self.check(70)['checked'], 0)
        self.assertEqual(self.check(100)['changed'], [])  # unchanged: a success again
        self.assertEqual(self.event.source_pages.get().failures, 0)
