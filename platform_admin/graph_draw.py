"""Drawing the platform graph for Platform → Architecture (Trace, iOS, Android): layouts as plain data that the templates
turn into inline SVG (no libraries), and the tables the app tabs show. Reads `graph.Loaded`; no database."""

import math
import re
from collections import defaultdict
from urllib.parse import urlencode

from platform_admin import graph as G

BOX_W, BOX_H, V_GAP, COL_GAP, TOP = 212, 34, 10, 72, 44
LABEL_CHARS = 27


def _short(text, n=LABEL_CHARS):
    return text if len(text) <= n else text[:n - 1] + '…'


def node_view(g, node_id):
    n = g.get(node_id) or {'id': node_id, 'kind': G.kind_of(node_id), 'label': node_id}
    return {'id': node_id, 'kind': n['kind'], 'kind_label': G.KIND_LABELS.get(n['kind'], n['kind']),
            'label': n.get('label') or node_id, 'layer': n.get('layer', G.KIND_LAYER.get(n['kind'], 'web')),
            'repo': n.get('repo', ''), 'code': G.link(n), 'doc': n.get('doc', ''), 'doc_url': G.doc_link(n),
            'summary': n.get('summary', ''), 'path': n.get('path', ''), 'line': n.get('line') or '',
            'trace': '?' + urlencode({'node': node_id}), 'css': n['kind'].replace(':', '-')}


def trace_diagram(g, t):
    """Columns: upstream levels (furthest left), the node, downstream levels; boxes and the typed edges between them."""
    columns = [('Upstream ' + str(i + 1), lv) for i, lv in reversed(list(enumerate(t['up'])))]
    columns.append(('Traced', [t['node']]))
    columns += [('Downstream ' + str(i + 1), lv) for i, lv in enumerate(t['down'])]
    pos, boxes, heads = {}, [], []
    tallest = max(len(ids) for _, ids in columns)
    height = TOP + tallest * (BOX_H + V_GAP) + 24
    for ci, (title, ids) in enumerate(columns):
        x = 16 + ci * (BOX_W + COL_GAP)
        heads.append({'x': x, 'label': title, 'count': len(ids)})
        offset = 0  # every column starts at the top (the traced node stays in view)
        for ri, node_id in enumerate(ids):
            y = TOP + offset + ri * (BOX_H + V_GAP)
            pos[node_id] = (x, y)
            v = node_view(g, node_id)
            v.update(x=x, y=round(y), w=BOX_W, h=BOX_H, short=_short(v['label']), tx=x + 10, ty=round(y) + 22,
                     picked=node_id == t['node'])
            boxes.append(v)
    edges = []
    for e in t['edges']:
        if e['from'] not in pos or e['to'] not in pos:
            continue
        (x1, y1), (x2, y2) = pos[e['from']], pos[e['to']]
        y1, y2 = y1 + BOX_H / 2, y2 + BOX_H / 2
        if x1 == x2:  # same column: a loop on the right
            sx = x1 + BOX_W
            d = f'M{sx},{y1:.0f} C{sx + 60},{y1:.0f} {sx + 60},{y2:.0f} {sx},{y2:.0f}'
        else:
            left_to_right = x1 < x2
            sx = x1 + BOX_W if left_to_right else x1
            ex = x2 if left_to_right else x2 + BOX_W
            mid = (sx + ex) / 2
            d = f'M{sx},{y1:.0f} C{mid:.0f},{y1:.0f} {mid:.0f},{y2:.0f} {ex},{y2:.0f}'
        edges.append({'d': d, 'kind': e['kind'], 'title': f"{e['from']} {e['kind']} {e['to']}"
                      + (f" ({e['via']})" if e.get('via') else '')})
    width = 16 + len(columns) * (BOX_W + COL_GAP)
    return {'width': width, 'height': round(height), 'boxes': boxes, 'edges': edges, 'heads': heads}


def edge_summary(g, node_id):
    """{kind: (in, out)} counts of a node's edges."""
    out = defaultdict(lambda: [0, 0])
    for e in g.inc.get(node_id, []):
        out[e['kind']][0] += 1
    for e in g.out.get(node_id, []):
        out[e['kind']][1] += 1
    return [{'kind': k, 'incoming': v[0], 'outgoing': v[1]} for k, v in sorted(out.items())]


EXAMPLES = ['api:field:locations[].context.hours', 'db:column:events_location.name', 'web:view:console:location_edit',
            'api:endpoint:GET /api/v2/events/{id}/bundle/', 'sched:step:watch', 'mcp:tool:edit_location']


# ---------------------------------------------------------------------------
# The iOS and Android tabs
# ---------------------------------------------------------------------------

LAYER_ORDER = {'ios': ['views', 'logic', 'state', 'api', 'system', 'widgets'],
               'android': ['ui', 'live', 'push', 'domain', 'data', 'data/api', 'data/net', 'data/prefs', 'data/log',
                           'data/attest', 'util', 'app']}


def layer_diagram(repo, layers, edges):
    order = [name for name in LAYER_ORDER.get(repo, []) if name in layers]
    order += sorted(name for name in layers if name not in order)
    w, gap, y = 150, 44, 118
    boxes, at = [], {}
    for i, name in enumerate(order):
        x = 16 + i * (w + gap)
        at[name] = x
        boxes.append({'name': name, 'x': x, 'y': y, 'w': w, 'h': 52, 'files': len(layers[name]),
                      'tx': x + 12, 'ty': y + 22, 'ty2': y + 41})
    paths = []
    for e in edges:
        if e['from'] not in at or e['to'] not in at:
            continue
        x1, x2 = at[e['from']] + w / 2, at[e['to']] + w / 2
        down = x1 < x2  # left to right above the boxes, right to left below
        lift = min(86, 22 + abs(x2 - x1) / 9)
        yy = y - 4 if down else y + 56
        cy = yy - lift if down else yy + lift
        paths.append({'d': f'M{x1:.0f},{yy} C{x1:.0f},{cy:.0f} {x2:.0f},{cy:.0f} {x2:.0f},{yy}',
                      'width': round(min(4.0, 0.8 + math.log2(1 + e['count']) / 2), 1), 'up': not down,
                      'title': f"{e['from']} → {e['to']}: {e['count']}"})
    return {'width': 16 + len(order) * (w + gap), 'height': 290, 'boxes': boxes, 'paths': paths}


def _api_fields_of(g, node_id, hops=3):
    """API fields an app field maps to (following maps_to up to `hops` steps: domain → DTO → API)."""
    found, frontier = set(), [node_id]
    for _ in range(hops):
        nxt = []
        for nid in frontier:
            for e in g.out.get(nid, []):
                if e['kind'] != 'maps_to':
                    continue
                if e['to'].startswith('api:field:'):
                    found.add(e['to'])
                else:
                    nxt.append(e['to'])
        frontier = nxt
    return found


def app_tab(g, repo):
    info = (g.data.get('apps') or {}).get(repo)
    if info is None:
        return None
    screens = []
    for n in g.by_kind.get(f'{repo}:screen', []):
        fields = set()
        for e in g.out.get(n['id'], []):
            if e['kind'] == 'reads':
                fields |= _api_fields_of(g, e['to']) if not e['to'].startswith('api:field:') else {e['to']}
        renders = [e['to'] for e in g.out.get(n['id'], []) if e['kind'] == 'renders']
        screens.append({**node_view(g, n['id']), 'fields': sorted(f[len('api:field:'):] for f in fields),
                        'renders': len(renders)})
    screens.sort(key=lambda s: (-len(s['fields']), s['label']))
    calls = []
    for n in g.by_kind.get(f'{repo}:file', []):
        for e in g.out.get(n['id'], []):
            if e['kind'] == 'calls' and e['to'].startswith('api:endpoint:'):
                tables = sorted({x['to'].split(':', 2)[2].split('.')[0] for x in g.out.get(e['to'], [])
                                 if x['kind'] in ('reads', 'writes') and x['to'].startswith('db:')})
                writes = sorted({x['to'].split(':', 2)[2].split('.')[0] for x in g.out.get(e['to'], [])
                                 if x['kind'] == 'writes'})
                calls.append({'endpoint': node_view(g, e['to']), 'method': e.get('detail', ''),
                              'file': n['path'], 'tables': tables, 'writes': writes})
    calls.sort(key=lambda c: c['endpoint']['label'])
    # Bundle fields this app decodes → the columns they come from, per table.
    per_table = defaultdict(lambda: {'fields': set(), 'columns': set()})
    for n in g.by_kind.get(f'{repo}:field', []):
        for api_field in _api_fields_of(g, n['id']):
            for e in g.out.get(api_field, []):
                if e['kind'] == 'maps_to' and e['to'].startswith('db:column:'):
                    table, col = e['to'].split(':', 2)[2].split('.', 1)
                    per_table[table]['fields'].add(api_field[len('api:field:'):])
                    per_table[table]['columns'].add(col)
    flow = [{'table': t, 'fields': sorted(v['fields']), 'columns': sorted(v['columns'])}
            for t, v in sorted(per_table.items())]
    layers = {layer['name']: layer['files'] for layer in info.get('layers', [])}
    arch = info.get('arch') or {}
    rules = sorted(arch.get('rules') or [], key=lambda r: (-(r.get('count') or 0), r.get('id') or ''))
    return {
        'repo': repo, 'label': info.get('label', repo), 'sha': (g.repos.get(repo) or {}).get('sha', ''),
        'screens': screens, 'screens_reading': sum(1 for s in screens if s['fields']), 'calls': calls, 'flow': flow,
        'layers': info.get('layers', []), 'diagram': layer_diagram(repo, layers, info.get('layer_edges', [])),
        'layer_edges': info.get('layer_edges', []), 'rules': rules, 'arch_error': arch.get('error', ''),
        'storage': info.get('storage', []), 'dependencies': info.get('dependencies', []),
        'matrix': g.data.get('matrix') or {}, 'unmatched': (g.data.get('coverage') or {}).get(f'{repo}_unmatched', []),
        'annotations': (g.data.get('coverage') or {}).get(f'{repo}_annotations', []),
        'captured': [{'id': s['id'], 'title': s['title'], 'count': len(s['elements']), 'width': s['width'],
                      'height': s['height']}
                     for s in ((g.data.get('screens') or {}).get(repo) or {}).get('screens') or []],
        'repo_url': G.REPO_URLS[repo], 'counts': {k: len(g.by_kind.get(f'{repo}:{k}', []))
                                                  for k in ('screen', 'file', 'field', 'storage')},
    }


def commits(g):
    """[(repo label, short sha, GitHub commit URL)] of the graph's source commits."""
    out = []
    for repo, label in (('web', 'attnd-web'), ('ios', 'attnd-ios'), ('android', 'attnd-android')):
        sha = (g.repos.get(repo) or {}).get('sha', '')
        if sha:
            base = re.sub(r'/blob/develop/$', '', G.REPO_URLS[repo])
            out.append({'repo': label, 'sha': sha[:10], 'url': f'{base}/commit/{sha}'})
    return out


# ---------------------------------------------------------------------------
# Screens (real screenshots with their elements; graph_screens.py)
# ---------------------------------------------------------------------------

SCREEN_APPS = (('ios', 'iOS'), ('android', 'Android'), ('web', 'Console'))


def _fields_read(g, node_id):
    """API fields a node reads: directly, or through the app model fields it reads (maps_to)."""
    fields = set()
    for e in g.out.get(node_id, []):
        if e['kind'] == 'reads':
            fields |= {e['to']} if e['to'].startswith('api:field:') else _api_fields_of(g, e['to'])
    return fields


def element_feeds(g, node_id):
    """What feeds one screen element: the API fields it reads (its own annotations, what it renders, else the View
    it sits in) and the graph nodes they come through."""
    if not node_id or node_id not in g.nodes:
        return {'fields': [], 'nodes': [], 'from_view': False, 'label': 'API fields'}
    fields, via = _fields_read(g, node_id), []
    for e in g.out.get(node_id, []):
        if e['kind'] in ('reads', 'renders'):
            via.append(e['to'])
        if e['kind'] == 'renders':
            fields |= _fields_read(g, e['to'])
        if e['kind'] == 'renders' and e['to'].startswith('api:section:'):
            # A section type: the layout field it comes in and what the app's renderers of that type read.
            app = node_id.split(':', 1)[0]
            for r in g.inc.get(e['to'], []):
                if r['kind'] == 'contains' and r['from'].startswith('api:field:'):
                    fields.add(r['from'])
                elif r['kind'] == 'renders' and r['from'].startswith(f'{app}:screen:'):
                    fields |= _fields_read(g, r['from'])
                    via.append(r['from'])
    if node_id.startswith('web:component:'):  # a console component: the columns and API fields it shows
        fields |= {e['to'] for e in g.out.get(node_id, []) if e['kind'] == 'reads' and e['to'].startswith('db:')}
    views = [e['from'] for e in g.inc.get(node_id, []) if e['kind'] == 'contains'
             and G.kind_of(e['from']).endswith(':screen')]
    from_view = False
    if not fields:
        for v in views:
            fields |= _fields_read(g, v)
        from_view = bool(fields)
    via += views
    nodes = [node_view(g, n) for n in dict.fromkeys(via) if n in g.nodes and not n.startswith('db:')]
    return {'fields': sorted(f.split(':', 2)[2] for f in fields), 'nodes': nodes[:12], 'from_view': from_view,
            'label': 'Columns' if node_id.startswith('web:') else 'API fields'}


def screens_tab(g, app, screen_id=''):
    """The Screens tab: one app's captured screens and, for the picked one, its elements with what feeds them."""
    shots = (g.data.get('screens') or {}).get(app) or {}
    screens = shots.get('screens') or []
    titles = {s['id']: s['title'] for s in screens}
    picked = next((s for s in screens if s['id'] == screen_id), screens[0] if screens else None)
    source = shots.get('source') or {}
    repo = {'web': 'web'}.get(app, app)
    sha = source.get('sha') or ''
    base = re.sub(r'/blob/develop/$', '', G.REPO_URLS.get(repo, G.REPO_URLS['web']))
    out = {'app': app, 'label': dict(SCREEN_APPS)[app], 'apps': [{'id': a, 'label': lab} for a, lab in SCREEN_APPS],
           'screens': [{'id': s['id'], 'title': s['title'], 'image': s['image'], 'count': len(s['elements']),
                        'width': s['width'], 'height': s['height']}
                       for s in screens],
           'not_captured': shots.get('not_captured') or [],
           'source': {**source, 'short': sha[:10], 'url': f'{base}/commit/{sha}' if len(sha) >= 7 else ''},
           'screen': None}
    if picked is None:
        return out
    elements = []
    for i, e in enumerate(picked['elements']):
        node = node_view(g, e['node']) if e.get('node') else None
        feeds = element_feeds(g, e.get('node'))
        target = e.get('target')
        elements.append({
            **e, 'n': i + 1, 'anchor': 'hs-' + re.sub(r'[^\w-]', '-', e['id']), 'node_view': node,
            'about': (node or {}).get('summary') or (node or {}).get('kind_label') or 'Not in the code (no node)',
            'feeds': feeds, 'target': target, 'target_title': titles.get(target) or target or '',
            'target_captured': target in titles,
            # The card opens below the box, or above it when the box sits low on the screen.
            'low': e['y'] + e['h'] > 62})
    out['screen'] = {**picked, 'elements': elements, 'node_view': node_view(g, picked['node'])}
    return out
