"""Geo-blocking outside the US, **monitoring only** (owner, Dec 12, 2026; docs/web/security.md → Rough location and
geo-block monitoring): every request from a country other than ALLOWED that blocking *would* refuse is counted per
UTC day, country and route (GeoBlockDay). Nothing is blocked: about a week of counts decides between blocking in the
app and at Cloudflare.

- **Mode** (`GEO_BLOCK_MODE`): `off`, `monitor` (default on dev; off elsewhere) or `enforce`, which isn't built:
  it counts exactly like `monitor` and blocks nothing (`mode()` says `monitor`), so it can't be switched on by a
  setting.
- **The country** comes from the local DB-IP Lite file (attnd/geoip.py, cached per process); no file, a private
  address or an unknown one → not counted.
- **Never counted** (they must keep working from anywhere): Stripe's webhook, Mailgun's callbacks, the MCP and OAuth
  endpoints, `/.well-known/` (apple-app-site-association, assetlinks: Apple's and Google's App Clip / App Link
  checks), App Attest, the health check, the deploy notice, static files and the CSP reports; and known search
  crawlers by their user agent (CRAWLERS). A user agent can be faked: enforcing would verify crawlers by reverse DNS
  (cached per IP); monitoring doesn't need it.
- **Cheap**: the request path adds 1 to an in-memory dict under a lock; one background thread per process writes
  the counts every FLUSH_SECONDS (60 s) as one upsert (like events/request_counts.py); a failed write keeps the counts
  for the next flush. No IP address is kept anywhere.
"""
import atexit
import threading
from datetime import timezone as dt_timezone

from django.conf import settings
from django.db import connection
from django.utils import timezone

ALLOWED = {'US'}
FLUSH_SECONDS = 60
MAX_PENDING = 2000
EXEMPT = ('/console/billing/stripe/webhook/', '/email/mailgun/', '/mcp', '/oauth/', '/.well-known/', '/health/',
          '/api/v1/attest/', '/console/platform/hooks/deploy/', '/static/', '/csp-report/')
CRAWLERS = ('googlebot', 'google-inspectiontool', 'googleother', 'storebot-google', 'adsbot-google', 'bingbot',
            'applebot', 'duckduckbot', 'yandexbot', 'baiduspider', 'slurp')

_lock = threading.Lock()
_pending = {}  # (day, country, path) → [count, first, last]
_wake = threading.Event()
_thread = None
_thread_lock = threading.Lock()


def mode():
    value = str(getattr(settings, 'GEO_BLOCK_MODE', '') or '').lower()
    if not value:
        from attnd import environment
        value = 'monitor' if environment.is_dev() else 'off'
    return 'monitor' if value in ('monitor', 'enforce') else 'off'


def exempt(request):
    if request.path.startswith(EXEMPT):
        return True
    ua = (request.headers.get('User-Agent') or '').lower()
    return any(c in ua for c in CRAWLERS)


def would_block(request):
    """The country this request comes from when blocking would refuse it, else ''."""
    if exempt(request):
        return ''
    from attnd import geoip
    from attnd.ratelimit import client_ip
    found = geoip.country(client_ip(request))
    return found if found and found not in ALLOWED else ''


def route(request):
    from diagnostics.middleware import path_template
    found = path_template(request)
    return '(no page)' if found == 'unmatched' else found[:160]


def add(country, path, n=1, now=None):
    now = now or timezone.now()
    key = (now.astimezone(dt_timezone.utc).date(), country[:2], path[:160])
    with _lock:
        row = _pending.get(key)
        if row is None:
            _pending[key] = [n, now, now]
        else:
            row[0] += n
            row[2] = now
        size = len(_pending)
    if not getattr(settings, 'TESTING', False):
        _ensure_thread()
        if size >= MAX_PENDING:
            _wake.set()


class GeoBlockMiddleware:
    """Counts the requests geo-blocking would refuse (above); never changes or breaks a response."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if mode() == 'off':
            return response
        try:
            country = would_block(request)
            if country:
                add(country, route(request))
        except Exception as exc:
            from diagnostics import log
            log.caught(exc, 'server', where='platform_admin.geo_block', level='warning')
        return response


def write(rows):
    from platform_admin.models import GeoBlockDay
    if not rows:
        return 0
    table = connection.ops.quote_name(GeoBlockDay._meta.db_table)
    values = ', '.join(['(%s, %s, %s, %s, %s, %s)'] * len(rows))
    params = [p for key, (n, first, last) in sorted(rows.items(), key=lambda kv: kv[0]) for p in (*key, n, first, last)]
    with connection.cursor() as cursor:
        cursor.execute(
            f'INSERT INTO {table} (day, country, path, count, first_seen, last_seen) VALUES {values} '
            f'ON CONFLICT ON CONSTRAINT geo_block_day_unique DO UPDATE SET count = {table}.count + EXCLUDED.count, '
            f'first_seen = LEAST({table}.first_seen, EXCLUDED.first_seen), '
            f'last_seen = GREATEST({table}.last_seen, EXCLUDED.last_seen)', params)
    return len(rows)


def flush():
    """Write what is pending. Never raises: a failed write keeps the counts for the next flush."""
    global _pending
    with _lock:
        pending, _pending = _pending, {}
    if not pending:
        return 0
    try:
        return write(pending)
    except Exception as exc:
        from diagnostics import log
        log.caught(exc, 'server', where='platform_admin.geo_block.flush', level='warning')
        with _lock:
            for key, (n, first, last) in pending.items():
                row = _pending.setdefault(key, [0, first, last])
                row[0] += n
                row[1], row[2] = min(row[1], first), max(row[2], last)
        return 0


def reset():
    with _lock:
        _pending.clear()


def _ensure_thread():
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return
        _thread = threading.Thread(target=_main, name='geo-block-counts', daemon=True)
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
            connection.close()


@atexit.register
def _at_exit():
    if _pending:
        try:
            flush()
        except Exception:  # Not logged: at exit the logging system has nowhere left to log
            pass


# ---------------------------------------------------------------------------
# The report (Platform → Geo block, the `geo_block` read)
# ---------------------------------------------------------------------------

def report(days=7, country=''):
    """What would have been blocked in the last `days` days: per country and route, with totals."""
    from datetime import timedelta

    from django.db.models import Max, Min, Sum

    from attnd import geoip
    from platform_admin.models import GeoBlockDay
    days = max(1, min(int(days or 7), 90))
    since = (timezone.now() - timedelta(days=days - 1)).astimezone(dt_timezone.utc).date()
    rows = GeoBlockDay.objects.filter(day__gte=since)
    if country:
        rows = rows.filter(country=country.upper()[:2])
    by_path = (rows.values('country', 'path').annotate(count=Sum('count'), first=Min('first_seen'),
                                                         last=Max('last_seen')).order_by('-count')[:200])
    by_country = rows.values('country').annotate(count=Sum('count')).order_by('-count')[:60]
    by_day = rows.values('day').annotate(count=Sum('count')).order_by('day')
    total = sum(c['count'] for c in by_country)
    return {'mode': mode(), 'allowed': sorted(ALLOWED), 'days': days, 'country': country, 'since': since.isoformat(),
            'total': total, 'geoip': geoip.status(),
            'countries': [{'country': c['country'], 'count': c['count']} for c in by_country],
            'per_day': [{'day': d['day'].isoformat(), 'count': d['count']} for d in by_day],
            'rows': [{'country': r['country'], 'path': r['path'], 'count': r['count'],
                      'first_seen': r['first'].isoformat(), 'last_seen': r['last'].isoformat()} for r in by_path],
            'exempt': list(EXEMPT), 'crawlers': list(CRAWLERS)}
