"""The platform connection graph (docs/system/platform-graph.md): one graph of the server, the API and both apps,
generated in CI by `manage.py build_graph` (traced on the DEMO fixture + the apps scanned) and shipped with the deploy as
`platform-graph.json`. This module is the graph itself (nodes, typed edges, validation) and what the Platform pages and
the MCP `trace` tool read from it (`load`, `trace`, `search`). Standard library only, so the builder, the views and the
tests share it.

Node ids are stable strings `<kind>:<name>` (`api:field:locations[].name`, `db:column:events_location.name`,
`web:view:console:location_edit`, `ios:screen:PlaceDetailView`…); `kind_of(id)` gives the kind.
"""

import json
import os
import re
import threading
from collections import defaultdict, deque
from pathlib import Path

SCHEMA_VERSION = 1
FILE_NAME = 'platform-graph.json'

EDGE_KINDS = ('renders', 'calls', 'reads', 'writes', 'triggers', 'pushes_to', 'maps_to', 'described_by', 'contains',
              'navigates')
# Which way data flows along an edge: 'fwd' = from → to, 'rev' = to → from, None = not followed by a trace (docs, and
# navigation between app screens: a tap, not data).
FLOW = {'writes': 'fwd', 'calls': 'fwd', 'triggers': 'fwd', 'pushes_to': 'fwd', 'contains': 'fwd',
        'reads': 'rev', 'maps_to': 'rev', 'renders': 'rev', 'described_by': None, 'navigates': None}

# Past a node that writes (upstream) or reads (downstream) the traced data, a trace follows only who runs that node,
# not everything else it reads or writes (a console view reads dozens of columns that say nothing about this field).
CONTROL = {'calls', 'triggers', 'renders', 'pushes_to'}

# Kinds whose id has a two-part prefix (`web:view:…`); the others are one part (`job:ingest`, `ext:stripe`, `doc:…`).
TWO_PART = {'web', 'api', 'db', 'agent', 'mcp', 'ios', 'android', 'sched'}
KIND_LABELS = {
    'ios:screen': 'iOS screen', 'ios:file': 'iOS file', 'ios:field': 'iOS model field', 'ios:storage': 'iOS stored key',
    'android:screen': 'Android screen', 'android:file': 'Android file', 'android:field': 'Android model field',
    'android:storage': 'Android stored key',
    'ios:page': 'iOS screen (captured)', 'ios:element': 'iOS screen element',
    'android:page': 'Android screen (captured)', 'android:element': 'Android screen element',
    'api:endpoint': 'API endpoint', 'api:field': 'API field', 'api:push': 'Push type',
    'api:section': 'Screen section type', 'api:block': 'Assistant block type',
    'web:page': 'Console page', 'web:view': 'View', 'web:component': 'Component', 'agent:action': 'Ask Attnd action',
    'mcp:tool': 'MCP tool', 'job': 'Background job', 'sched:step': 'Scheduler step',
    'db:table': 'Table', 'db:column': 'Column', 'ext': 'Outside service', 'doc': 'Doc',
}
# Left-to-right order of the layers the diagrams draw.
LAYERS = ['app', 'api', 'web', 'data', 'external', 'docs']
KIND_LAYER = {
    'ios:screen': 'app', 'ios:file': 'app', 'ios:field': 'app', 'ios:storage': 'app',
    'android:screen': 'app', 'android:file': 'app', 'android:field': 'app', 'android:storage': 'app',
    'ios:page': 'app', 'ios:element': 'app', 'android:page': 'app', 'android:element': 'app',
    'api:endpoint': 'api', 'api:field': 'api', 'api:push': 'api', 'api:section': 'api', 'api:block': 'api',
    'web:page': 'web', 'web:view': 'web', 'web:component': 'web', 'agent:action': 'web', 'mcp:tool': 'web',
    'job': 'web', 'sched:step': 'web',
    'db:table': 'data', 'db:column': 'data', 'ext': 'external', 'doc': 'docs',
}
REPO_URLS = {'web': 'https://github.com/apbeers/Attnd-Web/blob/develop/',
             'ios': 'https://github.com/apbeers/Attnd-iOS/blob/develop/',
             'android': 'https://github.com/apbeers/Attnd-Android/blob/develop/'}


def kind_of(node_id):
    parts = node_id.split(':')
    if parts[0] in TWO_PART and len(parts) > 2:
        return f'{parts[0]}:{parts[1]}'
    return parts[0]


def name_of(node_id):
    kind = kind_of(node_id)
    return node_id[len(kind) + 1:]


class Graph:
    """Nodes by id and typed edges; `node()` upserts (later attributes fill in, never blank out)."""

    def __init__(self):
        self.nodes = {}
        self.edges = {}

    def node(self, node_id, label=None, **attrs):
        n = self.nodes.get(node_id)
        if n is None:
            kind = kind_of(node_id)
            n = self.nodes[node_id] = {'id': node_id, 'kind': kind, 'label': label or name_of(node_id),
                                       'layer': KIND_LAYER.get(kind, 'web')}
        elif label:
            n['label'] = label
        for key, value in attrs.items():
            if value not in (None, '', [], {}):
                n[key] = value
        return n

    def edge(self, a, b, kind, **attrs):
        if kind not in EDGE_KINDS:
            raise ValueError(f'unknown edge kind {kind}')
        if a == b:
            return None
        key = (a, b, kind)
        e = self.edges.get(key)
        if e is None:
            e = self.edges[key] = {'from': a, 'to': b, 'kind': kind}
        for k, v in attrs.items():
            if v not in (None, '', [], {}):
                e[k] = v
        return e

    def has(self, node_id):
        return node_id in self.nodes

    def problems(self):
        """Dangling edges and unknown kinds (the builder refuses to write a graph with any)."""
        out = []
        for (a, b, kind) in self.edges:
            for end in (a, b):
                if end not in self.nodes:
                    out.append(f'{kind} edge {a} → {b}: no node {end}')
        for n in self.nodes.values():
            if n['kind'] not in KIND_LAYER:
                out.append(f'{n["id"]}: unknown kind {n["kind"]}')
        return out

    def counts(self):
        nodes, edges = defaultdict(int), defaultdict(int)
        for n in self.nodes.values():
            nodes[n['kind']] += 1
        for e in self.edges.values():
            edges[e['kind']] += 1
        return {'nodes': dict(sorted(nodes.items())), 'edges': dict(sorted(edges.items())),
                'total_nodes': len(self.nodes), 'total_edges': len(self.edges)}

    def prune_dangling(self):
        """Drop edges whose ends are missing; returns them (as problems for the summary)."""
        dropped = [k for k in self.edges if k[0] not in self.nodes or k[1] not in self.nodes]
        for k in dropped:
            del self.edges[k]
        return dropped

    def to_dict(self, meta=None):
        return {'schema': SCHEMA_VERSION, **(meta or {}), 'counts': self.counts(),
                'nodes': sorted(self.nodes.values(), key=lambda n: n['id']),
                'edges': sorted(self.edges.values(), key=lambda e: (e['from'], e['to'], e['kind']))}


def summary_lines(data):
    """A short text summary of a graph dict (the builder prints it; CI shows it in the step log)."""
    counts = data.get('counts') or {}
    lines = [f"platform graph schema {data.get('schema')}: {counts.get('total_nodes', 0)} nodes, "
             f"{counts.get('total_edges', 0)} edges"]
    for title, key in (('nodes', 'nodes'), ('edges', 'edges')):
        lines.append(f'  {title}: ' + ', '.join(f'{k} {v}' for k, v in (counts.get(key) or {}).items()))
    for repo, info in (data.get('repos') or {}).items():
        lines.append(f"  {repo}: {info.get('sha', '')[:12] or 'not scanned'}")
    cov = data.get('coverage') or {}
    for key, items in cov.items():
        if isinstance(items, list):
            lines.append(f'  coverage {key}: {len(items)}')
    return lines


# ---------------------------------------------------------------------------
# Reading the shipped file (the Platform pages, the MCP tool)
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_cache = {'key': None, 'graph': None}


def path():
    from django.conf import settings
    return Path(getattr(settings, 'PLATFORM_GRAPH_FILE', '') or Path(settings.BASE_DIR) / FILE_NAME)


class Loaded:
    """A graph dict with indexes: by id, out / in edges, nodes by kind."""

    def __init__(self, data):
        self.data = data
        self.nodes = {n['id']: n for n in data.get('nodes', [])}
        self.out, self.inc = defaultdict(list), defaultdict(list)
        for e in data.get('edges', []):
            self.out[e['from']].append(e)
            self.inc[e['to']].append(e)
        self.by_kind = defaultdict(list)
        for n in self.nodes.values():
            self.by_kind[n['kind']].append(n)

    @property
    def repos(self):
        return self.data.get('repos') or {}

    def get(self, node_id):
        return self.nodes.get(node_id)


def load(file=None):
    """The shipped graph (cached in memory until the file changes), or None when there is none."""
    file = Path(file) if file else path()
    try:
        stat = file.stat()
    except OSError:  # Not logged: no graph shipped (a local checkout before build_graph); the pages say so
        return None
    key = (str(file), stat.st_mtime_ns, stat.st_size)
    with _lock:
        if _cache['key'] != key:
            with file.open(encoding='utf-8') as fh:
                _cache['graph'] = Loaded(json.load(fh))
            _cache['key'] = key
        return _cache['graph']


def link(node):
    """The node's code on GitHub (develop), or ''."""
    base = REPO_URLS.get(node.get('repo') or '')
    p = node.get('path')
    if not base or not p:
        return ''
    return base + p + (f"#L{node['line']}" if node.get('line') else '')


def doc_link(node):
    doc = node.get('doc')
    if not doc:
        return ''
    return REPO_URLS.get(node.get('doc_repo') or 'web', REPO_URLS['web']) + doc


# ---------------------------------------------------------------------------
# Search and trace
# ---------------------------------------------------------------------------

def search(g, query, limit=20, kinds=None):
    """Nodes whose id or label contains every word of the query, exact id first, shorter ids first."""
    q = (query or '').strip().lower()
    if not q or g is None:
        return []
    if q in g.nodes:
        return [g.nodes[q]]
    words = q.split()
    hits = []
    for n in g.nodes.values():
        if kinds and n['kind'] not in kinds:
            continue
        text = (n['id'] + ' ' + n.get('label', '')).lower()
        if all(w in text for w in words):
            exact = n['id'].lower().endswith(':' + q) or n.get('label', '').lower() == q
            hits.append((not exact, len(n['id']), n['id'], n))
    hits.sort(key=lambda h: h[:3])
    return [h[3] for h in hits[:limit]]


def _steps(g, node_id, direction, kinds):
    """(neighbour, edge) one step upstream or downstream along the data flow."""
    for e in g.out.get(node_id, []):
        flow = FLOW.get(e['kind'])
        if flow is None or (kinds and e['kind'] not in kinds):
            continue
        if (flow == 'fwd') == (direction == 'down'):
            yield e['to'], e
    for e in g.inc.get(node_id, []):
        flow = FLOW.get(e['kind'])
        if flow is None or (kinds and e['kind'] not in kinds):
            continue
        if (flow == 'rev') == (direction == 'down'):
            yield e['from'], e


def trace(g, node_id, depth=3, kinds=None, per_level=40):
    """The node's upstream (where its data comes from) and downstream (where it goes) as levels of node ids, with the
    edges between them. Each level keeps at most `per_level` nodes (the rest are counted in `more`)."""
    depth = max(1, min(int(depth or 3), 6))
    kinds = set(kinds or ()) or None
    out = {'node': node_id, 'depth': depth, 'up': [], 'down': [], 'more': {}, 'edges': []}
    walked = {}
    for direction in ('up', 'down'):
        control = set()
        seen = {node_id}
        frontier = [node_id]
        for level in range(1, depth + 1):
            found = set()
            for nid in frontier:
                for other, e in _steps(g, nid, direction, kinds):
                    if other not in g.nodes:
                        continue
                    if nid in control and e['kind'] not in CONTROL:
                        continue  # past a writer (upstream) or a reader (downstream): only who runs it
                    walked[(e['from'], e['to'], e['kind'])] = e
                    if other not in seen:
                        found.add(other)
                        if e['kind'] in ('writes', 'reads') or nid in control:
                            control.add(other)
            if not found:
                break
            ids = sorted(found, key=lambda i: (LAYERS.index(KIND_LAYER.get(g.nodes[i]['kind'], 'web')),
                                               g.nodes[i]['kind'], i))
            kept, extra = ids[:per_level], ids[per_level:]
            if extra:
                out['more'][f'{direction}{level}'] = len(extra)
            out[direction].append(kept)
            seen.update(ids)
            frontier = kept
    kept_ids = {node_id} | {i for lv in out['up'] + out['down'] for i in lv}
    out['edges'] = [e for e in walked.values() if e['from'] in kept_ids and e['to'] in kept_ids]
    return out


SCREENS_URL = '/console/platform/architecture/screens/'


def screen_boxes(g):
    """{node id: [{app, screen, title, element, box, url}]}: where an app or console node is boxed on a captured
    screenshot (the screens export, docs/system/platform-graph.md → Screens). Made once per loaded graph."""
    cached = getattr(g, '_screen_boxes', None)
    if cached is not None:
        return cached
    out = defaultdict(list)
    for app, export in (g.data.get('screens') or {}).items():
        for s in export.get('screens') or []:
            base = f"{SCREENS_URL}?app={app}&screen={s['id']}"
            if s.get('node'):
                out[s['node']].append({'app': app, 'screen': s['id'], 'title': s.get('title', ''), 'element': '',
                                       'box': None, 'url': base})
            for el in s.get('elements') or []:
                if el.get('node'):
                    anchor = 'hs-' + re.sub(r'[^\w-]', '-', el['id'])
                    out[el['node']].append({'app': app, 'screen': s['id'], 'title': s.get('title', ''),
                                            'element': el['id'],
                                            'box': {k: el.get(k) for k in ('x', 'y', 'w', 'h')},
                                            'url': f'{base}#{anchor}'})
    g._screen_boxes = dict(out)
    return g._screen_boxes


def trace_paths(g, node_id, depth=3, kinds=None):
    """The MCP tool's answer: the node, then its upstream and downstream levels as data (ids, kinds, labels, links)
    and the typed edges; nodes boxed on a captured screenshot carry `screen` (app, screen, element, box in percent,
    the Screens page URL), and `screens` lists them all."""
    t = trace(g, node_id, depth, kinds)
    boxes = screen_boxes(g)
    shown = {}

    def brief(i):
        n = g.nodes[i]
        out = {'id': i, 'kind': n['kind'], 'label': n.get('label', ''), 'code': link(n), 'doc': n.get('doc', '')}
        if boxes.get(i):
            out['screen'] = boxes[i][0]
            shown[i] = boxes[i]
        return out
    answer = {'node': brief(node_id), 'upstream': [[brief(i) for i in lv] for lv in t['up']],
              'downstream': [[brief(i) for i in lv] for lv in t['down']], 'more': t['more'],
              'edges': [{'from': e['from'], 'to': e['to'], 'kind': e['kind'],
                         **({'via': e['via']} if e.get('via') else {})} for e in t['edges']],
              'graph': {'generated': g.data.get('generated', ''),
                        'repos': {k: v.get('sha', '') for k, v in g.repos.items()}}}
    answer['screens'] = [{'node': i, **b} for i, items in shown.items() for b in items][:40]
    return answer


def tool(args):
    """MCP `trace(node or search, depth?, kinds?, mode?, from?, to?)`: the paths of a node, or the nodes a search
    finds; `mode: diff` = what changed for the node (or, without one, in the whole graph) between two deploys
    (graph_history)."""
    g = load()
    if g is None:
        return {'error': 'No platform graph on this server yet (CI builds it with each deploy).'}
    query = str(args.get('node') or args.get('search') or '').strip()[:300]
    if args.get('mode') == 'diff':
        return _diff_tool(g, query, str(args.get('from') or ''), str(args.get('to') or ''))
    if not query:
        return {'error': 'Give node (an id such as api:field:locations[].hours) or search (words).',
                'kinds': sorted(g.by_kind), 'example_ids': [n['id'] for n in search(g, 'locations hours', 5)]}
    kinds = [k for k in (args.get('kinds') or []) if k in EDGE_KINDS] if isinstance(args.get('kinds'), list) else None
    depth = args.get('depth') if isinstance(args.get('depth'), int) else 3
    if query in g.nodes:
        return trace_paths(g, query, depth, kinds)
    hits = search(g, query, 20)
    if len(hits) == 1:
        return trace_paths(g, hits[0]['id'], depth, kinds)
    return {'matches': [{'id': n['id'], 'kind': n['kind'], 'label': n.get('label', '')} for n in hits],
            'hint': 'Call again with node set to one of these ids.' if hits else 'Nothing matches; try other words.'}


def _diff_tool(g, query, ref_from, ref_to):
    from platform_admin import graph_history as H
    releases = [{'id': s.pk, 'label': H.describe(s)} for s in H.snapshots()[:15]]
    if query and query not in g.nodes:
        hits = search(g, query, 20)
        if len(hits) == 1:
            query = hits[0]['id']
        elif ':' not in query:
            return {'matches': [{'id': n['id'], 'kind': n['kind'], 'label': n.get('label', '')} for n in hits],
                    'hint': 'Call again with node set to one of these ids (mode diff).'}
    if query:
        return {**H.node_diff(query, ref_from, ref_to), 'releases': releases}
    old, new, error = H.resolve(ref_from, ref_to)
    if error:
        return {'error': error, 'releases': releases}
    d = H.diff(old, new)
    d.pop('_sets')
    for group in d['nodes_added'] + d['nodes_removed']:
        group['ids'] = group['ids'][:25]
    for group in d['edges_added'] + d['edges_removed']:
        group['edges'] = group['edges'][:25]
    return {**d, 'releases': releases}


SAFE_ID = re.compile(r'^[\w:./\[\]{}<>@#\- ]{1,300}$')
