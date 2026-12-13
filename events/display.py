"""
Display configuration: how the mobile apps lay out an event.

Organizers store only the settings they override in ``Event.display_config``.
``resolve_display(event)`` fills every key, choosing a preset automatically
from the size and spread of the event when ``preset`` is ``auto``.

The resolved dict is sent to the apps in the v2 bundle. Clients must ignore
unknown keys and fall back to their own defaults for missing ones, so new
settings can be added without breaking older app versions.
"""

from math import asin, cos, radians, sin, sqrt

SCHEMA_VERSION = 1

PRESETS = ['auto', 'intimate', 'standard', 'festival']
# 'home' (API-024): a tab made of the `home` layout's sections; only for apps that send X-Attnd-Sections ≥ 1,
# never in the automatic tabs (organizers turn it on).
TABS = ['home', 'map', 'locations', 'schedule', 'flyer', 'notifications']
MAX_TABS = 5
LOCATIONS_STYLES = ['cards', 'list', 'grouped']
TAB_LIMIT_NOTE = 'The apps show at most 5 tabs, Home included. Turn one off first.'
EDITABLE_TABS = [t for t in TABS if t != 'home']  # Home is always on (first, the default); organizers pick the rest


def fit_tabs(tabs):
    """(kept, dropped): at most MAX_TABS (iOS shows five, Home counts as one). Over it (old saved lists, Home on top
    of five) the flyer goes first, then Places when the Map is there (the map lists them too), then the Map when
    Places stays; Home and Updates are never dropped (owner, Nov 21, 2026)."""
    kept, dropped = list(tabs), []
    for tab in ('flyer', 'locations', 'map', 'schedule'):
        if len(kept) <= MAX_TABS:
            break
        if tab == 'locations' and 'map' not in kept:
            continue
        if tab in kept:
            kept.remove(tab)
            dropped.append(tab)
    while len(kept) > MAX_TABS:  # whatever else, never Home or Updates
        tab = next(t for t in reversed(kept) if t not in ('home', 'notifications'))
        kept.remove(tab)
        dropped.append(tab)
    return kept, dropped
SCHEDULE_STYLES = ['timeline', 'by_day', 'by_location', 'now_next']
SECONDARY_PANES = ['locations', 'schedule', 'now_next', 'none']

# Human-readable labels for the console
LABELS = {
    'preset': {
        'auto': 'Automatic (based on event size)',
        'intimate': 'Intimate — a handful of spots, big visual cards',
        'standard': 'Standard — balanced places, schedule and map',
        'festival': 'Festival — lots of things, search and filters first',
    },
    'locations_style': {
        'cards': 'Large cards with photos',
        'list': 'Compact list',
        'grouped': 'Grouped by category',
    },
    'schedule_style': {
        'timeline': 'Timeline',
        'by_day': 'Grouped by day',
        'by_location': 'Grouped by location',
        'now_next': 'Now / Next',
    },
    'secondary_pane': {
        'locations': 'Location list',
        'schedule': 'Schedule',
        'now_next': 'Now / Next',
        'none': 'Nothing (map fills the screen)',  # only shown with a map (App layout hides it without one)
    },
    'tabs': {
        'home': 'Home',
        'map': 'Map',
        'locations': 'Locations',
        'schedule': 'Schedule',
        'flyer': 'Flyer',
        'notifications': 'Updates',
    },
}

PRESET_DEFAULTS = {
    'intimate': {
        'tabs': ['map', 'locations', 'schedule', 'flyer', 'notifications'],
        'default_tab': 'map',
        'locations_style': 'cards',
        'schedule_style': 'timeline',
        'map_clustering': False,
        'map_fit_all': True,
        'show_location_images': True,
        'enable_search': False,
        'group_by_category': False,
        'secondary_pane': 'locations',
    },
    'standard': {
        'tabs': ['map', 'locations', 'schedule', 'flyer', 'notifications'],
        'default_tab': 'map',
        'locations_style': 'list',
        'schedule_style': 'by_day',
        'map_clustering': False,
        'map_fit_all': True,
        'show_location_images': True,
        'enable_search': True,
        'group_by_category': False,
        'secondary_pane': 'now_next',
    },
    'festival': {
        'tabs': ['schedule', 'map', 'locations', 'flyer', 'notifications'],
        'default_tab': 'schedule',
        'locations_style': 'grouped',
        'schedule_style': 'now_next',
        'map_clustering': True,
        'map_fit_all': False,
        'show_location_images': False,
        'enable_search': True,
        'group_by_category': True,
        'secondary_pane': 'schedule',
    },
}

OVERRIDABLE_KEYS = [
    'preset', 'tabs', 'default_tab', 'locations_style', 'schedule_style',
    'map_clustering', 'map_fit_all', 'show_location_images', 'enable_search',
    'group_by_category', 'secondary_pane', 'map',
]
BOOL_KEYS = ['map_clustering', 'map_fit_all', 'show_location_images',
             'enable_search', 'group_by_category', 'map']
# Settings that only mean something with a map (the console hides them for a schedule-only event, API-034).
MAP_ONLY_KEYS = ['map_clustering', 'map_fit_all', 'secondary_pane']


def map_switch(event):
    """The organizer's map switch (API-034, display_config `map`, default on). Off = a schedule-only event: the
    bundle sends no place coordinates, counts no pins and the apps show no map. The event's own coordinate stays
    (nearby events, the Studio venue pin)."""
    return clean_overrides(getattr(event, 'display_config', None)).get('map', True) is not False


def mappable(lat, lng):
    """A real coordinate: both present and not 0,0 (unknown)."""
    return lat is not None and lng is not None and not (abs(float(lat)) < 1e-6 and abs(float(lng)) < 1e-6)


def has_map(event, locations=None):
    """Effective "has map" (API-034): the switch is on and a visible place has a real coordinate. `locations`: the
    visible locations when the caller has them."""
    if not map_switch(event):
        return False
    if locations is None:
        locations = event.location_set.filter(hidden=False, latitude__isnull=False,
                                              longitude__isnull=False).only('latitude', 'longitude')
    return any(mappable(loc.latitude, loc.longitude) for loc in locations)


def _haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def spread_km(points):
    """Largest distance between any two points (O(n²) is fine for event sizes)."""
    pts = [(float(lat), float(lng)) for lat, lng in points if lat is not None and lng is not None]
    best = 0.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            best = max(best, _haversine_km(pts[i], pts[j]))
    return round(best, 2)


def event_stats(event, locations=None):
    """`locations`: the event's visible locations when the caller has them already (saves a query)."""
    from events.content import models_q_visible_location
    if locations is not None:
        locations = [(loc.latitude, loc.longitude, loc.category) for loc in locations]
    else:
        locations = list(event.location_set.filter(hidden=False).values_list('latitude', 'longitude', 'category'))
    if not map_switch(event):  # schedule-only (API-034): no place has a coordinate as far as the apps know
        locations = [(None, None, c) for _, _, c in locations]
    # What the apps actually list: visible items whose location (if any) is visible too (ended items count), and
    # the sent notifications; one query with two counting subqueries.
    from django.db.models import Count, IntegerField, OuterRef, Subquery

    from events.models import Event, Notification, ScheduledItem

    def counted(qs):
        return Subquery(qs.order_by().values('event').annotate(n=Count('pk')).values('n')[:1],
                        output_field=IntegerField())
    row = Event.objects.filter(pk=event.pk).annotate(
        items=counted(ScheduledItem.objects.filter(event=OuterRef('pk'), hidden=False)
                      .filter(models_q_visible_location())),
        sent=counted(Notification.objects.filter(event=OuterRef('pk'), sent=True)),
    ).values('items', 'sent').first() or {}
    item_count, sent_count = row.get('items') or 0, row.get('sent') or 0
    categories = sorted({c for _, _, c in locations if c})
    return {
        'location_count': len(locations),
        'mappable_count': sum(1 for lat, lng, _ in locations if mappable(lat, lng)),
        'sent_count': sent_count,
        'item_count': item_count,
        'spread_km': spread_km((lat, lng) for lat, lng, _ in locations),
        'category_count': len(categories),
        'has_flyer': bool(event.flyer),
    }


def empty_tabs(stats):
    """Tabs that would show nothing: Schedule without visible items, Places without visible locations, the Map
    without a location that has coordinates, the Flyer without a flyer, Updates without a sent notification."""
    out = set()
    if not stats.get('item_count'):
        out.add('schedule')
    if not stats.get('location_count'):
        out.add('locations')
    if not stats.get('mappable_count', stats.get('location_count')):
        out.add('map')
    if not stats.get('has_flyer'):
        out.add('flyer')
    if not stats.get('sent_count', 1):
        out.add('notifications')
    return out


def restore_updates_tab(display, overrides, sent):
    """A published copy's tabs with Updates back once an update has been sent (owner bug, Dec 8, 2026: the tab came
    only with the next Publish). Publish saves `display` without Updates while nothing was sent (`empty_tabs`), and a
    sent update bypasses the draft (`drafts.sync`), so the attendees' bundle adds it back from live data when the
    organizer's tab list (`overrides`, the event's display_config cleaned) or else the preset lists it. In place."""
    tabs = display.get('tabs') if isinstance(display, dict) else None
    if not sent or not isinstance(tabs, list) or 'notifications' in tabs:
        return display
    wanted = overrides.get('tabs') or PRESET_DEFAULTS.get(display.get('resolved_preset'), {}).get('tabs') or []
    if 'notifications' not in wanted:
        return display
    before = wanted[:wanted.index('notifications')]  # after the tabs the list puts before it (Home stays first)
    at = max([tabs.index(t) + 1 for t in before if t in tabs] + [1 if tabs[:1] == ['home'] else 0])
    display['tabs'], _ = fit_tabs(tabs[:at] + ['notifications'] + tabs[at:])
    if display.get('default_tab') not in display['tabs']:
        display['default_tab'] = display['tabs'][0]
    return display


def auto_preset(stats):
    """Pick a preset from event size. Returns (preset, reason)."""
    locs, items = stats['location_count'], stats['item_count']
    if locs > 40 or items > 120:
        return 'festival', f'{locs} locations and {items} schedule items — a large event'
    if locs <= 12 and items <= 30:
        return 'intimate', f'{locs} locations and {items} schedule items — a small event'
    return 'standard', f'{locs} locations and {items} schedule items — a mid-sized event'


def clean_overrides(raw):
    """Validate organizer overrides; silently drops anything invalid."""
    raw = raw or {}
    out = {}
    if raw.get('preset') in PRESETS:
        out['preset'] = raw['preset']
    tabs = raw.get('tabs')
    if isinstance(tabs, list):
        tabs = [t for t in tabs if t in TABS]
        tabs = list(dict.fromkeys(tabs))  # dedupe, keep order
        if tabs:
            out['tabs'] = tabs
    if raw.get('default_tab') in TABS:
        out['default_tab'] = raw['default_tab']
    if raw.get('locations_style') in LOCATIONS_STYLES:
        out['locations_style'] = raw['locations_style']
    if raw.get('schedule_style') in SCHEDULE_STYLES:
        out['schedule_style'] = raw['schedule_style']
    if raw.get('secondary_pane') in SECONDARY_PANES:
        out['secondary_pane'] = raw['secondary_pane']
    for key in BOOL_KEYS:
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    return out


def resolve_display(event, stats=None, sections=0):
    """`sections`: the layout catalogue version the app draws (X-Attnd-Sections, API-024); below 1 the Home tab
    is left out, so older apps never see it."""
    stats = stats or event_stats(event)
    overrides = clean_overrides(event.display_config)
    preset = overrides.get('preset', 'auto')
    if preset == 'auto':
        resolved_preset, reason = auto_preset(stats)
        # Tight venue with lots of locations: lead with the list, not the map
        if resolved_preset == 'standard' and stats['spread_km'] < 0.3 and stats['location_count'] > 20:
            reason += ', packed into a small area'
    else:
        resolved_preset, reason = preset, 'Chosen by the organizer'

    cfg = dict(PRESET_DEFAULTS[resolved_preset])

    # Size-sensitive tweaks applied to the auto-chosen defaults
    if stats['location_count'] > 20:
        cfg['map_clustering'] = True
    if stats['spread_km'] < 0.3 and stats['location_count'] > 20 and resolved_preset != 'festival':
        cfg['default_tab'] = 'locations'
    if stats['category_count'] >= 3 and stats['location_count'] > 12:
        cfg['group_by_category'] = True
    if stats['item_count'] == 0 and cfg['secondary_pane'] in ('schedule', 'now_next'):
        cfg['secondary_pane'] = 'locations'
    # Automatic tabs (owner, Nov 21, 2026): Home first and the default for apps that draw it (X-Attnd-Sections), and
    # no tab with nothing to show. An organizer's own tab list (App layout) wins; the console notes empty ones.
    cfg['tabs'] = ['home'] + [t for t in cfg['tabs'] if t not in empty_tabs(stats)]
    auto_default, cfg['default_tab'] = cfg['default_tab'], 'home'

    cfg.update({k: v for k, v in overrides.items() if k != 'preset'})

    # Tabs with nothing to show are left out, also from an organizer's own list (batch 7 Q2: "unticked
    # automatically"); the saved list keeps them, so they come back by themselves once there is something to show.
    empty = empty_tabs(stats)
    cfg['tabs'] = [t for t in cfg['tabs'] if t not in empty]
    if sections and sections >= 1:
        # Home is always on for apps that draw it: first and the default tab, whatever the saved list says (owner,
        # Nov 21, 2026, batch 7 Q1; P0 #3: the same tabs from every path, so the App Clip's Home never comes and goes).
        cfg['tabs'] = ['home'] + [t for t in cfg['tabs'] if t != 'home']
        cfg['default_tab'] = 'home'
    else:
        cfg['tabs'] = [t for t in cfg['tabs'] if t != 'home']
        if cfg['default_tab'] == 'home' and 'default_tab' not in overrides:
            cfg['default_tab'] = auto_default
    cfg['tabs'], _dropped = fit_tabs(cfg['tabs'])  # the apps show at most five (never a "More" tab)
    # API-034: the effective map (the organizer's switch and a place with a real coordinate). Apps without the key
    # work it out from the coordinates, which a switched-off event sends as null.
    cfg['map'] = map_switch(event) and stats.get('mappable_count', 0) > 0
    if not cfg['tabs']:  # an older app that would get no tab; never the Map of a schedule-only event
        cfg['tabs'] = ['map', 'notifications'] if map_switch(event) else ['schedule', 'notifications']
    if cfg['default_tab'] not in cfg['tabs']:
        cfg['default_tab'] = cfg['tabs'][0]

    cfg.update({
        'schema_version': SCHEMA_VERSION,
        'preset': preset,
        'resolved_preset': resolved_preset,
        'reason': reason,
        'accent_color': event.accent_color or None,
        'logo_url': _logo(event),
        'stats': stats,
    })
    return cfg


def _logo(event):
    """Our self-hosted copy of the logo when there is one, at the apps' logo width (attnd/images.py)."""
    from attnd.images import event_logo_url
    from events.content import app_image_url
    return app_image_url(event_logo_url(event), 'logo') or None
