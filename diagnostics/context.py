"""The log context (docs/shared/logging.md §3): what every server record says about where it came from.

Two layers:

- **process facts**, once per process: `source` (server), `env` (prod on production (attnd.environment), else dev),
  `app` (the git sha, short: HEROKU_SLUG_COMMIT / SOURCE_VERSION, else `git rev-parse`), `build` (Heroku's release,
  HEROKU_RELEASE_VERSION, e.g. v240), `os` (the Python version) and `model` (the dyno, DYNO).
- **the current context**, a `contextvars` dict set by the request middleware (req_id, router_id, user_id, event_id,
  screen, diag, platform, app version of the calling app), by `diagnostics.log.task_run` (task) and the Ask Attnd loop
  (task = agent:<run>). Nested scopes (Ask Attnd's internal requests inside a run) see the outer values and add their
  own; leaving a scope restores the outer one.

Each scope also carries a `buffer`: records below info and spans wait there and are stored only when the request is
kept (error, slow, sampled, debug session) or always for tasks (diagnostics.capture).
"""
import contextvars
import os
import platform
import subprocess
import threading
from contextlib import contextmanager
from functools import lru_cache

from django.conf import settings

_current = contextvars.ContextVar('attnd_log_context', default=None)
_seq_lock = threading.Lock()
_seq = 0

# Keys copied into a record's envelope from the context (the rest are bookkeeping).
ENVELOPE_KEYS = ('event_id', 'req_id', 'user_id', 'diag', 'screen', 'task', 'session_id')


@lru_cache(maxsize=1)
def _git_sha():
    sha = os.getenv('HEROKU_SLUG_COMMIT') or os.getenv('SOURCE_VERSION') or ''
    if not sha:
        try:
            sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=settings.BASE_DIR, capture_output=True, text=True,
                                 timeout=2).stdout.strip()
        except Exception:  # Not logged: no git checkout (Heroku): the sha stays empty
            sha = ''
    return sha[:12]


def env():
    from attnd import environment
    return 'prod' if environment.is_production() else 'dev'


@lru_cache(maxsize=1)
def process():
    """The process facts of every server record."""
    return {'source': 'server', 'env': env(), 'app': _git_sha(), 'build': os.getenv('HEROKU_RELEASE_VERSION', ''),
            'os': f'Python {platform.python_version()}', 'model': os.getenv('DYNO', '')}


def release():
    """What a server error's release is compared by (Heroku's release, else the git sha)."""
    facts = process()
    return facts['build'] or facts['app']


def next_seq():
    global _seq
    with _seq_lock:
        _seq += 1
        return _seq


def current():
    """The current context dict (never None; an empty one outside any scope)."""
    return _current.get() or {}


@contextmanager
def scope(**values):
    """A nested context: the outer values plus these, with its own buffer. Yields the (mutable) dict."""
    outer = _current.get() or {}
    inner = {k: v for k, v in outer.items() if k not in ('buffer', 'db')}
    inner.update({k: v for k, v in values.items() if v not in (None, '')})
    inner['buffer'] = []
    inner['db'] = {'ms': 0.0, 'queries': 0}
    token = _current.set(inner)
    try:
        yield inner
    finally:
        _current.reset(token)


def update(**values):
    """Add values to the current scope (e.g. the user once authentication has run)."""
    ctx = _current.get()
    if ctx is not None:
        ctx.update({k: v for k, v in values.items() if v not in (None, '')})


def envelope():
    """The context part of a record's envelope."""
    ctx = current()
    return {k: ctx[k] for k in ENVELOPE_KEYS if ctx.get(k) not in (None, '')}
