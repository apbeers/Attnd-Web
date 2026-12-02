"""Exact /api/v2/ request counts per UTC day, method, route, platform and app version (ApiRequestDay): what the
Platform usage page's deprecation check reads (docs/web/performance.md → API request counts).

The request path only adds 1 to a dict under a lock (`ApiCountMiddleware`). One background thread per process
writes the pending counts every FLUSH_SECONDS (60 s), sooner when MAX_PENDING keys pile up, and once more at exit,
as one `INSERT … ON CONFLICT DO UPDATE SET count = count + EXCLUDED.count`: exact under concurrent flushes from
several processes. A failed write puts the counts back to be retried with the next flush; a hard kill loses at most
the last minute.

Who sent the request: the platform from `events.client_info.platform` (attestation token, then the User-Agent); the
app version from X-Attnd-App-Version (no app sends it yet), else the device the request names: the join/ and
devices/ views hand it over (`remember`), bundle/ and changes/ name it in X-Device-Id and it is looked up once per
device per process and hour (DEVICE_TTL; one primary key read, cached). Requests that say neither (nearby/, lookup/,
usage/, the diagnostics uploads) count with an empty app version. Only requests that passed API authentication;
never CI keys or `ci-…` devices.

`settings.API_REQUEST_COUNTS`: `thread` (default), `manual` (counted, written only by `flush()`: tests), `off`.
"""
import atexit
import logging
import threading
import time
from datetime import timezone as dt_timezone

from django.conf import settings
from django.db import connection
from django.utils import timezone

from events import client_info
from events.models import is_ci_device

logger = logging.getLogger(__name__)

PREFIX = '/api/v2/'
FLUSH_SECONDS = 60
MAX_PENDING = 2000  # distinct keys before the writer is woken early
DEVICE_TTL = 3600
MAX_DEVICES = 20000

_lock = threading.Lock()
_pending = {}
_devices = {}  # device id → (platform, app_version, expires at)
_wake = threading.Event()
_thread = None
_thread_lock = threading.Lock()


def mode():
    value = getattr(settings, 'API_REQUEST_COUNTS', 'thread')
    return value if value in ('thread', 'manual', 'off') else 'thread'


# ---------------------------------------------------------------------------
# Counting (the request path: no database write)
# ---------------------------------------------------------------------------

def add(method, route, platform, app_version, n=1, now=None):
    day = (now or timezone.now()).astimezone(dt_timezone.utc).date()
    key = (day, method[:8], route[:160], platform if platform in client_info.PLATFORMS else '', app_version[:32])
    with _lock:
        _pending[key] = _pending.get(key, 0) + n
        size = len(_pending)
    if mode() == 'thread':
        _ensure_thread()
        if size >= MAX_PENDING:
            _wake.set()


def remember(request, device):
    """join/ and devices/: the device the request registered (its platform and app version count this request)."""
    if device is None:
        return
    if is_ci_device(device.pk):
        request.ci_device = True
        return
    request.counted_device = (device.platform or '', device.app_version or '')
    _cache(device.pk, device.platform or '', device.app_version or '')


def _cache(device_id, platform, app_version):
    if len(_devices) >= MAX_DEVICES:
        _devices.clear()
    _devices[device_id] = (platform, app_version, time.monotonic() + DEVICE_TTL)


def _device(device_id):
    """(platform, app_version) of a device id, cached per process; ('', '') for an unknown device."""
    from events.models import Device
    hit = _devices.get(device_id)
    if hit is not None and hit[2] > time.monotonic():
        return hit[0], hit[1]
    row = Device.objects.filter(pk=device_id).values_list('platform', 'app_version').first() or ('', '')
    _cache(device_id, row[0] or '', row[1] or '')
    return row[0] or '', row[1] or ''


def who(request):
    """(platform, app_version) for one API request (see the module docstring)."""
    platform, version = client_info.platform(request), client_info.header_app_version(request)
    if version:
        return platform, version
    counted = getattr(request, 'counted_device', None)
    if counted is None:
        device_id = (request.headers.get('X-Device-Id') or '').strip()[:128]
        counted = _device(device_id) if device_id else None
    if counted is not None:
        return counted[0] or platform, counted[1]
    return platform, ''


def count(request, response):
    if mode() == 'off' or not request.path.startswith(PREFIX):
        return
    if not getattr(request, 'api_authenticated', False) or getattr(request, 'ci_key', False):
        return
    if getattr(request, 'ci_device', False) or is_ci_device(request.headers.get('X-Device-Id') or ''):
        return
    from diagnostics.middleware import path_template
    route = path_template(request)
    if route == 'unmatched':
        return
    platform, version = who(request)
    add(request.method, route, platform, version)


class ApiCountMiddleware:
    """Counts each authenticated /api/v2/ request (after the view: the route and the authentication are known)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            count(request, response)
        except Exception:
            logger.exception('Could not count an API request')  # a count must never break a request
        return response


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def write(rows):
    """Add {(day, method, route, platform, app_version): n} with one upsert. Raises on a database error."""
    from events.models import ApiRequestDay
    rows = {k: n for k, n in rows.items() if n > 0}
    if not rows:
        return 0
    table = connection.ops.quote_name(ApiRequestDay._meta.db_table)
    values = ', '.join(['(%s, %s, %s, %s, %s, %s)'] * len(rows))
    params = [p for key, n in sorted(rows.items()) for p in (*key, n)]  # a fixed order: no deadlocks between writers
    with connection.cursor() as cursor:
        cursor.execute(
            f'INSERT INTO {table} (day, method, route, platform, app_version, count) VALUES {values} '
            f'ON CONFLICT ON CONSTRAINT api_request_day_unique DO UPDATE SET count = {table}.count + EXCLUDED.count',
            params)
    return len(rows)


def flush():
    """Write what is pending. Never raises: on a failure the counts go back into the pending set."""
    global _pending
    with _lock:
        pending, _pending = _pending, {}
    if not pending:
        return 0
    try:
        return write(pending)
    except Exception:
        logger.exception('Could not write %d API request counts; kept for the next flush', len(pending))
        with _lock:
            for key, n in pending.items():
                _pending[key] = _pending.get(key, 0) + n
        return 0


def reset():
    with _lock:
        _pending.clear()
    _devices.clear()


def pending():
    with _lock:
        return dict(_pending)


def _ensure_thread():
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return
        _thread = threading.Thread(target=_main, name='api-request-counts', daemon=True)
        _thread.start()


def _main():
    from django.db import close_old_connections
    while True:
        _wake.wait(FLUSH_SECONDS)
        _wake.clear()
        if not _pending:
            continue
        close_old_connections()
        try:
            flush()
        finally:
            connection.close()  # give the connection back between flushes


@atexit.register
def _at_exit():
    if mode() == 'thread' and _pending:
        try:
            flush()
        except Exception:  # Not logged: at exit the logging system has nowhere left to log
            pass
