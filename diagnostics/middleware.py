"""Structured request log for the API (API-013).

Every `/api/` request is logged as one JSON line on stdout (Heroku logs, logger `attnd.request`):

    {"type": "api", "method": "GET", "path": "/api/v2/events/{id}/bundle/", "status": 304, "ms": 12,
     "req_id": "4f0c…", "diag": "D-7K3QX", "platform": "ios"}

- `path` is the URL pattern, never the real URL: ids become `{id}` (any `<int:…>` or `…_id` part), other
  parts `{name}`, and the query string is never logged.
- `req_id` is the app's `X-Request-Id` (8–64 of `A-Z a-z 0-9 . _ : -`), else a new random one; it is sent
  back in the response's `X-Request-Id` header either way.
- `diag` is `X-Diag-Session` (a debug code) when the app is in a debug session. Then the line is also
  stored as a LogRecord (source "server", category "server") in that session, so it sits in the
  app's timeline next to the app's own `net.request.*` line with the same `req_id`. Only for requests that
  passed API authentication, never for CI keys, and not while the diagnostics tables are over their cap.
- Timings feed the panel's endpoint table (diagnostics.timing).
"""
import json
import logging
import re
import secrets
import time

from django.utils import timezone

from diagnostics import records, timing

logger = logging.getLogger('attnd.request')
CONVERTER = re.compile(r'<(?:(?P<conv>\w+):)?(?P<name>\w+)>')


def path_template(request):
    match = getattr(request, 'resolver_match', None)
    route = getattr(match, 'route', None) if match else None
    if not route:
        return 'unmatched'
    if '(?P' in route or route.startswith('^'):
        return '/' + re.sub(r'\(\?P<(\w+)>[^)]*\)', r'{\1}', route.lstrip('^').rstrip('$')) + '*'

    def placeholder(m):
        return '{id}' if m['conv'] == 'int' or m['name'] == 'id' or m['name'].endswith('_id') else '{' + m['name'] + '}'
    return '/' + CONVERTER.sub(placeholder, route)


def _level(status):
    from diagnostics.models import LEVELS
    return LEVELS.index('error' if status >= 500 else 'warning' if status >= 400 else 'info')


def store_server_line(code, request, line, now=None):
    """Add the request line to the debug session `code` (made if the upload hasn't arrived yet)."""
    from django.db.models import F

    from diagnostics import storage
    from diagnostics.models import LEVEL_ERROR, LogRecord, DiagnosticSession
    from diagnostics import context
    now = now or timezone.now()
    facts = context.process()
    if storage.over_cap():
        return
    platform = getattr(request, 'attested_platform', '') or ''
    session, _ = DiagnosticSession.objects.get_or_create(
        code=code, defaults={'platform': platform if platform in ('ios', 'android') else '', 'last_entry_at': now})
    msg = f"{line['method']} {line['path']} {line['status']} in {line['ms']} ms"
    fields = {k: line[k] for k in ('method', 'path', 'status', 'ms', 'req_id')}
    level = _level(line['status'])
    LogRecord.objects.create(
        session=session, received_at=now, ts=now, level=level, cat='server', name='server.request', msg=msg,
        fields=fields, req_id=line['req_id'], source=LogRecord.SOURCE_SERVER, diag=code, env=facts['env'],
        app_version=facts['app'], build=facts['build'], release=context.release())
    DiagnosticSession.objects.filter(pk=session.pk).update(
        entry_count=F('entry_count') + 1, bytes=F('bytes') + 220 + len(msg),
        error_count=F('error_count') + (1 if level >= LEVEL_ERROR else 0), last_entry_at=now)


SKIP_PREFIXES = ('/static/', '/media/', '/favicon', '/icon-', '/apple-touch-icon', '/robots.txt',
                 '/site.webmanifest', '/health/')
SLOW_MS = 1000


def keep_reason(request, status, ms, diag):
    """Why a request is stored as a RequestLog (docs/shared/logging.md §5), or '' (it only counts in EndpointTiming)."""
    import random

    from django.conf import settings
    api = request.path.startswith('/api/')
    if status >= 500 or (api and status >= 400 and status not in (401, 404)):
        return 'error'
    if ms >= SLOW_MS:
        return 'slow'
    if diag:
        return 'diag'
    if random.random() < getattr(settings, 'DIAGNOSTICS_REQUEST_SAMPLE', 0.02):
        return 'sampled'
    return ''


def _tracked(request):
    return not request.path.startswith(SKIP_PREFIXES)


class RequestLogMiddleware:
    """First in MIDDLEWARE: the request's log context (req_id, router_id, diag, platform; then screen and event_id
    in process_view, user_id in UserContextMiddleware), its database time, the request line and the RequestLog."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from diagnostics import capture, context, db_watch
        if not _tracked(request):
            return self.get_response(request)
        api = request.path.startswith('/api/')
        started = time.monotonic()
        router_id = request.headers.get('X-Request-Id', '').strip()[:64]
        req_id = records.clean_request_id(router_id) or secrets.token_hex(8)
        request.request_id = req_id
        diag = records.clean_code(request.headers.get('X-Diag-Session', ''))
        with context.scope(req_id=req_id, router_id=router_id, diag=diag) as ctx:
            with db_watch.watching(ctx):
                response = self.get_response(request)
            ms = round((time.monotonic() - started) * 1000)
            self._finish(request, response, ctx, api, req_id, router_id, diag, ms)
        return response

    def _finish(self, request, response, ctx, api, req_id, router_id, diag, ms):
        from diagnostics import capture
        response['X-Request-Id'] = req_id
        route = path_template(request)
        line = {'type': 'api' if api else 'web', 'method': request.method, 'path': route,
                'status': response.status_code, 'ms': ms, 'req_id': req_id}
        if diag:
            line['diag'] = diag
        platform = getattr(request, 'attested_platform', None)
        if platform:
            line['platform'] = platform
        if api:
            logger.info(json.dumps(line, separators=(',', ':')))
        if api or request.path.startswith('/console/'):
            timing.record(request.method, route, response.status_code, ms)
        if (api and diag and getattr(request, 'api_authenticated', False) and not getattr(request, 'ci_key', False)
                and '/diagnostics/' not in request.path):  # not the uploads themselves
            try:
                store_server_line(diag, request, line)
            except Exception:
                logger.exception('Could not store the request line for a debug session')
        if capture.enabled() and not getattr(request, 'ci_key', False):
            try:
                self._keep(request, response, line, ctx, router_id)
            except Exception:
                logger.exception('Could not keep the request log')

    def _keep(self, request, response, line, ctx, router_id):
        from diagnostics import capture, context, log
        status, ms = line['status'], line['ms']
        keep = keep_reason(request, status, ms, line.get('diag', ''))
        if not keep:
            return
        size = len(response.content) if not getattr(response, 'streaming', False) else None
        facts = context.process()
        capture.put('request', {
            'req_id': line['req_id'], 'router_id': router_id if router_id != line['req_id'] else '',
            'ts': _started_at(ms), 'method': request.method[:8], 'route': line['path'][:160],
            'screen': ctx.get('screen', '')[:80], 'status': status, 'ms': ms, 'db_ms': round(ctx['db']['ms']),
            'db_queries': ctx['db']['queries'], 'ext_ms': ctx.get('ext_ms', 0), 'bytes': size,
            'event_id': ctx.get('event_id'), 'user_id': ctx.get('user_id'),
            'platform': (line.get('platform') or request.headers.get('X-Attnd-Platform', ''))[:12],
            'app_version': request.headers.get('X-Attnd-App-Version', '')[:32], 'diag': line.get('diag', ''),
            'keep': keep, 'release': context.release(), 'env': facts['env']})
        level = 'error' if status >= 500 else 'warning' if status >= 400 else 'info'
        log.emit(level, 'server.request', f"{request.method} {line['path']} {status} in {ms} ms",
                 method=request.method, path=line['path'], status=status, ms=ms, req_id=line['req_id'],
                 route=ctx.get('screen', ''), keep=keep, db_ms=round(ctx['db']['ms']),
                 db_queries=ctx['db']['queries'], ext_ms=ctx.get('ext_ms', 0),
                 **({'bytes': size} if size is not None else {}))
        capture.release_buffer(ctx, records=True)

    def process_view(self, request, view_func, view_args, view_kwargs):
        from diagnostics import context
        match = getattr(request, 'resolver_match', None)
        screen = match.view_name if match else ''
        event_id = view_kwargs.get('event_id')
        context.update(screen=(screen or '')[:80], event_id=event_id if isinstance(event_id, int) else None)
        return None


def _started_at(ms):
    from datetime import timedelta
    return timezone.now() - timedelta(milliseconds=ms)


class UserContextMiddleware:
    """After AuthenticationMiddleware: the signed-in console user's id in the log context (never the email)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from diagnostics import context
        user = getattr(request, 'user', None)
        if user is not None and getattr(user, 'is_authenticated', False):
            context.update(user_id=user.pk)
        return self.get_response(request)
