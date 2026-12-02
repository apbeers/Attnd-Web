"""Which Ask Attnd run and step the current request belongs to (for logs and History summaries).

In the kit so the core (events.content's revision summaries) and the console (History, Undo) can read it without
importing Ask Attnd; `agent/internal.py` sets it while it runs a console view for a run step."""

import contextlib
import contextvars

_current = contextvars.ContextVar('agent_step', default=None)


@contextlib.contextmanager
def acting(run, step=None):
    token = _current.set((run.pk, step.seq if step else 0))
    try:
        yield
    finally:
        _current.reset(token)


def current():
    """(run id, step seq) while Ask Attnd runs a view, else None."""
    return _current.get()
