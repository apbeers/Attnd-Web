"""The logs as reads (docs/shared/logging.md §7, staff, read-only; ``@capability``, docs/web/capabilities.md): thin
wrappers over diagnostics/query.py, the same functions `manage.py logs` and Platform → Logs use, with compact,
bounded JSON (records trimmed, lists capped). The chat, MCP and the gateway run them as the person.

search_logs · get_request · list_error_groups · get_error_group · slow_endpoints · event_timeline · log_stats
"""
from functools import wraps

from agent.registry import capability
from diagnostics import query

PERM = 'diagnostics.view_diagnosticsession'
MAX_LINES = 200
STACK_FRAMES = 6
DROP = ('v', 'received_at', 'mono_ms', 'seq', 'model', 'state', 'net')


def compact(record):
    """A record without bookkeeping keys, its stack cut to the top frames."""
    out = {k: v for k, v in record.items() if k not in DROP}
    error = out.get('error')
    if isinstance(error, dict) and isinstance(error.get('stack'), list) and len(error['stack']) > STACK_FRAMES:
        out['error'] = {**error, 'stack': error['stack'][:STACK_FRAMES], 'frames_cut': len(error['stack'])}
    return out


def _lines(records, limit=MAX_LINES):
    records = list(records)
    return [compact(r) for r in records[:limit]], len(records) > limit


def _limit(value, default, top):
    return max(1, min(top, value)) if isinstance(value, int) and not isinstance(value, bool) else default


def _safe(fn):
    @wraps(fn)
    def run(user, args):
        try:
            return fn(user, args if isinstance(args, dict) else {})
        except query.QueryError as exc:  # Not logged: a bad filter; the tool returns the reason
            return {'error': str(exc)}
        except (TypeError, ValueError) as exc:  # Not logged: a bad argument; the tool returns the reason
            return {'error': f'Bad argument: {exc}'}
    return run


FILTER_KEYS = ('event', 'level', 'source', 'name', 'req', 'session', 'anon', 'user', 'diag', 'task', 'text', 'since',
               'until')


def search_logs(user, a):
    filters = {k: str(a[k])[:200] for k in FILTER_KEYS if a.get(k) not in (None, '')}
    filters['limit'] = _limit(a.get('limit'), 50, MAX_LINES)
    rows = query.search(filters)
    return {'filters': {k: v for k, v in filters.items() if k != 'user'}, 'count': len(rows),
            'records': [compact(r) for r in rows]}


def get_request(user, a):
    data = query.request_detail(str(a.get('req_id') or '')[:64])
    if data is None:
        return {'error': 'No request with that id (only kept requests and their lines are stored).'}
    server, server_cut = _lines(data['server'])
    app, app_cut = _lines(data['app'])
    return {**data, 'spans': data['spans'][:100], 'server': server, 'app': app,
            **({'truncated': True} if server_cut or app_cut else {})}


def list_error_groups(user, a):
    filters = {k: a[k] for k in ('status', 'source', 'since') if a.get(k)}
    filters['limit'] = _limit(a.get('limit'), 30, 100)
    groups = query.error_groups(filters)
    return {'groups': groups, 'count': len(groups)}


def get_error_group(user, a):
    occurrences = _limit(a.get('occurrences'), 5, 10)
    if a.get('ref'):  # an error alert's reference: the group + that occurrence with the lines before and after
        data = query.by_reference(str(a['ref'])[:80], occurrences)
    elif a.get('group_id') is not None:
        data = query.error_group(int(a.get('group_id')), occurrences=occurrences)
    else:
        return {'error': 'Give group_id or ref.'}
    if data is None:
        return {'error': 'No such error group.'}
    data['occurrences'] = [{'record': compact(o['record']), 'before': [compact(r) for r in o['before']]}
                           for o in data['occurrences']]
    if data.get('occurrence'):
        occ = data['occurrence']
        data['occurrence'] = {'record': compact(occ['record']), 'before': [compact(r) for r in occ['before']],
                              'after': [compact(r) for r in occ['after']]}
    return data


def slow_endpoints(user, a):
    rows = query.slow_routes({'since': a.get('since') or '24h', 'route': str(a.get('route') or '')[:160],
                              'limit': _limit(a.get('limit'), 20, 50)})
    keys = ('method', 'route', 'count', 'client_errors', 'server_errors', 'avg', 'p50', 'p95', 'max', 'examples')
    return {'routes': [{k: r.get(k) for k in keys} for r in rows]}


def event_timeline(user, a):
    minutes = _limit(a.get('minutes'), 5, 24 * 60)
    data = query.event_timeline(a.get('event'), a.get('around') or None, minutes)
    items = data['items']
    out = [compact(i) if i['kind'] == 'record' else i for i in items[:300]]
    return {**data, 'items': out, **({'truncated': len(items)} if len(items) > 300 else {})}


def log_stats(user, a):
    return query.stats()


STR = {'type': 'string'}
INT = {'type': 'integer'}


def _obj(props=None, required=()):
    return {'type': 'object', 'additionalProperties': False, 'properties': props or {}, 'required': list(required)}


SEARCH_PROPS = {
    'event': {'type': 'string', 'description': 'Event code or id'},
    'level': {'type': 'string', 'description': 'Minimum level: trace, debug, info, notice, warning, error, fault'},
    'source': {'type': 'string', 'description': 'server, browser, ios or android'},
    'name': {'type': 'string', 'description': 'Event name, e.g. net.request.failed, or a prefix with * (net.*)'},
    'req': {'type': 'string', 'description': 'X-Request-Id'},
    'session': {'type': 'string', 'description': 'App launch session_id (16 hex) or a debug code D-XXXXX'},
    'anon': {'type': 'string', 'description': "An app install's monthly anon_id"},
    'user': {'type': 'string', 'description': 'Console account: email or id (records show only the id)'},
    'diag': {'type': 'string', 'description': 'Debug code D-XXXXX'},
    'task': {'type': 'string', 'description': 'Task name or prefix, e.g. scheduler:watch or agent:*'},
    'text': {'type': 'string', 'description': 'Words in the message'},
    'since': {'type': 'string', 'description': '2h, 7d, 30m or an ISO time (UTC)'},
    'until': {'type': 'string', 'description': '2h, 7d or an ISO time (UTC)'},
    'limit': {'type': 'integer', 'description': f'At most this many records (default 50, ≤ {MAX_LINES})'},
}

AREA = 'diagnostics'


def _register():
    for name, description, help_text, params, fn in (
        ('search_logs', 'Search the unified logs (server, console browser, iOS and Android): records newest first.',
         'With their ids (req_id, session_id, event_id, group_id). Filters are combined.', _obj(SEARCH_PROPS),
         search_logs),
        ('get_request', 'Everything about one request by its X-Request-Id.',
         "The request (route, status, ms, db time), its spans (outside calls), server lines, the app lines around it "
         "and the same app session's previous and next request ids.", _obj({'req_id': STR}, ['req_id']), get_request),
        ('list_error_groups', 'Error groups (one per fingerprint), newest first.',
         'Status new / known / fixed, count, first / last seen, releases and the events they hit.',
         _obj({'status': {'type': 'string', 'enum': ['new', 'known', 'fixed']},
               'source': {'type': 'string', 'description': 'server, browser, ios or android'},
               'since': {'type': 'string', 'description': 'Last seen since: 2h, 7d or an ISO time'},
               'limit': {'type': 'integer', 'description': 'Default 30, ≤ 100'}}), list_error_groups),
        ('get_error_group', 'One error group: its facts, releases, affected events, task runs and latest occurrences.',
         'Each occurrence with the 10 lines logged before it in the same context. With `ref` (the reference in an '
         'alert email, ATTND-ERR-<ENV>-<group id>-<log record id>) instead of group_id, also `occurrence`: that exact '
         'record with the 10 lines before and after it.',
         _obj({'group_id': INT, 'ref': {'type': 'string', 'description': 'An alert reference, e.g. '
                                                                         'ATTND-ERR-DEV-42-918273'},
               'occurrences': {'type': 'integer', 'description': 'Default 5, ≤ 10'}}),
         get_error_group),
        ('slow_endpoints', 'p50 / p95 / max time per route over a window, slowest p95 first.',
         'With example slow request ids for get_request.',
         _obj({'since': {'type': 'string', 'description': 'Default 24h'},
               'route': {'type': 'string', 'description': 'Only routes containing this'},
               'limit': {'type': 'integer', 'description': 'Default 20, ≤ 50'}}), slow_endpoints),
        ('event_timeline', "One event's timeline across the server and the phones, ±minutes around a time.",
         'Records, kept requests and task runs interleaved, oldest first.',
         _obj({'event': {'type': 'string', 'description': 'Event code or id'},
               'around': {'type': 'string', 'description': 'ISO time (UTC); default: now'},
               'minutes': {'type': 'integer', 'description': 'Each side, default 5'}}, ['event']), event_timeline),
        ('log_stats', 'The log tables: sizes, the storage cap, records per level and source (24 h), error groups.',
         'Records per level and source in the last 24 hours, error groups per status.', _obj(), log_stats),
    ):
        capability(name, description, PERM, params, help=help_text, area=AREA,
                   title=name.replace('_', ' ').capitalize())(_safe(fn))


_register()
