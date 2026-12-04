"""The server's logger (record format v2, docs/shared/logging.md §2–3).

    from diagnostics import log
    log.error('net.request.failed', 'Stripe did not answer', status=500)
    log.caught(exc, 'storage', where='save')                 # error.caught, error level by default
    with log.span('stripe', 'checkout.session.create') as s:   # an ext.call record + a Span
        ...; s['ref'] = session.id
    with log.task_run('scheduler:watch') as t:                  # a task.run record + a TaskRun
        ...; t.detail = '3 websites'

A call gives the event, a message and fields (and an error); everything else comes from the catalogue (category,
default level), the process (source, env, app, build) and the context (req_id, user_id, event_id, screen, diag, task;
diagnostics.context). Messages are redacted (records.redact_text) and fields scrubbed (records.scrub): never typed
text, tokens, emails or query strings. Each record is also printed as one Python log line (Heroku's log) and stored
by diagnostics.capture.
"""
import logging
import time
from contextlib import contextmanager
from datetime import datetime, timezone as dt_timezone

from diagnostics import capture, context, records

python_logger = logging.getLogger('attnd.log')
LEVELS = capture.LEVELS
PYTHON_LEVEL = {'trace': logging.DEBUG, 'debug': logging.DEBUG, 'info': logging.INFO, 'notice': logging.INFO,
                'warning': logging.WARNING, 'error': logging.ERROR, 'fault': logging.CRITICAL}
_started = time.monotonic()


def _now_iso():
    return datetime.now(dt_timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def build(event, msg='', *, level=None, error=None, fields=None, cat=None):
    """A complete v2 record dict for the server (not stored)."""
    spec = records.event_spec(event) or {}
    level = level if level in LEVELS else spec.get('level', 'info')
    fields = records.scrub(fields or {}) or {}
    record = {
        'v': 2, 'ts': _now_iso(), 'mono_ms': round((time.monotonic() - _started) * 1000), 'seq': context.next_seq(),
        **context.process(), **context.envelope(),
        'event': event, 'level': level, 'cat': cat or spec.get('category', 'server'),
        'msg': records.redact_text(msg), 'f': fields,
    }
    if error:
        record['error'] = error
    record['release'] = context.release()
    flags = records.catalogue_flags(event, fields)
    if flags:
        record['flags'] = flags
    return record


def emit(level, event, msg='', error=None, **fields):
    """Log one record at `level` (None = the catalogue's level for the event)."""
    try:
        record = build(event, msg, level=level, error=error, fields=fields)
    except Exception:
        python_logger.exception('Could not build the log record %s', event, extra={'attnd_captured': True})
        return None
    python_logger.log(PYTHON_LEVEL.get(record['level'], logging.INFO), '%s %s', event, record['msg'],
                      extra={'attnd_captured': True})
    capture.store_record(record)
    return record


def trace(event, msg='', **fields):
    return emit('trace', event, msg, **fields)


def debug(event, msg='', **fields):
    return emit('debug', event, msg, **fields)


def info(event, msg='', **fields):
    return emit('info', event, msg, **fields)


def notice(event, msg='', **fields):
    return emit('notice', event, msg, **fields)


def warning(event, msg='', error=None, **fields):
    return emit('warning', event, msg, error, **fields)


def error(event, msg='', error=None, **fields):
    return emit('error', event, msg, error, **fields)


def fault(event, msg='', error=None, **fields):
    return emit('fault', event, msg, error, **fields)


def caught(exc, cat='server', where='', level='error', **fields):
    """An exception the code handled: `error.caught` (domain, code, type) with its stack, error level by default; a
    handled, expected failure passes level='warning'."""
    from diagnostics import errors
    err = errors.from_exception(exc, where)
    fields = {'domain': err['domain'], 'code': err.get('code', ''), 'type': err['type'],
              **({'where': where} if where else {}), **fields}
    record = None
    try:
        record = build('error.caught', err['message'], level=level, error=err, fields=fields, cat=cat)
    except Exception:  # Not logged: logging must never break the caller (and can't log itself)
        return None
    python_logger.log(PYTHON_LEVEL.get(level, logging.ERROR), 'error.caught %s: %s (%s)', err['type'],
                      err['message'], where, extra={'attnd_captured': True})
    capture.store_record(record)
    return record


def from_logging(log_record):
    """A Python logging.LogRecord (warning or above, captured by CaptureHandler) → a stored server record."""
    from diagnostics import errors
    level = ('fault' if log_record.levelno >= logging.CRITICAL else 'error' if log_record.levelno >= logging.ERROR
             else 'warning')
    fields = {'logger': log_record.name[:80], 'func': str(log_record.funcName)[:80], 'line': log_record.lineno,
              'module': str(log_record.module)[:80]}
    err = None
    exc = log_record.exc_info[1] if log_record.exc_info and log_record.exc_info[1] is not None else None
    if exc is not None:
        err = errors.from_exception(exc, f'{log_record.module}.{log_record.funcName}')
    try:
        message = log_record.getMessage()
    except Exception:  # Not logged: a bad format string: the raw message is stored
        message = str(log_record.msg)
    record = build('server.exception' if err else 'server.log', message, level=level, error=err, fields=fields)
    capture.store_record(record)
    return record


# ---------------------------------------------------------------------------
# Spans: calls to outside services
# ---------------------------------------------------------------------------

SPAN_FIELDS = ('status', 'ok', 'cost_usd', 'model', 'tokens_in', 'tokens_out', 'ref')


@contextmanager
def span(kind, op, /, **detail):
    """Time one call to an outside service. Yields a dict the caller may fill: status, ok, cost_usd, model, tokens_in,
    tokens_out, ref (the service's own id). An exception marks it failed (and is re-raised)."""
    s = {'status': '', 'ok': True, **detail}
    started = time.monotonic()
    ts = datetime.now(dt_timezone.utc)
    try:
        yield s
    except BaseException as exc:
        s['ok'] = False
        s['status'] = s.get('status') or type(exc).__name__
        raise
    finally:
        try:
            _finish_span(kind, op, s, ts, round((time.monotonic() - started) * 1000))
        except Exception:  # Not logged: logging must never break the caller (and can't log itself)
            pass


def _finish_span(kind, op, s, ts, ms):
    ctx = context.current()
    if ctx:
        ctx['ext_ms'] = ctx.get('ext_ms', 0) + ms
    status = str(s.get('status', ''))[:24]
    ok = bool(s.get('ok', True))
    detail = {k: v for k, v in s.items() if k not in ('status', 'ok', 'cost_usd') and v not in (None, '')}
    detail = records.scrub(detail) or {}
    cost = s.get('cost_usd')
    capture.store_span({
        'req_id': ctx.get('req_id', ''), 'task': ctx.get('task', ''), 'task_uid': ctx.get('task_uid'),
        'ts': ts.isoformat(), 'kind': kind, 'op': op, 'ms': ms, 'status': status, 'ok': ok,
        'cost_usd': float(cost) if cost not in (None, '') else None, 'detail': detail})
    fields = {'service': kind, 'op': op, 'ms': ms, 'ok': ok, **({'status': status} if status else {}),
              **{k: detail[k] for k in ('model', 'tokens_in', 'tokens_out', 'ref') if k in detail}}
    if cost not in (None, ''):
        fields['cost_usd'] = round(float(cost), 6)
    emit('debug' if ok else 'warning', 'ext.call', f'{kind} {op} {"ok" if ok else "failed"} in {ms} ms', **fields)


# ---------------------------------------------------------------------------
# Task runs
# ---------------------------------------------------------------------------

class TaskHandle:
    def __init__(self):
        self.outcome = 'ok'
        self.detail = ''
        self.event_id = None
        self.user_id = None
        self.code = ''
        self.error = None

    def skip(self, detail=''):
        self.outcome, self.detail = 'skipped', detail or self.detail

    def fail(self, detail='', code='', exc=None):
        """Mark the run failed. `code` keeps failures of different kinds in different error groups (the group of a
        failed run without a stack is its task name + code); `exc`, an exception the task caught itself, is recorded
        with its stack, so it groups by where it was raised."""
        self.outcome, self.detail = 'failed', detail or self.detail
        self.code = code or self.code
        if exc is not None:
            self.error = exc


@contextmanager
def task_run(name, key='', *, trigger='', event_id=None, user_id=None, attempt=None, reraise=True):
    """One background task / scheduler step / AI job / Studio or Ask Attnd run: its context (task = key or name),
    its database time, a TaskRun and a task.run record, plus the job's row for Platform → Jobs (background.runs: written
    at the start and at the end; recording never breaks the job). An exception marks it failed, is logged as
    server.exception and re-raised (unless reraise=False)."""
    from background import runs
    from diagnostics import db_watch, errors
    handle = TaskHandle()
    handle.event_id, handle.user_id = event_id, user_id
    uid = capture.new_uid()
    started = time.monotonic()
    ts = datetime.now(dt_timezone.utc)
    err = None
    job = runs.start(name, key, trigger=trigger, event_id=event_id, user_id=user_id, ts=ts)
    jobs = [*(context.current().get('jobs') or ()), job] if job else None
    with context.scope(task=(key or name)[:80], task_uid=uid, event_id=event_id, user_id=user_id, jobs=jobs) as ctx, \
            db_watch.watching(ctx):
        try:
            yield handle
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit, GeneratorExit)):
                raise
            handle.outcome = 'failed'
            handle.detail = handle.detail or records.first_line(f'{type(exc).__name__}: {exc}', 300)
            err = errors.from_exception(exc, name)
            if reraise:
                raise
        finally:
            try:
                ms = round((time.monotonic() - started) * 1000)
                ctx['event_id'] = handle.event_id or ctx.get('event_id')
                ctx['user_id'] = handle.user_id or ctx.get('user_id')
                failed = handle.outcome == 'failed'
                if failed and err is None and handle.error is not None:
                    err = errors.from_exception(handle.error, name)
                record = build('task.run', f'{name} {handle.outcome} in {ms} ms', level='error' if failed else 'info',
                               error=err, fields={'name': name, 'outcome': handle.outcome, 'ms': ms,
                                                  **({'trigger': trigger} if trigger else {}),
                                                  **({'attempt': attempt} if attempt else {}),
                                                  **({'event_id': ctx['event_id']} if ctx.get('event_id') else {}),
                                                  **({'detail': handle.detail} if handle.detail else {})})
                fingerprint = None
                if failed:
                    record['error'] = record.get('error') or {'type': 'TaskFailed', 'domain': name,
                                                              'message': handle.detail,
                                                              **({'code': handle.code} if handle.code else {})}
                    fingerprint = errors.fingerprint('server', 'task.run', record['error'], record['f'])
                capture.store_record(record)
                capture.release_buffer(ctx, records=failed)
                capture.put('task', {
                    'uid': uid, 'name': name, 'key': key, 'ts': ts.isoformat(), 'outcome': handle.outcome, 'ms': ms,
                    'trigger': trigger, 'attempt': attempt, 'event_id': ctx.get('event_id'),
                    'user_id': ctx.get('user_id'), 'detail': handle.detail, 'db_ms': round(ctx['db']['ms']),
                    'db_queries': ctx['db']['queries'], 'fingerprint': fingerprint, 'release': context.release()})
            except Exception:  # Not logged: logging must never break the caller (and can't log itself)
                fingerprint = None
            runs.finish(job, outcome=handle.outcome, ms=round((time.monotonic() - started) * 1000),
                        detail=handle.detail, event_id=handle.event_id or ctx.get('event_id'),
                        user_id=handle.user_id or ctx.get('user_id'), fingerprint=fingerprint or '')
