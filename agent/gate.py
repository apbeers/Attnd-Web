"""The one confirmation gate (unified capabilities, docs/web/capabilities.md): whether an action waits for the person,
the waiting step, the person's answer, and how History names where a change came from.

**Whether to ask depends only on the action** (``ask='always'`` and ``reauth`` on its ``@agent_action``), never on
where the call came from. The origin only picks how the person answers and what History says:

* ``chat``: the model in the Ask Attnd chat. The run pauses; the chat's confirm card answers (agent:confirm).
* ``chat_card``: a button or form of a chat card (agent/components.py ``act``). The confirm card answers.
* ``mcp``: an MCP client's model (mcp_server/service.py). The client's approval prompt where it supports one, else
  the confirmation link (``/console/mcp/confirm/<step>/``).
* ``mcp_card``: a button or form of an MCP App card (mcp_server/card_tool.py). The confirmation link only (the host
  forwards the result to the card, not to the person).

Every waiting step is single use and bound to the hash of exactly its arguments (``loop.confirm``). An action with
``reauth`` also needs the person's own sign-in from the last 20 minutes when they confirm (console/recent_auth.py);
over MCP that can only be checked in the browser, so it never goes through the chat's approval prompt.
"""

from agent import registry

ORIGINS = ('chat', 'chat_card', 'mcp', 'mcp_card')


def asks(action):
    """Does this action wait for the person's confirmation (on every surface)?"""
    return action.ask == 'always'


def needs_reauth(tool):
    """Does releasing this waiting action need a recent sign-in of the person (console/recent_auth.py)?"""
    action = registry.registry()['writes'].get(tool)
    return bool(action and action.reauth)


def summary(run, action, args):
    """What the person is asked to confirm."""
    from agent.internal import ActionContext
    from agent.summaries import default
    ctx = ActionContext(run, action, args)
    return action.summary(ctx) if action.summary else default(ctx)


def submit(run, action, args, origin, call_id=''):
    """The action with these (already cleaned) arguments from `origin`: a step waiting for the person when it always
    asks (nothing runs), else None and the caller runs it. A model's call in the chat pauses its run on that step
    (the caller raises loop.Pause); every other origin's step is a button step that loop.confirm runs by itself."""
    from agent import loop
    from agent.models import AgentStep
    if origin not in ORIGINS:
        raise ValueError(f'unknown origin {origin}')
    if not asks(action):
        return None
    text = summary(run, action, args)
    kind = AgentStep.KIND_TOOL if origin == 'chat' else AgentStep.KIND_BUTTON
    fields = {'call_id': call_id} if call_id else {}
    return loop.add_step(run, kind=kind, tool=action.name, arguments=args, event_id=args.get('event_id'),
                         text=f'Waiting for your confirmation: {text}', confirm_state=AgentStep.CONFIRM_PENDING,
                         confirm_summary=text, confirm_hash=loop.args_hash(action.name, args), **fields)


def answer(run, step_id, decision, posted_hash=''):
    """The person's answer to a waiting step: 'confirm' (with the hash the confirmation showed) or 'cancel'. Raises
    loop.GateError when nothing matching waits. The recent sign-in check is the caller's (it has the request)."""
    from agent import loop
    if decision == 'confirm':
        return loop.confirm(run, step_id, posted_hash)
    return loop.cancel(run, step_id)


def origin_of(run, component=''):
    """Where a run's internal request comes from: an MCP App card (its run says so, or it posts a card's form), an
    MCP client's model, or Ask Attnd (the chat's model and its confirmed buttons)."""
    from agent.models import AgentRun
    if run.source == AgentRun.SOURCE_MCP:
        return 'mcp_card' if component or (run.state or {}).get('origin') == 'mcp_card' else 'mcp'
    return 'chat'


def via(origin):
    """HistoryRecord.via for a change an internal request made from `origin`."""
    from console.models import HistoryRecord
    return {'mcp': HistoryRecord.VIA_MCP, 'mcp_card': HistoryRecord.VIA_MCP_CARD}.get(origin, HistoryRecord.VIA_AGENT)
