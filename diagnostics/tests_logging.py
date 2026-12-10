"""Unified logging, record format v2 (docs/shared/logging.md): context, the facade, capture, kept requests, spans, task runs,
v2 uploads (API-032), error groups and alerts, purge, `manage.py logs` and diagnostics/query.py."""
import json
import logging
from datetime import timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from diagnostics import capture, context, db_watch, errors, log, query, records
from diagnostics.models import (LEVELS, DiagnosticReport, ErrorGroup, LogRecord, RequestLog, Span, TaskRun)
from diagnostics.purge import purge

KEY = 'diag-v2-test-key'
SYNC = override_settings(DIAGNOSTICS_CAPTURE='sync', ADMINS=[('Owner', 'owner@example.com')])


def v2(**overrides):
    entry = {'v': 2, 'ts': timezone.now().isoformat(), 'level': 'error', 'cat': 'net', 'event': 'net.request.failed',
             'msg': 'GET bundle failed', 'f': {'method': 'GET', 'path': '/api/v2/events/{id}/bundle/',
                                                'req_id': 'abcd1234ef', 'ms': 30000, 'error': 'timeout'},
             'error': {'type': 'URLError', 'domain': 'NSURLErrorDomain', 'code': -1001, 'message': 'timed out',
                       'stack': [{'file': 'Attnd/APIClient.swift', 'func': 'perform', 'line': 12, 'own': True}]},
             'event_id': 5, 'req_id': 'abcd1234ef', 'session_id': '1b7e0a2c3d4e5f60', 'screen': 'schedule'}
    entry.update(overrides)
    return entry


def body(entries=None, **overrides):
    data = {'v': 2, 'source': 'ios', 'env': 'prod', 'reason': 'error', 'anon_id': '9f2c41d07a3b5e68',
            'session_id': '1b7e0a2c3d4e5f60', 'app': '2.0.194', 'build': '194', 'os': 'iOS 27.2',
            'model': 'iPhone18,1', 'entries': entries if entries is not None else [v2()]}
    data.update(overrides)
    return data


class RedactionTests(SimpleTestCase):
    def test_free_text_is_scrubbed(self):
        text = records.redact_text('mail ana@example.com Bearer abcdefghijklmnop token=s3cr3tvalue '
                                   'GET https://attnd.app/api/v2/x?q=tacos&key=1 id 0b5ad7d2-6e2a-4f1f-9c0f-9a1d2e3f4a5b '
                                   'eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl')
        for leaked in ('ana@example.com', 'abcdefghijklmnop', 's3cr3tvalue', 'q=tacos', '0b5ad7d2', 'eyJhbGciOi'):
            self.assertNotIn(leaked, text)
        self.assertIn('https://attnd.app/api/v2/x', text)

    def test_has_flags_are_kept_but_only_as_booleans(self):
        out = records.scrub({'has_push_token': True, 'has_live_activity_token': False, 'push_token': 'abc',
                             'has_token_value': 'abc123', 'email': 'x@y.z'})
        self.assertEqual(out, {'has_push_token': True, 'has_live_activity_token': False})

    def test_catalogue_flags(self):
        self.assertEqual(records.catalogue_flags('nope.thing', {}), ['unknown_event'])
        self.assertEqual(records.catalogue_flags('net.request.failed', {'method': 'GET'}),
                         ['missing:path', 'missing:req_id', 'missing:ms', 'missing:error'])

    def test_sql_template(self):
        self.assertEqual(db_watch.template("SELECT * FROM t WHERE a = 'x''y' AND b IN (%s, %s, %s) AND c > 12"),
                         'SELECT * FROM t WHERE a = ? AND b IN (?…) AND c > ?')


class ContextTests(SimpleTestCase):
    def test_env_and_process(self):
        with override_settings(SITE_URL='https://attnd.app'):
            self.assertEqual(context.env(), 'prod')
        with override_settings(SITE_URL='https://dev.attnd.app'):
            self.assertEqual(context.env(), 'dev')
        context.process.cache_clear()
        with patch.dict('os.environ', {'HEROKU_SLUG_COMMIT': 'abcdef1234567890', 'HEROKU_RELEASE_VERSION': 'v240'}):
            context._git_sha.cache_clear()
            facts = context.process()
            self.assertEqual((facts['source'], facts['app'], facts['build']), ('server', 'abcdef123456', 'v240'))
            self.assertEqual(context.release(), 'v240')
        context.process.cache_clear()
        context._git_sha.cache_clear()

    def test_nested_scopes(self):
        with context.scope(task='agent:1', user_id=3):
            with context.scope(req_id='r1'):
                self.assertEqual(context.envelope(), {'task': 'agent:1', 'user_id': 3, 'req_id': 'r1'})
            self.assertEqual(context.envelope(), {'task': 'agent:1', 'user_id': 3})
        self.assertEqual(context.envelope(), {})

    def test_build_fills_the_envelope(self):
        with context.scope(req_id='r1', event_id=7):
            record = log.build('task.run', 'msg for ana@example.com', fields={'name': 'x', 'outcome': 'ok', 'ms': 1,
                                                                              'token': 'secret'})
        self.assertEqual((record['v'], record['source'], record['cat'], record['level']), (2, 'server', 'task', 'info'))
        self.assertEqual((record['req_id'], record['event_id']), ('r1', 7))
        self.assertNotIn('token', record['f'])
        self.assertNotIn('ana@', record['msg'])
        self.assertNotIn('flags', record)
        self.assertEqual(log.build('made.up.event')['flags'], ['unknown_event'])


@SYNC
class CaptureTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_off_stores_nothing(self):
        with override_settings(DIAGNOSTICS_CAPTURE='off'):
            log.error('error.caught', 'x', domain='d', code=1, type='T')
        self.assertFalse(LogRecord.objects.exists())

    def test_info_is_stored_debug_waits_for_its_scope(self):
        log.info('mail.sent', 'invite email sent', kind='invite', status='sent', recipients=1)
        log.debug('ext.call', 'x', service='google', op='geocode', ms=3)  # no scope: dropped
        self.assertEqual(list(LogRecord.objects.values_list('name', flat=True)), ['mail.sent'])
        row = LogRecord.objects.get()
        self.assertEqual((row.source, row.cat, row.level, row.env), ('server', 'mail', LEVELS.index('info'), context.env()))

    def test_python_warnings_and_exceptions_are_captured_and_grouped(self):
        logger = logging.getLogger('events.something')
        with context.scope(req_id='req-12345678', user_id=4, event_id=9):
            logger.warning('Google answered 403 for ana@example.com')
            for _ in range(2):
                try:
                    raise ValueError('bad value 0b5ad7d2-6e2a-4f1f-9c0f-9a1d2e3f4a5b')
                except ValueError:
                    logger.exception('It broke')
        warning = LogRecord.objects.get(name='server.log')
        self.assertEqual((warning.req_id, warning.user_id, warning.event_id, warning.level),
                         ('req-12345678', 4, 9, LEVELS.index('warning')))
        self.assertNotIn('ana@', warning.msg)
        self.assertEqual(warning.fields['logger'], 'events.something')
        errors_ = LogRecord.objects.filter(name='server.exception')
        self.assertEqual(errors_.count(), 2)
        first = errors_.first()
        self.assertEqual(first.error['type'], 'ValueError')
        self.assertNotIn('0b5ad7d2', first.error['message'])
        self.assertTrue(first.error['stack'][0]['own'])
        self.assertEqual(first.error['stack'][0]['file'], 'diagnostics/tests_logging.py')
        group = ErrorGroup.objects.get()
        self.assertEqual((group.count, group.status, group.source), (2, 'new', 'server'))
        self.assertEqual(set(errors_.values_list('group_id', flat=True)), {group.pk})
        # New group → one alert email (ADMIN_EMAILS while nobody has the permission), not one per occurrence.
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('New error', mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].to, ['owner@example.com'])

    def test_capture_never_records_its_own_logger(self):
        logging.getLogger('diagnostics.capture').error('writer trouble')
        logging.getLogger('django.request').warning('Not Found: /x', extra={'status_code': 404})
        self.assertFalse(LogRecord.objects.exists())

    def test_spans_wait_with_their_request_and_count_outside_time(self):
        with context.scope(req_id='req-abcdefgh') as ctx:
            with log.span('stripe', 'checkout.session.create') as s:
                s['ref'] = 'cs_test_1'
            self.assertFalse(Span.objects.exists())
            self.assertGreaterEqual(ctx['ext_ms'], 0)
            capture.release_buffer(ctx)
        span = Span.objects.get()
        self.assertEqual((span.kind, span.op, span.req_id, span.ok, span.detail['ref']),
                         ('stripe', 'checkout.session.create', 'req-abcdefgh', True, 'cs_test_1'))
        self.assertEqual(LogRecord.objects.get().name, 'ext.call')

    def test_a_failed_span_is_a_warning(self):
        with self.assertRaises(RuntimeError):
            with log.span('google', 'geocode'):
                raise RuntimeError('down')
        span = Span.objects.get()
        self.assertEqual((span.ok, span.status), (False, 'RuntimeError'))
        call = LogRecord.objects.get(name='ext.call')
        self.assertEqual((call.level, call.fields['ok']), (LEVELS.index('warning'), False))

    def test_anthropic_calls_are_spans_with_cost(self):
        from attnd import claude
        response = MagicMock(stop_reason='end_turn', _request_id='req_abc')
        response.usage = MagicMock(input_tokens=100000, output_tokens=50000, cache_read_input_tokens=0,
                                   cache_creation_input_tokens=0)
        claude.traced('messages.create', 'claude-haiku-5-5', lambda: response)
        span = Span.objects.get()
        self.assertEqual((span.kind, span.detail['tokens_in'], span.detail['tokens_out'], span.detail['ref']),
                         ('anthropic', 100000, 50000, 'req_abc'))
        self.assertIsNotNone(span.cost_usd)

    def test_task_runs(self):
        with log.task_run('scheduler:watch', trigger='scheduler') as task:
            task.detail = '3 websites'
            log.debug('ext.call', 'x', service='google', op='geocode', ms=3)
        with self.assertRaises(KeyError):
            with log.task_run('ingest', 'ingest:7', event_id=5):
                raise KeyError('missing')
        with log.task_run('scheduler:covers', reraise=False):
            raise RuntimeError('boom')
        ok, failed, swallowed = TaskRun.objects.order_by('id')
        self.assertEqual((ok.name, ok.outcome, ok.detail, ok.trigger), ('scheduler:watch', 'ok', '3 websites',
                                                                         'scheduler'))
        self.assertEqual((failed.outcome, failed.key, failed.event_id), ('failed', 'ingest:7', 5))
        self.assertIsNotNone(failed.group_id)
        self.assertEqual(swallowed.outcome, 'failed')
        self.assertFalse(LogRecord.objects.filter(name='ext.call').exists())  # debug lines of an ok task are dropped
        runs = LogRecord.objects.filter(name='task.run').order_by('id')
        self.assertEqual([r.level for r in runs], [LEVELS.index('info'), LEVELS.index('error'), LEVELS.index('error')])
        self.assertEqual(runs[1].task, 'ingest:7')

    def test_db_slow(self):
        with context.scope(req_id='req-slowslow') as ctx, patch.object(db_watch, 'SLOW_MS', 0), \
                db_watch.watching(ctx):
            User.objects.filter(email='x@example.com').exists()
            self.assertGreaterEqual(ctx['db']['queries'], 1)
        slow = LogRecord.objects.filter(name='db.slow').first()
        self.assertIsNotNone(slow)
        self.assertNotIn('x@example.com', slow.fields['sql'])
        self.assertIn('?', slow.fields['sql'])

    def test_over_the_cap_only_errors(self):
        with patch('diagnostics.storage.over_cap', return_value=True):
            log.info('mail.sent', 'x', kind='invite', status='sent')
            log.error('error.caught', 'y', domain='d', code=1, type='T')
        self.assertEqual(list(LogRecord.objects.values_list('name', flat=True)), ['error.caught'])


@SYNC
class RequestMiddlewareTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()

    def run_mw(self, status=200, path='/api/v2/events/1/bundle/', sleep_ms=0, headers=None):
        from diagnostics.middleware import RequestLogMiddleware

        def view(request):
            log.debug('ext.call', 'inside', service='google', op='geocode', ms=1)
            return HttpResponse('x', status=status)
        request = self.factory.get(path, **(headers or {}))
        return RequestLogMiddleware(view)(request)

    def test_ordinary_requests_are_not_kept(self):
        with override_settings(DIAGNOSTICS_REQUEST_SAMPLE=0):
            self.run_mw()
        self.assertFalse(RequestLog.objects.exists())

    def test_errors_are_kept_with_their_buffered_lines(self):
        response = self.run_mw(status=500, headers={'HTTP_X_REQUEST_ID': 'b9c6f2a0-1111-2222-3333-444455556666'})
        req = RequestLog.objects.get()
        self.assertEqual((req.keep, req.status, req.req_id), ('error', 500, response['X-Request-Id']))
        names = set(LogRecord.objects.filter(req_id=req.req_id).values_list('name', flat=True))
        self.assertEqual(names, {'server.request', 'ext.call'})
        self.assertEqual(LogRecord.objects.get(name='server.request').level, LEVELS.index('error'))

    def test_api_404_and_401_are_noise_but_sampled_and_slow_are_kept(self):
        with override_settings(DIAGNOSTICS_REQUEST_SAMPLE=0):
            self.run_mw(status=404)
            self.run_mw(status=401)
            self.assertFalse(RequestLog.objects.exists())
            self.run_mw(status=409)
        self.assertEqual(RequestLog.objects.get().keep, 'error')
        with override_settings(DIAGNOSTICS_REQUEST_SAMPLE=1):
            self.run_mw(path='/console/')
        self.assertTrue(RequestLog.objects.filter(keep='sampled', route='unmatched').exists())
        with override_settings(DIAGNOSTICS_REQUEST_SAMPLE=0), patch('diagnostics.middleware.SLOW_MS', 0):
            self.run_mw()
        self.assertTrue(RequestLog.objects.filter(keep='slow').exists())


@override_settings(API_KEY=KEY, DIAGNOSTICS_CAPTURE='sync', ADMINS=[('Owner', 'owner@example.com')])
class UploadV2Tests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def post(self, data, path='/api/v2/diagnostics/logs/'):
        return self.client.post(path, json.dumps(data), content_type='application/json', secure=True,
                                HTTP_AUTHORIZATION=f'Bearer {KEY}')

    def test_an_anonymous_error_upload_with_crumbs(self):
        crumbs = [v2(level='info', event='ui.screen', cat='ui', msg='Schedule', f={'screen': 'schedule'}, crumb=True,
                     error=None) for _ in range(3)]
        resp = self.post(body([*crumbs, v2()]))
        self.assertEqual(resp.json(), {'status': 'ok', 'accepted': 4, 'rejected': 0})
        rows = LogRecord.objects.filter(source='ios').order_by('id')
        self.assertEqual([r.crumb for r in rows], [True, True, True, False])
        error = rows.last()
        self.assertEqual((error.source, error.env, error.anon_id, error.session_key, error.diag, error.session_id),
                         ('ios', 'prod', '9f2c41d07a3b5e68', '1b7e0a2c3d4e5f60', '', None))
        self.assertEqual((error.release, error.app_version, error.screen, error.req_id),
                         ('194', '2.0.194', 'schedule', 'abcd1234ef'))
        self.assertIsNotNone(error.group_id)
        self.assertEqual(error.error['fingerprint'], ErrorGroup.objects.get().fingerprint)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(errors.reference(error.group_id, error.pk), mail.outbox[0].subject)  # the uploaded occurrence

    def test_unknown_events_and_missing_fields_are_flagged_not_dropped(self):
        resp = self.post(body([v2(event='brand.new.thing', cat='wat'), v2(f={'method': 'GET'})]))
        self.assertEqual(resp.json()['accepted'], 2)
        flags = list(LogRecord.objects.order_by('id').values_list('flags', flat=True))
        self.assertEqual(flags[0], ['unknown_event', 'unknown_category'])
        self.assertIn('missing:path', flags[1])

    def test_broken_records_and_bodies(self):
        self.assertEqual(self.post(body([v2(ts='yesterday'), v2(level='loud'), v2(v=1), v2()])).json()['rejected'], 3)
        self.assertEqual(self.post(body(anon_id='')).status_code, 400)
        self.assertEqual(self.post(body(source='web')).status_code, 400)
        self.assertEqual(self.post(body([v2()] * 52)).status_code, 413)
        self.assertEqual(self.post(body([v2(level='info', crumb=True)])).status_code, 400)  # no error in it
        self.assertEqual(self.post(body(reason='debug_mode')).status_code, 400)  # needs a debug code

    def test_twenty_error_uploads_per_anon_id_per_hour(self):
        for _ in range(20):
            self.assertEqual(self.post(body()).status_code, 200)
        resp = self.post(body())
        self.assertEqual(resp.status_code, 429)
        self.assertTrue(resp['Retry-After'])
        self.assertEqual(self.post(body(anon_id='0000000000000001')).status_code, 200)

    def test_v2_debug_session_upload(self):
        resp = self.post(body([v2(level='debug', diag='D-7K3QX', error=None)], reason='debug_mode',
                              session='D-7K3QX'))
        self.assertEqual(resp.json()['accepted'], 1)
        row = LogRecord.objects.exclude(source=LogRecord.SOURCE_SERVER).get()  # a slow CI request logs one too
        self.assertEqual((row.session.code, row.diag, row.source), ('D-7K3QX', 'D-7K3QX', 'ios'))

    def test_v1_uploads_still_work_and_get_their_platform_as_source(self):
        from diagnostics.tests import batch, record
        resp = self.post(batch([record()]))
        self.assertEqual(resp.json()['accepted'], 1)
        # Not .get(): on a slow CI runner the request itself can add a server record (server.request).
        self.assertEqual(list(LogRecord.objects.exclude(source=LogRecord.SOURCE_SERVER).values_list('source', flat=True)),
                         ['ios'])

    def test_crash_reports_become_grouped_fault_records(self):
        for line in (12, 99):  # another line number, the same group
            report = {'kind': 'crash', 'summary': 'java.lang.IllegalStateException: boom',
                      'stack': f'java.lang.IllegalStateException: boom\n\tat com.arcu.attnd.ui.Map.draw(Map.kt:{line})\n'
                               '\tat android.view.View.draw(View.java:1)'}
            self.post({'platform': 'android', 'app': '2.0.5', 'build': '5000', 'reports': [report]},
                      path='/api/v2/diagnostics/reports/')
        self.assertEqual(DiagnosticReport.objects.count(), 2)
        faults = LogRecord.objects.filter(name='lifecycle.crash')
        self.assertEqual(faults.count(), 2)
        fault = faults.first()
        self.assertEqual((fault.level, fault.source, fault.release), (LEVELS.index('fault'), 'android', '5000'))
        self.assertEqual(fault.error['where'], 'Map.kt:com.arcu.attnd.ui.Map.draw')
        self.assertEqual(ErrorGroup.objects.get().count, 2)


@SYNC
class ErrorGroupTests(TestCase):
    def record(self, release='v10', ts=None):
        return {'source': 'server', 'event': 'server.exception', 'env': 'prod', 'release': release,
                '_ts': ts or timezone.now(),
                'error': {'type': 'KeyError', 'stack': [{'file': 'events/x.py', 'func': 'f', 'line': 3, 'own': True}]}}

    def test_fingerprint_ignores_line_numbers(self):
        a = errors.fingerprint('ios', 'e.x', {'type': 'T', 'stack': ['Attnd/A.swift:12 run', 'B.swift:3 go']})
        b = errors.fingerprint('ios', 'e.x', {'type': 'T', 'stack': ['Attnd/A.swift:99 run', 'B.swift:7 go']})
        c = errors.fingerprint('android', 'e.x', {'type': 'T', 'stack': ['Attnd/A.swift:12 run']})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(errors.fingerprint('ios', 'net.x', None, {'domain': 'd', 'code': 1}),
                         errors.fingerprint('ios', 'net.x', {'domain': 'd', 'code': 1}))

    def test_fixed_groups_reopen_on_a_newer_release_and_alert_the_role(self):
        admin = User.objects.create_user('a1', 'alerts@example.com')
        admin.groups.add(Group.objects.get(name='Platform admins'))
        group, reason = errors.assign(self.record())
        self.assertEqual(reason, 'new')
        errors.set_status(group, 'fixed', 'v10')
        group, reason = errors.assign(self.record('v10'))
        self.assertEqual((group.status, reason), ('fixed', None))
        ErrorGroup.objects.filter(pk=group.pk).update(alerted_at=None)
        group, reason = errors.assign(self.record('v11'))
        self.assertEqual((group.status, reason), ('new', 'reopened'))
        errors.send_alerts([(group, reason)])
        self.assertEqual(mail.outbox[-1].to, ['alerts@example.com'])
        self.assertIn('back after a fix', mail.outbox[-1].subject)

    @SYNC
    def test_alerts_go_to_the_role_and_error_alert_emails_with_a_reference_and_a_link(self):
        admin = User.objects.create_user('a1', 'alerts@example.com')
        admin.groups.add(Group.objects.get(name='Platform admins'))
        # SITE_URL stays as it is: the process facts (context.process) are cached per process.
        with override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app', 'ALERTS@example.com']):
            self.assertEqual(errors.alert_recipients(), ['alerts@example.com', 'andrew@attnd.app'])  # each once
            with context.scope(req_id='req-alert123'):
                log.info('mail.sent', 'before it', kind='x', status='sent', recipients=1)
                try:
                    raise KeyError('nope')
                except KeyError:
                    logging.getLogger('events.something').exception('It broke')
        record = LogRecord.objects.get(name='server.exception')
        ref = f'ATTND-ERR-{context.env().upper()}-{record.group_id}-{record.pk}'
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ['alerts@example.com', 'andrew@attnd.app'])  # one each
        message = mail.outbox[-1]
        self.assertTrue(message.subject.endswith(f'[{ref}]'), message.subject)
        html = message.alternatives[0][0]
        url = f'{settings.SITE_URL}/console/diagnostics/logs/errors/{record.group_id}/?ref={ref}#ref'
        for text in (message.body, html):
            self.assertIn(ref, text)
            self.assertIn(url, text)
            self.assertIn('req-alert123', text)
        self.assertIn(f'python manage.py logs ref {ref}', message.body)
        self.assertIn(f'Heroku app {errors.HEROKU_APPS[context.env()]}', message.body)
        self.assertEqual(message.extra_headers['X-Attnd-Kind'], 'error_alert')
        with override_settings(STAFF_ALERTS_OFF=['error']):  # the kind's switch
            self.assertEqual(errors.send_alerts([(record.group, 'new', record)]), 0)

    def test_references_read_back(self):
        self.assertEqual(errors.reference(42, 918273, 'dev'), 'ATTND-ERR-DEV-42-918273')
        self.assertEqual(errors.reference(42, None, 'prod'), 'ATTND-ERR-PROD-42')
        self.assertEqual(errors.parse_reference('Re: [Attnd dev] New error: x [attnd-err-dev-42-918273]'),
                         {'env': 'dev', 'group_id': 42, 'record_id': 918273, 'ref': 'ATTND-ERR-DEV-42-918273'})
        self.assertEqual(errors.parse_reference('ATTND-ERR-7')['group_id'], 7)
        self.assertIsNone(errors.parse_reference('ATTND-ERR-'))
        self.assertIsNone(errors.parse_reference('nothing here'))
        group, _ = errors.assign(self.record())
        record = LogRecord.objects.create(received_at=timezone.now(), ts=timezone.now(), level=LEVELS.index('error'),
                                          cat='server', name='server.exception', source='server', group=group,
                                          req_id='req-ref12345')
        after = LogRecord.objects.create(received_at=timezone.now(), ts=timezone.now() + timedelta(seconds=1),
                                         level=LEVELS.index('info'), cat='server', name='server.request',
                                         source='server', req_id='req-ref12345')
        ref = errors.reference(group.pk, record.pk)
        data = query.by_reference(ref.lower())
        self.assertEqual((data['ref'], data['group']['id'], data['occurrence']['record']['id']),
                         (ref, group.pk, record.pk))
        self.assertEqual([r['id'] for r in data['occurrence']['after']], [after.pk])
        self.assertIsNone(query.by_reference(errors.reference(group.pk, after.pk))['occurrence'])  # not in the group
        self.assertIsNone(query.by_reference(errors.reference(999999, 1)))
        other = 'dev' if context.env() == 'prod' else 'prod'
        with self.assertRaisesMessage(query.QueryError, errors.HEROKU_APPS[other]):
            query.by_reference(errors.reference(group.pk, record.pk, other))
        out = StringIO()
        call_command('logs', 'ref', ref, stdout=out)
        self.assertIn(f'Reference {ref}', out.getvalue())
        self.assertIn('> ', out.getvalue())
        self.assertIn('python manage.py logs request req-ref12345', out.getvalue())

    def test_spike_and_the_six_hour_gap(self):
        old = timezone.now() - timedelta(days=10)
        group, _ = errors.assign(self.record(ts=old))
        ErrorGroup.objects.filter(pk=group.pk).update(alerted_at=None)
        reasons = [errors.assign(self.record())[1] for _ in range(25)]
        self.assertEqual(reasons.count('spike'), 1)  # at the 20th; then the 6-hour gap holds the rest

    def test_recipients(self):
        from attnd.recipients import with_perm
        with override_settings(ADMINS=[('A', 'fallback@example.com')]):
            self.assertEqual(with_perm('prospects.receive_claims'), ['fallback@example.com'])
            user = User.objects.create_user('a2', 'claims@example.com')
            user.groups.add(Group.objects.get(name='Platform admins'))
            self.assertEqual(with_perm('prospects.receive_claims'), ['claims@example.com'])
            staff_only = User.objects.create_user('a3', 'staff@example.com', is_staff=True)
            self.assertNotIn(staff_only.email, with_perm('diagnostics.receive_alerts'))

    def test_the_receive_permissions_are_in_the_platform_admin_role(self):
        from attnd.permissions import PLATFORM_ADMIN, STAFF
        for perm in ('diagnostics.receive_alerts', 'platform_admin.receive_upgrade_requests',
                     'prospects.receive_claims', 'agent.receive_support_messages', 'credit.receive_spend_alerts'):
            self.assertIn(perm, PLATFORM_ADMIN)
            self.assertNotIn(perm, STAFF)


class PurgeV2Tests(TestCase):
    def make(self, level, days, **kw):
        when = timezone.now() - timedelta(days=days)
        return LogRecord.objects.create(received_at=when, ts=when, level=LEVELS.index(level), cat='server',
                                        name='server.log', **kw)

    def test_retention_per_level_and_kind(self):
        self.make('error', 89)
        self.make('error', 91)
        self.make('warning', 29)
        self.make('warning', 31)
        self.make('info', 13)
        self.make('info', 15)
        now = timezone.now()
        for keep, days in (('error', 91), ('slow', 31), ('sampled', 8), ('sampled', 1)):
            RequestLog.objects.create(req_id=f'r-{keep}-{days}', ts=now - timedelta(days=days), method='GET',
                                      route='/x', status=200, ms=1, keep=keep)
        TaskRun.objects.create(name='t', ts=now - timedelta(days=15), outcome='ok', ms=1)
        TaskRun.objects.create(name='t', ts=now - timedelta(days=15), outcome='failed', ms=1)
        dry = purge(dry_run=True)
        self.assertEqual((dry['entries'], dry['requests'], dry['tasks']), (3, 3, 1))
        self.assertEqual(LogRecord.objects.count(), 6)
        result = purge()
        self.assertEqual((result['entries'], result['requests'], result['tasks']), (3, 3, 1))
        self.assertEqual(LogRecord.objects.count(), 3)
        self.assertEqual(list(RequestLog.objects.values_list('req_id', flat=True)), ['r-sampled-1'])

    def test_batches_are_bounded(self):
        for _ in range(5):
            self.make('info', 20)
        with override_settings(DIAGNOSTICS_PURGE_BATCH=2):
            self.assertEqual(purge()['entries'], 2)
        self.assertEqual(LogRecord.objects.count(), 3)


@SYNC
class QueryAndCommandTests(TestCase):
    def setUp(self):
        cache.clear()
        from events.models import Event
        self.event = Event.objects.create(name='Fair', event_code='FAIR26', status='published',
                                          start_time=timezone.now(), end_time=timezone.now() + timedelta(hours=8))
        now = timezone.now()
        RequestLog.objects.create(req_id='req-q1234567', ts=now, method='GET', route='/api/v2/events/{id}/bundle/',
                                  status=500, ms=40, keep='error', event_id=self.event.pk)
        Span.objects.create(req_id='req-q1234567', ts=now, kind='google', op='geocode', ms=12)
        LogRecord.objects.create(received_at=now, ts=now, level=LEVELS.index('error'), cat='server',
                                 name='server.exception', msg='boom', req_id='req-q1234567', event_id=self.event.pk,
                                 source='server')
        LogRecord.objects.create(received_at=now, ts=now - timedelta(seconds=5), level=LEVELS.index('info'), cat='net',
                                 name='net.request.finished', req_id='req-q1234567', session_key='1b7e0a2c3d4e5f60',
                                 source='ios', event_id=self.event.pk)
        LogRecord.objects.create(received_at=now, ts=now - timedelta(seconds=60), level=LEVELS.index('info'),
                                 cat='net', name='net.request.finished', req_id='req-prev0000',
                                 session_key='1b7e0a2c3d4e5f60', source='ios')
        TaskRun.objects.create(name='scheduler:watch', ts=now, outcome='failed', ms=3, event_id=self.event.pk)
        self.group, _ = errors.assign({'source': 'server', 'event': 'server.exception', 'error': {'type': 'KeyError'},
                                       'release': 'v1', '_ts': now})

    def test_query_functions(self):
        self.assertEqual(len(query.search({'event': 'FAIR26'})), 2)
        self.assertEqual(len(query.search({'event': 'fair26', 'level': 'error'})), 1)
        self.assertEqual(len(query.search({'name': 'net.*', 'source': 'ios'})), 2)
        self.assertEqual(len(query.search({'text': 'BOOM', 'since': '1h'})), 1)
        with self.assertRaises(query.QueryError):
            query.search({'event': 'NOPE'})
        with self.assertRaises(query.QueryError):
            query.search({'since': 'last tuesday'})
        detail = query.request_detail('req-q1234567')
        self.assertEqual((detail['request']['status'], len(detail['spans']), len(detail['server'])), (500, 1, 1))
        self.assertEqual(len(detail['app']), 2)
        self.assertEqual(detail['previous_req_id'], 'req-prev0000')
        self.assertIsNone(query.request_detail('nothing-here'))
        self.assertEqual(query.error_groups({'new': True})[0]['id'], self.group.pk)
        self.assertEqual(query.error_group(self.group.pk)['group']['count'], 1)
        timeline = query.event_timeline('FAIR26', around=timezone.now().isoformat(), minutes=5)
        self.assertEqual({i['kind'] for i in timeline['items']}, {'record', 'request', 'task'})
        self.assertEqual(len(query.session('1b7e0a2c3d4e5f60')['records']), 2)
        self.assertEqual(query.tasks({'failed': True})[0]['name'], 'scheduler:watch')
        self.assertIn('tables', query.stats())
        self.assertIsInstance(query.slow_routes({'since': '1h'}), list)
        self.assertEqual(query.diag('D-7K3QX')['records'], [])

    def logs(self, *args):
        out = StringIO()
        call_command('logs', *args, stdout=out)
        return out.getvalue()

    def test_every_subcommand(self):
        self.assertIn('server.exception', self.logs('search', '--event', 'FAIR26', '--level', 'warning'))
        lines = self.logs('search', '--event', 'FAIR26', '--json').strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])['v'], 2)
        self.assertIn('Spans:', self.logs('request', 'req-q1234567'))
        self.assertIn('KeyError', self.logs('errors', '--new'))
        self.assertIn('fixed', self.logs('error', str(self.group.pk), '--mark', 'fixed'))
        self.assertEqual(ErrorGroup.objects.get().status, 'fixed')
        self.assertIn('n=', self.logs('slow', '--since', '1h') + 'n=')
        self.assertIn('REQUEST', self.logs('event', 'FAIR26', '--around', timezone.now().isoformat()))
        self.assertIn('net.request.finished', self.logs('session', '1b7e0a2c3d4e5f60'))
        self.assertIn('D-7K3QX', self.logs('diag', 'D-7K3QX'))
        self.assertIn('scheduler:watch', self.logs('tasks', '--failed'))
        self.assertIn('MB', self.logs('stats'))
        self.assertIn('dry run', self.logs('purge', '--dry-run'))
        self.assertTrue(json.loads(self.logs('stats', '--json'))['cap_bytes'])
