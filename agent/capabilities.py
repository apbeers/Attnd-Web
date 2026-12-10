"""Every capability, one normalised view (unified capabilities, docs/web/capabilities.md; owner Dec 10, 2026).

A capability is something a person (or a model acting as them) can read or do in Attnd. Today they are declared in
several places; this module reads all of them and describes each the same way, read-only:

* ``source='view'``: the registry's console views (agent/registry.py ``@agent_action``): writes by their tool name,
  readable pages as ``page:<name>``.
* ``source='component'``: every console component (console/components) as a read, ``show:<name>``.
* ``source='harness'``: the chat's own tools (read_page, ask_user, finish, show, fill_form…). Those that only make
  sense in the chat are off on MCP with their reason (``HARNESS``).
* The MCP server's own tools come from mcp_server/capabilities.py through ``agent.hooks.mcp_capabilities`` (the
  layering keeps agent below MCP): its function reads (``source='function'``), the card tools that draw a fixed set
  of components (``source='component'``) and show_component / card_action (``source='harness'``).

Each capability says who may list it (``permission``, one ``allowed()`` for every source), whether Attnd asks first
(``ask``: never / page / always), whether it needs a recent sign-in (``reauth``), whether running it twice ends in the
same state (``idempotent``), its area, the components that offer it (``offered_by``) and how each model surface reaches
it today (``exposure``: core = a tool of its own, catalog = through a generic tool such as read_page or
show_component, off). Nothing here runs anything: runners still go through agent/loop.py, agent/gate.py and the
views. ``agent/tests_capabilities.py`` holds the contract (with ``KNOWN_GAPS``); ``manage.py docs_capabilities``
writes the matrix.
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache

ASK = ('never', 'page', 'always')
KINDS = ('read', 'write')
SOURCES = ('view', 'component', 'function', 'harness')
TIERS = ('core', 'catalog', 'off')
SURFACES = ('mcp', 'chat')
NAME_RE = re.compile(r'^(?:(?:page|show):)?[a-z][a-z0-9_]{2,63}$')


@dataclass
class Capability:
    name: str
    title: str
    description: str
    kind: str  # read | write
    source: str  # view | component | function | harness
    permission: str  # attnd.permissions: who may list it (the view / data function still checks the object)
    ask: str = 'never'  # never | page (only the page's own button asks) | always (the person confirms first)
    reauth: bool = False  # needs a sign-in from the last 20 minutes before it runs (console/recent_auth.py)
    idempotent: bool = False  # the same arguments again end in the same state (reads always)
    area: str = ''
    exposure: dict = field(default_factory=dict)  # {'mcp': tier, 'chat': tier}
    reach: dict = field(default_factory=dict)  # {'mcp': tool name it is reached through, 'chat': …}
    off_reason: str = ''  # why a harness tool is off on MCP
    offered_by: tuple = ()  # components whose buttons or forms offer it
    url_name: str = ''
    example: dict = None  # arguments that run it on the DEMO event (none yet: phase 3)
    target: object = None  # the registry Action, the Component, or the tool definition

    def allowed(self, user):
        return allowed(self, user)

    def schema(self):
        """The JSON schema of its arguments (derived, as the runners do)."""
        from agent import registry
        if self.source == 'view' and self.kind == 'write':
            return registry.tool_schema(self.target)
        if self.source == 'view':
            return {'type': 'object', 'properties': {k: {'type': 'integer' if c == 'int' else 'string'}
                                                     for k, c in self.target.kwargs}}
        if self.source == 'component':
            comp = self.target if not isinstance(self.target, dict) else None
            if comp is not None:
                return {'type': 'object', 'required': list(comp.ids),
                        'properties': {k: {'type': 'integer'} for k in comp.all_ids}}
            return self.target.get('inputSchema') or self.target.get('schema') or {}
        tool = self.target or {}
        return tool.get('parameters') or tool.get('inputSchema') or {}


def allowed(capability, user):
    """May this person list the capability? Each source's own rule (agent/registry.py, console/components,
    mcp_server/business.py); the view or data function still checks the event or object."""
    from agent import registry
    from console import components as C
    if capability.source == 'view':
        return registry.allowed(capability.target, user)
    if isinstance(capability.target, C.Component):
        return C.allowed(capability.target, user)
    if capability.source == 'component':
        return C.allowed(C.get(capability.target['card']), user)
    perm = capability.permission
    return bool(getattr(user, 'is_authenticated', False)) and (perm == 'signed_in' or user.has_perm(perm))


# ---------------------------------------------------------------------------
# The runners' own tools
# ---------------------------------------------------------------------------

_CHAT_ONLY = 'Talks to the person in the chat (an MCP client has its own conversation).'
# name -> (kind, permission, MCP reason when off; '' = offered on MCP)
HARNESS = {
    'read_page': ('read', 'signed_in', ''),
    'list_pages': ('read', 'signed_in', ''),
    'list_events': ('read', 'signed_in', ''),
    'search_events': ('read', 'signed_in', ''),
    'platform_help': ('read', 'signed_in', ''),
    'search_everything': ('read', 'signed_in', ''),
    'get_component': ('read', 'signed_in', ''),
    'ask_user': ('read', 'signed_in', _CHAT_ONLY),
    'finish': ('read', 'signed_in', _CHAT_ONLY),
    'show': ('read', 'signed_in', 'Draws cards in the chat; MCP has show_component (the same cards in an MCP App).'),
    'remember': ('write', 'signed_in', "The chat's own memory of the person's preferences; an MCP client keeps its "
                                       'own.'),
    'fill_form': ('write', 'signed_in', 'Fills a form on the person\'s screen; MCP has the write tools themselves.'),
    'propose_changes': ('read', 'signed_in', 'A preview the person applies in the chat; over MCP the client asks '
                                             'and then calls the write tools.'),
}


def _harness():
    from agent import components as agent_components
    from agent.proposals import TOOL as PROPOSE_TOOL
    from agent.search_tool import TOOL as SEARCH_TOOL
    from agent.tools import FIXED_TOOLS, MCP_COMPONENT_TOOLS, MCP_FIXED
    defs = {t['name']: t for t in FIXED_TOOLS + [PROPOSE_TOOL, SEARCH_TOOL] + agent_components.tool_definitions()}
    on_mcp = set(MCP_FIXED) | set(MCP_COMPONENT_TOOLS) | {SEARCH_TOOL['name']}
    out = []
    for name, (kind, perm, reason) in HARNESS.items():
        tool = defs[name]
        mcp, chat = 'core' if name in on_mcp else 'off', 'core'
        out.append(Capability(
            name=name, title=name.replace('_', ' ').capitalize(), description=_first(tool.get('description')),
            kind=kind, source='harness', permission=perm, idempotent=kind == 'read', area='harness',
            exposure={'mcp': mcp, 'chat': chat}, reach={'mcp': name if mcp != 'off' else '',
                                                        'chat': name if chat != 'off' else ''},
            off_reason=reason if mcp == 'off' else '', target=tool))
    return out


def _first(text, limit=130):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


# ---------------------------------------------------------------------------
# Views (agent/registry.py)
# ---------------------------------------------------------------------------

def _area(url_name):
    return (url_name or '').split(':')[0] or 'console'


def _ask(action):
    return 'always' if action.confirm else 'page' if action.page_confirm else 'never'


def _reauth(action):
    from console.recent_auth import GUARDED_ACTIONS
    return action.name in GUARDED_ACTIONS


def _idempotent(action):
    from agent.registry import IDEMPOTENT_PREFIXES, IDEMPOTENT_TOOLS
    return action.name.startswith(IDEMPOTENT_PREFIXES) or action.name in IDEMPOTENT_TOOLS


def _mcp_tier(action):
    return 'core' if action.mcp else 'off'


def _chat_tier(action):
    from agent.tools import ALWAYS_LOADED, AREAS
    return 'catalog' if _area(action.url_name) in AREAS and action.name not in ALWAYS_LOADED else 'core'


def _views(offered):
    from agent import registry
    reg = registry.registry()
    out = []
    for action in reg['writes'].values():
        mcp, chat = _mcp_tier(action), _chat_tier(action)
        out.append(Capability(
            name=action.name, title=action.label(), description=_first(action.description, 400), kind='write',
            source='view', permission=action.permission, ask=_ask(action), reauth=_reauth(action),
            idempotent=_idempotent(action), area=_area(action.url_name), exposure={'mcp': mcp, 'chat': chat},
            reach={'mcp': action.name if mcp != 'off' else '', 'chat': action.name},
            offered_by=tuple(sorted(offered.get(action.name, ()))), url_name=action.url_name,
            example=getattr(action, 'example', None), target=action))
    for url_name, action in reg['reads'].items():
        out.append(Capability(
            name=f'page:{action.name}', title=action.label(), description=_first(action.description, 400),
            kind='read', source='view', permission=action.permission, idempotent=True, area=_area(url_name),
            exposure={'mcp': 'catalog', 'chat': 'catalog'}, reach={'mcp': 'read_page', 'chat': 'read_page'},
            url_name=url_name, target=action))
    return out


# ---------------------------------------------------------------------------
# Components and the MCP card tools
# ---------------------------------------------------------------------------

def _components():
    from console import components as C
    out = []
    for comp in C.registry().values():
        tier = 'catalog' if comp.chat else 'off'
        out.append(Capability(
            name=f'show:{comp.name}', title=comp.title, description=_first(comp.description, 400), kind='read',
            source='component', permission=comp.permission, idempotent=True,
            area=comp.audience or ('event' if 'event_id' in comp.ids else 'console'),
            exposure={'mcp': tier, 'chat': tier},
            reach={'mcp': 'show_component' if comp.chat else '', 'chat': 'show' if comp.chat else ''}, target=comp))
    return out


# ---------------------------------------------------------------------------
# The whole set
# ---------------------------------------------------------------------------

def _offered():
    """{write name: {component names whose buttons or forms offer it}} from the components' declarations."""
    from console import components as C
    out = {}
    for comp in C.registry().values():
        for entry in comp.actions:
            name = entry[0] if isinstance(entry, (tuple, list)) else entry
            out.setdefault(name, set()).add(comp.name)
    return out


class DuplicateCapability(Exception):
    pass


@lru_cache(maxsize=1)
def capabilities():
    """{name: Capability} for every source, in a stable order (views, components, functions, harness)."""
    out = {}
    from agent import hooks
    for cap in _views(_offered()) + _components() + list(hooks.mcp_capabilities()) + _harness():
        if cap.name in out:
            raise DuplicateCapability(f'{cap.name}: declared by {out[cap.name].source} and {cap.source}')
        out[cap.name] = cap
    return out


def get(name):
    return capabilities().get(name)


def for_user(user):
    return {n: c for n, c in capabilities().items() if allowed(c, user)}


def counts(caps=None):
    """{'source': {…}, 'kind': {…}, 'ask': {…}, 'mcp': {…}, 'chat': {…}} for the matrix and the report."""
    caps = list((caps or capabilities()).values())
    out = {'total': len(caps)}
    for key, values in (('source', SOURCES), ('kind', KINDS), ('ask', ASK)):
        out[key] = {v: sum(1 for c in caps if getattr(c, key) == v) for v in values}
    for surface in SURFACES:
        out[surface] = {t: sum(1 for c in caps if c.exposure.get(surface) == t) for t in TIERS}
    out['reauth'] = sum(1 for c in caps if c.reauth)
    out['idempotent_writes'] = sum(1 for c in caps if c.kind == 'write' and c.idempotent)
    return out


# ---------------------------------------------------------------------------
# docs/web/capabilities.md (manage.py docs_capabilities)
# ---------------------------------------------------------------------------

DOC = 'docs/web/capabilities.md'
_HEAD = """---
kind: generated
summary: Every capability (console views, components, function reads, the runners' own tools) and how each surface reaches it.
read-when: adding an action, component or MCP tool, or changing who may run it, whether it asks, or where it is offered
owns:
  - "agent/capabilities.py"
  - "agent/management/commands/docs_capabilities.py"
---

# Capabilities

Generated by `agent/capabilities.py` (refresh: `uv run python manage.py docs_capabilities`, also run by
`python3 scripts/docs/check.py --write`; the `docs-capabilities-current` architecture rule checks it).

A capability is anything a person, or a model acting as them, can read or do. `agent/capabilities.py` reads every
place one is declared and describes each the same way: the registry's views (writes by tool name, readable pages as
`page:<name>`), every component as a read (`show:<name>`), the MCP card tools, MCP's function reads (business, logs,
prospects) and the runners' own tools (harness; the chat-only ones are off on MCP with a reason). Runners don't read
it yet: it is the inventory the later phases derive the MCP tool list and the chat's tiers from.
`agent/tests_capabilities.py` is the contract: every capability well formed and listed by its permission, components
offer only real writes, the always-ask set is the pinned one, MCP lists exactly the core capabilities each person may
list with annotations from their fields, and `KNOWN_GAPS` (not on MCP, not in the chat, descriptions over 130
characters) only shrinks.

**ask**: never / page (only the page's button asks) / always (the person confirms first, on every surface).
**flags**: `R` needs a recent sign-in, `I` idempotent (writes). **MCP / chat**: core = a tool of its own, catalog =
through a generic tool (`read_page`, `show_component` / `show`), off. **offered by**: the components whose buttons or
forms offer it.
"""


def _perm(p):
    return {'signed_in': 'signed in', 'events.view_event': 'event: view', 'events.change_event': 'event: edit',
            'events.manage_event': 'event: manage'}.get(p, p)


def markdown(caps=None):
    caps = caps or capabilities()
    c = counts(caps)
    lines = [_HEAD]
    lines.append('## Counts\n')
    lines.append(f'{c["total"]} capabilities. ' + ' · '.join(
        f'{k}: ' + ', '.join(f'{v} {n}' for n, v in c[k].items()) for k in ('source', 'kind', 'ask', 'mcp', 'chat'))
        + f' · reauth: {c["reauth"]} · idempotent writes: {c["idempotent_writes"]}.\n')
    by_area = {}
    for cap in caps.values():
        by_area.setdefault(cap.area, []).append(cap)
    for area in sorted(by_area):
        rows = sorted(by_area[area], key=lambda x: (x.kind, x.name))
        lines.append(f'## {area}\n')
        lines.append('| name | kind | source | permission | ask | flags | MCP | chat | offered by |')
        lines.append('|---|---|---|---|---|---|---|---|---|')
        for x in rows:
            flags = ('R' if x.reauth else '') + ('I' if x.kind == 'write' and x.idempotent else '')
            lines.append(f'| `{x.name}` | {x.kind} | {x.source} | {_perm(x.permission)} | {x.ask} | {flags} | '
                         f'{x.exposure.get("mcp")} | {x.exposure.get("chat")} | {", ".join(x.offered_by)} |')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'
