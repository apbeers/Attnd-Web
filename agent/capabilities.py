"""Every capability, one normalised view (unified capabilities, docs/web/capabilities.md; owner Dec 10, 2026).

A capability is something a person (or a model acting as them) can read or do in Attnd. Today they are declared in
several places; this module reads all of them and describes each the same way, read-only:

* ``source='view'``: the registry's console views (agent/registry.py ``@agent_action``): writes by their tool name,
  readable pages as ``page:<name>``.
* ``source='component'``: every console component (console/components) as a read, ``show:<name>``.
* ``source='function'``: reads that are functions (``@capability`` in each app's ``reads.py``: business feeds, the
  logs, the prospects pipeline); ``source='component'`` also covers the named card sets (``cards()``: a fixed set of
  components, show_event_overview…).
* ``source='harness'``: the runners' own tools: the chat's (read_page, ask_user, finish, show, fill_form…; those
  that only make sense in the chat are off on MCP with their reason, ``HARNESS``) and MCP's (show_component,
  card_action; off in the chat with their reason, ``MCP_TOOLS``).

Each capability says who may list it (``permission``, one ``allowed()`` for every source), whether Attnd asks first
(``ask``: never / page / always), whether it needs a recent sign-in (``reauth``), whether running it twice ends in the
same state (``idempotent``), its area, the components that offer it (``offered_by``) and how each model surface reaches
it (``exposure``: core = a tool of its own, catalog = through the gateway on MCP and a deferred tool found with tool
search in the chat, or a generic tool such as read_page / show_component, off). Nothing here runs anything: runners go through agent/loop.py, agent/gate.py and the views;
the gate's recent sign-in check and MCP's annotations read the declarations this module describes. ``agent/tests_capabilities.py`` holds the contract (no known gaps); ``manage.py docs_capabilities``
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
    example: dict = None  # arguments that run it on the DEMO event
    help: str = ''  # the longer text after the description
    target: object = None  # the registry Action or Read, the Component, or the tool definition

    def allowed(self, user):
        return allowed(self, user)

    def schema(self):
        """The JSON schema of its arguments (derived, as the runners do)."""
        from agent import registry
        if isinstance(self.target, registry.Read):
            return self.target.params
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
    """May this person list the capability? The one rule for every source (attnd.permissions.listable); the view or
    data function still checks the event or object."""
    from attnd.permissions import listable
    return listable(user, capability.permission)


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
    'get_component': ('read', 'signed_in', 'MCP has show_component and run_read show:<name>, which return the same '
                                            'data.'),
    'ask_user': ('read', 'signed_in', _CHAT_ONLY),
    'finish': ('read', 'signed_in', _CHAT_ONLY),
    'show': ('read', 'signed_in', 'Draws cards in the chat; MCP has show_component (the same cards in an MCP App).'),
    'remember': ('write', 'signed_in', "The chat's own memory of the person's preferences; an MCP client keeps its "
                                       'own.'),
    'fill_form': ('write', 'signed_in', 'Fills a form on the person\'s screen; MCP has the write tools themselves.'),
    'propose_changes': ('read', 'signed_in', 'A preview the person applies in the chat; over MCP the client asks '
                                             'and then calls the write tools.'),
}


_MCP_ONLY = 'An MCP client\'s tool; the chat has its own (show, the write tools).'
# MCP's own tools (mcp_server/service.py runs them), off in the chat: name -> (kind, chat reason, definition)
MCP_TOOLS = {
    'show_component': ('read', 'The chat draws the same cards with show.', {
        'name': 'show_component', 'title': 'Show Attnd cards',
        'description': 'Show Attnd console components as cards (the same ones the console and Ask Attnd draw).',
        'help': 'E.g. event_tile for event tiles (items [{}] = every event), location_row / schedule_item_row (items '
                '[{"event_id": 3}] = all of them), notification_row, event_stats. Returns their data as text too. Read '
                'only: changes go through the other tools.',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['component', 'items'],
                        'properties': {
                            'component': {'type': 'string'},
                            'items': {'type': 'array', 'maxItems': 12, 'items': {
                                'type': 'object', 'additionalProperties': {'type': 'integer'}},
                                'description': 'One id set per card, e.g. [{"event_id": 3, "location_id": 12}]; a '
                                               'list component with only its parent shows all of them'}}}}),
    'card_action': ('write', 'A button or form of an MCP App card; the chat\'s cards post to their views directly.', {
        'name': 'card_action', 'title': 'Attnd card button',
        'description': 'Run a button or form of an Attnd card the person tapped (only the card itself calls this).',
        'help': 'Always-ask actions return a confirmation link instead of running.',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['card'], 'properties': {
            'card': {'type': 'string', 'description': 'The card reference (data-card)'},
            'action': {'type': 'string', 'description': 'An always-ask button or form: the action name'},
            'params': {'type': 'object', 'description': "The button's own values",
                       'additionalProperties': {'type': 'string'}},
            'url': {'type': 'string', 'description': "A form's address"},
            'fields': {'type': 'object', 'description': "The form's values: name → value or [values]"}}}}),
    # The gateway (mcp_server/gateway.py): every capability the person may run that isn't a tool of its own.
    'find_actions': ('read', "The chat finds its catalog tools with the API's tool search (agent/tools.py).", {
        'name': 'find_actions', 'title': 'Find Attnd actions',
        'description': 'Find what else you can read or do in Attnd (every console action, page, card and export) by '
                       'words.',
        'help': 'Then describe_action for its arguments and run_read / run_action to run it. Leave query empty to see '
                'the areas.',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['query'], 'properties': {
            'query': {'type': 'string', 'description': 'What you want, in a few words (e.g. "export schedule csv")'},
            'area': {'type': 'string', 'description': 'Only this area (find_actions with an empty query lists them)'}}}}),
    'describe_action': ('read', 'The chat sees its tools\' schemas directly.', {
        'name': 'describe_action', 'title': 'Describe an Attnd action',
        'description': 'What one action or read takes and does: its arguments (JSON schema), whether Attnd asks first, '
                       'an example.',
        'help': 'Required before run_action for anything found with find_actions.',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['name'], 'properties': {
            'name': {'type': 'string', 'description': 'A name from find_actions (page:… and show:… included)'}}}}),
    'run_read': ('read', 'The chat runs its reads as tools of their own.', {
        'name': 'run_read', 'title': 'Run an Attnd read',
        'description': 'Run a read found with find_actions (a page, a card show:…, a feed or an export) as the person.',
        'help': 'Read only: it never changes anything; a write is refused (use run_action).',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['name', 'args'], 'properties': {
            'name': {'type': 'string', 'description': 'The read\'s name (page:… and show:… included)'},
            'args': {'type': 'object', 'description': 'Its arguments, as describe_action shows'}}}}),
    'run_action': ('write', 'The chat runs its writes as tools of their own.', {
        'name': 'run_action', 'title': 'Run an Attnd action',
        'description': 'Run an action found with find_actions as the person, after describe_action.',
        'help': 'Actions Attnd always asks about wait for the person\'s approval, exactly as their own tools do.',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['name', 'args'], 'properties': {
            'name': {'type': 'string', 'description': 'The action\'s name'},
            'args': {'type': 'object', 'description': 'Its arguments, as describe_action shows'}}}}),
}
GATEWAY = ('find_actions', 'describe_action', 'run_read', 'run_action')


def mcp_tool(name):
    """MCP's own tool definition (name, title, description with its help, inputSchema)."""
    import copy
    tool = copy.deepcopy(MCP_TOOLS[name][2])
    tool['description'] = ' '.join(p for p in (tool['description'], tool.pop('help', '')) if p)
    return tool


def _harness():
    from agent import components as agent_components
    from agent.proposals import TOOL as PROPOSE_TOOL
    from agent.search_tool import TOOL as SEARCH_TOOL
    from agent.tools import FIXED_TOOLS, MCP_FIXED
    defs = {t['name']: t for t in FIXED_TOOLS + [PROPOSE_TOOL, SEARCH_TOOL] + agent_components.tool_definitions()}
    on_mcp = set(MCP_FIXED) | {SEARCH_TOOL['name']}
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
    for name, (kind, reason, tool) in MCP_TOOLS.items():
        out.append(Capability(
            name=name, title=tool['title'], description=tool['description'], help=tool.get('help', ''), kind=kind,
            source='harness', permission='signed_in', idempotent=kind == 'read', area='harness',
            exposure={'mcp': 'core', 'chat': 'off'}, reach={'mcp': name, 'chat': ''}, off_reason=reason,
            target=tool))
    return out


def _first(text, limit=130):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


# ---------------------------------------------------------------------------
# Views (agent/registry.py)
# ---------------------------------------------------------------------------

def mcp_reach(name, kind, tier):
    """The MCP tool a capability is reached through: its own (core), the gateway's run_read / run_action
    (catalog), or none (off)."""
    return name if tier == 'core' else '' if tier == 'off' else ('run_read' if kind == 'read' else 'run_action')


def _area(url_name):
    return (url_name or '').split(':')[0] or 'console'


def _chat_tier(spec):
    """The chat's tier of a write or function read (agent/tools.py ``chat_tier``): core loaded up front, catalog
    deferred and found with the API's tool search; a declared chat tier wins, else MCP's core is the chat's core."""
    from agent.tools import chat_tier
    return chat_tier(spec)


def _views(offered):
    from agent import registry
    reg = registry.registry()
    out = []
    for action in reg['writes'].values():
        mcp, chat = action.exposure.get('mcp', 'catalog'), _chat_tier(action)
        out.append(Capability(
            name=action.name, title=action.label(), description=_first(action.description, 400), kind='write',
            source='view', permission=action.permission, ask=action.ask, reauth=action.reauth,
            idempotent=action.idempotent, area=_area(action.url_name), exposure={'mcp': mcp, 'chat': chat},
            reach={'mcp': mcp_reach(action.name, 'write', mcp), 'chat': action.name}, off_reason=action.off_reason,
            offered_by=tuple(sorted(offered.get(action.name, ()))), url_name=action.url_name,
            example=action.example, help=action.help, target=action))
    for url_name, action in reg['reads'].items():
        out.append(Capability(
            name=f'page:{action.name}', title=action.label(), description=_first(action.description, 400),
            kind='read', source='view', permission=action.permission, idempotent=True, area=_area(url_name),
            exposure={'mcp': 'catalog', 'chat': 'catalog'}, reach={'mcp': 'run_read', 'chat': 'read_page'},
            url_name=url_name, help=action.help, target=action))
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
            source='component', permission=comp.permission, idempotent=True, help=comp.help,
            area=comp.audience or ('event' if 'event_id' in comp.ids else 'console'),
            exposure={'mcp': tier, 'chat': tier},
            off_reason='' if comp.chat else 'Drawn only by its own page (chat=False): no card to show.',
            reach={'mcp': 'run_read' if comp.chat else '', 'chat': 'show' if comp.chat else ''}, target=comp))
    return out


# ---------------------------------------------------------------------------
# Function reads and named card sets (@capability / cards() in each app's reads.py)
# ---------------------------------------------------------------------------

def _functions():
    from agent import registry
    out = []
    for read in registry.function_reads().values():
        mcp = read.exposure.get('mcp', 'catalog')
        if read.cards:  # a card set: the chat draws the same components with show
            chat, chat_reach = read.exposure.get('chat', 'catalog'), 'show'
        else:
            chat = _chat_tier(read)
            chat_reach = read.name
        out.append(Capability(
            name=read.name, title=read.label(), description=read.description, help=read.help, kind='read',
            source='component' if read.cards else 'function', permission=read.permission, idempotent=True,
            area=read.area or 'console', exposure={'mcp': mcp, 'chat': chat},
            reach={'mcp': mcp_reach(read.name, 'read', mcp), 'chat': chat_reach if chat != 'off' else ''},
            off_reason=read.off_reason, example=read.example, target=read))
    return out


# ---------------------------------------------------------------------------
# The whole set
# ---------------------------------------------------------------------------

def _offered():
    """{write name: {component names whose buttons (``actions``) or forms (``renders``) offer it}} from the components'
    declarations."""
    from console import components as C
    out = {}
    for comp in C.registry().values():
        for entry in tuple(comp.actions) + tuple(comp.renders):
            name = entry[0] if isinstance(entry, (tuple, list)) else entry
            out.setdefault(name, set()).add(comp.name)
    return out


def offered_by(name):
    """The components whose buttons or forms offer a write (their ``actions`` and ``renders``): all a card of one
    may run (agent/card_actions.py)."""
    cap = get(name)
    return cap.offered_by if cap is not None else ()


class DuplicateCapability(Exception):
    pass


@lru_cache(maxsize=1)
def capabilities():
    """{name: Capability} for every source, in a stable order (views, components, functions, harness)."""
    out = {}
    for cap in _views(_offered()) + _components() + _functions() + _harness():
        if cap.name in out:
            raise DuplicateCapability(f'{cap.name}: declared by {out[cap.name].source} and {cap.source}')
        out[cap.name] = cap
    return out


def get(name):
    return capabilities().get(name)


def for_user(user):
    return {n: c for n, c in capabilities().items() if allowed(c, user)}


def mcp_tool_names(user):
    """The MCP tools this person gets: their core capabilities (mcp_server/service.py ``tools`` lists them)."""
    return sorted(c.name for c in for_user(user).values() if c.exposure['mcp'] == 'core')


def mcp_reachable_count(user):
    """How many more capabilities the gateway reaches for this person (catalog on MCP)."""
    return sum(1 for c in for_user(user).values() if c.exposure['mcp'] == 'catalog')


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
  - "agent/reads.py"
  - "agent/examples.py"
  - "agent/management/commands/docs_capabilities.py"
---

# Capabilities

Generated by `agent/capabilities.py` (refresh: `uv run python manage.py docs_capabilities`, also run by
`python3 scripts/docs/check.py --write`; the `docs-capabilities-current` architecture rule checks it).

A capability is anything a person, or a model acting as them, can read or do. `agent/capabilities.py` reads every
place one is declared and describes each the same way: the registry's views (writes by tool name, readable pages as
`page:<name>`), every component as a read (`show:<name>`), the function reads and named card sets (`@capability` /
`cards()` in each app's `reads.py`: agent, platform_admin, prospects, diagnostics, home) and the runners' own tools
(harness; the chat-only ones are off on MCP and MCP's own off in the chat, with a reason). MCP's tool
annotations read it; one listing rule (`attnd.permissions.listable`) and one gate (`agent/gate.py`: whether to ask
depends on `ask` / `reauth` alone, the origin only picks how the person answers and what History says) serve every
source. The MCP tool list is generated from it (`mcp_server/service.py` `tools`): the core capabilities the person
may list, then the four gateway tools (`mcp_server/gateway.py`: `find_actions`, `describe_action`, `run_read`,
`run_action`) that reach every catalog capability with the same dispatch and gate; MCP's annotations and instructions
come from it too. A declaration is catalog unless it says `exposure='core'` or off (with
`off_reason`). The chat uses the same tiers (`agent/tools.py`): core loaded up front, catalog deferred and found
with the API's tool search.
The console's buttons derive from it too: every `{% action_button %}` / `{% action_form %}` that POSTs names its
`capability=` and the registry gives the URL, the fixed values and the confirm dialog (`console/action_buttons.py`,
the `console-buttons-declare-capability` rule); a card runs only what its component offers (`offered_by`: the
component's `actions` and `renders`, `agent/card_actions.py`).
`agent/tests_capabilities.py` is the contract: every capability well formed and listed by its permission, components
offer only real writes and declare every address they draw (`OfferedByTests`), the always-ask set is the pinned one, MCP lists exactly the core capabilities each person may
list with annotations from their fields, the core list fits its budget (60 tools, 25K tokens), every capability is
reachable on MCP or off with a reason, and there are no gaps (`test_no_gaps`; none since phase 3). The
`capability-exposure` architecture rule checks the same at commit time. Every write declares `example=`, naming the
DEMO fixture's objects by reference (`'$event'`, `'$location:Taco Row'`: `agent/examples.py`), or `no_example=` with
the reason (`writes-declare-example`, an error); `ExampleTests` runs each through the gate from all four origins and
every one succeeds (Stripe, Google, Apple Music, GitHub and the photo finder are mocked at their edge, `outside()`). `gateway_usage` (and `manage.py gateway_report`) shows the gateway's most-run capabilities by
month: the candidates for core.

**ask**: never / page (only the page's button asks) / always (the person confirms first, on every surface).
**flags**: `R` needs a recent sign-in, `I` idempotent (writes). **MCP**: core = a tool of its own, catalog = through
the gateway (`run_read` / `run_action`), off. **chat**: core = a tool of its own loaded up front, catalog = a tool of
its own sent with `defer_loading` and found with the API's tool search (pages and components: through `read_page` and
`show`), off. **offered by**: the components whose buttons (`actions`) or forms (`renders`) offer it: all a card of
one may run (`agent/card_actions.py`). The tables, by area, are on the pages listed under By area.
"""


def _perm(p):
    return {'signed_in': 'signed in', 'events.view_event': 'event: view', 'events.change_event': 'event: edit',
            'events.manage_event': 'event: manage'}.get(p, p)


# The per-area pages (each under the docs' 40,000-character budget): page → (title, its areas). An area no page names
# goes on the first.
PAGES = {
    'docs/web/capabilities-console.md': (
        'Capabilities: the console', 'An event and the console', ('console', 'event', 'cards', 'harness'),
        "you need one console or event capability's permission, ask, MCP / chat tier or the cards that offer it"),
    'docs/web/capabilities-staff.md': (
        'Capabilities: staff areas', 'Staff areas', ('credit', 'diagnostics', 'prospects', 'staff', 'studio'),
        "you need one Diagnostics, Prospects, Studio or AI credit capability's permission, ask, tier or cards"),
    'docs/web/capabilities-platform.md': (
        'Capabilities: the Platform', 'The Platform and the books', ('books', 'platform', 'superuser'),
        "you need one Platform, billing, jobs or books capability's permission, ask, tier or cards"),
}


def _page_of(area):
    return next((path for path, (_, _, areas, _) in PAGES.items() if area in areas), next(iter(PAGES)))


def _table(rows):
    lines = ['| name | kind | source | permission | ask | flags | MCP | chat | offered by |',
             '|---|---|---|---|---|---|---|---|---|']
    for x in rows:
        flags = ('R' if x.reauth else '') + ('I' if x.kind == 'write' and x.idempotent else '')
        lines.append(f'| `{x.name}` | {x.kind} | {x.source} | {_perm(x.permission)} | {x.ask} | {flags} | '
                     f'{x.exposure.get("mcp")} | {x.exposure.get("chat")} | {", ".join(x.offered_by)} |')
    return lines


def pages(caps=None):
    """{repo path: text}: docs/web/capabilities.md (what a capability is, the counts, the legend and an index) and one
    page per group of areas with their tables (manage.py docs_capabilities writes them all)."""
    caps = caps or capabilities()
    c = counts(caps)
    by_area = {}
    for cap in caps.values():
        by_area.setdefault(cap.area, []).append(cap)
    out = {}
    lines = [_HEAD, '## Counts\n']
    lines.append(f'{c["total"]} capabilities. ' + ' · '.join(
        f'{k}: ' + ', '.join(f'{v} {n}' for n, v in c[k].items()) for k in ('source', 'kind', 'ask', 'mcp', 'chat'))
        + f' · reauth: {c["reauth"]} · idempotent writes: {c["idempotent_writes"]}.\n')
    lines.append('## By area\n')
    for path, (_title, label, _areas, _when) in PAGES.items():
        areas = sorted(a for a in by_area if _page_of(a) == path)
        name = path.rsplit('/', 1)[1]
        lines.append(f'- [{label}]({name}): ' + ', '.join(
            f'{a} ({len(by_area[a])})' for a in areas))
    out[DOC] = '\n'.join(lines).rstrip() + '\n'
    for path, (title, label, _areas, when) in PAGES.items():
        areas = sorted(a for a in by_area if _page_of(a) == path)
        body = ['---', 'kind: generated',
                f'summary: {label}: each capability with who may run it, whether it asks, how MCP and the chat reach '
                'it and the components that offer it.',
                f'read-when: {when} (what a capability is: docs/web/capabilities.md)',
                'owns:', '---', '', f'# {title}', '',
                'Generated by `agent/capabilities.py` with [`capabilities.md`](capabilities.md) (the legend; refresh: '
                '`uv run python manage.py docs_capabilities`). Areas: ' + ', '.join(areas) + '.', '']
        for area in areas:
            body.append(f'## {area}\n')
            body += _table(sorted(by_area[area], key=lambda x: (x.kind, x.name)))
            body.append('')
        out[path] = '\n'.join(body).rstrip() + '\n'
    return out


def markdown(caps=None):
    """docs/web/capabilities.md alone (the index page; pages() has the area pages too)."""
    return pages(caps)[DOC]
