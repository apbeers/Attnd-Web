"""Real visitors (owner, Dec 11, 2026; docs/web/emails.md → Staff alerts → Visitors): one VisitSession per visitor,
site and day (the owner's day, STAFF_ALERT_TIME_ZONE), for the staff alerts' daily digest and first-visit email and
Platform → Visitors. Privacy (docs/ops/privacy-policy-draft.md): no IP address, no full referrer, no query strings.

- **What counts**: a GET that answers 200 HTML on attnd.app's public pages (not /console/, the admin, the API, email
  or OAuth endpoints) or a Studio site on SITES_HOST, from a browser (`Mozilla/…` with an Accept-Language) that isn't
  a bot (attnd.user_agents.client_kind) or signed-in staff; and an app join (events.hooks.event_opened with a device:
  the App Clip, or the installed app), not CI devices or preview phones.
- **The visitor**: on attnd.app a random-looking id in a first-party cookie (`attnd_v`, 400 days). Without the
  cookie it is derived from SECRET_KEY, the day, the IP and the user agent (a hash; the IP itself is never kept), so a
  browser that refuses cookies is one visitor a day, not one per page. Signed-in staff get a cookie that marks them
  (`x…`), so their signed-out visits don't count either. Studio sites set no cookies (studio/middleware.py): their
  visitor is the day's hash. App opens: a hash of the device id.
- **City**: coarse only: the home page's "Happening near <city>" (home/views.py `near` sets `request.visit_city`:
  the nearest listed event's city to Google's approximate position rounded to 0.1°), else blank.
- **First visit** (attnd.app without the cookie, or an App Clip device's first open): the `visitor` staff alert,
  once per visitor per day and at most STAFF_ALERT_VISITORS_PER_DAY a day (the digest has everyone).
- **Not counted**: our CI (`attnd-ci` in the user agent) and Ask Attnd's own requests (`X-Attnd-Agent`). A browser
  sending Do Not Track or Global Privacy Control gets no cookie (counted under the day's hash) and no journey.
- **Journeys** (owner, Dec 12, 2026; platform_admin/journeys.py): after counting, each attnd.app request (and the
  console's, for a young customer account) goes to `journeys.track` with the same cookie id, which ties the
  visitor's journey to their account at sign-up. A request that isn't a page but is a HEAD or a scanner's path
  (platform_admin/bot_score.suspect: a regex on the path) goes to `journeys.note_suspect` for the bot score; only
  then is the visitor's journey read.
"""
import hashlib
import secrets
import threading
from urllib.parse import urlsplit

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from attnd import staff_alerts
from attnd.user_agents import client_kind

COOKIE = 'attnd_v'
COOKIE_AGE = 400 * 24 * 3600
MAX_PAGES = 30
SKIP_PREFIXES = ('/console/', '/api/', '/static/', '/media/', '/email/', '/mcp', '/o/', '/oauth', '/.well-known/',
                 '/health', '/csp-report', '/accounts/', '/manage-attnd', '/home/m/', '/_preview/')


def _attnd_host():
    return (urlsplit(settings.SITE_URL).hostname or '').lower()


def _own_hosts():
    hosts = {_attnd_host(), 'www.' + _attnd_host()}
    sites = (getattr(settings, 'SITES_HOST', '') or '').split(':')[0].lower()
    return {h for h in hosts | {sites} if h}


def day():
    return staff_alerts.today()


def day_hash(request, today=None):
    """The cookieless visitor id: a hash of SECRET_KEY, the day, the IP and the user agent (none of them kept)."""
    from attnd.ratelimit import client_ip
    raw = f'{settings.SECRET_KEY}|{today or day()}|{client_ip(request)}|{request.headers.get("User-Agent", "")}'
    return 'v' + hashlib.sha256(raw.encode()).hexdigest()[:20]


def _browser(request):
    ua = request.headers.get('User-Agent') or ''
    return (ua.startswith('Mozilla/') and bool(request.headers.get('Accept-Language')) and client_kind(ua) != 'bot'
            and 'attnd-ci' not in ua and not request.headers.get('X-Attnd-Agent'))  # our CI, Ask Attnd's own requests


def _staff(request):
    return staff_alerts.is_staff(getattr(request, 'user', None))


def _counted_path(request):
    path = request.path
    admin = '/' + getattr(settings, 'ADMIN_URL_PATH', 'admin/').strip('/') + '/'
    return not path.startswith(SKIP_PREFIXES) and not path.startswith(admin)


def _referrer(request):
    host = (urlsplit(request.headers.get('Referer') or '').hostname or '').lower()
    return '' if not host or host in _own_hosts() else host[:120]


class VisitMiddleware:
    """Records real visitor sessions (above); never changes or breaks a response (a failure is logged)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            self.process(request, response)
        except Exception as exc:
            from diagnostics import log
            log.caught(exc, 'server', where='platform_admin.visits', level='warning')
        return response

    def process(self, request, response):
        city = getattr(request, 'visit_city', None)
        if city is not None:  # the home page's "Happening near" answer: the visitor's coarse city
            visitor = request.COOKIES.get(COOKIE, '')
            if visitor and not visitor.startswith('x'):
                from platform_admin.models import VisitSession
                VisitSession.objects.filter(visitor=visitor, day=day(), site=VisitSession.ATTND, city='').update(
                    city=str(city)[:80])
            return
        html = (request.method == 'GET' and response.status_code == 200
                and response.get('Content-Type', '').startswith('text/html'))
        if not html and not getattr(request, 'journey_marks', None):
            from platform_admin import bot_score
            kind = bot_score.suspect(request)  # a HEAD or a scanner's path: counts on that visitor's journey, if any
            if kind and request.get_host().split(':')[0].lower() == _attnd_host() and _browser(request):
                from platform_admin import journeys
                journeys.note_suspect(request, kind)
            return  # the API, static files, redirects, JSON: nothing to count (and the session isn't loaded)
        page = html and _counted_path(request)
        sites = bool(getattr(request, 'is_sites_host', False))
        if not sites and request.get_host().split(':')[0].lower() != _attnd_host():
            return
        if _staff(request):
            if page and not sites and not request.COOKIES.get(COOKIE, '').startswith('x'):
                response.set_cookie(COOKIE, 'x' + secrets.token_hex(8), max_age=COOKIE_AGE, secure=request.is_secure(),
                                    httponly=True, samesite='Lax')
            return
        if not _browser(request):
            return
        if sites:
            if page and '/_preview/' not in request.path:  # not the organizer's own preview
                slug = request.path.strip('/').split('/', 1)[0][:60]
                record(day_hash(request), 'studio', f'{(settings.SITES_HOST or "").split(":")[0]}/{slug}',
                       request.path, _referrer(request), client_kind(request.headers.get('User-Agent')), slug=slug)
            return
        from platform_admin import journeys
        private = journeys.private(request)  # Do Not Track / Global Privacy Control: no cookie, no journey
        visitor = '' if private else request.COOKIES.get(COOKIE, '')
        if visitor.startswith('x'):
            return  # a staff member's browser, signed out
        if page:
            new = not visitor
            if new:
                visitor = day_hash(request)
                if not private:
                    response.set_cookie(COOKIE, visitor, max_age=COOKIE_AGE, secure=request.is_secure(), httponly=True,
                                        samesite='Lax')
            record(visitor[:32], 'attnd', _attnd_host(), request.path, _referrer(request),
                   client_kind(request.headers.get('User-Agent')), new=new)
        if not private:
            journeys.track(request, response, visitor[:32], cookieless=not request.COOKIES.get(COOKIE))


def record(visitor, site, label, path, referrer='', client='', *, new=False, event_id=None, slug=''):
    """Count one page view (or app open) in the visitor's session of the day; the first visit alerts (attnd.app, App
    Clip). Returns the session."""
    from platform_admin.models import VisitSession
    today, now = day(), timezone.now()
    first = new and not VisitSession.objects.filter(visitor=visitor).exists()
    try:
        with transaction.atomic():
            row, created = VisitSession.objects.get_or_create(
                visitor=visitor, day=today, site=site, label=label[:120],
                defaults={'pages': [path[:200]], 'views': 1, 'referrer': referrer, 'client': client,
                          'first_visit': first, 'event_id': event_id, 'started_at': now, 'last_at': now})
    except IntegrityError:  # Not logged: two requests of one visitor at once; the other made the row
        row, created = VisitSession.objects.get(visitor=visitor, day=today, site=site, label=label[:120]), False
    if not created:
        pages = list(row.pages or [])
        if len(pages) < MAX_PAGES and (not pages or pages[-1] != path[:200]):
            pages.append(path[:200])
        VisitSession.objects.filter(pk=row.pk).update(pages=pages, views=F('views') + 1, last_at=now,
                                                      referrer=row.referrer or referrer)
    if site == VisitSession.STUDIO and created and slug:
        _studio_event(row, slug)
    if created and first:
        _later(first_visit_alert, row.pk)
    return row


def _studio_event(row, slug):
    from studio.models import Site
    event_id = Site.objects.filter(slug=slug).values_list('event_id', flat=True).first()
    if event_id:
        type(row).objects.filter(pk=row.pk).update(event_id=event_id)


def _later(fn, *args):
    """After the response, in a thread (an email never slows a visitor's page); inline in tests."""
    if getattr(settings, 'TESTING', False):
        return fn(*args)

    def run():
        from django.db import connection
        try:
            fn(*args)
        finally:
            connection.close()
    threading.Thread(target=run, name='staff-alert-visitor', daemon=True).start()
    return None


def on_app_open(sender, event, request=None, device=None, **kwargs):
    """events.hooks.event_opened with a device (an app join, events.apis.register_device): an App Clip or app open.
    CI devices never get here; preview phones (the organizer's own) aren't visitors."""
    if device is None or event is None or device.preview_by_id or device.preview_until:
        return
    try:
        from platform_admin.models import VisitSession
        visitor = 'd' + hashlib.sha256(f'{settings.SECRET_KEY}|{device.pk}'.encode()).hexdigest()[:20]
        site = VisitSession.APP_CLIP if device.app_clip else VisitSession.APP
        record(visitor, site, event.name[:120], f'/join/{event.event_code}/', client=device.platform or '',
               new=bool(device.app_clip), event_id=event.pk)
        from platform_admin import journeys
        journeys.on_app_open(event, device)
    except Exception as exc:
        from diagnostics import log
        log.caught(exc, 'server', where='platform_admin.visits.app_open', level='warning')


def first_visit_alert(session_id):
    """Kind `visitor`: a new visitor's first visit (attnd.app) or an App Clip's first open; once per visitor per day
    (the key), at most STAFF_ALERT_VISITORS_PER_DAY a day."""
    from django.urls import reverse

    from platform_admin.models import StaffAlert, VisitSession
    row = VisitSession.objects.filter(pk=session_id).first()
    if row is None or not staff_alerts.enabled('visitor'):
        return 0
    limit = int(getattr(settings, 'STAFF_ALERT_VISITORS_PER_DAY', 20))
    start = timezone.now() - timezone.timedelta(hours=24)
    if StaffAlert.objects.filter(kind='visitor', created_at__gte=start).count() >= limit:
        return 0
    ref = staff_alerts.reference('visitor', row.pk)
    where = dict(VisitSession.SITES)[row.site]
    what = (f'opened “{row.label}” in the App Clip' if row.site == VisitSession.APP_CLIP
            else f'landed on {row.pages[0] if row.pages else "/"}')
    return staff_alerts.send(
        'visitor', ref, f'New visitor on {where}{f": {row.city}" if row.city else ""}',
        [f'A first-time visitor {what}'
         + (f', from {row.referrer}' if row.referrer else ' (no referrer: typed, a QR code or an app)') + '.',
         'Their later pages today show on Platform → Visitors (and in tomorrow’s digest).'],
        f"{reverse('platform:visitors')}?day={row.day.isoformat()}&ref={ref}", link_label='Open Platform → Visitors',
        context=[('Session', f'#{row.pk}'), ('Site', f'{where} {row.label}'), ('City', row.city),
                 ('Referrer', row.referrer), ('Device', row.client), ('Event', row.event_id or '')],
        key=f'visitor:{row.visitor}:{row.day.isoformat()}')
