"""The tool list Ask Attnd offers the model, built once from the registry.

One definition, many runners: the in-app chat's loop (agent/loop.py) takes its tools from here, and the MCP server
generates its list from the same capabilities (agent/capabilities.py, mcp_server/service.py ``tools``), so a tool is
offered by the same rules everywhere: who may run it, and its tier (core: loaded up front; catalog: the chat defers it
and the model finds it with the API's tool search, MCP reaches it through the gateway). Nothing in this module runs a
tool; runners do that through agent/internal.py.
"""

from agent import registry

FIXED_TOOLS = [
    {'name': 'read_page', 'description': 'Open a console page as the person and read it as text (headings, values, '
                                         'tables, links with ids). Long pages continue with offset.',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['path', 'offset'], 'properties': {
         'path': {'type': 'string', 'description': 'a console path, e.g. /console/events/12/schedule/'},
         'offset': {'type': ['integer', 'null'], 'description': 'continue a long page from this character'}}},
     'strict': True},
    {'name': 'list_pages', 'description': 'The console pages you can open (for one event, or all).',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['event_id'], 'properties': {
         'event_id': {'type': ['integer', 'null'], 'description': 'only this event\'s pages'}}}, 'strict': True},
    {'name': 'list_events', 'description': 'The person\'s events (upcoming and past) with ids and codes; hidden '
                                          'events are left out (search_events finds them).',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': [], 'properties': {}},
     'strict': True},
    {'name': 'search_events', 'description': 'Find the person\'s events by name or code (hidden ones too).',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['query'], 'properties': {
         'query': {'type': 'string'}}}, 'strict': True},
    {'name': 'ask_user', 'description': 'Ask the person one short question and wait for the answer. Only when it '
                                        'is truly ambiguous; pass the possible answers as options (tappable chips).',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['question', 'options'],
                    'properties': {
                        'question': {'type': 'string'},
                        'options': {'type': ['array', 'null'], 'items': {'type': 'string'},
                                    'description': '2-6 short answers the person can tap (e.g. the event days), or '
                                                   'null for an open question'}}}, 'strict': True},
    {'name': 'platform_help', 'description': 'How-to answers about Attnd (accounts, passwords, passkeys, team, '
                                             'publishing, notifications, QR codes, imports, layout, history, Studio, '
                                             'billing) with the exact console page links to give.',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': [], 'properties': {}},
     'strict': True},
    {'name': 'remember', 'description': 'Remember a lasting preference or correction of the person\'s for next time '
                                        '("always call it Main Stage", "notifications short and friendly", "24-hour '
                                        'times", "default category Food"). Only when they say it should apply from '
                                        'now on, or correct you twice. Not facts about the event (those go in the '
                                        'event), never secrets.',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['note', 'event_id'], 'properties': {
         'note': {'type': 'string', 'description': 'one short sentence, e.g. "Call the big stage Main Stage"'},
         'event_id': {'type': ['integer', 'null'], 'description': 'only for this event, or null for every event'}}},
     'strict': True},
    {'name': 'finish', 'description': 'End the run with a short summary for the person, and 2-4 follow-ups they '
                                      'might tap next.',
     'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['summary', 'suggest'],
                    'properties': {
                        'summary': {'type': 'string'},
                        'suggest': {'type': ['array', 'null'], 'items': {'type': 'string'},
                                    'description': '2-4 short follow-up requests in the person\'s words (e.g. "Show '
                                                   'the schedule", "Add a location", "Send a notification"), or null'}}},
     'strict': True},
]


def chat_tier(spec):
    """How the chat reaches a write or function read (`spec`: a registry Action or Read), the same tiers as MCP
    (docs/web/capabilities.md): a declared chat tier wins; else MCP's core is the chat's core too, and everything
    else is catalog: sent with ``defer_loading`` and found with the API's tool search (agent/providers.py)."""
    if spec.exposure.get('chat'):
        return spec.exposure['chat']
    return 'core' if spec.exposure.get('mcp') == 'core' else 'catalog'


def _tool(definition, tier):
    return {**definition, 'defer': True} if tier == 'catalog' else definition


def function_tools(user):
    """The function reads (``@capability``) the chat offers this person: their own tool each, deferred unless core."""
    return [_tool({'name': r.name, 'description': r.definition()['description'], 'parameters': r.params},
                  chat_tier(r))
            for r in registry.function_reads().values()
            if r.fn is not None and registry.allowed(r, user) and chat_tier(r) != 'off']


def tools_for(user, run=None):
    """Every tool the chat sends for this person: the harness tools and their core capabilities loaded up front, every
    other write and function read they may run marked ``defer`` (the provider sends it with ``defer_loading`` next to
    the tool search tool). The list depends only on the person, never on the request (`run` is kept for the callers),
    so it is the same on every call of a run and across runs: the prompt cache holds."""
    from agent import components
    from agent.proposals import TOOL as PROPOSE_TOOL
    from agent.search_tool import TOOL as SEARCH_TOOL
    writes = [_tool(registry.tool_definition(a), chat_tier(a)) for a in registry.writes_for(user).values()
              if chat_tier(a) != 'off']
    tools = (FIXED_TOOLS + [PROPOSE_TOOL, SEARCH_TOOL] + components.tool_definitions(user) + function_tools(user)
             + writes)
    return [t for t in tools if not t.get('defer')] + [t for t in tools if t.get('defer')]


# ---------------------------------------------------------------------------
# MCP clients (mcp_server/ generates its list from agent/capabilities.py)
# ---------------------------------------------------------------------------

# Ask Attnd's own reads that make sense without the chat, as MCP tools of their own (agent/capabilities.py: no
# ask_user / finish / show / fill_form / remember / propose_changes: those talk to the person in the chat).
MCP_FIXED = ('list_events', 'search_events', 'read_page', 'list_pages', 'platform_help')


def run_tool(run, name, args, call_id):
    """Run one tool for a runner without a model (MCP): exactly the chat's dispatcher (agent/loop.py), so steps,
    permissions, history and gates are the same. Returns (text, waiting step or None). An always-ask action doesn't
    run: its step waits for the person's Confirm (a button step, which runs without the model once confirmed)."""
    from types import SimpleNamespace

    from agent import loop
    from agent.models import AgentRun, AgentStep
    call = SimpleNamespace(name=name, args=args if isinstance(args, dict) else {}, id=call_id)
    try:
        return loop._call(run, call), None
    except loop.Pause as pause:  # Not logged: control flow: the action waits for the person
        step = pause.step
        if step.confirm_state != AgentStep.CONFIRM_PENDING:
            return 'That needs a reply in the chat; MCP clients can\'t answer it.', None
        step.kind = AgentStep.KIND_BUTTON  # confirmed through loop.confirm → _run_button, no model to resume
        step.save(update_fields=['kind'])
        AgentRun.objects.filter(pk=run.pk).update(status=AgentRun.WAITING_CONFIRMATION)
        return step.confirm_summary, step
    except loop.Finished as done:  # Not logged: control flow: the model called finish
        return done.summary, None
