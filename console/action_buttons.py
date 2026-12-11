"""The action button component: every console button that POSTs, drawn once (console_tags registers the tags).

    {% action_button "Remove" thing.pk capability="delete_thing" variant="danger" confirm="Remove it?"
                     hidden_next=request.path %}
    {% action_form p.pk capability="add_prospect_contact" class="stack" %}
      …the form's own fields…
      {% submit_button "Add contact" variant="secondary" small=True icon="plus" %}
    {% endaction_form %}

`action_button` is a whole form with one button: a plain POST that works without JavaScript (CSRF token, hidden
fields, `next`), the console's own confirm dialog (`data-confirm`, never window.confirm) and a busy state while the
page loads (console.js, `data-action-form`). `action_form` is the same shell around fields a person fills in (a
filter, a code, a name), GET or POST; `submit_button` is its button, with the same options as `action_button`.
Forms built from a Django form use the generic form component instead (console.components.form_json + _form.html).

`capability="<write>"` names the registry write (agent/registry.py) the POST runs, and the registry gives the rest:
the address (its view's URL; positional arguments after the label are the URL's arguments in order, none = the
current page's when it is that view, or `url=` checked against it), its fixed POST values (`action=delete`…) as hidden
fields, and whether the page asks: a write that asks (`ask='always'` or `'page'`) gets the confirm dialog (`confirm=`
words it, else "<its name>?", e.g. "Hide event?"), one that never asks may not have one. Every POST to a console URL names its
capability (the console-buttons-declare-capability architecture rule; docs/web/console.md → Action buttons). Without
one (GET forms, sign-in pages, a sign-out): a named route and its arguments, `url=`, or neither = the current page.
Hidden fields: `hidden={…}` (a dict from the view) and/or `hidden_<name>=value` (`hidden_claim=c.pk` → <input
type="hidden" name="claim" …>), after `next=` (a hidden `next`, first). `disabled=True` with `reason=` keeps the
button visible, greyed, with its reason as the tooltip and its accessible description (and never asks).
"""

import secrets

from django.urls import Resolver404, resolve, reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

VARIANTS = ('primary', 'secondary', 'outline', 'ghost', 'danger', 'success', 'ai')
_UNSET = object()
FORM_CAPABILITY = '_action_form_capability'  # the enclosing {% action_form %}'s write, for submit_button


def _url(route, args, url):
    if url is not None:
        return url
    if route:
        return reverse(route, args=args)
    return None


class CapabilityError(ValueError):
    """A button or form names a capability that isn't a write, or disagrees with it (its URL, a fixed value, asking)."""


def write_named(name):
    """The registry write a button or form names (agent/registry.py)."""
    from agent import registry
    action = registry.registry()['writes'].get(name)
    if action is None:
        raise CapabilityError(f'capability={name!r} is no write of the registry (agent/registry.py)')
    return action


def _url_name(path):
    try:
        match = resolve(str(path).split('?')[0].split('#')[0])
    except Resolver404:  # Not logged: reported to the template's author as a CapabilityError
        return ''
    return f'{match.namespace}:{match.url_name}' if match.namespace else match.url_name


def capability_target(context, action, args=(), url=None):
    """(url, fixed POST values) of a write: its view's URL with these arguments (or the current page's when it is
    that view, or `url=` when it resolves to it)."""
    if url is not None:
        if _url_name(url) != action.url_name:
            raise CapabilityError(f'{action.name}: {url} is not its view ({action.url_name})')
    else:
        names = [k for k, _ in action.kwargs]
        if args:
            if len(args) != len(names):
                raise CapabilityError(f'{action.name}: its URL takes {", ".join(names) or "no arguments"}')
            kwargs = dict(zip(names, args))
        elif names:
            request = context.get('request')
            match = getattr(request, 'resolver_match', None)
            if match is None or match.view_name != action.url_name:
                raise CapabilityError(f'{action.name}: pass its URL arguments ({", ".join(names)})')
            kwargs = {k: match.kwargs[k] for k in names}
        else:
            kwargs = {}
        url = reverse(action.url_name, kwargs=kwargs)
    return url, {k: '' if v is None else v for k, v in action.fixed.items()}


def confirm_text(action, confirm='', disabled=False):
    """The confirm dialog's words for a write: the page asks when the write asks (always or page), never otherwise."""
    if disabled:
        return ''
    if action.ask == 'never':
        if confirm:
            raise CapabilityError(f'{action.name} never asks (ask="never"): drop confirm=, or declare ask="page" / '
                                  '"always" on the action')
        return ''
    return confirm or action.name.replace('_', ' ').capitalize() + '?'


def _merge_fixed(action, fixed, hidden_fields):
    for key, value in fixed.items():
        if key in hidden_fields and str(hidden_fields[key]) != str(value):
            raise CapabilityError(f'{action.name}: hidden_{key} disagrees with its fixed value {value!r}')
    return {**{k: v for k, v in fixed.items()}, **{k: v for k, v in hidden_fields.items() if k not in fixed}}


def _csrf_input(context):
    token = context.get('csrf_token')
    if not token or str(token) == 'NOTPROVIDED':
        return ''
    return format_html('<input type="hidden" name="csrfmiddlewaretoken" value="{}">', token)


def _hidden_inputs(hidden, extra, next_value=_UNSET):
    pairs = [] if next_value is _UNSET else [('next', '' if next_value is None else next_value)]
    pairs += list((hidden or {}).items()) + list(extra.items())
    return format_html_join('', '<input type="hidden" name="{}" value="{}">', ((k, v) for k, v in pairs))


def split_options(options):
    """(hidden_<name> fields, the form's data_<name> attributes, the rest)."""
    hidden, attrs, rest = {}, {}, {}
    for key, value in options.items():
        if key.startswith('hidden_'):
            hidden[key[len('hidden_'):]] = '' if value is None else value
        elif key.startswith('data_'):
            attrs[key.replace('_', '-')] = value
        else:
            rest[key] = value
    return hidden, attrs, rest


def _attrs(attrs):
    out = []
    for key, value in attrs.items():
        if value is False or value is None:
            continue
        out.append(format_html(' {}', key) if value is True else format_html(' {}="{}"', key, value))
    return mark_safe(''.join(out))


def button(label, *, variant='secondary', small=False, icon='', confirm='', confirm_label='', name='', value='', disabled=False, reason='', button_class='', formaction='', title='', aria_label='',
           type='', **unknown):
    """One <button>: the console's .button with a style, an optional icon, the confirm dialog and a disabled reason."""
    if unknown:
        raise TypeError(f'action button: unknown option(s) {", ".join(sorted(unknown))}')
    if variant and variant not in VARIANTS:
        raise ValueError(f'action button: variant {variant!r} is not one of {", ".join(VARIANTS)}')
    from console.templatetags.console_tags import icon as icon_svg
    classes = ' '.join(c for c in ('button', f'button--{variant}' if variant else '', 'button--small' if small else '',
                                   button_class) if c)
    describe = ''
    attrs = {'type': type or None, 'class': classes, 'name': name or None,
             'value': value if name else None, 'formaction': formaction or None,
             'aria-label': aria_label or None, 'title': title or None}
    if disabled:
        attrs['disabled'] = True
        if reason:
            describe = 'why-' + secrets.token_hex(4)
            attrs['title'] = title or reason
            attrs['aria-describedby'] = describe
    if confirm and not disabled:
        attrs['data-confirm'] = confirm
        if confirm_label:
            attrs['data-confirm-label'] = confirm_label
    inner = format_html('{} {}', icon_svg(icon), label) if icon else format_html('{}', label)
    html = format_html('<button{}>{}</button>', _attrs(attrs), inner)
    if describe:
        html = format_html('{}<span class="visually-hidden" id="{}">{}</span>', html, describe, reason)
    return html


def form_open(context, route='', args=(), *, url=None, method='post', hidden=None, hidden_fields=None, next=_UNSET,
              csrf=True, css_class='', attrs=None, multipart=False):
    """The opening <form …> with its CSRF token (POST only) and hidden fields."""
    method = (method or 'post').lower()
    if method not in ('post', 'get'):
        raise ValueError(f'action form: method {method!r}')
    target = _url(route, args, url)
    form_attrs = {'method': method, 'action': target, 'class': css_class or None,
                  'enctype': 'multipart/form-data' if multipart else None,
                  'data-action-form': True if method == 'post' else None, **(attrs or {})}
    parts = [format_html('<form{}>', _attrs(form_attrs))]
    if method == 'post' and csrf:
        parts.append(_csrf_input(context))
    parts.append(_hidden_inputs(hidden, hidden_fields or {}, next))
    return mark_safe(''.join(parts))


def action_button(context, label, route='', *args, url=None, hidden=None, next=_UNSET, csrf=True, form_class='',
                  variant='secondary', small=True, capability=None, **options):
    hidden_fields, form_attrs, rest = split_options(options)
    if capability:
        action = write_named(capability)
        if route == action.url_name:  # (the route may still be named: it must be the capability's)
            route = ''
        url, fixed = capability_target(context, action, tuple(a for a in (route, *args) if a != ''), url)
        route, args = '', ()
        hidden_fields = _merge_fixed(action, fixed, hidden_fields)
        rest['confirm'] = confirm_text(action, rest.get('confirm', ''), rest.get('disabled', False))
        form_attrs['data-capability'] = action.name
    if rest.pop('component_form', False):  # inside the Ask Attnd chat: the panel posts it (components/_actions.html)
        form_attrs['data-component-form'] = True
        form_attrs['data-action-form'] = None  # the panel's own busy state
    return mark_safe(form_open(context, route, args, url=url, hidden=hidden, hidden_fields=hidden_fields, next=next,
                               csrf=csrf, css_class=form_class, attrs=form_attrs)
                     + button(label, variant=variant, small=small, **rest) + '</form>')
