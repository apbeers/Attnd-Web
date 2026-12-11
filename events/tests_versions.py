"""App versions: Device build / sections / App Clip from the headers, the daily version snapshot, the exact /api/v2/
request counts, the deprecation check, the usage page and the MCP tool (docs/web/platform-and-billing.md → App
versions)."""
import json
import threading
from datetime import date, datetime, timedelta, timezone as dt_timezone

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from events import client_info, request_counts, versions
from events.models import ApiRequestDay, Device, DeviceVersionDay, Event

AUTH = {'HTTP_AUTHORIZATION': 'Bearer test-key'}
IOS = 'Attnd/44 CFNetwork/3826.400.120 Darwin/25.0.0'
CLIP = 'AttndAppClip/45 CFNetwork/3826.400.120 Darwin/25.0.0'
ANDROID = 'Dalvik/2.1.0 (Linux; U; Android 16; Pixel 9 Build/BP2A.250605.031)'


class FakeRequest:
    def __init__(self, agent='', headers=None, attested=None):
        self.META = {'HTTP_USER_AGENT': agent}
        self.headers = headers or {}
        if attested:
            self.attested_platform = attested


class ClientInfoTests(TestCase):
    def test_ios_user_agent_gives_build_and_app_clip(self):
        self.assertEqual(client_info.ios_agent(FakeRequest(IOS)), ('44', False))
        self.assertEqual(client_info.ios_agent(FakeRequest(CLIP)), ('45', True))
        self.assertEqual(client_info.ios_agent(FakeRequest('Attnd/85 CFNetwork Darwin/27.2.0')), ('85', False))
        self.assertEqual(client_info.ios_agent(FakeRequest(ANDROID)), (None, None))
        self.assertEqual(client_info.ios_agent(FakeRequest('Mozilla/5.0 (iPhone)')), (None, None))

    def test_platform(self):
        self.assertEqual(client_info.platform(FakeRequest(IOS)), 'ios')
        self.assertEqual(client_info.platform(FakeRequest(ANDROID)), 'android')
        self.assertEqual(client_info.platform(FakeRequest('curl/8')), '')
        self.assertEqual(client_info.platform(FakeRequest(IOS, attested='android')), 'android')
        self.assertEqual(client_info.platform(FakeRequest('', {'X-Attnd-Platform': 'iOS'})), 'ios')

    def test_device_facts(self):
        self.assertEqual(client_info.device_facts(FakeRequest(IOS, {'X-Attnd-Sections': '3'})),
                         {'build': '44', 'app_clip': False, 'sections': 3})
        self.assertEqual(client_info.device_facts(FakeRequest(ANDROID, {'X-Attnd-Sections': 'x'})), {})


class VersionKeyTests(TestCase):
    def test_semantic_order(self):
        k = versions.version_key
        self.assertLess(k('2.0.189'), k('2.0.205'))
        self.assertLess(k('2.0.205'), k('2.1.0'))
        self.assertLess(k('1.0.44'), k('2.0'))
        self.assertEqual(k('2.1'), k('2.1.0'))
        self.assertEqual(k('2.0.205-debug'), k('2.0.205'))
        self.assertEqual(k('v2.0.9'), (2, 0, 9))
        self.assertLess(k('2.0.9'), k('2.0.10'))  # not string order
        self.assertIsNone(k(''))
        self.assertIsNone(k('beta'))
        self.assertIsNone(k(None))

    def test_is_below(self):
        self.assertTrue(versions.is_below('2.0.189', '2.0.205'))
        self.assertFalse(versions.is_below('2.0.205', '2.0.205'))
        self.assertFalse(versions.is_below('2.1', '2.0.205'))
        self.assertIsNone(versions.is_below('unknown', '2.0.205'))
        self.assertIsNone(versions.is_below('2.0.1', 'latest'))


@override_settings(API_KEY='test-key')
class DeviceFieldTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Fair', event_code='FAIR2026', start_time=timezone.now(), user=self.user)
        self.client = Client()

    def join(self, body, agent=IOS):
        return self.client.post(f'/api/v2/events/{self.event.id}/join/', json.dumps(body),
                                content_type='application/json', secure=True, HTTP_USER_AGENT=agent, **AUTH)

    def bundle(self, device_id, agent=IOS, sections='3'):
        return self.client.get(f'/api/v2/events/{self.event.id}/bundle/', secure=True, HTTP_USER_AGENT=agent,
                               HTTP_X_DEVICE_ID=device_id, HTTP_X_ATTND_SECTIONS=sections, **AUTH)

    def test_join_stores_build_and_app_clip(self):
        self.join({'device_id': 'd1', 'platform': 'ios', 'app_version': '1.0.44'})
        d = Device.objects.get(pk='d1')
        self.assertEqual((d.build, d.app_clip, d.sections), ('44', False, None))
        self.join({'device_id': 'd2', 'platform': 'ios', 'app_version': '1.0.45', 'app_clip': True}, agent=CLIP)
        self.assertEqual(Device.objects.get(pk='d2').build, '45')
        self.assertTrue(Device.objects.get(pk='d2').app_clip)
        # The body's app_clip wins over the User-Agent's.
        self.join({'device_id': 'd3', 'platform': 'ios', 'app_clip': False}, agent=CLIP)
        self.assertFalse(Device.objects.get(pk='d3').app_clip)

    def test_android_join_keeps_build_empty(self):
        self.join({'device_id': 'a1', 'platform': 'android', 'app_version': '2.0.205'}, agent=ANDROID)
        d = Device.objects.get(pk='a1')
        self.assertEqual((d.platform, d.app_version, d.build, d.app_clip), ('android', '2.0.205', '', False))

    def test_bundle_writes_new_facts_once(self):
        self.join({'device_id': 'd1', 'platform': 'ios', 'app_version': '1.0.44'})
        self.bundle('d1')
        self.assertEqual(Device.objects.get(pk='d1').sections, 3)
        # Same facts within the last_seen throttle: the UPDATE matches no row (nothing written).
        before = Device.objects.get(pk='d1').last_seen
        self.bundle('d1')
        self.assertEqual(Device.objects.get(pk='d1').last_seen, before)
        # An app update (new build, new catalogue) is written at once, in the same single UPDATE.
        with CaptureQueriesContext(connection) as queries:
            self.bundle('d1', agent='Attnd/46 CFNetwork/1 Darwin/25', sections='4')
        updates = [q for q in queries.captured_queries if q['sql'].startswith('UPDATE') and 'events_device' in q['sql']]
        self.assertEqual(len(updates), 1)
        d = Device.objects.get(pk='d1')
        self.assertEqual((d.build, d.sections), ('46', 4))
        self.assertGreater(d.last_seen, before)

    def test_clip_upgraded_to_app_is_noticed_on_a_poll(self):
        self.join({'device_id': 'd1', 'platform': 'ios', 'app_clip': True}, agent=CLIP)
        self.bundle('d1', agent=IOS)
        self.assertFalse(Device.objects.get(pk='d1').app_clip)


class SnapshotTests(TestCase):
    def device(self, pk, platform, version, seen, clip=False):
        return Device.objects.create(id=pk, platform=platform, app_version=version, last_seen=seen, app_clip=clip)

    def test_snapshot_counts_today_and_yesterday_and_never_shrinks(self):
        now = datetime(2026, 12, 2, 15, 0, tzinfo=dt_timezone.utc)
        self.device('a', 'ios', '1.0.44', now - timedelta(hours=1))
        self.device('b', 'ios', '1.0.44', now - timedelta(hours=2))
        self.device('c', 'ios', '1.0.44', now - timedelta(hours=3), clip=True)
        self.device('d', 'android', '2.0.205', now - timedelta(hours=20))  # yesterday (UTC)
        self.device('ci-x', 'ios', '1.0.44', now)  # CI devices never count
        versions.snapshot(now)
        rows = {(r.day, r.platform, r.app_clip, r.app_version): r.devices for r in DeviceVersionDay.objects.all()}
        self.assertEqual(rows, {(date(2026, 12, 2), 'ios', False, '1.0.44'): 2,
                                (date(2026, 12, 2), 'ios', True, '1.0.44'): 1,
                                (date(2026, 12, 1), 'android', False, '2.0.205'): 1})
        # Idempotent; and a device seen again today doesn't take yesterday's count away.
        Device.objects.filter(pk='d').update(last_seen=now)
        versions.snapshot(now)
        versions.snapshot(now)
        self.assertEqual(DeviceVersionDay.objects.get(day=date(2026, 12, 1)).devices, 1)
        self.assertEqual(DeviceVersionDay.objects.get(day=date(2026, 12, 2), platform='android').devices, 1)

    def test_purge_keeps_400_days(self):
        now = datetime(2026, 12, 2, 15, 0, tzinfo=dt_timezone.utc)
        old, kept = date(2025, 10, 1), date(2025, 11, 1)
        for day in (old, kept):
            DeviceVersionDay.objects.create(day=day, platform='ios', app_version='1', devices=1)
            ApiRequestDay.objects.create(day=day, method='GET', route='/api/v2/x/', count=1)
        self.assertEqual(versions.purge(now), 2)
        self.assertEqual(list(DeviceVersionDay.objects.values_list('day', flat=True)), [kept])
        self.assertEqual(list(ApiRequestDay.objects.values_list('day', flat=True)), [kept])

    def test_share_chart(self):
        today = timezone.now().date()
        for back in range(5):
            day = today - timedelta(days=back)
            DeviceVersionDay.objects.create(day=day, platform='ios', app_version='1.0.44', devices=3)
            DeviceVersionDay.objects.create(day=day, platform='ios', app_version='1.0.45', devices=1)
            DeviceVersionDay.objects.create(day=day, platform='android', app_version='2.0.1', devices=1)
        chart = versions.share_chart(dt_timezone.utc, top=2)
        labels = [s['label'] for s in chart['series']]
        self.assertEqual(labels, ['iOS 1.0.44', 'Android 2.0.1', 'Older and other'])
        self.assertTrue(chart['share'])
        self.assertEqual(chart['series'][0]['last'], 60)
        self.assertIsNone(versions.share_chart(dt_timezone.utc, days=0))

    def test_versions_table_newest_first_per_platform(self):
        now = timezone.now()
        Device.objects.create(id='1', platform='ios', app_version='1.0.9', build='9', last_seen=now)
        Device.objects.create(id='2', platform='ios', app_version='1.0.10', build='10', sections=4, api_version=2,
                              last_seen=now)
        Device.objects.create(id='3', platform='ios', app_version='1.0.10', build='10', sections=4, api_version=2,
                              app_clip=True, last_seen=now)
        Device.objects.create(id='4', platform='android', app_version='2.0.205', last_seen=now)
        Device.objects.create(id='5', platform='android', app_version='2.0.1', last_seen=now - timedelta(days=40))
        rows = versions.versions_table(30)
        self.assertEqual([(r['platform'], r['kind'], r['app_version']) for r in rows],
                         [('android', 'App', '2.0.205'), ('ios', 'App', '1.0.10'), ('ios', 'App', '1.0.9'),
                          ('ios', 'App Clip', '1.0.10')])
        self.assertEqual(rows[1]['sections'], 4)


class DeprecationCheckTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('o', 'o@example.com', 'pw')
        self.fair = Event.objects.create(name='Fair', event_code='FAIR', start_time=timezone.now(), user=self.user)
        self.walk = Event.objects.create(name='Walk', event_code='WALK', start_time=timezone.now(), user=self.user)
        now = timezone.now()
        for pk, version, event, clip in (('1', '2.0.189', self.fair, False), ('2', '2.0.189', self.fair, True),
                                         ('3', '2.0.190', self.walk, False), ('4', '2.0.205', self.fair, False),
                                         ('5', '2.1.0', None, False), ('6', '', None, False),
                                         ('7', '2.0.100', None, False)):
            Device.objects.create(id=pk, platform='ios', app_version=version, event=event, app_clip=clip, last_seen=now)
        Device.objects.create(id='old', platform='ios', app_version='1.0', last_seen=now - timedelta(days=60))
        Device.objects.create(id='and', platform='android', app_version='1.0', last_seen=now)
        today = now.date()
        route = '/api/v2/events/{id}/bundle/'
        ApiRequestDay.objects.create(day=today, method='GET', route=route, platform='ios', app_version='2.0.189', count=7)
        ApiRequestDay.objects.create(day=today - timedelta(days=1), method='GET', route=route, platform='ios',
                                     app_version='2.0.189', count=3)
        ApiRequestDay.objects.create(day=today, method='GET', route=route, platform='ios', app_version='2.0.205', count=50)
        ApiRequestDay.objects.create(day=today, method='GET', route=route, platform='ios', app_version='', count=4)
        ApiRequestDay.objects.create(day=today, method='GET', route=route, platform='android', app_version='1.0', count=9)
        ApiRequestDay.objects.create(day=today - timedelta(days=45), method='GET', route=route, platform='ios',
                                     app_version='2.0.100', count=99)

    def test_devices_events_and_requests(self):
        r = versions.deprecation_check('ios', '2.0.205', '/api/v2/events/{id}/bundle/')
        self.assertEqual(r['devices']['active'], 7)
        self.assertEqual(r['devices']['below'], 4)
        self.assertEqual(r['devices']['unknown'], 1)
        self.assertEqual(r['devices']['by_kind'], {'app': 3, 'clip': 1})
        self.assertEqual([v['version'] for v in r['devices']['by_version']], ['2.0.190', '2.0.189', '2.0.100'])
        self.assertEqual(r['devices']['by_version'][1], {'version': '2.0.189', 'app': 1, 'clip': 1, 'total': 2})
        self.assertEqual(r['events'], [{'id': self.fair.pk, 'name': 'Fair', 'code': 'FAIR', 'devices': 2},
                                       {'id': self.walk.pk, 'name': 'Walk', 'code': 'WALK', 'devices': 1}])
        req = r['requests']
        self.assertEqual((req['below'], req['at_or_above'], req['unknown']), (10, 50, 4))  # the 45-day-old row is out
        self.assertEqual(req['by_version'], [{'version': '2.0.189', 'requests': 10}])
        self.assertEqual([d['requests'] for d in req['by_day']], [7, 3])
        self.assertIn('4 of 7 active iOS devices', r['verdict'])

    def test_nothing_below(self):
        r = versions.deprecation_check('ios', '1.0', days=90)
        self.assertEqual(r['devices']['below'], 0)
        self.assertIsNone(r['requests'])
        self.assertIn('No active iOS device is below 1.0', r['verdict'])

    def test_bad_input(self):
        self.assertIn('error', versions.deprecation_check('windows', '1.0'))
        self.assertIn('error', versions.deprecation_check('ios', 'latest'))
        self.assertEqual(versions.deprecation_check('ios', '2.0', days='x')['days'], 30)


@override_settings(API_KEY='test-key', API_REQUEST_COUNTS='manual')
class RequestCountTests(TestCase):
    def setUp(self):
        request_counts.reset()
        self.user = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Fair', event_code='FAIR2026', start_time=timezone.now(), user=self.user,
                                          public=True)
        self.client = Client()

    def tearDown(self):
        request_counts.reset()

    def counts(self):
        return {(r.route, r.platform, r.app_version): r.count for r in ApiRequestDay.objects.all()}

    def test_counts_by_route_platform_and_device_version(self):
        url = f'/api/v2/events/{self.event.id}/'
        self.client.post(url + 'join/', json.dumps({'device_id': 'd1', 'platform': 'ios', 'app_version': '1.0.44'}),
                         content_type='application/json', secure=True, HTTP_USER_AGENT=IOS, **AUTH)
        request_counts._devices.clear()  # another process: bundle/ looks the device up (once)
        for _ in range(3):
            self.client.get(url + 'bundle/', secure=True, HTTP_USER_AGENT=IOS, HTTP_X_DEVICE_ID='d1', **AUTH)
        self.client.get('/api/v2/events/lookup/?q=FAIR2026', secure=True, HTTP_USER_AGENT=ANDROID, **AUTH)
        self.client.get(url + 'bundle/', secure=True, HTTP_X_ATTND_APP_VERSION='9.9', HTTP_USER_AGENT=ANDROID, **AUTH)
        self.client.get(url + 'bundle/', secure=True)  # 401: not counted
        self.client.get(url + 'bundle/', secure=True, HTTP_X_DEVICE_ID='ci-1', **AUTH)  # CI device: not counted
        self.assertEqual(ApiRequestDay.objects.count(), 0)  # nothing written in the request path
        request_counts.flush()
        self.assertEqual(self.counts(), {
            ('/api/v2/events/{id}/join/', 'ios', '1.0.44'): 1,
            ('/api/v2/events/{id}/bundle/', 'ios', '1.0.44'): 3,
            ('/api/v2/events/lookup/', 'android', ''): 1,
            ('/api/v2/events/{id}/bundle/', 'android', '9.9'): 1,
        })
        self.assertEqual(request_counts.pending(), {})
        self.assertEqual(request_counts.flush(), 0)

    def test_device_lookup_is_cached(self):
        Device.objects.create(id='d1', platform='android', app_version='2.0.205')
        url = f'/api/v2/events/{self.event.id}/bundle/'
        self.client.get(url, secure=True, HTTP_X_DEVICE_ID='d1', **AUTH)
        with CaptureQueriesContext(connection) as queries:
            self.client.get(url, secure=True, HTTP_X_DEVICE_ID='d1', **AUTH)
        self.assertFalse([q for q in queries.captured_queries if 'SELECT "events_device"."platform"' in q['sql']])
        request_counts.flush()
        self.assertEqual(self.counts(), {('/api/v2/events/{id}/bundle/', 'android', '2.0.205'): 2})

    def test_failed_write_keeps_the_counts(self):
        from unittest.mock import patch
        request_counts.add('GET', '/api/v2/x/', 'ios', '1.0')
        with patch.object(request_counts, 'write', side_effect=RuntimeError('db down')), \
                self.assertLogs('events.request_counts', 'ERROR'):
            self.assertEqual(request_counts.flush(), 0)
        self.assertEqual(sum(request_counts.pending().values()), 1)
        request_counts.flush()
        self.assertEqual(self.counts(), {('/api/v2/x/', 'ios', '1.0'): 1})

    @override_settings(API_REQUEST_COUNTS='off')
    def test_off(self):
        self.client.get('/api/v2/events/lookup/?q=FAIR2026', secure=True, **AUTH)
        self.assertEqual(request_counts.pending(), {})


@override_settings(API_REQUEST_COUNTS='manual')
class ConcurrentFlushTests(TransactionTestCase):
    """Several processes flushing the same keys at once: the upsert adds, nothing is lost or counted twice."""

    def tearDown(self):
        request_counts.reset()

    def test_concurrent_writers_are_exact(self):
        day = timezone.now().date()
        keys = [(day, 'GET', f'/api/v2/r{i}/', 'ios', '1.0') for i in range(5)]
        barrier = threading.Barrier(8)
        errors = []

        def writer():
            try:
                barrier.wait()
                for _ in range(10):
                    request_counts.write({k: 3 for k in keys})
            except Exception as e:  # Not logged: collected for the assertion below
                errors.append(e)
            finally:
                connection.close()

        threads = [threading.Thread(target=writer) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(ApiRequestDay.objects.values_list('count', flat=True)), [240] * 5)

    def test_concurrent_add_and_flush_are_exact(self):
        barrier = threading.Barrier(6)

        def worker():
            try:
                barrier.wait()
                for i in range(200):
                    request_counts.add('GET', '/api/v2/x/', 'android', '2.0.1')
                    if i % 50 == 0:
                        request_counts.flush()
                request_counts.flush()
            finally:
                connection.close()

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        request_counts.flush()
        self.assertEqual(ApiRequestDay.objects.get().count, 1200)


class UsagePageTests(TestCase):
    def setUp(self):
        from console.testing import TwoFactorClient
        self.client = TwoFactorClient()  # a superuser
        self.admin = User.objects.create_superuser('admin@example.com', 'admin@example.com', 'pw')
        self.user = User.objects.create_user('o@example.com', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Fair', event_code='FAIR', start_time=timezone.now(), user=self.user)
        now = timezone.now()
        Device.objects.create(id='1', platform='ios', app_version='2.0.189', build='189', sections=4, api_version=2,
                              event=self.event, last_seen=now)
        Device.objects.create(id='2', platform='ios', app_version='2.0.205', build='205', app_clip=True, last_seen=now)
        versions.snapshot()
        ApiRequestDay.objects.create(day=now.date(), method='GET', route='/api/v2/events/{id}/bundle/', platform='ios',
                                     app_version='2.0.189', count=12)

    def test_versions_table_chart_and_check(self):
        self.client.force_login(self.admin)
        url = reverse('console:admin_usage')
        html = self.client.get(url).content.decode()
        self.assertIn('App versions in use', html)
        self.assertIn('App Clip', html)
        self.assertIn('189', html)
        self.assertIn('Version share, last 90 days', html)
        self.assertIn('iOS 2.0.189', html)
        self.assertIn('Deprecation check', html)
        html = self.client.get(url, {'platform': 'ios', 'min_version': '2.0.205',
                                     'route': '/api/v2/events/{id}/bundle/', 'days': '30'}).content.decode()
        self.assertIn('1 of 2 active iOS devices (50%) are below 2.0.205.', html)
        self.assertIn('12 requests to /api/v2/events/{id}/bundle/ came from versions below it.', html)
        self.assertIn('FAIR', html)
        bad = self.client.get(url, {'platform': 'ios', 'min_version': 'x'}).content.decode()
        self.assertIn('min_version must be a version', bad)

    def test_organizers_cannot_see_it(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('console:admin_usage')).status_code, 404)


class McpToolTests(TestCase):
    def test_deprecation_check_tool(self):
        from agent import registry
        admin = User.objects.create_superuser('admin@example.com', 'admin@example.com', 'pw')
        organizer = User.objects.create_user('o@example.com', 'o@example.com', 'pw')
        Device.objects.create(id='1', platform='android', app_version='2.0.1', last_seen=timezone.now())
        self.assertIn('deprecation_check', [d['name'] for d in registry.function_definitions(admin)])
        self.assertNotIn('deprecation_check', [d['name'] for d in registry.function_definitions(organizer)])
        out = registry.call_function(admin, 'deprecation_check', {'platform': 'android', 'min_version': '2.0.2'})
        self.assertEqual(out['devices']['below'], 1)
        self.assertEqual(registry.call_function(organizer, 'deprecation_check', {}), {'error': 'Not available to you.'})


class SchedulerTests(TestCase):
    def test_daily_step(self):
        Device.objects.create(id='1', platform='ios', app_version='1.0', last_seen=timezone.now())
        self.assertIn('version rows', versions.daily())
        self.assertEqual(DeviceVersionDay.objects.get().devices, 1)
