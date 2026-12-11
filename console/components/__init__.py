"""Console components: each piece of the organizer console is described once and drawn once.

A component has three parts:

1. **Data function** ``(user, **ids_or_objects) -> dict``: loads the piece for the signed-in person, checking
   permissions exactly like the console views (``Http404`` when they may not see it), and returns plain JSON-able
   data. Pages pass objects their view already loaded for this person (``event=…``, ``form=…``); the Ask Attnd
   chat passes ids (``event_id=3``), which the function loads and checks itself.
2. **Template** (``console/templates/components/<name>.html``) that renders only from that JSON (``d``). It adapts to
   its width with container queries (``.component`` in console.css), so the same template works full-width on a
   page and compact in the ~26rem chat or the phone sheet. ``surface`` is ``'page'`` or ``'chat'`` (page-only
   chrome such as a drag handle, and buttons that in the chat go through Ask Attnd's confirm gate); ``uid``
   prefixes element ids in the chat so they never collide with the page's. Pages may place named template
   partials (``{% component "event_stats" event=event part="numbers" %}``) where their layout needs them.
3. **Actions**: the buttons it offers (``actions``) and the writes its forms post to (``renders``), each one a
   registered Ask Attnd action (``agent/registry.py``), so a tap in the chat, a typed request and the page run the
   same view; a card runs nothing else (``agent/card_actions.py``, the registry's ``offered_by``). The data function lists the actions it offers right
   now (``[{'name': 'delete_location', 'label': 'Delete'}]``); ``resolve_actions`` adds the URL, the fixed POST
   values and the ``confirm`` flag from the agent registry (confirms stay server-enforced).

``page`` (and ``opens``) say which console page a component stands for: in a chat rendering (the Ask Attnd chat and
the MCP App cards) a link to that page opens the component's card in place instead (Links in cards, below).

``detail`` names the component a tap in the chat shows (``event_tile`` → ``event_overview``). Pages render with
``{% component "event_tile" event=e %}`` (console_tags); the chat through ``agent/components.py``.
"""

import json
import re
import secrets
from dataclasses import dataclass
from functools import lru_cache

from django.http import Http404
from django.template.loader import render_to_string
from django.urls import reverse

REGISTRY = {}
ID_RE = re.compile(r'^[a-z][a-z0-9_]*_id$')


@dataclass
class Component:
    name: str
    title: str
    description: str  # at most 130 characters (what a model sees in lists); the rest goes in `help`
    data: object  # the data function
    help: str = ''  # the longer text after `description` (the gallery, describe_action)
    ids: tuple = ('event_id',)  # required ids
    optional_ids: tuple = ()  # e.g. location_id on a form (none = a new location)
    actions: tuple = ()  # (agent action name, label): the buttons it may offer
    renders: tuple = ()  # the writes its forms (and the console addresses it draws) post to, besides its buttons:
    # with `actions` they are the component's offered_by in the registry, all a card of it may run (agent/card_actions.py)
    detail: str = ''  # what a tap in the chat shows
    parts: tuple = ()  # a composite of these components
    expand: object = None  # (user, **parent ids) -> [ids, …]: a list component given only its parent
    page: object = None  # (ids) -> the page's URL ("Open page ↗"); a link to it in a card opens this card (`links`)
    opens: tuple = ()  # more console URL names a link in a card opens as this component (a list's page; or this one
    # among several components that share a page): see Links in cards below
    form: object = None  # (user, ids, data) -> bound form, for chat submissions that wait for a confirmation
    template: str = ''
    chat: bool = True  # may Ask Attnd show it
    chat_only: str = ''  # why no page draws it (e.g. a canvas cut-down of a page's component); else a page must
    kwarg_map: dict = None  # URL kwarg -> id name, for views whose URLs say pk (Prospects: {'pk': 'prospect_id'})
    audience: str = ''  # a label ('staff', 'studio', 'superuser'); who may load it is `permission`
    # attnd.permissions: the permission it needs. Default: events.view_event for a component of one event (its data
    # function checks the event), else it must be given (SIGNED_IN for the person's own things); none = refused.
    permission: str = ''
    act_args: object = None  # (action name, POST) -> extra tool arguments for always-ask buttons with a form (review)
    ai_subject: str = ''  # Add with AI: "the location", "the notification"… (default: from the title)
    ai_prompt: str = ''  # Add with AI: the prompt the chat starts with, when the generic one doesn't fit

    def __post_init__(self):
        self.template = self.template or f'components/{self.name}.html'
        for key in self.all_ids:  # each component names its own ids (no global list): <entity>_id
            if not ID_RE.match(key):
                raise ValueError(f'component {self.name}: ids are named <entity>_id, not {key!r}')
        if not self.permission and 'event_id' in self.ids:
            self.permission = 'events.view_event'

    @property
    def all_ids(self):
        return tuple(self.ids) + tuple(self.optional_ids)


def component(name, title, description, **options):
    """Register a data function as a component."""
    def decorator(fn):
        if name in REGISTRY:
            raise ValueError(f'component {name} registered twice')
        REGISTRY[name] = Component(name=name, title=title, description=description, data=fn, **options)
        return fn
    return decorator


def registry():
    from console.components import (catalog, catalog_chat, catalog_credit, catalog_more,  # noqa: F401  (registers them)
                                    catalog_billing, catalog_books, catalog_prospects, catalog_screens, catalog_staff,
                                    catalog_website)
    from platform_admin import components  # noqa: F401  (Platform billing)
    from agent import proposals  # noqa: F401  (change_preview, stage I)
    return REGISTRY


def id_names():
    """Every id some component takes, sorted (each component declares its own: ``ids`` / ``optional_ids``); the
    chat's show tool takes their union."""
    return tuple(sorted({k for c in registry().values() for k in c.all_ids}))


def entity(key):
    """The entity an id names: 'location_id' → 'location' (the chat refreshes cards by it)."""
    return key[:-3] if key.endswith('_id') else key


def get(name):
    comp = registry().get(name)
    if comp is None:
        raise KeyError(name)
    return comp


# ---------------------------------------------------------------------------
# Ids
# ---------------------------------------------------------------------------

class IdError(ValueError):
    pass


def clean_ids(comp, ids):
    """Validate the ids for a component: only its own, integers, the required ones present."""
    ids = {k: v for k, v in (ids or {}).items() if v not in (None, '')}
    unknown = set(ids) - set(comp.all_ids)
    if unknown:
        raise IdError(f'{comp.name} takes {", ".join(comp.all_ids)}, not {", ".join(sorted(unknown))}.')
    out = {}
    for key, value in ids.items():
        try:
            out[key] = int(value)
        except (TypeError, ValueError):
            raise IdError(f'{key} must be a number.') from None
        if out[key] <= 0:
            raise IdError(f'{key} must be a positive number.')
    missing = [k for k in comp.ids if k not in out]
    if missing:
        raise IdError(f'{comp.name} needs {", ".join(missing)}.')
    return out


def instances(user, name, items, start=0, limit=None):
    """[(ids, data)] for one component and a list of id sets, expanding list components given only a parent
    (e.g. location_row with just event_id = every location). Raises IdError / Http404. `start` / `limit` page through
    the expanded list (the canvas shows more with "Show more"; the model's show takes 12)."""
    return instances_page(user, name, items, start, limit)[0]


def instances_page(user, name, items, start=0, limit=None):
    """(found, total): like instances, plus how many there are in all (for "Show more")."""
    comp = get(name)
    if not allowed(comp, user):
        raise Http404
    planned = []  # (ids, preloaded objects)
    for raw in items or [{}]:
        raw = {k: v for k, v in (raw or {}).items() if v not in (None, '')}
        unknown = set(raw) - set(comp.all_ids)
        if unknown:
            raise IdError(f'{comp.name} takes {", ".join(comp.all_ids)}, not {", ".join(sorted(unknown))}.')
        if comp.expand and not all(k in raw for k in comp.ids):
            parent = {k: v for k, v in raw.items() if k in comp.all_ids}
            # An expand loads the list once (the event, annotated rows, one likes count) and hands the objects on,
            # like the pages do: no query per row.
            for entry in comp.expand(user, **clean_parent(parent)):
                planned.append(({k: v for k, v in entry.items() if k in comp.all_ids},
                                {k: v for k, v in entry.items() if k not in comp.all_ids}))
            continue
        planned.append((clean_ids(comp, raw), {}))
    total = len(planned)
    end = None if limit is None else start + limit
    return [(ids, load(user, name, ids, objects)) for ids, objects in planned[start:end]], total


def clean_parent(ids):
    try:
        return {k: int(v) for k, v in ids.items()}
    except (TypeError, ValueError):
        raise IdError('ids must be numbers.') from None


def allowed(comp, user):
    """May this person load the component at all (attnd.permissions)? Per-event checks happen in the data function."""
    from attnd.permissions import listable
    return listable(user, comp.permission)


def for_user(user):
    """The components this person may see (staff-only ones are absent for everyone else)."""
    return {n: c for n, c in registry().items() if allowed(c, user)}


def load(user, name, ids, objects=None):
    """Run the data function for this person (Http404 when they may not see it) and resolve its actions.
    `objects` are rows an expand (or a page's view) already loaded and checked for this person."""
    comp = get(name)
    if not allowed(comp, user):
        raise Http404
    data = comp.data(user, **ids, **(objects or {}))
    return finish(comp, ids, data)


def finish(comp, ids, data):
    data = dict(data)
    data['component'] = comp.name
    data['ids'] = {k: ids[k] for k in comp.all_ids if ids.get(k)}
    if 'actions' in data:
        data['actions'] = resolve_actions(comp, data['ids'], data['actions'])
    if 'parts' in data:
        data['parts'] = [finish(get(p['component']), p['ids'], p) for p in data['parts']]
    for key, form in list(data.items()):  # every form: who it is (fill_form finds it) and Add with AI
        if isinstance(form, dict) and 'fields' in form and 'layout' in form:
            data[key] = dict(form, component=comp.name, ids_json=json.dumps(data['ids'], sort_keys=True, separators=(',', ':')),
                             ai=None if form.get('background') or form.get('no_ai') else ai_offer(comp, data))
    return data


def forms_of(data):
    """The form JSONs in a component's data (form_json output), e.g. event_new_form's blank form."""
    return [v for v in data.values() if isinstance(v, dict) and 'fields' in v and 'layout' in v]


def ai_offer(comp, data):
    """Add with AI on a form: the button's label and the prompt the chat starts with (owner, Nov 21, 2026)."""
    if comp.ai_prompt:
        return {'label': 'Edit with AI', 'prompt': comp.ai_prompt}
    editing = any(k != 'event_id' for k in data.get('ids') or {})
    subject = comp.ai_subject or comp.title.lower().removesuffix(' form')
    if editing:
        return {'label': 'Edit with AI', 'prompt': f'What should change in this {subject}?'}
    return {'label': 'Add with AI', 'prompt': f'Tell me about the {subject}: paste a link, a description, anything.'}


def resolve_actions(comp, ids, offered):
    """Add url, fixed POST values and the confirm flag from Ask Attnd's registry to each offered action."""
    from agent import registry as agent_registry
    writes = agent_registry.registry()['writes']
    declared = dict(comp.actions)
    out = []
    for entry in offered:
        entry = dict(entry)
        name = entry['name']
        if name not in declared:
            raise ValueError(f'{comp.name} does not declare the action {name}')
        action = writes[name]
        alias = comp.kwarg_map or {}
        kwargs = {k: ids[k] if k in ids else ids[alias[k]] for k, _ in action.kwargs}
        entry.setdefault('label', declared[name])
        entry['confirm'] = action.ask == 'always'
        entry['url'] = reverse(action.url_name, kwargs=kwargs)
        params = entry['params'] if 'params' in entry else {  # this button's own values (e.g. member)
            k: str(v) for k, v in entry.get('fields', {}).items()}
        entry['params'] = params
        entry['params_json'] = json.dumps(params, sort_keys=True) if params else ''
        entry['fields'] = {**{k: str(v) for k, v in action.fixed.items()}, **params}
        out.append(entry)
    return out


def keys(data):
    """'event:3', 'location:12'… for every entity a component shows (the chat refreshes copies when one changes)."""
    return sorted(f'{entity(k)}:{v}' for k, v in (data.get('ids') or {}).items() if ID_RE.match(k))


def page_url(name, ids):
    comp = get(name)
    return comp.page(ids) if comp.page else ''


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def new_uid():
    return f'c{secrets.token_hex(3)}-'


def render(name, data, request=None, surface='page', part=None, uid=''):
    comp = get(name)
    template = comp.template + (f'#{part}' if part else '')
    html = render_to_string(template, {'d': data, 'surface': surface, 'uid': uid, 'request': request},
                            request=request)
    if surface == 'chat':  # links to pages a component draws open that card in place (pages keep plain links)
        html = mark_links(html, (name, (data or {}).get('ids') or {}))
    frame = working_card(name, data) if surface == 'chat' and not part else None
    if frame:  # an editable form in the Ask Attnd chat: the framed working card (docs/web/ask-attnd.md)
        from django.utils.safestring import mark_safe
        html = render_to_string('components/_working_card.html', {'w': frame, 'body': mark_safe(html), 'uid': uid})
    return html


# Working cards (Dec 2, 2026): in the Ask Attnd chat a component that edits something (it carries a form with a
# Save button: location / schedule item / event / notification forms, settings forms…) is framed as one distinct
# card: a header (icon, "Editing Food Truck Alley" / "New location", a status pill, collapse), the form, and its
# actions in the card's own footer. Read-only cards (lists, maps, overviews) are drawn as they are.
WORKING_ICONS = {'location_form': 'pin', 'schedule_item_form': 'calendar', 'notification_form': 'bell',
                 'event_new_form': 'stars', 'event_theme': 'brush', 'event_theme_editor': 'brush',
                 'app_layout': 'phone', 'live_activity_settings': 'phone', 'event_flyer': 'printer',
                 'event_rollover': 'copy', 'event_context_form': 'chat', 'website_watching': 'globe'}
WORKING_LABELS = {'notification_form': lambda d: 'New notification',
                  'event_form': lambda d: f'Editing {d.get("name") or "the event"}',
                  'event_rollover': lambda d: f'Copy {d.get("name") or "this event"}'}


def _is_form(value):
    return isinstance(value, dict) and 'layout' in value and bool(value.get('submit'))


def working_card(name, data):
    """The working card's header for a chat rendering ({label, name, icon, new}), or None for a read-only card."""
    if not isinstance(data, dict) or not any(_is_form(v) for v in data.values()):
        return None
    subject = str(data.get('title') or data.get('name') or get(name).title)
    if name in WORKING_LABELS:
        label = WORKING_LABELS[name](data)
    elif subject.startswith('New '):
        label = subject
    else:
        label = f'Editing {subject}'
    new = label.startswith('New ')
    return {'label': label, 'name': '' if new else str(data.get('name') or subject), 'new': new,
            'icon': WORKING_ICONS.get(name, 'edit')}


# ---------------------------------------------------------------------------
# Links in cards (Dec 11, 2026): a link to a page a component draws opens that component's card in place
# ---------------------------------------------------------------------------
# Each component's `page` names the console page it is drawn on, and `opens` adds pages it stands for that aren't its
# `page` (a list's page: the Locations page → location_row) or picks it among components sharing one page. From those
# declarations alone, `link_target(href)` maps a console address to (component, ids): no per-link code. A chat
# rendering marks each such <a> with data-card-open / data-card-ids (`mark_links`), and card-actions.js opens it in
# the card (the MCP App: show_component through the host; the chat: the components endpoint), with Back. Loading it
# checks the person like any card; its forms post through the same card mapping (agent/card_actions.py). Links that
# say target / download (Poster, file downloads) and addresses no component draws stay links to the website.

# Pages that stay pages even where a component draws them: full-page tools and printables (a link to them opens the
# website). URL name → why.
PAGE_ONLY = {
    'studio:editor': 'the Studio website editor is a full-page tool',
    'console:event_poster': 'the poster is a printable page',
}

_SAMPLE = 900001  # sample ids (one per id name) that a page address is built with, to read the address's shape


@dataclass(frozen=True)
class Link:
    component: str
    url_name: str
    pattern: object  # compiled: the path with each id as a named group
    query: str
    fragment: str
    explicit: bool  # declared with `opens` (wins over pages several components share)


def _link(comp, url, samples, explicit, url_name=''):
    from urllib.parse import urlsplit

    from django.urls import Resolver404, resolve
    parts = urlsplit(url)
    try:
        match = resolve(parts.path)
    except Resolver404:  # Not logged: a page outside Django's URLs (none today); no link for it
        return None
    path = re.escape(parts.path)
    for key, value in samples.items():
        path = path.replace(str(value), f'(?P<{key}>\\d+)', 1)
    name = url_name or (f'{match.namespace}:{match.url_name}' if match.namespace else match.url_name)
    return Link(comp.name, name, re.compile(f'^{path}$'), parts.query, parts.fragment, explicit)


def _samples(keys):
    return {k: _SAMPLE + i for i, k in enumerate(keys)}


def _declared_links(comp):
    """The Links one component declares: its page (with its required ids, and with every id) and its `opens`."""
    from itertools import combinations

    from django.urls import NoReverseMatch
    out = []
    if comp.page:
        for keys in dict.fromkeys((tuple(comp.ids), tuple(comp.all_ids))):
            samples = _samples(keys)
            try:
                url = comp.page(samples)
            except (KeyError, NoReverseMatch):  # Not logged: this id set doesn't make a page address
                continue
            link = _link(comp, url, samples, False)
            if link:
                out.append(link)
    alias = {v: k for k, v in (comp.kwarg_map or {}).items()}
    for url_name in comp.opens:  # the URL's own kwargs, from the component's ids (fewest first: a list's page)
        for n in range(len(comp.all_ids) + 1):
            found = None
            for keys in combinations(comp.all_ids, n):
                samples = _samples(keys)
                try:
                    url = reverse(url_name, kwargs={alias.get(k, k): v for k, v in samples.items()})
                except NoReverseMatch:  # Not logged: not this id set; the next one is tried
                    continue
                found = _link(comp, url, samples, True, url_name)
                break
            if found:
                out.append(found)
                break
        else:
            raise ValueError(f'component {comp.name}: opens {url_name}, which no set of its ids reverses')
    return out


_LINKS = None


def links():
    """(the link table: {(pattern, query, fragment): Link}, the shapes several components share with no winner).
    A shape's winner: the component that declares it in `opens`; else, of the components whose page it is, the one
    left after dropping those whose `detail` is another of them (a row → its form) and the parts of a composite among
    them (the overview's header, numbers…)."""
    global _LINKS
    if _LINKS is None:
        groups = {}
        for comp in registry().values():
            if comp.chat:
                for link in _declared_links(comp):
                    if link.url_name in PAGE_ONLY:
                        continue
                    groups.setdefault((link.pattern.pattern, link.query, link.fragment), []).append(link)
        table, ambiguous = {}, []
        for key, found in groups.items():
            explicit = {f.component: f for f in found if f.explicit}
            if len(explicit) > 1:
                raise ValueError(f'{key[0]}: opened by {", ".join(sorted(explicit))}; one may say opens=')
            if explicit:
                table[key] = next(iter(explicit.values()))
                continue
            names = {f.component for f in found}
            dropped = {n for n in names if get(n).detail in names}
            dropped |= {p for n in names for p in get(n).parts}
            left = [f for f in found if f.component not in dropped]
            if len({f.component for f in left}) == 1:
                table[key] = left[0]
            else:
                ambiguous.append((key[0], key[1], key[2], sorted(names)))
        _LINKS = (table, ambiguous)
    return _LINKS


def link_target(href):
    """(component, ids) a link in a card opens in place, or None (no component draws that page: it stays a link)."""
    from django.conf import settings
    href = str(href or '').strip()
    site = settings.SITE_URL.rstrip('/')
    if href.startswith(site + '/'):
        href = href[len(site):]
    if not href.startswith('/') or href.startswith('//'):
        return None
    return _path_target(href)


@lru_cache(maxsize=4096)
def _path_target(href):
    from urllib.parse import urlsplit
    parts = urlsplit(href)
    table, _ = links()
    hits = []
    for (_, query, fragment), link in table.items():
        m = link.pattern.match(parts.path)
        if m and query == parts.query and fragment in (parts.fragment, ''):
            hits.append((fragment != parts.fragment, link, m))  # the page with this #part first, else the page itself
    if not hits:
        return None
    _, link, m = min(hits, key=lambda h: h[0])
    return link.component, {k: int(v) for k, v in m.groupdict().items()}


A_TAG = re.compile(r'<a\b([^>]*)>')
HREF = re.compile(r'\shref="([^"]*)"')
NOT_IN_CARD = re.compile(r'\s(?:target|download|data-card-open)\b')


def mark_links(html, here=None):
    """A chat rendering's links to pages a component draws, marked to open that card in place. `here` is the card's
    own (component, ids): never a link to itself, and it lends the ids an address leaves out (a review's address names
    only the review; the card's event_id completes it). A link whose card would still miss an id stays a link."""
    from html import escape, unescape
    here_name, here_ids = here or ('', {})

    def mark(m):
        attrs = m.group(1)
        href = HREF.search(attrs)
        if not href or NOT_IN_CARD.search(attrs):
            return m.group(0)
        hit = link_target(unescape(href.group(1)))
        if hit is None:
            return m.group(0)
        name, ids = hit
        comp = get(name)
        ids = {**{k: v for k, v in (here_ids or {}).items() if k in comp.all_ids and k not in ids}, **ids}
        if (name, ids) == (here_name, here_ids) or (not comp.expand and any(k not in ids for k in comp.ids)):
            return m.group(0)
        ids_json = escape(json.dumps(ids, sort_keys=True, separators=(',', ':')))
        return f'<a data-card-open="{name}" data-card-ids="{ids_json}"{attrs}>'
    return A_TAG.sub(mark, html)


# ---------------------------------------------------------------------------
# What the model gets: the component's JSON, trimmed to useful fields (never HTML)
# ---------------------------------------------------------------------------

DROP_KEYS = {'url', 'csv', 'pdf', 'locations_url', 'pins', 'center', 'ids_json', 'ai', 'open_app', 'preview_open', 'preview_qr_url', 'phones_url', 'qr_url', 'qr_download_url', 'poster_url', 'image_url', 'review_url', 'usage_url', 'action',
             'multipart', 'layout', 'attrs', 'id_attr'}


def _action_text(a):
    """One action for the model: its tool name and label. Unresolved actions (no label yet) and plain strings are
    fine too: this must never fail, because it runs on whatever page the person happens to be on."""
    if not isinstance(a, dict):
        return str(a)
    name = a.get('name') or ''
    label = a.get('label') or a.get('title') or ''
    text = f'{name} ({label})' if label and label != name else name
    return text + (' — asks to confirm' if a.get('confirm') else '')


def model_json(data, limit=4000):
    """A compact copy for the model: no URLs or markup details; actions → their tool names; forms → field values."""
    def slim(value, key=''):
        if isinstance(value, dict):
            if key == 'form':
                return {name: {k: v for k, v in f.items() if k in ('label', 'value', 'errors', 'required', 'choices')
                               and v not in ('', None, [], False)}
                        for name, f in (value.get('fields') or {}).items()} | (
                    {'errors': value['errors']} if value.get('errors') else {})
            return {k: slim(v, k) for k, v in value.items()
                    if k not in DROP_KEYS and not k.endswith(('_url', '_png', '_svg')) and v not in ('', None, [], {})}
        if isinstance(value, list):
            if key == 'actions':
                return [_action_text(a) for a in value]
            if key == 'badges':
                return [b['label'] for b in value]
            return [slim(v) for v in value]
        return value
    text = json.dumps(slim(data), ensure_ascii=False, separators=(',', ':'), default=str)
    if len(text) > limit:
        text = text[:limit - 20] + '… (trimmed)'
    return text


# ---------------------------------------------------------------------------
# The generic form component: a Django form as JSON, drawn by components/_form.html
# ---------------------------------------------------------------------------

def _json_value(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def field_json(bf):
    """One bound field: name, id, label, help, errors, required, the widget's kind/type/attrs/value/options,
    exactly what Django's widget would render (so the agent's prefill and maps.js see the same form)."""
    widget = bf.field.widget
    attrs = bf.build_widget_attrs({}, widget)
    if bf.auto_id and 'id' not in widget.attrs:
        attrs.setdefault('id', bf.auto_id)
    ctx = widget.get_context(bf.html_name, bf.value(), attrs)['widget']
    template = ctx.get('template_name', '')
    kind = ('select' if template.endswith('select.html') else 'radio' if template.endswith('radio.html')
            else 'checkbox' if template.endswith('checkbox.html')
            else 'file' if 'file_input' in template else 'textarea' if template.endswith('textarea.html')
            else 'input')
    out = {
        'name': bf.html_name, 'id': ctx['attrs'].get('id', ''), 'label': str(bf.label or ''),
        'help': str(bf.help_text or ''), 'errors': [str(e) for e in bf.errors],
        'required': bool(bf.field.required), 'widget': kind, 'type': ctx.get('type', ''),
        'attrs': {k: _json_value(v) for k, v in ctx['attrs'].items() if k != 'id' and v is not False and v is not None},
        'value': None if kind in ('select', 'radio', 'file') else _json_value(ctx.get('value')),
    }
    if kind == 'checkbox':
        out['value'] = None
        out['checked'] = bool(ctx['attrs'].get('checked'))
        out['attrs'].pop('checked', None)
    if kind in ('select', 'radio'):
        options = []
        for _, group, _ in ctx.get('optgroups', []):
            for o in group:
                options.append({'value': _json_value(o['value']) if o['value'] is not None else '',
                                'label': str(o['label']), 'selected': bool(o['selected']),
                                'id': o['attrs'].get('id', '')})
        out['options'] = options
        out['choices'] = [o['label'] for o in options][:20]
        out['multiple'] = bool(ctx['attrs'].get('multiple'))
    if kind == 'file':
        initial = ctx.get('value')
        out['current'] = ({'url': getattr(initial, 'url', ''), 'name': str(initial)}
                          if ctx.get('is_initial') and initial else None)
        out['clear'] = ({'name': ctx['checkbox_name'], 'id': ctx['checkbox_id'],
                         'label': str(ctx['clear_checkbox_label'])}
                        if ctx.get('is_initial') and not bf.field.required else None)
        out['initial_text'] = str(ctx.get('initial_text', ''))
        out['input_text'] = str(ctx.get('input_text', ''))
    if kind == 'textarea':
        out['value'] = _json_value(ctx.get('value')) or ''
    return out


def form_json(form, layout, action='', submit=(), confirm_action='', locked=()):
    """A form as JSON. `layout` is a list of rows using field names:
        'name'                              one field
        ('split', 'name', 'category')       main + aside
        ('grid', 'start_time', 'end_time')  side by side (grid--2)
        ('choices', 'when')                 inline radio choices
        ('note', 'text', 'icon')            a small note
        ('block', 'pin_map')                page-only markup the template knows (the map picker)
        ('show_if', 'when:later', [rows])   rows shown only while a field has a value (data-show-if)
        ('details', 'Title', [rows], {...}) a folded section
    """
    fields = {bf.name: field_json(bf) for bf in form}
    for f in fields.values():
        f['locked'] = f['name'].split('-')[-1] in locked

    def row(spec):
        if isinstance(spec, str):
            return {'kind': 'field', 'field': fields[spec]}
        kind = spec[0]
        if kind == 'split':
            return {'kind': 'split', 'main': fields[spec[1]], 'aside': fields[spec[2]]}
        if kind == 'grid':
            return {'kind': 'grid', 'fields': [fields[n] for n in spec[1:]]}
        if kind == 'choices':
            return {'kind': 'choices', 'field': fields[spec[1]]}
        if kind == 'note':
            return {'kind': 'note', 'text': spec[1], 'icon': spec[2] if len(spec) > 2 else ''}
        if kind == 'block':
            return {'kind': 'block', 'name': spec[1], **(spec[2] if len(spec) > 2 else {})}
        if kind == 'show_if':
            return {'kind': 'show_if', 'when': spec[1], 'id': spec[2], 'rows': [row(r) for r in spec[3]]}
        if kind == 'details':
            extra = spec[3] if len(spec) > 3 else {}
            return {'kind': 'details', 'title': spec[1], 'rows': [row(r) for r in spec[2]], **extra}
        raise ValueError(spec)

    return {
        'action': action, 'multipart': form.is_multipart(), 'fields': fields, 'layout': [row(r) for r in layout],
        'errors': [str(e) for e in form.non_field_errors()], 'submit': list(submit), 'confirm_action': confirm_action,
    }


__all__ = ['component', 'registry', 'get', 'load', 'instances', 'render', 'model_json', 'form_json', 'keys',
           'page_url', 'IdError', 'Http404', 'new_uid', 'links', 'link_target', 'mark_links']
