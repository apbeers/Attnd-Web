"""Ask Attnd's action registry: which console views the agent may run, and how.

Every console view is either registered here (with ``@agent_action`` on the view itself) or listed in
``EXCLUDED`` with a reason; ``agent/tests.py`` fails CI otherwise, so new console pages and buttons reach the agent
(or are refused on purpose) the day they are built.

    @agent_action('edit_location', 'Edit a location of an event.', form=LocationForm,
                  url_name='console:location_edit', prefill=True)
    @agent_action('location_page', 'A location\'s edit page.', kind='read', url_name='console:location_edit')
    @event_view
    def location_edit(request, event, location_id=None): ...

* ``kind='read'``: a GET page the agent may open with ``read_page`` (listed by ``list_pages``). Reads are not tools
  of their own.
* ``kind='write'``: a tool. Its parameters are the URL's kwargs (``event_id``, ``location_id``…) plus the fields of
  ``form`` (derived from the Django form: names, types, choices, required, help text; null = keep the current value
  / leave empty) plus ``params`` (hand-written JSON schemas for views that read ``request.POST`` directly).
  The agent runs it as a real POST to the view (agent/internal.py), so permissions, validation, History, version
  bumps and pushes are exactly the person's.
* ``fixed``: POST data always sent (e.g. ``{'action': 'delete'}``); ``build(args, ctx)``: an adapter returning more
  POST data (formsets, ``accept_<id>`` style names); ``prefill``: GET the page first and start from the form's
  current values like a browser does (True = the same URL, or a URL name with the same kwargs); ``json``: send
  ``Accept: application/json`` (the inline-JSON endpoints).
* ``ask='always'`` (alias ``confirm=True``): always ask. The run pauses and the person sees ``summary(ctx)`` with
  Confirm / Cancel; nothing runs until they click (over MCP: the approval prompt in the chat, else the confirmation
  link; agent/gate.py decides for every surface). Only for what is public or customer-facing, reaches someone outside
  Attnd or moves money, is security-sensitive, or can't be undone (a permanent delete). The exact set is pinned in
  docs/arch.toml (the always-ask-pin rule of scripts/arch/check.py).
* ``ask='page'`` (alias ``page_confirm=True``): the console's own button asks the person who clicks it
  (``data-confirm``), but Ask Attnd and MCP run it directly: it stays inside Attnd and Undo / History (or a new draft
  version) takes it back. Every ``data-confirm`` button's action asks ``always`` or ``page`` (the data-confirm-declared
  rule). Default ``'never'``.
* ``reauth=True``: an always-ask action that also needs the person's own sign-in from the last 20 minutes when they
  confirm (console/recent_auth.py).
* ``idempotent``: the same arguments again end in the same state (set a value, not add one). Default: the name says
  so (``IDEMPOTENT_PREFIXES``); MCP clients see it as idempotentHint.
* ``exposure``: how MCP clients reach it: ``'core'`` (a tool of its own; alias ``mcp=True``), ``'catalog'`` (the
  default: through the gateway, ``find_actions`` → ``describe_action`` → ``run_action``) or ``'off'`` (with
  ``off_reason``), or a dict ``{'mcp': …, 'chat': …}``. Always-ask tools still wait for the person's approval.
* ``example``: arguments that run it on the DEMO event (docs/web/capabilities.md), naming the fixture's objects by
  reference (``'$event'``, ``'$location:Taco Row'``…, agent/examples.py); the contract test runs every one from every
  origin. ``no_example='why'`` instead when the DEMO fixture can't give it what it needs (writes-declare-example).
* ``help``: the longer text after the short ``description`` (at most 130 characters, what a model sees in every list);
  tool definitions send both, ``describe_action`` shows both, ``find_actions`` only the description.
* ``data`` (reads): how the page answers a model as data instead of page text: ``'json'``, ``'csv'`` (rows as
  JSON), ``'jsonl'`` (lines as JSON), ``'image'`` (an image: MCP image content) or ``'link'`` (the address to open
  signed in, e.g. a printable poster).
* ``audience``: who sees the tool / page: ``all`` (default for console and Studio-plan pages, the views' own checks
  still apply), ``studio`` (Studio access), ``staff`` (diagnostics, prospects, Studio reports), ``superuser``.
"""

import inspect
import re
from dataclasses import dataclass, field
from functools import lru_cache

from django import forms
from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver

# Never registered, refused by read_page, whatever the request: account security, sign-out, the admin.
OFF_LIMITS_PREFIXES = ('/accounts/', '/console/account/', '/console/signup/', '/console/agent/', '/console/assistant/')


def off_limits(path):
    admin = '/' + settings.ADMIN_URL_PATH
    return path.startswith(OFF_LIMITS_PREFIXES) or path.startswith(admin) or path.startswith('/admin/') \
        or '/logout' in path


# Console URL names the agent never uses, with the reason (the coverage test reads this).
EXCLUDED = {
    'console:signup': 'Off-limits: creating accounts (and the agent only runs for signed-in people).',
    'console:account': 'Off-limits: account security (email, password, passkeys, two-factor, recovery codes).',
    'console:service_worker': 'A static script for the browser, no content.',
    'console:walkthrough_skip': 'The chat\'s own "Skip" on the first-run walkthrough (a person\'s choice, no content).',
    'console:chat_state': 'The chat\'s own open / close, remembered for the next page (a person\'s choice, no content; '
                          'set_chat_default is the action for the default view).',
    'console:manifest': 'The web app manifest, no content.',
    'console:log': "log.js posts the page's own script errors and failed fetches there; never a person or the agent.",
    'console:stripe_webhook': "Stripe's own server calls it (signed); never a person or the agent.",
    'platform:deploy_hook': 'The deploy workflow calls it when a deploy fails (signed); never a person or the agent.',
    'studio:version_preview': 'Redirects to a signed preview link on the sites host (outside the console).',
    'platform:architecture_trace_json': "JSON of one node's paths in the connection graph for the diagrams; "
                                        'platform_graph_trace reads the same page and MCP has the trace tool.',
    'platform:architecture_screen_image': 'An image (one captured app or console screenshot); platform_graph_screens '
                                          'lists the same screen with its elements.',
    'platform:architecture_elements_json': 'JSON export of the captured screens and their element boxes for tools; '
                                           'platform_graph_screens reads the same data.',
    'platform:architecture_roots_json': "JSON of every graph node's 3D position and the edges for the Roots view's "
                                        'canvas; platform_graph_roots reads the same page and MCP has the trace tool.',
    'platform:architecture_changes_json': "JSON of the Roots view's diff overlay; platform_graph_changes reads the "
                                          'same changes and MCP trace has mode diff.',
    'platform:architecture_usage_json': "JSON of an API node's readers and usage for the Roots side panel; the Trace "
                                        'page shows the same and MCP deprecation_check takes the node.',
    'console:place_search': 'Address search for the location form\'s Find button (JSON); the agent fills addresses itself.',
    'console:location_fill': 'Suggestions for the location form from a website (JSON, saves nothing; the person reviews).',
    'console:event_theme_css': 'JSON the page reads to swap its colours in place; event_theme_page shows the same theme.',
    'console:assistant': 'Ask Attnd\'s own full-screen chat page: the agent never drives itself.',
    'agent:start': 'Ask Attnd\'s own endpoints: the agent never drives itself.',
    'agent:runs': 'Ask Attnd\'s own endpoints.',
    'agent:run': 'Ask Attnd\'s own endpoints.',
    'agent:confirm': 'Ask Attnd\'s own endpoints (only the person\'s click confirms).',
    'agent:cancel': 'Ask Attnd\'s own endpoints.',
    'agent:reply': 'Ask Attnd\'s own endpoints.',
    'agent:stop': 'Ask Attnd\'s own endpoints.',
    'agent:undo': 'Ask Attnd\'s own endpoints.',
    'agent:feedback': 'Ask Attnd\'s own endpoints (the person\'s 👍 / 👎).',
    'agent:contact': 'Ask Attnd\'s own endpoints (the person writes to the Attnd team themselves).',
    'agent:proposal_apply': 'Ask Attnd\'s own endpoints (only the person\'s Apply on a change preview).',
    'agent:attach': 'Ask Attnd\'s own endpoints.',
    'agent:component_render': 'Ask Attnd\'s own endpoints (the chat\'s components).',
    'agent:component_batch': 'Ask Attnd\'s own endpoints (several components in one request).',
    'agent:component_pick': 'Ask Attnd\'s own endpoints (the chat\'s components).',
    'agent:component_act': 'Ask Attnd\'s own endpoints (only the person\'s click confirms).',
    'agent:mcp_sessions': 'Ask Attnd\'s own endpoints (the history sheet\'s Claude side; Connected apps has a read).',
    'agent:mcp_session': 'Ask Attnd\'s own endpoints (one Claude session in the chat; platform_connected_app_session reads it).',
    'mcp:confirm': 'Where the person confirms a change an MCP client asked for: only their click confirms.',
    'books:receipt': "An expense's receipt file (an image or PDF) for the person's browser; the books page links it and "
                     'edit_expense replaces it.',
}

# Console views whose source handles POST but that have no write action, with the reason.
POST_EXCLUDED = {
    'console:signup': EXCLUDED['console:signup'],
    'console:account': EXCLUDED['console:account'],
    'console:location_fill': EXCLUDED['console:location_fill'],
    'console:walkthrough_skip': EXCLUDED['console:walkthrough_skip'],
    'console:chat_state': EXCLUDED['console:chat_state'],
    'console:stripe_webhook': EXCLUDED['console:stripe_webhook'],
    'platform:deploy_hook': EXCLUDED['platform:deploy_hook'],
    'console:log': EXCLUDED['console:log'],
    'mcp:confirm': EXCLUDED['mcp:confirm'],
}

NAMESPACE_AUDIENCE = {'diagnostics': 'staff', 'prospects': 'staff', 'studio': 'studio', 'credit': 'staff',
                      'platform': 'superuser', 'books': 'superuser'}
URL_AUDIENCE = {'studio:reports': 'staff', 'console:admin_usage': 'superuser', 'console:event_paid': 'staff'}
# Event pages that also need a platform permission (the view checks it too).
URL_PERMISSION = {'console:admin_usage': 'events.view_all_usage', 'console:event_paid': 'events.mark_event_paid'}

# Writes that end in the same state however often they run with the same arguments (set a value, not add one).
IDEMPOTENT_PREFIXES = ('edit_', 'save_', 'set_', 'align_', 'geocode_', 'mark_', 'dismiss_', 'publish_', 'unpublish_')
TOOL_NAME_RE = re.compile(r'^[a-z][a-z0-9_]{2,63}$')
MAX_ENUM = 40


ASK = ('never', 'page', 'always')
TIERS = ('core', 'catalog', 'off')
DATA_KINDS = ('json', 'csv', 'jsonl', 'image', 'link')


@dataclass
class Action:
    name: str
    description: str
    kind: str = 'write'
    ask: str = None  # never | page | always (None: from the aliases below)
    confirm: bool = False  # alias of ask='always'
    page_confirm: bool = False  # alias of ask='page'
    reauth: bool = False  # always-ask, and the person signed in within 20 minutes (console/recent_auth.py)
    idempotent: bool = None  # None: from the name (IDEMPOTENT_PREFIXES)
    exposure: object = None  # 'core' | 'off' | {'mcp': …, 'chat': …} (None: from `mcp`)
    example: dict = None  # arguments that run it on the DEMO event (agent/examples.py: '$event'… name its objects)
    no_example: str = ''  # writes: why it has no example (what the DEMO fixture can't give it), instead of one
    help: str = ''  # the longer text after `description` (which stays at most 130 characters)
    off_reason: str = ''  # why exposure is 'off' on a surface (required then)
    data: str = ''  # reads: '' (page text) | 'json' | 'csv' | 'image' | 'link'
    summary: object = None  # callable(ctx) -> str, the confirm card's text
    form: object = None  # a Django form class
    prefix: str = ''
    fixed: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)  # name -> JSON schema (hand-written parameters)
    build: object = None  # callable(args, ctx) -> dict of POST data
    file_params: dict = field(default_factory=dict)  # param (attachment ids) -> POST file field name
    url_name: str = ''
    prefill: object = False
    json: bool = False
    returns_page: bool = False  # a 200 page (not a redirect) is the answer (e.g. a retrace)
    audience: str = ''  # a label for tests and areas; who may see it is `permission`
    permission: str = ''  # the permission it needs (default: what its view declares, attnd.permissions)
    exclude_fields: tuple = ()
    title: str = ''  # what the step list says ("Edited a location")
    mcp: bool = False  # alias of exposure='core': offered to MCP clients as a tool of its own
    # Filled in by the registry:
    view: object = None
    route: str = ''
    kwargs: tuple = ()  # URL kwargs in order, with their converter type: (('event_id', 'int'), ...)

    def __post_init__(self):
        """One declaration: `ask` and its aliases agree, and the defaults are filled in (idempotent's name rule,
        exposure from `mcp`)."""
        if self.kind not in ('read', 'write'):
            raise ValueError('kind must be read or write')
        if self.confirm and self.page_confirm:
            raise ValueError('confirm already asks everywhere; page_confirm is for actions the agent runs directly')
        alias = 'always' if self.confirm else 'page' if self.page_confirm else None
        if self.ask is None:
            self.ask = alias or 'never'
        elif self.ask not in ASK:
            raise ValueError(f'ask must be one of {ASK}')
        elif alias and alias != self.ask:
            raise ValueError(f'{self.name}: ask={self.ask!r} disagrees with confirm / page_confirm')
        self.confirm, self.page_confirm = self.ask == 'always', self.ask == 'page'
        if self.kind == 'read' and self.ask != 'never':
            raise ValueError('reads never need a confirmation')
        if self.reauth and self.ask != 'always':
            raise ValueError(f'{self.name}: reauth is checked when the person confirms: it needs ask="always"')
        if self.example is not None and self.no_example:
            raise ValueError(f'{self.name}: an example, or no_example with the reason, not both')
        if self.idempotent is None:
            self.idempotent = self.kind == 'read' or self.name.startswith(IDEMPOTENT_PREFIXES)
        if self.data and (self.kind != 'read' or self.data not in DATA_KINDS):
            raise ValueError(f'{self.name}: data= is for reads, one of {DATA_KINDS}')
        exposure = self.exposure
        if exposure is None:
            exposure = {'mcp': 'core' if self.mcp else 'catalog'}
        elif isinstance(exposure, str):
            exposure = {'mcp': exposure}
        exposure = dict(exposure)
        for surface, tier in exposure.items():
            if surface not in ('mcp', 'chat') or tier not in TIERS:
                raise ValueError(f'{self.name}: exposure {surface}={tier!r}')
        if self.mcp and exposure.get('mcp') != 'core':
            raise ValueError(f'{self.name}: mcp=True disagrees with exposure')
        if 'off' in exposure.values() and not self.off_reason:
            raise ValueError(f'{self.name}: exposure off needs off_reason (why no model may reach it)')
        self.exposure = exposure
        self.mcp = exposure.get('mcp') == 'core'

    @property
    def is_write(self):
        return self.kind == 'write'

    def label(self):
        return self.title or self.name.replace('_', ' ').capitalize()


def agent_action(name, description, kind='write', confirm=False, summary=None, **options):
    """Register a console view with Ask Attnd. Stack it (outermost) once per tool / readable page."""
    spec = Action(name=name, description=description, kind=kind, confirm=confirm, summary=summary, **options)

    def decorator(view):
        actions = view.__dict__.setdefault('_agent_actions', [])
        actions.insert(0, spec)  # decorators apply bottom-up; keep source order
        return view
    return decorator


# ---------------------------------------------------------------------------
# Function reads (@capability)
# ---------------------------------------------------------------------------

@dataclass
class Read:
    """A read that is a function, not a console page: business feeds, the logs, the prospects pipeline, named card
    sets. Declared with ``@capability`` (data) or ``cards()`` (a fixed set of components) in an app's ``reads.py``;
    the chat, MCP and the gateway run it as the person (docs/web/capabilities.md)."""
    name: str
    description: str  # at most 130 characters; the rest goes in `help`
    permission: str = ''  # attnd.permissions (a card set: its first component's when empty)
    params: dict = None  # the JSON schema of its arguments
    fn: object = None  # (user, args) -> data
    title: str = ''
    help: str = ''
    area: str = ''
    exposure: object = None  # 'core' | 'catalog' | 'off' or {'mcp': …, 'chat': …} (default: catalog)
    off_reason: str = ''
    example: dict = None
    data: bool = True  # the answer is JSON (a dict); False: text
    cards: object = None  # (args) -> [(component, [id sets])]: drawn as cards (MCP Apps, the chat's show)
    card: str = ''  # the component the card set opens with (its title and permission)

    def __post_init__(self):
        if not TOOL_NAME_RE.match(self.name):
            raise RegistryError(f'{self.name}: tool names are lower_snake_case')
        self.params = self.params or {'type': 'object', 'additionalProperties': False, 'properties': {}}
        exposure = self.exposure or 'catalog'
        exposure = dict({'mcp': exposure} if isinstance(exposure, str) else exposure)
        for surface, tier in exposure.items():
            if surface not in ('mcp', 'chat') or tier not in TIERS:
                raise ValueError(f'{self.name}: exposure {surface}={tier!r}')
        if 'off' in exposure.values() and not self.off_reason:
            raise ValueError(f'{self.name}: exposure off needs off_reason (why no model may reach it)')
        self.exposure = exposure

    def label(self):
        return self.title or self.name.replace('_', ' ').capitalize()

    def definition(self):
        """The tool definition (MCP's keys) with the whole text."""
        return {'name': self.name, 'description': ' '.join(p for p in (self.description, self.help) if p),
                'inputSchema': self.params}


FUNCTIONS = {}


def capability(name, description, permission, params=None, **options):
    """Register a function read: ``fn(user, args)`` returns JSON data (``data=False``: text). The function checks the
    objects it reads as the views do; `permission` says who may list it."""
    def decorator(fn):
        _add(Read(name=name, description=description, permission=permission, params=params, fn=fn, **options))
        return fn
    return decorator


def cards(name, description, card, parts, params=None, **options):
    """Register a named set of console components as a read: ``parts(args)`` → [(component, [id sets])]."""
    _add(Read(name=name, description=description, params=params, cards=parts, card=card, **options))


def _add(read):
    if read.name in FUNCTIONS and FUNCTIONS[read.name].fn is not read.fn:
        raise RegistryError(f'{read.name}: registered twice')
    FUNCTIONS[read.name] = read


@lru_cache(maxsize=1)
def function_reads():
    """{name: Read} from every app's ``reads.py`` (imported here, like admin.py: no app imports another's reads)."""
    from django.utils.module_loading import autodiscover_modules
    autodiscover_modules('reads')
    out = dict(sorted(FUNCTIONS.items()))
    for read in out.values():
        if read.cards and not read.permission:
            from console import components as C
            read.permission = C.get(read.card).permission
    return out


def call_function(user, name, args):
    """Run a function read as this person: its data, {'error': …} when they may not, or None when there is none."""
    read = function_reads().get(name)
    if read is None or read.fn is None:
        return None
    if not allowed(read, user):
        return {'error': 'Not available to you.'}
    return read.fn(user, args if isinstance(args, dict) else {})


def function_definitions(user):
    """The function reads this person may list, as tool definitions (name, description, inputSchema)."""
    return [r.definition() for r in function_reads().values() if r.fn is not None and allowed(r, user)]


# ---------------------------------------------------------------------------
# Building the registry from the URL conf
# ---------------------------------------------------------------------------

def walk(patterns=None, prefix='', namespace=None):
    """(route, 'ns:name', URLPattern) for every URL pattern, with its full route."""
    if patterns is None:
        patterns = get_resolver().url_patterns
    for p in patterns:
        if isinstance(p, URLResolver):
            ns = p.namespace or namespace
            yield from walk(p.url_patterns, prefix + str(p.pattern), ns)
        elif isinstance(p, URLPattern):
            name = f'{namespace}:{p.name}' if namespace and p.name else (p.name or '')
            yield prefix + str(p.pattern), name, p


def console_patterns():
    return [(route, name, p) for route, name, p in walk() if route.startswith('console/')]


CONVERTER_RE = re.compile(r'<(?:(?P<conv>[a-z]+):)?(?P<name>\w+)>')


def _kwargs(route):
    return tuple((m.group('name'), m.group('conv') or 'str') for m in CONVERTER_RE.finditer(route))


def _audience(spec, url_name):
    if spec.audience:
        return spec.audience
    if url_name in URL_AUDIENCE:
        return URL_AUDIENCE[url_name]
    return NAMESPACE_AUDIENCE.get(url_name.split(':')[0], 'all')


class RegistryError(Exception):
    pass


@lru_cache(maxsize=1)
def registry():
    """{'writes': {tool name: Action}, 'reads': {url name: Action}} built from the URL conf."""
    writes, reads = {}, {}
    by_view = {}
    for route, name, pattern in console_patterns():
        by_view.setdefault(id(pattern.callback), []).append((route, name, pattern))
    for route, name, pattern in console_patterns():
        for spec in getattr(pattern.callback, '_agent_actions', []):
            routes = by_view[id(pattern.callback)]
            if spec.url_name:
                if spec.url_name != name:
                    if spec.url_name not in {n for _, n, _ in routes}:
                        raise RegistryError(f'{spec.name}: {spec.url_name} is not a URL of this view')
                    continue
            elif len(routes) > 1:
                raise RegistryError(f'{spec.name}: this view has several URLs; pass url_name')
            if off_limits('/' + route):
                raise RegistryError(f'{spec.name}: /{route} is off-limits to the agent')
            action = Action(**{**spec.__dict__})
            action.url_name, action.route, action.view = name, route, pattern.callback
            action.kwargs = _kwargs(route)
            action.audience = _audience(spec, name)
            from attnd.permissions import declared
            action.permission = spec.permission or URL_PERMISSION.get(name) or declared(pattern.callback) or ''
            if action.kind == 'read':
                reads.setdefault(name, action)
            else:
                if not TOOL_NAME_RE.match(action.name):
                    raise RegistryError(f'{action.name}: tool names are lower_snake_case')
                if action.name in writes or action.name in RESERVED_TOOLS:
                    raise RegistryError(f'{action.name}: registered twice')
                writes[action.name] = action
    return {'writes': writes, 'reads': reads}


RESERVED_TOOLS = {'search_everything', 'remember', 'propose_changes', 'read_page', 'list_pages', 'list_events', 'search_events', 'ask_user', 'finish', 'show',
                  'get_component'}


def allowed(action, user):
    """May this user see this tool or page at all? (The view still decides what they may do.) The one listing rule
    for every capability (attnd.permissions.listable)."""
    from attnd.permissions import listable
    return listable(user, action.permission)


def writes_for(user):
    return {name: a for name, a in registry()['writes'].items() if allowed(a, user)}


def reads_for(user):
    return {name: a for name, a in registry()['reads'].items() if allowed(a, user)}


def handles_post(view):
    """True when a view's source reads POST data (used by the coverage test)."""
    try:
        source = inspect.getsource(inspect.unwrap(view))
    except (OSError, TypeError):  # Not logged: no source for built-in or wrapped views (coverage test only)
        return False
    return 'POST' in source or 'require_POST' in source


# ---------------------------------------------------------------------------
# Tool schemas
# ---------------------------------------------------------------------------

def _nullable(schema):
    schema = dict(schema)
    kind = schema.get('type')
    schema['type'] = [kind, 'null'] if isinstance(kind, str) else [*kind, 'null']
    if 'enum' in schema:
        schema['enum'] = [*schema['enum'], None]
    return schema


def _text(*parts, limit=130):  # (tool schemas go into every model call: short)
    text = ' '.join(str(p).strip() for p in parts if p and str(p).strip())
    text = re.sub(r'\s+', ' ', text)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def field_schema(name, f):
    """JSON schema for one Django form field (without null; the caller adds it)."""
    label = str(f.label or name.replace('_', ' ').capitalize())
    desc = _text(f'{label}: {f.help_text}' if f.help_text else label)
    if isinstance(f, (forms.FileField,)):
        return {'type': 'string', 'description': _text(desc, '(the id of a file the person attached, see ATTACHMENTS)')}
    if isinstance(f, forms.BooleanField):
        return {'type': 'boolean', 'description': desc}
    if isinstance(f, forms.ModelMultipleChoiceField):
        return {'type': 'array', 'items': {'type': 'integer'},
                'description': _text(desc, f'(ids of {f.queryset.model._meta.verbose_name_plural})')}
    if isinstance(f, forms.ModelChoiceField):
        none = '; 0 = none' if not f.required else ''
        return {'type': 'integer', 'description': _text(desc, f'(id of a {f.queryset.model._meta.verbose_name}{none})')}
    if isinstance(f, forms.MultipleChoiceField):
        values = [str(v) for v, _ in f.choices if str(v) != '']
        return {'type': 'array', 'items': {'type': 'string', 'enum': values}, 'description': desc}
    if isinstance(f, forms.ChoiceField):
        values = [str(v) for v, _ in f.choices]
        if len(values) <= MAX_ENUM:
            labels = '; '.join(f'{v or "(empty)"} = {lbl}' for v, lbl in f.choices if str(lbl) != str(v))
            return {'type': 'string', 'enum': values, 'description': _text(desc, labels, limit=220)}
        example = values[min(len(values) - 1, 3)]
        return {'type': 'string', 'description': _text(desc, f'(one of {len(values)} values, e.g. {example})')}
    if isinstance(f, forms.DateTimeField):
        return {'type': 'string', 'description': _text(desc, "(the event's local time, YYYY-MM-DDTHH:MM)")}
    if isinstance(f, forms.DateField):
        return {'type': 'string', 'description': _text(desc, '(YYYY-MM-DD)')}
    if isinstance(f, (forms.DecimalField, forms.FloatField)):  # (before IntegerField: they subclass it)
        return {'type': 'number', 'description': desc}
    if isinstance(f, forms.IntegerField):
        return {'type': 'integer', 'description': desc}
    return {'type': 'string', 'description': _text(desc, '(max %d characters)' % f.max_length
                                                    if getattr(f, 'max_length', None) else '')}


def form_fields(form_class):
    """The form's fields, from an unbound instance (forms add fields in __init__), else its base fields."""
    try:
        return dict(form_class().fields)
    except Exception:  # Not logged: forms that need arguments fall back to their base fields
        return dict(form_class.base_fields)


def form_field_names(action):
    if not action.form:
        return []
    return [n for n in form_fields(action.form) if n not in action.exclude_fields and n not in action.fixed]


def tool_schema(action):
    """A strict function schema: every property required, optional ones nullable (null = keep / leave empty)."""
    props = {}
    for name, conv in action.kwargs:
        props[name] = {'type': 'integer' if conv == 'int' else 'string',
                       'description': f'{name.replace("_", " ")} (from the page URL or list_pages)'}
    if action.form:
        fields_ = form_fields(action.form)
        for name in form_field_names(action):
            f = fields_[name]
            schema = field_schema(name, f)
            if f.required and not action.prefill:
                schema['description'] = _text(schema.get('description'), '(required)', limit=420)
            props[name] = _nullable(schema)
    for name, schema in action.params.items():
        props[name] = schema
    return {'type': 'object', 'additionalProperties': False, 'required': list(props), 'properties': props}


def tool_definition(action):
    description = ' '.join(p for p in (action.description, action.help) if p)
    if action.ask == 'always':
        description += ' Always asks the person to confirm first.'
    return {'name': action.name, 'description': description, 'parameters': tool_schema(action), 'strict': True}


def param(kind, description, enum=None, nullable=False, items=None):
    """A hand-written parameter schema for `params`."""
    schema = {'type': kind, 'description': description}
    if enum is not None:
        schema['enum'] = list(enum)
    if items is not None:
        schema['items'] = items
    return _nullable(schema) if nullable else schema
