"""Which prospect test events the attnd.app home page may show ("Happening near …", owner Nov 21 / Dec 1, 2026) and
the city their card names: `gallery_events()`, `gallery_status(event)` (featured / qualifies / why not) and
`card_city(event)` (override → the prospect's city → a careful parse of the address). Prospects' rules: the home page
(home/onboarding.py) draws the cards from them, and the prospect tools (list_prospects, the test event cards) say
whether each can show. The home page's gallery cache is dropped here too (`forget_gallery`) when staff change one."""

import re
from datetime import timedelta

from django.utils import timezone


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


# "Happening near …": prospect test events starting within WINDOW_DAYS, the NEAR_OTHERS nearest; plus every
# featured one (Event.home_featured, feature_on_home) whatever its start date. At most GALLERY_MAX cards in all.
WINDOW_DAYS = 120
NEAR_OTHERS = 8
NEAR_MILES = 150  # a located visitor sees test events within this many miles

GALLERY_CACHE_SECONDS = 120
GALLERY_CACHE_KEY = 'home:gallery'


def forget_gallery():
    """Drop the home page's cached gallery (home.onboarding.cached_gallery) so the next home page builds it again
    (feature_on_home, set_home_card_cities). The cache is per process: the web dyno's one worker handles the console
    and MCP too; any other process catches up within GALLERY_CACHE_SECONDS."""
    from django.core.cache import caches
    caches['local'].delete(GALLERY_CACHE_KEY)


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
