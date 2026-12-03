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


@agent_action('platform_graph_trace', "The platform connection graph (superusers): pick or search any node (an app "
              'screen, an API field, a console page, a view, a table column, a job, an outside service…) and see '
              'where its data comes from and where it goes, with typed edges and links to the code and docs. '
              '?node=<id> or ?q=<words>, &depth=1-6, &kinds=reads,writes…', kind='read')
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
                   docs=[D.node_view(g, e['to']) for e in g.out.get(node_id, []) if e['kind'] == 'described_by'])
    return render(request, 'platform_admin/graph_trace.html', ctx)


def _app(request, repo):
    g = G.load()
    ctx = _base(g, repo)
    if g is not None:
        ctx['app'] = D.app_tab(g, repo)
    return render(request, 'platform_admin/graph_app.html', ctx)


@agent_action('platform_graph_ios', "The iOS app in the platform connection graph (superusers): layers and their "
              'references, the architecture rules, screens and the API fields they read, the section and block '
              'matrix, data flow (app → API → tables), stored keys, frameworks and files by layer.', kind='read')
@requires('platform_admin.view_architecture')
def ios(request):
    return _app(request, 'ios')


@agent_action('platform_graph_android', "The Android app in the platform connection graph (superusers): packages and "
              'their imports, the architecture rules, screens and the API fields they read, the section and block '
              'matrix, data flow (app → API → tables), stored keys, libraries and files by package.', kind='read')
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


@agent_action('platform_graph_screens', "Real screenshots of the apps' main screens and of console pages in the platform "
              'connection graph (superusers): each element boxed, with what it is, the API fields and graph nodes '
              "that feed it, the screen it opens and a link to its trace. ?app=ios|android|web&screen=<id>; the "
              "capture's app commit is shown.", kind='read')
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
