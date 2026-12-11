"""What a component's buttons and forms run: one mapping for Ask Attnd's chat cards and the MCP App cards.

A card shows a component (console/components) for one person. Its buttons and forms are bound generically by
``agent/static/agent/card-actions.js``: a ``[data-component-act]`` button (an always-ask action), a form with
``data-confirm-action`` (a form whose submit always asks) or a plain ``form[data-component-form]`` (posts to its view).
Before anything runs, the server loads the component again as the person and finds what the click means here:

* ``offered(user, name, ids, action=…, params=…)``: an always-ask button or gated form. The action must be offered by
  the component right now (a button with exactly these values, or a form's ``confirm_action``; a composite's parts
  included) and be a registry write the person may see.
* ``offered(user, name, ids, url=…, posted=…)``: a plain form. Its address must be one the component draws right now
  (a form's action, a button's URL); the URL resolves to the registry write (agent/registry.py) of that view, told
  apart by its fixed POST values (``action=delete``…), and that write must be one the registry says the component
  offers (``offered_by``: its declared ``actions`` and ``renders``). A write that always asks (``ask='always'``) is gated whatever
  the card says, and only those are (agent/gate.py: whether to ask depends on the action alone).

Gated → ``tool_args`` + ``wait`` (agent/gate.py ``submit``: a step waiting for the person's confirmation,
``loop.confirm`` runs it: the chat's confirm card, or over MCP the confirmation link). Otherwise the caller posts the form to its view as the person (the
chat: the browser's own request; MCP: ``agent.internal.request`` through the grant's session), so the view's own
permission checks, validation, History and Undo apply (docs/web/ask-attnd-chat.md → Working cards, docs/web/mcp.md →
Cards that work).
"""

import json
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.conf import settings
from django.http import Http404
from django.urls import Resolver404, resolve

from agent import capabilities, gate, registry
from console import components as C


class Refused(Exception):
    """Not something this card offers (any more), or not for this person. `status` is the HTTP answer."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass
class Submission:
    component: str  # the component (or the composite's part) that offers it
    ids: dict
    data: dict
    action: object  # registry.Action
    gated: bool  # always asks: nothing runs before the person confirms
    path: str = ''  # a plain form: where it posts (path and query)
    params: dict = field(default_factory=dict)  # a button's own values (which member, which plan)


def load(user, name, raw_ids):
    """(comp, ids, data) of a component as the person; Refused when unknown, malformed, gone or not theirs."""
    if name not in C.registry():
        raise Refused('Unknown component.')
    comp = C.get(name)
    try:
        ids = C.clean_ids(comp, raw_ids if isinstance(raw_ids, dict) else {})
        data = C.load(user, name, ids)
    except (ValueError, C.IdError) as exc:  # Not logged: bad ids from the card, answered 400
        raise Refused(str(exc)) from None
    except Http404:  # Not logged: gone or no access, answered 404
        raise Refused('Not found, or you don\'t have access to it.', status=404) from None
    return comp, ids, data


def _scopes(name, ids, data):
    """The component and each part of a composite: (name, comp, ids, data)."""
    out = [(name, C.get(name), ids, data)]
    for part in data.get('parts') or []:
        pname = part.get('component')
        if pname in C.registry():
            pcomp = C.get(pname)
            out.append((pname, pcomp, C.clean_ids(pcomp, {**ids, **(part.get('ids') or {})}), part))
    return out


def offered_paths(value, found=None):
    """Every console address a component's data offers (forms' actions, buttons' URLs), as drawn."""
    found = set() if found is None else found
    if isinstance(value, dict):
        for v in value.values():
            offered_paths(v, found)
    elif isinstance(value, (list, tuple)):
        for v in value:
            offered_paths(v, found)
    elif isinstance(value, str) and value.startswith('/console/') and len(value) < 500:
        found.add(value)
    return found


def local_path(url):
    """A form's address as a console path ('/console/…?…'): relative, or absolute on this site; else ''."""
    url = str(url or '').strip()
    site = settings.SITE_URL.rstrip('/')
    if url.startswith(site + '/'):
        url = url[len(site):]
    if not url.startswith('/console/') or url.startswith('//'):
        return ''
    return url


def write_for_url(user, path, posted=None):
    """The registry write a POST to `path` runs, for this person: the view's writes told apart by their fixed values
    (the most specific match wins). None when it is no write the person may run."""
    try:
        match = resolve(urlsplit(path).path)
    except Resolver404:  # Not logged: no such address, refused by the caller
        return None
    name = f'{match.namespace}:{match.url_name}' if match.namespace else match.url_name
    posted = posted or {}

    def value(key):
        v = posted.get(key)
        return str(v[0] if isinstance(v, (list, tuple)) and v else v if v is not None else '')
    hits = [a for a in registry.writes_for(user).values() if a.url_name == name
            and all(value(k) == str(v) for k, v in a.fixed.items())]
    return max(hits, key=lambda a: len(a.fixed)) if hits else None


def offered(user, name, raw_ids, action=None, params=None, url=None, posted=None):
    """What a click on this card runs (a Submission), or Refused. See the module docstring."""
    _, ids, data = load(user, name, raw_ids)
    scopes = _scopes(name, ids, data)
    if url is not None:
        path = local_path(url)
        if not path:
            raise Refused('That form doesn\'t post to Attnd.')
        for sname, _comp, sids, sdata in scopes:  # a composite's own data first, then each part's
            if path in offered_paths({k: v for k, v in sdata.items() if k != 'parts'}):
                act = write_for_url(user, path, posted)
                if act is None:
                    raise Refused('That form doesn\'t run an Attnd action you may use.', status=403)
                if sname not in capabilities.offered_by(act.name):  # the component declares it (renders / actions)
                    raise Refused('That form isn\'t one this card offers.', status=409)
                return Submission(sname, sids, sdata, act, gate.asks(act), path=path)
        raise Refused('That form isn\'t available here (any more).', status=409)
    params = {str(k): str(v) for k, v in (params or {}).items()}
    for sname, _comp, sids, sdata in scopes:
        buttons = [a for a in sdata.get('actions', []) if a.get('name') == action and not a.get('disabled')
                   and (a.get('params') or {}) == params]
        forms = [f for f in C.forms_of(sdata) if f.get('confirm_action') == action and not params]
        if (buttons or forms) and sname in capabilities.offered_by(action):
            act = registry.writes_for(user).get(action)
            if act is None:
                raise Refused('That action isn\'t available to you.', status=403)
            if not gate.asks(act):  # (a form's confirm_action is always an always-ask action)
                raise Refused('That action doesn\'t need a confirmation: post it to its page.')
            return Submission(sname, sids, sdata, act, True, params=params)
    raise Refused('That button isn\'t available here (any more).', status=409)


def tool_args(sub, post):
    """A gated button's or form's values as the action's tool arguments (what the model would pass)."""
    from django import forms as dj_forms
    comp = C.get(sub.component)
    action = sub.action
    alias = comp.kwarg_map or {}
    args = {}
    if sub.path:  # a plain form's address names the objects (its URL kwargs)
        args.update(resolve(urlsplit(sub.path).path).kwargs)
    for name, _ in action.kwargs:
        if name not in args:
            args[name] = sub.ids[name] if name in sub.ids else sub.ids[alias[name]]
    if action.form:
        fields = registry.form_fields(action.form)
        for name in registry.form_field_names(action):
            f = fields[name]
            if isinstance(f, dj_forms.BooleanField):
                args[name] = bool(post.get(name))
            else:
                value = post.get(name, '')
                args[name] = value if value != '' else None
    for name in action.params:  # hand-written parameters a gated form posts (the receipt's invoice number)
        if name not in args and post.get(name) not in (None, ''):
            args[name] = post.get(name)
    if comp.act_args:  # e.g. the review's ticked changes → accept_change_ids
        args.update(comp.act_args(action.name, post))
    for name, value in sub.params.items():  # the button's own values, typed like the tool's
        if name in action.params:
            kind = action.params[name].get('type')
            args[name] = int(value) if (kind == 'integer' or 'integer' in (kind or [])) and value.lstrip('-').isdigit() \
                else value
    for name, _ in action.kwargs:
        if isinstance(args.get(name), str) and args[name].isdigit():
            args[name] = int(args[name])
    return args


def invalid_form(user, sub, post):
    """A gated form is checked first: the component's data with the errors, or None when it is valid."""
    comp = C.get(sub.component)
    if not comp.form or sub.action.name not in {f.get('confirm_action') for f in C.forms_of(sub.data)}:
        return None
    form = comp.form(user, sub.ids, post)
    if form.is_valid():
        return None
    return C.finish(comp, sub.ids, comp.data(user, **sub.ids, form=form))


def wait(run, action, args, origin):
    """A step waiting for the person's confirmation (Confirm in the chat, the approval link over MCP); nothing runs.
    `origin` is 'chat_card' or 'mcp_card' (agent/gate.py)."""
    step = gate.submit(run, action, args, origin)
    if step is None:
        raise Refused('That action doesn\'t need a confirmation: post it to its page.')
    return step


def posted_dict(fields):
    """A card's posted fields ({name: value or [values]}) as a QueryDict-like dict for forms and tool_args."""
    from django.http import QueryDict
    out = QueryDict(mutable=True)
    for key, values in (fields or {}).items():
        if not isinstance(key, str) or key == 'csrfmiddlewaretoken':
            continue
        values = values if isinstance(values, list) else [values]
        out.setlist(key, [v if isinstance(v, str) else json.dumps(v) if isinstance(v, (dict, list)) else
                          ('on' if v is True else '' if v in (False, None) else str(v)) for v in values][:200])
    return out
