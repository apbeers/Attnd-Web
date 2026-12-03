"""The deprecation link (docs/system/platform-graph.md → Deprecation): for an API field or endpoint node, which app
versions still read it and how many devices and requests use it, from the graph (which app code reads it now), the
stored releases (`GraphSnapshot.reads` / `versions`: when an app stopped reading it) and the version tracking
(Device.app_version / last_seen, ApiRequestDay; events/versions.py). The Trace page, the Roots side panel and the MCP
`deprecation_check(node=…)` show it.

An app that reads the node in the current graph: every version in use reads it (all its active devices and its
requests to the node's endpoint count). An app whose code no longer reads it: the versions below the first stored
release that stopped are the readers (events.versions.deprecation_check with that version as the minimum). Never read
in the stored history: only devices older than the oldest stored release are unknown.
"""

from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from platform_admin import graph as G

APPS = (('ios', 'iOS'), ('android', 'Android'))
KINDS = ('api:field', 'api:endpoint', 'api:push')


def _covers(read_id, node_id):
    """True when reading `read_id` means reading `node_id` or something inside it (a sub-field)."""
    return read_id == node_id or read_id.startswith(node_id + '[') or read_id.startswith(node_id + '.')


def endpoint_of(g, node_id):
    node = g.get(node_id) or {}
    if node.get('kind') == 'api:endpoint':
        return node_id
    if node.get('endpoint'):
        return node['endpoint']
    seen, frontier = {node_id}, [node_id]
    for _ in range(8):  # up the contains edges: sub-field → field → endpoint
        nxt = []
        for nid in frontier:
            for e in g.inc.get(nid, []):
                if e['kind'] == 'contains' and e['from'] not in seen:
                    if e['from'].startswith('api:endpoint:'):
                        return e['from']
                    seen.add(e['from'])
                    nxt.append(e['from'])
        frontier = nxt
    return ''


def route_of(endpoint_id):
    """('GET', '/api/v2/events/{id}/bundle/') from an endpoint node id, or ('', '')."""
    if not endpoint_id:
        return '', ''
    method, _, route = G.name_of(endpoint_id).partition(' ')
    return method, route


def readers(g, node_id):
    """{app: [app node ids whose code reads, maps to or calls the node or a field inside it]}."""
    out = defaultdict(set)
    targets = [n for n in g.nodes if n.startswith(G.kind_of(node_id) + ':') and _covers(n, node_id)] \
        if node_id.startswith('api:field:') else [node_id]
    for t in targets:
        for e in g.inc.get(t, []):
            app = e['from'].split(':', 1)[0]
            if app in ('ios', 'android') and e['kind'] in ('reads', 'maps_to', 'calls', 'pushes_to'):
                out[app].add(e['from'])
        for e in g.out.get(t, []):  # a push type → the app file handling it
            app = e['to'].split(':', 1)[0]
            if app in ('ios', 'android') and e['kind'] == 'pushes_to':
                out[app].add(e['to'])
    return {app: sorted(ids) for app, ids in out.items()}


def history(node_id, app):
    """The stored releases for one app, oldest first: [(version, reads it?, web sha, deployed_at)]."""
    from platform_admin.graph_history import site
    from platform_admin.models import GraphSnapshot
    rows = []
    for snap in (GraphSnapshot.objects.filter(site=site()).defer('data').order_by('deployed_at', 'id')):
        reads = (snap.reads or {}).get(app)
        if reads is None:
            continue  # that build had no scan of this app
        version = (snap.versions or {}).get(app, '')
        rows.append((version, any(_covers(r, node_id) for r in reads), snap.web_sha, snap.deployed_at))
    return rows


def _devices(platform, since):
    from events.models import Device
    rows = (Device.objects.real().filter(platform=platform, last_seen__gte=since)
            .values('app_version').annotate(n=Count('id')))
    return {r['app_version'] or '': r['n'] for r in rows}


def _requests(platform, method, route, since):
    from events.models import ApiRequestDay
    if not route:
        return {}
    q = ApiRequestDay.objects.filter(route=route, platform=platform, day__gte=since.date())
    if method:
        q = q.filter(method=method)
    return {r['app_version'] or '': r['n'] for r in q.values('app_version').annotate(n=Sum('count'))}


def _by_version(devices, requests, keep=None):
    from events.versions import _sort_key, is_below
    out = []
    for v in sorted(set(devices) | set(requests), key=_sort_key, reverse=True):
        if keep is not None and is_below(v, keep) is not True:
            continue
        out.append({'version': v or '(no version)', 'devices': devices.get(v, 0), 'requests': requests.get(v, 0)})
    return out


def usage(g, node_id, days=30, now=None):
    """Which app versions read the node and how many devices and requests use it in the last `days` days."""
    from events.versions import version_key
    node = g.get(node_id) if g is not None else None
    if node is None:
        return {'error': f'No node {node_id} in the platform graph.'}
    if node['kind'] not in KINDS:
        return {'error': 'Usage is shown for API fields, endpoints and push types.', 'node': node_id}
    now = now or timezone.now()
    since = now - timedelta(days=days)
    endpoint = endpoint_of(g, node_id) if node['kind'] != 'api:push' else ''
    method, route = route_of(endpoint)
    current = readers(g, node_id)
    apps = {}
    for app, label in APPS:
        scanned = app in (g.repos or {})
        rows = history(node_id, app)
        oldest = next((v for v, _r, _s, _d in rows if version_key(v)), '')
        devices, requests = _devices(app, since), _requests(app, method, route, since)
        info = {'label': label, 'scanned': scanned, 'readers': current.get(app, [])[:30],
                'current_version': ((g.data.get('apps') or {}).get(app) or {}).get('version', ''),
                'history': [{'version': v, 'reads': r, 'web_sha': s[:10], 'deployed': d.isoformat(timespec='minutes')}
                            for v, r, s, d in rows[-12:]]}
        if current.get(app):
            first = next((v for v, r, _s, _d in rows if r and v), '')
            info.update(status='reads', versions='every version in use' + (f' (read since at least {first})'
                                                                            if first else ''),
                        min_version='', by_version=_by_version(devices, requests))
        else:
            stopped = ''
            for idx, (v, r, _s, _d) in enumerate(rows):
                if r and idx + 1 < len(rows) and not rows[idx + 1][1] and rows[idx + 1][0]:
                    stopped = rows[idx + 1][0]
            if stopped:
                info.update(status='stopped', versions=f'versions below {stopped}', min_version=stopped,
                            by_version=_by_version(devices, requests, keep=stopped))
            else:
                info.update(status='not_read', min_version='',
                            versions=('none in the stored releases' + (f' (older than {oldest}: unknown)'
                                                                        if oldest else ' (no release stored yet)')),
                            by_version=_by_version(devices, requests, keep=oldest) if oldest else [])
                info['unknown'] = True
        info['devices'] = sum(r['devices'] for r in info['by_version'])
        info['requests'] = sum(r['requests'] for r in info['by_version'])
        if info['status'] == 'not_read' and not oldest:
            info['devices'] = info['requests'] = 0
        info['active_devices'] = sum(devices.values())
        apps[app] = info
    out = {'node': node_id, 'kind': node['kind'], 'label': node.get('label', ''), 'endpoint': endpoint,
           'method': method, 'route': route, 'days': days, 'since': since.isoformat(timespec='minutes'),
           'apps': apps}
    out.update(verdict(out))
    return out


def verdict(u):
    """{'safe': True / False / None (unknown), 'verdict': text, 'reasons': [...]}."""
    reasons, unknown = [], []
    for app, info in u['apps'].items():
        label = info['label']
        if info['status'] == 'reads':
            reasons.append(f"{label}: the current code reads it ({len(info['readers'])} place"
                           f"{'s' if len(info['readers']) != 1 else ''}); {info['devices']} active device"
                           f"{'s' if info['devices'] != 1 else ''} in the last {u['days']} days")
        elif info['status'] == 'stopped' and (info['devices'] or info['requests']):
            reasons.append(f"{label}: {info['devices']} device(s) on {info['versions']} still in use, "
                           f"{info['requests']} request(s) to its endpoint from them")
        elif info['status'] == 'not_read' and info.get('unknown') and (info['devices'] or info['requests']):
            unknown.append(f"{label}: {info['devices']} device(s) older than the stored history "
                           f'(whether they read it is unknown)')
        elif not info['scanned']:
            unknown.append(f'{label}: the app was not scanned into this graph')
    contract = ' The v2 contract still forbids removing it (events/tests_contract.py): drop it in a new /api/v3/.' \
        if u['kind'] in KINDS else ''
    if reasons:
        return {'safe': False, 'reasons': reasons + unknown,
                'verdict': f"Not safe to remove {u['label']}: " + '; '.join(reasons) + '.' + contract}
    if unknown:
        return {'safe': None, 'reasons': unknown,
                'verdict': f"Probably safe for the apps, but: {'; '.join(unknown)}.{contract}"}
    return {'safe': True, 'reasons': [],
            'verdict': f"No app code reads {u['label']} and no device on a version that read it was active in the "
                       f"last {u['days']} days: safe for the apps.{contract}"}


def check(user, args):
    """MCP `deprecation_check` with `node`: the graph + usage answer (and the version check when platform and
    min_version are given too)."""
    from events import versions
    node = str(args.get('node') or '').strip()[:300]
    try:
        days = max(1, min(int(args.get('days') or 30), versions.VERSION_DAYS_KEPT))
    except (TypeError, ValueError):  # Not logged: a malformed window falls back to the default
        days = 30
    if not node:
        return versions.deprecation_check(args.get('platform'), args.get('min_version'), args.get('route') or '', days)
    if not user.has_perm('platform_admin.view_architecture'):
        return {'error': 'Checking a graph node needs the architecture permission (superusers).'}
    g = G.load()
    if g is None:
        return {'error': 'No platform graph on this server yet (CI builds it with each deploy).'}
    if node not in g.nodes:
        hits = [n['id'] for n in G.search(g, node, 10, kinds={'api:field', 'api:endpoint', 'api:push'})]
        return {'error': f'No node {node} in the graph.', 'matches': hits}
    out = usage(g, node, days)
    if args.get('platform') and args.get('min_version'):
        out['version_check'] = versions.deprecation_check(args.get('platform'), args.get('min_version'),
                                                          out.get('route') or '', days)
    return out
