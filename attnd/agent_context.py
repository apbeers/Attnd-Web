"""Which Ask Attnd run and step the current request belongs to (for logs and History summaries).

In the kit so the core (events.content's revision summaries) and the console (History, Undo) can read it without
importing Ask Attnd; `agent/internal.py` sets it while it runs a console view for a run step."""

import contextlib
import contextvars

_current = contextvars.ContextVar('agent_step', default=None)
_via = contextvars.ContextVar('agent_via', default='')


@contextlib.contextmanager
def acting(run, step=None, via=''):
    """`via`: how History names where the change came from (HistoryRecord.via; agent/gate.py)."""
    token = _current.set((run.pk, step.seq if step else 0))
    via_token = _via.set(via)
    try:
        yield
    finally:
        _current.reset(token)
        _via.reset(via_token)


def current():
    """(run id, step seq) while Ask Attnd runs a view, else None."""
    return _current.get()


def via():
    """While Ask Attnd runs a view: the HistoryRecord.via its origin gives (MCP, an MCP card), else ''."""
    return _via.get()
