"""attnd-web's own architecture rules: the Django-aware matchers scripts/arch/check.py runs (`matcher = "django:<name>"`
in docs/arch.toml; docs/system/architecture-checks.md). Each takes (rule, ctx) and yields (file, line, message); the
rule's options are `rule.opt(...)`. They read the live URLconf, the Ask Attnd registry, the component registry and the
design bundles, so they only run with Django set up (the engine does that)."""
import inspect
import io
import os
import re
from pathlib import Path

from django.conf import settings

ROOT = Path(settings.BASE_DIR)


def _where(obj):
    """(repo-relative file, line) of a function / class, or ('', 0)."""
    try:
        obj = inspect.unwrap(getattr(obj, 'view_class', None) or getattr(obj, 'cls', None) or obj)
        path = Path(inspect.getsourcefile(obj)).resolve()
        line = inspect.getsourcelines(obj)[1]
        return path.relative_to(ROOT.resolve()).as_posix(), line
    except (TypeError, OSError, ValueError):  # Not logged: built-in or outside the repo; the finding has no file
        return '', 0


def _url_patterns():
    from django.urls import URLPattern, URLResolver, get_resolver

    def walk(patterns, prefix='', namespaces=()):
        for p in patterns:
            if isinstance(p, URLResolver):
                yield from walk(p.url_patterns, prefix + str(p.pattern),
                                namespaces + ((p.namespace,) if p.namespace else ()))
            elif isinstance(p, URLPattern):
                yield prefix + str(p.pattern), ':'.join(namespaces + (p.name or '',)), namespaces, p

    from attnd import permissions as P
    return [(route, name, p) for route, name, ns, p in walk(get_resolver().url_patterns)
            if not P.UNCHECKED_NAMESPACES & set(ns)]


# --- permissions ---------------------------------------------------------------------------------------------------

def views_declare_permission(rule, ctx):
    """Every URL pattern's view declares its permission (DeclaredPermissionMiddleware refuses it at runtime anyway)."""
    from attnd import permissions as P
    for route, name, p in _url_patterns():
        if P.declared(p.callback) is None:
            yield (*_where(p.callback), f'{name or route} (/{route}) declares no permission')


def event_routes_per_event_permission(rule, ctx):
    """A view whose URL names an event declares a per-event permission (or is listed in `own_check`)."""
    from attnd import permissions as P
    own = set(rule.opt('own_check', {}))
    for route, name, p in _url_patterns():
        perm = P.declared(p.callback)
        if '<int:event_id>' in route and name not in own and perm not in (P.PUBLIC, None) and perm not in P.EVENT_PERMS:
            yield (*_where(p.callback), f'{name}: names an event but declares {perm}, not a per-event permission')


def components_declare_permission(rule, ctx):
    from console import components as C
    for name, comp in C.registry().items():
        if not comp.permission:
            yield (*_where(comp.data), f'component {name} declares no permission')


def agent_actions_declare_permission(rule, ctx):
    from agent import registry
    from attnd import permissions as P
    reg = registry.registry()
    for a in list(reg['writes'].values()) + list(reg['reads'].values()):
        if not a.permission or a.permission == P.PUBLIC:
            yield (*_where(a.view), f'Ask Attnd action {a.name} has no permission (or a public one)')


# --- Ask Attnd -----------------------------------------------------------------------------------------------------

def console_urls_registered(rule, ctx):
    """Every console URL is an Ask Attnd read and/or write, or in agent/registry.py EXCLUDED with a reason."""
    from agent import registry
    reg = registry.registry()
    reads = set(reg['reads'])
    writes = {a.url_name for a in reg['writes'].values()}
    names = set()
    for route, name, pattern in registry.console_patterns():
        names.add(name)
        if name in registry.EXCLUDED:
            continue
        where = _where(pattern.callback)
        if name not in reads and name not in writes:
            yield (*where, f'{name} (/{route}) is neither registered (@agent_action) nor EXCLUDED')
        elif registry.handles_post(pattern.callback) and name not in writes and name not in registry.POST_EXCLUDED:
            yield (*where, f'{name} (/{route}) handles POST but has no write action')
    for name in sorted(set(registry.EXCLUDED) - names):
        yield 'agent/registry.py', 0, f'EXCLUDED names {name}, which is no console URL any more'
    for name, reason in registry.EXCLUDED.items():
        if len(reason) <= 15:
            yield 'agent/registry.py', 0, f'EXCLUDED {name}: give a real reason'
    for name in rule.opt('must_read', []):
        if name not in reads:
            yield 'agent/registry.py', 0, f'{name}: this page must be readable by Ask Attnd'


def always_ask_pin(rule, ctx):
    """The always-ask set (ask='always') is exactly `actions` in docs/arch.toml; moving one is a
    deliberate diff."""
    from agent import registry
    writes = registry.registry()['writes']
    pinned = rule.opt('actions', {})
    actual = {n for n, a in writes.items() if a.ask == 'always'}
    for name in sorted(actual - set(pinned)):
        yield (*_where(writes[name].view), f'{name} always asks (ask="always") but is not in the pinned set')
    for name in sorted(set(pinned) - actual):
        if name in writes:
            yield (*_where(writes[name].view), f'{name} is pinned as always-ask but runs without asking')
        else:
            yield 'docs/arch.toml', 0, f'the pinned always-ask action {name} no longer exists'
    for name in rule.opt('run_directly', []):
        if name in writes and writes[name].ask == 'always':
            yield (*_where(writes[name].view), f'{name} should run directly (undoable, inside Attnd) but asks')
    for n, a in writes.items():
        if a.reauth and a.ask != 'always':
            yield (*_where(a.view), f'{n}: reauth is checked when the person confirms: it needs ask="always"')


def data_confirm_declared(rule, ctx):
    """Buttons the UI guards with data-confirm belong to an action that asks (always) or whose page asks (page). An
    action button that names its capability ({% action_button … capability=… %}, a {% submit_button %} of an
    {% action_form … capability=… %} or with its own) is checked when it renders (console/action_buttons.py: the
    registry decides whether it asks); a raw data-confirm button is mapped in `buttons`: (template, a text near it) →
    action."""
    from agent import registry
    expected = {(b['template'], b.get('near', '')): b['action'] for b in rule.opt('buttons', [])}
    skip = set(rule.opt('skip_templates', {}))
    writes = registry.registry()['writes']
    tag = re.compile(r'\{%\s*(?:action_button|submit_button)\b(?:[^%]|%(?!\}))*?\bconfirm=(?:[^%]|%(?!\}))*%\}')
    for path in sorted(ROOT.glob('*/templates/**/*.html')):
        if '.venv' in path.parts:
            continue
        rel = '/'.join(path.parts[path.parts.index('templates') + 1:])
        if rel in skip:
            continue
        text = path.read_text()
        file = path.relative_to(ROOT).as_posix()
        forms = [(m.start(), text.find('{% endaction_form', m.end()), 'capability=' in m.group(0))
                 for m in re.finditer(r'\{%\s*action_form\b(?:[^%]|%(?!\}))*%\}', text)]
        found = [(m, None) for m in re.finditer(r'data-confirm=', text)]
        for m in tag.finditer(text):
            inside = any(start < m.start() < end and named for start, end, named in forms)
            if 'capability=' in m.group(0) or inside:
                continue  # checked as it renders
            found.append((m, None))
        for match, name in sorted(found, key=lambda f: f[0].start()):
            line = text.count('\n', 0, match.start()) + 1
            form_start = max(text.rfind('<form', 0, match.start()), text.rfind('{% action_form', 0, match.start()))
            chunk = text[form_start:match.end() + 200]
            key = next(((tpl, k) for (tpl, k) in expected if tpl == rel and k and k in chunk), (rel, ''))
            if key not in expected:
                yield file, line, 'a confirm button no action declares: name its capability (capability="…" on the ' \
                                  'action button or its action_form) or add it to `buttons`, and declare its action ' \
                                  'ask="always" or ask="page"'
                continue
            name = expected[key]
            action = writes.get(name)
            if action is None:
                yield file, line, f'{name} is no write action'
            elif action.ask == 'never':
                yield file, line, f'{name} has a confirm button but never asks (ask="always" or "page")'


_TAG = re.compile(r'\{%\s*(action_button|action_form)\b((?:[^%]|%(?!\}))*)%\}')


def _tag_bits(body):
    """The positional arguments and options of a template tag's body (quotes kept together)."""
    import shlex
    try:
        bits = shlex.split(body, posix=False)
    except ValueError:  # Not logged: an unbalanced quote; the rule then reads it as one argument
        bits = [body]
    args = [b for b in bits if not re.match(r'^[a-z_]+=', b)]
    opts = dict(b.split('=', 1) for b in bits if re.match(r'^[a-z_]+=', b))
    return args, opts


def console_buttons_declare_capability(rule, ctx):
    """Every {% action_button %} / {% action_form %} that POSTs to a console URL names its capability (capability=),
    so its address, fixed values and confirm dialog come from the registry (console/action_buttons.py). Exempt: GET
    forms, tags posting outside /console/ (a named route elsewhere: sign-out), a form whose every submit button names
    its own capability (a bulk selection), and `skip_templates` (sign-in and account pages: off-limits, no
    capabilities)."""
    from agent import registry
    routes = {name: route for route, name, _ in registry.walk() if name}
    skip = set(rule.opt('skip_templates', {}))
    for path in sorted(ROOT.glob('*/templates/**/*.html')):
        if '.venv' in path.parts:
            continue
        rel = '/'.join(path.parts[path.parts.index('templates') + 1:])
        if rel in skip:
            continue
        text = path.read_text()
        for m in _TAG.finditer(text):
            kind, (args, opts) = m.group(1), _tag_bits(m.group(2))
            if 'capability' in opts or opts.get('method', '').strip('"\'') == 'get':
                continue
            route = args[1 if kind == 'action_button' else 0] if len(args) > (1 if kind == 'action_button' else 0) \
                else ''
            route = route.strip('"\'') if route[:1] in '"\'' else ''
            if route and route in routes and not routes[route].startswith('console/'):
                continue  # posts outside the console (a sign-out)
            if kind == 'action_form':
                end = text.find('{% endaction_form', m.end())
                submits = re.findall(r'\{%\s*submit_button\b((?:[^%]|%(?!\}))*)%\}', text[m.end():end])
                if submits and all('capability=' in b for b in submits):
                    continue
            line = text.count('\n', 0, m.start()) + 1
            yield (path.relative_to(ROOT).as_posix(), line,
                   f'{{% {kind} %}} posts to a console URL without capability="<write>" (the registry gives its URL, '
                   'fixed values and confirm)')


# --- components and parity -----------------------------------------------------------------------------------------

def components_drawn_by_page(rule, ctx):
    """Every component is drawn by some page template, or says why not (chat_only=<why>)."""
    from console import components as C
    used = set()
    for path in ROOT.glob('*/templates/**/*.html'):
        if '/components/' in str(path) or '.venv' in path.parts:
            continue
        used |= set(re.findall(r'\{% component "([a-z_]+)"', path.read_text()))
    reg = C.registry()
    for name, comp in reg.items():
        if name in used or any(name in C.get(p).parts for p in used if p in reg) or comp.chat_only:
            continue
        yield (*_where(comp.data), f'component {name} is drawn by no page (use it on its page, or set '
                                   'chat_only=<why>)')


def console_parity(rule, ctx):
    """Page ↔ chat parity (console/parity.py) on the DEMO event at a fixed moment; UPDATE_PARITY=1 rewrites
    docs/web/parity.md. Needs a database (the engine makes a throwaway one)."""
    import datetime as dt
    from unittest import mock

    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.test import override_settings

    from console import components as C
    from console import parity
    from console.testing import TwoFactorClient
    from events.models import Event

    doc = ROOT / 'docs' / 'web' / 'parity.md'
    fixed = dt.datetime(2026, 11, 14, 22, 0, tzinfo=dt.UTC)  # the pages show now / next: one fixed moment
    import logging
    logging.disable(logging.WARNING)  # the pages' request log lines are noise here
    with mock.patch('django.utils.timezone.now', return_value=fixed), override_settings(SITE_URL='https://attnd.app'):
        user = User.objects.filter(username='arch-parity').first() or User.objects.create_user(
            'arch-parity', 'arch-parity@example.com', 'pw', is_staff=True, is_superuser=True)
        event = Event.objects.filter(user=user).first()
        if event is None:
            call_command('load_demo_event', '--owner', 'arch-parity@example.com', '--seed', '7', stdout=io.StringIO())
            event = Event.objects.get(user=user)
        from background.models import JobRun
        if not JobRun.objects.exists():  # one finished job, so Platform → Jobs and a job's page draw their components
            JobRun.objects.create(name='scheduler:covers', status=JobRun.OK, started_at=fixed, finished_at=fixed, ms=40)
        from diagnostics.models import ErrorGroup
        if not ErrorGroup.objects.exists():  # one error group, so its page draws the error_group component
            ErrorGroup.objects.create(fingerprint='p' * 40, source='server', event='server.exception',
                                      title='KeyError: x', first_seen=fixed, last_seen=fixed, count=1)
        from platform_admin.models import Journey
        if not Journey.objects.exists():  # one visitor journey, so a session's page draws journey_timeline
            Journey.objects.create(visitor='varchparity', started_at=fixed, last_at=fixed, landing='/')
        client = TwoFactorClient()
        client.force_login(user)
        try:
            rows = parity.table(user, event, client)
        finally:
            logging.disable(logging.NOTSET)
    for problem in parity.problems(rows):
        yield 'console/parity.py', 0, problem
    tools = {w['tool'] for r in rows for w in r['writes']}
    for name in sorted((set(parity.TOOL_ONLY) | set(parity.SHOWN_WHEN)) - tools):
        yield 'console/parity.py', 0, f'TOOL_ONLY / SHOWN_WHEN names {name}, which is no write tool any more'
    for tool, where in parity.SHOWN_WHEN.items():
        if where.split(':')[0] not in C.registry():
            yield 'console/parity.py', 0, f'SHOWN_WHEN {tool}: no component {where.split(":")[0]}'
    for reason in [*parity.TOOL_ONLY.values(), *parity.SHOWN_WHEN.values(), *parity.BESPOKE.values(),
                   *parity.BESPOKE_AREAS.values()]:
        if len(reason) <= 15:
            yield 'console/parity.py', 0, f'give a real reason: "{reason}"'
    text = parity.markdown(rows)
    if os.environ.get('UPDATE_PARITY'):
        doc.write_text(text)
    elif (doc.read_text() if doc.exists() else '') != text:
        yield 'docs/web/parity.md', 0, 'out of date (UPDATE_PARITY=1 uv run python scripts/arch/check.py --rule ' \
                                       f'{rule.id})'


# --- outside services and docs ---------------------------------------------------------------------------------------

def architecture_drift(rule, ctx):
    """docs/system/architecture.toml names every Django app, outside host, settings env var and push type."""
    from platform_admin import architecture
    for kind, name, where in architecture.drift():
        file = where.split(',')[0].strip().rstrip('/')
        file = file if (ROOT / file).is_file() else ''
        yield file or 'docs/system/architecture.toml', 0, f'{kind} {name} ({where}) is not in docs/system/architecture.toml'


def graph_annotations(rule, ctx):
    """`// graph: reads locations[].context.hours` in the apps (platform_admin/graph_apps.py) must point at an API key
    path of contract/v2.json, a column of our models, or a node of the shipped platform-graph.json; `navigates <page>`
    at a page of platform_admin/screens.json; `element <id>` must be a `<screen>.<element>` id."""
    import json

    from django.apps import apps

    from platform_admin import graph, graph_apps, graph_screens, graph_server
    pages = {p['id'] for p in graph_screens.load_plan()['pages']}
    contract = json.loads((ROOT / 'contract' / 'v2.json').read_text())
    known = set()
    for key, fields in graph_server.contract_fields(contract).items():
        prefix = graph_server.response_prefix(key)
        known |= {f'api:field:{prefix}{path}' for path, _ in fields}
    for model in apps.get_models():
        known.add(f'db:table:{model._meta.db_table}')
        known |= {f'db:column:{model._meta.db_table}.{f.column}' for f in model._meta.concrete_fields}
    shipped = graph.load()
    for repo, folder in (('ios', '../Attnd-iOS'), ('android', '../Attnd-Android')):
        root = (ROOT / folder).resolve()
        cfg = graph_apps.APPS[repo]
        for src in cfg['sources']:
            for path in sorted((root / src).rglob('*' + cfg['ext'])):
                text = path.read_text(encoding='utf-8', errors='replace')
                if 'graph:' not in text:
                    continue
                for line, kind, target in graph_apps.annotations(text):
                    where = f'{folder}/{path.relative_to(root).as_posix()}'
                    if kind == 'element':
                        if not graph_apps.ELEMENT_ID.match(target):
                            yield where, line, f'graph element {target!r} is not a <screen>.<element> id'
                        continue
                    if kind == 'navigates':
                        if target not in pages:
                            yield where, line, f'graph navigates to {target}, which is not a page of ' \
                                'platform_admin/screens.json'
                        continue
                    node = graph_apps.annotation_target(target)
                    if node in known or (shipped is not None and node in shipped.nodes):
                        continue
                    if shipped is None and not node.startswith(('api:field:', 'db:')):
                        continue  # other node ids need the built graph to check
                    yield where, line, f'graph annotation points at {node}, which does not exist'


def data_model_doc_current(rule, ctx):
    from django.core.management import call_command
    from django.core.management.base import CommandError
    try:
        call_command('docs_models', check=True, stdout=io.StringIO())
    except CommandError as e:  # Not logged: reported as a finding
        yield 'docs/web/data-model.md', 0, f'{e}'



def capabilities_doc_current(rule, ctx):
    from django.core.management import call_command
    from django.core.management.base import CommandError
    try:
        call_command('docs_capabilities', check=True, stdout=io.StringIO())
    except CommandError as e:  # Not logged: reported as a finding
        yield 'docs/web/capabilities.md', 0, f'{e} (uv run python manage.py docs_capabilities)'


def capability_exposure(rule, ctx):
    """Unified capabilities (docs/web/capabilities.md): no capability is off without a reason; every MCP tool is a
    capability of the registry (none defined in mcp_server/ by hand); the core list fits its budget; every always-ask
    capability is pinned (always-ask-pin)."""
    import json

    from django.contrib.auth.models import User

    from agent import capabilities as K
    from mcp_server import service
    caps = K.capabilities()
    for name, cap in sorted(caps.items()):
        if any(cap.exposure[s] == 'off' for s in K.SURFACES) and len(cap.off_reason or '') <= 15:
            yield (*_where(getattr(cap.target, 'view', None) or getattr(cap.target, 'fn', None)),
                   f'{name} is off on a surface without a reason (off_reason)')
    superuser = User(username='arch-check', is_superuser=True, is_staff=True, is_active=True)
    defs = service.tools(superuser)
    for d in defs:
        if d['name'] not in caps or caps[d['name']].exposure['mcp'] != 'core':
            yield 'mcp_server/service.py', 0, f'the MCP tool {d["name"]} is not a core capability of the registry'
    for path in sorted((ROOT / 'mcp_server').glob('*.py')):
        if path.name.startswith('tests') or path.name == 'service.py':
            continue
        for i, line in enumerate(path.read_text().splitlines(), 1):
            if "'inputSchema':" in line:
                yield (path.relative_to(ROOT).as_posix(), i,
                       'an MCP tool defined outside the registry: declare it as a capability (agent/capabilities.py)')
    tools, tokens = rule.opt('core_tools', 60), rule.opt('core_tokens', 25000)
    size = len(json.dumps(defs)) // 4
    if len(defs) > tools or size > tokens:
        yield ('agent/capabilities.py', 0, f'the core MCP list is {len(defs)} tools and about {size} tokens (budget '
               f'{tools} / {tokens}): move some to catalog (the gateway reaches them)')
    from agent.tools import tools_for
    loaded = [t for t in tools_for(superuser) if not t.get('defer')]
    tools, tokens = rule.opt('chat_core_tools', 70), rule.opt('chat_core_tokens', 25000)
    size = len(json.dumps(loaded)) // 4
    if len(loaded) > tools or size > tokens:
        yield ('agent/tools.py', 0, f"the chat's loaded tools are {len(loaded)} and about {size} tokens (budget "
               f'{tools} / {tokens}): move some to catalog (tool search finds them)')
    import tomllib
    rules = tomllib.loads((ROOT / 'docs' / 'arch.toml').read_text())['rule']
    pinned = set(next(r for r in rules if r['id'] == 'always-ask-pin').get('actions', {}))
    for name, cap in sorted(caps.items()):
        if cap.ask == 'always' and name not in pinned:
            yield 'docs/arch.toml', 0, f'{name} always asks but is not pinned (always-ask-pin)'


def writes_declare_example(rule, ctx):
    """Every write declares example= (arguments that run it on the DEMO event), so describe_action can show one and
    the contract test runs it from every origin, or no_example= with the reason (docs/web/capabilities.md)."""
    from agent import registry
    for name, action in sorted(registry.registry()['writes'].items()):
        if action.example is None and len(action.no_example or '') <= 15:
            yield (*_where(action.view), f'{name} has no example= (arguments for the DEMO event) or no_example= '
                                         'with the reason')


# --- the design system (CSS) ---------------------------------------------------------------------------------------

def _sheets():
    from design import bundles
    names = sorted(set(bundles.LAYERS) | {n for b in bundles.BUNDLES.values() for n in b} | set(bundles.EXTRAS.values()))
    out = []
    for name in names:
        path = Path(bundles.source_path(name)).resolve()
        out.append((name, path.relative_to(ROOT.resolve()).as_posix(), path.read_text()))
    return out


TOKENS = 'design/static/design/tokens.css'


def css_root_tokens_only(rule, ctx):
    for name, rel, text in _sheets():
        if rel != TOKENS and ':root' in text:
            yield rel, text[:text.index(':root')].count('\n') + 1, f'{name} sets tokens on :root (only tokens.css does)'


def css_literal_colours(rule, ctx):
    colour = re.compile(r'#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(')
    for name, rel, text in _sheets():
        if rel == TOKENS:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if colour.search(line) and 'mask' not in line:
                yield rel, n, f'a literal colour: {line.strip()[:80]}'


def css_vars_defined(rule, ctx):
    sheets = _sheets()
    defined, prefixes = set(), set()
    for _, _, text in sheets:
        defined |= set(re.findall(r'(--[a-z0-9-]+)\s*:', text))
    for pattern in ('*.html', '*.py', '*.js'):  # custom properties set from templates, Python and JavaScript
        for path in ROOT.rglob(pattern):
            if '.venv' in path.parts or 'node_modules' in path.parts:
                continue
            text = path.read_text(errors='ignore')
            defined |= set(re.findall(r'(--[a-z0-9-]+)\s*[:\'"]', text))
            prefixes |= set(re.findall(r'(--[a-z0-9]+-)\{', text))
    for name, rel, text in sheets:
        for var in sorted(set(re.findall(r'var\((--[a-z0-9-]+)', text))):
            if var not in defined and not var.startswith(tuple(prefixes)):
                yield rel, text[:text.index(var)].count('\n') + 1, f'{var} is used but nothing defines it'


def css_shared_components_once(rule, ctx):
    shared_classes = rule.opt('classes', [])
    sheets = {name: (rel, text) for name, rel, text in _sheets()}
    layers = ''.join(sheets[n][1] for n in ('design/components.css', 'design/layout.css', 'design/base.css'))
    for cls in shared_classes:
        if not re.search(r'(^|\n)' + re.escape(cls) + r'[ {,.:\[]', layers):
            yield 'design/static/design/components.css', 0, f'{cls} is not defined in the shared layers'
    for name, (rel, text) in sheets.items():
        if name.startswith('design/'):
            continue
        for cls in shared_classes:
            m = re.search(r'(^|\n)' + re.escape(cls) + r' \{', text)
            if m:
                yield rel, text[:m.end()].count('\n') + 1, f'{cls} defined again (adjust it inside the area\'s scope)'


def css_no_fixed_width(rule, ctx):
    for name, rel, text in _sheets():
        if '--page-width' in text:
            yield rel, text[:text.index('--page-width')].count('\n') + 1, '--page-width (no fixed page widths)'
        m = re.search(r'^\.(wrap|column)\b', text, re.M)
        if m:
            yield rel, text[:m.start()].count('\n') + 1, f'.{m.group(1)} (no fixed-width wrappers)'


def css_bundle_layers(rule, ctx):
    from design import bundles
    for name, parts in bundles.BUNDLES.items():
        if parts[:len(bundles.LAYERS)] != bundles.LAYERS or len(parts) != len(bundles.LAYERS) + 1:
            yield 'design/bundles.py', 0, f'{name}: a bundle is the shared layers then one area file'
