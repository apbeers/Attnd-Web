"""The action button component: every console button that POSTs, drawn once (console_tags registers the tags).

    {% action_button "Remove" "console:thing_delete" thing.pk variant="danger" confirm="Remove it?"
                     agent_action="delete_thing" hidden_next=request.path %}
    {% action_form "prospects:contact" p.pk class="stack" hidden_action="add" %}
      …the form's own fields…
      {% submit_button "Add contact" variant="secondary" small=True icon="plus" %}
    {% endaction_form %}

`action_button` is a whole form with one button: a plain POST that works without JavaScript (CSRF token, hidden
fields, `next`), the console's own confirm dialog (`data-confirm`, never window.confirm) and a busy state while the
page loads (console.js, `data-action-form`). `action_form` is the same shell around fields a person fills in (a
filter, a code, a name), GET or POST; `submit_button` is its button, with the same options as `action_button`.
Forms built from a Django form use the generic form component instead (console.components.form_json + _form.html).

Where it posts: a named route and its arguments (positional, after the label), or `url=`; neither = the current
page (no `action` attribute, like a bare <form method="post">). Hidden fields: `hidden={…}` (a dict from the view)
and/or `hidden_<name>=value` (`hidden_action="email_cancel"` → <input type="hidden" name="action" …>), after
`next=` (a hidden `next`, first). `agent_action=` names the Ask Attnd action the button runs: a button with
`confirm=` must name one that asks (confirm=True or page_confirm=True; the data-confirm-declared architecture rule
checks the templates). `disabled=True` with `reason=` keeps the button visible, greyed, with its reason as the
tooltip and its accessible description.
"""

import secrets

from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

VARIANTS = ('primary', 'secondary', 'outline', 'ghost', 'danger', 'success', 'ai')
_UNSET = object()


def _url(route, args, url):
    if url is not None:
        return url
    if route:
        return reverse(route, args=args)
    return None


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


def button(label, *, variant='secondary', small=False, icon='', confirm='', confirm_label='', agent_action='',
           name='', value='', disabled=False, reason='', button_class='', formaction='', title='', aria_label='',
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
                  variant='secondary', small=True, **options):
    hidden_fields, form_attrs, rest = split_options(options)
    if rest.pop('component_form', False):  # inside the Ask Attnd chat: the panel posts it (components/_actions.html)
        form_attrs['data-component-form'] = True
        form_attrs['data-action-form'] = None  # the panel's own busy state
    return mark_safe(form_open(context, route, args, url=url, hidden=hidden, hidden_fields=hidden_fields, next=next,
                               csrf=csrf, css_class=form_class, attrs=form_attrs)
                     + button(label, variant=variant, small=small, **rest) + '</form>')
