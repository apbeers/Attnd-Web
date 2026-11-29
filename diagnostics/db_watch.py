"""Database time per request / task (docs/shared/logging.md §5): query count and ms through `connection.execute_wrapper`;
a query over `SLOW_MS` (300) is a `db.slow` record (warning) and a `sql` span, its SQL as a template (values → ?)."""
import re
import time
from contextlib import contextmanager

from django.db import connection

SLOW_MS = 300
_STRING = re.compile(r"'(?:[^']|'')*'")
_NUMBER = re.compile(r'(?<![\w$])-?\d+(?:\.\d+)?\b')
_IN_LIST = re.compile(r'\((?:\s*\?\s*,)+\s*\?\s*\)')
_SPACE = re.compile(r'\s+')


def template(sql):
    """SQL with every value replaced by ?, lists folded, whitespace collapsed, ≤ 1,000 chars."""
    text = str(sql or '').replace('%s', '?')
    text = _STRING.sub('?', text)
    text = _NUMBER.sub('?', text)
    text = _IN_LIST.sub('(?…)', text)
    return _SPACE.sub(' ', text).strip()[:1000]


class _Wrapper:
    def __init__(self, ctx):
        self.ctx = ctx

    def __call__(self, execute, sql, params, many, context):
        from diagnostics import capture
        if capture.busy():
            return execute(sql, params, many, context)
        started = time.monotonic()
        try:
            return execute(sql, params, many, context)
        finally:
            ms = (time.monotonic() - started) * 1000
            db = self.ctx.get('db')
            if db is not None:
                db['ms'] += ms
                db['queries'] += 1
            if ms >= SLOW_MS:
                _slow(sql, ms, context)


def _slow(sql, ms, context):
    from datetime import datetime, timedelta, timezone as dt_timezone

    from diagnostics import capture, log
    from diagnostics import context as log_context
    ctx = log_context.current()
    sql_text = template(sql)
    started = datetime.now(dt_timezone.utc) - timedelta(milliseconds=ms)
    rows = getattr(context.get('cursor'), 'rowcount', None) if isinstance(context, dict) else None
    capture.store_span({'req_id': ctx.get('req_id', ''), 'task': ctx.get('task', ''), 'task_uid': ctx.get('task_uid'),
                        'ts': started.isoformat(), 'kind': 'sql', 'op': sql_text[:120], 'ms': round(ms),
                        'status': '', 'ok': True, 'detail': {'sql': sql_text}})
    log.warning('db.slow', f'SQL took {round(ms)} ms', ms=round(ms), sql=sql_text,
                **({'rows': rows} if isinstance(rows, int) and rows >= 0 else {}))


@contextmanager
def watching(ctx):
    """Count this thread's queries into ctx['db'] while inside."""
    from diagnostics import capture
    if not capture.enabled():
        yield
        return
    with connection.execute_wrapper(_Wrapper(ctx)):
        yield
