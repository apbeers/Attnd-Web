"""See it work (/see-it-work/, Dec 2, 2026): the page, the story manifest, the remote-control sandbox (lifecycle,
limits, the preview phone), "Watch us build yours", the embed widget (framing), the counts and the home page's nav."""
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from events.models import Device, Event, Location, Notification, ScheduledItem
from home import sandbox, story_page as story
from home.models import HomeMetric, Sandbox

AUTH = {'HTTP_AUTHORIZATION': 'Bearer test-key'}
JSON = {'HTTP_ACCEPT': 'application/json'}


def counted(name, detail=''):
    row = HomeMetric.objects.filter(name=name, detail=detail).first()
    return row.count if row else 0


@override_settings(SEE_IT_WORK=True)
class PageTests(TestCase):
    def test_page_is_public_with_both_tracks_seo_legal_line_and_a_count(self):
        resp = self.client.get('/see-it-work/', secure=True)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        for part in ('id="going"', 'id="running"', 'A day at the festival in 20 seconds', 'data-track-switch="going"',
                     'data-steps="going"', 'data-steps="running"', 'data-day', 'Watch us build yours',
                     'name="next" value="story"', 'id="remote"', 'Give me the remote control',
                     '<link rel="canonical" href="https://attnd.app/see-it-work/">', 'og:image', 'Attnd, LLC',
                     'story-ring', 'aria-current="page"'):
            self.assertIn(part, html, part)
        self.assertIn('nonce="', html.split('</head>')[0])  # the one inline script carries the CSP nonce
        self.assertNotIn(' onclick=', html)
        self.assertEqual(counted('story_view'), 1)

    def test_every_step_works_without_javascript(self):
        """No JS: every step is a list item with its own screen; the stage is decorative (aria-hidden)."""
        html = self.client.get('/see-it-work/', secure=True).content.decode()
        manifest = story.load()
        for track in ('going', 'running'):
            for s in manifest['tracks'][track]['steps']:
                self.assertIn(f'data-id="{s["id"]}"', html)
        self.assertEqual(html.count('class="story-step__shot'), sum(len(manifest['tracks'][t]['steps']) for t in ('going', 'running')))

    def test_home_page_only_gains_the_nav_link(self):
        html = self.client.get('/home/', secure=True).content.decode()
        self.assertEqual(html.count('href="/see-it-work/">See it work</a>'), 2)  # the bar and the phone menu
        self.assertIn('Your event, live on every attendee’s phone in a minute.', html)
        self.assertNotIn('data-story', html)

    def test_sitemap_lists_the_page_but_no_embeds_or_sandboxes(self):
        xml = self.client.get('/sitemap.xml', secure=True).content.decode()
        self.assertIn('/see-it-work/</loc>', xml)
        self.assertNotIn('/embed/', xml)
        self.assertNotIn('sandbox', xml)

    def test_metric_endpoint_takes_the_new_names_only(self):
        for name in ('story_track', 'story_step', 'story_qr', 'story_open'):
            self.client.post('/home/m/', json.dumps({'name': name, 'detail': 'going-scan'}), content_type='application/json')
        self.client.post('/home/m/', json.dumps({'name': 'visitor_id', 'detail': 'abc'}), content_type='application/json')
        self.assertEqual(counted('story_step', 'going-scan'), 1)
        self.assertFalse(HomeMetric.objects.filter(name='visitor_id').exists())


@override_settings(SEE_IT_WORK=True)
class ManifestTests(TestCase):
    def setUp(self):
        cache.clear()  # story_manifest.current() is cached

    def test_placeholder_until_a_set_is_published(self):
        m = story.load()
        self.assertEqual(m['source'], 'placeholder')
        going, running = m['tracks']['going'], m['tracks']['running']
        self.assertGreaterEqual(len(going['steps']), 8)
        self.assertEqual([f['clock'] for f in going['timelapse']][:2], ['10:00', '11:30'])
        self.assertEqual(going['frame_ms'], 20000 // len(going['timelapse']))
        self.assertGreaterEqual(len(running['steps']), 6)
        self.assertTrue(next(s for s in running['steps'] if s['id'] == 'phones')['connect'])
        demo_map = next(s for s in going['steps'] if s['id'] == 'map')
        self.assertTrue(demo_map['shots']['android']['src'].endswith('home/img/demo-map.webp'))  # one platform → both

    def test_reads_the_published_capture_set(self):
        """The capture pipeline's schema (docs/web/see-it-work-story.md): tracks by id, platforms with images and
        highlight boxes, videos."""
        from home.models import StorySet
        manifest = {'schema': 1, 'set': 's1', 'videos': {'attendee': {
            'mp4': 'https://cdn.example/story/s1/attendee.mp4', 'poster': 'https://cdn.example/story/s1/a.jpg',
            'width': 1080, 'height': 1920}},
            'tracks': [
                {'id': 'attendee', 'title': 'A day at the festival', 'summary': 'One day.', 'steps': [
                    {'id': 'home', 'caption': 'Before the gates open.', 'time': '10:00', 'platforms': {
                        'ios': {'image': 'https://cdn.example/ios.png?w=430', 'image_2x': 'https://cdn.example/ios.png?w=860',
                                'image_dark': 'https://cdn.example/ios-dark.png?w=430',
                                'image_dark_2x': 'https://cdn.example/ios-dark.png?w=860',
                                'width': 1000, 'height': 2000, 'highlight': {'id': 'h', 'x': 10, 'y': 20, 'w': 80, 'h': 10}},
                        'android': {'image': 'https://cdn.example/android.png', 'width': 1000, 'height': 2000,
                                    'highlight': None}}},
                    {'id': 'gone', 'caption': 'No capture.', 'platforms': {}},
                    'not a step', {'caption': 'no id'}]},
                {'id': 'organizer', 'steps': [
                    {'id': 'publish', 'caption': 'Publish.', 'time': None, 'platforms': {
                        'web': {'image': 'https://cdn.example/web.png', 'width': 1440, 'height': 900,
                                'highlight': {'x': 70, 'y': 4, 'w': 26, 'h': 10}}}},
                    {'id': 'phones', 'caption': 'On phones.', 'platforms': {'web': {'image': 'javascript:alert(1)'}}}]},
                {'id': 'unknown', 'steps': [{'id': 'x', 'caption': 'y'}]}]}
        StorySet.objects.create(name='s1', manifest=manifest, current=True)
        m = story.load()
        self.assertEqual(m['source'], 'capture')
        home = m['tracks']['going']['steps'][0]
        self.assertEqual(home['title'], 'Before the gates open.')
        self.assertEqual(home['shots']['ios']['src2x'], 'https://cdn.example/ios.png?w=860')
        self.assertEqual(home['focus'], {'on': 'phone', 'x': 50.0, 'y': 25.0, 'r': 43.2})
        self.assertEqual([s['id'] for s in m['tracks']['going']['steps']], ['home', 'gone'])  # 'gone' → its mock
        self.assertEqual(m['tracks']['going']['video']['mp4'], 'https://cdn.example/story/s1/attendee.mp4')
        publish, phones = m['tracks']['running']['steps']
        self.assertEqual(publish['focus']['on'], 'console')
        self.assertEqual(publish['console']['src'], 'https://cdn.example/web.png')
        self.assertIsNone(phones['console'])  # never a javascript: URL
        self.assertTrue(phones['connect'])
        html = self.client.get('/see-it-work/', secure=True).content.decode()
        self.assertIn('https://cdn.example/ios.png?w=860 2x', html)
        self.assertIn('<source media="(prefers-color-scheme: dark)" srcset="https://cdn.example/ios-dark.png?w=430 1x, '
                      'https://cdn.example/ios-dark.png?w=860 2x">', html)
        self.assertEqual(home['shots']['android']['dark'], '')  # no dark twin: the light image in both
        self.assertIn('<video', html)

    def test_parse_never_raises(self):
        for bad in (None, [], {'tracks': 'x'}, {'tracks': [{'id': 'attendee', 'steps': 'x'}]}):
            self.assertEqual(story.parse(bad)['tracks']['going']['steps'], [])


@override_settings(API_KEY='test-key')
@override_settings(SEE_IT_WORK=True)
class SandboxTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('load_demo_event', '--code', 'DEMO', stdout=StringIO())
        cls.demo = Event.objects.get(event_code='DEMO')

    def setUp(self):
        cache.clear()  # rate limits

    def start(self, client=None, ip='10.0.0.1'):
        return (client or self.client).post('/see-it-work/sandbox/', secure=True, REMOTE_ADDR=ip, **JSON)

    def press(self, key, client=None):
        return (client or self.client).post('/see-it-work/sandbox/do/', {'action': key}, secure=True, **JSON)


class SandboxLifecycleTests(SandboxTestCase):
    def test_start_makes_a_hidden_testing_only_copy_of_demo_and_remembers_it(self):
        resp = self.start()
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn(sandbox.COOKIE, resp.cookies)
        self.assertTrue(resp.cookies[sandbox.COOKIE]['httponly'])
        self.assertEqual(resp['X-Robots-Tag'], 'noindex, nofollow')
        box = Sandbox.objects.get()
        copy = box.event
        self.assertEqual(data['code'], copy.event_code)
        self.assertIn('<svg', data['qr_svg'])
        self.assertIn('?preview=', data['open']['fallback'])
        self.assertTrue(copy.testing_only)
        self.assertFalse(copy.public or copy.paid or copy.showcase or copy.home_featured)
        self.assertEqual(copy.refresh_schedule, Event.REFRESH_OFF)
        self.assertEqual(copy.user.username, sandbox.USERNAME)
        self.assertFalse(copy.user.has_usable_password())
        self.assertEqual(Location.objects.filter(event=copy).count(), Location.objects.filter(event=self.demo).count())
        self.assertEqual(ScheduledItem.objects.filter(event=copy).count(), ScheduledItem.objects.filter(event=self.demo).count())
        self.assertTrue(Location.objects.filter(event=copy).exclude(image_never_refetch=True).count() == 0)
        self.assertFalse(copy.indexable)
        self.assertEqual(counted('sandbox_created'), 1)
        # The same visitor keeps their one sandbox.
        self.assertEqual(self.start().json()['code'], copy.event_code)
        self.assertEqual(Sandbox.objects.count(), 1)
        # The page shows it.
        html = self.client.get('/see-it-work/', secure=True).content.decode()
        self.assertIn(copy.event_code, html)
        self.assertIn('Add a food truck', html)

    def test_never_listed_anywhere(self):
        self.start()
        copy = Sandbox.objects.get().event
        from events.apis import nearby_events
        self.assertNotIn(copy, [e for e, _, _ in nearby_events(copy.latitude, copy.longitude)])
        self.assertIn(self.demo, [e for e, _, _ in nearby_events(copy.latitude, copy.longitude)])
        from home import onboarding
        near, showcase = onboarding.gallery(None)
        self.assertNotIn(copy.event_code, [c['code'] for c in near + showcase])
        self.assertNotIn(copy.event_code, self.client.get('/sitemap.xml', secure=True).content.decode())

    def test_preview_phone_joins_and_sees_each_button(self):
        data = self.start().json()
        copy = Sandbox.objects.get().event
        from urllib.parse import parse_qs, urlsplit
        token = parse_qs(urlsplit(data['open']['fallback']).query)['preview'][0]
        api = Client()
        joined = api.post(f'/api/v2/events/{copy.pk}/join/', json.dumps({'device_id': 'visitor-phone', 'platform': 'ios',
                                                                          'preview_token': token}),
                          content_type='application/json', secure=True, **AUTH)
        self.assertTrue(joined.json()['preview'])

        def bundle():
            return api.get(f'/api/v2/events/{copy.pk}/bundle/', secure=True, HTTP_X_DEVICE_ID='visitor-phone', **AUTH).json()
        before = bundle()
        self.assertTrue(self.client.get('/see-it-work/sandbox/state/', secure=True).json()['up_to_date'])

        self.assertEqual(self.press('food_truck').status_code, 200)
        after = bundle()
        self.assertGreater(after['content_version'], before['content_version'])
        self.assertIn(sandbox.FOOD_TRUCK['name'], [loc['name'] for loc in after['locations']])

        self.assertEqual(self.press('move_set').status_code, 200)
        moved = Sandbox.objects.get().state['moved']
        item = ScheduledItem.objects.get(pk=moved['id'])
        from zoneinfo import ZoneInfo
        self.assertEqual(item.start_time.astimezone(ZoneInfo(copy.timezone)).hour, 16)
        self.assertEqual(item.location.name, 'Main Stage')

        self.press('night')
        self.assertEqual(Event.objects.get(pk=copy.pk).theme['light']['primary'], sandbox.NIGHT_THEME['light']['primary'])
        self.assertEqual(bundle()['content_version'], Event.objects.get(pk=copy.pk).content_version)

        with patch('events.push.deliver', wraps=__import__('events.push', fromlist=['deliver']).deliver) as deliver:
            self.press('urgent')
        urgent = Notification.objects.get(event=copy, title=sandbox.URGENT['title'])
        self.assertTrue(urgent.sent and urgent.is_urgent)
        self.assertTrue(all(call.args[0].pk == copy.pk for call in deliver.call_args_list))  # its own devices only
        self.assertIn('Gates moved', [n['title'] for n in bundle()['notifications']])
        self.assertEqual(counted('sandbox_action', 'urgent'), 1)

        # Toggles go back; the DEMO event itself never changes.
        self.press('food_truck')
        self.press('move_set')
        self.press('night')
        self.assertFalse(Location.objects.filter(event=copy, name=sandbox.FOOD_TRUCK['name']).exists())
        # Back where it was (not "not at 4 pm": the demo's set can start at 4 pm already, by the time of day the test runs).
        self.assertEqual(ScheduledItem.objects.get(pk=moved['id']).start_time.isoformat(), moved['start'])
        self.assertNotEqual(Event.objects.get(pk=copy.pk).theme.get('reason'), sandbox.NIGHT_THEME['reason'])
        self.assertFalse(Location.objects.filter(event=self.demo, name=sandbox.FOOD_TRUCK['name']).exists())
        self.assertFalse(Notification.objects.filter(event=self.demo, title='Gates moved').exists())

    def test_buttons_are_fixed_and_limited(self):
        self.start()
        self.assertEqual(self.press('rename_everything').status_code, 400)
        self.press('urgent')
        self.press('urgent')
        self.assertEqual(self.press('urgent').status_code, 400)  # two at most
        self.assertEqual(Notification.objects.filter(event=Sandbox.objects.get().event, title='Gates moved').count(), 2)

    def test_without_a_sandbox_the_buttons_do_nothing(self):
        self.assertEqual(self.press('food_truck').status_code, 404)
        self.assertEqual(self.client.get('/see-it-work/sandbox/state/', secure=True).status_code, 404)
        self.assertEqual(self.client.get('/see-it-work/sandbox/qr.svg', secure=True).status_code, 404)
        forged = Client()
        forged.cookies[sandbox.COOKIE] = 'not-signed'
        self.assertEqual(self.press('food_truck', forged).status_code, 404)

    def test_no_ai_for_sandboxes(self):
        self.start()
        copy = Sandbox.objects.get().event
        from events import plan_suggestions
        with patch('events.plan_suggestions._generate') as gen:
            self.assertIsNone(plan_suggestions.generate(copy, force=True))
        gen.assert_not_called()
        with override_settings(ANTHROPIC_API_KEY='x'), patch('events.plan_suggestions.generate') as gen:
            plan_suggestions.refresh_due()
        self.assertNotIn(copy.pk, [c.args[0].pk for c in gen.call_args_list])

    def test_plain_forms_work_without_javascript(self):
        resp = self.client.post('/see-it-work/sandbox/', secure=True)
        self.assertRedirects(resp, '/see-it-work/#remote', fetch_redirect_response=False)
        self.assertIn(sandbox.COOKIE, resp.cookies)
        resp = self.client.post('/see-it-work/sandbox/do/', {'action': 'night'}, secure=True)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Sandbox.objects.get().state.get('night'), True)


class SandboxLimitTests(SandboxTestCase):
    @override_settings(SANDBOX_MAX_LIVE=1)
    def test_cap_of_live_sandboxes_falls_back_to_demo(self):
        self.start()
        resp = self.start(Client(), ip='10.0.0.2')
        self.assertEqual(resp.json()['refused'], 'full')
        self.assertEqual(resp.json()['demo']['code'], 'DEMO')
        self.assertEqual(Sandbox.objects.count(), 1)
        html = self.client.get('/see-it-work/?sandbox=full', secure=True).content.decode()
        self.assertIn('/join/DEMO/qr.svg', html)

    def test_per_ip_rate_limit(self):
        with override_settings(RATE_LIMITS={**__import__('django.conf', fromlist=['settings']).settings.RATE_LIMITS,
                                            'sandbox_ip': (1, 3600)}):
            self.start(Client())
            self.assertEqual(self.start(Client()).json()['refused'], 'rate_limited')
            self.assertNotIn('refused', self.start(Client(), ip='10.9.9.9').json())

    def test_no_demo_event_no_sandbox(self):
        Event.objects.filter(event_code='DEMO').update(status=Event.STATUS_DRAFT)
        self.assertEqual(self.start().json()['refused'], 'no_demo')

    def test_purge_after_an_hour_keeps_the_phone(self):
        self.start()
        box = Sandbox.objects.get()
        Device.objects.create(id='visitor-phone', platform='ios', event=box.event,
                              preview_until=timezone.now() + timedelta(days=7))
        self.assertEqual(sandbox.purge(), 0)
        self.assertEqual(sandbox.purge(timezone.now() + timedelta(minutes=61)), 1)
        self.assertFalse(Sandbox.objects.exists())
        self.assertFalse(Event.objects.filter(pk=box.event_id).exists())
        phone = Device.objects.get(pk='visitor-phone')
        self.assertIsNone(phone.event_id)
        self.assertIsNone(phone.preview_until)
        self.assertTrue(Event.objects.filter(event_code='DEMO').exists())

    def test_expired_cookie_is_no_sandbox(self):
        self.start()
        Sandbox.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.press('night').status_code, 404)

    def test_scheduler_purges(self):
        self.start()
        Sandbox.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        with patch('events.management.commands.run_scheduled_tasks.keep_demo_current', return_value=False):
            call_command('run_scheduled_tasks', stdout=StringIO())
        self.assertFalse(Sandbox.objects.exists())


@override_settings(SITE_URL='https://attnd.app')
class EmbedTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('o', 'o@example.com', 'pw')
        now = timezone.now()
        self.event = Event.objects.create(name='River Fest', event_code='RIVER', user=self.owner, public=True, paid=True,
                                          status=Event.STATUS_PUBLISHED, timezone='UTC', start_time=now + timedelta(days=2))

    def test_live_listed_event_may_be_framed_by_any_site(self):
        resp = self.client.get('/embed/RIVER/', secure=True)
        self.assertEqual(resp.status_code, 200)
        csp = resp['Content-Security-Policy']
        self.assertIn('frame-ancestors *', csp)
        self.assertIn("script-src 'self'", csp)  # still strict otherwise
        self.assertNotIn('X-Frame-Options', resp)
        html = resp.content.decode()
        for part in ('River Fest', '/join/RIVER/qr.svg', 'Open in Attnd', 'Attnd, LLC', 'target="_blank"'):
            self.assertIn(part, html)
        self.assertEqual(counted('embed_view', 'river'), 1)

    def test_every_other_page_keeps_frame_ancestors_none(self):
        for url in ('/see-it-work/', '/home/', '/join/RIVER/'):
            resp = self.client.get(url, secure=True)
            self.assertIn("frame-ancestors 'none'", resp['Content-Security-Policy'], url)
            self.assertEqual(resp['X-Frame-Options'], 'DENY', url)

    def test_only_published_listed_real_events(self):
        for field, value in (('testing_only', True), ('public', False), ('status', Event.STATUS_DRAFT),
                             ('showcase', True)):
            Event.objects.filter(pk=self.event.pk).update(**{field: value})
            self.assertEqual(self.client.get('/embed/RIVER/', secure=True).status_code, 404, field)
            Event.objects.filter(pk=self.event.pk).update(testing_only=False, public=True,
                                                          status=Event.STATUS_PUBLISHED, showcase=False)
        self.assertEqual(self.client.get('/embed/NOPE/', secure=True).status_code, 404)

    def test_sharing_kit_shows_the_snippet_or_why_not(self):
        from console.components.catalog_more import sharing_kit
        data = sharing_kit(self.owner, event_id=self.event.pk)
        self.assertIn('<iframe src="https://attnd.app/embed/RIVER/"', data['embed']['snippet'])
        Event.objects.filter(pk=self.event.pk).update(public=False)
        data = sharing_kit(self.owner, event_id=self.event.pk)
        self.assertNotIn('snippet', data['embed'])
        self.assertTrue(data['embed']['why_not'])


@override_settings(SEE_IT_WORK=True)
class BuildYoursTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('v', 'v@example.com', 'pw')
        self.other = User.objects.create_user('x', 'x@example.com', 'pw')

    def test_composer_from_the_story_comes_back_to_the_story(self):
        resp = self.client.post('/start/', {'text': 'https://fest.example.com', 'next': 'story'}, secure=True)
        self.assertEqual(resp.status_code, 302)
        from home import onboarding
        self.assertEqual(self.client.session[onboarding.NEXT_KEY], onboarding.NEXT_STORY)
        self.assertEqual(counted('submit', 'story'), 1)
        self.client.force_login(self.user)
        with patch('scrape.jobs.enqueue'):
            resp = self.client.get(reverse('console:dashboard'), secure=True)
        self.assertTrue(resp['Location'].startswith('/see-it-work/?build='), resp['Location'])

    def test_the_progress_is_only_for_its_owner(self):
        from scrape.models import IngestJob
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, created_by=self.user, urls=['https://x.example'],
                                       steps=[{'text': 'Reading 3 web pages', 'state': 'running'}])
        url = reverse('home:story_build', args=[job.pk])
        self.assertEqual(self.client.get(url, secure=True).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url, secure=True).status_code, 404)
        self.client.force_login(self.user)
        with patch('scrape.jobs.check', side_effect=lambda j: j):
            data = self.client.get(url, secure=True).json()
            self.assertEqual(data['steps'][0]['text'], 'Reading 3 web pages')
            self.assertFalse(data['done'])
            html = self.client.get(f'/see-it-work/?build={job.pk}', secure=True).content.decode()
        self.assertIn('data-build-url', html)
        self.assertIn('Reading 3 web pages', html)


@override_settings(SEE_IT_WORK=False, SITE_URL='https://attnd.app', API_KEY='test-key')
class SeeItWorkOffTests(TestCase):
    """SEE_IT_WORK off (the default; production for now): the page, its prototype page, the build polling and the
    sandbox endpoints answer 404, the home page has no link and the sitemap leaves it out; the embed widget stays."""

    def setUp(self):
        self.owner = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='River Fest', event_code='RIVER', user=self.owner, public=True, paid=True,
                                          status=Event.STATUS_PUBLISHED, timezone='UTC',
                                          start_time=timezone.now() + timedelta(days=2))

    def test_off(self):
        from django.conf import settings
        self.assertFalse(settings.SEE_IT_WORK)
        self.assertFalse(story.enabled())

    def test_pages_and_endpoints_answer_404(self):
        import uuid
        for url in ('/see-it-work/', '/see-it-work/try/', '/see-it-work/sandbox/state/', '/see-it-work/sandbox/qr.svg',
                    f'/see-it-work/build/{uuid.uuid4()}/'):
            self.assertEqual(self.client.get(url, secure=True).status_code, 404, url)
        for url in ('/see-it-work/sandbox/', '/see-it-work/sandbox/do/'):
            self.assertEqual(self.client.post(url, {'action': 'food_truck'}, secure=True).status_code, 404, url)
        self.assertFalse(Sandbox.objects.exists())
        self.assertEqual(counted('story_view'), 0)

    def test_no_nav_link_and_not_in_the_sitemap(self):
        html = self.client.get('/home/', secure=True).content.decode()
        self.assertNotIn('See it work', html)
        self.assertNotIn('/see-it-work/', html)
        self.assertIn('Build my event', html)  # the composer is there
        xml = self.client.get('/sitemap.xml', secure=True).content.decode()
        self.assertNotIn('see-it-work', xml)
        self.assertIn('/privacy/</loc>', xml)

    def test_embed_widget_still_works_and_links_home(self):
        resp = self.client.get('/embed/RIVER/', secure=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('frame-ancestors *', resp['Content-Security-Policy'])
        html = resp.content.decode()
        self.assertIn('/join/RIVER/qr.svg', html)
        self.assertNotIn('see-it-work', html)
        self.assertIn('href="https://attnd.app/"', html)

    def test_composer_from_the_story_goes_to_the_job_page(self):
        import uuid
        from types import SimpleNamespace
        from home import onboarding
        job = SimpleNamespace(pk=uuid.uuid4())
        request = SimpleNamespace(session={onboarding.NEXT_KEY: onboarding.NEXT_STORY})
        self.assertEqual(onboarding.after_consume_url(request, job), reverse('console:job', args=[job.pk]))
        with override_settings(SEE_IT_WORK=True):
            request = SimpleNamespace(session={onboarding.NEXT_KEY: onboarding.NEXT_STORY})
            self.assertTrue(onboarding.after_consume_url(request, job).startswith('/see-it-work/?build='))

    def test_scheduler_skips_the_sandbox_step(self):
        with patch('home.sandbox.purge') as purge, \
                patch('events.management.commands.run_scheduled_tasks.keep_demo_current', return_value=False):
            call_command('run_scheduled_tasks', stdout=StringIO())
        purge.assert_not_called()
        with override_settings(SEE_IT_WORK=True), patch('home.sandbox.purge') as purge, \
                patch('events.management.commands.run_scheduled_tasks.keep_demo_current', return_value=False):
            call_command('run_scheduled_tasks', stdout=StringIO())
        purge.assert_called_once()

    def test_setting_reads_the_environment_default_off(self):
        import os
        import attnd.settings as conf
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('SEE_IT_WORK', None)
            self.assertFalse(conf._env_bool('SEE_IT_WORK', False))
            os.environ['SEE_IT_WORK'] = '1'
            self.assertTrue(conf._env_bool('SEE_IT_WORK', False))
