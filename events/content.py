"""
Serialization, snapshots and version bumping for event content.

Shared by the v1/v2 API, the organizer console, and the AI change engine.
"""

import contextlib
import re
import threading

from django.db import transaction
from django.utils.dateparse import parse_datetime
from attnd.links import join_url
from attnd.images import event_logo_url

from events import context as ctx
from events import music
from events.models import Event, EventRevision, Location, Notification, ScheduledItem, normalize_tags

_state = threading.local()


# ---------------------------------------------------------------------------
# Version bumping
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def batch_changes(event):
    """Suppress per-row version bumps inside the block; bump once at the end."""
    depth = getattr(_state, 'depth', 0)
    _state.depth = depth + 1
    try:
        yield
    finally:
        _state.depth = depth
    if depth == 0 and event.pk:
        event.bump_version()


@contextlib.contextmanager
def deferred_bumps():
    """Hold every version bump in this thread (and the silent content push each one schedules) until the block ends,
    then bump each event it touched once: an AI import writes 35-100 rows and sends one push, not one per row
    (event-creator round 1, Dec 4, 2026). Nested blocks join the outer one."""
    outer = getattr(_state, 'deferred', None)
    if outer is not None:
        yield outer
        return
    _state.deferred = touched = set()
    try:
        yield touched
    finally:
        _state.deferred = None
    for event_id in sorted(touched):
        event = Event.objects.filter(pk=event_id).first()
        if event:
            event.bump_version()


def deferring(event_id):
    """True (and the event noted) while a deferred_bumps block holds bumps in this thread."""
    touched = getattr(_state, 'deferred', None)
    if touched is None or not event_id:
        return False
    touched.add(event_id)
    return True


def maybe_bump(event_id):
    if getattr(_state, 'depth', 0):
        return
    event = Event.objects.filter(pk=event_id).first()
    if event:
        event.bump_version()


# ---------------------------------------------------------------------------
# Serialization (v2)
# ---------------------------------------------------------------------------

def _dt(value):
    return value.isoformat() if value else None


def _coord(value):
    return float(value) if value is not None else None


def _abs(request, url):
    if not url:
        return None
    if url.startswith(('http://', 'https://')) or request is None:
        return url
    return request.build_absolute_uri(url)


# Phone-sized images (v2 only): Cloudinary delivers a resized, recompressed copy in the best format the app
# accepts (f_auto: WebP/AVIF/JPEG), so the apps download a fraction of an organizer's original photo.
# Deterministic, so the URL stays the same for the same image (the apps cache images by URL).
APP_IMAGE_WIDTH = {'location': 1200, 'logo': 512, 'flyer': 2000,
                   'thumb': 96, 'preview': 192, 'flyer_preview': 800}  # the last three: console (stage H)


def app_image_url(url, kind):
    """`url` at the width the apps / console need (attnd/images.py: Cloudinary delivery transforms, or a local
    resized copy without Cloudinary), or unchanged (other hosts, PDFs, GIFs, already transformed URLs)."""
    from attnd.images import variant
    return variant(url, APP_IMAGE_WIDTH[kind]) if url else url


def event_v2(event, request=None):
    return {
        'id': event.id,
        'name': event.name,
        'event_code': event.event_code,
        'description': event.description,
        'address': event.address,
        'latitude': _coord(event.latitude),
        'longitude': _coord(event.longitude),
        'start_time': _dt(event.start_time),
        'end_time': _dt(event.end_time),
        'timezone': event.timezone,
        'status': event.status,
        'paid': event.paid,
        'is_demo': not event.paid,
        'flyer_url': app_image_url(_abs(request, event.flyer.url), 'flyer') if event.flyer else None,
        'accent_color': event.accent_color or None,
        'logo_url': app_image_url(_abs(request, event_logo_url(event)), 'logo') or None,
        'content_version': event.content_version,
        'join_url': join_url(event),
        # API-016: the event's Attnd Studio website while it is published, else null.
        'website_url': _website_url(event),
        # API-017: ticketing is parked (git branch parked/tickets): always null, kept for installed apps.
        'tickets_url': None,
    }


def _website_url(event):
    from events import hooks
    return hooks.website_url(event)  # Studio provides it (studio/apps.py)


def _photo_abs(request, path):
    from django.conf import settings
    return request.build_absolute_uri(path) if request is not None else settings.SITE_URL.rstrip('/') + path


def _is_google_photo(location):
    return bool(location.google_photo and location.google_place_id and not location.image and not location.image_url)


def _image_credit(location):
    if _is_google_photo(location):
        return 'Photo: Google Maps'  # the authors' names come live from image_attribution_url (API-031)
    return (location.image_credit or None) if location.image_auto else None


def location_v2(location, request=None, map_on=True):
    """`map_on` False (a schedule-only event, API-034): the coordinates go out as null."""
    return {
        'id': location.id,
        'name': location.name,
        'snippet': location.snippet,
        'description': location.description,
        'category': location.category or None,
        'website': location.website or None,
        'image_url': (_photo_abs(request, location.resolved_image_url) if _is_google_photo(location)
                      else app_image_url(_abs(request, location.resolved_image_url), 'location')),
        'image_credit': _image_credit(location),  # API-022
        # API-031: a live Google photo's authors ({name, uri} list, fetched per view: never in the bundle itself)
        'image_attribution_url': (_photo_abs(request, location.resolved_image_url) + '?format=json'
                                  if _is_google_photo(location) else None),
        'address': location.address,
        'latitude': _coord(location.latitude) if map_on else None,
        'longitude': _coord(location.longitude) if map_on else None,
        'sort_order': location.sort_order,
        'tags': normalize_tags(location.tags),
        'context': ctx.for_bundle(ctx.LOCATION, location.context),  # API-018
    }


def item_v2(item):
    return {
        'id': item.id,
        'name': item.name,
        'description': item.description,
        'start_time': _dt(item.start_time),
        'end_time': _dt(item.end_time),
        'location_id': item.location_id,
        'location_name': item.location.name if item.location_id else None,
        'tags': normalize_tags(item.tags),
        'context': music.with_links(ctx.for_bundle(ctx.ITEM, item.context), item),  # API-018, API-030
    }


def notification_v2(n):
    return {
        'id': n.id,
        'title': n.title,
        'body': n.body,
        'send_time': _dt(n.sent_at or n.send_time),
        'priority': n.priority or Notification.PRIORITY_NORMAL,
    }


def bundle(event, request=None, sections=0):
    """`sections`: the layout catalogue version the app draws (X-Attnd-Sections, API-024; 0 = none: no layout,
    no Home tab)."""
    from events import layout as screen_layout
    from events import live_activity, plan_suggestions
    from events.display import event_stats, map_switch, resolve_display

    locations = list(event.location_set.filter(hidden=False).order_by('sort_order', 'name'))
    map_on = map_switch(event)  # API-034: off = schedule-only, no place coordinate leaves the server
    items = list(
        event.scheduleditem_set.filter(hidden=False)
        .filter(models_q_visible_location())
        .select_related('location').order_by('start_time', 'name')
    )
    notifications = list(event.notification_set.filter(sent=True).order_by('-send_time'))
    stats = event_stats(event, locations)
    categories = sorted({loc.category for loc in locations if loc.category})
    location_rows = [location_v2(loc, request, map_on) for loc in locations]
    item_rows = [item_v2(i) for i in items]
    # API-018: the event's assistant context only in the bundle (not in lookup / nearby), within one budget.
    event_row = event_v2(event, request)
    event_row['context'] = ctx.for_bundle(ctx.EVENT, event.context, location_ids={loc.id for loc in locations})
    ctx.apply_budget(event_row['context'], location_rows, item_rows, label=f'event {event.pk}')
    # API-023: the event's colour theme (contrast-adjusted), null without one or when it is off for the apps.
    from events import theme as event_theme
    event_row['theme'] = event_theme.for_bundle(event)
    # API-035: Home's collapsed About text (the AI summary of the current About text, else its first sentences)
    from events import about_summary
    event_row['about_summary'] = about_summary.for_bundle(event)
    display = resolve_display(event, stats, sections)
    return {
        'schema_version': 2,
        'content_version': event.content_version,
        'updated_at': _dt(event.content_updated_at),
        'event': event_row,
        'display': display,
        'categories': categories,
        'locations': location_rows,
        'schedule': item_rows,
        'notifications': [notification_v2(n) for n in notifications],
        'tickets': None,  # API-017: ticketing parked (git branch parked/tickets), always null
        # API-021: "Plan your day" examples written for this event (stored, re-checked; else the deterministic ones)
        'plan_suggestions': plan_suggestions.for_bundle(event, locations, items),
        # The Live Activity's content choices (always; the defaults when the organizer chose nothing)
        'live_activity': live_activity.for_bundle(event, locations, display.get('map', True)),
        # API-024: the screens' sections (null for apps that don't send X-Attnd-Sections)
        'layout': screen_layout.resolve_layout(event, locations, items, sections, display['resolved_preset'],
                                               event_row.get('website_url'), display),
    }


def models_q_visible_location():
    from django.db.models import Q
    return Q(location__isnull=True) | Q(location__hidden=False)


# ---------------------------------------------------------------------------
# Snapshots & rollback
# ---------------------------------------------------------------------------

def snapshot(event):
    """Full, restorable copy of an event's editable content."""
    locations = []
    for loc in event.location_set.all().order_by('id'):
        locations.append({
            'id': loc.id,
            **{f: (str(getattr(loc, f)) if f in ('latitude', 'longitude') and getattr(loc, f) is not None
                   else getattr(loc, f)) for f in Location.CONTENT_FIELDS},
            'sort_order': loc.sort_order,
            'hidden': loc.hidden,
            'locked_fields': loc.locked_fields,
        })
    items = []
    for item in event.scheduleditem_set.all().order_by('id'):
        items.append({
            'id': item.id,
            'name': item.name,
            'description': item.description,
            'start_time': _dt(item.start_time),
            'end_time': _dt(item.end_time),
            'location_id': item.location_id,
            'tags': item.tags,
            'context': item.context,
            'hidden': item.hidden,
            'locked_fields': item.locked_fields,
        })
    return {
        'event': {
            'name': event.name,
            'description': event.description,
            'address': event.address,
            'latitude': str(event.latitude) if event.latitude is not None else None,
            'longitude': str(event.longitude) if event.longitude is not None else None,
            'start_time': _dt(event.start_time),
            'end_time': _dt(event.end_time),
            'timezone': event.timezone,
            'context': event.context,
            'locked_fields': event.locked_fields,
        },
        'locations': locations,
        'schedule': items,
    }


def save_revision(event, summary, user=None):
    from attnd.agent_context import current as agent_step
    if agent_step() and 'Ask Attnd' not in summary:
        summary = f'{summary} (Ask Attnd)'  # made while Ask Attnd ran a console view for this person
    return EventRevision.objects.create(
        event=event,
        content_version=event.content_version,
        snapshot=snapshot(event),
        summary=summary[:256],
        created_by=user if (user and user.is_authenticated) else None,
    )


def restore(revision, user=None):
    """Replace the event's content with a revision's snapshot (itself saving a revision first)."""
    from events import hooks
    event = revision.event
    hooks.wholesale_change.send(sender=type(event), event=event)  # the console's Undo: a step of its own
    data = revision.snapshot
    with transaction.atomic():
        save_revision(event, f'Before restoring version {revision.content_version}', user)
        with batch_changes(event):
            ev = data['event']
            for f in ('name', 'description', 'address', 'timezone', 'locked_fields'):
                setattr(event, f, ev[f])
            event.latitude = ev['latitude']
            event.longitude = ev['longitude']
            event.start_time = parse_datetime(ev['start_time'])
            event.end_time = parse_datetime(ev['end_time']) if ev['end_time'] else None
            if 'context' in ev:  # API-018; older snapshots keep the current context
                event.context = ev['context']
            event.save()

            owner = event.user
            keep_loc_ids = {loc['id'] for loc in data['locations']}
            event.location_set.exclude(id__in=keep_loc_ids).delete()
            id_map = {}
            for loc in data['locations']:
                fields = {k: v for k, v in loc.items() if k != 'id'}
                obj = Location.objects.filter(pk=loc['id'], event=event).first()
                if obj is None:
                    obj = Location(event=event, user=owner)
                for k, v in fields.items():
                    setattr(obj, k, v)
                obj.save()
                id_map[loc['id']] = obj.id

            keep_item_ids = {i['id'] for i in data['schedule']}
            event.scheduleditem_set.exclude(id__in=keep_item_ids).delete()
            for it in data['schedule']:
                obj = ScheduledItem.objects.filter(pk=it['id'], event=event).first()
                if obj is None:
                    obj = ScheduledItem(event=event, user=owner)
                obj.name = it['name']
                obj.description = it['description']
                obj.start_time = parse_datetime(it['start_time'])
                obj.end_time = parse_datetime(it['end_time']) if it['end_time'] else None
                obj.location_id = id_map.get(it['location_id'])
                obj.tags = it['tags']
                if 'context' in it:
                    obj.context = it['context']
                obj.hidden = it['hidden']
                obj.locked_fields = it['locked_fields']
                obj.save()
    return event


def mark_locked(obj, changed_fields):
    """Record fields a person edited so AI refreshes leave them alone."""
    managed = set(type(obj).CONTENT_FIELDS)
    locked = list(obj.locked_fields or [])
    for f in changed_fields:
        if f in managed and f not in locked:
            locked.append(f)
    obj.locked_fields = locked
