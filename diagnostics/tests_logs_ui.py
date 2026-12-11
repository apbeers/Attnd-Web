"""The reading side of unified logging (docs/shared/logging.md §7): Platform → Logs, the MCP log tools, and the browser's own
capture (`POST /console/log/`, console/static/console/log.js)."""
import json
from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import Http404
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from console.testing import TwoFactorClient
from diagnostics import errors, query, views_logs
from diagnostics.models import LEVELS, ErrorGroup, LogRecord, RequestLog, Span, TaskRun
from events.models import Event

SYNC = override_settings(DIAGNOSTICS_CAPTURE='sync')


class LogData(TestCase):
    def setUp(self):
        cache.clear()
        self.now = now = timezone.now()
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw', is_staff=True)
        self.organizer = User.objects.create_user('org', 'org@example.com', 'pw')
        self.event = Event.objects.create(name='Fair', event_code='FAIR26', status='published', user=self.organizer,
                                          start_time=now, end_time=now + timedelta(hours=8))
        RequestLog.objects.create(req_id='req-q1234567', ts=now, method='GET', route='/api/v2/events/{id}/bundle/',
                                  status=500, ms=400, keep='error', event_id=self.event.pk)
        Span.objects.create(req_id='req-q1234567', ts=now + timedelta(milliseconds=100), kind='google',
                            op='geocode', ms=120, ok=False, status='timeout')
        self.group, _ = errors.assign({'source': 'server', 'event': 'server.exception',
                                       'error': {'type': 'KeyError'}, 'release': 'v1', '_ts': now})
        self.error = LogRecord.objects.create(
            received_at=now, ts=now, level=LEVELS.index('error'), cat='server', name='server.exception',
            msg='<script>alert(1)</script> boom', req_id='req-q1234567', event_id=self.event.pk, source='server',
            group=self.group, error={'type': 'KeyError', 'where': 'events/x.py:f'})
        LogRecord.objects.create(received_at=now, ts=now - timedelta(seconds=1), level=LEVELS.index('info'),
                                 cat='server', name='server.request', req_id='req-q1234567', source='server',
                                 event_id=self.event.pk)
        LogRecord.objects.create(received_at=now, ts=now - timedelta(seconds=5), level=LEVELS.index('info'), cat='net',
                                 name='net.request.finished', req_id='req-q1234567', session_key='1b7e0a2c3d4e5f60',
                                 source='ios', event_id=self.event.pk)
        self.run = TaskRun.objects.create(name='scheduler:watch', key='scheduler:watch', ts=now, outcome='failed',
                                          ms=3000, event_id=self.event.pk, detail='site down')
        LogRecord.objects.create(received_at=now, ts=now + timedelta(seconds=1), level=LEVELS.index('warning'),
                                 cat='server', name='server.log', msg='site down', task='scheduler:watch',
                                 source='server')
        Span.objects.create(task='scheduler:watch', task_run=self.run.pk, ts=now, kind='anthropic', op='messages',
                            ms=900)
        self.client = TwoFactorClient()


class PageTests(LogData):
    def urls(self):
        return [reverse('diagnostics:logs'), reverse('diagnostics:log_errors'),
                reverse('diagnostics:log_error', args=[self.group.pk]), reverse('diagnostics:log_slow'),
                reverse('diagnostics:log_request', args=['req-q1234567']),
                reverse('diagnostics:log_event') + '?event=FAIR26',
                reverse('diagnostics:log_session', args=['1b7e0a2c3d4e5f60']), reverse('diagnostics:log_tasks'),
                reverse('diagnostics:log_task', args=[self.run.pk])]

    def test_staff_only(self):
        self.client.force_login(self.organizer)
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.client.force_login(self.staff)
        for url in self.urls():
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200, url)
            self.assertContains(page, 'Copy for Claude')
            self.assertNotContains(page, '<script>alert(1)</script>')  # app text is escaped

    def test_platform_area_opens_on_logs(self):
        from platform_admin import areas
        self.assertIn({'key': 'diagnostics', 'label': 'Logs', 'url': reverse('diagnostics:logs')},
                      areas.visible(self.staff))

    def test_search_filters_and_links(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('diagnostics:logs'), {'event': 'fair26', 'level': 'error'})
        self.assertEqual(page.context['pager'].paginator.count, 1)
        self.assertContains(page, reverse('diagnostics:log_request', args=['req-q1234567']))
        self.assertContains(page, reverse('diagnostics:log_error', args=[self.group.pk]))
        self.assertIn('event: fair26', page.context['copy'])
        self.assertIn('server.exception', page.context['copy'])
        bad = self.client.get(reverse('diagnostics:logs'), {'event': 'NOPE'})
        self.assertContains(bad, 'No event with the code')
        by_user = self.client.get(reverse('diagnostics:logs'), {'user': 'staff@example.com'})
        self.assertNotIn('staff@example.com', by_user.context['copy'])  # never the email in the copied text

    def test_request_page_waterfall_and_lines(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('diagnostics:log_request', args=['req-q1234567']))
        bar = page.context['bars'][0]
        self.assertEqual((bar['offset_ms'], bar['start_pct'], bar['width_pct']), (100, 25.0, 30.0))
        self.assertContains(page, '--start: 25.0%; --width: 30.0%')
        self.assertEqual(len(page.context['server']), 2)
        self.assertEqual(len(page.context['app']), 1)
        self.assertIn('GET /api/v2/events/{id}/bundle/ → 500', page.context['copy'])
        self.assertEqual(self.client.get(reverse('diagnostics:log_request', args=['nothing'])).status_code, 404)

    def test_error_group_page_and_status(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('diagnostics:log_error', args=[self.group.pk]))
        self.assertEqual(page.context['events'][0]['code'], 'FAIR26')
        self.assertEqual(len(page.context['occurrences'][0]['rows']), 3)  # the lines before it, then the error
        url = reverse('diagnostics:log_error_status', args=[self.group.pk])
        self.assertContains(page, 'component--error_group')  # the error_group component with Mark known / fixed
        self.assertContains(page, f'action="{url}"')
        from console import components as C
        card = C.load(self.staff, 'error_group', {'error_group_id': self.group.pk})
        self.assertEqual({(a['name'], a['fields']['status'], a['url']) for a in card['actions']},
                         {('set_error_group_status', 'known', url), ('set_error_group_status', 'fixed', url)})
        with self.assertRaises(Http404):
            C.load(self.organizer, 'error_group', {'error_group_id': self.group.pk})
        listing = self.client.get(reverse('diagnostics:log_errors'), {'status': 'new'})
        self.assertEqual(listing.context['groups'][0]['event_labels'][0]['label'], 'FAIR26')
        url = reverse('diagnostics:log_error_status', args=[self.group.pk])
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.post(url, {'status': 'fixed'}).status_code, 404)
        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(url, {'status': 'fixed'}),
                             reverse('diagnostics:log_error', args=[self.group.pk]))
        self.group.refresh_from_db()
        self.assertEqual((self.group.status, self.group.fixed_release), ('fixed', 'v1'))
        entry = LogEntry.objects.get(object_id=str(self.group.pk))
        self.assertEqual(entry.user_id, self.staff.pk)
        self.client.post(url, {'status': 'nonsense'})
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, 'fixed')

    def test_an_alert_link_opens_its_occurrence(self):
        ref = errors.reference(self.group.pk, self.error.pk)
        parts = errors.alert_parts(self.group, 'new', self.error)
        self.assertEqual(parts['ref'], ref)
        self.assertTrue(parts['link'].endswith('#ref'))
        path = parts['link'].split('#')[0]
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(path).status_code, 404)  # staff only
        self.client.force_login(self.staff)
        page = self.client.get(path)
        self.assertEqual(page.context['this']['record']['id'], self.error.pk)
        self.assertEqual([r['id'] for r in page.context['this']['rows']][-1], self.error.pk)
        self.assertEqual(len(page.context['this']['rows']), 3)  # the 2 lines before it in its request, then it
        self.assertContains(page, 'id="ref"')
        self.assertContains(page, 'log-row--current')
        self.assertIn(f'reference: {ref}', page.context['copy'])
        self.assertIn(f'python manage.py logs ref {ref}', page.context['copy'])
        # The search's reference field (or a reference typed as text) opens the same page.
        for params in ({'ref': ref}, {'text': ref.lower()}):
            self.assertRedirects(self.client.get(reverse('diagnostics:logs'), params), f'{path}#ref',
                                 fetch_redirect_response=False)
        other = self.client.get(reverse('diagnostics:log_error', args=[self.group.pk]),
                                {'ref': errors.reference(self.group.pk + 1, self.error.pk)})
        self.assertIsNone(other.context['this'])
        self.assertContains(other, 'not a reference to this error group')
        self.error.delete()
        gone = self.client.get(path)
        self.assertIsNone(gone.context['this'])
        self.assertContains(gone, 'no longer stored')

    def test_event_timeline_and_tasks(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('diagnostics:log_event'), {'event': 'FAIR26', 'around': self.now.isoformat()})
        self.assertEqual({i['kind'] for i in page.context['items']}, {'record', 'request', 'task'})
        self.assertContains(self.client.get(reverse('diagnostics:log_event'), {'event': 'ZZZ'}), 'No event')
        tasks = self.client.get(reverse('diagnostics:log_tasks'), {'failed': '1'})
        self.assertEqual(tasks.context['runs'][0]['id'], self.run.pk)
        run = self.client.get(reverse('diagnostics:log_task', args=[self.run.pk]))
        self.assertEqual(len(run.context['bars']), 1)
        self.assertEqual(run.context['rows'][0]['msg'], 'site down')

    def test_copy_text_is_bounded(self):
        line = {'ts': self.now.isoformat(), 'level': 'error', 'source': 'server', 'event': 'x.y', 'msg': 'm' * 500}
        text = views_logs.copy_text('t', [('a', 1)], [line] * 200)
        self.assertLessEqual(len(text), views_logs.COPY_CHARS)
        self.assertIn(f'Lines ({views_logs.COPY_LINES} of 200)', text)


class QueryAdditionTests(LogData):
    def test_task_run_and_group_events(self):
        data = query.task_run(self.run.pk)
        self.assertEqual((len(data['spans']), len(data['records'])), (1, 1))
        self.assertIsNone(query.task_run(999999))
        self.assertIsNone(query.task_run('x'))
        self.assertEqual(query.group_events([self.group.pk]), {self.group.pk: [{'event_id': self.event.pk, 'n': 1}]})
        self.assertEqual(query.error_groups()[0]['events'], [{'event_id': self.event.pk, 'n': 1}])
        self.assertEqual(query.error_group(self.group.pk)['events'][0]['event_id'], self.event.pk)


class McpLogToolsTests(LogData):
    def test_tools_are_staff_only_and_bounded(self):
        from agent import registry
        names = {'search_logs', 'get_request', 'list_error_groups', 'get_error_group', 'slow_endpoints',
                 'event_timeline', 'log_stats'}
        self.assertTrue(names <= {t['name'] for t in registry.function_definitions(self.staff)})
        self.assertFalse(names & {t['name'] for t in registry.function_definitions(self.organizer)})
        self.assertEqual(registry.call_function(self.organizer, 'search_logs', {}), {'error': 'Not available to you.'})
        out = registry.call_function(self.staff, 'search_logs', {'event': 'FAIR26', 'level': 'error', 'limit': 9999})
        self.assertEqual(out['count'], 1)
        self.assertNotIn('received_at', out['records'][0])
        self.assertIn('error', registry.call_function(self.staff, 'search_logs', {'since': 'last tuesday'}))
        self.assertEqual(registry.call_function(self.staff, 'get_request', {'req_id': 'req-q1234567'})['request']['status'], 500)
        self.assertIn('error', registry.call_function(self.staff, 'get_request', {'req_id': 'nope'}))
        self.assertEqual(registry.call_function(self.staff, 'list_error_groups', {'status': 'new'})['count'], 1)
        group = registry.call_function(self.staff, 'get_error_group', {'group_id': self.group.pk})
        self.assertEqual(len(group['occurrences']), 1)
        self.assertIn('error', registry.call_function(self.staff, 'get_error_group', {}))
        by_ref = registry.call_function(self.staff, 'get_error_group', {'ref': errors.reference(self.group.pk, self.error.pk)})
        self.assertEqual((by_ref['group']['id'], by_ref['occurrence']['record']['id']), (self.group.pk, self.error.pk))
        self.assertEqual(len(by_ref['occurrence']['before']), 2)
        self.assertIn('error', registry.call_function(self.staff, 'get_error_group', {'ref': 'not one'}))
        self.assertIsInstance(registry.call_function(self.staff, 'slow_endpoints', {})['routes'], list)
        timeline = registry.call_function(self.staff, 'event_timeline', {'event': 'FAIR26', 'around': self.now.isoformat()})
        self.assertTrue(timeline['items'])
        self.assertIn('cap_bytes', registry.call_function(self.staff, 'log_stats', {}))

    def test_long_stacks_are_cut(self):
        from diagnostics.reads import compact
        out = compact({'v': 2, 'error': {'type': 'X', 'stack': list(range(30))}})
        self.assertEqual((len(out['error']['stack']), out['error']['frames_cut'], 'v' in out), (6, 30, False))


@SYNC
class BrowserCaptureTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('org', 'org@example.com', 'pw')
        self.other = User.objects.create_user('other', 'other@example.com', 'pw')
        now = timezone.now()
        self.event = Event.objects.create(name='Fair', event_code='FAIR26', user=self.user, start_time=now)
        self.theirs = Event.objects.create(name='Other', event_code='OTHER1', user=self.other, start_time=now)
        self.client = Client()
        self.url = reverse('console:log')

    def post(self, entries, **extra):
        return self.client.post(self.url, json.dumps({'entries': entries}), content_type='application/json',
                                HTTP_USER_AGENT='Mozilla/5.0 Chrome/150.0 Safari/537.36', **extra)

    def test_signed_in_only(self):
        self.assertIn(self.post([]).status_code, (302, 403))
        self.assertFalse(LogRecord.objects.exclude(source=LogRecord.SOURCE_SERVER).exists())  # a slow CI request may log itself

    def test_records_are_validated_and_scrubbed(self):
        self.client.force_login(self.user)
        page = reverse('console:event', args=[self.event.pk])
        response = self.post([
            {'event': 'browser.error', 'msg': 'x is undefined ana@example.com', 'page': page + '?q=secret',
             'session_id': '0123456789abcdef',
             'f': {'message': 'x is undefined', 'source': '/static/console/console.js', 'line': 12, 'col': 4,
                   'password': 'hunter2'},
             'stack': ['at f (https://attnd.app/static/console/console.js?v=1:12:4)']},
            {'event': 'browser.fetch_failed', 'msg': '500 from /console/events/{id}/', 'page': page,
             'f': {'path': '/console/events/12/?token=abc', 'status': 500, 'req_id': 'abcd1234ef', 'ms': 80}},
            {'event': 'server.exception', 'msg': 'not mine'},
            {'event': 'browser.rejection', 'page': reverse('console:event', args=[self.theirs.pk]),
             'f': {'message': 'nope'}},
        ])
        self.assertEqual(response.json(), {'accepted': 3})
        error = LogRecord.objects.get(name='browser.error')
        self.assertEqual((error.source, error.user_id, error.event_id, error.os, error.session_key),
                         ('browser', self.user.pk, self.event.pk, 'Chrome', '0123456789abcdef'))
        self.assertEqual(error.screen, 'console:event')
        self.assertEqual(error.fields['page'], 'console:event')
        self.assertNotIn('password', error.fields)
        self.assertNotIn('ana@example.com', error.msg)
        self.assertNotIn('?v=1', json.dumps(error.error))
        self.assertIsNotNone(error.group_id)  # errors are grouped like any other source
        fetch = LogRecord.objects.get(name='browser.fetch_failed')
        self.assertEqual((fetch.req_id, fetch.fields['status']), ('abcd1234ef', 500))
        self.assertNotIn('token', fetch.fields['path'])
        rejection = LogRecord.objects.get(name='browser.rejection')
        self.assertIsNone(rejection.event_id)  # not one of their events

    def test_bad_bodies_and_rate_limit(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url, 'nope', content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(self.url, json.dumps({'entries': 3}),
                                          content_type='application/json').status_code, 400)
        with override_settings(RATE_LIMITS={'browser_log_user': (2, 600)}):
            cache.clear()
            self.post([])
            self.post([])
            self.assertEqual(self.post([]).status_code, 429)

    def test_log_js_is_on_console_pages_for_signed_in_people(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('console:dashboard') + '?page=1', follow=True).content.decode()
        self.assertIn('console/log.js', page)
        self.assertIn(f'data-log-url="{self.url}"', page)
