"""Event-creator round 4 (Dec 4, 2026), from the real jobs: Google's Places quota (the 0 place searches: a per-day 429
latched every later search to "nothing", unsaid), pins on the event's own grounds, the event as the page's subject,
file years, a start at midnight, items on "Friday", source talk and dead links in attendee text, the unread line on
the overview, and the offline scorecard. No network, no AI: Google's HTTP answers are served under the real
attnd/google.py."""

from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from attnd import google
from mcp_server import tests as mcp_tests
from prospects import import_eval
from scrape import crawler, diff, internal, service

CHI = ZoneInfo('America/Chicago')
DENTON = [{'q': ['campus theatre'], 'only': 'places', 'pin': [33.2146, -97.1316]},
          {'q': ['harvest house'], 'only': 'places', 'pin': [33.2128, -97.1295]},
          {'q': ['downtown denton'], 'pin': [33.2148, -97.1331], 'precision': 'city'},
          {'q': ['denton'], 'pin': [33.2070, -97.1330], 'precision': 'city'}]


def thin_line():
    return {'name': 'Thin Line Fest', 'address': 'Downtown Denton, TX',
            'locations': [{'name': 'Campus Theatre', 'address': ''}, {'name': 'Harvest House', 'address': ''}]}


@override_settings(GOOGLE_PLACES_API_KEY='test-key')
class GoogleGateTests(TestCase):
    """The real gate: attnd/google.py (key check, cache, counters, quota latch) and the importer's passes run; only
    httpx answers (import_eval.Geo, Google's response shapes)."""

    def setUp(self):
        cache.clear()

    def enrich(self, data, entries, refuse=None, area='Denton, TX'):
        geo = import_eval.Geo({'geo': entries, 'geo_refuse': refuse or {}})
        with mock.patch('httpx.request', geo.request):
            out = service._enrich_with_places(service._normalize(data), 'test-key', area=area)
        return out, geo

    def test_places_without_addresses_are_searched_by_name_and_pinned(self):
        out, geo = self.enrich(thin_line(), DENTON)
        self.assertIn('places_text', geo.http_calls)
        self.assertEqual([(loc['latitude'], loc['longitude']) for loc in out['locations']],
                         [(33.2146, -97.1316), (33.2128, -97.1295)])
        self.assertGreater(google.usage()['places_text']['calls'], 0)

    def test_a_per_day_quota_latches_until_midnight_and_the_job_says_so(self):
        with mock.patch.object(google.cache, 'set', wraps=google.cache.set) as saved:
            out, geo = self.enrich(thin_line(), DENTON, refuse={'places_text': 'day'})
        self.assertEqual(geo.http_calls.count('places_text'), 1)  # one 429, then the latch answers
        self.assertTrue(google.over_quota('places_text'))
        latch = [c for c in saved.call_args_list if c.args[0].startswith('google:quota:')]
        now = datetime.now(ZoneInfo('America/Los_Angeles'))
        midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), now.tzinfo)
        self.assertLessEqual(abs(latch[0].args[2] - max(60, (midnight - now).total_seconds())), 5)
        self.assertGreaterEqual(out['places_refused'], 2)
        self.assertTrue(all(loc['latitude'] is None for loc in out['locations']))
        self.assertGreater(google.usage()['places_text']['quota'], 0)

    def test_a_per_minute_quota_pauses_briefly(self):
        with mock.patch.object(google.cache, 'set', wraps=google.cache.set) as saved:
            self.enrich(thin_line(), DENTON, refuse={'places_text': 'minute'})
        latch = [c for c in saved.call_args_list if c.args[0].startswith('google:quota:')]
        self.assertEqual(latch[0].args[2], google.QUOTA_PAUSE)

    def test_the_days_counters_outlive_the_caches_default_timeout(self):
        with mock.patch.object(google.cache, 'touch', wraps=google.cache.touch) as touched:
            self.enrich(thin_line(), DENTON)
            self.enrich(thin_line(), DENTON)  # the second answers from the cache: counts hits, not calls
        self.assertTrue(touched.called)
        self.assertTrue(all(c.args[1] == google.COUNTER_TTL for c in touched.call_args_list))

    def test_place_images_leave_searches_to_imports(self):
        geo = import_eval.Geo({'geo': DENTON})
        cache.set(f'google:n:{google._today()}:places_text:calls', 400 - 150, google.COUNTER_TTL)
        before = sum(google.refused().values())
        with mock.patch('httpx.request', geo.request):
            self.assertEqual(google.text_search('Campus Theatre Denton', keep=150), [])
            self.assertTrue(google.text_search('Campus Theatre Denton'))  # an import's search still goes
        self.assertEqual(sum(google.refused().values()) - before, 1)
        self.assertEqual(geo.http_calls, ['places_text'])

    def test_the_quota_text_is_read(self):
        self.assertTrue(google.per_day({'error': {'message': "limit 'SearchText per day per project'"}}))
        self.assertFalse(google.per_day({'error': {'message': "limit 'SearchText per minute'"}}))


@override_settings(GOOGLE_PLACES_API_KEY='test-key')
class GroundsTests(TestCase):
    def setUp(self):
        cache.clear()

    def enrich(self, data, entries, area='Fort Worth, TX'):
        geo = import_eval.Geo({'geo': entries})
        with mock.patch('httpx.request', geo.request):
            return service._enrich_with_places(service._normalize(data), 'test-key', area=area)

    def test_places_without_addresses_at_a_single_venue_take_its_pin(self):
        # Mayfest: 20 of 21 stages and gates in Trinity Park unpinned.
        out = self.enrich({'name': 'Mayfest', 'address': 'Trinity Park, 2401 University Dr, Fort Worth, TX',
                           'locations': [{'name': 'Oasis Stage', 'address': ''}, {'name': 'North Gate'}]},
                          [{'q': ['2401 university'], 'pin': [32.7383, -97.3591]}])
        self.assertEqual({(loc['latitude'], loc['longitude']) for loc in out['locations']}, {(32.7383, -97.3591)})

    def test_a_venue_complexs_buildings_are_not_a_stack(self):
        # Stock Show: the Will Rogers buildings share the complex's point 0.45 km from the arena's.
        wr = 'Will Rogers Memorial Center, Fort Worth, TX'
        out = self.enrich({'name': 'Stock Show', 'address': '1911 Montgomery Street, Fort Worth, TX',
                           'locations': [{'name': n, 'address': wr} for n in ('Coliseum', 'Auditorium', 'Exhibits')]},
                          [{'q': ['1911 montgomery'], 'pin': [32.7410, -97.3690]},
                           {'q': ['will rogers memorial'], 'only': 'geocode', 'pin': [32.7450, -97.3671]}])
        self.assertEqual({(loc['latitude'], loc['longitude']) for loc in out['locations']}, {(32.7450, -97.3671)})

    def test_a_street_events_named_grounds_and_its_own_street(self):
        grounds = 'Main Street Festival Grounds, Downtown Fort Worth, TX'
        out = self.enrich({'name': 'MAIN ST', 'address': 'Main Street between 2nd and 8th Streets, Fort Worth, TX',
                           'locations': [{'name': 'Main Street Festival Grounds', 'address': grounds},
                                         {'name': 'North Food Court', 'address': grounds}]},
                          [{'q': ['main street between'], 'only': 'geocode', 'pin': [32.7540, -97.3315],
                            'precision': 'street'}])
        self.assertTrue(all(loc['latitude'] is not None for loc in out['locations']))
        # West Main: the street itself, at the event's address, with "booths" in its description.
        addr = 'West Main St, downtown Arlington, Arlington'
        out = self.enrich({'name': 'West Main', 'address': addr, 'locations': [
            {'name': 'West Main Street', 'address': addr, 'description': 'Artist booths line the street.'},
            {'name': 'Restrooms', 'address': addr}]},
            [{'q': ['west main st'], 'only': 'geocode', 'pin': [32.7369, -97.1085], 'precision': 'street'}],
            area='Arlington, TX')
        self.assertEqual([loc['latitude'] for loc in out['locations']], [32.7369, None])


class SubjectTests(TestCase):
    def test_the_event_must_be_the_pages_subject(self):
        page = '<html><head><title>Fort Works Art | Exhibitions</title></head><body><h1>Kate Simon</h1></body></html>'
        self.assertEqual(crawler.page_subject(page), 'Fort Works Art | Exhibitions | Kate Simon')
        self.assertFalse(crawler.about_event(crawler.page_subject(page), 'Fort Worth Gallery Night', 'Fort Worth'))
        self.assertFalse(crawler.about_event('Lake Granbury Art Association', 'Harvest Moon Festival of the Arts',
                                             'Granbury'))
        self.assertTrue(crawler.about_event('Fort Worth Food + Wine Festival | Tickets',
                                            'Fort Worth Food + Wine Festival', 'Fort Worth'))
        self.assertTrue(crawler.about_event('Gallery Night 2027', 'Fort Worth Gallery Night', 'Fort Worth'))


class FileYearTests(TestCase):
    def test_upload_folders_are_not_editions(self):
        self.assertEqual(crawler.file_year(
            'https://r.example/wp-content/uploads/2025/07/Tentative-RSCG-Schedule-9.3.26.pdf'), 2026)
        self.assertIsNone(crawler.file_year('https://r.example/wp-content/uploads/2025/07/Schedule.pdf'))
        self.assertEqual(crawler.file_year('https://r.example/wp-content/uploads/2025/07/Schedule.pdf',
                                           '2026 Schedule'), 2026)
        self.assertEqual(crawler.file_year('https://m.example/2024-mayfest-oasis-riverbank-art-schedule/'), 2024)


class DateTests(TestCase):
    def test_days_a_day_without_a_year_names(self):
        first, last = date(2027, 4, 15), date(2027, 4, 18)  # Thursday to Sunday
        self.assertEqual(diff.days_in_span('Fri and Sat', first, last), [date(2027, 4, 16), date(2027, 4, 17)])
        self.assertEqual(diff.days_in_span('Friday', first, last), [date(2027, 4, 16)])
        self.assertEqual(diff.days_in_span('4/17', first, last), [date(2027, 4, 17)])
        self.assertEqual(len(diff.days_in_span('Daily', first, last)), 4)
        self.assertEqual(diff.days_in_span('Monday', first, last), [])

    def test_items_on_named_weekdays_are_kept(self):
        owner = User.objects.create_user('o4', 'o4@example.com', 'pw-long-enough-1')
        data = service._normalize({'name': 'MAIN ST', 'timezone': 'America/Chicago',
                                   'start_time': '2027-04-15T10:00:00', 'end_time': '2027-04-18T20:00:00',
                                   'schedule': [{'name': 'Pirate Ship DJ', 'start_time': '20:00', 'day': 'Fri and Sat'},
                                                {'name': 'Parade', 'day': 'sometime'}]})
        event, notes = diff.create_event_from_extraction(data, owner, status='draft', public=False)
        days = sorted(i.start_time.astimezone(CHI).date() for i in event.scheduleditem_set.all())
        self.assertEqual(days, [date(2027, 4, 16), date(2027, 4, 17)])
        self.assertIn('Left out 1 schedule item with no readable day: Parade', ' '.join(notes))

    def test_a_midnight_start_opens_with_the_first_item(self):
        from prospects.testing import open_with_first_item
        owner = User.objects.create_user('o5', 'o5@example.com', 'pw-long-enough-1')
        data = service._normalize({'name': 'Day of the Dead', 'timezone': 'America/Chicago',
                                   'start_time': '2027-10-23T00:00:00', 'end_time': '2027-10-24T00:00:00',
                                   'schedule': [{'name': 'Parade', 'start_time': '2027-10-23T18:00:00'},
                                                {'name': 'Gates', 'start_time': '2027-10-23T11:00:00'}]})
        event, _ = diff.create_event_from_extraction(data, owner, status='draft', public=False)
        event.start_time = datetime(2027, 10, 23, tzinfo=CHI)
        event.save()
        self.assertEqual(open_with_first_item(event).astimezone(CHI).hour, 11)
        self.assertIsNone(open_with_first_item(event))  # 11:00 stands


class AttendeeTextTests(TestCase):
    def test_source_talk_is_cut(self):
        self.assertEqual(internal.scrub_source_talk('Artist booths line the street. Individual stage and booth '
                                                    'locations are not named in the sources.'),
                         'Artist booths line the street.')
        self.assertEqual(internal.scrub_source_talk('Gala at the Bowie House (2026 page).'),
                         'Gala at the Bowie House.')
        self.assertEqual(internal.scrub_source_talk('Parking on site.'), 'Parking on site.')

    def test_dead_links_are_dropped(self):
        data = {'context': {'links': [{'title': 'Event website', 'url': 'https://www.createarlington.com/wm/'},
                                      {'title': 'Tickets', 'url': 'https://tix.example/'}]},
                'locations': [{'name': 'Main', 'website': 'https://createarlington.com/wm'}]}
        report = {'fetch_log': [{'url': 'https://www.createarlington.com/wm/', 'status': 404, 'used': False}]}
        self.assertEqual(internal.drop_dead_links(data, report, ['https://www.createarlington.com/wm/']), 2)
        self.assertEqual([link['title'] for link in data['context']['links']], ['Tickets'])
        self.assertIsNone(data['locations'][0]['website'])


class UnreadLineTests(mcp_tests.McpTestCase):
    def test_the_unread_line_leads_the_job_and_the_overview(self):
        from console.components.catalog_chat import event_status_line
        from mcp_server import grants
        from mcp_server import service as mcp
        from scrape.jobs import Steps
        from scrape.models import IngestJob
        self.event.testing_only = True
        self.event.save()
        line = 'Couldn’t read fwada.com: it refuses automated readers (HTTP 403); built from the prospect’s details.'
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, status=IngestJob.DONE, event=self.event,
                                       urls=['https://fwada.com/'], result={'unread': line},
                                       steps=[{'text': 'Reading the website…', 'state': 'done'},
                                              {'text': 'Couldn’t read any web pages', 'state': 'done'}])
        Steps(job).lead(line)
        job.refresh_from_db()
        self.assertEqual([s['text'] for s in job.steps], [line, 'Reading the website…'])
        self.assertEqual(event_status_line(self.staff, event=self.event)['import_unread'], line)
        out = mcp.call(grants.principal(self.connect()['access_token']), 'show_event_overview',
                       {'event_id': self.event.pk})
        self.assertIn('fwada.com', out['text'])
        self.assertIn('data-import-unread', out['structured']['html'])


class ScorecardTests(TestCase):
    def test_the_round_4_scorecard(self):
        from prospects.eval_fixtures_round4 import FIXTURES
        owner = User.objects.create_user('eval4', 'e4@example.com', 'pw-long-enough-1')
        report = import_eval.evaluate(owner, keys=[fx['key'] for fx in FIXTURES])
        self.assertEqual(report['total']['X'], 0, report)  # 33 failed checks before round 4
        self.assertGreaterEqual(report['total']['total'], 112, report)  # 101/112 before round 4
