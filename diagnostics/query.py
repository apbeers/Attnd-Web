"""Reading the logs (docs/shared/logging.md §7): the one query module behind `manage.py logs`, the MCP tools and Platform → Logs,
so they never disagree. Every function returns plain JSON-able dicts / lists (datetimes as ISO strings).

    search(filters)                       records matching filters, newest first
    request_detail(req_id)                one request: its RequestLog, spans, server lines, the app lines around it, the
                                          same app session's previous and next requests
    error_groups(filters)                 error groups, newest first, with counts
    error_group(group_id)                 one group + its latest occurrences, each with the 10 lines before it
    by_reference(ref)                     an error alert's reference (ATTND-ERR-DEV-42-918273): its group + that
                                          occurrence with the 10 lines before and after it
    slow_routes(filters)                  p50 / p95 / max per route (EndpointTiming) + example slow request ids
    event_timeline(event, around, minutes)  one event's records, requests and task runs in a window
    session(session_id)                   an app launch (session_id) or a debug session (D-XXXXX)
    diag(code)                            a debug session's records plus the server's lines for it
    tasks(filters)                        task runs, newest first
    task_run(run_id)                      one task run: its spans and the lines it logged
    group_events(group_ids)               the events each error group's records name, most first
    stats()                               sizes, counts, the cap, groups by status

Filters (all optional): event (code or id), level (minimum, a name), source, name (event name, `net.*` prefix),
req (req_id), session (session_id or a debug code), anon (anon_id), user (email or id), diag (D-XXXXX), task
(name or prefix), text (words in the message), since / until ('2h', '7d', '30m' or an ISO time), limit.
"""
import re
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from diagnostics.models import (LEVELS, DiagnosticSession, ErrorGroup, LogRecord, RequestLog, Span, TaskRun)

DEFAULT_LIMIT = 200
MAX_LIMIT = 5000
_AGO = re.compile(r'^(\d+)\s*([smhdw])$')
_UNITS = {'s': 'seconds', 'm': 'minutes', 'h': 'hours', 'd': 'days', 'w': 'weeks'}


class QueryError(ValueError):
    """A filter value that can't be understood (the message says which)."""


# ---------------------------------------------------------------------------
# Parsing filters
# ---------------------------------------------------------------------------

def when(value, now=None):
    """'2h' / '7d' / '30m' (ago) or an ISO time ('2026-11-29T14:00', '2026-11-29 14:30'; UTC when no zone)."""
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        return value if timezone.is_aware(value) else timezone.make_aware(value, dt_timezone.utc)
    text = str(value).strip()
    match = _AGO.match(text.lower())
    if match:
        return (now or timezone.now()) - timedelta(**{_UNITS[match[2]]: int(match[1])})
    if len(text) == 10:
        text += 'T00:00'
    try:
        moment = parse_datetime(text.replace(' ', 'T', 1))
    except ValueError:  # Not logged: an unreadable time is no time; the reader sees the filter ignored
        moment = None
    if moment is None:
        raise QueryError(f'Not a time: {text!r} (use 2h, 7d or 2026-11-29T14:00)')
    return moment if timezone.is_aware(moment) else timezone.make_aware(moment, dt_timezone.utc)


def level_at_least(value):
    if value in (None, ''):
        return None
    if isinstance(value, int):
        return value
    name = str(value).lower()
    if name not in LEVELS:
        raise QueryError(f'Not a level: {value!r} ({", ".join(LEVELS)})')
    return LEVELS.index(name)


def event_id_of(value):
    """An event id from an id or an event code (None when there is no such event)."""
    if value in (None, ''):
        return None
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    from diagnostics import hooks
    pk = hooks.event_ids_with_code(text).first()
    if pk is None:
        raise QueryError(f'No event with the code {text!r}')
    return pk


def user_id_of(value):
    if value in (None, ''):
        return None
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    from django.contrib.auth.models import User
    pk = User.objects.filter(email__iexact=text).values_list('pk', flat=True).first()
    if pk is None:
        raise QueryError(f'No account with the email {text!r}')
    return pk


def _limit(value, default=DEFAULT_LIMIT):
    try:
        return max(1, min(MAX_LIMIT, int(value or default)))
    except (TypeError, ValueError):
        raise QueryError(f'Not a number: {value!r}')


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z') if isinstance(value, datetime) else value


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

def record_dict(r):
    """A LogRecord in the v2 record shape (plus its id and group), empty keys left out."""
    out = {
        'id': r.id, 'v': 2, 'ts': _iso(r.ts), 'received_at': _iso(r.received_at), 'source': r.source, 'env': r.env,
        'level': LEVELS[r.level] if r.level < len(LEVELS) else r.level, 'cat': r.cat, 'event': r.name, 'msg': r.msg,
        'f': r.fields or None, 'error': r.error, 'app': r.app_version, 'build': r.build, 'os': r.os, 'model': r.model,
        'state': r.state, 'net': r.net, 'event_id': r.event_id, 'req_id': r.req_id, 'session_id': r.session_key,
        'anon_id': r.anon_id, 'user_id': r.user_id, 'diag': r.diag,
        'screen': r.screen, 'task': r.task, 'crumb': r.crumb or None, 'flags': r.flags or None, 'group_id': r.group_id,
        'mono_ms': r.mono_ms, 'seq': r.seq,
    }
    return {k: v for k, v in out.items() if v not in (None, '', [], {})}


def request_dict(r):
    return {'req_id': r.req_id, 'router_id': r.router_id, 'ts': _iso(r.ts), 'method': r.method, 'route': r.route,
            'screen': r.screen, 'status': r.status, 'ms': r.ms, 'db_ms': r.db_ms, 'db_queries': r.db_queries,
            'ext_ms': r.ext_ms, 'bytes': r.bytes, 'event_id': r.event_id, 'user_id': r.user_id,
            'platform': r.platform, 'app_version': r.app_version, 'diag': r.diag, 'keep': r.keep,
            'release': r.release, 'env': r.env}


def span_dict(s):
    return {'id': s.id, 'ts': _iso(s.ts), 'kind': s.kind, 'op': s.op, 'ms': s.ms, 'status': s.status, 'ok': s.ok,
            'cost_usd': float(s.cost_usd) if s.cost_usd is not None else None, 'req_id': s.req_id, 'task': s.task,
            'task_run': s.task_run, 'detail': s.detail}


def task_dict(t):
    return {'id': t.id, 'name': t.name, 'key': t.key, 'ts': _iso(t.ts), 'outcome': t.outcome, 'ms': t.ms,
            'trigger': t.trigger, 'attempt': t.attempt, 'event_id': t.event_id, 'user_id': t.user_id,
            'detail': t.detail, 'db_ms': t.db_ms, 'db_queries': t.db_queries, 'group_id': t.group_id,
            'release': t.release}


def group_dict(g):
    return {'id': g.id, 'fingerprint': g.fingerprint, 'source': g.source, 'env': g.env, 'event': g.event,
            'type': g.error_type, 'title': g.title, 'where': g.where, 'status': g.status,
            'first_seen': _iso(g.first_seen), 'last_seen': _iso(g.last_seen), 'count': g.count,
            'hour_count': g.hour_count, 'first_release': g.first_release, 'last_release': g.last_release,
            'fixed_release': g.fixed_release, 'alerted_at': _iso(g.alerted_at)}


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

def records_qs(filters=None):
    """The LogRecord queryset for filters (see the module docstring)."""
    f = dict(filters or {})
    qs = LogRecord.objects.all()
    if f.get('event') not in (None, ''):
        qs = qs.filter(event_id=event_id_of(f['event']))
    level = level_at_least(f.get('level'))
    if level is not None:
        qs = qs.filter(level__gte=level)
    if f.get('source'):
        qs = qs.filter(source=f['source'])
    if f.get('env'):
        qs = qs.filter(env=f['env'])
    if f.get('name'):
        name = str(f['name'])
        qs = qs.filter(name__startswith=name[:-1]) if name.endswith('*') else qs.filter(name=name)
    if f.get('cat'):
        qs = qs.filter(cat=f['cat'])
    if f.get('req'):
        qs = qs.filter(req_id=f['req'])
    if f.get('session'):
        value = str(f['session']).strip()
        qs = qs.filter(diag=value.upper()) if value.upper().startswith('D-') else qs.filter(session_key=value.lower())
    if f.get('anon'):
        qs = qs.filter(anon_id=str(f['anon']).lower())
    if f.get('user') not in (None, ''):
        qs = qs.filter(user_id=user_id_of(f['user']))
    if f.get('diag'):
        qs = qs.filter(diag=str(f['diag']).upper())
    if f.get('task'):
        task = str(f['task'])
        qs = qs.filter(task__startswith=task[:-1]) if task.endswith('*') else qs.filter(Q(task=task) |
                                                                                        Q(task__startswith=task + ':'))
    if f.get('group'):
        qs = qs.filter(group_id=int(f['group']))
    if f.get('text'):
        for word in str(f['text']).split()[:8]:
            qs = qs.filter(msg__icontains=word)
    since, until = when(f.get('since')), when(f.get('until'))
    if since:
        qs = qs.filter(ts__gte=since)
    if until:
        qs = qs.filter(ts__lte=until)
    return qs


def search(filters=None):
    """Records matching filters, newest first (≤ limit, default 200)."""
    f = dict(filters or {})
    rows = records_qs(f).order_by('-ts', '-id')[:_limit(f.get('limit'))]
    return [record_dict(r) for r in rows]


def _window(qs, ts, minutes=2):
    return qs.filter(ts__gte=ts - timedelta(minutes=minutes), ts__lte=ts + timedelta(minutes=minutes))


def request_detail(req_id):
    """Everything about one request (None when nothing has its id)."""
    req_id = str(req_id or '').strip()
    request = RequestLog.objects.filter(req_id=req_id).first()
    spans = [span_dict(s) for s in Span.objects.filter(req_id=req_id).order_by('ts', 'id')]
    lines = list(LogRecord.objects.filter(req_id=req_id).order_by('ts', 'id'))
    server = [record_dict(r) for r in lines if r.source in ('server', 'browser')]
    app_own = [r for r in lines if r.source in LogRecord.APP_SOURCES]
    if request is None and not lines and not spans:
        return None
    anchor = request.ts if request else (lines[0].ts if lines else None)
    app, previous, following = [], None, None
    keys = {r.session_key for r in app_own if r.session_key} | {r.diag for r in app_own if r.diag and not r.session_key}
    if anchor and keys:
        around = LogRecord.objects.filter(source__in=LogRecord.APP_SOURCES).filter(
            Q(session_key__in=[k for k in keys if not k.startswith('D-')]) | Q(diag__in=[k for k in keys
                                                                                         if k.startswith('D-')]))
        app = [record_dict(r) for r in _window(around, anchor).order_by('ts', 'id')[:300]]
        nets = around.filter(name__startswith='net.request.').exclude(req_id='').exclude(req_id=req_id)
        before = nets.filter(ts__lt=anchor).order_by('-ts').values_list('req_id', flat=True).first()
        after = nets.filter(ts__gt=anchor).order_by('ts').values_list('req_id', flat=True).first()
        previous, following = before, after
    elif anchor:
        app = [record_dict(r) for r in app_own]
    return {'request': request_dict(request) if request else None, 'spans': spans, 'server': server, 'app': app,
            'previous_req_id': previous, 'next_req_id': following}


# ---------------------------------------------------------------------------
# Error groups
# ---------------------------------------------------------------------------

def error_groups(filters=None):
    f = dict(filters or {})
    qs = ErrorGroup.objects.all()
    if f.get('new'):
        qs = qs.filter(status=ErrorGroup.NEW)
    if f.get('status'):
        qs = qs.filter(status=f['status'])
    if f.get('source'):
        qs = qs.filter(source=f['source'])
    if f.get('env'):
        qs = qs.filter(env=f['env'])
    since = when(f.get('since'))
    if since:
        qs = qs.filter(last_seen__gte=since)
    groups = list(qs.order_by('-last_seen')[:_limit(f.get('limit'), 100)])
    events = group_events([g.pk for g in groups])
    return [{**group_dict(g), 'events': events.get(g.pk, [])} for g in groups]


def group_events(group_ids, per_group=5):
    """{group id: [{'event_id', 'n'}]}: the events an error group's records name, most records first (≤ per_group)."""
    out = {}
    if not group_ids:
        return out
    rows = (LogRecord.objects.filter(group_id__in=list(group_ids), event_id__isnull=False)
            .values('group_id', 'event_id').annotate(n=Count('id')).order_by('group_id', '-n', 'event_id'))
    for row in rows:
        bucket = out.setdefault(row['group_id'], [])
        if len(bucket) < per_group:
            bucket.append({'event_id': row['event_id'], 'n': row['n']})
    return out


def _same_context(record):
    """The Q of a record's context (its request, task, app launch or install), else None."""
    if record.req_id:
        return Q(req_id=record.req_id)
    if record.task:
        return Q(task=record.task)
    if record.session_key:
        return Q(session_key=record.session_key)
    if record.anon_id:
        return Q(anon_id=record.anon_id)
    if record.diag:
        return Q(diag=record.diag)
    return None


def _before(record, n=10):
    """The n lines before a record from the same context: its request, task, app launch or install."""
    same = _same_context(record)
    if same is None:
        return []
    rows = (LogRecord.objects.filter(same).filter(Q(ts__lt=record.ts) | Q(ts=record.ts, id__lt=record.id))
            .exclude(pk=record.pk).order_by('-ts', '-id')[:n])
    return [record_dict(r) for r in reversed(list(rows))]


def _after(record, n=10):
    """The n lines after a record from the same context."""
    same = _same_context(record)
    if same is None:
        return []
    rows = (LogRecord.objects.filter(same).filter(Q(ts__gt=record.ts) | Q(ts=record.ts, id__gt=record.id))
            .exclude(pk=record.pk).order_by('ts', 'id')[:n])
    return [record_dict(r) for r in rows]


def error_group(group_id, occurrences=10):
    group = ErrorGroup.objects.filter(pk=group_id).first()
    if group is None:
        return None
    latest = list(group.records.order_by('-ts', '-id')[:occurrences])
    by_release = list(group.records.values('release').annotate(n=Count('id')).order_by('-n')[:10])
    tasks = [task_dict(t) for t in group.task_runs.order_by('-ts')[:10]]
    return {'group': group_dict(group), 'releases': by_release, 'task_runs': tasks,
            'events': group_events([group.pk], per_group=20).get(group.pk, []),
            'occurrences': [{'record': record_dict(r), 'before': _before(r)} for r in latest]}


def by_reference(ref, occurrences=5):
    """An error alert's reference (ATTND-ERR-<ENV>-<group>-<record>, diagnostics.errors.reference): error_group() plus
    `occurrence` = that record with the 10 lines before and after it (None when it was purged or isn't in the group),
    and `ref`. None when the group is gone. A reference from the other server is a QueryError naming its Heroku app."""
    from diagnostics import context, errors
    parsed = errors.parse_reference(ref)
    if parsed is None:
        raise QueryError('Not an error reference (ATTND-ERR-<ENV>-<group id>-<record id>).')
    if parsed['env'] and parsed['env'] != context.env():
        raise QueryError(f"{parsed['ref']} is from the {parsed['env']} server: look it up on Heroku app "
                         f"{errors.HEROKU_APPS.get(parsed['env'], parsed['env'])}.")
    data = error_group(parsed['group_id'], occurrences)
    if data is None:
        return None
    record = (LogRecord.objects.filter(pk=parsed['record_id'], group_id=parsed['group_id']).first()
              if parsed['record_id'] else None)
    data['ref'] = parsed['ref']
    data['occurrence'] = ({'record': record_dict(record), 'before': _before(record), 'after': _after(record)}
                          if record is not None else None)
    return data


# ---------------------------------------------------------------------------
# Slow routes, events, sessions, tasks
# ---------------------------------------------------------------------------

def slow_routes(filters=None):
    """p50 / p95 / max per route (every request, EndpointTiming) with up to 3 example slow request ids."""
    from diagnostics import timing
    f = dict(filters or {})
    since = when(f.get('since') or '24h')
    timing.flush()
    rows = timing.table(since.replace(minute=0, second=0, microsecond=0))
    if f.get('route'):
        rows = [r for r in rows if f['route'] in r['route']]
    rows = rows[:_limit(f.get('limit'), 50)]
    for row in rows:
        row['examples'] = list(RequestLog.objects.filter(route=row['route'], method=row['method'], ts__gte=since)
                               .order_by('-ms').values_list('req_id', flat=True)[:3])
    return rows


def event_timeline(event, around=None, minutes=5):
    """One event's timeline across the server and the phones: records, kept requests and task runs ±minutes around
    `around` (default: the last `minutes` × 2 up to now), oldest first."""
    event_id = event_id_of(event)
    minutes = max(1, min(24 * 60, int(minutes or 5)))
    centre = when(around) if around else timezone.now() - timedelta(minutes=minutes)
    start, end = centre - timedelta(minutes=minutes), centre + timedelta(minutes=minutes)
    items = []
    for r in LogRecord.objects.filter(event_id=event_id, ts__gte=start, ts__lte=end).order_by('ts', 'id')[:2000]:
        items.append({'kind': 'record', 'ts': _iso(r.ts), **record_dict(r)})
    for q in RequestLog.objects.filter(event_id=event_id, ts__gte=start, ts__lte=end).order_by('ts')[:500]:
        items.append({'kind': 'request', **request_dict(q)})
    for t in TaskRun.objects.filter(event_id=event_id, ts__gte=start, ts__lte=end).order_by('ts')[:500]:
        items.append({'kind': 'task', **task_dict(t)})
    items.sort(key=lambda i: i['ts'])
    return {'event_id': event_id, 'from': _iso(start), 'to': _iso(end), 'items': items}


def session(session_id, limit=2000):
    """An app launch (16 hex session_id) or a debug session (D-XXXXX), oldest first."""
    value = str(session_id or '').strip()
    if value.upper().startswith('D-'):
        return diag(value, limit)
    rows = LogRecord.objects.filter(session_key=value.lower()).order_by('ts', 'id')[:_limit(limit)]
    return {'session_id': value.lower(), 'records': [record_dict(r) for r in rows]}


def diag(code, limit=5000):
    """A debug session: its info, its uploaded records and the server lines it caused, oldest first."""
    code = str(code or '').strip().upper()
    info = DiagnosticSession.objects.filter(code=code).first()
    rows = LogRecord.objects.filter(Q(diag=code) | Q(session__code=code)).order_by('ts', 'id')[:_limit(limit)]
    return {'code': code, 'session': None if info is None else {
        'platform': info.platform, 'reason': info.reason, 'app': info.app_version, 'build': info.build, 'os': info.os,
        'model': info.model, 'event_id': info.event_id, 'started_at': _iso(info.started_at),
        'last_entry_at': _iso(info.last_entry_at), 'entries': info.entry_count, 'errors': info.error_count},
        'records': [record_dict(r) for r in rows]}


def tasks(filters=None):
    f = dict(filters or {})
    qs = TaskRun.objects.all()
    if f.get('failed'):
        qs = qs.filter(outcome=TaskRun.FAILED)
    if f.get('outcome'):
        qs = qs.filter(outcome=f['outcome'])
    if f.get('name'):
        qs = qs.filter(name__startswith=f['name'])
    if f.get('event') not in (None, ''):
        qs = qs.filter(event_id=event_id_of(f['event']))
    since = when(f.get('since'))
    if since:
        qs = qs.filter(ts__gte=since)
    return [task_dict(t) for t in qs.order_by('-ts', '-id')[:_limit(f.get('limit'), 100)]]


def task_run(run_id, limit=500):
    """One task run: the run, its spans and the lines logged in its context while it ran (None when unknown)."""
    try:
        run = TaskRun.objects.filter(pk=int(run_id)).first()
    except (TypeError, ValueError):  # Not logged: a non-numeric run id is unknown
        return None
    if run is None:
        return None
    end = run.ts + timedelta(milliseconds=run.ms + 1000)
    spans = [span_dict(s) for s in Span.objects.filter(task_run=run.pk).order_by('ts', 'id')[:500]]
    rows = (LogRecord.objects.filter(task=run.key or run.name, ts__gte=run.ts - timedelta(seconds=1), ts__lte=end)
            .order_by('ts', 'id')[:_limit(limit)])
    return {'task': task_dict(run), 'spans': spans, 'records': [record_dict(r) for r in rows]}


def stats():
    """Sizes (bytes) and row estimates per diagnostics table, the cap, records per level and source over 24 h,
    error groups per status."""
    from diagnostics import storage
    tables = []
    with connection.cursor() as cursor:
        for table in storage.TABLES:
            cursor.execute('SELECT COALESCE(pg_total_relation_size(to_regclass(%s)), 0), '
                           'COALESCE((SELECT reltuples FROM pg_class WHERE oid = to_regclass(%s)), 0)', [table, table])
            size, rows = cursor.fetchone()
            tables.append({'table': table, 'bytes': int(size), 'rows_estimate': max(0, int(rows))})
    used, cap = storage.used_bytes(fresh=True), storage.cap_bytes()
    day = timezone.now() - timedelta(hours=24)
    levels = {LEVELS[r['level']] if r['level'] < len(LEVELS) else r['level']: r['n'] for r in
              LogRecord.objects.filter(ts__gte=day).values('level').annotate(n=Count('id'))}
    sources = {r['source']: r['n'] for r in LogRecord.objects.filter(ts__gte=day).values('source').annotate(n=Count('id'))}
    groups = {r['status']: r['n'] for r in ErrorGroup.objects.values('status').annotate(n=Count('id'))}
    oldest = LogRecord.objects.order_by('received_at').values_list('received_at', flat=True).first()
    return {'used_bytes': used, 'cap_bytes': cap, 'used_pct': round(100 * used / cap, 1) if cap else None,
            'tables': tables, 'last_24h': {'levels': levels, 'sources': sources,
                                           'requests': RequestLog.objects.filter(ts__gte=day).count(),
                                           'failed_tasks': TaskRun.objects.filter(ts__gte=day,
                                                                                  outcome=TaskRun.FAILED).count()},
            'groups': groups, 'oldest_record': _iso(oldest)}
