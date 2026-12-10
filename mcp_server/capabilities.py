"""The MCP server's own tools as capabilities (agent/capabilities.py, docs/web/capabilities.md): provided through
``agent.hooks.mcp_capabilities`` from AppConfig.ready, so Ask Attnd below never imports the MCP server.

* ``source='function'``: the read-only functions (mcp_server/business.py ``TOOLS`` with the logs tools,
  ``list_prospects``); not in the chat yet (phase 2 of the unified capabilities design).
* ``source='component'``: the card tools that draw a fixed set of components (``show_event_overview`` and
  ``NAMED``).
* ``source='harness'``: ``show_component`` (any component as cards) and ``card_action`` (a card's button or form,
  app-only).
"""

from agent.capabilities import Capability, _first


def _functions():
    from mcp_server import business, logs_tools, service
    logs = {t[0] for t in logs_tools.TOOLS}
    out = []
    for name, perm, description, schema, _fn in business.TOOLS:
        out.append(Capability(
            name=name, title=name.replace('_', ' ').capitalize(), description=_first(description, 400),
            kind='read', source='function', permission=perm, idempotent=True,
            area='logs' if name in logs else 'business', exposure={'mcp': 'core', 'chat': 'off'},
            reach={'mcp': name, 'chat': ''}, target={'name': name, 'inputSchema': schema}))
    tool = service.PROSPECTS_TOOL
    out.append(Capability(
        name=tool['name'], title=tool['title'], description=_first(tool['description'], 400), kind='read',
        source='function', permission='prospects.view_prospect', idempotent=True, area='prospects',
        exposure={'mcp': 'core', 'chat': 'off'}, reach={'mcp': tool['name'], 'chat': ''}, target=tool))
    return out


def _cards():
    from console import components as C
    from mcp_server import service
    app = service._app_tool()
    named = [(service.OVERVIEW_TOOL, {'title': app['title'], 'card': 'event_overview',
                                      'description': app['description'], 'schema': app['inputSchema']})]
    out = []
    for name, spec in named + list(service.NAMED.items()):
        out.append(Capability(
            name=name, title=spec['title'], description=_first(spec['description'], 400), kind='read',
            source='component', permission=C.get(spec['card']).permission, idempotent=True, area='cards',
            exposure={'mcp': 'core', 'chat': 'off'}, reach={'mcp': name, 'chat': ''}, target=spec))
    return out


def _harness():
    from mcp_server import card_tool, service
    shown = {'name': service.COMPONENT_TOOL, 'description': 'Show Attnd console components as cards (MCP Apps), '
                                                           'with their data as text.'}
    out = []
    for name, kind, tool in ((service.COMPONENT_TOOL, 'read', shown), ('card_action', 'write',
                                                                       card_tool.definition())):
        out.append(Capability(
            name=name, title=tool.get('title') or name.replace('_', ' ').capitalize(),
            description=_first(tool['description']), kind=kind, source='harness', permission='signed_in',
            idempotent=kind == 'read', area='harness', exposure={'mcp': 'core', 'chat': 'off'},
            reach={'mcp': name, 'chat': ''}, target=tool))
    return out


def capabilities():
    return _functions() + _cards() + _harness()
