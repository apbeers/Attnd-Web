"""Event-creator round 2 (Dec 4, 2026), from the real jobs: crashes (MAIN ST's hours, ArtsGoggle's 9000 px map),
failure records, weak pins, dates moved by weeks and in the text, lost schedules read again, staff notes kept out of
the bundle, refusing sites, PDFs served by page URLs, image picking, and the offline scorecard. No network, no AI."""

import io
import json
from datetime import date, datetime
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase

from prospects import import_eval
from prospects.tests_import_round1 import _google, html, site_fetch
from scrape import crawler, diff, images, internal, service
from scrape.dates import rewrite_dates, rewrite_year

CHI = ZoneInfo('America/Chicago')


def picture(w, h, fmt='JPEG'):
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (w, h), (200, 120, 40)).save(buf, fmt)
    return buf.getvalue()


class CrashTests(TestCase):
    def test_a_day_listed_without_hours_does_not_crash_the_save(self):
        # Job 5474 (MAIN ST): Saturday with neither time sorted as None < datetime.
        data = service._normalize({'name': 'MAIN ST', 'timezone': 'America/Chicago',
                                   'start_time': '2027-04-16T11:00:00', 'end_time': '2027-04-18T18:00:00',
                                   'daily_hours': [{'date': '2027-04-16', 'opens': '11:00', 'closes': '22:00'},
                                                   {'date': '2027-04-17', 'opens': None, 'closes': None},
                                                   {'date': '2027-04-18', 'opens': '11:00', 'closes': '18:00'}]})
        self.assertEqual(len(diff.daily_hours(data, CHI)), 2)
        owner = User.objects.create_user('o', 'o@example.com', 'pw-long-enough-1')
        event, _ = diff.create_event_from_extraction(data, owner, status='draft', public=False)
        self.assertEqual(event.end_time.astimezone(CHI).hour, 18)

    def test_a_date_only_end_means_the_end_of_that_day(self):
        owner = User.objects.create_user('o', 'o@example.com', 'pw-long-enough-1')
        data = service._normalize({'name': 'West Main', 'timezone': 'America/Chicago',
                                   'start_time': '2027-09-18T00:00:00', 'end_time': '2027-09-19T00:00:00'})
        event, _ = diff.create_event_from_extraction(data, owner, status='draft', public=False)
        end = event.end_time.astimezone(CHI)
        self.assertEqual((end.date(), end.hour, end.minute), (date(2027, 9, 19), 23, 59))

    def test_a_9000_pixel_map_is_tiled_and_downscaled(self):
        parts = images.for_claude(picture(1000, 9000), 'image/jpeg')
        self.assertEqual(len(parts), 3)
        for data, mime in parts:
            self.assertLessEqual(max(images.size(data)), images.LONG_EDGE)
            self.assertEqual(mime, 'image/jpeg')
        small = picture(800, 600)
        self.assertEqual(images.for_claude(small, 'image/jpeg'), [(small, 'image/jpeg')])

    def test_an_image_the_api_refuses_is_dropped_and_the_call_retried_once(self):
        from attnd.claude import ClaudeError
        calls = []

        def structured(*, system, content, schema, **kwargs):
            calls.append([p['type'] for p in content])
            if len(calls) == 1:
                raise ClaudeError('Claude: BadRequestError: messages.0.content.2.image.source.base64.data: At least '
                                  'one of the image dimensions exceed max allowed size: 8000 pixels')
            return {'name': 'ArtsGoggle'}, Decimal('0')
        with mock.patch('attnd.claude.structured', structured):
            service._extract('ArtsGoggle on Magnolia', attachments=[{'name': 'map.png', 'mime': 'image/png',
                                                                     'data': b'not really a png'}])
        self.assertEqual(calls, [['text', 'text', 'image'], ['text', 'text']])

    def test_a_failed_job_keeps_its_traceback_its_pages_and_its_own_error_group(self):
        from scrape import jobs
        try:
            exc = TypeError("'<' not supported between instances of 'NoneType' and 'datetime.datetime'")
            exc.fetch = {'fetch_log': [{'url': 'https://mainstreetartsfest.org/', 'status': 200, 'used': True}],
                         'summary': {'used': 1}}
            raise exc
        except TypeError as caught:
            result = jobs.failure_result(caught)
        self.assertEqual(result['failure']['type'], 'TypeError')
        self.assertTrue(result['failure']['where'][-1].startswith('prospects/tests_import_round2.py:'))
        self.assertEqual(result['fetch']['pages'][0]['status'], 200)
        self.assertEqual(jobs.failure_code(ValueError("The AI couldn't read those sources (Claude: 500).")),
                         "ValueError: The AI couldn't read those sources")
        from diagnostics import errors
        a = errors.fingerprint('server', 'task.run', {'type': 'TaskFailed', 'domain': 'ingest', 'code': 'x'})
        b = errors.fingerprint('server', 'task.run', {'type': 'TaskFailed', 'domain': 'ingest', 'code': 'y'})
        self.assertNotEqual(a, b)


class PinTests(TestCase):
    def enrich(self, data, geocode, places=None, area='Fort Worth, TX', venue='', source=None, precision=None):
        geo, search, asked = _google(geocode, places)

        def geo2(query):
            found = geo(query)
            if found:
                key = next((k for k in (precision or {}) if k in query.lower()), None)
                found['precision'] = (precision or {}).get(key, 'venue')
            return found
        with mock.patch('attnd.google.geocode', geo2), mock.patch('attnd.google.text_search', search):
            service._enrich_with_places(service._normalize(data), 'key', area=area, venue=venue, source=source)
        return asked

    def test_a_street_pin_moves_to_the_venue_and_the_venue_keeps_its_pin(self):
        data = {'name': 'Harvest Moon', 'address': 'N Carroll Blvd, Denton, TX',
                'locations': [{'name': 'North Texas Fairgrounds'}, {'name': 'Pumpkin Patch'}]}
        self.enrich(data, {'carroll': (33.2200, -97.1400), 'denton': (33.2148, -97.1331)},
                    {'north texas fairgrounds': (33.2341, -97.1412), 'pumpkin patch': (33.2345, -97.1405)},
                    area='Denton, TX', venue='North Texas Fairgrounds', precision={'carroll': 'street',
                                                                                    'denton': 'city'})
        self.assertAlmostEqual(data['latitude'], 33.2341)
        self.assertAlmostEqual(data['locations'][0]['latitude'], 33.2341)  # promoted, still pinned
        self.assertIsNotNone(data['locations'][1]['latitude'])

    def test_coordinates_the_sources_dont_state_are_dropped(self):
        data = {'name': 'Main Street Fest', 'address': 'Historic Main Street, Grapevine, TX',
                'latitude': 32.942594, 'longitude': -97.127092}
        self.enrich(data, {'historic main': (32.9395, -97.0781)}, area='Grapevine, TX',
                    source='Main Street Fest on Historic Main Street, Grapevine.')
        self.assertAlmostEqual(data['latitude'], 32.9395)
        kept = {'name': 'X', 'latitude': 32.7555, 'longitude': -97.3308}
        self.enrich(kept, {}, source='Map: 32.7555, -97.3308')
        self.assertAlmostEqual(kept['latitude'], 32.7555)

    def test_street_only_addresses_and_stacked_places_are_not_pins(self):
        self.assertTrue(service.street_only('N Carroll Blvd, Denton'))
        self.assertFalse(service.street_only('Hemphill St and W Magnolia Ave'))
        self.assertFalse(service.street_only('2217 N Carroll Blvd'))
        wrmc = 'Will Rogers Memorial Center, Fort Worth, TX'
        data = {'name': 'Stock Show', 'address': '3401 W Lancaster Ave, Fort Worth, TX',
                'locations': [{'name': n, 'address': wrmc} for n in ('Info Booth', 'Cattle Barn', 'First Aid')]}
        self.enrich(data, {'3401 w lancaster': (32.7450, -97.3671), 'will rogers': (32.7460, -97.3680)})
        # Round 3: on the venue's own grounds (within VENUE_KM of the event's pin) they are pinned there.
        self.assertEqual([loc['latitude'] for loc in data['locations']], [32.7460, 32.7460, 32.7460])
        # Away from the venue, three places on one looked-up point got a fallback answer: left unpinned.
        data = {'name': 'Stock Show', 'address': '3401 W Lancaster Ave, Fort Worth, TX',
                'locations': [{'name': n, 'address': 'Cultural District, Fort Worth, TX'}
                              for n in ('Info Booth', 'Cattle Barn', 'First Aid')]}
        self.enrich(data, {'3401 w lancaster': (32.7450, -97.3671), 'cultural district': (32.7500, -97.3640)})
        self.assertEqual([loc['latitude'] for loc in data['locations']], [None, None, None])
        self.assertIn('shared one map point', ' '.join(data['geo_notes']))


class DateTests(TestCase):
    def test_the_schedule_moves_by_whole_weeks(self):
        from prospects.testing import week_shift
        self.assertEqual(week_shift(365), 364)
        self.assertEqual(week_shift(-366), -364)
        self.assertEqual(week_shift(3), 3)

    def test_dates_in_the_text_move_with_the_event(self):
        first, last = date(2026, 9, 11), date(2026, 9, 13)
        self.assertEqual(rewrite_dates('Friday, September 11 to Sunday, September 13, 2026', first, last, 364),
                         'Friday, September 10 to Sunday, September 12, 2027')
        self.assertEqual(rewrite_dates('Sep 11-13', first, last, 364), 'Sep 10-12')
        self.assertEqual(rewrite_dates('Founded May 4, 1999', first, last, 364), 'Founded May 4, 1999')
        self.assertEqual(rewrite_year('Denton Arts & Jazz Festival 2026', 2026, 2027),
                         'Denton Arts & Jazz Festival 2027')
        self.assertEqual(rewrite_year('Call 817-2026', 2026, 2027), 'Call 817-2026')


class NotesTests(TestCase):
    def test_staff_notes_are_not_import_content(self):
        from prospects.models import Prospect
        from prospects.testing import facts, hints
        p = Prospect.objects.create(name='West Main Arts Festival', city='Arlington', notes='Staff notes: Mark '
                                    'wants a call.', fit_reasons=['multi-stage'], summary='Arts on West Main.')
        self.assertNotIn('Mark', facts(p))
        self.assertNotIn('multi-stage', facts(p))
        self.assertEqual(hints(p)['internal'], ['Staff notes: Mark wants a call.', 'multi-stage'])

    def test_the_guard_strips_internal_text_from_attendee_fields(self):
        data = {'name': 'West Main Arts Festival', 'description': 'Free arts on West Main. Mark at Create Texas '
                'wants a call after the holidays.', 'context': {'about': "Attnd's records list it as Sep 18-19.",
                                                                 'faq': [{'q': 'Who?', 'a': 'Per the staff notes.'}]},
                'locations': [{'name': 'Booths', 'description': 'Seventy booths.'}],
                'schedule': [{'name': 'Staff notes: pitch it in March'}, {'name': 'Opening', 'description': ''}]}
        removed = internal.strip_internal(data, ['Mark at Create Texas wants a call after the holidays.'])
        self.assertEqual(data['description'], 'Free arts on West Main.')
        self.assertEqual(data['context'], {'about': '', 'faq': []})
        self.assertEqual([i['name'] for i in data['schedule']], ['Opening'])
        self.assertEqual(len(removed), 4)

    def test_notes_never_reach_the_bundle(self):
        from events.content import bundle
        from prospects.eval_fixtures_round2 import WEST_MAIN
        owner = User.objects.create_user('eval', 'e@example.com', 'pw-long-enough-1', is_staff=True)
        result = import_eval.run(WEST_MAIN, owner)
        text = json.dumps(bundle(result['event']), ensure_ascii=False).lower()
        for phrase in ('staff notes', 'mark at create texas', 'wants a call', "attnd's records"):
            self.assertNotIn(phrase, text)


class CrawlTests(TestCase):
    def test_a_refusing_host_is_left_alone_after_two_refusals(self):
        site = {f'https://fest.example/p{i}': html('P') for i in range(5)}
        fetch = site_fetch(site, refused={u: 403 for u in site} | {'https://fest.example/': 403,
                                                                    'https://www.fest.example/': 403})
        run = crawler.Crawl(fetch=fetch).run(['https://fest.example/p0', 'https://fest.example/p1',
                                              'https://fest.example/p2'])
        self.assertEqual(run.blocked, {'fest.example'})
        self.assertNotIn('https://fest.example/p2', fetch.calls)
        self.assertNotIn('https://www.fest.example/', fetch.calls)

    def test_a_page_url_that_serves_a_pdf_is_read_as_a_document(self):
        grid = 'https://jazz.example/events/festival-at-a-glance/'
        site = {'https://jazz.example/': html('Jazz', 'Fest', links=[(grid, 'Festival at a Glance')]),
                grid: b'%PDF-1.4 /Type /Page'}
        run = crawler.Crawl(fetch=site_fetch(site)).run(['https://jazz.example/'])
        self.assertEqual([a['name'] for a in run.attachments], ['festival-at-a-glance'])

    def test_schedule_and_map_images_beat_logos_and_sponsors(self):
        self.assertGreaterEqual(crawler.image_score(f'/images/{date.today().year}ArtsGoggle-Map-Blocks.jpg', 'block map'), 1)
        self.assertLess(crawler.image_score(f'/images/pnc-bank-presenting-{date.today().year}.png', 'Presented by PNC Bank', True), 1)
        self.assertLess(crawler.image_score('/img/logo.png', '', True), 1)
        self.assertLess(crawler.image_score('/uploads/2019/crowd.jpg', '', True), 1)

    def test_the_same_page_twice_is_read_once(self):
        site = {'https://fest.example/': html('Fest', 'Hello', links=[('https://fest.example/map/', 'Map'),
                                                                       ('https://fest.example/map', 'Map')]),
                'https://fest.example/map/': html('Map', 'Stages'), 'https://fest.example/map': html('Map', 'Stages')}
        run = crawler.Crawl(fetch=site_fetch(site)).run(['https://fest.example/'])
        self.assertEqual(len(run.pages), 2)

    def test_an_eventive_schedule_is_named_in_the_job(self):
        page = html('Films', 'Tickets') .replace(b'</body>', b'<script src="https://filmfest.eventive.org/w.js">'
                                                           b'</script></body>')
        run = crawler.Crawl(fetch=site_fetch({'https://film.example/': page})).run(['https://film.example/'])
        self.assertEqual(run.summary()['not_read'], ['eventive.org'])


class ScheduleRetryTests(TestCase):
    def test_no_items_with_a_timed_schedule_page_reads_it_again(self):
        content = ('## Source: https://x.example/p/tickets\n\nTickets\nFri 7:30 PM Grand Entry. Sat 1 PM Matinee. '
                   'Sat 7:30 PM Evening. Sun 1 PM Ranch Rodeo. Sat 7:30 PM Finals.')
        self.assertTrue(service.needs_schedule_retry({'schedule': []}, content, []))
        self.assertFalse(service.needs_schedule_retry({'schedule': []}, '## Source: https://x.example/\n\nHi', []))
        self.assertTrue(service.needs_schedule_retry({'schedule': [{}] * 3}, '', [], previous=12))

    def test_the_better_schedule_is_kept(self):
        data = service._normalize({'name': 'X', 'schedule': [{'name': 'A', 'start_time': '2026-09-11T21:00:00'}]})
        again = {'schedule': [{'name': 'A', 'start_time': '2026-09-11T21:00:00'},
                              {'name': 'B', 'start_time': '2026-09-12T10:00:00'}]}
        with mock.patch('attnd.claude.structured', return_value=(again, Decimal('0'))):
            fields = service.retry_schedule(data, '## Source: https://x.example/schedule\n\nA 9 PM, B 10 AM', [], 12)
        self.assertEqual(fields['kept'], 'retry')
        self.assertEqual([i['name'] for i in data['schedule']], ['A', 'B'])


class ScorecardTests(TestCase):
    def test_the_round_2_scorecard(self):
        owner = User.objects.create_user('eval', 'e@example.com', 'pw-long-enough-1')
        report = import_eval.evaluate(owner, keys=['main-st', 'artsgoggle', 'main-street-fest', 'west-main',
                                                   'stock-show', 'mayfest', 'denton-grid', 'red-steagall',
                                                   'art-square'])
        rows = {r['key']: r for r in report['rows']}
        self.assertEqual(report['total']['X'], 0, report)  # no notes or past-edition text reach attendees
        self.assertEqual({k for k, r in rows.items() if r['path'] == 'failed'}, set())  # 2 crashes before
        self.assertEqual(rows['main-street-fest']['path'], 'website')  # another public page, not the notes
        self.assertGreaterEqual(report['total']['total'], 70, report)  # 42/72 before round 2
