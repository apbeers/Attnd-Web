"""Test event imports at scale (Nov 30, 2026: 21 imports at once ran the server out of database connections and left
8 stuck on "Importing…"): the queue's limit, stale-job recovery, restart_import / stop_import, edit_event over MCP,
other sources than the website (pasted text, the prospect's own details, the automatic fallback) and the prospect's
dates as the next edition."""

import threading
import time
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from console.testing import TwoFactorClient
from django.contrib.auth.models import User
from events.models import Event, ScheduledItem
from mcp_server import service
from mcp_server import testing as mcp_testing
from mcp_server.tests import McpTestCase, grants
from prospects import testing
from prospects.models import Prospect
from prospects.tests import IMPORTED
from scrape import jobs
from scrape.models import IngestJob

CHICAGO = ZoneInfo('America/Chicago')


def imported(**extra):
    data = {**IMPORTED, 'locations': [dict(IMPORTED['locations'][0])],
            'schedule': [{'existing_id': None, 'name': 'Opening', 'description': '', 'start_time': '2026-12-12T19:30:00',
                          'end_time': '2026-12-12T20:00:00', 'location_name': 'Gallery 1', 'tags': [], 'context': {}}]}
    data.update(extra)
    return data


class FakeThread:
    started = []

    def __init__(self, target=None, daemon=None, name=''):
        self.name = name

    def start(self):
        FakeThread.started.append(self.name)


def reset_queue():
    with jobs._lock:
        jobs._pending.clear()
        jobs._current.clear()
        jobs._state.update(active=0, one_off=False, checked=None)


class QueueLimitTests(TestCase):
    def setUp(self):
        reset_queue()
        FakeThread.started = []
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw', is_staff=True)
        self.client = TwoFactorClient()
        self.client.force_login(self.staff)

    def tearDown(self):
        reset_queue()

    def test_a_batch_of_21_starts_only_max_running_threads(self):
        ids = [Prospect.objects.create(name=f'Walk {n}', urls=[f'https://walk{n}.example/']).pk for n in range(21)]
        with mock.patch('scrape.jobs.threading.Thread', FakeThread):
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post('/console/prospects/', {'action': 'create_test_events', 'ids': ids},
                                        secure=True)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(IngestJob.objects.filter(status=IngestJob.QUEUED, testing_only=True).count(), 21)
        self.assertEqual(len(FakeThread.started), jobs.MAX_RUNNING)
        self.assertEqual(len(jobs._pending), 21)  # every job waits in line; the runners take them in turn
        # Another job while the runners are busy: no new thread.
        with mock.patch('scrape.jobs.threading.Thread', FakeThread):
            jobs._start_background(IngestJob.objects.first().pk)
        self.assertEqual(len(FakeThread.started), jobs.MAX_RUNNING)


class QueueThreadsTests(TransactionTestCase):
    """Real runner threads (the work itself mocked): never more than MAX_RUNNING at once, every job runs."""

    def setUp(self):
        reset_queue()

    def tearDown(self):
        reset_queue()

    def test_runners_drain_the_queue_with_at_most_max_running(self):
        lock, now, peak, done = threading.Lock(), [0], [0], []

        def fake_run(job_id, already_claimed=False):
            with lock:
                now[0] += 1
                peak[0] = max(peak[0], now[0])
            time.sleep(0.02)
            with lock:
                now[0] -= 1
                done.append(job_id)

        with mock.patch('scrape.jobs.run_job', fake_run), mock.patch('scrape.jobs.claim_next', return_value=None):
            for n in range(21):
                jobs._start_background(f'job-{n}')
            deadline = time.monotonic() + 10
            while (len(done) < 21 or jobs._state['active']) and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertEqual(len(done), 21)
        self.assertLessEqual(peak[0], jobs.MAX_RUNNING)
        self.assertEqual(jobs._state['active'], 0)


class StaleAndRestartTests(McpTestCase):
    def setUp(self):
        super().setUp()
        reset_queue()
        self.principal = grants.principal(self.connect()['access_token'])
        self.prospect = Prospect.objects.create(name='Grapevine Wine Walk', urls=['https://visitgrapevine.com/walk'],
                                                start_date=date(2027, 4, 10), city='Grapevine')
        self.other = User.objects.create_user('other', 'other@example.com', 'pw', is_staff=True)

    def tearDown(self):
        reset_queue()

    def _job(self, status=IngestJob.RUNNING, started=timedelta(hours=1), **kw):
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, trigger=IngestJob.TRIGGER_PROSPECT, status=status,
                                       created_by=self.other, urls=self.prospect.urls, testing_only=True,
                                       started_at=timezone.now() - started if status == IngestJob.RUNNING else None,
                                       **kw)
        self.prospect.ingest_job = job
        self.prospect.save()
        return job

    def test_a_job_alive_lately_is_not_stale(self):
        job = self._job(steps=[{'text': 'Reading', 'state': 'running', 'at': (timezone.now() - timedelta(hours=1)).isoformat(),
                                'beat': (timezone.now() - timedelta(minutes=2)).isoformat()}])
        self.assertFalse(jobs.is_stale(job))
        job.steps[0]['beat'] = (timezone.now() - timedelta(minutes=20)).isoformat()
        self.assertTrue(jobs.is_stale(job))

    def test_looking_recovers_a_stale_job_then_fails_it(self):
        job = self._job()
        out = service.call(self.principal, 'task_status', {'task_id': str(job.pk)})  # another staff member's import
        self.assertFalse(out['is_error'], out['text'])
        job.refresh_from_db()
        self.assertEqual((job.status, job.result.get('retried')), (IngestJob.QUEUED, True))
        IngestJob.objects.filter(pk=job.pk).update(status=IngestJob.RUNNING, started_at=timezone.now() - timedelta(hours=1))
        job.refresh_from_db()
        jobs.check(job)
        job.refresh_from_db()
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertIn('interrupted twice', job.error)

    def test_queued_jobs_nobody_runs_are_started_by_the_sweep(self):
        old = self._job(status=IngestJob.QUEUED)
        IngestJob.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=1))
        with mock.patch('scrape.jobs._start_background') as start, self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(jobs.recover_stale(), 1)
        start.assert_called_once_with(old.pk)
        # Not while another job shows signs of life (its runner takes them in turn).
        IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event, status=IngestJob.RUNNING,
                                 started_at=timezone.now())
        with mock.patch('scrape.jobs._start_background') as start, self.captureOnCommitCallbacks(execute=True):
            jobs.recover_stale()
        start.assert_not_called()

    def test_restart_import_over_mcp_relinks_the_prospect_and_abandons_the_old_run(self):
        job = self._job(started=timedelta(minutes=1))
        with mock.patch('scrape.jobs._start_background'):
            out = mcp_testing.call(self.principal, 'restart_import', {'job_id': str(job.pk), 'from_prospect_fields': True})
        self.assertFalse(out['is_error'], out['text'])
        job.refresh_from_db()
        self.assertEqual(job.status, IngestJob.FAILED)
        again = IngestJob.objects.exclude(pk=job.pk).get()
        self.assertEqual((again.status, again.urls, again.created_by, again.testing_only),
                         (IngestJob.QUEUED, [], self.other, True))
        self.assertIn('Grapevine', again.text)
        self.assertIn('Saturday, April 10, 2027', again.instructions)
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.ingest_job, again)
        # The old run was still busy: when it comes back it saves nothing (no second event).
        with mock.patch('scrape.jobs.scrape_event', return_value=imported()), mock.patch('scrape.watch.sync_pages'):
            jobs.run_job(job.pk, already_claimed=True)
        job.refresh_from_db()
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertFalse(Event.objects.filter(testing_only=True).exists())
        # The new job runs and links the prospect.
        with mock.patch('scrape.jobs.scrape_event', return_value=imported()), mock.patch('scrape.watch.sync_pages'):
            jobs.run_job(again.pk)
        self.prospect.refresh_from_db()
        self.assertIsNotNone(self.prospect.event)
        self.assertEqual(self.prospect.event.start_time.astimezone(CHICAGO).date(), date(2027, 4, 10))

    def test_stop_import(self):
        job = self._job(status=IngestJob.QUEUED)
        out = mcp_testing.call(self.principal, 'stop_import', {'job_id': str(job.pk)})
        self.assertFalse(out['is_error'], out['text'])
        job.refresh_from_db()
        self.assertEqual(job.status, IngestJob.FAILED)
        # Organizers can't touch staff prospect imports.
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.post(f'/console/tasks/{job.pk}/restart/', {'action': 'restart'},
                                        secure=True).status_code, 404)

    def test_list_prospects_shows_the_import_task(self):
        job = self._job(status=IngestJob.QUEUED)
        out = service.call(self.principal, 'list_prospects', {'q': 'Grapevine'})
        self.assertIn(str(job.pk), out['text'])


class EditEventOverMcpTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])
        self.event.timezone = 'America/Chicago'
        self.event.address = 'Old Place'
        self.event.latitude, self.event.longitude = 30.1, -97.1
        self.event.save()

    def test_edit_event_name_dates_and_address(self):
        found = {'place_id': 'x', 'lat': 32.9343, 'lng': -97.0781, 'address': '636 S Main St, Grapevine, TX'}
        with mock.patch('attnd.google.geocode', return_value=found) as geocode:
            out = service.call(self.principal, 'edit_event', {
                'event_id': self.event.pk, 'name': 'Prairie Fest 2027', 'start_time': '2027-05-01T10:00',
                'end_time': '2027-05-02T18:00', 'address': '636 S Main St, Grapevine, TX'})
        self.assertFalse(out['is_error'], out['text'])
        geocode.assert_called_once_with('636 S Main St, Grapevine, TX')
        self.event.refresh_from_db()
        self.assertEqual(self.event.name, 'Prairie Fest 2027')
        self.assertEqual(self.event.start_time.astimezone(CHICAGO).replace(tzinfo=None), datetime(2027, 5, 1, 10, 0))
        self.assertEqual((float(self.event.latitude), float(self.event.longitude)), (32.9343, -97.0781))
        self.assertIn('address', self.event.locked_fields)
        from console.models import UndoEntry
        self.assertTrue(UndoEntry.objects.filter(user=self.staff).exists())  # History / Undo cover it: no confirm

    def test_coordinates_given_win_and_a_missing_address_clears_the_old_pin(self):
        with mock.patch('attnd.google.geocode', return_value=None):
            service.call(self.principal, 'edit_event', {'event_id': self.event.pk, 'address': 'Nowhere 1',
                                                        'latitude': 33.0, 'longitude': -96.0})
            self.event.refresh_from_db()
            self.assertEqual((float(self.event.latitude), float(self.event.longitude)), (33.0, -96.0))
            service.call(self.principal, 'edit_event', {'event_id': self.event.pk, 'address': 'Nowhere 2'})
        self.event.refresh_from_db()
        self.assertIsNone(self.event.latitude)


@override_settings(API_KEY='test-key')
class SourcesAndDatesTests(TestCase):
    def setUp(self):
        reset_queue()
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw', is_staff=True)
        self.client = TwoFactorClient()
        self.client.force_login(self.staff)
        self.prospect = Prospect.objects.create(
            name='Deep Ellum Art Walk', urls=['https://deepellumarts.org/walk'], city='Dallas', venue='Deep Ellum',
            summary='Galleries along Main St.', notes='Owner likes QR codes.', start_date=date(2027, 12, 11),
            end_date=date(2027, 12, 11))

    def _post(self, data, scrape=None):
        scrape = scrape or mock.Mock(return_value=imported())
        with mock.patch('scrape.jobs._start_background', side_effect=lambda jid: jobs.run_job(jid)), \
                mock.patch('scrape.jobs.scrape_event', scrape), mock.patch('scrape.watch.sync_pages'):
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(f'/console/prospects/{self.prospect.pk}/',
                                        {'action': 'create_test_event', **data}, secure=True)
        return resp, scrape

    def test_from_prospect_fields(self):
        _, scrape = self._post({'from_prospect_fields': 'on'})
        job = IngestJob.objects.get()
        self.assertEqual(job.urls, [])
        self.assertEqual(scrape.call_args.kwargs['urls'], [])
        self.assertIn('City: Dallas', scrape.call_args.kwargs['text'])
        # Staff notes are never import content (round 2): only the guard's hint.
        self.assertNotIn('Owner likes QR codes.', job.text)
        self.assertEqual(job.result['hints']['internal'], ['Owner likes QR codes.'])
        self.assertEqual(job.status, IngestJob.DONE)

    def test_pasted_text_and_another_url(self):
        self._post({'source_text': 'Dec 11: galleries open 6-10 pm', 'source_url': 'https://other.example/walk'})
        job = IngestJob.objects.get()
        self.assertEqual((job.urls, job.text), (['https://other.example/walk'], 'Dec 11: galleries open 6-10 pm'))
        self.assertTrue(self.prospect.activity.filter(
            text__contains='from https://other.example/walk and pasted text').exists())

    def test_a_blocked_website_falls_back_to_the_prospects_details(self):
        scrape = mock.Mock(side_effect=[ValueError('No content could be retrieved from that URL.'), imported()])
        self._post({}, scrape)
        job = IngestJob.objects.get()
        self.assertEqual((job.status, job.result.get('source')), (IngestJob.DONE, 'prospect_details'))
        self.assertEqual(scrape.call_count, 2)
        self.assertIn('Venue or area: Deep Ellum', scrape.call_args.kwargs['text'])
        self.assertTrue(any('prospect’s details' in s['text'] for s in job.steps))
        self.prospect.refresh_from_db()
        self.assertTrue(self.prospect.activity.filter(text__contains="website couldn't be read").exists())

    def test_an_ai_outage_does_not_fall_back(self):
        scrape = mock.Mock(side_effect=ValueError("The AI couldn't read those sources (overloaded). Please try again."))
        self._post({}, scrape)
        self.assertEqual(IngestJob.objects.get().status, IngestJob.FAILED)
        self.assertEqual(scrape.call_count, 1)

    def test_prospect_dates_are_the_next_edition(self):
        self._post({})
        job = IngestJob.objects.get()
        self.assertIn('Saturday, December 11, 2027', job.instructions)
        event = job.event
        local = event.start_time.astimezone(CHICAGO)
        self.assertEqual((local.date(), local.hour), (date(2027, 12, 11), 18))  # moved, the time of day kept
        item = ScheduledItem.objects.get(event=event)
        self.assertEqual(item.start_time.astimezone(CHICAGO).replace(tzinfo=None), datetime(2027, 12, 11, 19, 30))
        self.assertGreater(event.start_time, timezone.now())
        self.assertIn('next edition', job.result['notes'])

    def test_align_and_replace_an_existing_test_event(self):
        self.prospect.start_date = None
        self.prospect.save()
        self._post({})
        event = IngestJob.objects.get().event
        self.assertEqual(event.start_time.astimezone(CHICAGO).date(), date(2026, 12, 12))  # no dates: as imported
        self.prospect.refresh_from_db()
        self.prospect.start_date = date(2027, 12, 10)
        self.prospect.save()
        resp = self.client.post(f'/console/prospects/{self.prospect.pk}/', {'action': 'align_dates'}, secure=True)
        self.assertEqual(resp.status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.start_time.astimezone(CHICAGO).date(), date(2027, 12, 10))
        # Import again: refused without replace; with it the new event keeps the join code, the old one is archived.
        code = event.event_code
        self._post({'source_text': 'New schedule'})
        self.assertEqual(IngestJob.objects.count(), 1)
        self._post({'source_text': 'New schedule', 'replace': 'on'})
        self.prospect.refresh_from_db()
        event.refresh_from_db()
        self.assertNotEqual(self.prospect.event, event)
        self.assertEqual(self.prospect.event.event_code, code)
        self.assertEqual(event.status, Event.STATUS_ARCHIVED)
        self.assertNotEqual(event.event_code, code)


class MapPinTests(McpTestCase):
    """Dec 1, 2026 (21 Fort Worth test events): a new address kept the old pin. A geocoded pin has 7 decimals, the
    details form shows 6, and Ask Attnd / MCP prefill the form from the page: the rounded copy looked like new
    coordinates, so the address wasn't looked up. Plus geocode_event_address."""

    FOUND = {'place_id': 'x', 'lat': 32.7554883, 'lng': -97.3307658, 'address': 'Fort Worth, TX, USA'}

    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])
        self.event.timezone = 'America/Chicago'
        self.event.address = 'Spring St, Fort Worth, TX 76179, USA'
        self.event.latitude, self.event.longitude = 32.8781416, -97.4270332  # as a geocoder stores it
        self.event.save()

    def _pin(self):
        self.event.refresh_from_db()
        return float(self.event.latitude), float(self.event.longitude)

    def test_a_new_address_moves_a_seven_decimal_pin(self):
        with mock.patch('attnd.google.geocode', return_value=self.FOUND) as geocode:
            out = service.call(self.principal, 'edit_event', {'event_id': self.event.pk,
                                                              'address': 'Fort Worth, TX, USA'})
        self.assertFalse(out['is_error'], out['text'])
        geocode.assert_called_once_with('Fort Worth, TX, USA')
        self.assertEqual(self._pin(), (32.7554883, -97.3307658))
        self.assertIn('pin moved', out['text'])

    def test_the_old_pin_sent_back_with_a_new_address_is_not_given_coordinates(self):
        # A client that fills every field sends the pin it read (6 decimals) back with the new address.
        with mock.patch('attnd.google.geocode', return_value=self.FOUND) as geocode:
            service.call(self.principal, 'edit_event', {'event_id': self.event.pk, 'address': 'Fort Worth, TX, USA',
                                                        'latitude': 32.878142, 'longitude': -97.427033})
        geocode.assert_called_once()
        self.assertEqual(self._pin(), (32.7554883, -97.3307658))

    def test_different_coordinates_win_and_other_edits_keep_the_full_pin(self):
        with mock.patch('attnd.google.geocode', return_value=self.FOUND) as geocode:
            service.call(self.principal, 'edit_event', {'event_id': self.event.pk, 'name': 'Renamed'})
            self.assertEqual(self._pin(), (32.8781416, -97.4270332))  # not rounded to the form's 6 decimals
            service.call(self.principal, 'edit_event', {'event_id': self.event.pk, 'address': 'Somewhere',
                                                        'latitude': 33.1, 'longitude': -97.2})
        geocode.assert_not_called()
        self.assertEqual(self._pin(), (33.1, -97.2))

    def test_geocode_event_address(self):
        from console.models import UndoEntry
        with mock.patch('attnd.google.key_configured', return_value=True), \
                mock.patch('attnd.google.geocode', return_value=self.FOUND) as geocode:
            out = mcp_testing.call(self.principal, 'geocode_event_address', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        geocode.assert_called_once_with('Spring St, Fort Worth, TX 76179, USA')
        self.assertIn('Fort Worth, TX, USA', out['text'])
        self.assertEqual(self._pin(), (32.7554883, -97.3307658))
        self.assertIn('latitude', self.event.locked_fields)
        self.assertTrue(UndoEntry.objects.filter(user=self.staff, event=self.event).exists())  # no confirmation

    def test_geocode_event_address_not_found_keeps_the_pin(self):
        with mock.patch('attnd.google.key_configured', return_value=True), \
                mock.patch('attnd.google.geocode', return_value=None):
            out = mcp_testing.call(self.principal, 'geocode_event_address', {'event_id': self.event.pk})
        self.assertIn('error', out['text'])
        self.assertIn('wasn’t found', out['text'])
        self.assertEqual(self._pin(), (32.8781416, -97.4270332))
        self.event.address = ''
        self.event.save()
        out = mcp_testing.call(self.principal, 'geocode_event_address', {'event_id': self.event.pk})
        self.assertIn('no address', out['text'])

    def test_geocode_event_address_is_not_always_ask(self):
        from agent import registry
        self.assertFalse(registry.registry()['writes']['geocode_event_address'].confirm)


@override_settings(API_KEY='test-key')
class ImportDatesTests(TestCase):
    """Dec 1, 2026: Food + Wine got a date invented a week out (it would have been on the home page as upcoming);
    Mayfest came in on its 2023 dates because its prospect had none."""

    def setUp(self):
        reset_queue()
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw', is_staff=True)
        self.client = TwoFactorClient()
        self.client.force_login(self.staff)
        self.prospect = Prospect.objects.create(name='Fort Worth Food + Wine', urls=['https://fwfw.example/'],
                                                city='Fort Worth', summary='Food and wine.')

    def _post(self, data, url=None):
        with mock.patch('scrape.jobs._start_background', side_effect=lambda jid: jobs.run_job(jid)), \
                mock.patch('scrape.jobs.scrape_event', return_value=data), mock.patch('scrape.watch.sync_pages'):
            with self.captureOnCommitCallbacks(execute=True):
                return self.client.post(url or f'/console/prospects/{self.prospect.pk}/',
                                        {'action': 'create_test_event'}, secure=True)

    def test_no_date_anywhere_is_date_unknown_not_next_week(self):
        self._post(imported(start_time=None, end_time=None, schedule=[]))
        job = IngestJob.objects.get()
        event = job.event
        self.assertTrue(event.dates_unknown)
        today = timezone.now().astimezone(CHICAGO).date()
        local = event.start_time.astimezone(CHICAGO)
        self.assertEqual((local.date(), local.hour, local.minute), (today, 0, 0))  # a placeholder, not a week out
        self.assertIsNone(event.end_time)
        self.assertTrue(job.result['dates_unknown'])
        self.assertIn('dates are unknown', job.result['dates_note'])
        self.assertIn('align_test_event_dates', job.result['dates_note'])
        self.assertTrue(self.prospect.activity.filter(text__contains='dates are unknown').exists())
        # Off the home page's "Happening near you", even with a pin and a published test event.
        from home import onboarding
        Event.objects.filter(pk=event.pk).update(end_time=timezone.now() + timedelta(days=1))
        self.assertEqual(onboarding.gallery()[0], [])
        # The prospect's next date, then align: real dates, no longer unknown, then on the home page.
        self.prospect.refresh_from_db()
        self.prospect.start_date, self.prospect.end_date = date(2027, 4, 8), date(2027, 4, 11)
        self.prospect.save()
        Event.objects.filter(pk=event.pk).update(end_time=None)
        resp = self.client.post(f'/console/prospects/{self.prospect.pk}/', {'action': 'align_dates'}, secure=True)
        self.assertEqual(resp.status_code, 302)
        event.refresh_from_db()
        self.assertFalse(event.dates_unknown)
        self.assertEqual(event.start_time.astimezone(CHICAGO).replace(tzinfo=None), datetime(2027, 4, 8, 0, 0))
        self.assertEqual(event.end_time.astimezone(CHICAGO).replace(tzinfo=None), datetime(2027, 4, 11, 23, 59))

    def test_prospect_dates_fill_a_date_unknown_import(self):
        self.prospect.start_date = date(2027, 4, 8)
        self.prospect.save()
        self._post(imported(start_time=None, end_time=None, schedule=[]))
        job = IngestJob.objects.get()
        self.assertFalse(job.event.dates_unknown)
        self.assertEqual(job.event.start_time.astimezone(CHICAGO).date(), date(2027, 4, 8))
        self.assertIn("next edition's", job.result['dates_note'])

    def test_a_past_edition_without_prospect_dates_is_said_not_moved(self):
        self._post(imported(start_time='2023-05-04T15:30:00', end_time='2023-05-07T22:00:00', schedule=[]))
        job = IngestJob.objects.get()
        self.assertEqual(job.event.start_time.astimezone(CHICAGO).year, 2023)  # kept as the source says
        self.assertIn('source dates are from 2023', job.result['dates_note'])
        self.assertIn('align_test_event_dates', job.result['notes'])
        from scrape.tasks import task_json
        self.assertIn('from 2023', task_json(job)['summary'])
        self.assertTrue(self.prospect.activity.filter(text__contains='from 2023').exists())

    def test_a_retry_or_restart_uses_the_prospects_current_dates(self):
        with mock.patch('scrape.jobs._start_background'):
            self.client.post(f'/console/prospects/{self.prospect.pk}/', {'action': 'create_test_event'},
                             secure=True)
        job = IngestJob.objects.get()
        self.assertNotIn('next edition', job.instructions)
        jobs._fail(job, 'Could not read the website.', force=True)
        Prospect.objects.filter(pk=self.prospect.pk).update(start_date=date(2027, 5, 7))
        with mock.patch('scrape.jobs._start_background'):
            resp = self.client.post(f'/console/tasks/{job.pk}/retry/', secure=True)
        self.assertEqual(resp.status_code, 202, resp.content)
        again = IngestJob.objects.exclude(pk=job.pk).get()
        self.assertIn('Friday, May 7, 2027', again.instructions)
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.ingest_job, again)
        with mock.patch('scrape.jobs._start_background'):
            again2 = testing.restart(again, self.staff)
        self.assertIn('Friday, May 7, 2027', again2.instructions)

    def test_an_organizer_import_without_a_date_stays_off_nearby_until_dates_are_set(self):
        from events.apis import nearby_events
        from scrape import diff
        event, notes = diff.create_event_from_extraction(imported(start_time=None, end_time=None, schedule=[]),
                                                         self.staff, status=Event.STATUS_PUBLISHED, public=True)
        self.assertTrue(event.dates_unknown)
        self.assertIn('no date', notes[0])
        from decimal import Decimal
        here = (Decimal('32.78'), Decimal('-96.78'))
        self.assertEqual(nearby_events(*here), [])
        self.client.post(f'/console/events/{event.pk}/edit/', {
            'name': event.name, 'start_time': (timezone.now() + timedelta(days=1)).astimezone(CHICAGO)
            .strftime('%Y-%m-%dT%H:%M'), 'timezone': 'America/Chicago', 'address': event.address,
            'latitude': '32.78', 'longitude': '-96.78', 'accent_color': '#000000'}, secure=True)
        event.refresh_from_db()
        self.assertFalse(event.dates_unknown)
        self.assertEqual([e.pk for e, _, _ in nearby_events(*here)], [event.pk])

    def test_a_schedule_items_date_is_used_when_the_event_has_none(self):
        self._post(imported(start_time=None, end_time=None))
        event = IngestJob.objects.get().event
        self.assertFalse(event.dates_unknown)
        self.assertEqual(event.start_time.astimezone(CHICAGO).replace(tzinfo=None), datetime(2026, 12, 12, 19, 30))


class FillInDetailsSourcesTests(McpTestCase):
    """fill_in_details when the event's own site refuses the reader (grapevinetexasusa.com): source_url,
    source_text, and a prospect's details for its test event."""

    def setUp(self):
        super().setUp()
        reset_queue()
        self.principal = grants.principal(self.connect()['access_token'])
        self.event.source_urls = ['https://grapevinetexasusa.com/fest']
        self.event.save()
        ScheduledItem.objects.create(event=self.event, user=self.staff, name='Wine Walk',
                                     start_time=self.event.start_time)

    def _call(self, args, content=''):
        fill = mock.Mock(return_value={'items': 1, 'places': 0})
        with mock.patch('scrape.jobs._start_background', side_effect=lambda jid: jobs.run_job(jid)), \
                mock.patch('scrape.service.gather_sources', return_value=content) as gather, \
                mock.patch('scrape.detail_fill.fill_event', fill), \
                mock.patch('credit.decorators.blocked', return_value=None):
            with self.captureOnCommitCallbacks(execute=True):
                out = service.call(self.principal, 'fill_in_details', {'event_id': self.event.pk, **args})
        return out, gather, fill

    def test_source_url_reads_another_page(self):
        out, gather, fill = self._call({'source_url': 'https://visitgrapevine.example/fest'}, content='Wine Walk: $20')
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(gather.call_args.args[0], ['https://visitgrapevine.example/fest'])
        self.assertEqual(fill.call_args.args[1], 'Wine Walk: $20')
        self.assertEqual(IngestJob.objects.get().status, IngestJob.DONE)

    def test_source_text_is_read_with_the_website(self):
        out, gather, fill = self._call({'source_text': 'Wine Walk: 12 wineries, $20'}, content='')
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(fill.call_args.args[1], 'Wine Walk: 12 wineries, $20')

    def test_a_refusing_site_without_sources_fails_with_the_hint(self):
        self._call({}, content='')
        job = IngestJob.objects.get()
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertIn('source_url', job.error)

    def test_a_test_event_falls_back_to_its_prospect(self):
        Event.objects.filter(pk=self.event.pk).update(testing_only=True)
        Prospect.objects.create(name='GrapeFest', event=self.event, city='Grapevine', summary='Wine festival.')
        out, _, fill = self._call({}, content='')
        self.assertFalse(out['is_error'], out['text'])
        job = IngestJob.objects.get()
        self.assertEqual((job.status, job.result.get('source')), (IngestJob.DONE, 'prospect_details'))
        self.assertIn('City: Grapevine', fill.call_args.args[1])

    def test_a_bad_source_url_is_refused(self):
        out, _, _ = self._call({'source_url': 'grapevine.example'})
        self.assertIn('must start with http', out['text'])
        self.assertFalse(IngestJob.objects.exists())
