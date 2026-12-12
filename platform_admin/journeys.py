"""Visitor journeys (owner, Dec 12, 2026: "a user flow for users that hit the home page, what they do, how far they get
and where they drop off"; docs/web/platform-and-billing.md → Journeys). Built on the visitor cookie of
platform_admin/visits.py: one Journey per `attnd_v` id, from the first page on attnd.app through sign-up into the
console, each page and key moment a JourneyStep. The queries (funnel, drop-offs, sessions, timeline, insights) are
platform_admin/journey_stats.py.

- **Who**: the same real visitors VisitMiddleware counts (a browser, not a bot, not signed-in staff or a marked staff
  browser), not our own checks (`attnd-ci` user agents, Ask Attnd's internal requests) and **not browsers that ask
  not to be tracked** (`DNT: 1` or `Sec-GPC: 1`: no journey, and no `attnd_v` cookie is set for them). Signed in:
  only organizer accounts (staff_alerts.is_customer) in their first CONSOLE_DAYS (30) days; older accounts aren't
  onboarding and their console pages aren't recorded.
- **Pages**: a GET answered 200 HTML on attnd.app: public pages, the sign-up, sign-in and confirm-email pages, and
  console pages of those accounts. The URL name picks the step (PAGE_STEPS, e.g. `home:see_it_work` →
  `see_it_work`); any other page is `page` (public) or `console`. The path is kept, never the query string (only the
  landing page's utm_source / utm_medium / utm_campaign, cleaned).
- **Marks from views**: a view may set `request.journey_marks = [(step, detail)]` (no import: home/ is below this
  app); the middleware records them after the response, whatever its status (the composer's POST, the page's
  beacon). `beacon` marks (POST /home/j/, home/static/home/journey.js: a section scrolled into view, a tap on a
  counted button) only join an existing journey.
- **Key moments without a request** (`user_step`, from model signals connected in apps.py): signed up and signed in
  (when a journey is first tied to the account), email confirmed, event made, AI import started / finished,
  published, first phone joined, walkthrough done, upgrade asked, checkout opened, paid, Studio website published.
  They go to the account's latest journey; an account with none (signed up with DNT, before journeys existed) gets
  none.
- **The account**: a journey is tied to the account the first time that account (signed in, in its first 30 days)
  makes a recorded request from the browser; a browser already tied to another account is left alone.
- **Place**: city, region and country from the local DB-IP Lite file (attnd/geoip.py) at the first step, and the
  network's owner (ASN and name, DB-IP ASN Lite) for the bot score; never the IP address.
- **Bot score** (platform_admin/bot_score.py): each page folds its request's flags into `signals` (headless, no fetch
  metadata, an old browser, a dropped cookie, a crawler claim, checked by DNS after the response); `note_suspect`
  counts a visitor's HEAD and scanner-path requests (VisitMiddleware, for requests that aren't pages); every `add`
  rescores from the journey's own fields in the UPDATE it already makes.
- **Cost**: a counted page costs a journey read, a step insert and one UPDATE (`reached` = the furthest funnel stage
  so far, kept with GREATEST so the funnel is one aggregate). At most MAX_STEPS steps per journey; a reload of the
  same page within RELOAD_SECONDS isn't a step. Kept VISIT_DAYS (90) days (Journey.purge, the staff alerts' daily step).
"""
import re
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db.models import F, Value
from django.db.models.functions import Greatest
from django.utils import timezone

CONSOLE_DAYS = 30
MAX_STEPS = 500
RELOAD_SECONDS = 5
SIGNUP_MINUTES = 15  # an account this young, first tied to a journey: it just signed up

# The funnel: each stage counts journeys that reached it or a later one.
STAGES = [
    ('visit', 'Visited attnd.app'),
    ('explore', 'Looked around'),
    ('start', 'Started: Build my event or sign-up'),
    ('account', 'Made an account'),
    ('verified', 'Confirmed their email'),
    ('event', 'Made an event'),
    ('published', 'Published it'),
    ('paid', 'Paid'),
]
STAGE_INDEX = {key: i for i, (key, _) in enumerate(STAGES)}

# step → (label, funnel stage)
STEPS = {
    'home': ('Home page', 'visit'),
    'page': ('Page', 'visit'),
    'join_page': ('Join page', 'visit'),
    'section': ('Scrolled to', 'explore'),
    'cta': ('Tapped', 'explore'),
    'see_it_work': ('See it work', 'explore'),
    'prototype': ('Clickable prototype', 'explore'),
    'pitch': ('Pitch page', 'explore'),
    'pricing': ('Prices', 'explore'),
    'claim': ('Claim page', 'explore'),
    'sign_in_page': ('Sign-in page', 'explore'),
    'composer': ('Build my event', 'start'),
    'signup_start': ('Sign-up page', 'start'),
    'signup_complete': ('Signed up', 'account'),
    'sign_in': ('Signed in', 'account'),
    'email_verify_page': ('Confirm-email page', 'account'),
    'onboarding': ('Console first screen (no events yet)', 'account'),
    'console': ('Console page', 'account'),
    'new_event_page': ('New event page', 'account'),
    'email_verified': ('Email confirmed', 'verified'),
    'event_created': ('Event made', 'event'),
    'import_started': ('AI import started', 'event'),
    'import_page': ('AI import progress page', 'event'),
    'import_finished': ('AI import finished', 'event'),
    'review': ('AI review page', 'event'),
    'layout': ('App layout page', 'event'),
    'share': ('Poster / sharing page', 'event'),
    'studio': ('Studio', 'event'),
    'walkthrough_done': ('Walkthrough finished or skipped', 'event'),
    'upgrade_request': ('Asked to upgrade', 'event'),
    'checkout': ('Opened checkout', 'event'),
    'published': ('Published', 'published'),
    'first_join': ('First phone joined', 'published'),
    'studio_published': ('Website published', 'published'),
    'paid': ('Paid', 'paid'),
}
PAGE_KINDS = {'home', 'page', 'join_page', 'console'}  # a second one of these is "looked around" (public) or nothing new

# URL name (namespace:name) → step; a namespace alone (studio) covers its pages.
PAGE_STEPS = {
    'home:homepage': 'home', 'home:home_page': 'home', 'home:see_it_work': 'see_it_work',
    'home:try_prototype': 'prototype', 'home:pitch_page': 'pitch', 'home:claim': 'claim',
    'console:signup': 'signup_start', 'login': 'sign_in_page', 'confirm_email': 'email_verify_page',
    'console:event_new': 'new_event_page', 'console:job': 'import_page', 'console:changesets': 'review',
    'console:changeset': 'review', 'console:display': 'layout', 'console:event_poster': 'share',
    'console:event_billing': 'pricing', 'studio': 'studio', 'join': 'join_page',
}
ANONYMOUS_PRIVATE = {'console:signup', 'login', 'confirm_email'}  # outside the public pages, open to the signed out
SKIP = ('/api/', '/static/', '/media/', '/email/', '/mcp', '/o/', '/oauth', '/.well-known/', '/health', '/csp-report',
        '/home/m/', '/home/j/', '/_preview/', '/journey/', '/console/platform/', '/console/diagnostics/',
        '/console/prospects/', '/console/ai-spend/', '/console/agent/', '/console/mcp/')
# What a beacon (journey.js) may say: a section id of the public pages, a counted button's metric name.
SECTIONS = {'try', 'features', 'how', 'download', 'see-it-live', 'going', 'running', 'build', 'remote', 'prototype',
            'cost', 'yours', 'steps'}
CTAS = {'chip', 'submit', 'qr_view', 'open_app', 'claim', 'gallery_filter', 'story_track', 'story_qr', 'story_open',
        'sandbox', 'sandbox_action', 'try_tap', 'tap', 'qr', 'cta'}
UTM = re.compile(r'[^A-Za-z0-9._+-]')


def label(step):
    return STEPS.get(step, (step, ''))[0]


def private(request):
    """The browser asks not to be tracked (Do Not Track or Global Privacy Control)."""
    return request.headers.get('DNT') == '1' or request.headers.get('Sec-GPC') == '1'


def young_customer(user):
    from attnd import staff_alerts
    joined = getattr(user, 'date_joined', None)
    return (joined is not None and joined >= timezone.now() - timedelta(days=CONSOLE_DAYS)
            and staff_alerts.is_customer(user))


def _view_name(request):
    match = getattr(request, 'resolver_match', None)
    if match is None:
        return '', ''
    return (f'{match.namespace}:{match.url_name}' if match.namespace else (match.url_name or '')), match.namespace


def _page_step(request, response, user):
    """The step a page view is, or None (not a page we record)."""
    if request.method != 'GET' or response is None or response.status_code != 200:
        return None
    if not response.get('Content-Type', '').startswith('text/html'):
        return None
    path = request.path
    admin = '/' + getattr(settings, 'ADMIN_URL_PATH', 'admin/').strip('/') + '/'
    if path.startswith(SKIP) or path.startswith(admin):
        return None
    name, namespace = _view_name(request)
    step = PAGE_STEPS.get(name) or PAGE_STEPS.get(namespace)
    console = path.startswith(('/console/', '/accounts/'))
    if console and user is None:
        return step if name in ANONYMOUS_PRIVATE else None
    if name == 'console:dashboard':
        from events.models import Event
        return 'console' if Event.objects.for_user(user).exists() else 'onboarding'
    return step or ('console' if console else 'page')


def _utm(request, key):
    return UTM.sub('', str(request.GET.get(key) or ''))[:60]


def _place(request):
    from attnd import geoip
    from attnd.ratelimit import client_ip
    try:
        return geoip.place(client_ip(request))
    except Exception as exc:  # a lookup never breaks a page
        from diagnostics import log
        log.caught(exc, 'server', where='platform_admin.journeys.place', level='warning')
        return dict(geoip.EMPTY)


def _network(request):
    from attnd import geoip
    from attnd.ratelimit import client_ip
    try:
        found = geoip.network(client_ip(request))
    except Exception as exc:  # a lookup never breaks a page
        from diagnostics import log
        log.caught(exc, 'server', where='platform_admin.journeys.network', level='warning')
        found = dict(geoip.NO_NETWORK)
    return {'asn': found['asn'], 'network': found['org']}


def _new_journey(request, visitor):
    from attnd.user_agents import client_kind
    from platform_admin import visits
    from platform_admin.models import Journey
    referrer = visits._referrer(request)
    source = _utm(request, 'utm_source').lower() or referrer
    where = _place(request)
    journey, _ = Journey.objects.get_or_create(visitor=visitor, defaults={
        'landing': request.path[:200], 'referrer': referrer, 'source': source[:60],
        'medium': _utm(request, 'utm_medium').lower(), 'campaign': _utm(request, 'utm_campaign'),
        'client': client_kind(request.headers.get('User-Agent')), **where, **_network(request)})
    return journey


def _latest(user_id):
    from platform_admin.models import Journey
    return Journey.objects.filter(user_id=user_id).order_by('-last_at').first() if user_id else None


def _journey(request, response, visitor, user, create):
    """The journey this request belongs to (made when `create`), tied to the signed-in account; or None."""
    from platform_admin import visits
    from platform_admin.models import Journey
    journey = Journey.objects.filter(visitor=visitor).first() if visitor else None
    if journey is not None and user is not None and journey.user_id not in (None, user.pk):
        return _latest(user.pk)  # a browser tied to another account: this account's own journey, if any
    if journey is None and user is not None:
        journey = _latest(user.pk)
    if journey is None:
        if not create:
            return None
        if not visitor:
            visitor = 'v' + secrets.token_hex(10)
            if response is not None:
                response.set_cookie(visits.COOKIE, visitor, max_age=visits.COOKIE_AGE, secure=request.is_secure(),
                                    httponly=True, samesite='Lax')
        journey = _new_journey(request, visitor)
    if user is not None and journey.user_id is None:
        if Journey.objects.filter(pk=journey.pk, user__isnull=True).update(user=user):
            journey.user_id = user.pk
            just_made = user.date_joined >= timezone.now() - timedelta(minutes=SIGNUP_MINUTES)
            add(journey, 'signup_complete' if just_made else 'sign_in', request.path)
    return journey


def track(request, response, visitor, cookieless=False):
    """VisitMiddleware, after the response: record this request's page and marks on its journey. `cookieless`: the
    request carried no attnd_v cookie (its visitor is the day's hash)."""
    if private(request) or request.headers.get('X-Attnd-Agent'):
        return
    user = request.user if getattr(getattr(request, 'user', None), 'is_authenticated', False) else None
    if user is not None and not young_customer(user):
        return
    marks = [m for m in (getattr(request, 'journey_marks', None) or []) if isinstance(m, tuple) and len(m) == 2]
    step = _page_step(request, response, user)
    if step is None and not marks:
        return
    create = step is not None or any(s != 'beacon' for s, _ in marks)
    journey = _journey(request, response, visitor, user, create)
    if journey is None:
        return
    if step is not None:
        from platform_admin import bot_score
        claim = bot_score.observe(journey, request, cookieless=cookieless)
        add(journey, step, request.path)
        if claim:
            from attnd.ratelimit import client_ip
            bot_score.check_crawler_later(journey.pk, client_ip(request), claim)
    for key, detail in marks:
        beacon = key == 'beacon'
        if beacon:
            key, detail = detail
            if not ((key == 'section' and detail in SECTIONS) or (key == 'cta' and detail in CTAS)):
                continue
            if key == 'section' and detail == 'cost':
                key = 'pricing'
        add(journey, key, _referer_path(request) if key in ('section', 'cta', 'pricing') else request.path, detail,
            beacon=beacon)


def note_suspect(request, kind):
    """VisitMiddleware, for a request that isn't a page: a HEAD request or a path scanners try (bot_score.suspect)
    counts on the visitor's journey (by its cookie, else the day's hash), if it has one, and rescores it."""
    from platform_admin import bot_score, visits
    from platform_admin.models import Journey
    if private(request):
        return None
    visitor = (request.COOKIES.get(visits.COOKIE, '') or visits.day_hash(request))[:32]
    if visitor.startswith('x'):
        return None
    journey = Journey.objects.filter(visitor=visitor).first()
    if journey is None or not bot_score.count(journey, kind, request.path):
        return None
    Journey.objects.filter(pk=journey.pk).update(signals=journey.signals, **bot_score.apply(journey))
    return journey


def _referer_path(request):
    """The page a beacon came from (its path on this site only)."""
    parts = urlsplit(request.headers.get('Referer') or '')
    return parts.path[:200] if parts.hostname == request.get_host().split(':')[0] else ''


def add(journey, step, path='', detail='', now=None, beacon=False):
    """One step on a journey (and its counters and bot score). Returns the JourneyStep or None (unknown, capped, a
    reload). `beacon`: the step came from journey.js."""
    from platform_admin import bot_score
    from platform_admin.models import Journey, JourneyStep
    if step not in STEPS or journey.steps >= MAX_STEPS:
        return None
    now, path, detail = now or timezone.now(), (path or '')[:200], str(detail or '')[:80]
    page = step in PAGE_STEPS.values() or step in PAGE_KINDS
    if page and journey.last_step == step \
            and journey.last_path == path and (now - journey.last_at).total_seconds() < RELOAD_SECONDS:
        return None
    stage = STAGE_INDEX[STEPS[step][1]]
    if step in ('home', 'page', 'join_page') and journey.steps >= 1:
        stage = max(stage, STAGE_INDEX['explore'])  # a second page: looked around
    row = JourneyStep.objects.create(journey=journey, at=now, step=step, path=path, detail=detail)
    journey.steps += 1
    journey.pages += int(page and not beacon)
    journey.beacons += int(beacon)
    journey.last_at, journey.last_step, journey.last_path = now, step, path
    journey.reached = max(journey.reached, stage)
    extra = {}
    if page and not beacon and step in bot_score.JS_STEPS:
        journey.signals = journey.signals if isinstance(journey.signals, dict) else {}
        journey.signals['js_pages'] = (journey.signals.get('js_pages') or 0) + 1
        journey.signals_changed = True
    if getattr(journey, 'signals_changed', False):  # only when this request changed them (a beacon never does)
        extra['signals'] = journey.signals
        journey.signals_changed = False
    Journey.objects.filter(pk=journey.pk).update(
        steps=F('steps') + 1, pages=F('pages') + int(page and not beacon), beacons=F('beacons') + int(beacon),
        last_at=now, last_step=step, last_path=path, reached=Greatest(F('reached'), Value(stage)),
        **extra, **bot_score.apply(journey))
    return row


def user_step(user_id, step, detail='', path='', once=False):
    """A key moment of an account (no request): on its latest journey, if it has one. `once`: not again for the same
    step and detail. Never raises (a journey never breaks what it records)."""
    try:
        journey = _latest(user_id)
        if journey is None:
            return None
        if once and journey.journey_steps.filter(step=step, detail=str(detail)[:80]).exists():
            return None
        return add(journey, step, path, detail)
    except Exception as exc:
        from diagnostics import log
        log.caught(exc, 'server', where=f'platform_admin.journeys.{step}', level='warning')
        return None


# ---------------------------------------------------------------------------
# Signals (connected in platform_admin/apps.py)
# ---------------------------------------------------------------------------

def on_event_saved(sender, instance, created, **kwargs):
    from events.models import Event
    if kwargs.get('raw') or instance.showcase or not instance.user_id:
        return
    if created:
        user_step(instance.user_id, 'event_created', instance.pk)
    elif 'status' in (kwargs.get('update_fields') or ()) and instance.status == Event.STATUS_PUBLISHED:
        user_step(instance.user_id, 'published', instance.pk, once=True)


def on_ingest_saved(sender, instance, created, **kwargs):
    from scrape.models import IngestJob
    if kwargs.get('raw') or instance.kind != IngestJob.KIND_CREATE or not instance.created_by_id:
        return
    path = f'/console/jobs/{instance.pk}/'
    if created:
        user_step(instance.created_by_id, 'import_started', instance.trigger, path)
    elif instance.status in (IngestJob.DONE, IngestJob.FAILED):
        outcome = 'ok' if instance.status == IngestJob.DONE else 'failed'
        user_step(instance.created_by_id, 'import_finished', f'{outcome} {str(instance.pk)[:8]}', path, once=True)


def on_security_saved(sender, instance, created, **kwargs):
    fields = kwargs.get('update_fields') or ()
    if 'email_unconfirmed' in fields and not instance.email_unconfirmed:
        user_step(instance.user_id, 'email_verified', once=True)


def on_preference_saved(sender, instance, created, **kwargs):
    if getattr(instance, 'walkthrough_done', False):
        user_step(instance.user_id, 'walkthrough_done', once=True)


def on_site_saved(sender, instance, created, **kwargs):
    if 'published' in (kwargs.get('update_fields') or ()) and instance.published_id:
        from events.models import Event
        owner = Event.objects.filter(pk=instance.event_id).values_list('user_id', flat=True).first()
        if owner:
            user_step(owner, 'studio_published', instance.event_id, once=True)


def on_app_open(event, device):
    """A phone joined a customer's event (platform_admin/visits.on_app_open): their first one."""
    if event.user_id and not event.showcase:
        user_step(event.user_id, 'first_join', event.pk, once=True)
