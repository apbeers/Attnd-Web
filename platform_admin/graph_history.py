"""The platform graph across releases (docs/system/platform-graph.md → Releases): each deploy's graph stored by the
release phase (`store`, `manage.py store_graph`), the last `GraphSnapshot.KEEP` kept per server, and what changed
between two of them (`diff`): nodes and edges added and removed, with red flags for API fields or endpoints removed
or renamed and app screens that lost a field they read. `node_diff` is the MCP `trace` tool's diff mode.

A side is a stored snapshot (by id) or `current` (the graph this server runs, `graph.load()`). The default pair is
the current graph against the previous production release: the newest stored snapshot of another web commit that is
on main (the graph's `production_commits`, written by build_graph from `git rev-list origin/main`), else the previous
snapshot.
"""

import gzip
import json
import threading
from collections import OrderedDict, defaultdict
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from platform_admin import graph as G

APP_KINDS_READING = ('screen', 'page', 'element', 'file')
LIST_LIMIT = 400  # nodes / edges listed per kind on the page (the counts are always exact)


def site():
    return urlsplit(getattr(settings, 'SITE_URL', '') or '').hostname or 'local'


def compact(data):
    """What a snapshot keeps of a graph dict: nodes (id, kind, label, repo, path) and edges (from, to, kind)."""
    return {'generated': data.get('generated', ''), 'repos': data.get('repos') or {},
            'nodes': [[n['id'], n['kind'], n.get('label', ''), n.get('repo', ''), n.get('path', '')]
                      for n in data.get('nodes') or []],
            'edges': [[e['from'], e['to'], e['kind']] for e in data.get('edges') or []]}


def app_reads(data):
    """{app: sorted API field and endpoint ids its code reads or calls} (the deprecation link)."""
    g = data if isinstance(data, Side) else Side.from_graph(data)
    out = {}
    for app in ('ios', 'android'):
        if app not in g.repos:
            continue  # this build didn't scan the app: no answer either way
        found = set()
        for nid in g.nodes:
            if nid.startswith(app + ':'):
                found |= g.api_read_by(nid, direct_only=True)
        out[app] = sorted(found)
    return out


def store(data, now=None):
    """Store (or refresh) the snapshot of this graph dict for this server; purge to the last KEEP. Returns it."""
    from platform_admin.models import GraphSnapshot
    repos = data.get('repos') or {}
    web = (repos.get('web') or {}).get('sha', '') or 'unknown'
    versions = {app: (info or {}).get('version', '') for app, info in (data.get('apps') or {}).items()}
    blob = gzip.compress(json.dumps(compact(data), separators=(',', ':')).encode(), 6)
    with transaction.atomic():
        snap, _ = GraphSnapshot.objects.update_or_create(
            site=site(), web_sha=web[:40], ios_sha=((repos.get('ios') or {}).get('sha', '') or '')[:40],
            android_sha=((repos.get('android') or {}).get('sha', '') or '')[:40],
            defaults={'generated': (data.get('generated') or '')[:40], 'deployed_at': now or timezone.now(),
                      'production': web in set(data.get('production_commits') or ()),
                      'counts': data.get('counts') or {}, 'versions': versions, 'reads': app_reads(data),
                      'data': blob})
        purge()
    return snap


def purge(keep=None):
    from platform_admin.models import GraphSnapshot
    keep = keep or GraphSnapshot.KEEP
    old = list(GraphSnapshot.objects.filter(site=site()).order_by('-deployed_at', '-id')
               .values_list('id', flat=True)[keep:])
    return GraphSnapshot.objects.filter(id__in=old).delete()[0] if old else 0


# ---------------------------------------------------------------------------
# One side of a comparison
# ---------------------------------------------------------------------------

class Side:
    """A graph to compare: node ids → (kind, label, repo, path), edges as (from, to, kind) and indexes."""

    def __init__(self, nodes, edges, generated='', repos=None, label='', ref=''):
        self.nodes = nodes
        self.edges = edges
        self.generated, self.repos, self.label, self.ref = generated, repos or {}, label, ref
        self.out, self.inc = defaultdict(list), defaultdict(list)
        for e in edges:
            self.out[e[0]].append(e)
            self.inc[e[1]].append(e)

    @classmethod
    def from_compact(cls, c, label='', ref=''):
        nodes = {n[0]: {'kind': n[1], 'label': n[2], 'repo': n[3], 'path': n[4]} for n in c.get('nodes', [])}
        return cls(nodes, {tuple(e) for e in c.get('edges', [])}, c.get('generated', ''), c.get('repos'), label, ref)

    @classmethod
    def from_graph(cls, data, label='', ref=''):
        return cls.from_compact(compact(data), label, ref)

    def sha(self, repo='web'):
        return ((self.repos.get(repo) or {}).get('sha') or '')

    def api_read_by(self, node_id, direct_only=False):
        """API fields / endpoints a node reads or calls: directly, or through the app model fields it reads (maps_to,
        up to three steps: an Android domain field → its DTO field → the API field)."""
        found = set()
        frontier = []
        for a, b, k in self.out.get(node_id, []):
            if k in ('reads', 'calls', 'maps_to') and b.startswith('api:'):
                found.add(b)
            elif k in ('reads', 'maps_to') and not b.startswith(('api:', 'db:')):
                frontier.append(b)
        if direct_only:
            return found
        # what an element on it reads, the screen (or file, page) reads too: annotations sit on the elements
        for a, b, k in self.out.get(node_id, []):
            if k == 'contains' and b.split(':')[1:2] == ['element']:
                found |= self.api_read_by(b)
        for _ in range(3):
            nxt = []
            for f in frontier:
                for a, b, k in self.out.get(f, []):
                    if k == 'maps_to':
                        if b.startswith('api:'):
                            found.add(b)
                        else:
                            nxt.append(b)
            frontier = nxt
        return found


_lock = threading.Lock()
_snaps = OrderedDict()


def snapshot_side(snap):
    """A stored snapshot as a Side (unpacked once; the last few are kept in memory)."""
    with _lock:
        if snap.pk in _snaps:
            _snaps.move_to_end(snap.pk)
            return _snaps[snap.pk]
    side = Side.from_compact(json.loads(gzip.decompress(bytes(snap.data))), label=describe(snap), ref=str(snap.pk))
    with _lock:
        _snaps[snap.pk] = side
        while len(_snaps) > 4:
            _snaps.popitem(last=False)
    return side


def describe(snap):
    return (f"{'production' if snap.production else 'develop'} {snap.web_sha[:10]} · "
            f"{timezone.localtime(snap.deployed_at):%b %-d, %H:%M}")


def current_side():
    g = G.load()
    if g is None:
        return None
    sha = ((g.repos.get('web') or {}).get('sha') or '')
    return Side.from_graph(g.data, label=f'current {sha[:10]}' if sha else 'current', ref='current')


def snapshots():
    from platform_admin.models import GraphSnapshot
    return list(GraphSnapshot.objects.filter(site=site()).defer('data').order_by('-deployed_at', '-id'))


def default_from(current_sha, snaps, production_commits):
    """The previous production release for a graph at `current_sha`: the newest other snapshot on main, else the
    newest other snapshot."""
    others = [s for s in snaps if s.web_sha != current_sha]
    main = set(production_commits or ())
    for s in others:
        if s.production or s.web_sha in main:
            return s
    return others[0] if others else None


def resolve(ref_from='', ref_to=''):
    """(old Side, new Side, error) for the refs (a snapshot id or 'current'); defaults as above."""
    from platform_admin.models import GraphSnapshot

    def side(ref):
        if ref in ('', 'current'):
            return current_side()
        try:
            snap = GraphSnapshot.objects.get(pk=int(ref), site=site())
        except (ValueError, GraphSnapshot.DoesNotExist):  # Not logged: a stale or hand-typed id is reported back
            return None
        return snapshot_side(snap)
    new = side(ref_to)
    if new is None:
        return None, None, 'No graph to compare (none on this server, or that release is no longer kept).'
    if ref_from:
        old = side(ref_from)
        if old is None:
            return None, new, 'That release is no longer kept.'
        return old, new, ''
    g = G.load()
    snap = default_from(new.sha(), snapshots(), (g.data.get('production_commits') if g else None))
    if snap is None:
        return None, new, 'No earlier release stored yet: each deploy stores its graph (store_graph in the release phase).'
    return snapshot_side(snap), new, ''


# ---------------------------------------------------------------------------
# The diff
# ---------------------------------------------------------------------------

def _readers(side):
    """{app node id: API fields it reads} for the app screens, pages, elements and files."""
    out = {}
    for nid, n in side.nodes.items():
        parts = n['kind'].split(':')
        if parts[0] in ('ios', 'android') and parts[-1] in APP_KINDS_READING:
            fields = {f for f in side.api_read_by(nid) if f.startswith('api:field:')}
            if fields:
                out[nid] = fields
    return out


def _columns(side, field):
    return {b for a, b, k in side.out.get(field, []) if k == 'maps_to' and b.startswith('db:')}


def diff(old, new):
    """Nodes and edges added and removed from `old` to `new`, by kind, and the red flags."""
    added_n = sorted(set(new.nodes) - set(old.nodes))
    removed_n = sorted(set(old.nodes) - set(new.nodes))
    added_e = sorted(new.edges - old.edges)
    removed_e = sorted(old.edges - new.edges)
    flags = []
    added_fields = [f for f in added_n if f.startswith('api:field:')]
    for f in removed_n:
        kind = old.nodes[f]['kind']
        if kind not in ('api:field', 'api:endpoint', 'api:push'):
            continue
        cols = _columns(old, f) if kind == 'api:field' else set()
        renamed = [a for a in added_fields if cols and _columns(new, a) == cols]
        flags.append({'kind': 'renamed' if renamed else 'removed', 'kind_label': 'renamed' if renamed else 'removed',
                      'node': f, 'label': old.nodes[f]['label'],
                      'node_kind': kind, 'to': renamed[0] if renamed else '',
                      'text': (f"API {G.KIND_LABELS.get(kind, kind).split(' ', 1)[-1]} {old.nodes[f]['label']} "
                               + (f"renamed to {G.name_of(renamed[0])} (same columns)" if renamed else 'removed'))})
    old_readers, new_readers = _readers(old), _readers(new)
    for nid, fields in sorted(old_readers.items()):
        if nid not in new.nodes:
            continue
        lost = sorted(fields - new_readers.get(nid, set()))
        if lost:
            flags.append({'kind': 'lost_field', 'kind_label': 'lost a field', 'node': nid, 'label': new.nodes[nid]['label'],
                          'node_kind': new.nodes[nid]['kind'], 'fields': lost,
                          'text': f"{new.nodes[nid]['label']} no longer reads " + ', '.join(G.name_of(x) for x in lost)})

    def by_kind(ids, side):
        groups = defaultdict(list)
        for i in ids:
            groups[side.nodes[i]['kind']].append(i)
        return [{'kind': k, 'label': G.KIND_LABELS.get(k, k), 'count': len(v), 'ids': v[:LIST_LIMIT]}
                for k, v in sorted(groups.items())]

    def edges_by_kind(edges):
        groups = defaultdict(list)
        for e in edges:
            groups[e[2]].append(e)
        return [{'kind': k, 'count': len(v), 'edges': [list(e) for e in v[:LIST_LIMIT]]} for k, v in sorted(groups.items())]

    return {
        'from': {'label': old.label, 'ref': old.ref, 'generated': old.generated,
                 'repos': {k: (v or {}).get('sha', '') for k, v in old.repos.items()}},
        'to': {'label': new.label, 'ref': new.ref, 'generated': new.generated,
               'repos': {k: (v or {}).get('sha', '') for k, v in new.repos.items()}},
        'counts': {'nodes_added': len(added_n), 'nodes_removed': len(removed_n), 'edges_added': len(added_e),
                   'edges_removed': len(removed_e), 'flags': len(flags)},
        'nodes_added': by_kind(added_n, new), 'nodes_removed': by_kind(removed_n, old),
        'edges_added': edges_by_kind(added_e), 'edges_removed': edges_by_kind(removed_e),
        'flags': flags,
        '_sets': {'added_nodes': added_n, 'removed_nodes': removed_n, 'added_edges': added_e,
                  'removed_edges': removed_e},
    }


def overlay(old, new, d):
    """The 3D view's diff overlay against the current graph: ids added, removed nodes with a surviving neighbour to
    stand next to, edges added / removed (removed ones only between nodes that still exist or stand in), flagged ids."""
    sets = d['_sets']
    removed = []
    for nid in sets['removed_nodes']:
        near = ''
        for a, b, _k in list(old.out.get(nid, [])) + list(old.inc.get(nid, [])):
            other = b if a == nid else a
            if other in new.nodes:
                near = other
                break
        removed.append({'id': nid, 'kind': old.nodes[nid]['kind'], 'label': old.nodes[nid]['label'], 'near': near})
    flagged = sorted({f['node'] for f in d['flags']})
    return {'from': d['from'], 'to': d['to'], 'counts': d['counts'], 'added': sets['added_nodes'], 'removed': removed,
            'edges_added': [list(e) for e in sets['added_edges']],
            'edges_removed': [list(e) for e in sets['removed_edges']], 'flagged': flagged,
            'flags': d['flags']}


def node_diff(node_id, ref_from='', ref_to=''):
    """The MCP trace tool's diff mode: what changed for one node between two deploys."""
    old, new, error = resolve(ref_from, ref_to)
    if error:
        return {'error': error}
    in_old, in_new = node_id in old.nodes, node_id in new.nodes
    if not in_old and not in_new:
        return {'error': f'{node_id} is in neither graph.', 'from': old.label, 'to': new.label}

    def touching(side):
        return set(side.out.get(node_id, [])) | set(side.inc.get(node_id, []))
    added = sorted(touching(new) - touching(old))
    removed = sorted(touching(old) - touching(new))
    d = diff(old, new)
    flags = [f for f in d['flags'] if f['node'] == node_id or node_id in (f.get('fields') or [])
             or f.get('to') == node_id]
    status = 'unchanged' if in_old and in_new and not added and not removed else \
        'added' if not in_old else 'removed' if not in_new else 'changed'
    return {'node': node_id, 'status': status, 'from': d['from'], 'to': d['to'],
            'edges_added': [{'from': a, 'to': b, 'kind': k} for a, b, k in added],
            'edges_removed': [{'from': a, 'to': b, 'kind': k} for a, b, k in removed],
            'flags': flags,
            'reads': ({'before': sorted(old.api_read_by(node_id)) if in_old else [],
                       'after': sorted(new.api_read_by(node_id)) if in_new else []}
                      if node_id.startswith(('ios:', 'android:')) else None)}
