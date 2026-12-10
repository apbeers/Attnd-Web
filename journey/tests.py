"""The customer journey's server side (docs/system/journey.md): off without the key, the key, runs and marks, the
test site, robots.txt, what a run owns and its cleanup (only its own rows), the CI staff account."""
import json
import os
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from journey import runs, site
from journey.models import JourneyMark, JourneyRun

KEY = 'k' * 40
ON = {'JOURNEY_CI_KEY': KEY, 'SITE_URL': 'https://dev.attnd.app'}


def auth(key=KEY):
    return {'HTTP_AUTHORIZATION': f'Bearer {key}'}


def make_event(user, code, **kw):
    from events.models import Event
    return Event.objects.create(name=kw.pop('name', 'Lantern Nights'), event_code=code, user=user,
                                start_time=timezone.now(), timezone='America/Chicago', **kw)


class OffTests(TestCase):
    def test_every_url_is_404_without_the_key(self):
        run = JourneyRun.objects.create()
        for url in ('/journey/api/runs/', f'/journey/api/runs/{run.token}/', f'/journey/site/{run.token}/',
                    f'/journey/site/{run.token}/workshop-schedule.pdf'):
            self.assertEqual(self.client.get(url, **auth()).status_code, 404, url)
        self.assertEqual(self.client.post('/journey/api/runs/', '{}', content_type='application/json',
                                          **auth()).status_code, 404)

    @override_settings(JOURNEY_CI_KEY=KEY, SITE_URL='https://attnd.app')
    def test_production_stays_off_even_with_a_key(self):
        self.assertFalse(runs.enabled())
        self.assertEqual(self.client.post('/journey/api/runs/', '{}', content_type='application/json',
                                          **auth()).status_code, 404)

    @override_settings(SITE_URL='https://dev.attnd.app')
    def test_robots_is_unchanged_without_the_key(self):
        self.assertEqual(self.client.get('/robots.txt').content.decode(), 'User-agent: *\nDisallow: /\n')


@override_settings(**ON)
class ApiTests(TestCase):
    def post(self, url, body=None, key=KEY):
        return self.client.post(url, json.dumps(body or {}), content_type='application/json', **auth(key))

    def test_wrong_or_missing_key_is_401(self):
        self.assertEqual(self.post('/journey/api/runs/', key='nope').status_code, 401)
        self.assertEqual(self.client.post('/journey/api/runs/').status_code, 401)

    def test_create_mark_and_poll(self):
        resp = self.post('/journey/api/runs/', {'refs': {'web': 'develop', 'evil': 'x'}, 'options': {'skip_ai': 1},
                                                'ci_url': 'https://github.com/apbeers/Attnd-Web/actions/runs/1'})
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        token = data['run']
        self.assertEqual(data['refs'], {'web': 'develop'})
        self.assertEqual(data['options'], {'skip_ai': True})
        self.assertEqual(data['emails']['org'], f'journey-{token}-org@example.com')
        self.assertTrue(data['site_url'].endswith(f'/journey/site/{token}/'))
        self.assertIn(data['stripe_mode'], ('none', 'test', 'live', 'unknown'))
        self.assertIn('searches_left', data['places'])
        run = JourneyRun.objects.get(token=token)
        from background.models import JobRun
        self.assertEqual(JobRun.objects.get(pk=run.job_run_id).name, 'journey')

        url = f'/journey/api/runs/{token}/marks/'
        self.assertEqual(self.post(url, {'participant': 'web', 'step': 'published', 'status': 'reached'}).status_code,
                         200)
        self.assertEqual(self.post(url, {'participant': 'web', 'step': 'published', 'status': 'done',
                                         'detail': {'ms': 5}}).status_code, 200)
        self.assertEqual(self.post(url, {'participant': 'ios', 'step': 'joined', 'status': 'done'}).status_code, 200)
        self.assertEqual(self.post(url, {'participant': 'watch', 'step': 'x', 'status': 'done'}).status_code, 400)
        self.assertEqual(self.post(url, {'participant': 'web', 'step': 'x', 'status': 'maybe'}).status_code, 400)
        self.assertEqual(JourneyMark.objects.filter(run=run).count(), 2)  # one row per (participant, step)
        marks = self.client.get(url, **auth()).json()['marks']
        self.assertEqual([(m['participant'], m['step'], m['status']) for m in marks],
                         [('web', 'published', 'done'), ('ios', 'joined', 'done')])
        since = marks[0]['seq']
        self.assertEqual(len(self.client.get(f'{url}?since={since}', **auth()).json()['marks']), 1)

        resp = self.post(f'/journey/api/runs/{token}/finish/', {'status': 'passed',
                                                                'summary': {'totals': {'passed': 3}}})
        self.assertEqual(resp.json()['status'], 'passed')
        job = JobRun.objects.get(pk=run.job_run_id)
        self.assertEqual(job.status, JobRun.OK)
        self.assertIn('artifacts: https://github.com/', job.detail)

    def test_the_key_header_works_beside_authorization(self):
        resp = self.client.post('/journey/api/runs/', '{}', content_type='application/json',
                                HTTP_X_JOURNEY_KEY=KEY, HTTP_AUTHORIZATION='Bearer some-other-api-key')
        self.assertEqual(resp.status_code, 201)
        resp = self.client.post('/journey/api/runs/', '{}', content_type='application/json', HTTP_X_JOURNEY_KEY='nope')
        self.assertEqual(resp.status_code, 401)

    def test_unknown_run_is_404(self):
        self.assertEqual(self.client.get('/journey/api/runs/nope/', **auth()).status_code, 404)

    def test_closed_run_takes_no_marks(self):
        run = JourneyRun.objects.create(started_at=timezone.now() - timedelta(hours=runs.RUN_HOURS + 1))
        resp = self.post(f'/journey/api/runs/{run.token}/marks/', {'participant': 'web', 'step': 'a',
                                                                   'status': 'done'})
        self.assertEqual(resp.status_code, 409)

    def test_only_the_runs_own_event_is_accepted(self):
        run = JourneyRun.objects.create()
        mine = User.objects.create_user('a', email=runs.email_for(run, 'org'), password='x' * 20)
        other = User.objects.create_user('b', email='someone@example.com', password='x' * 20)
        make_event(mine, 'JRNYOWN1')
        make_event(other, 'NOTMINE1')
        self.assertEqual(self.post(f'/journey/api/runs/{run.token}/event/', {'code': 'NOTMINE1'}).status_code, 404)
        data = self.post(f'/journey/api/runs/{run.token}/event/', {'code': 'jrnyown1'}).json()
        self.assertEqual(data['event']['code'], 'JRNYOWN1')
        links = data['event']['links']
        self.assertEqual(links['scheme'], 'attnd://join/JRNYOWN1')
        self.assertIn('/join/JRNYOWN1/', links['universal'])
        self.assertIn('?preview=', links['preview'])
        self.assertEqual(self.client.get(f'/journey/api/runs/{run.token}/qr.png', **auth())['Content-Type'],
                         'image/png')

    def test_price_sets_the_runs_own_event_price(self):
        from decimal import Decimal

        from platform_admin import billing, plans
        run = JourneyRun.objects.create()
        mine = User.objects.create_user('a', email=runs.email_for(run, 'org'), password='x' * 20)
        other = User.objects.create_user('b', email='someone@example.com', password='x' * 20)
        event = make_event(mine, 'JRNYPRC1')
        make_event(other, 'NOTMINE2')
        url = f'/journey/api/runs/{run.token}/price/'
        self.assertEqual(self.post(url, {'code': 'NOTMINE2', 'plan': 'standard', 'price': '0.50'}).status_code, 404)
        self.assertEqual(self.post(url, {'id': event.pk, 'plan': 'standard', 'price': '0.49'}).status_code, 400)
        self.assertEqual(self.post(url, {'id': event.pk, 'plan': 'gold', 'price': '1'}).status_code, 400)
        old = billing.issue(event, 'standard')
        data = self.post(url, {'id': event.pk, 'plan': 'standard', 'price': '0.50'}).json()
        self.assertEqual((data['price'], data['voided']), ('0.50', [old.number]))
        self.assertEqual(plans.prices(type(event).objects.get(pk=event.pk))['standard'], Decimal('0.50'))
        invoices = self.client.get(f'/journey/api/runs/{run.token}/inspect/', **auth()).json()['events'][0]['invoices']
        self.assertEqual((invoices[0]['amount'], invoices[0]['status']), ('299.00', 'void'))

    def test_health_reports_new_error_groups_and_failed_jobs(self):
        from background.models import JobRun
        from diagnostics.models import ErrorGroup
        run = JourneyRun.objects.create()
        now = timezone.now()
        ErrorGroup.objects.create(fingerprint='f' * 40, source='server', event='server.exception', title='Boom',
                                  first_seen=now, last_seen=now, count=1)
        ErrorGroup.objects.create(fingerprint='e' * 40, source='server', event='server.exception', title='Old',
                                  first_seen=now - timedelta(days=2), last_seen=now - timedelta(days=1), count=1)
        JobRun.objects.create(name='ingest', status=JobRun.FAILED, started_at=now)
        from credit.models import AiSpend
        org = User.objects.create_user('org', email=runs.email_for(run, 'org'), password='x' * 20)
        AiSpend.objects.create(user=org, feature='import', cost_usd='0.125')
        AiSpend.objects.create(event=make_event(org, 'JRNYAICO'), feature='place_images', cost_usd='0.02')
        AiSpend.objects.create(feature='import', cost_usd='9')  # someone else's
        data = self.client.get(f'/journey/api/runs/{run.token}/health/', **auth()).json()
        self.assertEqual(data['ai'], {'usd': 0.145, 'calls': 2, 'by_feature': {'import': 0.125, 'place_images': 0.02}})
        self.assertEqual([g['title'] for g in data['new_error_groups']], ['Boom'])
        self.assertEqual(data['recurring_error_groups'], [])
        self.assertEqual([j['name'] for j in data['failed_jobs']], ['ingest'])
        self.assertIn('enough', data['places'])

    def test_cleanup_deletes_again_when_a_late_row_blocks_the_commit(self):
        from django.db import IntegrityError

        from events.models import Event
        run = JourneyRun.objects.create()
        org = User.objects.create_user('late', email=runs.email_for(run, 'org'), password='x' * 20)
        make_event(org, 'JRNYLATE')
        real, calls = Event.delete, []

        def flaky(self, *args, **kwargs):
            calls.append(1)
            if len(calls) == 1:  # the first try's commit: an AI spend row arrived meanwhile
                raise IntegrityError('credit_aispend_event_id fk')
            return real(self, *args, **kwargs)
        with mock.patch.object(Event, 'delete', flaky), mock.patch.object(runs.time, 'sleep'):
            report = runs.cleanup(run)
        self.assertEqual(len(calls), 2)
        self.assertEqual((report['events'], report['accounts']), (1, 1))
        self.assertFalse(User.objects.filter(pk=org.pk).exists())

    def test_health_ignores_the_watchdog_on_the_journey_job(self):
        # An earlier run failed: the job watchdog's "Customer journey failed 3 times" during this run is not this run's.
        from diagnostics.models import ErrorGroup, LogRecord
        run = JourneyRun.objects.create()
        now = timezone.now()
        for fp, domain in (('a', 'journey'), ('b', 'ingest')):
            g = ErrorGroup.objects.create(fingerprint=fp * 40, source='server', event='task.job.failing',
                                          error_type='JobFailing', title=f'JobFailing: {domain}', first_seen=now,
                                          last_seen=now, count=1)
            r = LogRecord.objects.create(received_at=now, ts=now, level=4, cat='task', name='task.job.failing',
                                         error={'type': 'JobFailing', 'domain': domain}, group=g)
            ErrorGroup.objects.filter(pk=g.pk).update(last_record=r.pk)
        data = self.client.get(f'/journey/api/runs/{run.token}/health/', **auth()).json()
        self.assertEqual([g['title'] for g in data['new_error_groups']], ['JobFailing: ingest'])
        self.assertEqual([g['title'] for g in data['ignored']], ['JobFailing: journey'])


@override_settings(**ON)
class AttendedTests(TestCase):
    """Attended runs (docs/system/journey.md → Attended runs): the owner's own phone joins with ?journey=<attend
    token> and posts `device.…` marks with that token alone; the run's devices in inspect (live pushes)."""
    def test_attend_token_page_qr_and_device_marks(self):
        run = runs.create(options={'attended': True, 'skip_ai': True})
        self.assertEqual(run.options, {'attended': True, 'skip_ai': True})
        mine = User.objects.create_user('a', email=runs.email_for(run, 'org'), password='x' * 20)
        make_event(mine, 'JRNYATT1')
        run.event_code = 'JRNYATT1'
        run.save()
        data = self.client.get(f'/journey/api/runs/{run.token}/', **auth()).json()
        token = runs.attend_token(run)
        self.assertTrue(data['attend']['join'].endswith(f'/join/JRNYATT1/?journey={token}'))
        self.assertEqual(self.client.get(f'/journey/attend/{token}/').status_code, 200)
        self.assertEqual(self.client.get(f'/journey/attend/{token}/qr.png')['Content-Type'], 'image/png')
        url = f'/journey/api/attend/{token}/marks/'
        post = lambda body: self.client.post(url, json.dumps(body), content_type='application/json')  # noqa: E731
        self.assertEqual(post({'step': 'device.joined', 'status': 'done', 'detail': {'platform': 'ios',
                                                                                    'nested': {'x': 1}}}).status_code, 200)
        self.assertEqual(post({'step': 'console.theme', 'status': 'done'}).status_code, 400)  # device.… only
        mark = JourneyMark.objects.get(run=run, participant='device')
        self.assertEqual((mark.step, mark.detail), ('device.joined', {'platform': 'ios'}))
        # Wrong token, an unattended run, a closed run: 404.
        self.assertEqual(self.client.post('/journey/api/attend/' + '0' * 24 + '/marks/', '{}',
                                          content_type='application/json').status_code, 404)
        plain = runs.create()
        self.assertEqual(self.client.get(f'/journey/attend/{runs.attend_token(plain)}/').status_code, 404)
        self.assertNotIn('attend', self.client.get(f'/journey/api/runs/{plain.token}/', **auth()).json())
        runs.finish(run, 'passed')
        self.assertEqual(post({'step': 'device.push', 'status': 'done'}).status_code, 404)

    def test_inspect_lists_the_runs_devices_without_tokens(self):
        from events.models import Device
        run = runs.create()
        Device.objects.create(id=f'{runs.device_prefix(run)}android', platform='android', push_token='secret-tok')
        Device.objects.create(id='ci-journey-otherrun-android', platform='android', push_token='x')
        devices = self.client.get(f'/journey/api/runs/{run.token}/inspect/', **auth()).json()['devices']
        self.assertEqual(devices, [{'device': 'android', 'platform': 'android', 'push_token': True,
                                    'live_activity_token': False, 'subscribed': True, 'app_clip': False,
                                    'event': None}])


@override_settings(**ON)
class SiteTests(TestCase):
    def test_pages_files_and_noindex(self):
        run = JourneyRun.objects.create()
        base = f'/journey/site/{run.token}/'
        home = self.client.get(base)
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, site.NAME)
        self.assertEqual(home['X-Robots-Tag'], 'noindex, nofollow')
        self.assertContains(home, 'workshop-schedule.pdf')
        schedule = self.client.get(base + 'schedule/').content.decode()
        self.assertIn('Midnight lantern release', schedule)
        self.assertIn('Main Stage', schedule)
        self.assertContains(self.client.get(base + 'map/'), '525 Commerce St')
        self.assertContains(self.client.get(base + 'faq/'), 'Leashed dogs')
        pdf = self.client.get(base + 'workshop-schedule.pdf')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF-1.4') and b'Bamboo frame lanterns' in pdf.content)
        png = self.client.get(base + 'festival-map.png')
        self.assertEqual(png.content[:4], b'\x89PNG')

    def test_closed_or_cleaned_runs_have_no_site(self):
        old = JourneyRun.objects.create(started_at=timezone.now() - timedelta(hours=runs.RUN_HOURS + 1))
        cleaned = JourneyRun.objects.create(cleaned_at=timezone.now())
        self.assertEqual(self.client.get(f'/journey/site/{old.token}/').status_code, 404)
        self.assertEqual(self.client.get(f'/journey/site/{cleaned.token}/').status_code, 404)

    def test_robots_lets_attndbot_read_only_the_test_site(self):
        from urllib.robotparser import RobotFileParser
        parser = RobotFileParser()
        parser.parse(self.client.get('/robots.txt').content.decode().splitlines())
        self.assertTrue(parser.can_fetch('AttndBot', 'https://dev.attnd.app/journey/site/abc/schedule/'))
        self.assertFalse(parser.can_fetch('AttndBot', 'https://dev.attnd.app/'))
        self.assertFalse(parser.can_fetch('Googlebot', 'https://dev.attnd.app/journey/site/abc/'))

    def test_dates_are_today_and_the_event_is_open_while_the_run_works(self):
        early = datetime(2026, 12, 8, 6, 20, tzinfo=site.TZ)
        data = site.festival(early)
        self.assertEqual(data['days'][0]['date'].isoformat(), '2026-12-08')
        self.assertLessEqual(data['days'][0]['opens'], early)
        late = site.festival(datetime(2026, 12, 8, 15, 0, tzinfo=site.TZ))
        self.assertEqual(late['days'][0]['opens'].hour, 10)
        self.assertEqual(late['days'][1]['date'].isoformat(), '2026-12-09')
        times = [i['time'] for i in late['days'][0]['items']]
        self.assertIn('12:00 AM (after midnight)', times)


@override_settings(**ON)
class CleanupTests(TestCase):
    def test_cleanup_deletes_only_what_the_run_made(self):
        from events.models import Device, Event
        from prospects.models import Prospect
        run = JourneyRun.objects.create()
        other_run = JourneyRun.objects.create()
        org = User.objects.create_user('org', email=runs.email_for(run, 'org'), password='x' * 20)
        claimer = User.objects.create_user('cl', email=runs.email_for(run, 'claimer'), password='x' * 20)
        stranger = User.objects.create_user('st', email='real@example.org', password='x' * 20)
        twin = User.objects.create_user('tw', email=runs.email_for(other_run, 'org'), password='x' * 20)
        mine = make_event(org, 'JRNYMINE')
        claimed = make_event(claimer, 'JRNYCLMD')
        test_event = make_event(None, 'JRNYTEST', testing_only=True)
        theirs = make_event(stranger, 'REALEVNT')
        twins = make_event(twin, 'JRNYTWIN')
        Prospect.objects.create(name='Lantern Nights', urls=[runs.site_url(run)], event=test_event)
        Prospect.objects.create(name='Real prospect', urls=['https://example.org/'])
        Device.objects.create(id=f'{runs.device_prefix(run)}web', event=mine)
        Device.objects.create(id='real-phone-1', event=mine)
        Device.objects.create(id='real-phone-2', event=theirs)
        report = runs.cleanup(run)
        self.assertEqual(report['events'], 3)
        self.assertEqual(report['accounts'], 2)
        self.assertEqual(report['prospects'], 1)
        self.assertEqual(report['devices_deleted'], 1)
        self.assertEqual(report['devices_left'], 1)
        self.assertEqual(set(Event.objects.values_list('event_code', flat=True)), {'REALEVNT', 'JRNYTWIN'})
        self.assertTrue(User.objects.filter(pk__in=[stranger.pk, twin.pk]).count() == 2)
        self.assertEqual(list(Prospect.objects.values_list('name', flat=True)), ['Real prospect'])
        self.assertIsNone(Device.objects.get(id='real-phone-1').event_id)
        self.assertEqual(Device.objects.get(id='real-phone-2').event_id, theirs.pk)
        self.assertIsNotNone(twins.pk)
        self.assertEqual(runs.cleanup(run)['events'], 0)  # twice is fine

    def test_old_accounts_with_a_matching_email_are_not_the_runs(self):
        run = JourneyRun.objects.create()
        old = User.objects.create_user('old', email=runs.email_for(run, 'org'), password='x' * 20)
        User.objects.filter(pk=old.pk).update(date_joined=run.started_at - timedelta(hours=1))
        self.assertEqual(runs.cleanup(run)['accounts'], 0)
        self.assertTrue(User.objects.filter(pk=old.pk).exists())

    def test_stripe_customers_are_deleted_only_with_a_test_key(self):
        from platform_admin import billing
        with override_settings(STRIPE_SECRET_KEY='sk_live_x'):
            self.assertFalse(billing.delete_test_customer('cus_123'))
        with override_settings(STRIPE_SECRET_KEY='sk_test_x'), \
                mock.patch('stripe.Customer.delete') as delete:
            self.assertTrue(billing.delete_test_customer('cus_123'))
            delete.assert_called_once_with('cus_123')
            self.assertFalse(billing.delete_test_customer('not-a-customer'))


class StaffAccountTests(TestCase):
    env = {'JOURNEY_STAFF_EMAIL': 'ci-staff@example.com', 'JOURNEY_STAFF_PASSWORD': 'p' * 24,
           'JOURNEY_STAFF_TOTP': 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'}

    def test_refused_without_the_key(self):
        with mock.patch.dict(os.environ, self.env), self.assertRaises(CommandError):
            call_command('journey_staff_account')

    @override_settings(**ON)
    def test_staff_group_and_authenticator_no_admin(self):
        from console.models import TwoFactorDevice
        with mock.patch.dict(os.environ, self.env):
            call_command('journey_staff_account', stdout=open(os.devnull, 'w'))
            call_command('journey_staff_account', stdout=open(os.devnull, 'w'))  # again: updated, not duplicated
        user = User.objects.get(email='ci-staff@example.com')
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Staff'])
        self.assertTrue(user.has_perm('prospects.change_prospect'))
        self.assertTrue(user.has_perm('platform_admin.view_emaillog'))
        self.assertFalse(user.has_perm('platform_admin.change_platformsettings'))
        self.assertTrue(TwoFactorDevice.objects.get(user=user).confirmed)
        self.assertTrue(user.check_password('p' * 24))
