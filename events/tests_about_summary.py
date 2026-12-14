"""API-035: Home's About collapsed to a summary (events/about_summary.py, `event.about_summary` in the bundle)."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from events import about_summary as A
from events.models import Event

CHI = ZoneInfo('America/Chicago')
KEY = 'about-summary-key'

# Third Thursday's real description (production event 238, Dec 14, 2026), the case in the owner's screenshot.
THIRD_THURSDAY = (
    "Third Thursday is a free, casual community art crawl held every other month in South Main Village, in Fort "
    "Worth's Near Southside Cultural District. Local businesses open their doors to artists who display and discuss "
    "their work. Visitors can pop in and out of participating venues from 5:00pm to 8:00pm. Free parking is located "
    "throughout the village, and Trinity Metro's T&P Station is just blocks from the action. Expect live music on "
    "the sidewalks, food trucks on Bryan Ave and special exhibits at Gallery 440 and Our Taphouse.")


class FakeMessages:
    def __init__(self, reply):
        self.reply, self.requests = reply, []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        usage = SimpleNamespace(input_tokens=500, output_tokens=60, cache_read_input_tokens=0,
                                cache_creation_input_tokens=0)
        return SimpleNamespace(stop_reason='end_turn', usage=usage,
                               content=[SimpleNamespace(type='text', text=json.dumps({'summary': self.reply}))])


def fake_client(reply):
    return SimpleNamespace(messages=FakeMessages(reply))


class AboutSummaryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('o', 'o@example.com', 'pw')
        start = datetime(2027, 1, 21, 17, 0, tzinfo=CHI)
        self.event = Event.objects.create(
            name='Third Thursday', event_code='TTSUM', user=self.user, timezone='America/Chicago',
            start_time=start, end_time=start + timedelta(hours=3), status=Event.STATUS_PUBLISHED,
            address='South Main Village, Fort Worth, TX', description=THIRD_THURSDAY)

    def test_fallback_is_the_first_sentences_and_short_text_is_itself(self):
        out = A.fallback(THIRD_THURSDAY)
        self.assertLessEqual(len(out), A.MAX)
        self.assertTrue(out.startswith('Third Thursday is a free, casual community art crawl'))
        self.assertTrue(out.endswith('.'))
        self.assertEqual(A.fallback('Free art walk, 5-8 PM.'), 'Free art walk, 5-8 PM.')
        self.assertTrue(A.fallback('word ' * 200).endswith('…'))

    def test_merged_like_the_apps(self):
        self.assertEqual(A.merged('Desc.', ''), 'Desc.')
        self.assertEqual(A.merged('', 'About.'), 'About.')
        self.assertEqual(A.merged('Short desc', 'Short desc, and more.'), 'Short desc, and more.')
        self.assertEqual(A.merged('Desc.', 'About.'), 'About.\n\nDesc.')

    def test_without_ai_the_bundle_has_the_fallback_and_nothing_is_bumped(self):
        version = self.event.content_version
        with override_settings(ANTHROPIC_API_KEY=''):
            record = A.generate(self.event)
        self.event.refresh_from_db()
        self.assertEqual(record['source'], 'fallback')
        self.assertEqual(self.event.content_version, version)
        self.assertEqual(A.for_bundle(self.event), A.fallback(THIRD_THURSDAY))

    def test_ai_summary_is_stored_bumped_and_sent_only_for_its_text(self):
        reply = ('Free art crawl in South Main Village, Fort Worth, every other month on the third Thursday, '
                 '5:00pm to 8:00pm. Artists in local businesses, live music, food trucks on Bryan Ave.')
        version = self.event.content_version
        client = fake_client(reply)
        record = A.generate(self.event, client=client)
        self.assertEqual(record['source'], 'ai')
        self.event.refresh_from_db()
        self.assertEqual(self.event.content_version, version + 1)
        self.assertEqual(A.for_bundle(self.event), reply)
        sent = client.messages.requests[0]
        self.assertIn('TEXT', sent['messages'][0]['content'])
        self.assertFalse(A.due(self.event, now=timezone.now() + timedelta(hours=1)))
        # The organizer edits the description: the old summary no longer applies, the fallback does until the next.
        self.event.description = 'A new, shorter text.'
        self.event.save()
        self.assertEqual(A.for_bundle(self.event), 'A new, shorter text.')

    def test_invented_numbers_links_and_long_answers_are_refused(self):
        facts = A._facts(self.event)
        self.assertEqual(A.clean('Free art crawl, 6 to 9 PM.', THIRD_THURSDAY, facts), '')  # 6 and 9 aren't there
        self.assertEqual(A.clean('Free, see thirdthursdayftw.org', THIRD_THURSDAY, facts), '')
        self.assertEqual(A.clean('x' * (A.MAX + 1), THIRD_THURSDAY, facts), '')
        self.assertEqual(A.clean('Free art crawl on January 21, 5:00pm to 8:00pm.', THIRD_THURSDAY, facts),
                         'Free art crawl on January 21, 5:00pm to 8:00pm.')  # 21 from the event's own date
        version = self.event.content_version
        record = A.generate(self.event, client=fake_client('Tickets $25 at the door.'))
        self.assertEqual(record['source'], 'fallback')
        self.event.refresh_from_db()
        self.assertEqual(self.event.content_version, version)

    def test_due_only_for_long_changed_settled_text(self):
        later = timezone.now() + timedelta(minutes=5)
        self.assertTrue(A.due(self.event, now=later))
        self.assertFalse(A.due(self.event, now=timezone.now()))  # just changed: wait for the edits to settle
        short = Event.objects.create(name='Short', event_code='TTSHORT', start_time=timezone.now(),
                                     description='Free. 5-8 PM.', status=Event.STATUS_PUBLISHED)
        self.assertFalse(A.due(short, now=later))

    @override_settings(API_KEY=KEY, STATIC_API_KEY_ENABLED=True)
    def test_bundle_carries_the_summary_and_the_full_text_unchanged(self):
        resp = Client().get(f'/api/v2/events/{self.event.pk}/bundle/', secure=True,
                            HTTP_AUTHORIZATION=f'Bearer {KEY}', HTTP_X_DEVICE_ID='dev-about')
        self.assertEqual(resp.status_code, 200)
        event = resp.json()['event']
        self.assertEqual(event['description'], THIRD_THURSDAY)
        self.assertEqual(event['about_summary'], A.fallback(THIRD_THURSDAY))
        empty = Event.objects.create(name='Empty', event_code='TTEMPTY', start_time=timezone.now(),
                                     status=Event.STATUS_PUBLISHED)
        self.assertIsNone(A.for_bundle(empty))

    def test_a_content_push_schedules_it(self):
        with override_settings(ANTHROPIC_API_KEY='k'), mock.patch('background.database_queue', return_value=False), \
                mock.patch('threading.Timer') as timer:
            A.schedule(self.event.pk)
        timer.assert_called_once()
        with override_settings(ANTHROPIC_API_KEY=''), mock.patch('threading.Timer') as timer:
            A.schedule(self.event.pk)
        timer.assert_not_called()
