"""The gateway (unified capabilities, docs/web/capabilities.md): four MCP tools that reach every capability the person
may run that isn't a tool of its own, so the tool list stays small while everything stays reachable.

* ``find_actions(query, area?)``: capabilities by words (name, title, description, help, area), the person's only.
* ``describe_action(name)``: one capability's arguments (JSON schema), whether Attnd asks first, its example.
* ``run_read(name, args)``: a read (``page:…``, ``show:…``, a function read or card set, a harness read); a write is
  refused. Marked read-only, so a host can always allow it.
* ``run_action(name, args)``: a write, only after ``describe_action`` (or a refused run_action that answered with the
  schema) in this MCP session (agent/mcp_history.py ``described``); tools of their own are exempt, and so is a
  catalog capability called directly by its own name (mcp_server/service.py ``_call``: the name is explicit).

Every run goes through the same dispatch as a tool of its own (mcp_server/service.py ``dispatch``): the same
permission check, the same Ask Attnd dispatcher and the same gate (agent/gate.py ``submit``), so an always-ask
capability waits for the person exactly as when it is called directly. Its McpCall row names the capability it ran
(``tool``) and the gateway tool (``gateway``); ``gateway_usage`` reports what is run most.
"""

import re

from agent import capabilities as K

FIND, DESCRIBE, RUN_READ, RUN_ACTION = K.GATEWAY
NAMES = set(K.GATEWAY)
MAX_RESULTS = 12
STOP = {'a', 'an', 'the', 'of', 'to', 'for', 'in', 'on', 'and', 'or', 'my', 'me', 'i', 'it', 'as', 'with', 'by', 'from',
        'all', 'how', 'do', 'can', 'what', 'is', 'be', 'this', 'that'}


def definition(name):
    return K.mcp_tool(name)


def _result(data, is_error=False, text=None, **extra):
    import json
    return {'text': text or json.dumps(data, ensure_ascii=False, default=str), 'structured': data,
            'is_error': is_error, **extra}


def _error(message, **extra):
    return {'text': message, 'structured': None, 'is_error': True, **extra}


def reachable(user):
    """{name: Capability} the person may reach through the gateway: listed for them, not off on MCP, not the runners'
    own plumbing (the gateway itself, the card button)."""
    return {n: c for n, c in K.for_user(user).items()
            if c.exposure['mcp'] != 'off' and n not in NAMES and n != 'card_action'}


def resolve(user, name):
    """The capability a name means for this person (``page:`` / ``show:`` prefixes as listed), or None."""
    name = str(name or '').strip()
    return reachable(user).get(name)


def _words(text):
    return [w for w in re.findall(r'[a-z0-9]+', str(text or '').lower()) if w not in STOP and len(w) > 1]


def _how(cap):
    return cap.name if cap.exposure['mcp'] == 'core' else (RUN_READ if cap.kind == 'read' else RUN_ACTION)


def _row(cap):
    row = {'name': cap.name, 'kind': cap.kind, 'title': cap.title, 'description': cap.description, 'area': cap.area,
           'run_with': _how(cap)}
    if cap.ask == 'always':
        row['asks_first'] = True
    return row


def find(user, args):
    caps = reachable(user)
    area = str(args.get('area') or '').strip().lower()
    if area:
        caps = {n: c for n, c in caps.items() if c.area == area}
    words = _words(args.get('query'))
    areas = {}
    for cap in reachable(user).values():
        areas[cap.area] = areas.get(cap.area, 0) + 1
    if not words:
        listed = sorted(caps.values(), key=lambda c: (c.kind, c.name))[:MAX_RESULTS] if area else []
        return _result({'areas': dict(sorted(areas.items())), 'results': [_row(c) for c in listed],
                        'note': 'Give a few words (and optionally an area); then describe_action.'})
    scored = []
    for cap in caps.values():
        fields = ((_words(cap.name.replace('_', ' ')), 3), (_words(cap.title), 2), (_words(cap.area), 2),
                  (_words(cap.description), 1), (_words(cap.help), 0.5))
        score = 0
        for w in words:
            score += max((weight for found, weight in fields if any(f == w or f.startswith(w) or w.startswith(f)
                                                                    and len(f) > 3 for f in found)), default=0)
        if score:
            scored.append((-score, cap.kind != 'read', cap.name, cap))
    scored.sort(key=lambda x: x[:3])
    results = [_row(c) for *_, c in scored[:MAX_RESULTS]]
    return _result({'query': ' '.join(words), 'results': results,
                    **({} if results else {'areas': dict(sorted(areas.items()))}),
                    'note': 'describe_action(name) for the arguments, then run_read / run_action (tools of their own '
                            'are called directly).'})


def _schema(cap):
    schema = cap.schema()
    if cap.source == 'view' and cap.kind == 'read':
        schema = {**schema, 'properties': {**schema.get('properties', {}),
                                           'offset': {'type': 'integer', 'description': 'Continue a long page'}},
                  'additionalProperties': {'type': ['string', 'integer']},
                  'description': 'The URL ids; any other key is sent as a query parameter.'}
    if cap.name.startswith('show:'):
        schema = {**schema, 'description': 'The ids of one card, or items: [id sets] for several.'}
    return schema


def describe(user, args):
    cap = resolve(user, args.get('name'))
    if cap is None:
        return _error(f'Unknown action “{args.get("name")}”, or not available to you. find_actions lists them.')
    data = {**_row(cap), 'help': cap.help, 'ask': cap.ask, 'needs_recent_sign_in': cap.reauth,
            'idempotent': cap.idempotent, 'arguments': _schema(cap)}
    if cap.example is not None:
        from agent import examples
        data['example'] = examples.shown(cap.example)
    if cap.offered_by:
        data['offered_by_cards'] = list(cap.offered_by)
    if cap.ask == 'always':
        data['note'] = 'Attnd always asks the person before this runs: the result is an approval or a link.'
    return _result(data, capability=cap.name)


def run(principal, name, args):
    """One gateway call. Returns service's result dict plus 'capability' (what the McpCall row names)."""
    from agent import mcp_history
    from mcp_server import service
    args = args if isinstance(args, dict) else {}
    user = principal.user
    if name == FIND:
        return find(user, args)
    if name == DESCRIBE:
        return describe(user, args)
    cap = resolve(user, args.get('name'))
    if cap is None:
        return _error(f'Unknown action “{args.get("name")}”, or not available to you. find_actions lists them.')
    inner = args.get('args') if isinstance(args.get('args'), dict) else {}
    if name == RUN_READ and cap.kind != 'read':
        return _error(f'{cap.name} changes something: run it with run_action (after describe_action).',
                      capability=cap.name)
    if name == RUN_ACTION:
        if cap.kind != 'write':
            return _error(f'{cap.name} only reads: run it with run_read.', capability=cap.name)
        if cap.exposure['mcp'] != 'core' and not mcp_history.described(principal.grant, cap.name):
            data = describe(user, {'name': cap.name})['structured']
            return _result({'status': 'describe_first', **data}, is_error=True, capability=cap.name,
                           text=f'Not run: describe it first. {cap.name} takes these arguments; call run_action '
                                f'again with them.\n' + describe(user, {'name': cap.name})['text'])
    out = service.dispatch(principal, cap, inner)
    out['capability'] = cap.name
    return out
