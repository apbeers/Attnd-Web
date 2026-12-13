"""The DEMO event as the apps' live integration tests see it.

The iOS, Android and web live suites (live_tests/) assert these facts against the real dev and production
servers. This test checks that load_demo_event still produces exactly them, so the generator and the
shared spec can't drift apart: change both (and the app suites) together.
"""
import json
from datetime import datetime, timedelta
from io import StringIO

from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from events.models import Event

LOCATION_NAMES = {
    'Main Stage', 'Trinity Stage', 'Panther Island Pavilion', 'Chef Demo Kitchen', 'Taco Row', 'BBQ Pit Lane',
    'Sweet Spot', 'Craft Beer Garden', 'Lemonade Stand', 'Makers Market', 'Kids Zone', 'First Aid', 'Info Booth',
    'Restrooms North', 'Restrooms South', 'Rideshare Pickup', 'Overflow Parking', 'Roaming Mariachi',
}
CATEGORIES = {'Stage', 'Food', 'Drinks', 'Vendor', 'Family', 'Services', 'Parking'}
SENT_TITLES = {'Welcome!', 'Taco Row is open', 'Shade & water', 'Set time change'}


@override_settings(API_KEY='demo-facts-key')
class DemoEventFactsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('load_demo_event', '--devices', '3', stdout=StringIO())

    def api(self, path, **params):
        resp = Client().get(path, params, secure=True, HTTP_AUTHORIZATION='Bearer demo-facts-key')
        self.assertEqual(resp.status_code, 200, path)
        return resp.json()

    def test_lookup_any_case(self):
        ids = {self.api('/api/v2/events/lookup/', q=q)['event']['id'] for q in ('DEMO', 'demo', ' Demo ')}
        self.assertEqual(len(ids), 1)

    def test_bundle_matches_the_shared_spec(self):
        event_id = self.api('/api/v2/events/lookup/', q='DEMO')['event']['id']
        b = self.api(f'/api/v2/events/{event_id}/bundle/')
        ev = b['event']
        self.assertEqual(ev['event_code'], 'DEMO')
        self.assertEqual(ev['name'], 'Demo: Fort Worth Food & Music Festival')
        self.assertEqual(ev['timezone'], 'America/Chicago')
        self.assertEqual(ev['status'], 'published')
        self.assertIs(ev['paid'], True)
        self.assertIs(ev['is_demo'], False)
        self.assertEqual(ev['address'], 'Panther Island, Fort Worth, TX 76102')
        self.assertAlmostEqual(ev['latitude'], 32.7495, delta=0.001)
        self.assertAlmostEqual(ev['longitude'], -97.3316, delta=0.001)
        now = timezone.now()
        self.assertLessEqual(datetime.fromisoformat(ev['start_time']), now)
        self.assertGreaterEqual(datetime.fromisoformat(ev['end_time']), now)
        self.assertIsInstance(b['content_version'], int)
        self.assertGreaterEqual(b['content_version'], 1)

        display = b['display']
        self.assertEqual(display['resolved_preset'], 'festival')
        self.assertEqual(display['secondary_pane'], 'now_next')
        self.assertLessEqual({'map', 'locations', 'schedule', 'notifications'}, set(display['tabs']))

        locs = b['locations']
        self.assertEqual(len(locs), 18)
        self.assertEqual({l['name'] for l in locs}, LOCATION_NAMES)
        self.assertEqual({l['category'] for l in locs}, CATEGORIES)
        pinned = [l for l in locs if l['latitude'] is not None and l['longitude'] is not None]
        self.assertEqual(len(pinned), 17)
        for l in pinned:
            self.assertAlmostEqual(l['latitude'], 32.7495, delta=0.01, msg=l['name'])
            self.assertAlmostEqual(l['longitude'], -97.3316, delta=0.01, msg=l['name'])
        mariachi = next(l for l in locs if l['name'] == 'Roaming Mariachi')
        self.assertEqual(mariachi['category'], 'Stage')
        self.assertIsNone(mariachi['latitude'])
        self.assertIsNone(mariachi['longitude'])
        main = next(l for l in locs if l['name'] == 'Main Stage')
        self.assertEqual(main['category'], 'Stage')
        self.assertEqual(main['snippet'], 'Headliners every night')
        self.assertTrue(main['description'].startswith('The big one: headliners each night'))

        # API-010: tags. Lower case, 2-6 on everything; one vocabulary across the event.
        self.assertEqual(main['tags'], ['live music', 'headliners', 'free'])
        for thing in locs + b['schedule']:
            self.assertTrue(2 <= len(thing['tags']) <= 6, thing['name'])
            self.assertTrue(all(t == t.lower() for t in thing['tags']), thing['name'])
        self.assertEqual({l['name'] for l in locs if 'live music' in l['tags']},
                         {'Main Stage', 'Trinity Stage', 'Panther Island Pavilion', 'Roaming Mariachi'})
        self.assertEqual({l['name'] for l in locs if 'food' in l['tags']},
                         {'Chef Demo Kitchen', 'Taco Row', 'BBQ Pit Lane', 'Sweet Spot'})

        items = b['schedule']
        self.assertEqual(len(items), 51)
        general = [i for i in items if i['location_id'] is None]
        self.assertEqual(sorted(i['name'] for i in general), ['Gates open', 'Gates open', 'Opening ceremony'])
        self.assertTrue(all(i['tags'] == ['general', 'free'] for i in general))
        stages = {'Main Stage', 'Trinity Stage', 'Panther Island Pavilion'}
        music = [i for i in items if 'live music' in i['tags']]
        self.assertEqual(len(music), 36)
        self.assertTrue(all(i['location_name'] in stages for i in music))
        demos = [i for i in items if {'food', 'demo'} & set(i['tags'])]
        self.assertEqual(len(demos), 9)
        self.assertTrue(all(i['location_name'] == 'Chef Demo Kitchen' and {'food', 'demo'} <= set(i['tags'])
                            for i in demos))
        kids = [i for i in items if i['name'] == 'Face painting & games']
        self.assertEqual(len(kids), 3)
        self.assertTrue(all(i['location_name'] == 'Kids Zone' and {'family', 'kid-friendly'} <= set(i['tags'])
                            for i in kids))
        for i in items:
            self.assertLess(datetime.fromisoformat(i['start_time']), datetime.fromisoformat(i['end_time']), i['name'])
        self.assertTrue(any(datetime.fromisoformat(i['end_time']) > now for i in items))  # now/next not empty

        self.assertEqual({n['title'] for n in b['notifications']}, SENT_TITLES)
        self.assertEqual(len(b['notifications']), 4)
        # API-011: the set time change went out as urgent, the others as normal.
        self.assertEqual({n['title'] for n in b['notifications'] if n['priority'] == 'urgent'}, {'Set time change'})
        self.assertTrue(all(n['priority'] in ('normal', 'urgent') for n in b['notifications']))
        # Scheduled, not yet sent. On a live server the scheduler sends them when due, so the live suites accept
        # these titles too (4 to 6 notifications), never one in the future.
        unsent = Event.objects.get(pk=event_id).notification_set.filter(sent=False)
        self.assertEqual(set(unsent.values_list('title', flat=True)), {'Headliner soon', 'Day 2'})
        self.assertTrue(all(n.send_time > now for n in unsent))

    def test_context_api_018(self):
        """API-018: the DEMO event carries assistant context (the counts above stay as they are)."""
        event_id = self.api('/api/v2/events/lookup/', q='DEMO')['event']['id']
        b = self.api(f'/api/v2/events/{event_id}/bundle/')
        ev = b['event']['context']
        self.assertTrue(ev['about'])
        self.assertGreaterEqual(len(ev['faq']), 8)
        for key in ('accessibility', 'policies', 'getting_there', 'weather_plan'):
            self.assertTrue(ev[key], key)
        locations = {loc['id']: loc for loc in b['locations']}
        self.assertTrue(all(a['location_id'] is None or a['location_id'] in locations for a in ev['amenities']))
        self.assertTrue(any(a['location_id'] for a in ev['amenities']))
        by_name = {loc['name']: loc for loc in b['locations']}
        for food in ('Taco Row', 'BBQ Pit Lane', 'Sweet Spot', 'Craft Beer Garden', 'Lemonade Stand'):
            self.assertTrue(by_name[food]['context']['menu'], food)
        self.assertEqual(by_name['Craft Beer Garden']['context']['age_limit'], '21+ with ID')
        music = [i for i in b['schedule'] if 'live music' in i['tags']]
        self.assertEqual(len(music), 36)
        for item in music:
            performer = item['context']['performers'][0]
            self.assertEqual(performer['name'], item['name'])
            self.assertTrue(performer['bio'])
            self.assertTrue(performer['genres'])
        self.assertLess(len(json.dumps(b)), 150_000)

    def test_assistant_eval_facts(self):
        """The facts the assistant eval's questions need (docs/assistant_eval/): amenities, vegan food, links, an
        urgent set change that agrees with the schedule, a cancelled set."""
        event_id = self.api('/api/v2/events/lookup/', q='DEMO')['event']['id']
        b = self.api(f'/api/v2/events/{event_id}/bundle/')
        kinds = {a['kind'] for a in b['event']['context']['amenities']}
        self.assertLessEqual({'restrooms', 'water', 'atm', 'first_aid', 'charging', 'info', 'merch',
                              'accessible_entrance', 'parking', 'shuttle'}, kinds)
        self.assertNotIn('lockers', kinds)  # "where are the lockers?" must not be invented
        questions = ' '.join(f['q'] for f in b['event']['context']['faq']).lower()
        for word in ('drone', 'refund', 'pets', 'bags', 'smoke', 'come back', 'age limit'):
            self.assertIn(word, questions)
        by_name = {loc['name']: loc for loc in b['locations']}
        self.assertTrue(any('vegan' in (m.get('note') or '').lower() for m in by_name['Taco Row']['context']['menu']))
        self.assertTrue(any('gluten-free' in (m.get('note') or '').lower() for m in by_name['BBQ Pit Lane']['context']['menu']))
        linked = {i['name'] for i in b['schedule'] for p in (i['context'] or {}).get('performers', [])
                  if p.get('apple_music_url', '').startswith('https://music.apple.com/')}
        self.assertEqual(linked, {'The Prairie Lights', 'Ana Morales Trio', 'Velvet Mesquite', 'Neon Armadillo',
                                  'Juniper Lane', 'Los Hermanos Flores'})
        self.assertEqual(sum(1 for i in b['schedule'] if i['description'].startswith('Cancelled:')), 1)
        urgent = next(n for n in b['notifications'] if n['priority'] == 'urgent')
        self.assertTrue(urgent['body'].startswith('Velvet Mesquite moves to '))
        self.assertIn('Trinity Stage', urgent['body'])


class SeedTestDataTests(TestCase):
    def test_app_review_sample_events_use_their_local_time_zone(self):
        # Nov 26, 2026: the seeded Texas events kept the model's UTC default, so the apps and the MCP card showed
        # "Thu 1:27 AM" for a Wednesday evening event.
        call_command('seed_test_data', stdout=StringIO())
        zones = set(Event.objects.filter(event_code__in=['FWFM2026', 'ATIS2026', 'DACN2026'])
                    .values_list('timezone', flat=True))
        self.assertEqual(zones, {'America/Chicago'})

    @override_settings(API_KEY='seed-key')
    def test_the_schedule_only_sample(self):
        # API-034: LSPS2026, a one-day conference in one hotel: rooms without pins, the map off, something on now.
        from datetime import timedelta

        from events.management.commands.seed_test_data import keep_schedule_only_current
        call_command('seed_test_data', stdout=StringIO())
        event = Event.objects.get(event_code='LSPS2026')
        now = timezone.now()
        self.assertEqual(event.display_config, {'map': False})
        self.assertIsNotNone(event.latitude, 'the event pin stays for nearby search')
        self.assertTrue(event.scheduleditem_set.filter(start_time__lte=now, end_time__gt=now).exists())
        # Something is on at every minute until the re-seed (it re-seeds 2 hours before the end).
        for minute in range(0, int((event.end_time - event.start_time).total_seconds() // 60) - 120, 5):
            at = event.start_time + timedelta(minutes=minute)
            self.assertTrue(event.scheduleditem_set.filter(start_time__lte=at, end_time__gt=at).exists(), minute)
        self.assertTrue(event.scheduleditem_set.filter(start_time__gt=now).exists())
        self.assertEqual(event.notification_set.filter(sent=True).count(), 3)
        ids = set(event.scheduleditem_set.values_list('id', flat=True))
        data = Client().get(f'/api/v2/events/{event.id}/bundle/', secure=True, HTTP_X_ATTND_SECTIONS='2',
                            HTTP_AUTHORIZATION='Bearer seed-key').json()
        self.assertFalse(data['display']['map'])
        self.assertNotIn('map', data['display']['tabs'])
        self.assertTrue(all(loc['latitude'] is None for loc in data['locations']))
        self.assertNotIn('map', data['live_activity']['buttons'])
        self.assertNotIn('location', [s['type'] for s in data['layout']['screens']['onboarding']['sections']])
        # Kept happening now: re-seeded once it is about to end, with the same rows.
        self.assertFalse(keep_schedule_only_current(now))
        self.assertTrue(keep_schedule_only_current(event.end_time - timedelta(hours=1)))
        self.assertEqual(set(event.scheduleditem_set.values_list('id', flat=True)), ids)
