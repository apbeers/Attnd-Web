"""Platform → Architecture → Trace, iOS and Android (superusers, like the Architecture tab): the platform connection
graph CI builds and ships with the deploy (platform_admin/graph.py, docs/system/platform-graph.md)."""

from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render

from agent.registry import agent_action
from attnd.permissions import requires
from platform_admin import graph as G
from platform_admin import graph_draw as D
from platform_admin import graph_screens


def _base(g, tab):
    return {'tab': tab, 'graph': g, 'commits': D.commits(g) if g else [],
            'generated': (g.data.get('generated', '') if g else ''), 'counts': (g.data.get('counts') if g else None)}


@agent_action('platform_graph_trace', 'The platform connection graph (superusers).',
              help='Pick or search any node (an app screen, an API field, a console page, a view, a table column, a '
                   'job, an outside service…) and see where its data comes from and where it goes, with typed edges '
                   'and links to the code and docs. ?node=<id> or ?q=<words>, &depth=1-6, &kinds=reads,writes…',
              kind='read')
@requires('platform_admin.view_architecture')
def trace(request):
    g = G.load()
    ctx = _base(g, 'trace')
    if g is None:
        return render(request, 'platform_admin/graph_trace.html', ctx)
    query = (request.GET.get('node') or request.GET.get('q') or '').strip()[:300]
    try:
        depth = max(1, min(int(request.GET.get('depth') or 2), 6))
    except ValueError:  # Not logged: a hand-typed depth falls back to the default
        depth = 2
    kinds = [k for k in request.GET.getlist('kinds') if k in G.EDGE_KINDS] or \
        [k for k in (request.GET.get('kinds') or '').split(',') if k in G.EDGE_KINDS]
    node_id, matches = None, []
    if query in g.nodes:
        node_id = query
    elif query:
        matches = G.search(g, query, 40)
        if len(matches) == 1:
            node_id, matches = matches[0]['id'], []
    ctx.update(query=query, depth=depth, kinds=kinds, depths=range(1, 7),
               edge_kinds=[k for k in G.EDGE_KINDS if G.FLOW[k]], examples=[D.node_view(g, i) for i in D.EXAMPLES
                                                                           if i in g.nodes],
               matches=[D.node_view(g, n['id']) for n in matches])
    if node_id:
        t = G.trace(g, node_id, depth, kinds, per_level=30)
        ctx.update(node=D.node_view(g, node_id), diagram=D.trace_diagram(g, t), more=t['more'],
                   rows=[{**D.node_view(g, i), 'side': side, 'level': lv + 1}
                         for side, levels in (('upstream', t['up']), ('downstream', t['down']))
                         for lv, ids in enumerate(levels) for i in ids],
                   edge_summary_text=[f"{s['kind']}: {s['incoming']} in · {s['outgoing']} out"
                                      for s in D.edge_summary(g, node_id)],
                   docs=[D.node_view(g, e['to']) for e in g.out.get(node_id, []) if e['kind'] == 'described_by'],
                   screens=G.screen_boxes(g).get(node_id, []))
        if g.nodes[node_id]['kind'] in ('api:field', 'api:endpoint', 'api:push') and _can_see_usage(request.user):
            from platform_admin import graph_usage
            ctx['usage'] = graph_usage.usage(g, node_id)
    return render(request, 'platform_admin/graph_trace.html', ctx)


def _app(request, repo):
    g = G.load()
    ctx = _base(g, repo)
    if g is not None:
        ctx['app'] = D.app_tab(g, repo)
    return render(request, 'platform_admin/graph_app.html', ctx)


@agent_action('platform_graph_ios', 'The iOS app in the platform connection graph (superusers).',
              help='Layers and their references, the architecture rules, screens and the API fields they read, the '
                   'section and block matrix, data flow (app → API → tables), stored keys, frameworks and files by '
                   'layer.',
              kind='read')
@requires('platform_admin.view_architecture')
def ios(request):
    return _app(request, 'ios')


@agent_action('platform_graph_android', 'The Android app in the platform connection graph (superusers).',
              help='Packages and their imports, the architecture rules, screens and the API fields they read, the '
                   'section and block matrix, data flow (app → API → tables), stored keys, libraries and files by '
                   'package.',
              kind='read')
@requires('platform_admin.view_architecture')
def android(request):
    return _app(request, 'android')


@requires('platform_admin.view_architecture')
def trace_json(request):
    """One node's paths as JSON (the slice the diagrams and later the 3D explorer load; the MCP `trace` tool returns
    the same)."""
    g = G.load()
    if g is None:
        raise Http404('No platform graph on this server')
    args = {'node': request.GET.get('node', ''), 'search': request.GET.get('q', '')}
    try:
        args['depth'] = int(request.GET.get('depth') or 3)
    except ValueError:  # Not logged: a hand-typed depth falls back to the default
        args['depth'] = 3
    kinds = [k for k in (request.GET.get('kinds') or '').split(',') if k]
    if kinds:
        args['kinds'] = kinds
    return JsonResponse(G.tool(args))


@agent_action('platform_graph_screens', "Real screenshots of the apps' main screens and of console pages in the "
              'platform connection graph (superusers).',
              help='Each element boxed, with what it is, the API fields and graph nodes that feed it, the screen it '
                   "opens and a link to its trace. ?app=ios|android|web&screen=<id>; the capture's app commit is "
                   'shown.',
              kind='read')
@requires('platform_admin.view_architecture')
def screens(request):
    g = G.load()
    ctx = _base(g, 'screens')
    app = request.GET.get('app') or 'ios'
    if app not in graph_screens.APPS:
        app = 'ios'
    if g is not None:
        ctx['shots'] = D.screens_tab(g, app, (request.GET.get('screen') or '')[:60])
    ctx['app_id'] = app
    return render(request, 'platform_admin/graph_screens.html', ctx)


@requires('platform_admin.view_architecture')
def screen_image(request, app, screen):
    """One captured screenshot (WebP, written by build_graph next to the graph)."""
    if app not in graph_screens.APPS or not graph_screens.SCREEN_ID.match(screen):
        raise Http404('No such screen')
    file = graph_screens.path() / app / f'{screen}.webp'
    if not file.is_file():
        raise Http404('No screenshot of this screen on this server')
    response = FileResponse(file.open('rb'), content_type='image/webp')
    response['Cache-Control'] = 'private, max-age=3600'
    return response


@requires('platform_admin.view_architecture')
def elements_json(request):
    """The screens export as JSON: per app its capture commit and, per screen, the elements with their box in percent
    of the image, graph node and the screen they navigate to (docs/system/platform-graph.md → Screens)."""
    g = G.load()
    if g is None:
        raise Http404('No platform graph on this server')
    return JsonResponse({'generated': g.data.get('generated', ''), 'screens': g.data.get('screens') or {}})


# ---------------------------------------------------------------------------
# Phase 3 and 4: the 3D roots, the changes between releases, the deprecation link
# ---------------------------------------------------------------------------

def _can_see_usage(user):
    return user.has_perm('events.view_all_usage')


@agent_action('platform_graph_roots', 'The platform connection graph in 3D as a root system (superusers).',
              help="The apps' screens are the canopy, the API the trunk, the server views, actions and jobs the main "
                   'roots, the tables and columns the deep root tips, outside services and docs to the sides. Search '
                   'flies to a node; picking one lights its upstream and downstream paths and shows its code, doc, '
                   'trace and screenshot; filters by kind and edge kind; a toggle highlights what changed since the '
                   'previous production release. #node=<id> links to a node.',
              kind='read')
@requires('platform_admin.view_architecture')
def roots(request):
    from platform_admin import graph_roots
    g = G.load()
    ctx = _base(g, 'roots')
    ctx['filters'] = graph_roots.FILTERS
    ctx['edge_kinds'] = list(G.EDGE_KINDS)
    ctx['examples'] = [D.node_view(g, i) for i in D.EXAMPLES if g is not None and i in g.nodes]
    return render(request, 'platform_admin/graph_roots.html', ctx)


@requires('platform_admin.view_architecture')
def roots_json(request):
    """The Roots tab's data: every node with its precomputed 3D position, the edges as index triples (gzipped once
    per loaded graph; graph_roots.payload)."""
    from django.http import HttpResponse
    from django.utils.cache import patch_vary_headers

    from platform_admin import graph_roots
    g = G.load()
    if g is None:
        raise Http404('No platform graph on this server')
    body, gz = graph_roots.payload_bytes(g)
    if 'gzip' in request.headers.get('Accept-Encoding', ''):
        response = HttpResponse(gz, content_type='application/json')
        response['Content-Encoding'] = 'gzip'
    else:
        response = HttpResponse(body, content_type='application/json')
    patch_vary_headers(response, ('Accept-Encoding',))
    response['Cache-Control'] = 'private, max-age=300'
    return response


def _snapshot_choices():
    from platform_admin import graph_history as H
    return [{'id': str(s.pk), 'label': H.describe(s), 'production': s.production} for s in H.snapshots()]


@agent_action('platform_graph_changes', 'What changed in the platform connection graph between two deploys '
              '(superusers).',
              help='Nodes and edges added and removed by kind, and in red API fields or endpoints removed or renamed '
                   'and app screens that lost a field they read. Default: the current graph against the previous '
                   'production release; ?from=<release id>&to=<release id or current>.',
              kind='read')
@requires('platform_admin.view_architecture')
def changes(request):
    from platform_admin import graph_history as H
    from platform_admin.models import GraphSnapshot
    g = G.load()
    ctx = _base(g, 'changes')
    ref_from = (request.GET.get('from') or '')[:12]
    ref_to = (request.GET.get('to') or '')[:12]
    old, new, error = H.resolve(ref_from, ref_to)
    ctx.update(releases=_snapshot_choices(), ref_from=ref_from or (old.ref if old else ''),
               ref_to=ref_to or (new.ref if new else 'current'), error=error, diff=None,
               keep=GraphSnapshot.KEEP)
    if old is not None and new is not None:
        d = H.diff(old, new)

        def view(i, side):
            n = side.nodes.get(i) or {}
            return {'id': i, 'label': n.get('label') or i, 'trace': D.node_view(g, i)['trace'] if g and i in g.nodes
                    else ''}
        for grp in d['nodes_added']:
            grp['rows'] = [view(i, new) for i in grp['ids']]
        for grp in d['nodes_removed']:
            grp['rows'] = [view(i, old) for i in grp['ids']]
        for f in d['flags']:
            f['trace'] = D.node_view(g, f['node'])['trace'] if g and f['node'] in g.nodes else ''
        ctx['diff'] = d
    return render(request, 'platform_admin/graph_changes.html', ctx)


@requires('platform_admin.view_architecture')
def changes_json(request):
    """The Roots tab's diff overlay: what changed from a release (default the previous production release) to the
    current graph (graph_history.overlay)."""
    from platform_admin import graph_history as H
    old, new, error = H.resolve((request.GET.get('from') or '')[:12], 'current')
    if error:
        return JsonResponse({'error': error, 'releases': _snapshot_choices()})
    out = H.overlay(old, new, H.diff(old, new))
    out['releases'] = _snapshot_choices()
    return JsonResponse(out)


@requires('platform_admin.view_architecture')
def usage_json(request):
    """An API field's or endpoint's readers, app versions, devices and requests (graph_usage.usage) for the Roots side
    panel; needs the app usage permission too."""
    from platform_admin import graph_usage
    if not _can_see_usage(request.user):
        raise Http404('No usage for you')
    g = G.load()
    if g is None:
        raise Http404('No platform graph on this server')
    return JsonResponse(graph_usage.usage(g, (request.GET.get('node') or '')[:300]))
