"""Every server-side Google Maps Platform call goes through here (owner, Nov 21, 2026: cut Places usage; daily quotas
in Google Cloud, SETUP.md).

- ``text_search(query, near=None, radius=…, limit=1, website=False)``: Places API (New) Text Search with a field mask.
- ``place_website(place_id)``: Place Details (``websiteUri`` only) for a place id we already have.
- ``geocode(address)``: the Geocoding API.

Each call: the server key (``GOOGLE_PLACES_API_KEY``), an 8 s timeout, one INFO log line, a per-day counter of calls,
cache hits, errors and quota refusals per API (``usage()``; shown in the staff Diagnostics panel), and quota
handling: a 429 / ``RESOURCE_EXHAUSTED`` / ``OVER_QUERY_LIMIT`` is logged once and that API answers "nothing" without
calling Google until midnight Pacific (when Google's daily quotas reset) when Google says a per-day quota ran out, else
for QUOTA_PAUSE seconds (a per-minute limit or an unnamed one: event-creator round 4, one 429 at 10:53 Pacific blanked
every place search of the afternoon's imports); no retries. ``refused()`` counts this thread's calls answered
"nothing" for a quota, so an import can say its pins are missing for that reason, not for "not found".
``text_search(..., keep=n)`` answers "nothing" once fewer than ``n`` of the day's GOOGLE_PLACES_TEXT_DAILY searches
are left (place images keep the rest for imports).

Caching follows the Google Maps Platform Service Specific Terms and the Places / Geocoding policies (checked Nov 21,
2026): place IDs may be kept indefinitely; latitude / longitude may be cached for up to 30 consecutive calendar days;
other Places content (names, formatted addresses, websites) is not stored long-term, so it is cached for a day only.
"Nothing found" answers are ours, cached 30 days. Keys are a hash of the normalised query and the bias area rounded to
0.01° (about 1 km), in the database cache shared by every dyno.
"""

import hashlib
import json
import logging
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

TEXT_SEARCH_URL = 'https://places.googleapis.com/v1/places:searchText'
DETAILS_URL = 'https://places.googleapis.com/v1/places/{id}'
GEOCODE_URL = 'https://maps.googleapis.com/maps/api/geocode/json'
TIMEOUT = 8
COORDS_TTL = 30 * 24 * 3600   # latitude / longitude (+ place id): ≤ 30 consecutive calendar days
CONTENT_TTL = 24 * 3600       # other Places content (labels, addresses, websites): a day
NEGATIVE_TTL = 30 * 24 * 3600  # "nothing found"
APIS = ('places_text', 'places_details', 'geocode', 'places_photos')
COUNTER_TTL = 3 * 24 * 3600
QUOTA_PAUSE = 120             # a per-minute (or unnamed) quota: answer "nothing" this long, then ask Google again
_MISS = object()
_local = threading.local()     # refusals in this thread (an import runs in one)


def key_configured():
    return bool(getattr(settings, 'GOOGLE_PLACES_API_KEY', ''))


# ---------------------------------------------------------------------------
# Counters and quota
# ---------------------------------------------------------------------------

def _today():
    return datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()  # Google's quota day


def _count(api, what, n=1):
    key = f'google:n:{_today()}:{api}:{what}'
    try:
        cache.incr(key, n)
        cache.touch(key, COUNTER_TTL)  # incr() re-saves with the cache's default timeout (5 min): keep the day's count
    except ValueError:  # Not logged: the counter expired; started again
        cache.set(key, n, COUNTER_TTL)
    if what == 'quota':
        counts = getattr(_local, 'refused', None)
        if counts is None:
            counts = _local.refused = {}
        counts[api] = counts.get(api, 0) + n


def refused():
    """{api: calls answered "nothing" for a quota} in this thread so far (compare two readings around a job)."""
    return dict(getattr(_local, 'refused', None) or {})


def usage(day=None):
    """{api: {calls, hits, errors, quota}} for one Pacific day (default today)."""
    day = day or _today()
    keys = {f'google:n:{day}:{api}:{w}': (api, w) for api in APIS for w in ('calls', 'hits', 'errors', 'quota')}
    got = cache.get_many(list(keys))
    out = {api: {'calls': 0, 'hits': 0, 'errors': 0, 'quota': 0} for api in APIS}
    for k, v in got.items():
        api, w = keys[k]
        out[api][w] = v
    return out


def _quota_key(api):
    return f'google:quota:{_today()}:{api}'


def over_quota(api):
    return bool(cache.get(_quota_key(api)))


DAILY = ('per day', 'perday', 'per_day', '/d/', '1/d', 'daily')


def per_day(body):
    """Google's refusal names a per-day quota ("Quota exceeded for quota metric 'SearchText' and limit 'SearchText
    per day'", an ErrorInfo / QuotaFailure detail with a per-day limit), not a per-minute one or none."""
    text = json.dumps(body or {}, default=str).lower().replace('-', ' ')
    return any(w in text for w in DAILY)


def _quota_hit(api, detail='', daily=False):
    now = datetime.now(ZoneInfo('America/Los_Angeles'))
    midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), now.tzinfo)
    seconds = max(60, int((midnight - now).total_seconds())) if daily else QUOTA_PAUSE
    if not cache.get(_quota_key(api)):
        logger.warning('Google %s quota reached (%s, %s): answering "nothing" %s', api, detail[:120],
                       'per day' if daily else 'not said to be per day',
                       'until midnight Pacific' if daily else f'for {seconds} s')
        _quota_alert(api, detail, daily, seconds)
    _count(api, 'quota')
    cache.set(_quota_key(api), True, seconds)


def _quota_alert(api, detail, daily, seconds):
    """The staff alert (kind `google_quota`, attnd/staff_alerts.py): once per API per Google quota day (Pacific)."""
    from django.urls import reverse

    from attnd import staff_alerts
    day = _today()
    ref = staff_alerts.reference('google_quota', day.replace('-', ''), APIS.index(api) + 1 if api in APIS else 0)
    today = usage().get(api, {})
    return staff_alerts.send(
        'google_quota', ref, f'Google {api} quota reached',
        [f'Google refused a {api} call for its quota ({detail or "no detail"}). Attnd answers "nothing" for that API '
         + ('until midnight Pacific, when Google’s daily quotas reset.' if daily else f'for {seconds} s, then asks '
            'again.'),
         'Imports keep going without those pins, photos or addresses and say why. Raise the quota in Google Cloud '
         '(APIs & Services → Quotas) if this happens often.'],
        f"{reverse('diagnostics:endpoints')}?ref={ref}", link_label='Open the Google usage in Platform → Logs',
        context=[('API', api), ('Quota', 'per day' if daily else 'per minute or unnamed'),
                 ('Today (Pacific)', f'{today.get("calls", 0)} calls, {today.get("hits", 0)} cache hits, '
                                     f'{today.get("errors", 0)} errors'),
                 ('Text searches a day', getattr(settings, 'GOOGLE_PLACES_TEXT_DAILY', 400) if api == 'places_text'
                  else '')],
        key=f'google_quota:{api}:{day}')


# ---------------------------------------------------------------------------
# Calls
# ---------------------------------------------------------------------------

def _hash(*parts):
    return hashlib.sha256(json.dumps(parts, default=str, ensure_ascii=False).encode()).hexdigest()[:40]


def _norm(text):
    return ' '.join((text or '').lower().split())[:300]


def _area(near):
    return (round(float(near[0]), 2), round(float(near[1]), 2)) if near else None


def _request(api, method, url, **kwargs):
    """The JSON body, or None (an error or a quota refusal: never raises, never retries)."""
    import httpx
    if over_quota(api):
        _count(api, 'quota')
        return None
    _count(api, 'calls')
    from diagnostics import log
    try:
        with log.span('google', api) as span:
            resp = httpx.request(method, url, timeout=TIMEOUT, **kwargs)
            span['status'] = str(resp.status_code)
            span['ok'] = resp.status_code < 400
    except Exception as exc:
        _count(api, 'errors')
        logger.warning('Google %s failed: %s', api, exc.__class__.__name__)
        return None
    body = {}
    try:
        body = resp.json()
    except ValueError:  # Not logged: a non-JSON body; the status is handled below
        pass
    status = (body.get('error') or {}).get('status', '') if isinstance(body.get('error'), dict) else ''
    if resp.status_code == 429 or status == 'RESOURCE_EXHAUSTED' or body.get('status') == 'OVER_QUERY_LIMIT':
        _quota_hit(api, status or body.get('status', '') or str(resp.status_code), daily=per_day(body))
        return None
    if resp.status_code >= 400:
        _count(api, 'errors')
        logger.warning('Google %s answered %s %s', api, resp.status_code, status)
        return None
    logger.info('Google %s call', api)
    return body


def searches_left():
    """Places Text Searches left today of GOOGLE_PLACES_TEXT_DAILY (the Google Cloud daily quota, SETUP.md)."""
    return max(0, getattr(settings, 'GOOGLE_PLACES_TEXT_DAILY', 400) - usage()['places_text']['calls'])


def text_search(query, near=None, radius=50000, limit=1, website=False, keep=0):
    """[{place_id, lat, lng, label, address, website?}] (may be empty). Coordinates and place ids are kept 30 days,
    labels / addresses / websites a day. `keep`: answer "nothing" (counted as a quota refusal) when a live call
    would leave fewer searches than that today (place images leave them to imports)."""
    query = ' '.join((query or '').split())[:300]
    if not query or not key_configured():
        return []
    base = _hash('text', _norm(query), _area(near), radius if near else None, limit, website)
    content = cache.get(f'google:tc:{base}', _MISS)
    coords = cache.get(f'google:tg:{base}', _MISS)
    if content is not _MISS and coords is not _MISS:
        _count('places_text', 'hits')
        return [{**c, **t} for c, t in zip(coords, content)]
    if keep and searches_left() <= keep:
        _count('places_text', 'quota')
        return []
    body = {'textQuery': query, 'pageSize': limit}
    if near:
        body['locationBias'] = {'circle': {'center': {'latitude': float(near[0]), 'longitude': float(near[1])},
                                           'radius': radius}}
    mask = 'places.id,places.displayName,places.formattedAddress,places.location' + (',places.websiteUri' if website else '')
    data = _request('places_text', 'POST', TEXT_SEARCH_URL, json=body,
                    headers={'X-Goog-Api-Key': settings.GOOGLE_PLACES_API_KEY, 'X-Goog-FieldMask': mask})
    if data is None:
        return []
    geo, text = [], []
    for p in data.get('places') or []:
        loc = p.get('location') or {}
        if loc.get('latitude') is None:
            continue
        geo.append({'place_id': p.get('id', ''), 'lat': loc['latitude'], 'lng': loc['longitude']})
        text.append({'label': (p.get('displayName') or {}).get('text') or p.get('formattedAddress', ''),
                     'address': p.get('formattedAddress', ''), **({'website': p.get('websiteUri') or ''} if website else {})})
    ttl = COORDS_TTL if geo else NEGATIVE_TTL
    cache.set(f'google:tg:{base}', geo, ttl)
    cache.set(f'google:tc:{base}', text, CONTENT_TTL if geo else NEGATIVE_TTL)
    return [{**c, **t} for c, t in zip(geo, text)]


def place_website(place_id):
    """The place's website (Place Details, ``websiteUri`` only), '' when it has none. Cached a day ('' 30 days)."""
    if not place_id or not key_configured():
        return ''
    key = f'google:web:{_hash(place_id)}'
    found = cache.get(key, _MISS)
    if found is not _MISS:
        _count('places_details', 'hits')
        return found
    data = _request('places_details', 'GET', DETAILS_URL.format(id=place_id),
                    headers={'X-Goog-Api-Key': settings.GOOGLE_PLACES_API_KEY, 'X-Goog-FieldMask': 'websiteUri'})
    if data is None:
        return ''
    site = data.get('websiteUri') or ''
    cache.set(key, site, CONTENT_TTL if site else NEGATIVE_TTL)
    return site


PHOTO_URL = 'https://places.googleapis.com/v1/{name}/media'


def photo_loads_left():
    """Live Google photo loads left today (Pacific day, like the quotas): GOOGLE_PHOTOS_DAILY_MAX in all."""
    return max(0, getattr(settings, 'GOOGLE_PHOTOS_DAILY_MAX', 2000) - usage()['places_photos']['calls'] // 2)  # 2 calls a load


def place_photo(place_id, max_width=1200):
    """{url, attributions: [{name, uri}]} for the place's first Google photo, or None. Never cached or stored:
    Google's terms don't allow keeping Places photos or their names, so every call asks again (Place Details with the
    `photos` field, then the photo's media URL without the redirect). Billed per call; the caller only uses it after
    Attnd's free sources found nothing, and the browser / app keeps the image in its own HTTP cache."""
    if not place_id or not key_configured() or photo_loads_left() <= 0:
        return None
    headers = {'X-Goog-Api-Key': settings.GOOGLE_PLACES_API_KEY}
    data = _request('places_photos', 'GET', DETAILS_URL.format(id=place_id),
                    headers={**headers, 'X-Goog-FieldMask': 'photos'})
    photos = (data or {}).get('photos') or []
    if not photos or not photos[0].get('name'):
        return None
    first = photos[0]
    media = _request('places_photos', 'GET', PHOTO_URL.format(name=first['name']), headers=headers,
                     params={'maxWidthPx': max(1, min(int(max_width), 4800)), 'skipHttpRedirect': 'true'})
    url = (media or {}).get('photoUri') or ''
    if not url.startswith('https://'):
        return None
    people = [{'name': a.get('displayName', '')[:120], 'uri': a.get('uri', '') if str(a.get('uri', '')).startswith('https://') else ''}
              for a in first.get('authorAttributions') or [] if a.get('displayName')]
    return {'url': url, 'attributions': people[:3]}


def photo_credit(attributions):
    names = ', '.join(a['name'] for a in attributions if a.get('name'))
    return f'Photo: {names} · Google Maps' if names else 'Photo: Google Maps'


def precision_of(result):
    """How exact a Geocoding result is: 'venue' (a building, a premise or a point of interest, or a rooftop / house
    number match), 'corner' (an intersection), 'street' (a route: the middle of a street that can be kilometres
    long) or 'city' (a locality, a postcode or anything larger)."""
    types = set(result.get('types') or [])
    location_type = ((result.get('geometry') or {}).get('location_type') or '').upper()
    if types & {'street_address', 'premise', 'subpremise', 'point_of_interest', 'establishment', 'park',
                'airport', 'natural_feature', 'tourist_attraction', 'stadium'} or location_type == 'ROOFTOP':
        return 'venue'
    if 'intersection' in types:
        return 'corner'
    if 'route' in types or location_type in ('GEOMETRIC_CENTER', 'RANGE_INTERPOLATED') \
            and not types & {'locality', 'postal_code', 'administrative_area_level_1', 'administrative_area_level_2',
                             'sublocality', 'neighborhood', 'political'}:
        return 'street'
    return 'city'


def geocode(address):
    """{place_id, lat, lng, address, precision} or None (precision: precision_of). Coordinates, place id and precision
    30 days, the formatted address a day."""
    address = ' '.join((address or '').split())[:300]
    if not address or not key_configured():
        return None
    base = _hash('geo2', _norm(address))  # geo2: the cached coordinates carry their precision
    coords = cache.get(f'google:gg:{base}', _MISS)
    if coords is not _MISS:
        _count('geocode', 'hits')
        if not coords:
            return None
        return {'precision': 'venue', **coords, 'address': cache.get(f'google:gc:{base}') or ''}
    data = _request('geocode', 'GET', GEOCODE_URL, params={'address': address, 'key': settings.GOOGLE_PLACES_API_KEY})
    if data is None:
        return None
    results = data.get('results') or []
    if not results:
        if data.get('status') in ('ZERO_RESULTS', 'OK'):
            cache.set(f'google:gg:{base}', {}, NEGATIVE_TTL)
        else:
            _count('geocode', 'errors')
        return None
    first = results[0]
    loc = first['geometry']['location']
    coords = {'place_id': first.get('place_id', ''), 'lat': loc['lat'], 'lng': loc['lng'],
              'precision': precision_of(first)}
    cache.set(f'google:gg:{base}', coords, COORDS_TTL)
    cache.set(f'google:gc:{base}', first.get('formatted_address', ''), CONTENT_TTL)
    return {**coords, 'address': first.get('formatted_address', '')}
