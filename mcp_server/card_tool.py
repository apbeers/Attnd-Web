"""``card_action``: a button or form in an Attnd card that a chat client draws (MCP Apps, docs/web/mcp.md → Cards that
work). The app (mcp_server/templates/mcp_server/event_overview_app.html) binds every ``[data-component-act]`` button
and ``form[data-component-form]`` with the chat's own script (agent/static/agent/card-actions.js) and calls this tool
through the host bridge (``tools/call``): no credential in the HTML, the person's OAuth grant runs it.

The tool is app-only (``_meta.ui.visibility: ["app"]``): the model never sees it. What a click means is decided by
``agent.card_actions`` exactly as for the chat's working cards; then:

* an always-ask action (``confirm=True``, or a form whose submit always asks) only makes a step waiting for the
  person, answered on the confirmation page (``/console/mcp/confirm/<step>/``; the card shows "Confirm in Attnd").
  It never asks in the chat here: the host forwards the result to the card, not to the person;
* anything else posts the form to its view as the person, through the grant's session (``agent.internal``), so the
  view's permission checks, validation, History and Undo apply; the card is drawn again from the result.
"""

from django.conf import settings
from django.urls import reverse

from mcp_server import cards

DESCRIPTION = ('Run a button or form of an Attnd card the person tapped (only the card itself calls this). '
               'Always-ask actions return a confirmation link instead of running.')


def definition():
    return {
        'name': 'card_action', 'title': 'Attnd card button', 'description': DESCRIPTION,
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['card'], 'properties': {
            'card': {'type': 'string', 'description': 'The card reference (data-card)'},
            'action': {'type': 'string', 'description': 'An always-ask button or form: the action name'},
            'params': {'type': 'object', 'description': "The button's own values",
                       'additionalProperties': {'type': 'string'}},
            'url': {'type': 'string', 'description': "A form's address"},
            'fields': {'type': 'object', 'description': "The form's values: name → value or [values]"}}},
        '_meta': {'ui': {'resourceUri': 'ui://attnd/card.html', 'visibility': ['app']}},
    }


def _result(text, status, is_error=False, **structured):
    return {'text': text, 'is_error': is_error, 'structured': {'status': status, **structured}}


def _card_html(principal, name, ids):
    """The card drawn again after a change (a deleted row says so)."""
    try:
        found = cards.render(principal.user, name, [ids])
    except Exception:  # Not logged: gone or no access after the change; the card says so
        found = []
    if not found:
        return cards.wrap(principal, name, ids, '<p class="small muted">No longer there (deleted, or no access).</p>')
    found_ids, _, html = found[0]
    return cards.wrap(principal, name, found_ids, html)


def run(principal, args):
    from agent import card_actions as A
    from agent import internal
    from agent.models import AgentRun
    from mcp_server.service import _finish, _run
    user = principal.user
    try:
        name, ids = cards.card_from_ref(principal, args.get('card'))
    except ValueError as exc:  # Not logged: an old or foreign card, answered to the card
        return _result(str(exc), 'refused', is_error=True, error=str(exc))
    fields = args.get('fields') if isinstance(args.get('fields'), dict) else {}
    post = A.posted_dict(fields)
    try:
        if args.get('url'):
            sub = A.offered(user, name, ids, url=str(args['url']), posted=post)
        else:
            params = args.get('params') if isinstance(args.get('params'), dict) else {}
            sub = A.offered(user, name, ids, action=str(args.get('action') or ''), params=params)
    except A.Refused as exc:  # Not logged: not offered (any more) or not theirs, answered to the card
        return _result(str(exc), 'refused', is_error=True, error=str(exc))
    base = {'record_tool': sub.action.name, 'write': True}
    run_ = _run(principal, sub.action.name, {'event_id': sub.ids.get('event_id')}, origin='mcp_card')
    if sub.gated:
        again = A.invalid_form(user, sub, post)
        if again is not None:
            from console import components as C
            html = cards.wrap(principal, name, ids, cards.for_app(
                C.render(sub.component, again, None, surface='chat', uid=C.new_uid()), user))
            _finish(run_, AgentRun.DONE, summary='Form errors')
            return {**_result('Not sent: check the form.', 'invalid', html=html), **base}
        step = A.wait(run_, sub.action, A.tool_args(sub, post), 'mcp_card')
        url = settings.SITE_URL + reverse('mcp:confirm', kwargs={'step_id': step.pk})
        text = (f'Waiting for confirmation: {step.confirm_summary}\nNothing happens until the person confirms it in '
                f'Attnd: {url}')
        AgentRun.objects.filter(pk=run_.pk).update(summary=text[:2000])
        return {**_result(text, 'waiting_for_confirmation', confirm_url=url, summary=step.confirm_summary),
                **base, 'card_step': step.pk}
    data = {k: post.getlist(k) for k in post}
    try:
        response = internal.request(run_, 'POST', sub.path, data=data, accept_json=sub.action.json,
                                    component=sub.component)
    except internal.Signedout as exc:  # Not logged: the grant's session ended; kept on the run
        _finish(run_, AgentRun.FAILED, error=str(exc))
        return {**_result(str(exc), 'error', is_error=True, error=str(exc)), **base}
    body = response.json() if response.is_json else None
    body = body if isinstance(body, dict) else {}
    if response.status in (403, 404) and not body.get('reauth'):
        text = 'Not found, or you don\'t have access to it.'
        _finish(run_, AgentRun.FAILED, error=text)
        return {**_result(text, 'error', is_error=True, error=text), **base}
    if body.get('reauth'):  # a sensitive action: the person confirms it's them in the browser first
        url = settings.SITE_URL + body['reauth'] if str(body['reauth']).startswith('/') else str(body['reauth'])
        text = str(body.get('error') or 'Confirm it\'s you in Attnd first.')
        _finish(run_, AgentRun.FAILED, error=text)
        return {**_result(text, 'reauth', is_error=True, error=text, open=url), **base}
    if body.get('invalid') and body.get('html'):  # errors, in place
        _finish(run_, AgentRun.DONE, summary='Form errors')
        html = cards.wrap(principal, name, ids, cards.for_app(body['html'], user))
        return {**_result('Not saved: check the form.', 'invalid', html=html), **base}
    link = body.get('open') or (body.get('url') if sub.action.json else '')
    location = str(body.get('location') or response.location or '')
    if not link and location.startswith('https://') and not location.startswith(settings.SITE_URL):
        link = location  # a redirect away from Attnd (Stripe's portal): open it
    if body.get('error') and not body.get('saved'):
        text = str(body['error'])
        _finish(run_, AgentRun.FAILED, error=text)
        return {**_result(text, 'error', is_error=True, error=text), **base}
    if response.status >= 400:
        text = 'That didn\'t work. Please try again, or use the console.'
        _finish(run_, AgentRun.FAILED, error=f'HTTP {response.status}')
        return {**_result(text, 'error', is_error=True, error=text), **base}
    said = [str(m) for m in body.get('messages') or []] or [text for _, text in response.messages]
    text = ' '.join(said) or (f'{sub.action.label()}: opening it.' if link else f'Done: {sub.action.label()}.')
    _finish(run_, AgentRun.DONE, summary=text[:300])
    out = _result(text, 'done', html=_card_html(principal, name, ids), messages=said,
                  undo=body.get('undo') if isinstance(body.get('undo'), int) else response.undo)
    if link and str(link).startswith('https://'):
        out['structured']['open'] = str(link)
    return {**out, **base}
