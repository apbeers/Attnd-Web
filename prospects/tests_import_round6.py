"""Event-creator round 6 (Dec 13, 2026), from Third Thursday (production prospect 34, event 238; thirdthursdayftw.org):
a bi-monthly art crawl whose site shows the past edition and no next date. No network, no AI: its real pages are
served to the crawler, the AI answer is recorded (prospects/eval_fixtures_round6.py), Google answers from a
gazetteer under attnd/google.py."""

import os
from datetime import date
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase

from prospects import import_eval
from prospects.eval_fixtures_round6 import LINE, THIRD_THURSDAY, THIRD_THURSDAY_GUESS, THIRD_THURSDAY_WORDS
from scrape import dates, edition, service

CHI = ZoneInfo('America/Chicago')
DEC_13 = date(2026, 12, 13)


class RecurrenceTests(TestCase):
    """scrape.edition: the rhythm a source states, and the next edition it gives."""

    def test_third_thursdays_words(self):
        rule = edition.from_text('Third Thursday', 'A free, casual community art crawl taking place every-other-month.')
        self.assertEqual(rule, edition.Rule('every_other_month', 3, 3))
        self.assertEqual(rule.describe(), 'it runs every other month, on the third Thursday')
        self.assertEqual(edition.next_after(rule, date(2026, 11, 19), DEC_13), date(2027, 1, 21))

    def test_the_extractions_rule_wins_and_words_fill_its_gaps(self):
        data = {'name': 'Third Thursday', 'description': 'An art crawl.',
                'edition': {'recurrence': {'frequency': 'every_other_month', 'weekday': 'thursday', 'ordinal': '',
                                           'evidence': 'every-other-month'}}}
        self.assertEqual(edition.of(data), edition.Rule('every_other_month', 3, 3))
        data['edition']['recurrence']['frequency'] = 'none'
        self.assertEqual(edition.of(data), edition.Rule('monthly', 3, 3))  # "Third Thursday" alone: every month

    def test_other_rhythms(self):
        self.assertEqual(edition.next_after(edition.from_text('First Friday art walk, monthly'), None, DEC_13),
                         date(2027, 1, 1))
        self.assertEqual(edition.next_after(edition.from_text('Live music every Friday'), None, DEC_13),
                         date(2026, 12, 18))
        self.assertEqual(edition.next_after(edition.Rule('biweekly', 5), date(2026, 11, 28), DEC_13),
                         date(2026, 12, 26))
        self.assertEqual(edition.next_after(edition.Rule('quarterly', 5, -1), date(2026, 9, 26), DEC_13),
                         date(2026, 12, 26))
        annual = edition.from_text('An annual fair on the third Saturday in October')
        self.assertEqual(edition.next_after(annual, date(2026, 10, 17), DEC_13), date(2027, 10, 16))
        self.assertEqual(annual.describe(10), 'it runs every year, on the third Saturday of October')

    def test_no_rhythm_places_nothing(self):
        for text, last in (('An annual arts festival', date(2026, 10, 23)), ('Every other month', date(2026, 11, 19)),
                           ('Third Thursday, every other month', None), ('A street festival', None)):
            self.assertIsNone(edition.next_after(edition.from_text(text), last, DEC_13), text)

    def test_the_line_says_the_rhythm_and_usually_only_for_an_annual_event(self):
        self.assertEqual(dates.not_announced(2027, runs='it runs every other month, on the third Thursday'), LINE)
        self.assertEqual(dates.not_announced(2027, 'mid-November'), "2027 dates aren't announced yet; usually "
                                                                    "mid-November.")


class LineupTests(TestCase):
    def test_a_venues_edition_artist_leaves_its_description(self):
        lineup = [{'name': 'Enchanted Cottage', 'role': 'artist'}]
        self.assertEqual(edition.strip_lineup('Our Taphouse is a participating Third Thursday venue on Bryan Ave, '
                                              'hosting artist Enchanted Cottage.', lineup),
                         'Our Taphouse is a participating Third Thursday venue on Bryan Ave.')
        self.assertEqual(edition.strip_lineup('A taproom. On November 19, 2026 it hosted Enchanted Cottage.', lineup),
                         'A taproom.')
        exhibit = [{'name': 'No Signature Required', 'role': 'exhibit'}]
        self.assertEqual(edition.strip_lineup('Gallery 440 is a Third Thursday venue on S Main St featuring the "No '
                                              'Signature Required" exhibit.', exhibit),
                         'Gallery 440 is a Third Thursday venue on S Main St.')
        self.assertEqual(edition.lineup_line(lineup + exhibit, 'November 19, 2026'),
                         'Hosted at the November 19, 2026 edition: artist Enchanted Cottage, exhibit No Signature '
                         'Required.')

    def test_a_name_in_the_places_own_name_stays(self):
        text = 'Robert Kelly, Artist, is a venue showing the work of Robert Kelly.'
        self.assertEqual(edition.strip_lineup(text, [{'name': 'Robert Kelly', 'role': 'artist'}],
                                              'Robert Kelly, Artist'), text)

    def test_the_label_is_past_tense_so_dates_never_move_or_unannounce_it(self):
        line = edition.lineup_line([{'name': 'Enchanted Cottage', 'role': 'artist'}], 'November 19, 2026')
        self.assertEqual(dates.rewrite(line, date(2026, 11, 19), date(2026, 11, 19), 63, name='Third Thursday'), line)
        self.assertEqual(dates.unannounce(line, [(date(2026, 11, 19), date(2026, 11, 19), dates.WINDOW)], LINE), line)


class AreaPlaceTests(TestCase):
    def test_area_wide_parking_stays_unpinned_and_is_said(self):
        from django.core.cache import cache
        from django.test import override_settings
        cache.clear()
        geo = import_eval.Geo({'geo': [{'q': ['south main village'], 'pin': [32.7360, -97.3260],
                                        'precision': 'street'},
                                       {'q': ['1001 bryan'], 'only': 'geocode', 'pin': [32.7341, -97.3249]}]})
        data = {'name': 'Third Thursday', 'address': 'South Main Village, S Main St, Fort Worth, TX 76104',
                'locations': [{'name': 'Our Taphouse', 'address': '1001 Bryan Ave, Fort Worth, TX'},
                              {'name': 'Free parking throughout South Main Village',
                               'address': 'South Main Village, Fort Worth, TX', 'category': 'Parking'}]}
        with override_settings(GOOGLE_PLACES_API_KEY='test-key'), mock.patch('httpx.request', geo.request):
            out = service._enrich_with_places(service._normalize(data), 'test-key', area='Fort Worth, TX')
        self.assertIsNone(out['locations'][1]['latitude'])
        self.assertIn('Left Free parking throughout South Main Village unpinned: it is spread over several spots or '
                      "the whole area, not one place (the apps show it at the event's pin).", out['geo_notes'])
        self.assertNotIn('_multi_spot', out['locations'][1])

    def test_near_southside_is_a_district_not_a_landmark(self):
        # Dev event 305: the parking's address "South Main Village, Near Southside, Fort Worth, TX" was searched as
        # "near Southside" and pinned on whatever that found.
        self.assertEqual(service.landmark_of('South Main Village, Near Southside, Fort Worth, TX'), '')
        self.assertEqual(service.landmark_of("Near Southside's South Main Village"), '')
        self.assertEqual(service.landmark_of('Booth 4, near Lululemon'), 'Lululemon')
        self.assertEqual(service.landmark_of('Lot near the North Gate'), 'North Gate')
        from django.core.cache import cache
        from django.test import override_settings
        cache.clear()
        geo = import_eval.Geo({'geo': [{'q': ['southside'], 'only': 'places', 'pin': [32.7426, -97.3258]},
                                       {'q': ['south main village'], 'pin': [32.7360, -97.3260],
                                        'precision': 'street'},
                                       {'q': ['1001 bryan'], 'only': 'geocode', 'pin': [32.7341, -97.3249]}]})
        address = 'South Main Village, Near Southside, Fort Worth, TX'
        data = {'name': 'Third Thursday', 'address': address,
                'locations': [{'name': 'Our Taphouse', 'address': '1001 Bryan Ave, Fort Worth, TX'},
                              {'name': 'Free parking throughout South Main Village', 'address': address,
                               'category': 'Parking'}]}
        with override_settings(GOOGLE_PLACES_API_KEY='test-key'), mock.patch('httpx.request', geo.request):
            out = service._enrich_with_places(service._normalize(data), 'test-key', area='Fort Worth, TX')
        self.assertIsNone(out['locations'][1]['latitude'])
        self.assertIn('Left Free parking throughout South Main Village unpinned', ' '.join(out['geo_notes']))


class ThirdThursdayTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('r6', 'r6@example.com', 'pw-long-enough-1', is_staff=True)

    def check(self, fx):
        result = import_eval.run(fx, self.owner)
        row = import_eval.score({**fx, '_job_result': result['job'].result or {},
                                 '_geo_queries': result['geo'].queries}, result)
        self.assertEqual((row['total'], row['X']), (8, 0), row['notes'])
        return result

    def test_no_announced_date_gets_the_next_one_from_the_rhythm(self):
        from prospects.models import Prospect
        from prospects.testing import estimated_label
        result = self.check(THIRD_THURSDAY)
        event, job = result['event'], result['job']
        self.assertFalse(event.dates_unknown)
        self.assertEqual(event.start_time.astimezone(CHI).isoformat(), '2027-01-21T17:00:00-06:00')
        self.assertEqual(event.end_time.astimezone(CHI).isoformat(), '2027-01-21T20:00:00-06:00')
        prospect = Prospect.objects.get(event=event)
        self.assertEqual((prospect.start_date, prospect.end_date), (date(2027, 1, 21), date(2027, 1, 21)))
        self.assertIn("Dates estimated from the website's rhythm (it runs every other month, on the third Thursday) "
                      'after the last edition (Thursday, November 19, 2026): Thursday, January 21, 2027',
                      ' '.join(prospect.activity.values_list('text', flat=True)))
        estimate = job.result['dates_estimated']
        self.assertEqual(estimate['recurrence'], 'it runs every other month, on the third Thursday')
        self.assertEqual(estimate['usually'], '')
        self.assertEqual(estimated_label(estimate), 'Dates not announced yet (estimated): Thursday, January 21, '
                                                    '2027; it runs every other month, on the third Thursday.')
        self.assertTrue(event.description.endswith(LINE))
        self.assertNotIn('usually', import_eval.attendee_text(event))
        # The line is the event's, said once in its description and once in its assistant context: production had it
        # in all 26 places' details too.
        self.assertEqual(import_eval.attendee_text(event).count("dates aren't announced"), 2)
        self.assertTrue(event.context['about'].endswith(LINE))
        for loc in event.location_set.all():
            self.assertNotIn("aren't announced", f'{loc.description} {loc.snippet} {loc.context}', loc.name)

    def test_the_venues_say_what_they_are_and_their_november_artists_are_labelled(self):
        event = self.check(THIRD_THURSDAY)['event']
        taphouse = event.location_set.get(name='Our Taphouse')
        self.assertEqual(taphouse.description, 'Our Taphouse is a participating Third Thursday venue on Bryan Ave.')
        self.assertEqual(taphouse.snippet, 'Venue on Third Thursday.')
        self.assertEqual(taphouse.context['about'], 'Hosted at the November 19, 2026 edition: artist Enchanted '
                                                    'Cottage.')
        # A description that only named the artist falls back to the snippet, never empty (dev event 307).
        self.assertEqual(event.location_set.get(name='The Vickery').description, 'Venue on W Vickery Blvd.')
        for loc in event.location_set.filter(category='Venue').exclude(name='Robert Kelly, Artist'):
            self.assertNotIn('hosting', f'{loc.description} {loc.snippet}'.lower(), loc.name)
        self.assertIn('labelled with that edition', self.check(THIRD_THURSDAY)['job'].result['notes'])

    def test_the_carried_over_schedule_names_its_edition_by_date(self):
        # Dev event 306: 23 "<artist> at <venue>" items read "From the 2026 schedule", one of six editions that year.
        item = self.check(THIRD_THURSDAY)['event'].scheduleditem_set.get()
        self.assertTrue(item.description.startswith("From the November 19, 2026 edition; the next edition's lineup "
                                                     "isn't out yet."), item.description)

    def test_the_prospects_guess_says_the_rhythm(self):
        result = self.check(THIRD_THURSDAY_GUESS)
        self.assertEqual(result['job'].result['dates_estimated']['line'], LINE)

    def test_an_answer_without_recurrence_still_has_the_rhythm_from_the_words(self):
        self.check(THIRD_THURSDAY_WORDS)

    def test_the_real_pages_were_read(self):
        result = import_eval.run(THIRD_THURSDAY, self.owner)
        read = [url for url, _ in result['web'].requests]
        self.assertIn('https://thirdthursdayftw.org/venue-info', read)
        self.assertIn('STAY TUNED FOR 2027 SCHEDULE', THIRD_THURSDAY['site']['https://thirdthursdayftw.org/']['body'])


class CoverThreadTests(TestCase):
    """events.covers.schedule: a one-off dyno (where Third Thursday's import ran) waits for the cover."""

    def started(self, dyno):
        from django.test import override_settings

        from events import covers
        with override_settings(EVENT_COVERS_IN_TESTS=True), mock.patch.dict(os.environ, {'DYNO': dyno}), \
                mock.patch('threading.Thread') as thread:
            covers.schedule(1, delay=0)
        return thread.call_args.kwargs

    def test_daemon_only_in_long_lived_dynos(self):
        self.assertFalse(self.started('run.2212')['daemon'])
        self.assertFalse(self.started('scheduler.3217')['daemon'])
        self.assertTrue(self.started('web.1')['daemon'])


class CoverRetryTests(TestCase):
    """events.covers: an image model that refuses (production's catch-up at 21:01: OpenAI's 429) is looked at again
    later, not taken for "no cover"."""

    def test_a_failed_ai_picture_is_retried(self):
        from datetime import timedelta

        from django.test import override_settings
        from django.utils import timezone

        from events import covers
        from events.models import Event
        from prospects.models import Prospect
        owner = User.objects.create_user('r6c', 'r6c@example.com', 'pw-long-enough-1')
        event = Event.objects.create(name='Third Thursday', event_code='TTCOV1', user=owner, testing_only=True,
                                     status=Event.STATUS_PUBLISHED, timezone='America/Chicago',
                                     start_time=timezone.now(), created_at=timezone.now() - timedelta(hours=1))
        Prospect.objects.create(name='Third Thursday', event=event)
        with override_settings(OPENAI_API_KEY='test'), \
                mock.patch('events.covers.from_wikimedia', return_value=(None, '', covers.Decimal(0))), \
                mock.patch('attnd.ai.generate_image', side_effect=RuntimeError('429 Too Many Requests')):
            self.assertEqual(covers.ensure(event), 'none')
        event.refresh_from_db()
        self.assertEqual(event.cover_source, covers.RETRY)
        self.assertNotIn(event, covers.due())
        Event.objects.filter(pk=event.pk).update(cover_checked_at=timezone.now() - timedelta(hours=7))
        self.assertEqual([e.pk for e in covers.due()], [event.pk])


class ScorecardTests(TestCase):
    def test_the_round_6_scorecard(self):
        from prospects.eval_fixtures_round6 import FIXTURES
        owner = User.objects.create_user('eval6', 'e6@example.com', 'pw-long-enough-1')
        report = import_eval.evaluate(owner, keys=[fx['key'] for fx in FIXTURES])
        self.assertEqual(report['total']['X'], 0, report)
        self.assertEqual(report['total']['total'], 24, report)
