"""See it work's remote control (Dec 2, 2026): a visitor's own throwaway copy of DEMO for an hour.

The page's last section: the visitor's phone joins *their* copy as a preview phone (API-026: the join link with a
preview token, so it sees every change at once through the `changes/` long-poll), and a few fixed buttons change the
copy ("Add a food truck", "Move the Main Stage set to 4 pm", "Send an urgent update", "Switch to the night theme").

Safety (docs/web/home-and-onboarding.md → The remote-control demo, docs/web/security.md):
- one sandbox per visitor, found from a signed cookie (`COOKIE`, no account, no session row); made only when they ask;
- `LIFETIME` (1 hour), then `purge` (run_scheduled_tasks, and before every new one) deletes the copy; its phones
  leave the event first (their device rows stay);
- at most `max_live()` (50) live at once: beyond that the page shows DEMO's own QR; `sandbox_ip` limits how many one
  IP makes, `sandbox_action_ip` its button presses;
- `testing_only`, unlisted, unpaid, never watched or brought into Studio, no team: never in nearby search, the gallery,
  the sitemap or IndexNow; owned by the `attnd-sandbox` account (no password, nobody signs in as it);
- no AI: the buttons apply fixed changes, rows are written without the signals that look up photos or music, and
  plan suggestions skip sandboxes (events/plan_suggestions.py); no text from the visitor anywhere;
- the urgent update goes only to the copy's own devices (push.send_notification sends to the event's devices).
"""

from datetime import datetime, time as dtime, timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

COOKIE = 'attnd_sandbox'
SALT = 'home.sandbox.v1'
LIFETIME = timedelta(hours=1)
MAX_LIVE = 50
MAX_ACTIONS = 40  # button presses per sandbox
MAX_URGENT = 2  # urgent updates per sandbox (the event's own limit is 3 an hour)
USERNAME = 'attnd-sandbox'

NIGHT_THEME = {'light': {'primary': '#3F3D9E', 'secondary': '#1F2A4D', 'tertiary': '#E8B730'},
               'dark': {'primary': '#9A97FF', 'secondary': '#252C52', 'tertiary': '#F2C94C'},
               'source': 'manual', 'reason': 'See it work: the night theme'}
FOOD_TRUCK = {'name': 'Smoke & Fire Food Truck', 'category': 'Food',
              'snippet': 'Brisket tacos and elote, parked by the river until late.'}
URGENT = {'title': 'Gates moved', 'body': 'The main gate is closed. Enter at the North Gate on Henderson St and '
                                          'follow the signs.'}
SET_HOUR = 16  # "Move the Main Stage set to 4 pm"

# The buttons, in page order: (key, label when off, label when on, one-shot)
ACTIONS = [
    ('food_truck', 'Add a food truck', 'Remove the food truck', False),
    ('move_set', 'Move the Main Stage set to 4 pm', 'Put the set back', False),
    ('urgent', 'Send an urgent update', 'Send it again', True),
    ('night', 'Switch to the night theme', 'Back to the day theme', False),
]
KEYS = [a[0] for a in ACTIONS]


def max_live():
    return int(getattr(settings, 'SANDBOX_MAX_LIVE', MAX_LIVE))


def lifetime():
    return timedelta(minutes=int(getattr(settings, 'SANDBOX_MINUTES', LIFETIME.total_seconds() // 60)))


def _log(level, event, msg, **fields):
    from diagnostics import log
    log.emit(level, event, msg, **fields)


def owner():
    """The account that owns every sandbox (preview tokens are made for someone on the event's team)."""
    from django.contrib.auth import get_user_model
    user, created = get_user_model().objects.get_or_create(username=USERNAME,
                                                           defaults={'email': 'sandbox@attnd.app'})
    if created:
        user.set_unusable_password()
        user.save()
    return user


def live(now=None):
    from home.models import Sandbox
    return Sandbox.objects.filter(expires_at__gt=now or timezone.now())


def ref(sandbox):
    return str(sandbox.pk)[:8]


# ---------------------------------------------------------------------------
# The visitor's cookie
# ---------------------------------------------------------------------------

def current(request):
    """The visitor's live sandbox (from the signed cookie), or None."""
    from home.models import Sandbox
    raw = request.COOKIES.get(COOKIE)
    if not raw:
        return None
    try:
        pk = signing.loads(raw, salt=SALT, max_age=lifetime())
    except signing.BadSignature:  # Not logged: an old or tampered cookie just means no sandbox
        return None
    return (Sandbox.objects.filter(pk=pk, expires_at__gt=timezone.now()).select_related('event').first()
            if isinstance(pk, str) else None)


def remember(response, sandbox):
    response.set_cookie(COOKIE, signing.dumps(str(sandbox.pk), salt=SALT), max_age=int(lifetime().total_seconds()),
                        httponly=True, samesite='Lax', secure=not settings.DEBUG)
    return response


# ---------------------------------------------------------------------------
# Making one
# ---------------------------------------------------------------------------

def create(ip):
    """(sandbox, '') or (None, reason): 'rate_limited', 'full', 'no_demo' or 'error'. The caller counts it."""
    from attnd.ratelimit import RateLimit
    limit = RateLimit('sandbox_ip')
    if limit.exceeded(ip):
        _log('info', 'server.sandbox.refused', 'A remote-control demo was refused: too many from one address',
             reason='rate_limited')
        return None, 'rate_limited'
    purge()
    count = live().count()
    if count >= max_live():
        _log('warning', 'server.sandbox.refused', f'A remote-control demo was refused: {count} are live already',
             reason='full', live=count)
        return None, 'full'
    from events.apis import demo_event
    demo = demo_event()
    if demo is None:
        _log('warning', 'server.sandbox.refused', 'A remote-control demo was refused: there is no DEMO event',
             reason='no_demo')
        return None, 'no_demo'
    try:
        sandbox = _copy(demo)
    except Exception as exc:
        _log('error', 'server.sandbox.refused', 'A remote-control demo could not be made', error=exc, reason='error')
        return None, 'error'
    limit.hit(ip)
    _log('info', 'server.sandbox.created', f'Remote-control demo {ref(sandbox)} made ({count + 1} live)',
         sandbox_ref=ref(sandbox), live=count + 1, event_code=sandbox.event.event_code)
    return sandbox, ''


def _copy(demo):
    """DEMO's event, places, schedule and sent updates as a new testing-only event. Rows go in with bulk_create, so
    none of the save signals that look up place photos, copy outside images or find music links run."""
    from events import drafts
    from events.models import Event, Location, Notification, ScheduledItem, generate_event_code
    from home.models import Sandbox
    now = timezone.now()
    with transaction.atomic():
        event = Event.objects.get(pk=demo.pk)
        event.pk = event.id = None
        event.event_code = generate_event_code()
        name = demo.name.removeprefix('Demo: ').strip() or demo.name
        event.name = f'{name} · your demo'[:256]
        event.status = Event.STATUS_PUBLISHED
        event.public = event.paid = event.home_featured = False
        event.testing_only = True
        event.showcase = False
        event.user = owner()
        event.refresh_schedule = Event.REFRESH_OFF
        event.source_urls, event.source_text = [], ''
        event.content_version, event.content_updated_at, event.created_at = 1, now, now
        event.last_refreshed_at = event.sources_checked_at = None
        event.cover, event.cover_credit, event.cover_source = '', '', ''
        event.save()
        places = {}
        rows = list(Location.objects.filter(event_id=demo.pk).order_by('sort_order', 'pk'))
        for loc in rows:
            places[loc.pk] = loc
            loc.pk = loc.id = None
            loc.event = event
            loc.image_never_refetch = True
            loc.user = None
        Location.objects.bulk_create(rows)
        by_old = {old: loc for old, loc in places.items()}
        items = []
        for it in ScheduledItem.objects.filter(event_id=demo.pk):
            old_location = it.location_id
            it.pk = it.id = None
            it.event = event
            it.location = by_old.get(old_location)
            items.append(it)
        ScheduledItem.objects.bulk_create(items)
        updates = []
        for n in Notification.objects.filter(event_id=demo.pk, sent=True):
            n.pk = n.id = None
            n.event = event
            n.user = None
            updates.append(n)
        Notification.objects.bulk_create(updates)
        sandbox = Sandbox.objects.create(event=event, expires_at=now + lifetime())
    drafts.publish(event, push=False)  # its first published copy (an ordinary attendee sees the same)
    return sandbox


# ---------------------------------------------------------------------------
# The buttons
# ---------------------------------------------------------------------------

def _main_set(event):
    """The set "Move the Main Stage set to 4 pm" moves: the Main Stage's next one (else its first; else a stage's)."""
    from events.models import ScheduledItem
    items = ScheduledItem.objects.filter(event=event, hidden=False, location__isnull=False).select_related('location')
    main = items.filter(location__name__iexact='Main Stage') or items.filter(location__category__iexact='Stage') or items
    now = timezone.now()
    return main.filter(start_time__gte=now).order_by('start_time').first() or main.order_by('start_time').first()


def _at_four(event, item):
    from attnd.zones import tz_or_utc
    tz = tz_or_utc(event.timezone)
    day = timezone.localtime(item.start_time, tz).date()
    start = datetime.combine(day, dtime(SET_HOUR, 0), tzinfo=tz)
    length = (item.end_time - item.start_time) if item.end_time else None
    return start, (start + length if length else None)


def _food_truck(sandbox, on):
    from django.db.models import Max

    from events.models import Location
    event = sandbox.event
    if on:
        last = Location.objects.filter(event=event).aggregate(m=Max('sort_order'))['m'] or 0
        lat = float(event.latitude) + 0.0006 if event.latitude is not None else None
        lng = float(event.longitude) + 0.0009 if event.longitude is not None else None
        Location.objects.bulk_create([Location(event=event, latitude=lat, longitude=lng, sort_order=last + 1,
                                               image_never_refetch=True, **FOOD_TRUCK)])
    else:
        Location.objects.filter(event=event, name=FOOD_TRUCK['name']).delete()


def _move_set(sandbox, on):
    from events.models import ScheduledItem
    event = sandbox.event
    if on:
        item = _main_set(event)
        if item is None:
            return False
        start, end = _at_four(event, item)
        sandbox.state['moved'] = {'id': item.pk, 'start': item.start_time.isoformat(),
                                  'end': item.end_time.isoformat() if item.end_time else None, 'name': item.name}
        ScheduledItem.objects.filter(pk=item.pk, event=event).update(start_time=start, end_time=end)
    else:
        moved = sandbox.state.pop('moved', None) or {}
        if moved.get('id'):
            from django.utils.dateparse import parse_datetime
            end = parse_datetime(moved['end']) if moved.get('end') else None
            ScheduledItem.objects.filter(pk=moved['id'], event=event).update(
                start_time=parse_datetime(moved['start']), end_time=end)
    return True


def _night(sandbox, on):
    from events.models import Event
    event = sandbox.event
    if on:
        sandbox.state['day_theme'] = event.theme or {}
        Event.objects.filter(pk=event.pk).update(theme=NIGHT_THEME, theme_apps=True)
    else:
        Event.objects.filter(pk=event.pk).update(theme=sandbox.state.pop('day_theme', None) or {})


def _urgent(sandbox):
    from events import push
    from events.models import Notification
    note = Notification.objects.create(event=sandbox.event, title=URGENT['title'], body=URGENT['body'],
                                       send_time=timezone.now(), priority=Notification.PRIORITY_URGENT)
    push.send_notification(note)  # the copy's own devices only; marks it sent, which bumps the version
    sandbox.state['urgent'] = sandbox.state.get('urgent', 0) + 1


def apply(sandbox, key):
    """Press a button. Returns (ok, message)."""
    from events import drafts
    from events.content import batch_changes
    from home.models import Sandbox
    if key not in KEYS:
        return False, 'Unknown button.'
    if sandbox.actions >= MAX_ACTIONS:
        return False, 'That’s plenty of changes for one demo.'
    state = sandbox.state = dict(sandbox.state or {})
    event = sandbox.event
    if key == 'urgent':
        if state.get('urgent', 0) >= MAX_URGENT:
            return False, 'Two urgent updates is plenty: real ones are rare.'
        _urgent(sandbox)
    else:
        on = not state.get(key)
        with transaction.atomic():
            with batch_changes(event):  # one version bump, one push, for the whole change
                done = {'food_truck': _food_truck, 'move_set': _move_set, 'night': _night}[key](sandbox, on)
            if done is False:
                return False, 'There’s no set to move.'
            state[key] = on
            event.refresh_from_db()
            drafts.publish(event, push=False)  # attendees' copy too (the bump above already pushed)
    sandbox.actions += 1
    Sandbox.objects.filter(pk=sandbox.pk).update(state=sandbox.state, actions=sandbox.actions)
    return True, ''


# ---------------------------------------------------------------------------
# What the page shows
# ---------------------------------------------------------------------------

def links(sandbox):
    """The preview join link (the QR) and the Open in Attnd links for a phone visitor."""
    from events import preview
    user = owner()
    return {'join': preview.link(sandbox.event, user), 'open': preview.open_links(sandbox.event, user)}


def buttons(sandbox):
    state = (sandbox.state or {}) if sandbox else {}
    out = []
    for key, off, on, once in ACTIONS:
        pressed = bool(state.get(key)) if not once else False
        label = on if (pressed or (once and state.get(key))) else off
        disabled = once and state.get(key, 0) >= MAX_URGENT
        out.append({'key': key, 'label': label, 'pressed': pressed, 'disabled': bool(disabled)})
    return out


def status(sandbox):
    """For the page's poll: the copy's version, whether a phone joined and which version it has."""
    from events.models import Device, Event
    version = Event.objects.filter(pk=sandbox.event_id).values_list('content_version', flat=True).first() or 0
    phones = list(Device.objects.filter(event_id=sandbox.event_id).values_list('last_version', flat=True)[:5])
    have = max([v or 0 for v in phones], default=0)
    left = max(0, int((sandbox.expires_at - timezone.now()).total_seconds()))
    return {'version': version, 'phones': len(phones), 'phone_version': have,
            'up_to_date': bool(phones) and have >= version, 'minutes_left': (left + 59) // 60,
            'buttons': buttons(sandbox)}


# ---------------------------------------------------------------------------
# Expiry
# ---------------------------------------------------------------------------

def purge(now=None):
    """Delete the sandboxes past their hour (run_scheduled_tasks and before every new one). Their phones leave the
    event first, so a visitor's device row survives."""
    from events.models import Device, Event
    from home.models import Sandbox
    now = now or timezone.now()
    old = list(Sandbox.objects.filter(expires_at__lte=now).values_list('pk', 'event_id', 'actions'))
    if not old:
        return 0
    events = [e for _, e, _ in old]
    Device.objects.filter(event_id__in=events).update(event=None, preview_until=None, preview_by=None,
                                                      live_activity_token='')
    Event.objects.filter(pk__in=events, testing_only=True, sandbox__isnull=False).exclude(  # never kept billing
        invoices__status__in=('open', 'paid')).exclude(payments__isnull=False).delete()
    Sandbox.objects.filter(pk__in=[pk for pk, _, _ in old]).delete()
    _log('info', 'server.sandbox.expired', f'{len(old)} remote-control demo(s) expired and deleted',
         sandboxes=len(old), actions=sum(a for _, _, a in old))
    return len(old)
