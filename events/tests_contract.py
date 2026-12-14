"""API contract guard.

`contract/v2.json` is a snapshot of every v2 endpoint and the shape (keys and JSON types) of every
response and push payload the apps decode. This test rebuilds the snapshot from the real views and
compares:

- a key, endpoint or push type that disappears, or a type that changes, is a BREAKING change for
  apps already in users' hands. Restore it, or follow "Breaking changes" in API_CHANGES.md.
- a new key or endpoint is an additive change. Record it with:

      UPDATE_CONTRACT=1 uv run python manage.py test events.tests_contract

  and document it in API_V2.md and API_CHANGES.md in the same commit.

Ticketing (API-017) is parked on git branch `parked/tickets`: its `tickets/` and `door/` endpoints are gone from
v2 (no app calls them), but the bundle's `tickets` and `event.tickets_url` keys stay, always null.
"""
import json
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import get_resolver
from django.utils import timezone

from events import push
from events.models import Device, Event, Location, Notification, ScheduledItem

CONTRACT = Path(settings.BASE_DIR) / 'contract' / 'v2.json'
AUTH = {'HTTP_AUTHORIZATION': 'Bearer contract-key'}


def shape(value):
    """JSON type structure of a value: objects keep their keys, lists describe their first element."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, int):
        return 'integer'
    if isinstance(value, float):
        return 'number'
    if isinstance(value, str):
        return 'string'
    return 'null'


def diff(old, new, path='$'):
    """Return (breaking, additive) lists of human-readable differences between two shapes."""
    breaking, additive = [], []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in old:
            if key not in new:
                breaking.append(f'{path}.{key} removed')
            else:
                b, a = diff(old[key], new[key], f'{path}.{key}')
                breaking += b
                additive += a
        additive += [f'{path}.{key} added' for key in new if key not in old]
    elif isinstance(old, list) and isinstance(new, list):
        if old and new:
            return diff(old[0], new[0], f'{path}[]')
        if old and not new:
            breaking.append(f'{path}[] no longer has items in the sample')
        elif new and not old:
            additive.append(f'{path}[] now has items')
    elif old != new and 'null' not in (old, new):
        breaking.append(f'{path} changed type {old} -> {new}')
    return breaking, additive


@override_settings(API_KEY='contract-key', SITES_HOST='sites.example')
class ApiContractTests(TestCase):
    """Builds a fully populated event so every field has a real (non-null) value."""

    def setUp(self):
        user = User.objects.create_user('contract', 'c@example.com', 'pw')
        start = timezone.now() + timedelta(hours=2)
        self.event = Event.objects.create(
            name='Contract Fair', event_code='CONTRACT', description='Desc', address='1 Main St',
            latitude=32.75, longitude=-97.33, start_time=start, end_time=start + timedelta(hours=8),
            timezone='America/Chicago', user=user, public=True, paid=True, accent_color='#FF6600',
            logo_url='https://example.com/logo.png', plan=Event.PLAN_STUDIO,
            # API-023: a colour theme, so event.theme is an object in the bundle sample.
            theme={'light': {'primary': '#B23A1E', 'secondary': '#F2A65A', 'tertiary': '#1F7A8C'},
                   'dark': {'primary': '#F4895F', 'secondary': '#7A3B24', 'tertiary': '#4FB3C4'}})
        # API-016: a published Attnd Studio site, so event.website_url is a string in the sample.
        from studio import publishing
        site = publishing.ensure_site(self.event, user)
        publishing.publish(site, publishing.new_version(site, user, files={'index.html': '<h1>Fair</h1>'}), user)
        loc = Location.objects.create(
            event=self.event, user=user, name='Stage', snippet='Main stage', description='Big',
            category='Stage', website='https://example.com', image_url='https://example.com/s.jpg',
            address='2 Main St', latitude=32.751, longitude=-97.331, tags=['live music'],
            context={'about': 'Big stage', 'menu': [{'name': 'Taco', 'price': '$4', 'note': 'Vegetarian'}],
                     'hours': '9–5', 'accessibility': 'Ramp', 'age_limit': 'All ages',
                     'links': [{'title': 'Stage', 'url': 'https://example.com/stage'}]})
        ScheduledItem.objects.create(
            event=self.event, user=user, location=loc, name='Band', description='Live',
            start_time=start, end_time=start + timedelta(hours=1), tags=['Music'],
            context={'about': 'Loud', 'performers': [{'name': 'Band', 'bio': 'From here', 'genres': ['rock'],  # API-036
                                                      'links': [{'title': 'IG', 'url': 'https://instagram.com/band'}]}],
                     'age_limit': '18+', 'price': '$5', 'accessibility': 'Seats',
                     'links': [{'title': 'Band', 'url': 'https://example.com/band'}]})
        # API-018: every context key filled, so the snapshot records the whole shape.
        self.event.context = {
            'about': 'About', 'faq': [{'q': 'Q?', 'a': 'A.'}],
            'amenities': [{'kind': 'water', 'name': 'Water', 'location_id': loc.id, 'note': 'Free'}],
            'accessibility': 'Ramps', 'policies': 'Clear bags', 'getting_there': 'Bus 1', 'weather_plan': 'Tents',
            'links': [{'title': 'Site', 'url': 'https://example.com'}],
            # API-036: the organizer and sponsors, with their links
            'involved': [{'name': 'Fair Org', 'role': 'organizer', 'note': 'Runs it',
                          'links': [{'title': 'Site', 'url': 'https://fair.example.org'}]}]}
        self.event.save()
        self.notification = Notification.objects.create(
            event=self.event, user=user, title='Hello', body='Doors open', send_time=start, sent=True, sent_at=start)
        self.urgent = Notification.objects.create(
            event=self.event, user=user, title='Cancelled', body='Rain', send_time=start, priority='urgent')
        Device.objects.create(id='contract-device', platform='ios', push_token='tok', subscribed=True,
                              event=self.event)
        self.client = Client()
    def call(self, method, path, body=None):
        if method == 'get':
            resp = self.client.get(path, secure=True, **AUTH)
        else:
            resp = self.client.post(path, json.dumps(body or {}), content_type='application/json',
                                    secure=True, **AUTH)
        self.assertEqual(resp.status_code, 200, f'{method.upper()} {path}: {resp.content[:300]}')
        return resp.json()

    def sections_bundle(self, event_id):
        resp = self.client.get(f'/api/v2/events/{event_id}/bundle/', secure=True, HTTP_X_ATTND_SECTIONS='1', **AUTH)
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return resp.json()

    def symbols(self):
        resp = self.client.post('/api/diagnostics/symbols/?platform=android&version=2.0.1&build=2001',
                                b'com.a.B -> a.a:\n    void b() -> b\n', content_type='text/plain', secure=True, **AUTH)
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()

    def build(self):
        e = self.event.id
        device = {'device_id': 'contract-device', 'platform': 'ios', 'push_token': 'tok',
                  'app_version': '2.0.1', 'subscribed': True}
        responses = {
            'GET events/nearby/': self.call('get', '/api/v2/events/nearby/?lat=32.75&lng=-97.33'),
            'GET events/lookup/': self.call('get', '/api/v2/events/lookup/?q=CONTRACT'),
            'GET events/<id>/bundle/': self.call('get', f'/api/v2/events/{e}/bundle/'),
            # API-024: an app that draws layout sections gets bundle.layout (and the Home tab when listed).
            'GET events/<id>/bundle/ (X-Attnd-Sections)': self.sections_bundle(e),
            'POST events/<id>/join/': self.call('post', f'/api/v2/events/{e}/join/', device),
            'POST events/<id>/leave/': self.call('post', f'/api/v2/events/{e}/leave/', {'device_id': 'contract-device'}),
            'POST devices/': self.call('post', '/api/v2/devices/', device),
            'POST events/<id>/usage/': self.call('post', f'/api/v2/events/{e}/usage/', {
                'platform': 'ios', 'events': [{'name': 'tab_view', 'detail': 'map', 'count': 2}]}),
            # Unversioned and frozen: old builds rely on it to learn they must update.
            'GET /api/app-status/': self.call('get', '/api/app-status/?platform=ios&version=2.0.1&api=2'),
            # API-013: debug logs and anonymous crash/hang reports.
            'POST diagnostics/logs/': self.call('post', '/api/v2/diagnostics/logs/', {
                'session': 'D-7K3QX', 'platform': 'ios', 'reason': 'debug_mode', 'entries': [{
                    'v': 1, 'ts': timezone.now().isoformat(), 'level': 'info', 'cat': 'net',
                    'event': 'net.request.finished', 'msg': 'ok'}]}),
            'POST diagnostics/reports/': self.call('post', '/api/v2/diagnostics/reports/', {
                'platform': 'android', 'reports': [{'kind': 'crash', 'stack': 'x'}]}),
            # API-033: "Report this answer" for Ask Attnd.
            'POST events/<id>/assistant/reports/': self.call('post', f'/api/v2/events/{e}/assistant/reports/', {
                'answer': 'Taco Row is by the north gate.', 'question': 'tacos?', 'reason': 'wrong',
                'device_id': 'contract-device', 'platform': 'ios', 'app_version': '2.0.1'}),
            # Unversioned, CI only (attnd-android's release job).
            'POST /api/diagnostics/symbols/': self.symbols(),
        }
        payloads = {}

        # Keys: "<service>:<type>", plus ":urgent" for urgent announcements (API-011) and "apns:liveactivity"
        # for the Live Activity update that goes with them.
        def apns(tokens, payload, push_type='alert', **kwargs):
            if push_type == 'liveactivity':
                payloads['apns:liveactivity'] = payload
            else:
                urgent = ':urgent' if payload.get('priority') == 'urgent' else ''
                payloads[f"apns:{payload['type']}{urgent}"] = payload
            return push.SendResult()

        def fcm(tokens, data, notification=None, **kwargs):
            urgent = ':urgent' if data.get('priority') == 'urgent' else ''
            payloads[f"fcm:{data['type']}{urgent}"] = {'data': data, 'notification': notification}
            return push.SendResult()

        Device.objects.create(id='contract-android', platform='android', push_token='tok2', subscribed=True,
                              event=self.event)
        Device.objects.create(id='contract-ios', platform='ios', push_token='tok3', subscribed=True,
                              event=self.event, live_activity_token='ab12')
        with patch('events.push.send_apns', side_effect=apns), patch('events.push.send_fcm', side_effect=fcm):
            Notification.objects.filter(pk=self.notification.pk).update(sent=False)
            push.send_notification(self.notification)
            push.send_notification(self.urgent)
            push.notify_content_updated(self.event)

        resolver = get_resolver().url_patterns
        v2 = next(p for p in resolver if str(p.pattern) == 'api/v2/')
        endpoints = sorted(str(p.pattern) for p in v2.url_patterns)
        return {
            'endpoints': endpoints,
            'responses': {k: shape(v) for k, v in responses.items()},
            'push': {k: shape(v) for k, v in sorted(payloads.items())},
        }

    def test_parked_ticket_keys_stay_null(self):
        # API-017 is parked: installed apps decode these keys, so they never go away, they're just always null.
        bundle = self.call('get', f'/api/v2/events/{self.event.id}/bundle/')
        self.assertIn('tickets', bundle)
        self.assertIsNone(bundle['tickets'])
        self.assertIsNone(bundle['event']['tickets_url'])
        self.assertIsNone(self.call('get', '/api/v2/events/lookup/?q=CONTRACT')['event']['tickets_url'])
        self.assertEqual(self.client.get('/api/v2/tickets/mine/', secure=True, **AUTH).status_code, 404)

    def test_contract_matches_snapshot(self):
        current = self.build()
        if os.environ.get('UPDATE_CONTRACT'):
            CONTRACT.parent.mkdir(exist_ok=True)
            CONTRACT.write_text(json.dumps(current, indent=2) + '\n')
            self.skipTest(f'wrote {CONTRACT}')
        self.assertTrue(CONTRACT.exists(), 'contract/v2.json is missing: run with UPDATE_CONTRACT=1')
        saved = json.loads(CONTRACT.read_text())

        breaking = [f'endpoint {p} removed' for p in saved['endpoints'] if p not in current['endpoints']]
        additive = [f'endpoint {p} added' for p in current['endpoints'] if p not in saved['endpoints']]
        for section in ('responses', 'push'):
            b, a = diff(saved[section], current[section], section)
            breaking += b
            additive += a

        self.assertFalse(breaking, 'BREAKING API change for apps already installed:\n  ' + '\n  '.join(breaking)
                         + '\nRestore the old shape, or follow "Breaking changes" in API_CHANGES.md.')
        self.assertFalse(additive, 'Additive API change not recorded:\n  ' + '\n  '.join(additive)
                         + '\nRun `UPDATE_CONTRACT=1 uv run python manage.py test events.tests_contract`, then '
                           'document it in API_V2.md and add an API_CHANGES.md entry.')

    def test_diff_classifies_changes(self):
        old = {'a': 'string', 'b': {'c': 'integer'}, 'l': [{'x': 'string'}]}
        b, a = diff(old, {'a': 'integer', 'b': {'c': 'integer', 'd': 'string'}, 'l': [{}]})
        self.assertIn('$.a changed type string -> integer', b)
        self.assertIn('$.l[].x removed', b)
        self.assertEqual(a, ['$.b.d added'])
        # null <-> a type is not a change: optional values are null in some samples.
        self.assertEqual(diff({'a': 'string'}, {'a': 'null'}), ([], []))
