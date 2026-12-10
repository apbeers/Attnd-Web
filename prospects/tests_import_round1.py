"""Event-creator round 1 (Dec 4, 2026): fetching, fallbacks, feeds, dates, geocoding, day-only items, one push per
import, the MCP reads, and the offline scorecard (prospects/import_eval.py). Offline: no network, no AI."""

import json
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from attnd import fetch as attnd_fetch
from attnd.fetch import FetchError
from prospects import import_eval
from scrape import crawler, service

CHI = ZoneInfo('America/Chicago')


def html(title, *paras, links=()):
    nav = ''.join(f'<a href="{h}">{t}</a>' for h, t in links)
    return (f'<html><head><title>{title}</title></head><body><nav>{nav}</nav><h1>{title}</h1>'
            + ''.join(f'<p>{p}</p>' for p in paras) + '</body></html>').encode()


def site_fetch(site, refused=None):
    """A crawler fetch over {url: html bytes}; `refused` = {url: status}. Unknown URLs are 404s."""
    calls = []

    def fetch(url, limit, accept=None):
        calls.append(url)
        status = (refused or {}).get(url)
        if status:
            raise FetchError(f'Could not load {url}: HTTP {status}', status=status)
        if url not in site:
            raise FetchError(f'Could not load {url}: HTTP 404', status=404)
        body = site[url]
        ctype = 'text/plain' if url.endswith('robots.txt') else 'text/calendar' if url.endswith('.ics') or 'ical=1' in url else \
            'application/json' if 'wp-json' in url else 'text/html'
        return body, ctype, url, 200
    fetch.calls = calls
    return fetch


class FetchHeaderTests(TestCase):
    def test_browser_like_headers_and_an_honest_bot_user_agent(self):
        sent = []

        def open_(request, timeout=None):
            sent.append((dict(request.header_items()), timeout))
            return import_eval._Response(request.full_url, 200, 'text/html', b'<p>hi</p>')
        with mock.patch('attnd.fetch._opener', mock.Mock(open=open_)), \
                mock.patch('attnd.fetch._public_host', lambda host: True):
            data, ctype, final, status = attnd_fetch.fetch_page('https://fest.example/', 1000)
        headers, timeout = sent[0]
        self.assertEqual((data, status), (b'<p>hi</p>', 200))
        self.assertIn('AttndBot/1.0', headers['User-agent'])
        self.assertIn('https://attnd.app/bot', headers['User-agent'])
        self.assertIn('text/html', headers['Accept'])
        self.assertEqual(headers['Accept-language'], 'en-US,en;q=0.9')
        self.assertIn('gzip', headers['Accept-encoding'])
        self.assertEqual(timeout, attnd_fetch.TIMEOUT)

    def test_gzip_bodies_are_decoded_and_http_errors_keep_their_status(self):
        import gzip
        from urllib.error import HTTPError

        class Gz(import_eval._Response):
            def __init__(self, url):
                super().__init__(url, 200, 'text/html', gzip.compress(b'<p>zipped</p>'))
                self.headers['Content-Encoding'] = 'gzip'

        def open_(request, timeout=None):
            if 'deny' in request.full_url:
                raise HTTPError(request.full_url, 403, 'Forbidden', {}, None)
            return Gz(request.full_url)
        with mock.patch('attnd.fetch._opener', mock.Mock(open=open_)), \
                mock.patch('attnd.fetch._public_host', lambda host: True):
            self.assertEqual(attnd_fetch.fetch_page('https://fest.example/', 1000)[0], b'<p>zipped</p>')
            with self.assertRaises(FetchError) as caught:
                attnd_fetch.fetch_page('https://fest.example/deny', 1000)
        self.assertEqual(caught.exception.status, 403)

    def test_the_bot_page_is_public(self):
        page = self.client.get('/bot/', secure=True)
        self.assertContains(page, 'AttndBot')
        self.assertContains(page, attnd_fetch.USER_AGENT)


class CrawlTests(TestCase):
    def test_every_page_is_logged_with_status_time_and_bytes(self):
        site = {'https://fest.example/': html('Prairie Fest', 'Welcome', links=[('/map/', 'Map')])}
        run = crawler.Crawl(fetch=site_fetch(site, {'https://fest.example/map/': 403}), name='Prairie Fest') \
            .run(['https://fest.example/'])
        rows = {r['url']: r for r in run.log}
        self.assertTrue(rows['https://fest.example/']['used'])
        self.assertEqual(rows['https://fest.example/']['status'], 200)
        self.assertGreater(rows['https://fest.example/']['bytes'], 0)
        self.assertEqual((rows['https://fest.example/map/']['status'], rows['https://fest.example/map/']['used']),
                         (403, False))
        self.assertEqual(run.summary()['refused'], {403: 1})
        self.assertIn('1 refused (HTTP 403)', service.fetch_note({'summary': run.summary()}))

    def test_robots_txt_is_respected(self):
        site = {'https://fest.example/robots.txt': b'User-agent: AttndBot\nDisallow: /private/\n',
                'https://fest.example/': html('Prairie Fest', links=[('/private/x/', 'Lineup'), ('/map/', 'Map')]),
                'https://fest.example/map/': html('Map', 'Stages')}
        fetch = site_fetch(site)
        run = crawler.Crawl(fetch=fetch, name='Prairie Fest').run(['https://fest.example/'])
        self.assertNotIn('https://fest.example/private/x/', fetch.calls)
        self.assertEqual(run.summary()['robots'], 1)

    def test_a_dead_page_falls_back_to_the_site_root_first_then_the_other_urls(self):
        site = {'https://fest.example/': html('Prairie Fest', 'Prairie Fest is back June 5-7.')}
        fetch = site_fetch(site)
        run = crawler.Crawl(fetch=fetch, name='Prairie Fest', fallbacks=['https://city.example/prairie-fest']) \
            .run(['https://fest.example/2026/old-page'])
        tried = [u for u in fetch.calls if not u.endswith(('robots.txt', 'sitemap.xml', 'sitemap_index.xml'))]
        self.assertEqual(tried[:2], ['https://fest.example/2026/old-page', 'https://fest.example/'])
        self.assertTrue(run.tried_fallbacks)
        self.assertIn('back June 5-7', run.text())

    def test_a_site_root_that_does_not_name_the_event_is_not_used(self):
        # West Main: the organizer's home page advertises another festival.
        site = {'https://org.example/': html('Create', 'Vibe Fest, Feb 20, 2027 in Grand Prairie.'),
                'https://city.example/west-main': html('West Main Arts Festival', 'Sat Sep 19, noon-6 PM.')}
        run = crawler.Crawl(fetch=site_fetch(site), name='West Main Arts Festival', city='Arlington',
                            fallbacks=['https://city.example/west-main']).run(['https://org.example/west-main'])
        text = run.text()
        self.assertNotIn('Vibe Fest', text)
        self.assertIn('noon-6 PM', text)
        self.assertIn("doesn't mention the event", json.dumps(run.log))

    def test_one_hop_from_a_tourism_page_to_the_event_s_own_site(self):
        site = {'https://visit.example/events/mayfest': html(
                    'Mayfest', 'Mayfest in Trinity Park.', links=[('https://www.mayfest.org/', 'Official site')]),
                'https://www.mayfest.org/': html('Mayfest', 'Schedule', links=[('/schedule/', 'Schedule')]),
                'https://www.mayfest.org/schedule/': html('Schedule', 'Friday 5 PM: Opening night')}
        run = crawler.Crawl(fetch=site_fetch(site), name='Mayfest', city='Fort Worth') \
            .run(['https://visit.example/events/mayfest'])
        self.assertEqual(run.followed, 'https://www.mayfest.org/')
        self.assertEqual(run.primary, 'mayfest.org')
        self.assertIn('Opening night', run.text())

    def test_visitor_pages_rank_above_blog_news_past_years_and_forms(self):
        p = crawler.page_priority
        visitor = p('https://fest.example/schedule/', 'Schedule')
        for low in ('https://fest.example/blog/top-10/', 'https://fest.example/news/x/', 'https://fest.example/2023/',
                    'https://fest.example/vendor-application-form/', 'https://fest.example/press/'):
            self.assertGreater(p(low, ''), visitor, low)
        self.assertEqual(p('https://fest.example/information/', 'Information'), crawler.PRI_VISITOR)

    def test_ical_and_the_events_calendar_feeds(self):
        ics = (b'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Opening Parade\r\nDTSTART:20270605T100000\r\n'
               b'DTEND:20270605T113000\r\nLOCATION:Main St\\, Downtown\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n')
        tribe = json.dumps({'events': [{'title': 'Kids Art Tent', 'start_date': '2027-06-06 09:00:00',
                                        'end_date': '2027-06-06 12:00:00', 'all_day': False,
                                        'venue': {'venue': 'Library Lawn', 'address': '1 Elm St'}}]}).encode()
        self.assertIn('Opening Parade', crawler.ics_text(ics))
        self.assertIn('2027-06-05', crawler.ics_text(ics).replace('20270605', '2027-06-05'))
        self.assertIn('Main St, Downtown', crawler.ics_text(ics))
        self.assertIn('Library Lawn', crawler.tribe_text(tribe))
        site = {'https://fest.example/': html('Prairie Fest', 'Hello').replace(
                    b'</head>', b'<link rel="stylesheet" href="/wp-content/x.css"></head>'),
                'https://fest.example/wp-json/tribe/events/v1/events?per_page=50': tribe}
        run = crawler.Crawl(fetch=site_fetch(site), name='Prairie Fest').run(['https://fest.example/'])
        self.assertIn('Kids Art Tent', run.text())
        self.assertIn('[The Events Calendar data]', run.text())

    def test_schedule_pdfs_are_capped_by_pages(self):
        big = b'%PDF-1.4\n' + b'<< /Type /Page >>\n' * (crawler.MAX_PDF_PAGES + 1)
        site = {'https://fest.example/': html('Prairie Fest', links=[('/schedule.pdf', 'Schedule'),
                                                                     ('/map.pdf', 'Map')]),
                'https://fest.example/schedule.pdf': big,
                'https://fest.example/map.pdf': b'%PDF-1.4\n<< /Type /Page >>\n'}
        run = crawler.Crawl(fetch=site_fetch(site), name='Prairie Fest').run(['https://fest.example/'])
        self.assertEqual([a['name'] for a in run.attachments], ['map.pdf'])
        self.assertIn('over the', json.dumps(run.log))


def _google(geocode=None, places=None):
    """attnd.google stand-ins: {substring of the query: (lat, lng)}; the first match answers."""
    asked = []

    def find(table, query):
        for key, pin in (table or {}).items():
            if key in query.lower():
                return pin
        return None

    def geo(query):
        asked.append(('geocode', query))
        pin = find(geocode, query)
        return {'place_id': '', 'lat': pin[0], 'lng': pin[1], 'address': ''} if pin else None

    def search(query, near=None, radius=50000, limit=1, website=False):
        asked.append(('places', query, near, radius))
        pin = find(places, query)
        return [{'place_id': '', 'lat': pin[0], 'lng': pin[1], 'address': '', 'label': ''}] if pin else []
    return geo, search, asked


class GeocodingTests(TestCase):
    def enrich(self, data, geocode, places=None, area='Grapevine, TX', venue=''):
        geo, search, asked = _google(geocode, places)
        with mock.patch('attnd.google.geocode', geo), mock.patch('attnd.google.text_search', search):
            service._enrich_with_places(service._normalize(data), 'key', area=area, venue=venue)
        return asked

    def test_queries_carry_the_city_and_a_far_answer_retries_a_search_near_the_event(self):
        data = {'name': 'GrapeFest', 'address': 'Historic Main Street, Grapevine, TX',
                'locations': [{'name': 'F1 lot', 'address': '410 W Dallas Rd'}]}
        asked = self.enrich(data, {'historic main': (32.939, -97.078), '410 w dallas': (32.7767, -96.797)},
                            {'f1 lot': (32.937, -97.081)})
        loc = data['locations'][0]
        self.assertIn(('geocode', '410 W Dallas Rd, Grapevine, TX'), asked)
        search = [a for a in asked if a[0] == 'places'][0]
        # Round 3: the search is biased to the event's footprint (its places' reach), not a fixed radius.
        self.assertEqual((search[1], search[2]), ('F1 lot, Grapevine, TX', (32.939, -97.078)))
        self.assertLessEqual(search[3], service.SEARCH_RADIUS_M)
        self.assertEqual((loc['latitude'], loc['longitude']), (32.937, -97.081))

    def test_a_pin_far_from_the_event_is_left_unpinned_with_a_note(self):
        data = {'name': 'GrapeFest', 'address': 'Historic Main Street, Grapevine, TX',
                'locations': [{'name': 'Meow Wolf'}]}
        self.enrich(data, {'historic main': (32.939, -97.078)}, {'meow wolf': (32.969, -97.041)})
        self.assertIsNone(data['locations'][0]['latitude'])
        self.assertIn('left unpinned', ' '.join(data['geo_notes']))

    def test_the_organizers_office_is_never_the_venue(self):
        for office in ('PO Box 471391, Fort Worth, TX 76147', '600 Main St, Suite 200, Fort Worth',
                       'Grapevine Convention & Visitors Bureau, 636 S Main St'):
            self.assertTrue(service.looks_like_office(office), office)
        self.assertFalse(service.looks_like_office('Heart of the Ranch, 5000 Clearfork Main St'))
        data = {'name': 'GrapeFest', 'address': 'Grapevine Convention & Visitors Bureau, 636 S Main St, Grapevine'}
        asked = self.enrich(data, {'636 s main': (32.9365, -97.078), 'historic main': (32.939, -97.078)},
                            venue='Historic Main Street')
        self.assertNotIn('636', ' '.join(str(a[1]) for a in asked))
        self.assertEqual((data['latitude'], data['longitude']), (32.939, -97.078))
        self.assertEqual(data['address'], 'Historic Main Street, Grapevine, TX')

    def test_no_venue_found_falls_back_to_the_city(self):
        data = {'name': 'Gallery Night', 'address': ''}
        self.enrich(data, {'fort worth': (32.7555, -97.3308)}, area='Fort Worth, TX')
        self.assertEqual((data['latitude'], data['address']), (32.7555, 'Fort Worth, TX'))
        self.assertIn("the event's pin is the city's", ' '.join(data['geo_notes']))


class ItemsAndDatesTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('owner', 'o@example.com', 'pw-long-enough-1')

    def test_day_only_items_are_kept_with_the_time_to_be_confirmed_and_daily_hours_set_the_event(self):
        from scrape import diff
        data = service._normalize({
            'name': 'Prairie Fest', 'timezone': 'America/Chicago', 'start_time': '2027-06-05T00:00:00',
            'daily_hours': [{'date': '2027-06-05', 'opens': '10:00', 'closes': '22:00', 'note': ''},
                            {'date': '2027-06-06', 'opens': '11:00', 'closes': '18:00', 'note': ''}],
            'schedule': [{'name': 'Quilt show', 'start_time': None, 'day': '2027-06-06'},
                         {'name': 'Parade', 'start_time': '2027-06-05T10:30:00'}]})
        event, _notes = diff.create_event_from_extraction(data, self.owner, status='draft', public=False)
        start, end = event.start_time.astimezone(CHI), event.end_time.astimezone(CHI)
        self.assertEqual((start.date(), start.hour, end.date(), end.hour), (date(2027, 6, 5), 10, date(2027, 6, 6), 18))
        quilt = event.scheduleditem_set.get(name='Quilt show')
        self.assertEqual(quilt.start_time.astimezone(CHI).date(), date(2027, 6, 6))
        self.assertIsNone(quilt.end_time)
        self.assertIn(diff.TIME_TBC, quilt.description)
        self.assertTrue(event.scheduleditem_set.filter(name='Parade').exists())
        self.assertIn('opening hours', json.dumps(event.context).lower())

    def test_the_end_comes_from_the_prospects_end_date_when_the_ai_gave_none(self):
        from events.models import Event
        from prospects import testing
        from prospects.models import Prospect
        start = datetime(2027, 9, 16, 11, tzinfo=CHI)
        event = Event.objects.create(name='GrapeFest', event_code='GRAPE', start_time=start, timezone='America/Chicago',
                                     end_time=start.replace(hour=22), testing_only=True)  # the model ended day one
        prospect = Prospect.objects.create(name='GrapeFest', start_date=date(2027, 9, 16), end_date=date(2027, 9, 19))
        job = mock.Mock(result={}, pk=1)
        with mock.patch.object(Prospect.objects, 'filter', return_value=mock.Mock(first=lambda: prospect)):
            testing.align_job_dates(job, event, {'daily_hours': [{'date': '2027-09-19', 'opens': '11:00',
                                                                 'closes': '18:00'}], 'edition': {}})
        event.refresh_from_db()
        end = event.end_time.astimezone(CHI)
        self.assertEqual((end.date(), end.hour), (date(2027, 9, 19), 22))

    def test_a_future_edition_the_site_announces_wins(self):
        from prospects import testing
        today = date(2026, 12, 4)
        data = {'edition': {'year_shown': 2027, 'next_start_date': '2027-04-01', 'next_end_date': '2027-04-04',
                            'next_status': 'announced', 'evidence': '4/1/2027 - 4/4/2027'}}
        self.assertEqual(testing.site_edition(data, today), ('announced', date(2027, 4, 1), date(2027, 4, 4)))
        data['edition']['evidence'] = ''
        self.assertEqual(testing.site_edition(data, today)[0], None)  # no quote, no win
        data['edition'].update(evidence='x', next_start_date='2026-04-01')
        self.assertEqual(testing.site_edition(data, today)[0], None)  # past dates don't count

    def test_a_past_lineup_moved_onto_the_next_edition_is_marked(self):
        from events.models import Event, ScheduledItem
        from prospects import testing
        event = Event.objects.create(name='Fest', event_code='FEST', start_time=timezone.now(), testing_only=True)
        ScheduledItem.objects.create(event=event, name='Band', start_time=timezone.now())
        testing.mark_carried_over(event, 2026, 2027)
        self.assertIn("From the 2026 schedule; the 2027 lineup isn't out yet.",
                      ScheduledItem.objects.get(event=event).description)


class OnePushPerImportTests(TestCase):
    def test_an_import_bumps_and_pushes_once(self):
        from events.models import Event
        owner = User.objects.create_user('eval', 'e@example.com', 'pw-long-enough-1')
        bumps = []
        real = Event.bump_version

        def counted(self, save=True):
            from events.content import deferring
            if not deferring(self.pk):
                bumps.append(self.pk)
            return real(self, save)
        with mock.patch('events.push.content_changed') as push, mock.patch.object(Event, 'bump_version', counted):
            result = import_eval.run(import_eval_fixture('arts-jazz'), owner)
        event = result['event']
        self.assertGreater(event.scheduleditem_set.count(), 0)
        pushed = [c.args[0] for c in push.call_args_list if c.args and c.args[0] == event.pk]
        self.assertEqual(len(pushed), 1, push.call_args_list)


def import_eval_fixture(key):
    from prospects.eval_fixtures import FIXTURES
    return next(f for f in FIXTURES if f['key'] == key)


class ScorecardTests(TestCase):
    def test_the_offline_scorecard(self):
        owner = User.objects.create_user('eval', 'e@example.com', 'pw-long-enough-1')
        report = import_eval.evaluate(owner, keys=['food-wine', 'grapefest', 'gallery-night', 'arts-jazz'])
        rows = {r['key']: r for r in report['rows']}
        # food-wine: read with browser headers (was 403 → prospect details), the site's 2027 dates win.
        self.assertEqual(rows['food-wine']['path'], 'website')
        self.assertEqual(rows['food-wine']['D'], 2)
        self.assertGreaterEqual(report['total']['total'], 28, report)  # 17/32 before round 1


class McpReadTests(TestCase):
    def setUp(self):
        from events.models import Event, Location, ScheduledItem
        self.staff = User.objects.create_user('staff', 's@example.com', 'pw-long-enough-1', is_staff=True,
                                              is_superuser=True)
        self.other = User.objects.create_user('other', 'x@example.com', 'pw-long-enough-2')
        self.event = Event.objects.create(name='Prairie Fest', event_code='PRAIRIE', user=self.staff,
                                          timezone='America/Chicago', latitude=32.75, longitude=-97.33,
                                          start_time=timezone.now() + timedelta(days=3))
        place = Location.objects.create(event=self.event, name='Main Stage', latitude=32.751, longitude=-97.331)
        ScheduledItem.objects.create(event=self.event, name='Opening', location=place,
                                     start_time=self.event.start_time)

    def test_event_data_returns_the_whole_event_and_respects_permissions(self):
        from agent import reads, registry
        out = reads.event_data(self.staff, self.event.pk)
        self.assertEqual(out['event']['name'], 'Prairie Fest')
        self.assertEqual(out['places'][0]['name'], 'Main Stage')
        self.assertLess(out['places'][0]['km_from_event'], 1)
        self.assertEqual(out['items'][0]['place'], 'Main Stage')
        self.assertIn('error', reads.event_data(self.other, self.event.pk))
        self.assertEqual(registry.function_reads()['event_data'].permission, 'signed_in')

    def test_both_reads_are_annotated_read_only(self):
        from mcp_server import service
        from agent import capabilities
        tools = {t['name']: t for t in service.tools(self.staff)}
        self.assertTrue(tools['event_data']['annotations']['readOnlyHint'])
        self.assertEqual(capabilities.get('jobs').kind, 'read')  # (through run_read, marked read-only)

    def test_jobs_shows_each_page_fetched(self):
        from background.models import JobRun
        from platform_admin import jobs
        from scrape.models import IngestJob
        page = {'url': 'https://fest.example/', 'status': 403, 'ms': 120, 'bytes': 0, 'used': False,
                'why': 'HTTP 403'}
        job = IngestJob.objects.create(kind='create', status=IngestJob.DONE, urls=['https://fest.example/'],
                                       result={'source': 'prospect_details', 'fallback_reason': 'HTTP 403',
                                               'fetch': {'pages': [page], 'summary': {'used': 0,
                                                                                      'refused': {'403': 1}}}})
        run = JobRun.objects.create(name='ingest', status=JobRun.OK, key=f'ingest:{job.pk}',
                                    started_at=timezone.now())
        out = jobs.tool(self.staff, {'job_id': run.pk})
        self.assertEqual(out['fetch']['pages'][0]['status'], 403)
        self.assertTrue(out['fetch']['fell_back_to_prospect'])
