"""Platform → Logs (docs/shared/logging.md §7): the reading side of unified logging, for staff.

Every page reads through diagnostics/query.py (the same functions as `manage.py logs` and the MCP tools), so the three
never disagree; this module only turns their JSON into pages: search, error groups (mark known / fixed), slow routes,
one request (spans waterfall), an event's timeline, an app session / debug session, task runs. Every page has a
**Copy for Claude** button: a compact text block of the ids, filters and key lines.

Log text comes from apps, browsers and the server's own messages: the templates escape it, no page has scripts of its
own. The browser's own capture endpoint (`POST /console/log/`) is `browser_log` below.
"""
import json
from datetime import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.views.decorators.http import require_POST

from agent.registry import agent_action, param as P
from attnd.permissions import requires, signed_in
from attnd.ratelimit import RateLimit
from console import paging
from credit import history
from diagnostics import errors, hooks, query
from diagnostics.models import LEVELS, ErrorGroup, LogRecord

staff_required = requires('diagnostics.view_diagnosticsession')
change_groups = requires('diagnostics.change_errorgroup')

FILTERS = ('event', 'level', 'source', 'name', 'req', 'session', 'anon', 'user', 'diag', 'task', 'text', 'since',
           'until')
COPY_LINES = 40
COPY_CHARS = 8000
TONES = {'fault': 'danger', 'error': 'danger', 'warning': 'warning', 'notice': 'info'}


# ---------------------------------------------------------------------------
# Shapes for the templates
# ---------------------------------------------------------------------------

def _dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:  # Not logged: an unreadable time is no time
        return None


def _when(value):
    """'Nov 29 14:00:01.123' (UTC) from an ISO string."""
    moment = _dt(value)
    return f'{moment:%b %-d %H:%M:%S}.{moment.microsecond // 1000:03d}' if moment else (value or '')


def _row(record):
    """A query.record_dict + what the template shows (time, tone, fields as text)."""
    fields = record.get('f')
    error = record.get('error')
    return {**record, 'when': _when(record.get('ts')), 'tone': TONES.get(record.get('level'), 'muted'),
            'row_class': 'log-row--crumb' if record.get('crumb') else '',
            'fields_text': json.dumps(fields, indent=1, ensure_ascii=False, default=str) if fields else '',
            'error_text': json.dumps(error, indent=1, ensure_ascii=False, default=str) if error else ''}


def _rows(records):
    return [_row(r) for r in records]


def _events(ids):
    """{event id: (name, code)} for display."""
    ids = {i for i in ids if isinstance(i, int)}
    return hooks.event_labels(ids) if ids else {}


def _label_events(rows):
    names = _events(r.get('event_id') for r in rows)
    for r in rows:
        if r.get('event_id') in names:
            r['event_name'], r['event_code'] = names[r['event_id']]
    return rows


def copy_line(record):
    """One record as one line of text for Claude."""
    ts = str(record.get('ts', ''))[:23]
    parts = [ts, str(record.get('level', '')).upper()[:5], record.get('source', ''), record.get('event', '')]
    msg = str(record.get('msg', ''))[:200]
    ids = [f'{k}={record[k]}' for k in ('req_id', 'session_id', 'event_id', 'task', 'group_id', 'diag')
           if record.get(k) not in (None, '')]
    error = record.get('error') if isinstance(record.get('error'), dict) else None
    if error:
        ids.append(f"error={error.get('type', '')}@{error.get('where', '')}")
    line = ' '.join(p for p in parts if p)
    return f'{line} {msg}' + (f" [{' '.join(ids)}]" if ids else '')


def copy_text(title, facts=(), lines=(), more=()):
    """The "Copy for Claude" block: what it is, the ids / filters, the key lines (bounded)."""
    out = [f'Attnd logs: {title}']
    out += [f'{k}: {v}' for k, v in facts if v not in (None, '', [], {})]
    out += list(more)
    lines = list(lines)
    if lines:
        out.append(f'Lines ({min(len(lines), COPY_LINES)} of {len(lines)}):')
        out += [copy_line(r) for r in lines[:COPY_LINES]]
    out.append('Look closer with: python manage.py logs … (docs/shared/logging.md §7)')
    text = '\n'.join(out)
    return text if len(text) <= COPY_CHARS else text[:COPY_CHARS - 1] + '…'


def _render(request, template, tab, context):
    return render(request, template, {'section': 'diagnostics', 'tab': tab, 'levels': LEVELS,
                                      'sources': LogRecord.SOURCES, **context})


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

@agent_action('logs_search', 'Search the unified logs (staff).',
              help='?event= (code or id), level, source, name (net.* prefix), req, session, anon, user (email or '
                   'id), diag, task, text, since / until (2h, 7d or an ISO time); ?ref=ATTND-ERR-… (an alert\'s '
                   'reference) opens that occurrence.',
              kind='read')
@staff_required
def search(request):
    # An error alert's reference (in ?ref= or typed into the text field) opens that occurrence on its group's page.
    parsed = errors.parse_reference(request.GET.get('ref') or request.GET.get('text') or '')
    if parsed:
        target = reverse('diagnostics:log_error', args=[parsed['group_id']])
        return redirect(f"{target}?{urlencode({'ref': parsed['ref']})}#ref")
    filters = {k: request.GET.get(k, '').strip() for k in FILTERS if request.GET.get(k, '').strip()}
    problem, pager, rows = '', None, []
    try:
        qs = query.records_qs(filters).order_by('-ts', '-id')
        pager = paging.page(request, qs)
        rows = _label_events(_rows(query.record_dict(r) for r in pager))
    except query.QueryError as exc:  # Not logged: a bad filter; shown on the page
        problem = str(exc)
    except ValueError:  # Not logged: a bad filter; shown on the page
        problem = 'One of the filters isn’t a number where it should be.'
    shown = {k: v for k, v in filters.items() if k != 'user'}
    if filters.get('user'):
        shown['user'] = 'given'  # never the email in the copied text
    text = copy_text('search', sorted(shown.items()), rows,
                     more=[f'Matches: {pager.paginator.count}' if pager else f'Problem: {problem}'])
    return _render(request, 'diagnostics/logs/search.html', 'logs', {  # the lines are the log_search component
        'filters': filters, 'rows': rows, 'pager': pager, 'problem': problem, 'copy': text})


# ---------------------------------------------------------------------------
# Error groups
# ---------------------------------------------------------------------------

@agent_action('logs_errors', 'Error groups (staff): ?status=new|known|fixed, ?source=, ?since=.', kind='read')
@staff_required
def error_list(request):
    filters = {k: request.GET.get(k, '').strip() for k in ('status', 'source', 'since') if request.GET.get(k)}
    problem, groups = '', []
    try:
        groups = query.error_groups({**filters, 'limit': 1000})
    except query.QueryError as exc:  # Not logged: a bad filter; shown on the page
        problem = str(exc)
    names = _events(e['event_id'] for g in groups for e in g['events'])
    for g in groups:
        g['first_when'], g['last_when'] = _when(g['first_seen']), _when(g['last_seen'])
        g['event_labels'] = [{'id': e['event_id'], 'n': e['n'], 'label': names.get(e['event_id'], (None, ''))[1]
                              or f"#{e['event_id']}"} for e in g['events']]
    pager = paging.page(request, groups)
    text = copy_text('error groups', sorted(filters.items()), more=[
        f"#{g['id']} {g['status']} {g['source']} ×{g['count']} last {g['last_seen']} {g['title'][:160]}"
        for g in list(pager)[:COPY_LINES]])
    return _render(request, 'diagnostics/logs/errors.html', 'errors', {
        'filters': filters, 'groups': list(pager), 'pager': pager, 'problem': problem, 'copy': text,
        'statuses': ErrorGroup.STATUSES})


@agent_action('logs_error_group', 'One error group (staff): its latest occurrences, each with the 10 lines before it.',
              help='?ref=ATTND-ERR-… (an alert\'s reference) shows that occurrence first, with the lines around it.',
              kind='read')
@staff_required
def error_detail(request, group_id):
    ref = request.GET.get('ref', '').strip()
    parsed = errors.parse_reference(ref) if ref else None
    problem = ''
    if parsed and parsed['group_id'] == group_id:
        try:
            data = query.by_reference(ref)
        except query.QueryError as exc:  # Not logged: a reference from the other server; shown on the page
            problem, data = str(exc), query.error_group(group_id)
    else:
        if ref:
            problem = f'{ref[:60]} is not a reference to this error group.'
        data = query.error_group(group_id)
    if data is None:
        raise Http404
    this = None
    if data.get('occurrence'):
        occ = data['occurrence']
        current = _row(occ['record'])
        current['row_class'] = 'log-row--current'
        this = {'ref': data['ref'], 'record': current, 'before': occ['before'], 'after': occ['after'],
                'rows': _label_events([*_rows(occ['before']), current, *_rows(occ['after'])])}
    elif data.get('ref'):
        problem = f"{data['ref']}: that occurrence is no longer stored (older lines are purged first)."
    group = data['group']
    names = _events(e['event_id'] for e in data['events'])
    events = [{'id': e['event_id'], 'n': e['n'], 'name': names.get(e['event_id'], ('', ''))[0],
               'code': names.get(e['event_id'], ('', ''))[1]} for e in data['events']]
    occurrences = [{'record': _row(o['record']), 'before': o['before'],
                    'rows': _rows([*o['before'], o['record']])} for o in data['occurrences']]
    latest = data['occurrences'][0] if data['occurrences'] else None
    if this:
        latest = {'before': this['before'], 'record': this['record']}
    text = copy_text(f"error group #{group['id']}", [('reference', this['ref'] if this else ''),
        ('title', group['title']), ('status', group['status']), ('source', group['source']), ('env', group['env']),
        ('event', group['event']), ('where', group['where']), ('count', group['count']),
        ('first_seen', group['first_seen']), ('last_seen', group['last_seen']),
        ('releases', f"{group['first_release']} → {group['last_release']}"),
        ('events', ', '.join(f"{e['code'] or e['id']}×{e['n']}" for e in events))],
        ([*latest['before'], latest['record'], *(this['after'] if this else [])] if latest else []),
        more=[f"Command: python manage.py logs ref {this['ref']}" if this
              else f"Command: python manage.py logs error {group['id']}"])
    return _render(request, 'diagnostics/logs/error.html', 'errors', {
        'this': this, 'problem': problem,
        'group': {**group, 'first_when': _when(group['first_seen']), 'last_when': _when(group['last_seen'])},
        'occurrences': occurrences, 'releases': data['releases'], 'task_runs': data['task_runs'],
        'events': events, 'copy': text, 'statuses': ErrorGroup.STATUSES})


def _status_summary(ctx):
    status = (ctx.get('args') or {}).get('status', '')
    return f'Mark error group #{ctx.get("args", {}).get("group_id", "?")} as {status}'


@agent_action('set_error_group_status', 'Mark an error group new, known or fixed (staff).',
              help='Fixed remembers the release, so the error reopens when it comes back on a newer one.',
              params={'status': P('string', 'new, known or fixed', enum=['new', 'known', 'fixed'])},
              title='Changed an error group',
              example={'group_id': '$error_group', 'status': 'known'})
@change_groups
@require_POST
def error_status(request, group_id):
    group = get_object_or_404(ErrorGroup, pk=group_id)
    status = request.POST.get('status', '')
    before = history.snapshot(group, ['status', 'fixed_release'])
    try:
        errors.set_status(group, status, request.POST.get('release', '').strip())
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('diagnostics:log_error', group_id=group.pk)
    history.log(request.user, group, before, history.snapshot(group, ['status', 'fixed_release']))
    label = dict(ErrorGroup.STATUSES)[status]
    messages.success(request, f'Error group #{group.pk} is now {label.lower()}.')
    return redirect('diagnostics:log_error', group_id=group.pk)


# ---------------------------------------------------------------------------
# Slow routes
# ---------------------------------------------------------------------------

@agent_action('logs_slow', 'Slow routes (staff): p50 / p95 / max per route with example request ids (?since=24h, '
              '?route=).', kind='read')
@staff_required
def slow(request):
    since = request.GET.get('since', '').strip() or '24h'
    route = request.GET.get('route', '').strip()
    problem, rows = '', []
    try:
        rows = query.slow_routes({'since': since, 'route': route, 'limit': 100})
    except query.QueryError as exc:  # Not logged: a bad filter; shown on the page
        problem = str(exc)
    text = copy_text('slow routes', [('since', since), ('route', route)], more=[
        f"{r['method']} {r['route']} n={r['count']} p50={r['p50']} p95={r['p95']} max={r['max']} ms "
        f"examples={','.join(r['examples'])}" for r in rows[:COPY_LINES]])
    return _render(request, 'diagnostics/logs/slow.html', 'slow', {
        'rows': rows, 'since': since, 'route': route, 'problem': problem, 'copy': text,
        'windows': ('1h', '24h', '7d', '30d')})


# ---------------------------------------------------------------------------
# One request
# ---------------------------------------------------------------------------

def waterfall(request_row, spans):
    """Spans as bars: offset and width in % of the request (or of the spans' own span when there is no request)."""
    start = _dt(request_row['ts']) if request_row else None
    starts = [_dt(s['ts']) for s in spans]
    if start is None and starts:
        start = min(s for s in starts if s)
    if start is None:
        return []
    ends = [((s_ts - start).total_seconds() * 1000 + s['ms']) for s, s_ts in zip(spans, starts) if s_ts]
    total = max([request_row['ms'] if request_row else 0, *ends, 1])
    bars = []
    for s, s_ts in zip(spans, starts):
        offset = max(0.0, (s_ts - start).total_seconds() * 1000) if s_ts else 0.0
        bars.append({**s, 'offset_ms': round(offset), 'start_pct': round(100 * offset / total, 2),
                     'width_pct': round(max(0.4, 100 * s['ms'] / total), 2)})
    return bars


@agent_action('logs_request', 'One request by its X-Request-Id (staff).',
              help="Facts, spans, server lines, the app lines around it, the same session's previous and next "
                   'requests.',
              kind='read')
@staff_required
def request_detail(request, req_id):
    data = query.request_detail(req_id)
    if data is None:
        raise Http404
    req = data['request']
    server, app = _rows(data['server']), _rows(data['app'])
    bars = waterfall(req, data['spans'])
    event = _events([req['event_id']] if req else []).get(req['event_id']) if req else None
    facts = [('req_id', req_id)]
    if req:
        facts += [('when', req['ts']), ('request', f"{req['method']} {req['route']} → {req['status']}"),
                  ('time', f"{req['ms']} ms (db {req['db_ms']} ms / {req['db_queries']} queries, outside "
                           f"{req['ext_ms']} ms)"), ('screen', req['screen']), ('event_id', req['event_id']),
                  ('platform', f"{req['platform']} {req['app_version']}".strip()), ('kept', req['keep']),
                  ('release', req['release']), ('router_id', req['router_id'])]
    facts += [('previous', data['previous_req_id']), ('next', data['next_req_id'])]
    text = copy_text(f'request {req_id}', facts, [*data['server'], *data['app']], more=[
        f"span {s['kind']} {s['op']} +{s['offset_ms']} ms {s['ms']} ms {'ok' if s['ok'] else 'FAILED ' + s['status']}"
        for s in bars[:20]])
    return _render(request, 'diagnostics/logs/request.html', 'logs', {
        'req_id': req_id, 'req': req, 'bars': bars, 'server': server, 'app': app, 'event_info': event,
        'previous': data['previous_req_id'], 'next': data['next_req_id'], 'copy': text})


# ---------------------------------------------------------------------------
# An event's timeline
# ---------------------------------------------------------------------------

@agent_action('logs_event_timeline', "One event's timeline across the server and the phones (staff).",
              help='?event= (code or id), ?around= (an ISO time; default now), ?minutes= (each side, default 5).',
              kind='read')
@staff_required
def event_timeline(request):
    value = request.GET.get('event', '').strip()
    around = request.GET.get('around', '').strip()
    try:
        minutes = max(1, min(24 * 60, int(request.GET.get('minutes') or 5)))
    except ValueError:  # Not logged: a bad number falls back to 5 minutes
        minutes = 5
    problem, data, items, event = '', None, [], None
    if value:
        try:
            data = query.event_timeline(value, around or None, minutes)
            event = _events([data['event_id']]).get(data['event_id'])
        except query.QueryError as exc:  # Not logged: a bad filter; shown on the page
            problem = str(exc)
        except ValidationError:  # Not logged: a bad time; shown on the page
            problem = 'Not a time.'
    if data:
        for item in data['items'][:1000]:
            row = _row(item) if item['kind'] == 'record' else {**item, 'when': _when(item.get('ts'))}
            items.append(row)
    text = copy_text('event timeline', [('event', value), ('event_name', event[0] if event else ''),
                                        ('from', data and data['from']), ('to', data and data['to'])],
                     [i for i in (data or {}).get('items', []) if i['kind'] == 'record'], more=[
                         f"{i['ts']} REQUEST {i['method']} {i['route']} {i['status']} {i['ms']} ms req_id={i['req_id']}"
                         if i['kind'] == 'request' else
                         f"{i['ts']} TASK {i['name']} {i['outcome']} {i['ms']} ms run={i['id']}"
                         for i in (data or {}).get('items', []) if i['kind'] != 'record'][:20])
    return _render(request, 'diagnostics/logs/event.html', 'event', {
        'value': value, 'around': around, 'minutes': minutes, 'data': data, 'items': items, 'event_info': event,
        'problem': problem, 'copy': text})


# ---------------------------------------------------------------------------
# Sessions and tasks
# ---------------------------------------------------------------------------

@agent_action('logs_session', 'An app launch (session_id, 16 hex) or a debug session (D-XXXXX) as one list of lines '
              '(staff).', kind='read')
@staff_required
def session_view(request, session_id):
    data = query.session(session_id, limit=2000)
    rows = _label_events(_rows(data['records']))
    info = data.get('session')
    if not rows and not info:
        raise Http404
    key = data.get('code') or data.get('session_id')
    facts = [('session', key)]
    if info:
        facts += [(k, info.get(k)) for k in ('platform', 'reason', 'app', 'build', 'os', 'model', 'event_id',
                                             'started_at', 'entries', 'errors')]
    errors_first = [r for r in data['records'] if r.get('level') in ('error', 'fault')]
    text = copy_text(f'session {key}', facts, errors_first or data['records'][-COPY_LINES:],
                     more=[f"Records: {len(rows)}"])
    return _render(request, 'diagnostics/logs/session.html', 'logs', {
        'key': key, 'info': info, 'rows': rows, 'copy': text})


@agent_action('logs_tasks', 'Background task runs (staff): ?failed=1, ?name= (prefix), ?event=, ?since=.', kind='read')
@staff_required
def task_list(request):
    filters = {k: request.GET.get(k, '').strip() for k in ('name', 'event', 'since') if request.GET.get(k)}
    if request.GET.get('failed'):
        filters['failed'] = True
    problem, runs = '', []
    try:
        runs = query.tasks({**filters, 'limit': 1000})
    except query.QueryError as exc:  # Not logged: a bad filter; shown on the page
        problem = str(exc)
    for t in runs:
        t['when'] = _when(t['ts'])
    pager = paging.page(request, runs)
    text = copy_text('task runs', sorted((k, v) for k, v in filters.items()), more=[
        f"run={t['id']} {t['ts']} {t['name']} {t['outcome']} {t['ms']} ms {t['detail'][:120]}"
        for t in list(pager)[:COPY_LINES]])
    return _render(request, 'diagnostics/logs/tasks.html', 'tasks', {
        'filters': filters, 'runs': list(pager), 'pager': pager, 'problem': problem, 'copy': text})


@agent_action('logs_task_run', 'One task run (staff): its spans and the lines it logged.', kind='read')
@staff_required
def task_detail(request, run_id):
    data = query.task_run(run_id)
    if data is None:
        raise Http404
    task = data['task']
    bars = waterfall({'ts': task['ts'], 'ms': task['ms']}, data['spans'])
    rows = _rows(data['records'])
    text = copy_text(f"task run {task['id']}", [
        ('name', task['name']), ('key', task['key']), ('when', task['ts']), ('outcome', task['outcome']),
        ('time', f"{task['ms']} ms (db {task['db_ms']} ms / {task['db_queries']} queries)"),
        ('trigger', task['trigger']), ('event_id', task['event_id']), ('detail', task['detail']),
        ('group', task['group_id']), ('release', task['release'])], data['records'], more=[
        f"span {s['kind']} {s['op']} +{s['offset_ms']} ms {s['ms']} ms {'ok' if s['ok'] else 'FAILED ' + s['status']}"
        for s in bars[:20]])
    return _render(request, 'diagnostics/logs/task.html', 'tasks', {
        'task': {**task, 'when': _when(task['ts'])}, 'bars': bars, 'rows': rows, 'copy': text})


# ---------------------------------------------------------------------------
# The browser's own capture: POST /console/log/
# ---------------------------------------------------------------------------

BROWSER_EVENTS = ('browser.error', 'browser.rejection', 'browser.fetch_failed')
MAX_BATCH = 20
MAX_BODY = 32 * 1024


def _page_facts(path, user):
    """(screen = the page's URL name, event id when the page is one of the person's events) for a console path."""
    path = str(path or '').split('?', 1)[0].split('#', 1)[0][:300]
    if not path.startswith('/console/'):
        return '', None
    try:
        match = resolve(path)
    except Resolver404:  # Not logged: a path outside the URLconf has no page facts
        return '', None
    screen = (f'{match.namespace}:{match.url_name}' if match.namespace else match.url_name or '')[:80]
    event_id = match.kwargs.get('event_id')
    if isinstance(event_id, int) and not hooks.may_change_event(user, event_id):
        event_id = None
    return screen, event_id if isinstance(event_id, int) else None


def _browser_family(agent):
    """The record's `os` for the browser: 'Safari on iPhone' (attnd.user_agents.describe), never the raw agent."""
    from attnd.user_agents import describe
    return describe(str(agent or ''))[:48]


def _clean_fields(name, raw):
    """Only the catalogue's fields for the event, as short strings / small numbers."""
    from diagnostics import records
    spec = records.event_spec(name) or {}
    allowed = set(spec.get('required', [])) | set(spec.get('optional', []))
    out = {}
    for key in allowed:
        value = (raw or {}).get(key) if isinstance(raw, dict) else None
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, (int, float)):
            out[key] = max(-1, min(10 ** 7, int(value)))
        elif isinstance(value, str):
            text = value.strip()
            if key == 'path':
                text = records.redact_text(text.split('?', 1)[0])[:200]
            elif key == 'req_id':
                text = records.clean_request_id(text) or ''
            else:
                text = records.redact_text(text)[:300]
            if text:
                out[key] = text
    return out


def browser_record(entry, user, agent):
    """A v2 browser record from one posted entry (None when it isn't one of the browser events)."""
    from diagnostics import log, records
    if not isinstance(entry, dict) or entry.get('event') not in BROWSER_EVENTS:
        return None
    name = entry['event']
    fields = _clean_fields(name, entry.get('f'))
    screen, event_id = _page_facts(entry.get('page'), user)
    fields.pop('page', None)
    if screen:
        fields['page'] = screen
    message = records.redact_text(str(entry.get('msg') or fields.get('message') or ''))[:500]
    error = None
    if name != 'browser.fetch_failed':
        stack = entry.get('stack')
        frames = [records.redact_text(str(line))[:200] for line in stack[:20]] if isinstance(stack, list) else []
        error = {'type': 'ScriptError' if name == 'browser.error' else 'UnhandledRejection', 'domain': 'browser',
                 'message': message[:280], 'where': screen, **({'stack': frames} if frames else {})}
    record = log.build(name, message, error=error, fields=fields)
    record.update({'source': 'browser', 'os': _browser_family(agent), 'model': '', 'user_id': user.pk,
                   'screen': screen, 'req_id': fields.get('req_id', '')})
    record.pop('task', None)
    if event_id:
        record['event_id'] = event_id
    else:
        record.pop('event_id', None)
    session = str(entry.get('session_id') or '')
    if len(session) == 16 and all(c in '0123456789abcdef' for c in session):
        record['session_id'] = session
    else:
        record.pop('session_id', None)
    return record


@signed_in
@require_POST
def browser_log(request):
    """The console's script errors, unhandled rejections and failed fetches (console/static/console/log.js): a batch
    of ≤ 20 entries, signed in only, rate limited per person; stored as `browser` records with the person's id."""
    from diagnostics import capture
    limit = RateLimit('browser_log_user')
    if limit.hit(request.user.pk) > limit.limit:
        return JsonResponse({'error': 'Too many log lines.'}, status=429, headers={'Retry-After': str(limit.window)})
    if len(request.body) > MAX_BODY:
        return JsonResponse({'error': 'Too large.'}, status=413)
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:  # Not logged: a malformed line from the browser, answered 400
        return JsonResponse({'error': 'Not JSON.'}, status=400)
    entries = data.get('entries') if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return JsonResponse({'error': 'entries must be a list.'}, status=400)
    agent = request.META.get('HTTP_USER_AGENT', '')
    stored = 0
    for entry in entries[:MAX_BATCH]:
        record = browser_record(entry, request.user, agent)
        if record is not None:
            capture.store_record(record)
            stored += 1
    return JsonResponse({'accepted': stored})
