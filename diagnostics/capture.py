"""Server capture (docs/shared/logging.md §3, §5): records, kept requests, spans and task runs → Postgres, never in the
request path.

Everything goes through `put(kind, item)` into an in-memory queue; one background thread per process writes it in
batches every ~2 s (`FLUSH_SECONDS`) and once more at exit. `settings.DIAGNOSTICS_CAPTURE`:

- `thread` (default): the background writer;
- `sync`: written at once (tests: a failure there never breaks the caller, each write is its own savepoint);
- `off`: nothing is stored (the default in tests, so query counts stay what they were).

What is stored (`store_record`): server records at info or above; debug / trace records and spans wait in their
request's or task's buffer (diagnostics.context) and are stored with a kept request (error, slow, sampled, debug
session) or a task run; outside any scope, spans are stored and debug records dropped. While the diagnostics tables
are over their cap only records at error or above are stored.

`CaptureHandler` sits on the root logger (and on the loggers that don't propagate) at WARNING: every Python log line
at warning or above becomes a `server.log` record, with its traceback a `server.exception` record (docs/shared/logging.md).
The writer's own logger (`diagnostics.capture`) is never captured, and a thread-local guard stops recursion.
"""
import atexit
import logging
import os
import queue
import sys
import threading
import time
import uuid
from datetime import datetime
from datetime import timezone as dt_timezone

from django.conf import settings

from diagnostics import context

logger = logging.getLogger('diagnostics.capture')
FLUSH_SECONDS = 2.0
MAX_QUEUE = 20000
MAX_BATCH = 2000
MAX_BUFFER = 200  # buffered records / spans per request or task
LEVELS = ('trace', 'debug', 'info', 'notice', 'warning', 'error', 'fault')
INFO, WARNING, ERROR = LEVELS.index('info'), LEVELS.index('warning'), LEVELS.index('error')

_queue = queue.Queue(MAX_QUEUE)
_guard = threading.local()
_thread = None
_thread_pid = None
_thread_lock = threading.Lock()
_wake = threading.Event()
dropped = 0


def mode():
    value = getattr(settings, 'DIAGNOSTICS_CAPTURE', 'thread')
    return value if value in ('thread', 'sync', 'off') else 'thread'


def enabled():
    return mode() != 'off'


def busy():
    """True while this thread is writing (log lines from inside the writer are not captured)."""
    return getattr(_guard, 'on', False)


# ---------------------------------------------------------------------------
# Putting things in
# ---------------------------------------------------------------------------

def put(kind, item):
    """Queue one item ('record', 'request', 'span', 'task'). Never raises, never blocks."""
    global dropped
    if not enabled():
        return
    if mode() == 'sync':
        write([(kind, item)])
        return
    try:
        _queue.put_nowait((kind, item))
    except queue.Full:  # Not logged: counted in `dropped` and reported as logging.dropped
        dropped += 1
        return
    _ensure_thread()


def level_of(record):
    try:
        return LEVELS.index(record.get('level'))
    except ValueError:  # Not logged: an unknown level counts as info
        return INFO


def store_record(record):
    """A finished server record: buffered in its scope when below info, else queued."""
    if not enabled():
        return
    ctx = context.current()
    if level_of(record) < INFO:
        buffer = ctx.get('buffer')
        if buffer is not None and len(buffer) < MAX_BUFFER:
            buffer.append(('record', record))
        return
    put('record', record)


def store_span(span):
    if not enabled():
        return
    ctx = context.current()
    buffer = ctx.get('buffer')
    if buffer is None:
        put('span', span)
    elif len(buffer) < MAX_BUFFER:
        buffer.append(('span', span))


def release_buffer(ctx, records=True, **extra):
    """Queue what a scope buffered (spans always; debug records only when `records`), with `extra` on spans."""
    for kind, item in ctx.get('buffer') or ():
        if kind == 'record' and not records:
            continue
        if kind == 'span':
            item = {**item, **extra}
        put(kind, item)
    ctx['buffer'] = []


# ---------------------------------------------------------------------------
# The writer
# ---------------------------------------------------------------------------

def _ensure_thread():
    global _thread, _thread_pid
    if _thread is not None and _thread.is_alive() and _thread_pid == os.getpid():
        if _queue.qsize() >= MAX_BATCH:
            _wake.set()
        return
    with _thread_lock:
        if _thread is not None and _thread.is_alive() and _thread_pid == os.getpid():
            return
        _thread = threading.Thread(target=_main, name='diagnostics-capture', daemon=True)
        _thread_pid = os.getpid()
        _thread.start()


def _drain(limit=MAX_BATCH):
    items = []
    while len(items) < limit:
        try:
            items.append(_queue.get_nowait())
        except queue.Empty:  # Not logged: the queue is drained
            break
    return items


def _main():
    from django.db import close_old_connections, connection
    while True:
        _wake.wait(FLUSH_SECONDS)
        _wake.clear()
        items = _drain()
        if not items:
            continue
        close_old_connections()
        try:
            write(items)
        finally:
            connection.close()  # give the connection back to the pool between batches


def flush(timeout=10.0):
    """Write everything queued now, in this thread (management commands, exit, tests)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        items = _drain()
        if not items:
            return
        write(items)


@atexit.register
def _at_exit():
    if mode() == 'thread' and not _queue.empty():
        try:
            flush(timeout=5.0)
        except Exception:  # Not logged: at exit the logging system has nowhere left to log
            pass


def _dt(value):
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:  # Not logged: a bad timestamp is stored as now
        return datetime.now(dt_timezone.utc)


def _int(value, limit=2**31 - 1):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= limit else None


def record_row(record, now, group=None):
    """A LogRecord for a v2 server/browser record dict."""
    from diagnostics.models import LogRecord
    return LogRecord(
        received_at=now, ts=record['_ts'], mono_ms=record.get('mono_ms'), seq=record.get('seq'),
        level=level_of(record), cat=str(record.get('cat', 'server'))[:16], name=str(record.get('event', ''))[:64],
        msg=str(record.get('msg', ''))[:2000], fields=record.get('f') or {}, error=record.get('error'),
        event_id=_int(record.get('event_id')), app_version=str(record.get('app', ''))[:40],
        build=str(record.get('build', ''))[:32], os=str(record.get('os', ''))[:48],
        model=str(record.get('model', ''))[:48], req_id=str(record.get('req_id', ''))[:64],
        source=str(record.get('source', 'server'))[:8], env=str(record.get('env', ''))[:4],
        session_key=str(record.get('session_id', ''))[:32], user_id=_int(record.get('user_id')),
        diag=str(record.get('diag', ''))[:8], screen=str(record.get('screen', ''))[:80],
        task=str(record.get('task', ''))[:80], crumb=bool(record.get('crumb')), flags=record.get('flags') or [],
        group=group, release=str(record.get('release', ''))[:40])


def write(items):
    """Store one batch. Never raises (a failure is printed and the batch dropped)."""
    if busy():
        return
    _guard.on = True
    alerts = []
    try:
        alerts = _write(items)
    except Exception:
        logger.exception('Diagnostics capture could not write %d items', len(items))
    finally:
        _guard.on = False
    if alerts:
        from diagnostics import errors
        _guard.on = True
        try:
            errors.send_alerts(alerts)
        finally:
            _guard.on = False


def _write(items):
    from decimal import Decimal

    from django.db import transaction
    from django.utils import timezone

    from diagnostics import errors, storage
    from diagnostics.models import ErrorGroup, LogRecord, RequestLog, Span, TaskRun
    now = timezone.now()
    over = storage.over_cap()
    by_kind = {'record': [], 'request': [], 'span': [], 'task': []}
    for kind, item in items:
        by_kind.setdefault(kind, []).append(item)
    alerts = []
    with transaction.atomic():
        groups = {}
        rows = []
        for record in by_kind['record']:
            if over and level_of(record) < ERROR:
                continue
            record['_ts'] = _dt(record.get('ts'))
            record.setdefault('release', record.get('build') or record.get('app') or '')
            group, reason = None, None
            if level_of(record) >= ERROR and not record.get('crumb'):
                group, reason = errors.assign(record, now)
                if group is not None:
                    groups[group.fingerprint] = group
            row = record_row(record, now, group)
            rows.append(row)
            if group is not None and reason:
                alerts.append((group, reason, row))  # the row has its id once bulk_create ran (the alert's reference)
        task_ids = {}
        tasks = []
        for task in by_kind['task']:
            fp = task.get('fingerprint')
            tasks.append((task.get('uid'), TaskRun(
                name=str(task['name'])[:80], key=str(task.get('key', ''))[:80], ts=_dt(task['ts']),
                outcome=task['outcome'], ms=max(0, int(task['ms'])), trigger=str(task.get('trigger', ''))[:24],
                attempt=_int(task.get('attempt'), 32767), event_id=_int(task.get('event_id')),
                user_id=_int(task.get('user_id')), detail=str(task.get('detail', ''))[:300],
                db_ms=max(0, int(task.get('db_ms', 0))), db_queries=max(0, int(task.get('db_queries', 0))),
                group=(groups.get(fp) or ErrorGroup.objects.filter(fingerprint=fp).first()) if fp else None, release=str(task.get('release', ''))[:40])))
        if tasks:
            TaskRun.objects.bulk_create([t for _, t in tasks])
            task_ids = {uid: t.pk for uid, t in tasks if uid}
        if by_kind['span'] and not over:
            Span.objects.bulk_create([Span(
                req_id=str(s.get('req_id', ''))[:64], task=str(s.get('task', ''))[:80],
                task_run=task_ids.get(s.get('task_uid')), ts=_dt(s['ts']), kind=str(s['kind'])[:12],
                op=str(s.get('op', ''))[:120], ms=max(0, int(s.get('ms', 0))), status=str(s.get('status', ''))[:24],
                ok=bool(s.get('ok', True)),
                cost_usd=Decimal(str(s['cost_usd'])).quantize(Decimal('0.000001')) if s.get('cost_usd') is not None else None,
                detail=s.get('detail') or {}) for s in by_kind['span']])
        if by_kind['request'] and not over:
            RequestLog.objects.bulk_create([RequestLog(**r) for r in by_kind['request']], ignore_conflicts=True)
        if rows:
            LogRecord.objects.bulk_create(rows, batch_size=500)
            for group in groups.values():
                newest = max((r.pk for r in rows if r.group_id == group.pk and r.pk), default=None)
                if newest:
                    type(group).objects.filter(pk=group.pk).update(last_record=newest)
    return alerts


# ---------------------------------------------------------------------------
# Python logging → records
# ---------------------------------------------------------------------------

SKIP_LOGGERS = ('diagnostics.capture', 'django.security.DisallowedHost', 'django.db.backends')


class CaptureHandler(logging.Handler):
    """Every Python log line at warning or above (any logger) → a server.log / server.exception record."""

    def __init__(self, level=logging.WARNING):
        super().__init__(level)

    def emit(self, record):
        try:
            if busy() or not enabled() or getattr(record, 'attnd_captured', False):
                return
            name = record.name or ''
            if name.startswith(SKIP_LOGGERS):
                return
            status = getattr(record, 'status_code', None)
            if name.startswith('django.request') and isinstance(status, int) and status < 500:
                return  # 4xx: the request log has them
            from diagnostics import log
            log.from_logging(record)
        except Exception:  # Not logged: the logging system itself; reported on stderr
            try:
                sys.stderr.write('diagnostics capture: could not capture a log line\n')
            except Exception:  # Not logged: stderr is gone; nothing left to report to
                pass


def new_uid():
    return uuid.uuid4().hex
