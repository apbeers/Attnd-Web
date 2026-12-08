"""Event-creator round 5 (Dec 5, 2026), from two dev imports after round 4: a shuttle with only "Fort Worth, TX" for an
address got a made-up pin from a Places search for its name (Gallery Night), and the prospect's guessed dates read as
announced (Harvest Moon: "The next edition runs Friday, October 22, 2027 …"). No network, no AI: Google's HTTP answers
are served under the real attnd/google.py, the AI answers are recorded (prospects/eval_fixtures_round5.py)."""

from datetime import date, datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from prospects import import_eval
from prospects.eval_fixtures_round5 import DATES_UNKNOWN, GALLERY_SHUTTLE, HARVEST_ANNOUNCED, HARVEST_FACTS, \
    HARVEST_GUESS, HARVEST_NEXT
from scrape import dates, service

CHI = ZoneInfo('America/Chicago')
FW = {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'}


@override_settings(GOOGLE_PLACES_API_KEY='test-key')
class AmenityPinTests(TestCase):
    def setUp(self):
        cache.clear()

    def enrich(self, data, entries, area='Fort Worth, TX'):
        geo = import_eval.Geo({'geo': entries})
        with mock.patch('httpx.request', geo.request):
            out = service._enrich_with_places(service._normalize(data), 'test-key', area=area)
        return out, geo

    def test_amenity_names(self):
        for name in ('Gallery shuttle', 'Parking', 'Info booth', 'First aid', 'Restrooms', 'Park & Ride lot',
                     'Free shuttle stops', 'Gallery Night parking', 'Drop-off'):
            self.assertTrue(service.amenity_place(name, 'Fort Worth Gallery Night'), name)
        for name in ('Sundance Square Parking Garage', 'Kimbell Art Museum', 'Campus Theatre', 'Will Rogers Coliseum',
                     'Shuttle at Hulen Mall'):
            self.assertFalse(service.amenity_place(name, 'Fort Worth Gallery Night'), name)

    def test_a_city_only_shuttle_is_not_searched_and_stays_unpinned(self):
        # Gallery Night (dev event 200): pinned 1.6 km off from "Fort Worth, TX" by a search for its name.
        out, geo = self.enrich({'name': 'Fort Worth Gallery Night', 'address': 'Fort Worth, TX',
                                'locations': [{'name': 'Gallery shuttle', 'address': 'Fort Worth, TX',
                                               'category': 'Shuttle'},
                                              {'name': 'Info booth', 'address': ''}]},
                               [{'q': ['gallery shuttle'], 'only': 'places', 'pin': [32.7415, -97.3278]},
                                {'q': ['info booth'], 'only': 'places', 'pin': [32.7500, -97.3300]}, FW])
        self.assertFalse([q for kind, q in geo.queries if kind == 'places' and ('shuttle' in q.lower()
                                                                               or 'booth' in q.lower())])
        self.assertEqual([loc['latitude'] for loc in out['locations']], [None, None])
        self.assertIn('Left Gallery shuttle, Info booth unpinned', ' '.join(out['geo_notes']))

    def test_a_real_venue_with_a_city_only_address_is_still_searched(self):
        out, geo = self.enrich({'name': 'Fort Worth Gallery Night', 'address': 'Fort Worth, TX',
                                'locations': [{'name': 'Kimbell Art Museum', 'address': 'Fort Worth, TX'}]},
                               [{'q': ['kimbell art museum'], 'only': 'places', 'pin': [32.7487, -97.3650]}, FW])
        self.assertIn('places', [kind for kind, q in geo.queries if 'kimbell' in q.lower()])
        self.assertEqual(out['locations'][0]['latitude'], 32.7487)

    def test_grounds_amenities_still_take_the_event_pin(self):
        # Mayfest (round 4): no address at a single venue = its grounds; the shuttle isn't searched either way.
        out, geo = self.enrich({'name': 'Mayfest', 'address': 'Trinity Park, 2401 University Dr, Fort Worth, TX',
                                'locations': [{'name': 'Mayfest shuttle', 'address': ''}]},
                               [{'q': ['2401 university'], 'pin': [32.7383, -97.3591]}])
        self.assertEqual((out['locations'][0]['latitude'], out['locations'][0]['longitude']), (32.7383, -97.3591))
        self.assertFalse([q for kind, q in geo.queries if kind == 'places' and 'shuttle' in q.lower()])

    def test_the_gallery_night_import_spends_no_search_on_its_shuttle(self):
        owner = User.objects.create_user('r5a', 'r5a@example.com', 'pw-long-enough-1')
        result = import_eval.run(GALLERY_SHUTTLE, owner)
        self.assertIsNone(result['event'].location_set.get(name='Gallery shuttle').latitude)
        self.assertFalse([q for kind, q in result['geo'].queries if kind == 'places' and 'gallery shuttle' in q.lower()])
        self.assertIn('Left Gallery shuttle unpinned', result['job'].result['notes'])


class UnannounceTests(TestCase):
    """scrape.dates: the guessed dates are never said as fact; the past edition's facts keep theirs."""
    LINE = dates.not_announced(2027, dates.usually(date(2026, 10, 23)))
    GUESS = [(date(2027, 10, 22), date(2027, 10, 24), dates.GUESS_WINDOW),
             (date(2026, 10, 23), date(2026, 10, 25), dates.WINDOW)]

    def test_usually_comes_from_the_past_editions_part_of_the_month(self):
        self.assertEqual(self.LINE, "2027 dates aren't announced yet; usually late October.")
        self.assertEqual(dates.usually(date(2026, 7, 11)), 'mid-July')
        self.assertEqual(dates.usually(date(2026, 4, 3)), 'early April')
        self.assertEqual(dates.not_announced(2027), "2027 dates aren't announced yet.")

    def test_a_sentence_giving_the_guess_says_it_isnt_announced(self):
        text = ('An annual autumn arts festival. The next edition runs Friday, October 22, 2027 to Sunday, October 24, '
                '2027.')
        self.assertEqual(dates.unannounce(text, self.GUESS[:1], self.LINE),
                         f'An annual autumn arts festival. {self.LINE}')

    def test_past_tense_facts_and_times_are_kept(self):
        text = ('Harvest Moon returns October 23-25 to the square. The 2026 festival ran Friday, October 23, 2026 with '
                '90 artists. Open Saturday, October 24, 10 AM-6 PM. Sunday, Oct 25 is the last day.')
        self.assertEqual(dates.unannounce(text, self.GUESS, self.LINE),
                         f'{self.LINE} The 2026 festival ran Friday, October 23, 2026 with 90 artists. Open Saturday, '
                         '10 AM-6 PM.')
        self.assertEqual(dates.unannounce('Saturday, 10/24, 11:00 AM to 9:00 PM.', self.GUESS, self.LINE),
                         'Saturday, 11:00 AM to 9:00 PM.')
        self.assertEqual(dates.unannounce({'faq': [{'a': 'Free entry.'}]}, self.GUESS, self.LINE),
                         {'faq': [{'a': 'Free entry.'}]})


class EstimatedDatesTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('r5', 'r5@example.com', 'pw-long-enough-1', is_staff=True)

    def text(self, event):
        return import_eval.attendee_text(event)

    def test_the_guess_is_kept_marked_and_never_said_as_fact(self):
        from console.components.catalog_chat import event_status_line
        from platform_admin.jobs import _source_view
        from scrape.jobs import import_dates_estimated
        result = import_eval.run(HARVEST_GUESS, self.owner)
        event, job = result['event'], result['job']
        self.assertEqual(event.start_time.astimezone(CHI).date(), date(2027, 10, 22))
        self.assertEqual(event.end_time.astimezone(CHI).date(), date(2027, 10, 24))
        self.assertFalse(event.dates_unknown)
        line = "2027 dates aren't announced yet; usually late October."
        self.assertEqual(event.description, f'{line} The 2026 festival ran with 90 artists.')
        for guessed in ('October 22', 'October 23', 'October 24', 'Oct 22'):
            self.assertNotIn(guessed, self.text(event))
        self.assertIn('The 2026 festival ran with 90 artists', event.description)
        estimate = job.result['dates_estimated']
        self.assertEqual((estimate['start'], estimate['end'], estimate['usually']),
                         ('2027-10-22', '2027-10-24', 'late October'))
        label = ('Dates not announced yet (estimated): Friday, October 22, 2027 to Sunday, October 24, 2027; usually '
                 'late October.')
        self.assertEqual(estimate['label'], label)
        self.assertIn(label, job.result['notes'])
        self.assertIn('Dates not announced yet (estimated)', job.result['dates_note'])
        # The staff job page, the overview's status line (console and MCP): while the event is on the guess.
        self.assertEqual(_source_view('ingest', job)['dates_estimated'], label)
        self.assertEqual(import_dates_estimated(event), label)
        self.assertEqual(event_status_line(self.owner, event=event)['import_dates'], label)
        event.start_time = datetime(2027, 10, 29, 10, tzinfo=CHI)  # someone set the announced dates
        event.save()
        event.refresh_from_db()
        self.assertEqual(import_dates_estimated(event), '')

    def test_the_prospects_details_only(self):
        # Dev event 199: "The next edition runs Friday, October 22, 2027 to Sunday, October 24, 2027."
        result = import_eval.run(HARVEST_FACTS, self.owner)
        event = result['event']
        self.assertEqual(event.description, "An annual autumn arts festival on Granbury's historic square. 2027 dates "
                                            "aren't announced yet.")
        self.assertEqual(event.start_time.astimezone(CHI).date(), date(2027, 10, 22))
        self.assertEqual(result['job'].result['dates_estimated']['usually'], '')  # no past edition to go by

    def test_dates_a_page_announces_read_as_fact(self):
        for fx, said in ((HARVEST_ANNOUNCED, 'October 22-24, 2027'), (HARVEST_NEXT, 'October 22-24')):
            result = import_eval.run(fx, self.owner)
            self.assertNotIn('dates_estimated', result['job'].result, fx['key'])
            self.assertIn(said, result['event'].description)
            self.assertNotIn("aren't announced", self.text(result['event']))

    def test_no_date_anywhere_stays_unknown(self):
        from scrape.jobs import import_dates_estimated
        result = import_eval.run(DATES_UNKNOWN, self.owner)
        self.assertTrue(result['event'].dates_unknown)
        self.assertTrue(result['job'].result['dates_unknown'])
        self.assertNotIn('dates_estimated', result['job'].result)
        self.assertEqual(import_dates_estimated(result['event']), '')

    def test_the_instructions_call_the_prospects_dates_an_estimate(self):
        from prospects.models import Prospect
        from prospects.testing import facts, instructions
        prospect = Prospect(name='Harvest Moon', start_date=date(2027, 10, 22), end_date=date(2027, 10, 24))
        self.assertIn('estimate', instructions(prospect))
        self.assertIn('Never write Attnd', instructions(prospect))
        self.assertIn('Dates (next edition, estimated)', facts(prospect))


class ScorecardTests(TestCase):
    def test_the_round_5_scorecard(self):
        from prospects.eval_fixtures_round5 import FIXTURES
        owner = User.objects.create_user('eval5', 'e5@example.com', 'pw-long-enough-1')
        report = import_eval.evaluate(owner, keys=[fx['key'] for fx in FIXTURES])
        self.assertEqual(report['total']['X'], 0, report)  # 16 failed checks before round 5
        self.assertEqual(report['total']['total'], 48, report)
