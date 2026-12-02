"""Onboarding (owner, Nov 21, 2026): "Try it on your event" on the home page and the console's first screen.

- ``gallery(request, near=None)``: the "See it live" cards: showcase events, the DEMO event, and first the published
  prospect test events "Happening near you" (claimable; staff-featured ones whatever their date). Each card:
  cover, title, type, dates, the theme's colours, a QR code that joins (phones: Open in Attnd).
- ``save_pending(request, …)`` / ``consume(request)``: the composer's text and file wait in a ``PendingImport`` (its id
  in the visitor's session) until they have an account; then it becomes their AI import (a demo event they own).
- ``may_import(user)``: the daily cap of AI imports for new accounts.
"""

import logging
import math
import re
from datetime import timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)
SESSION_KEY = 'pending_import'
PENDING_HOURS = 24
MAX_TEXT = 8000
MAX_FILE_MB = 15
# New accounts (younger than NEW_ACCOUNT_DAYS) start at most this many AI imports a day.
NEW_ACCOUNT_DAYS = 7
NEW_ACCOUNT_DAILY_IMPORTS = 3
NEAR_MILES = 150

CHIPS = [
    {'key': 'website', 'label': 'Import from a website', 'prompt': 'https://', 'look': 'festival'},
    {'key': 'flyer', 'label': 'Start from a flyer', 'prompt': 'Here’s our flyer: ', 'look': 'market', 'attach': True},
    {'key': 'looking', 'label': 'Just looking', 'look': 'conference', 'href': '#see-it-live'},
]

PLACEHOLDERS = [
    'Paste your event’s website…',
    'Drop your flyer: a photo, a PDF or a spreadsheet…',
    'Your festival’s website, or the poster on the fence…',
    'Attach the program or the vendor map…',
]


# ---------------------------------------------------------------------------
# The gallery
# ---------------------------------------------------------------------------

def _miles(a_lat, a_lng, b_lat, b_lng):
    lat1, lng1, lat2, lng2 = map(math.radians, (float(a_lat), float(a_lng), float(b_lat), float(b_lng)))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def _dates(event):
    from zoneinfo import ZoneInfo
    if not event.start_time:
        return ''
    try:
        tz = ZoneInfo(event.timezone or 'UTC')
    except Exception:  # Not logged: an unknown zone name falls back to UTC
        tz = ZoneInfo('UTC')
    start = event.start_time.astimezone(tz)
    end = event.end_time.astimezone(tz) if event.end_time else None
    if end and end.date() != start.date():
        if end.month == start.month:
            return f'{start:%b} {start.day}–{end.day}'
        return f'{start:%b} {start.day} – {end:%b} {end.day}'
    return f'{start:%a, %b} {start.day}'


def _cover(event):
    """(url, credit): the event's own flyer or a place photo first, then the gallery cover events/covers.py found
    (a Wikimedia Commons photo with its credit, or an AI picture)."""
    if event.flyer and not (event.flyer.name or '').lower().endswith('.pdf'):
        try:
            return event.flyer.url, ''
        except Exception:
            logger.warning('No storage URL for the flyer of event %s', event.pk, exc_info=True)
    loc = event.location_set.filter(hidden=False).exclude(image='').exclude(image__isnull=True).first()
    if loc is not None:
        try:
            return loc.image.url, loc.image_credit or ''
        except Exception:
            logger.warning('No storage URL for the image of location %s', loc.pk, exc_info=True)
    if event.cover:
        try:
            return event.cover.url, event.cover_credit
        except Exception:
            logger.warning('No storage URL for the cover of event %s', event.pk, exc_info=True)
    from attnd.images import event_logo_url, is_google_places_photo
    for loc in event.location_set.filter(hidden=False).exclude(image_url='').exclude(image_url__isnull=True)[:5]:
        if not is_google_places_photo(loc.image_url):  # never a Google Places photo (their terms)
            return loc.image_url, ''
    return event_logo_url(event), ''


def _website(event):
    """The event's own website for "Event website ↗": the published Studio site, else its first source page; https
    only. Showcase events are made up and have none."""
    if event.showcase:
        return ''
    from events.content import _website_url
    from events.context import https_url
    url = _website_url(event) or ''
    if not url:
        urls = [u for u in (event.source_urls or []) if isinstance(u, str)]
        url = urls[0] if urls else ''
    return https_url(url)


def _colours(event):
    from events import theme as T
    theme = T.normalize(event.theme) or T.default_theme()
    light = theme['light']
    return {'primary': light['primary'], 'secondary': light['secondary'], 'tertiary': light['tertiary']}


# --- The card's city ("Happening near <city>", owner Dec 1, 2026) ----------------------------------------------
# Never the raw address's second-to-last part ("TX 76107", "2401 University Drive"): an override, the prospect's
# city, or a careful parse of the address; nothing rather than a wrong city.

_COUNTRIES = {'usa', 'us', 'u.s', 'u.s.a', 'united states', 'united states of america'}
_STATES = {
    'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California', 'CO': 'Colorado',
    'CT': 'Connecticut', 'DE': 'Delaware', 'DC': 'District of Columbia', 'FL': 'Florida', 'GA': 'Georgia',
    'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa', 'KS': 'Kansas',
    'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland', 'MA': 'Massachusetts', 'MI': 'Michigan',
    'MN': 'Minnesota', 'MS': 'Mississippi', 'MO': 'Missouri', 'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada',
    'NH': 'New Hampshire', 'NJ': 'New Jersey', 'NM': 'New Mexico', 'NY': 'New York', 'NC': 'North Carolina',
    'ND': 'North Dakota', 'OH': 'Ohio', 'OK': 'Oklahoma', 'OR': 'Oregon', 'PA': 'Pennsylvania', 'PR': 'Puerto Rico',
    'RI': 'Rhode Island', 'SC': 'South Carolina', 'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas',
    'UT': 'Utah', 'VT': 'Vermont', 'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin',
    'WY': 'Wyoming'}
_STATE_WORDS = {k.lower() for k in _STATES} | {v.lower() for v in _STATES.values()}
_ZIP = r'\d{5}(?:-\d{4})?'
# The tail of the last part after a city: " TX 76107", " 76107", " TX" (an abbreviation in capitals only).
_STATE_TAIL = re.compile(rf'\s+(?:(?:{"|".join(_STATES)})(?:\s+{_ZIP})?|{_ZIP})$')
_STREET_WORDS = {'st', 'street', 'dr', 'drive', 'ave', 'av', 'avenue', 'rd', 'road', 'blvd', 'boulevard', 'pkwy',
                 'parkway', 'hwy', 'highway', 'ln', 'lane', 'way', 'ct', 'court', 'trl', 'trail', 'fwy', 'freeway',
                 'expy', 'expressway', 'cir', 'circle', 'ter', 'terrace', 'plz', 'loop', 'pike'}
# The last word of a venue or an area, never of a city we'd show ("Trinity Park", "Main Street District").
_VENUE_WORDS = {'center', 'centre', 'park', 'square', 'fairgrounds', 'grounds', 'district', 'stockyards', 'hall',
                'arena', 'stadium', 'plaza', 'museum', 'campus', 'theatre', 'theater', 'gardens', 'garden',
                'pavilion', 'ranch', 'market', 'block', 'blocks', 'venues', 'venue', 'amphitheater', 'church',
                'library', 'school', 'university', 'college', 'hotel', 'resort', 'farm', 'winery', 'brewery', 'zoo',
                'mall', 'commons', 'courthouse', 'downtown', 'uptown', 'midtown', 'area'}
# "Downtown Denton", "Historic Downtown Weatherford", "Old Town Spring" → the city.
_QUALIFIER = re.compile(r'^(?:(?:historic|uptown|downtown|midtown|greater|old town|city of|the city of)\s+)+',
                        re.I)
MAX_CITY = 40


def _is_country(part):
    return part.lower().strip('. ') in _COUNTRIES


def _is_state_or_zip(part):
    """"TX", "Texas", "TX 76107", "Texas 76010", "76107"."""
    m = re.fullmatch(rf'(?:(.+?)\.?\s+)?({_ZIP})', part)
    state = m.group(1) if m else part
    return state is None or state.strip(' .').lower() in _STATE_WORDS


def _city_or_blank(part, venues=True):
    """The part as a city name, or '' when it looks like a street, a venue or anything else."""
    part = _QUALIFIER.sub('', part).strip(' .')
    words = part.replace('.', ' ').split()
    if not words or len(part) > MAX_CITY or len(words) > 4:
        return ''
    if any(ch.isdigit() for ch in part) or re.search(r'[#&@/]|\b(?:between|at|and|near)\b', part, re.I):
        return ''
    last = words[-1].lower()
    if last in _STREET_WORDS or (venues and last in _VENUE_WORDS):
        return ''
    return part


def city_label(address, venues=True):
    """The city in a free-text address, or '' when unsure (the card then shows no city rather than a wrong one).

    Split on commas and trim (parentheses dropped); drop a trailing country (USA, US, United States, U.S.A.), then a
    trailing state and / or ZIP part ("TX", "Texas", "TX 76107", "Texas 76010", "76107"); a ZIP or "TX 76107" left
    at the end of the last part goes too ("Fort Worth 76107"). The city is the last part left, without "Downtown" /
    "Historic" in front, unless it looks like a street (a digit, a street word at the end: St, Dr, Ave, Drive, …) or,
    with `venues`, a venue or area (Center, Park, Square, District, …)."""
    text = re.sub(r'\([^)]*\)?', ' ', address or '')
    parts = [' '.join(p.split()).strip(' .;:-–—') for p in text.split(',')]
    parts = [p for p in parts if p]
    if parts and _is_country(parts[-1]):
        parts.pop()
    if parts and _is_state_or_zip(parts[-1]):
        parts.pop()
    if not parts:
        return ''
    return _city_or_blank(_STATE_TAIL.sub('', parts[-1]), venues=venues)


def card_city(event, prospects=None):
    """(label, source) for the card and "Happening near <city>": the staff override (Event.home_city,
    set_home_card_cities) → 'override'; else the linked prospect's city (discovery's own data; Attnd keeps no
    geocoder locality: Google's terms) → 'locality'; else city_label(address) → 'address'; ('', '') when none.
    `prospects`: the event's prospects when the caller already has them."""
    if (event.home_city or '').strip():
        return event.home_city.strip(), 'override'
    if event.testing_only:
        for prospect in event.prospects.all() if prospects is None else prospects:
            label = city_label(prospect.city, venues=False)  # a city already ("Highland Park")
            if label:
                return label, 'locality'
    label = city_label(event.address)
    return (label, 'address') if label else ('', '')


def card(event, kind='', near=None, claimable=False):
    from attnd.links import join_url, open_in_app_links
    from events.showcase import kind_of
    cover, credit = _cover(event)
    city, city_source = card_city(event)
    miles = None
    if near and event.latitude is not None and event.longitude is not None:
        miles = round(_miles(near[0], near[1], event.latitude, event.longitude))
    return {
        'id': event.pk, 'code': event.event_code, 'name': event.name, 'kind': kind or kind_of(event),
        'dates': _dates(event), 'city': city, 'city_source': city_source,
        'cover': cover, 'credit': credit, 'website': _website(event), 'colours': _colours(event), 'join': join_url(event),
        'qr': reverse('join:join_qr', args=[event.event_code]), 'open': open_in_app_links(event),
        'lat': float(event.latitude) if event.latitude is not None else None,
        'lng': float(event.longitude) if event.longitude is not None else None,
        'miles': miles, 'claimable': claimable,
        'claim': reverse('home:claim', args=[event.event_code]) if claimable else '',
    }


# "Happening near …": prospect test events starting within WINDOW_DAYS, the NEAR_OTHERS nearest; plus every
# featured one (Event.home_featured, feature_on_home) whatever its start date. At most GALLERY_MAX cards in all.
WINDOW_DAYS = 120
NEAR_OTHERS = 8
GALLERY_MAX = 40
CANDIDATES = 120


def gallery_events():
    """Prospect test events that may be in the gallery: published, testing-only, linked to a prospect, known dates,
    not over, a map pin, no approved claim; featured or starting within WINDOW_DAYS. Featured first."""
    from django.db.models import Q
    from events.models import Event
    now = timezone.now()
    return (Event.objects.filter(status=Event.STATUS_PUBLISHED, testing_only=True, prospects__isnull=False,
                                 dates_unknown=False, end_time__gte=now, latitude__isnull=False,
                                 longitude__isnull=False)
            .filter(Q(home_featured=True) | Q(start_time__lte=now + timedelta(days=WINDOW_DAYS)))
            .exclude(claim_requests__status='approved').distinct().order_by('-home_featured', 'start_time', 'pk')
            .prefetch_related('prospects'))


def gallery_status(event, claimed=None):
    """Whether this event can be on the home page: {'featured', 'qualifies', 'why_not': [reasons]}. `qualifies`
    means featured (always shown, within 150 miles of a located visitor) or one of the others (starts within
    WINDOW_DAYS: shown when among the NEAR_OTHERS nearest). `claimed`: precomputed approved-claim flag."""
    from events.models import Event
    why = []
    if not (event.testing_only and event.prospects.exists()):
        why.append('not a prospect test event')
    if event.status != Event.STATUS_PUBLISHED:
        why.append('not published')
    if event.dates_unknown:
        why.append('dates unknown (set its dates: align_test_event_dates or edit_event)')
    now = timezone.now()
    if event.end_time is None or event.end_time < now:
        why.append('already over' if event.end_time else 'no end time')
    if event.latitude is None or event.longitude is None:
        why.append('no map pin (geocode_event_address)')
    if claimed if claimed is not None else event.claim_requests.filter(status='approved').exists():
        why.append('claimed by its organizer')
    if not why and not event.home_featured and event.start_time and \
            event.start_time > now + timedelta(days=WINDOW_DAYS):
        why.append(f'starts more than {WINDOW_DAYS} days out and isn’t featured')
    return {'featured': event.home_featured, 'qualifies': not why, 'why_not': why}


def gallery(near=None):
    """(near_you, showcase): cards for the "See it live" section. near_you: every featured event plus the
    NEAR_OTHERS nearest others (within NEAR_MILES of a located visitor), nearest first (then by name), at most
    GALLERY_MAX."""
    from events.apis import demo_event
    from events.models import Event
    live = Event.objects.filter(status=Event.STATUS_PUBLISHED)
    showcase = [card(e) for e in live.filter(showcase=True).order_by('name')]
    demo = demo_event()
    if demo is not None and not demo.showcase:
        showcase.append(card(demo, kind='Festival · the demo'))
    featured, others = [], []
    for e in gallery_events()[:CANDIDATES]:
        c = card(e, kind='Near you', near=near, claimable=True)
        if near is None or (c['miles'] is not None and c['miles'] <= NEAR_MILES):
            (featured if e.home_featured else others).append(c)

    def by_distance(c):
        return c['miles'] if c['miles'] is not None else 10 ** 6, c['name']
    others.sort(key=by_distance)
    near_you = sorted(featured[:GALLERY_MAX] + others[:NEAR_OTHERS], key=by_distance)[:GALLERY_MAX]
    first = next((c for c in near_you + showcase if c['cover']), None)
    if first is not None:
        first['priority'] = True  # the first cover is the page's first content image
    return near_you, showcase


def preview(near=None):
    """What a visitor sees in "See it live" (staff, the MCP tool preview_home_page): the "Happening near" cards in
    page order with whether each is featured, then the showcase cards. `near` = (lat, lng) like the browser's
    approximate position; None = a visitor whose position isn't known (no distance filter)."""
    from events.models import Event
    near_you, showcase = gallery(near)
    featured = set(Event.objects.filter(pk__in=[c['id'] for c in near_you], home_featured=True)
                   .values_list('pk', flat=True))

    def row(i, c, section):
        return {'position': i, 'section': section, 'event_id': c['id'], 'code': c['code'], 'name': c['name'],
                'kind': c['kind'], 'dates': c['dates'], 'city': c['city'],
                'city_source': c['city_source'], 'miles': c['miles'],
                'featured': c['id'] in featured, 'has_cover': bool(c['cover']), 'claimable': c['claimable']}
    title = f'Happening near {near_place(near_you)}' if near and near_you else (
        f'Happening near {region()}' if region() else 'Happening soon')
    return {'visitor': {'latitude': near[0], 'longitude': near[1]} if near else 'location unknown (no distance filter)',
            'near_title': title if near_you else '', 'near_count': len(near_you),
            'near': [row(i + 1, c, 'near') for i, c in enumerate(near_you)],
            'showcase': [row(i + 1, c, 'showcase') for i, c in enumerate(showcase)]}


def categories(cards):
    seen = []
    for c in cards:
        k = c['kind'].split(' · ')[0]
        if k not in seen:
            seen.append(k)
    return seen


def clean_region(text):
    """The prospects region as a short label: its first line up to a colon, at most two parts, empty parts dropped
    ("Fort Worth, TX, ." → "Fort Worth, TX"), no trailing punctuation."""
    line = next((ln for ln in (text or '').splitlines() if ln.strip()), '')
    line = re.split(r'[:(]', line, maxsplit=1)[0]  # "Dallas–Fort Worth, Texas: Dallas, Fort Worth, …" → the name
    parts = [p.strip(' .;:-–—') for p in re.split(r'[,;]', line)]
    return ', '.join([p for p in parts if p][:2])[:60]


def region():
    try:
        from prospects.models import ProspectSettings
        s = ProspectSettings.objects.filter(pk=1).first()
        return clean_region(s.region) if s else ''
    except Exception:
        logger.warning('Could not read the prospects region', exc_info=True)
        return ''


def near_place(cards):
    """"Happening near <city>": the nearest card's city label (card_city: override, the prospect's city or the
    parsed address; the visitor's own place is never looked up)."""
    for c in cards:
        if c.get('city'):
            return c['city']
    return ''


# ---------------------------------------------------------------------------
# Pending imports
# ---------------------------------------------------------------------------

_URL = re.compile(r'https?://[^\s<>"\']+', re.I)


def sniff(data, name=''):
    """The upload's type from its first bytes (PDF, images, XLSX, CSV / text); '' when not allowed."""
    head = data[:16]
    if head.startswith(b'%PDF'):
        return 'application/pdf'
    if head.startswith(b'\x89PNG'):
        return 'image/png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if head[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    if head.startswith(b'PK\x03\x04') and name.lower().endswith('.xlsx'):
        return 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    try:
        data[:4096].decode('utf-8')
        return 'text/csv' if name.lower().endswith('.csv') else 'text/plain'
    except UnicodeDecodeError:  # Not logged: not text: an unknown file type
        return ''


def save_pending(request, text, upload=None, time_zone=''):
    """Keep what the visitor gave; returns (PendingImport, error)."""
    from home.models import PendingImport
    text = (text or '').strip()[:MAX_TEXT]
    data, kind, name = None, '', ''
    if upload is not None:
        if upload.size > MAX_FILE_MB * 1024 * 1024:
            return None, f'That file is over {MAX_FILE_MB} MB.'
        data = upload.read()
        name = (upload.name or 'upload')[:256]
        kind = sniff(data, name)
        if not kind:
            return None, 'Attach a PDF, an image, a spreadsheet or a text file.'
    if not text and data is None:
        return None, 'Tell us about your event, paste its website or attach a flyer.'
    pending = PendingImport.objects.create(text=text, urls=_URL.findall(text)[:5], upload_name=name, upload_type=kind,
                                           upload_data=data, time_zone=(time_zone or '')[:64])
    request.session[SESSION_KEY] = str(pending.pk)
    return pending, ''


def pending_for(request):
    from home.models import PendingImport
    pk = request.session.get(SESSION_KEY)
    if not pk:
        return None
    cutoff = timezone.now() - timedelta(hours=PENDING_HOURS)
    return PendingImport.objects.filter(pk=pk, used_at__isnull=True, created_at__gte=cutoff).first()


def may_import(user):
    """New accounts start at most NEW_ACCOUNT_DAILY_IMPORTS AI imports a day (the AI cost cap for new accounts)."""
    from scrape.models import IngestJob
    if user.is_staff or user.is_superuser:
        return True
    if user.date_joined < timezone.now() - timedelta(days=NEW_ACCOUNT_DAYS):
        return True
    since = timezone.now() - timedelta(days=1)
    return IngestJob.objects.filter(created_by=user, kind=IngestJob.KIND_CREATE, created_at__gte=since).count() \
        < int(_new_account_imports())


def _new_account_imports():
    from credit.ledger import limits
    return limits().new_account_daily_imports


def consume(request):
    """The visitor's pending import → their AI import (a demo event). Returns (job, error); (None, '') without one."""
    from scrape import jobs
    from scrape.models import IngestJob
    pending = pending_for(request)
    if pending is None:
        return None, ''
    from console.email_confirm import is_confirmed
    if not is_confirmed(request.user):  # kept in the session until the new account confirms its email
        return None, ''
    from credit import ledger
    if not ledger.allowed(request.user):
        return None, ledger.limit_message(request.user)
    if not may_import(request.user):
        return None, 'New accounts can build three events a day. Try again tomorrow, or edit the ones you have.'
    text = pending.text
    urls = [u for u in pending.urls if u.strip() != text.strip()] if len(text) > len(' '.join(pending.urls)) + 3 else pending.urls
    job = IngestJob.objects.create(
        kind=IngestJob.KIND_CREATE, trigger=IngestJob.TRIGGER_HOME, created_by=request.user,
        urls=pending.urls, text='' if text.strip() in pending.urls else text,
        upload_name=pending.upload_name, upload_type=pending.upload_type, upload_data=pending.upload_data,
        timezone=pending.time_zone)
    del urls
    pending.used_by = request.user
    pending.used_at = timezone.now()
    pending.job_id = job.pk
    pending.upload_data = None
    pending.save(update_fields=['used_by', 'used_at', 'job_id', 'upload_data'])
    request.session.pop(SESSION_KEY, None)
    jobs.enqueue(job)
    return job, ''


def purge_pending():
    from home.models import PendingImport
    cutoff = timezone.now() - timedelta(hours=PENDING_HOURS)
    return PendingImport.objects.filter(created_at__lt=cutoff).delete()[0]


# ---------------------------------------------------------------------------
# The page (the home page and the console's first screen share it)
# ---------------------------------------------------------------------------

def looks():
    """The hero's phone preview: one look per chip, drawn from the showcase specs (no database needed, so it also
    works where the showcase events aren't loaded)."""
    from events import theme as T
    from events.showcase import SHOWCASE
    by_code = {s['code']: s for s in SHOWCASE}
    out = []
    for key, code in (('festival', 'SHOWFEST'), ('market', 'SHOWMARKET'), ('conference', 'SHOWCONF')):
        spec = by_code[code]
        theme = T.normalize({'light': dict(zip(T.ROLES, spec['theme']))})
        tokens = T.tokens(theme['light'], 'light')
        out.append({'key': key, 'name': spec['name'], 'kind': spec['kind'], 'address': spec['address'],
                    'places': [p[0] for p in spec['places'][:3]],
                    'items': [i[0] for i in spec['items'][1:4]],
                    'style': ';'.join(f'--ph-{k}:{v}' for k, v in (
                        ('brand', tokens['--color-brand']), ('on', tokens['--color-on-brand']),
                        ('soft', tokens['--color-brand-soft']), ('text', tokens['--color-brand-text']),
                        ('accent', theme['light']['tertiary'])))})
    return out


GALLERY_CACHE_SECONDS = 120
GALLERY_CACHE_KEY = 'home:gallery'


def cached_gallery():
    """The page's own gallery (no visitor location) for a couple of minutes per process: the home page is the
    busiest public page, and the cards change only when the showcase events roll over, a test event is claimed or
    staff feature one (forget_gallery)."""
    from django.core.cache import caches
    cache = caches['local']
    data = cache.get(GALLERY_CACHE_KEY)
    if data is None:
        data = (gallery(None), region())
        cache.set(GALLERY_CACHE_KEY, data, GALLERY_CACHE_SECONDS)
    return data


def forget_gallery():
    """Drop the cached gallery so the next home page builds it again (feature_on_home). The cache is per process:
    the web dyno's one worker handles the console and MCP too; any other process catches up within
    GALLERY_CACHE_SECONDS."""
    from django.core.cache import caches
    caches['local'].delete(GALLERY_CACHE_KEY)


def page_context(request, preview=False, near=None):
    (near_you, showcase_cards), where = cached_gallery() if near is None else (gallery(near), region())
    return {
        'chips': CHIPS, 'placeholders': PLACEHOLDERS, 'looks': looks(), 'near_you': near_you,
        'showcase': showcase_cards, 'categories': categories(showcase_cards), 'region': where,
        'preview': preview, 'free_limit': int(getattr(settings, 'FREE_DEVICE_LIMIT', 20)),
        'max_file_mb': MAX_FILE_MB, 'geo_key': getattr(settings, 'GOOGLE_MAPS_BROWSER_KEY', ''),
    }
