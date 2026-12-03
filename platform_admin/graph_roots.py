"""The 3D "tree roots" layout of the platform connection graph (docs/system/platform-graph.md → Roots), computed once
at build time (`build_graph` stores it in the graph file under `roots`) so the browser never runs a layout, and the
compact payload Platform → Architecture → Roots loads (`payload`). Standard library only; deterministic: the same graph
always gives the same picture.

The picture: the apps' screens are the canopy (up), the API is the trunk (the vertical axis), the server's views,
actions and jobs the main roots and the tables and columns the deep root tips (down); outside services stand to one
side, the docs to the other. Each node hangs from a parent (`PARENTS`: a column from its table, a table from the view
that writes most of it, an app model field from the API field it maps to…), its children fan out around the parent's
angle, and its band (`BANDS`) gives its height and distance from the trunk. `birth` (0-100) is when it grows in.
"""

import gzip
import hashlib
import json
import math
import threading
from collections import defaultdict

from platform_admin import graph as G

LAYOUT_VERSION = 1
SKIP = {'described_by', 'navigates'}  # not structure: docs hang apart, navigation is a tap

# kind → (height, height spread, distance from the trunk). Up is +y.
BANDS = {
    'api:endpoint': (25, 50, 6), 'api:field': (20, 90, 22), 'api:push': (60, 20, 26), 'api:section': (66, 22, 30),
    'api:block': (70, 18, 30),
    'ios:field': (125, 26, 80), 'android:field': (125, 26, 80),
    'ios:file': (165, 22, 130), 'android:file': (165, 22, 130),
    'ios:storage': (180, 16, 150), 'android:storage': (180, 16, 150),
    'ios:screen': (205, 34, 180), 'android:screen': (205, 34, 180),
    'ios:element': (262, 18, 235), 'android:element': (262, 18, 235),
    'ios:page': (290, 14, 205), 'android:page': (290, 14, 205),
    'web:view': (-90, 30, 95), 'job': (-110, 24, 105), 'sched:step': (-120, 24, 110),
    'web:component': (-140, 24, 140), 'agent:action': (-160, 24, 150), 'web:page': (-170, 26, 165),
    'mcp:tool': (-205, 22, 175),
    'db:table': (-250, 16, 215), 'db:column': (-310, 60, 250),
}
# The order nodes are placed in (a parent is always placed before its children), with each kind's parent kinds in
# order of preference. A kind may hang from its own kind (an Android domain field from its DTO field).
GROUPS = [
    [('ios:field', ['api:field', 'ios:field']), ('android:field', ['api:field', 'android:field'])],
    [('ios:file', ['api:endpoint', 'api:push']), ('android:file', ['api:endpoint', 'api:push'])],
    [('ios:screen', ['ios:field', 'api:field', 'api:section', 'api:block', 'ios:file', 'ios:screen']),
     ('android:screen', ['android:field', 'api:field', 'api:section', 'api:block', 'android:file', 'android:screen'])],
    [('ios:storage', ['ios:file']), ('android:storage', ['android:file'])],
    [('ios:element', ['ios:screen', 'ios:element']), ('android:element', ['android:screen', 'android:element'])],
    [('ios:page', ['ios:element', 'ios:screen']), ('android:page', ['android:element', 'android:screen'])],
    [('web:view', ['api:endpoint', 'api:field']), ('job', ['api:push', 'api:endpoint', 'web:view']),
     ('sched:step', ['job', 'web:view'])],
    [('agent:action', ['web:view']), ('web:page', ['web:view'])],
    [('web:component', ['web:page', 'web:view'])],
    [('mcp:tool', ['agent:action', 'web:view'])],
    [('db:table', ['web:view', 'job', 'sched:step', 'api:endpoint', 'mcp:tool'])],
    [('db:column', ['db:table'])],
]
CANOPY = {k for grp in GROUPS[:6] for k, _ in grp}
TRUNK_TOP = {'canopy': 70, 'roots': -20}  # where a strand without a parent leaves the trunk
EXT_CENTER, DOC_CENTER = (560, -40, 0), (-560, 60, 0)

# The Roots tab's filters: kind groups and the colour token each is drawn in (architecture.css → .roots-swatch).
FILTERS = [('server', 'Server', 'web'), ('api', 'API', 'api'), ('db', 'Database', 'data'), ('ios', 'iOS', 'ios'),
           ('android', 'Android', 'android'), ('docs', 'Docs', 'docs'), ('external', 'Outside services', 'external')]


def filter_of(kind):
    if kind.startswith('ios:'):
        return 'ios'
    if kind.startswith('android:'):
        return 'android'
    return {'api': 'api', 'data': 'db', 'docs': 'docs', 'external': 'external'}.get(G.KIND_LAYER.get(kind), 'server')


def _unit(text, salt=''):
    """A stable number in [0, 1) for a string."""
    return int(hashlib.blake2b((salt + text).encode(), digest_size=6).hexdigest(), 16) / float(1 << 48)


def _mean_angle(angles):
    if not angles:
        return None
    x = sum(math.cos(a) for a in angles)
    y = sum(math.sin(a) for a in angles)
    if abs(x) < 1e-9 and abs(y) < 1e-9:
        return angles[0]
    return math.atan2(y, x)


def _trunk_key(node):
    """API nodes sorted so one resource's fields sit together around the trunk."""
    name = G.name_of(node['id'])
    if node['kind'] == 'api:field':
        route, _, path = name.rpartition(':') if ':' in name else ('', '', name)
        return (0, route, path.split('.')[0].split('[')[0], path)
    if node['kind'] == 'api:endpoint':
        return (0, '', name.split('/')[4] if name.count('/') > 4 else name, '')
    return (1, node['kind'], name, '')


def layout(data):
    """{'v', 'xyz': [x, y, z, …] (ints, node order of data['nodes']), 'birth': [0-100], 'parent': [index or -1]}."""
    nodes = data.get('nodes') or []
    index = {n['id']: i for i, n in enumerate(nodes)}
    kind = [n['kind'] for n in nodes]
    nbrs = defaultdict(lambda: defaultdict(int))
    kind_of = [n['kind'] for n in nodes]
    table_of = {}
    for e in data.get('edges') or []:
        if e['kind'] == 'contains' and e['from'].startswith('db:table:') and e['to'] in index:
            table_of[index[e['to']]] = index.get(e['from'])
    for e in data.get('edges') or []:
        if e['kind'] in SKIP or e['from'] not in index or e['to'] not in index:
            continue
        a, b = index[e['from']], index[e['to']]
        nbrs[a][b] += 1
        nbrs[b][a] += 1
        # A table hangs from the code that touches its columns most (writes count more than reads).
        for col, other in ((a, b), (b, a)):
            if kind_of[col] == 'db:column' and kind_of[other] != 'db:table' and table_of.get(col) is not None:
                t = table_of[col]
                weight = 3 if e['kind'] == 'writes' else 1
                nbrs[t][other] += weight
                nbrs[other][t] += weight
    count = len(nodes)
    angle, radius, height = [None] * count, [0.0] * count, [0.0] * count
    parent, birth = [-1] * count, [100] * count
    depth = [0] * count

    # The trunk: API nodes evenly round the axis, one resource's fields together.
    trunk = sorted((i for i, k in enumerate(kind) if k.startswith('api:')), key=lambda i: _trunk_key(nodes[i]))
    for pos, i in enumerate(trunk):
        y, spread, r = BANDS[kind[i]]
        angle[i] = 2 * math.pi * pos / max(1, len(trunk))
        radius[i] = r + 6 * _unit(nodes[i]['id'], 'r')
        height[i] = y + spread * (pos / max(1, len(trunk)) - 0.5) + 8 * (_unit(nodes[i]['id'], 'y') - 0.5)
        birth[i] = int(4 * _unit(nodes[i]['id'], 'b'))

    def placed(i):
        return angle[i] is not None

    def pick_parent(i, prefs):
        options = nbrs.get(i, {})
        for want in prefs:
            cands = [j for j in options if kind[j] == want and placed(j) and j != i]
            if cands:
                return min(cands, key=lambda j: (-options[j], len(nbrs.get(j, ())), nodes[j]['id']))
        return -1

    def affinity(i):
        """The mean angle of the trunk nodes within two steps, else of any placed neighbour (a parentless node)."""
        near = [angle[j] for j in nbrs.get(i, {}) if kind[j].startswith('api:')]
        if not near:
            seen = set()
            for j in nbrs.get(i, {}):
                for t in nbrs.get(j, {}):
                    if kind[t].startswith('api:') and t not in seen:
                        seen.add(t)
                        near.append(angle[t])
        if not near:
            near = [angle[j] for j in nbrs.get(i, {}) if placed(j)]
        return _mean_angle(near)

    stage = 0
    for group in GROUPS:
        stage += 1
        members = [(i, prefs) for k, prefs in group for i in sorted(
            (i for i, kk in enumerate(kind) if kk == k), key=lambda i: nodes[i]['id'])]
        pending = list(members)
        # Same-kind parents need their own parent first: repeat until nothing more can be placed.
        while pending:
            progress, rest = False, []
            for i, prefs in pending:
                p = pick_parent(i, prefs)
                if p >= 0:
                    parent[i] = p
                    angle[i] = 0.0  # a placeholder: the fan-out below sets it
                    depth[i] = depth[p] + 1
                    progress = True
                else:
                    rest.append((i, prefs))
            if not progress:
                for i, _prefs in rest:
                    a = affinity(i)
                    angle[i] = a if a is not None else 2 * math.pi * _unit(nodes[i]['id'], 'a')
                    parent[i] = -1
                break
            pending = rest
        # Fan the children out round their parent's angle (wider for a parent with more children).
        children = defaultdict(list)
        for i, _prefs in members:
            if parent[i] >= 0:
                children[parent[i]].append(i)
        for p, kids in children.items():
            n = len(kids)
            spread = min(1.1, 0.05 * n + 0.08)
            for pos, i in enumerate(kids):
                offset = spread * ((pos + 0.5) / n - 0.5) if n > 1 else 0.0
                angle[i] = angle[p] + offset + 0.05 * (_unit(nodes[i]['id'], 'a') - 0.5)
        for i, _prefs in members:
            y, spread, r = BANDS[kind[i]]
            jitter = _unit(nodes[i]['id'], 'y') - 0.5
            radius[i] = r + 14 * min(depth[i], 3) + 34 * _unit(nodes[i]['id'], 'r')
            height[i] = y + spread * jitter
            birth[i] = min(95, int(8 + stage * 7 + 6 * _unit(nodes[i]['id'], 'b')))

    xyz = []
    side = defaultdict(list)
    for i in range(count):
        if angle[i] is None:
            side['ext' if kind[i] == 'ext' else 'doc'].append(i)
    out = [None] * count
    for i in range(count):
        if angle[i] is not None:
            out[i] = (radius[i] * math.cos(angle[i]), height[i], radius[i] * math.sin(angle[i]))
    # Outside services: a ring standing to one side; docs (and anything else): a ball on the other side.
    ext = side.get('ext', [])
    for pos, i in enumerate(ext):
        a = 2 * math.pi * pos / max(1, len(ext))
        cx, cy, cz = EXT_CENTER
        out[i] = (cx + 40 * math.sin(a * 2), cy + 120 * math.cos(a), cz + 120 * math.sin(a))
        birth[i] = 90
    docs = side.get('doc', [])
    golden = math.pi * (3 - math.sqrt(5))
    for pos, i in enumerate(docs):
        cx, cy, cz = DOC_CENTER
        y = 1 - 2 * (pos + 0.5) / max(1, len(docs))
        r = math.sqrt(max(0.0, 1 - y * y))
        out[i] = (cx + 110 * r * math.cos(golden * pos), cy + 110 * y, cz + 110 * r * math.sin(golden * pos))
        birth[i] = 92
    for x, y, z in out:
        xyz.extend((round(x), round(y), round(z)))
    return {'v': LAYOUT_VERSION, 'xyz': xyz, 'birth': birth, 'parent': parent}


def _ensure(g):
    roots = g.data.get('roots')
    if not roots or roots.get('v') != LAYOUT_VERSION or len(roots.get('birth') or ()) != len(g.data.get('nodes') or ()):
        roots = layout(g.data)  # a graph built before the layout existed: lay it out here (≈ 0.3 s, once)
    return roots


def payload(g):
    """The compact data the Roots tab draws: nodes as parallel arrays (index = position), edges as a flat
    [from, to, kind, …] list, the kind / filter / edge kind tables and where each element's screenshot box is."""
    nodes = g.data.get('nodes') or []
    roots = _ensure(g)
    kinds = sorted({n['kind'] for n in nodes})
    kind_index = {k: i for i, k in enumerate(kinds)}
    index = {n['id']: i for i, n in enumerate(nodes)}
    edge_kind = {k: i for i, k in enumerate(G.EDGE_KINDS)}
    repos = ['', 'web', 'ios', 'android']
    flat = []
    for e in g.data.get('edges') or []:
        a, b = index.get(e['from']), index.get(e['to'])
        if a is not None and b is not None:
            flat.extend((a, b, edge_kind[e['kind']]))
    shots = {}
    for app, export in (g.data.get('screens') or {}).items():
        for s in export.get('screens') or []:
            node = s.get('node')
            if node in index:
                shots[str(index[node])] = [app, s['id'], '']
            for el in s.get('elements') or []:
                if el.get('node') in index and str(index[el['node']]) not in shots:
                    shots[str(index[el['node']])] = [app, s['id'], el['id']]
    filters = {f: i for i, (f, _label, _token) in enumerate(FILTERS)}
    return {
        'v': LAYOUT_VERSION, 'generated': g.data.get('generated', ''),
        'repos': {k: (v or {}).get('sha', '') for k, v in g.repos.items()},
        'kinds': [{'id': k, 'label': G.KIND_LABELS.get(k, k), 'filter': filters[filter_of(k)],
                   'layer': G.KIND_LAYER.get(k, 'web')} for k in kinds],
        'filters': [{'id': f, 'label': label, 'tone': tone} for f, label, tone in FILTERS],
        'edge_kinds': list(G.EDGE_KINDS), 'flow': [G.FLOW[k] or '' for k in G.EDGE_KINDS],
        'control': sorted(edge_kind[k] for k in G.CONTROL),
        'repo_urls': G.REPO_URLS,
        'nodes': {
            'id': [n['id'] for n in nodes],
            'label': [n.get('label', '') for n in nodes],
            'kind': [kind_index[n['kind']] for n in nodes],
            'repo': [repos.index(n.get('repo', '')) if n.get('repo', '') in repos else 0 for n in nodes],
            'path': [n.get('path', '') for n in nodes],
            'line': [n.get('line') or 0 for n in nodes],
            'doc': [n.get('doc', '') for n in nodes],
            'doc_repo': [n.get('doc_repo', '') for n in nodes],
            'summary': [(n.get('summary') or '')[:160] for n in nodes],
            'xyz': roots['xyz'], 'birth': roots['birth'], 'parent': roots['parent'],
        },
        'edges': flat, 'shots': shots,
    }


_lock = threading.Lock()
_cache = {'graph': None, 'body': None, 'gz': None}


def payload_bytes(g):
    """(json bytes, gzipped bytes) of `payload(g)`, made once per loaded graph."""
    with _lock:
        if _cache['graph'] is not g:
            body = json.dumps(payload(g), separators=(',', ':'), ensure_ascii=False).encode()
            _cache.update(graph=g, body=body, gz=gzip.compress(body, 6))
        return _cache['body'], _cache['gz']
