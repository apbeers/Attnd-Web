"""Event-creator round 3 (Dec 4, 2026), from the real jobs: another site's page used only when it names this
edition, an unread site said up front, pins (a shared address, crossings, "near <shop>", the city, stacks, the
footprint), only the event's own dates rewritten, paused editions, the schedule retry, old files, AM/PM, images and
crawl waste, and the offline scorecard. No network, no AI."""

import io
from datetime import date, datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase

from prospects import import_eval
from prospects.tests_import_round1 import _google, html, site_fetch
from scrape import crawler, diff, service
from scrape.dates import rewrite

CHI = ZoneInfo('America/Chicago')


def picture(w, h, fmt='JPEG', colour=(200, 120, 40)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (w, h), colour).save(buf, fmt)
    return buf.getvalue()


class AlternateTests(TestCase):
    def test_another_sites_page_must_name_the_event_and_this_edition(self):
        days = (date(2027, 4, 10),)
        # Job 6002: the winery's HalloWine and Valentine trails, not the spring trail of April 10.
        self.assertTrue(crawler.names_edition(
            'HalloWine Trail, Saturday October 31, 2026. Valentine Wine Trail, February 14, 2026.',
            'Grapevine Wine Trails', 'Grapevine', (2027, 2026), days))
        # Job 5938: a gallery's punk show names neither Gallery Night nor its date.
        self.assertTrue(crawler.names_edition('Kate Simon: 50 Years of Punk. Opening April 5, 2026.',
                                              'Fort Worth Gallery Night', 'Fort Worth', (2027, 2026),
                                              (date(2027, 4, 3),)))
        # The city's page about the trail on its day (a year earlier counts: last year's page of the same trail).
        self.assertEqual(crawler.names_edition('The Spring Wine Trail on Main Street: April 11, 2026, 11-6.',
                                               'Grapevine Wine Trails', 'Grapevine', (2027, 2026), days), '')
        self.assertEqual(crawler.names_edition('Grapevine Wine Trail 2027 tickets on sale.',
                                               'Grapevine Wine Trails', 'Grapevine', (2027, 2026), days), '')

    def test_an_unread_site_is_said_with_its_host_and_reason(self):
        report = {'fetch_log': [{'url': 'https://fwfwf.org/', 'status': None, 'used': False,
                                 'why': 'Remote end closed connection without response'}]}
        note = service.unread_note(report, ['https://fwfwf.org/'])
        self.assertTrue(note.startswith('Couldn’t read fwfwf.org: '), note)
        self.assertIn('closed the connection', note)
        self.assertIn('built from the prospect’s details only', note)
        self.assertEqual(service.unread_note({'fetch_log': [{'url': 'https://a.example/', 'status': 200,
                                                             'used': True}]}, ['https://a.example/']), '')


class PinTests(TestCase):
    def enrich(self, data, geocode, places=None, area='Fort Worth, TX', venue='', precision=None):
        geo, search, asked = _google(geocode, places)

        def geo2(query):
            found = geo(query)
            if found:  # the precision of the gazetteer entry that answered
                key = next(k for k in geocode if k in query.lower())
                found['precision'] = (precision or {}).get(key, 'venue')
            return found
        with mock.patch('attnd.google.geocode', geo2), mock.patch('attnd.google.text_search', search):
            service._enrich_with_places(service._normalize(data), 'key', area=area, venue=venue)
        return asked

    def test_address_forms(self):
        self.assertEqual(service.intersection_query('Lot at Bridge St & N Waco Ave'), 'Bridge St & N Waco Ave')
        self.assertTrue(service.intersection_query('Gendy St. south of Lancaster Ave.'))
        self.assertTrue(service.intersection_query('Industrial & Mulberry'))
        self.assertEqual(service.landmark_of('near Lululemon'), 'Lululemon')
        self.assertEqual(service.landmark_of('Simmons Bank Plaza, adjacent to Ariat Arena'), 'Ariat Arena')
        self.assertTrue(service.city_only('Fort Worth, TX', 'Fort Worth, TX'))
        self.assertFalse(service.city_only('3700 Camp Bowie Blvd, Fort Worth, TX', 'Fort Worth, TX'))

    def test_places_at_the_events_address_take_the_venue_pin_when_their_names_miss(self):
        # Job 5996: seven places at 2217 N Carroll Blvd searched by name city-wide, 0 of 11 on the grounds.
        fg = '2217 N Carroll Blvd, Denton, TX 76201'
        data = {'name': 'Denton Arts & Jazz', 'address': fg,
                'locations': [{'name': n, 'address': fg} for n in ('Jazz Stage', 'Restrooms', 'Food Court')]}
        self.enrich(data, {'2217 n carroll': (33.2340, -97.1410)},
                    {'restrooms': (33.2290, -97.1290), 'food court': (33.2140, -97.1330)}, area='Denton, TX')
        self.assertEqual([(loc['latitude'], loc['longitude']) for loc in data['locations']],
                         [(33.2340, -97.1410)] * 3)

    def test_a_place_near_a_shop_takes_the_shops_branch_near_the_event(self):
        # Art in the Square: "near Lululemon" landed on another branch 2.3 km away.
        data = {'name': 'Art in the Square', 'address': 'Southlake Town Square, Southlake, TX',
                'locations': [{'name': 'Information Tent', 'address': 'near Lululemon'}]}
        asked = self.enrich(data, {'southlake town square': (32.9418, -97.1336)},
                            {'lululemon': (32.9425, -97.1342)}, area='Southlake, TX')
        self.assertEqual(data['locations'][0]['latitude'], 32.9425)
        search = [a for a in asked if a[0] == 'places'][0]
        self.assertEqual(search[2], (32.9418, -97.1336))
        self.assertLessEqual(search[3], 3000)  # within the event's footprint, not the city

    def test_places_next_to_a_landmark_are_not_a_stack(self):
        # Stock Show: the Roadhouse and the Corkyard "adjacent to Ariat Arena" sit on the arena's own pin.
        simmons = 'Simmons Bank Plaza, adjacent to Ariat Arena'
        data = {'name': 'Stock Show', 'address': '3401 W Lancaster Ave, Fort Worth, TX',
                'locations': [{'name': 'Ariat Arena', 'address': '1911 Montgomery St, Fort Worth, TX'},
                              {'name': 'Busch Light Roadhouse', 'address': simmons},
                              {'name': 'The Corkyard', 'address': simmons}]}
        self.enrich(data, {'3401 w lancaster': (32.7470, -97.3680), '1911 montgomery': (32.7410, -97.3690),
                           'simmons bank': (32.7290, -97.3660)}, {'ariat arena': (32.7410, -97.3690)})
        self.assertEqual([loc['latitude'] for loc in data['locations']], [32.7410] * 3)

    def test_a_hotel_named_after_the_city_is_not_the_venue(self):
        # Lone Star: "Aloft Fort Worth Downtown" at "Fort Worth, TX" pulled the event pin and Bowie House lost its own.
        data = {'name': 'Lone Star Film Festival', 'address': 'Fort Worth, TX',
                'locations': [{'name': 'Bowie House', 'address': '3700 Camp Bowie Blvd, Fort Worth, TX 76107'},
                              {'name': 'Aloft Fort Worth Downtown', 'address': 'Fort Worth, TX'}]}
        self.enrich(data, {'3700 camp bowie': (32.7505, -97.3700), 'fort worth': (32.7555, -97.3308)},
                    {'aloft': (32.7545, -97.3335)}, precision={'fort worth': 'city'})
        self.assertEqual(data['locations'][0]['latitude'], 32.7505)
        self.assertNotEqual(data['address'], 'Aloft Fort Worth Downtown')

    def test_several_spot_amenities_get_no_single_pin(self):
        data = {'name': 'Peach Festival', 'address': '1 Courthouse Square, Weatherford, TX',
                'locations': [{'name': 'Porta-Johns', 'description': 'Five spots around the square.'}]}
        self.enrich(data, {'1 courthouse': (32.7593, -97.7975)}, {'porta': (32.7570, -97.8020)},
                    area='Weatherford, TX')
        self.assertIsNone(data['locations'][0]['latitude'])


class DateTextTests(TestCase):
    first, last = date(2026, 7, 11), date(2026, 7, 11)

    def test_past_tense_facts_keep_their_dates_and_years(self):
        text = ('The 41st festival ran Saturday, July 11, 2026 with 200 vendors. New for 2026: a second stage. The '
                'festival is Saturday, July 11, 8 AM to 4 PM.')
        self.assertEqual(rewrite(text, self.first, self.last, 364, 2026, 2027, 'Parker County Peach Festival 2026'),
                         text.replace('festival is Saturday, July 11', 'festival is Saturday, July 10'))
        self.assertEqual(rewrite('2026 gala honorees: Kara Killmer.', self.first, self.last, 364, 2026, 2027,
                                 'Lone Star Film Festival 2026'), '2026 gala honorees: Kara Killmer.')

    def test_the_year_changes_in_the_name_and_right_after_it(self):
        self.assertEqual(rewrite('Parker County Peach Festival 2026', self.first, self.last, 364, 2026, 2027, True),
                         'Parker County Peach Festival 2027')
        self.assertEqual(rewrite('Welcome to Mayfest 2026!', self.first, self.last, 364, 2026, 2027, 'Mayfest 2026'),
                         'Welcome to Mayfest 2027!')

    def test_numeric_dates_move(self):
        first, last = date(2026, 10, 22), date(2026, 10, 25)
        self.assertEqual(rewrite('Saturday, 10/24, 11:00 AM', first, last, 364), 'Saturday, 10/23, 11:00 AM')
        self.assertEqual(rewrite('Open 24/7; 1/2 price', first, last, 364), 'Open 24/7; 1/2 price')


class ItemTimeTests(TestCase):
    def test_a_time_only_start_with_a_day_keeps_its_time(self):
        # Cowtown: the expo's day and clock times came apart and both items became "time to be confirmed".
        start, tbc = diff.item_start({'start_time': '10:00', 'day': '2027-02-26'}, CHI)
        self.assertEqual((start.replace(tzinfo=None), tbc), (datetime(2027, 2, 26, 10, 0), False))
        start, tbc = diff.item_start({'start_time': '6:00 AM', 'day': '2027-02-27'}, CHI)
        self.assertEqual(start.hour, 6)
        self.assertEqual(diff.item_end({'end_time': '5:00 PM'}, CHI, start).hour, 17)

    def test_a_day_in_words_is_a_day(self):
        # Christmas Capital: "December 2, 2027" dropped the item at save.
        self.assertEqual(diff.parse_day('December 2, 2027'), date(2027, 12, 2))
        self.assertEqual(diff.parse_day('Dec 7, 2027'), date(2027, 12, 7))
        self.assertEqual(diff.parse_day('Thursday, December 2nd, 2027'), date(2027, 12, 2))
        self.assertIsNone(diff.parse_day('every weekend'))

    def test_a_morning_time_before_an_evening_opening_is_read_as_pm(self):
        # Art in the Square's DJ at 06:00 on a day that opens at 16:00.
        hours = [(datetime(2027, 4, 23, 16, 0, tzinfo=CHI), datetime(2027, 4, 23, 22, 30, tzinfo=CHI))]
        start, end = datetime(2027, 4, 23, 6, 0, tzinfo=CHI), datetime(2027, 4, 23, 8, 0, tzinfo=CHI)
        self.assertEqual(diff.am_pm_fix(start, end, hours), (datetime(2027, 4, 23, 18, 0, tzinfo=CHI),
                                                             datetime(2027, 4, 23, 20, 0, tzinfo=CHI)))
        self.assertIsNone(diff.am_pm_fix(datetime(2027, 4, 23, 17, 0, tzinfo=CHI), None, hours))
        self.assertIsNone(diff.am_pm_fix(datetime(2027, 4, 23, 11, 0, tzinfo=CHI), None, hours))  # 23:00: closed

    def test_an_item_without_a_day_is_left_out_and_said(self):
        owner = User.objects.create_user('o3', 'o3@example.com', 'pw-long-enough-1')
        data = service._normalize({'name': 'Fest', 'timezone': 'America/Chicago', 'start_time': '2027-05-01T10:00:00',
                                   'schedule': [{'name': 'Parade', 'day': 'sometime'}]})
        event, notes = diff.create_event_from_extraction(data, owner, status='draft', public=False)
        self.assertEqual(event.scheduleditem_set.count(), 0)
        self.assertIn('Left out 1 schedule item with no readable day: Parade', ' '.join(notes))


class RetryTests(TestCase):
    def test_a_half_read_schedule_is_read_again(self):
        grid = [{'name': 'DAJF-2027-Schedule-Grid.pdf', 'mime': 'application/pdf'}]
        six = {'schedule': [{'name': f'Set {i}'} for i in range(6)]}
        self.assertTrue(service.needs_schedule_retry(six, '', grid, previous=12))  # job 5996: 36 → 20
        self.assertFalse(service.needs_schedule_retry(six, '', [], previous=12))
        page = '## Source: https://x.example/schedule\n\n' + ' '.join(f'{h} PM Band {h}' for h in range(1, 13))
        self.assertTrue(service.needs_schedule_retry({'schedule': [{'name': 'Band 1'}]}, page, []))

    def test_the_retry_is_given_the_places(self):
        sent = []

        def structured(*, system, content, schema, **kwargs):
            sent.append(content)
            from decimal import Decimal
            return {'schedule': []}, Decimal(0)
        data = {'locations': [{'name': 'Main Stage'}, {'name': 'Kids Stage'}], 'schedule': []}
        with mock.patch('attnd.claude.structured', structured):
            service.retry_schedule(data, '## Source: https://x.example/schedule\n\n6 PM Opening Band', [])
        self.assertIn('- Main Stage\n- Kids Stage', sent[0][0]['text'])


class FileTests(TestCase):
    def test_file_years(self):
        self.assertEqual(crawler.file_year('https://t.example/wp-content/uploads/TLF24_Schedule.pdf'), 2024)
        self.assertEqual(crawler.file_year('https://t.example/uploads/2025/03/TLF-2025-Guide.pdf'), 2025)
        self.assertIsNone(crawler.file_year('https://t.example/Festival-Map-v22.pdf'))
        self.assertIsNone(crawler.file_year('https://t.example/route66.pdf'))

    def test_an_older_editions_file_is_not_read(self):
        site = {'https://t.example/': html('Thin Line', 'Films and music.', links=[
            ('https://t.example/uploads/2025/TLF-2025-Festival-Guide.pdf', 'Festival guide'),
            ('https://t.example/uploads/TLF24_Schedule.pdf', 'Schedule')]),
            'https://t.example/uploads/2025/TLF-2025-Festival-Guide.pdf': b'%PDF-1.4 /Type /Page',
            'https://t.example/uploads/TLF24_Schedule.pdf': b'%PDF-1.4 /Type /Page'}
        run = crawler.Crawl(fetch=site_fetch(site), edition_year=2026).run(['https://t.example/'])
        self.assertEqual([a['name'] for a in run.attachments], ['TLF-2025-Festival-Guide.pdf'])
        run = crawler.Crawl(fetch=site_fetch(site), edition_year=2027).run(['https://t.example/'])
        self.assertEqual(run.attachments, [])  # both older than the 2027 edition's last one

    def test_images_once_and_a_map_behind_a_page_link(self):
        big, thumb, other = picture(2000, 1150), picture(1024, 590), picture(1200, 900, colour=(10, 10, 10))
        site = {'https://d.example/': html('Day of the Dead', 'Map and info.', links=[
            ('https://d.example/img/fest-map.png', 'Map'), ('https://d.example/img/fest-map-1024x590.png', 'Map'),
            ('https://d.example/festmap/', 'Festival map')])}
        bodies = {'https://d.example/img/fest-map.png': (big, 'image/png'),
                  'https://d.example/img/fest-map-1024x590.png': (thumb, 'image/png'),
                  'https://d.example/festmap/': (other, 'image/jpeg')}
        html_fetch = site_fetch(site)

        def fetch(url, limit, accept=None):
            if url in bodies:
                return bodies[url][0], bodies[url][1], url, 200
            return html_fetch(url, limit, accept)
        run = crawler.Crawl(fetch=fetch).run(['https://d.example/'])
        names = [a['name'] for a in run.attachments]
        self.assertEqual(sorted(names), ['fest-map.png', 'festmap'])
        self.assertIn('the same image as one already picked', ' '.join(r.get('why', '') for r in run.log))

    def test_camera_photos_and_stage_photos_are_not_schedules(self):
        self.assertLess(crawler.image_score('/s/IMG_4989.jpeg', '', True), 1)
        self.assertLess(crawler.image_score('/s/The-Artist-Part1FLAT.jpg', '', True), 1)
        self.assertLess(crawler.image_score('/s/main-stage-crowd.jpg', ''), 1)
        self.assertGreaterEqual(crawler.image_score(f'/s/{date.today().year}OnlineMap.jpg', ''), 1)

    def test_a_script_shell_is_named_and_low_value_slugs_are_capped(self):
        site = {'https://m.example/': html('MAIN ST', 'April 2027 on Main Street.', links=[
            ('https://m.example/entertainers/', 'Entertainers'), ('https://m.example/past-honorees', 'Honorees'),
            ('https://m.example/film-camps', 'Camps')]),
            'https://m.example/entertainers/': b'<html><body><nav><a href="/">Home</a></nav><div id="app"></div>'
                                               b'<script src="/w.js"></script></body></html>',
            'https://m.example/past-honorees': html('Honorees', 'Past honorees.'),
            'https://m.example/film-camps': html('Camps', 'Summer camps.')}
        run = crawler.Crawl(fetch=site_fetch(site)).run(['https://m.example/'])
        self.assertIn('a script on /entertainers/', run.summary()['not_read'])
        self.assertEqual(crawler.page_priority('https://m.example/past-honorees'), crawler.PRI_LOW)
        self.assertEqual(crawler.page_priority('https://m.example/film-camps'), crawler.PRI_LOW)

    def test_an_accessible_grounds_note_is_not_a_place(self):
        data = {'locations': [], 'context': {'amenities': [
            {'kind': 'accessible_entrance', 'name': 'Accessible fairgrounds', 'note': 'Paved paths.'},
            {'kind': 'accessible_entrance', 'name': 'ADA entrance at Gate 3', 'note': ''}]}}
        self.assertEqual(service.places_from_amenities(data), 1)
        self.assertEqual(data['locations'][0]['name'], 'ADA entrance at Gate 3')


class ScorecardTests(TestCase):
    def test_the_round_3_scorecard(self):
        from prospects.eval_fixtures_round3 import FIXTURES
        owner = User.objects.create_user('eval3', 'e3@example.com', 'pw-long-enough-1')
        report = import_eval.evaluate(owner, keys=[fx['key'] for fx in FIXTURES])
        self.assertEqual(report['total']['X'], 0, report)  # 35 failed checks before round 3
        self.assertGreaterEqual(report['total']['total'], 126, report)  # 105/128 before round 3
