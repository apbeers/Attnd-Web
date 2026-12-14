"""The AI import's offline scorecard (event-creator round 1, Dec 4, 2026): `manage.py import_eval`.

Runs a prospect's test-event import end to end (prospects.testing.create_test_event → scrape.jobs.run_job: crawl,
extraction, geocoding, dates, the event) on fixtures made from the evaluation's evidence and ground truth
(prospects/eval_fixtures.py), with no network and no AI:

- **The websites** are saved pages served at the fetcher's lowest level (attnd.fetch's opener), so the real request
  headers, redirects-free statuses, robots.txt and the crawler's order all run. A site the round-1 fetcher couldn't
  read (it gave nothing in 0.1-2 s, status not logged) is modelled by `refuse`: "old-headers" answers 403 to a request
  without the standard Accept / Accept-Language headers (an assumption: the researchers' plain readers got those
  pages), "all" refuses every request (cause unknown).
- **The AI** is a recorded extraction per fixture: `ai.site` when the sources hold the site's text, `ai.fallback` for
  the prospect's-details path. A location, item or field with `_needs` is kept only when that text was in what the
  model was sent (it can only extract what it read). The recorded answers are the same before and after a change,
  so the scorecard measures the pipeline around the model (fetching, crawl order, feeds, dates, geocoding, items),
  not the prompt.
- **Google** is a small gazetteer per fixture (`geo`): the first entry whose words are all in the query answers; an
  entry with `far` models a lookup without the city landing in another state.

Scores follow handoff/event-creator/rubric.md for D (dates), A (address and pin), P (places) and S (schedule), 0-2
each; T (details) needs a person and is left out. `cost` estimates the AI calls' tokens and dollars (claude-haiku-5-5
prices) from what was sent: text at ~4 characters a token, a PDF page ~2,000 tokens, an image ~1,600 (a downscaled one:
its pixels / 750).

Round 2 (Dec 4, 2026) adds what the second scorecard found: the API's 8,000 px image limit (`AI` raises the API's
error for a bigger image, as job 5477 got), a first answer that drops most of the schedule (`ai.site_first`: Stock
Show's 0 items, Denton's 36 of 119; the schedule-only retry gets `ai.site`'s), other answers chosen by what the model
read (`ai.alt`), Google's precision (`geo` entries with `precision`: street / city) and websites, a previous import
(`previous_items`) and the prospect's notes. `checks` lists what must not reach attendees (`leak`: internal notes;
`stale`: the past edition's dates in text) and stacked pins; they are reported apart from the 0-8 score (`X` = how many
failed).

Round 3 (Dec 4, 2026) adds the third scorecard's cases (prospects/eval_fixtures_round3.py): a host that closes the
connection (`refuse: closed`, Food + Wine's "Remote end closed connection"), the schedule-only retry's own answer
(`ai.recovery`; else the site answer's items), and checks reported with X: `truth.name` (the event keeps its name: no
other site's event built in its place), `truth.unread` (the job says up front which site it couldn't read),
`truth.pinned` (places that must have a pin), `truth.unpinned` (places that must not: several spots, a city's
middle), `truth.times` (item name → local HH:MM it must start at), `truth.linked` (item → its place), `truth.no_items`
(a stale source's items must not be built) and `truth.text_has` (phrases the attendee text must keep, e.g. a past
edition's facts with their own year); `truth.open_end` scores a season without an announced end (open, or weeks
long, not one day). Places stacked on the venue's own point (within
scrape.service.VENUE_KM of the event pin) are its grounds (round 3: misses take the venue's pin; Will Rogers
Coliseum and Denton's 11 places unpinned were the failure), not a fallback answer: the stacked check leaves them out.

Round 5 (Dec 5, 2026) adds the dev cases after round 4 (prospects/eval_fixtures_round5.py) and three checks:
`truth.no_search` (words no Places text search may contain: an amenity with only the city as its address is never
searched), `truth.estimated` (the job's `dates_estimated`: the prospect's guessed dates, announced by no page, must be
marked, and announced ones must not) and `truth.dates_unknown` (D scores an event correctly left without dates).

Round 6 (Dec 13, 2026) adds Third Thursday from its real pages (prospects/eval_fixtures_round6.py) and a fixture's
`today` (the day a rhythm's next edition is counted from: prospects.testing._today).
"""

import json
from contextlib import ExitStack
from datetime import date, datetime, timedelta
from unittest import mock

from django.test import override_settings

PRICE_IN, PRICE_OUT = 0.10 / 1e6, 0.50 / 1e6  # claude-haiku-5-5, USD per token (attnd/settings.py STUDIO_PRICES)
OLD_UA_HINTS = ('AttndStudio',)


# --- The websites ------------------------------------------------------------------------------------------------

class _Response:
    def __init__(self, url, status, ctype, body):
        import io
        self._url, self.status, self._body = url, status, io.BytesIO(body)
        self.headers = {'Content-Type': ctype, 'Content-Length': str(len(body))}

    def read(self, n=-1):
        return self._body.read(n)

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _norm_url(url):
    return url.split('#')[0]


class Web:
    """The fixture's saved pages, served to attnd.fetch's opener. `requests` keeps every request's URL and headers."""

    def __init__(self, fx):
        self.sites = fx.get('site') or {}
        self.refuse = fx.get('refuse') or {}
        self.requests = []

    def _refused(self, host, headers):
        rule = self.refuse.get(host)
        if rule == 'closed':
            # What http.client raises (RemoteDisconnected is a ConnectionResetError), without a raw HTTP import here.
            raise ConnectionResetError('Remote end closed connection without response')
        if rule == 'all':
            return True
        if rule == 'old-headers':
            return not headers.get('Accept-language') or headers.get('Accept') == '*/*' \
                or any(h in headers.get('User-agent', '') for h in OLD_UA_HINTS)
        return False

    def open(self, request, timeout=None):
        from urllib.error import HTTPError
        from urllib.parse import urlparse
        url = _norm_url(request.full_url)
        headers = dict(request.header_items())
        self.requests.append((url, headers))
        host = (urlparse(url).hostname or '').lower()
        if self._refused(host, headers):
            raise HTTPError(url, 403, 'Forbidden', {}, None)
        page = self.sites.get(url) or self.sites.get(url.rstrip('/') + '/') or self.sites.get(url.rstrip('/'))
        if page is None:
            raise HTTPError(url, 404, 'Not Found', {}, None)
        status = page.get('status', 200)
        if status >= 400:
            raise HTTPError(url, status, 'Error', {}, None)
        body = page.get('body', '')
        body = body() if callable(body) else body  # images are drawn when asked for
        body = body.encode() if isinstance(body, str) else body
        return _Response(url, status, page.get('type', 'text/html'), body)


# --- The AI ------------------------------------------------------------------------------------------------------

def _keep(value, seen):
    """The recorded answer without the parts whose `_needs` text the model wasn't sent."""
    if isinstance(value, dict):
        needs = value.get('_needs')
        if needs and not any(n.lower() in seen for n in ([needs] if isinstance(needs, str) else needs)):
            return None
        return {k: _keep(v, seen) for k, v in value.items() if k != '_needs'}
    if isinstance(value, list):
        return [x for x in (_keep(v, seen) for v in value) if x is not None]
    return value


MAX_IMAGE_PX = 8000  # the API refuses an image with a longer side (job 5477)


class AI:
    """The recorded extraction. Counts what each call was sent, for the cost estimate."""

    def __init__(self, fx):
        self.fx, self.calls = fx, []

    def _pick(self, seen, first):
        ai = self.fx.get('ai') or {}
        marker = ai.get('site_marker', '').lower()
        if marker and marker in seen:
            return 'site_first' if first and 'site_first' in ai else 'site'
        for i, alt in enumerate(ai.get('alt') or []):
            if alt['marker'].lower() in seen:
                return i
        return 'fallback'

    def structured(self, *, system, content, schema, **kwargs):
        from decimal import Decimal

        from attnd.claude import ClaudeError
        props = schema.get('properties') or {}
        if 'schedule' not in props:  # tags and other small calls: nothing to add
            return {'tag_vocabulary': [], 'tagged': []}, Decimal(0)
        parts = content if isinstance(content, list) else [{'type': 'text', 'text': content}]
        for i, p in enumerate(parts):
            if p.get('type') == 'image' and max(p.get('_px') or (0, 0)) > MAX_IMAGE_PX:
                self.calls.append({'which': 'refused', 'chars': 0, 'pdf_pages': 0, 'images': 0, 'tokens_in': 0,
                                   'tokens_out': 0})
                raise ClaudeError(f'Claude: BadRequestError: messages.0.content.{i}.image.source.base64.data: At '
                                  f'least one of the image dimensions exceed max allowed size: {MAX_IMAGE_PX} pixels')
        text = '\n'.join(p.get('text', '') for p in parts if p.get('type') == 'text')
        pdf_pages = sum(p.get('_pages', 1) for p in parts if p.get('type') == 'document')
        images = [p for p in parts if p.get('type') == 'image']
        seen = text.lower() + ''.join(f"\npdf:{p.get('name', '')}".lower() for p in parts
                                      if p.get('type') == 'document')
        seen += ''.join(f"\nimage:{p.get('name', '')}".lower() for p in images)
        recovery = 'locations' not in props  # the schedule-only second look
        which = self._pick(seen, first=not recovery and not any(c['which'] != 'refused' for c in self.calls)) \
            if not (recovery and 'recovery' in (self.fx.get('ai') or {})) else 'recovery'

        if isinstance(which, int):
            answer, which = self.fx['ai']['alt'][which]['answer'], f'alt{which}'
        else:
            answer = self.fx['ai'][which]
        answer = _keep(json.loads(json.dumps(answer)), seen)
        if recovery:
            answer = {k: answer.get(k, []) for k in props}
        image_tokens = sum(min(1600, (p['_px'][0] * p['_px'][1]) / 750) if p.get('_px') else 1600 for p in images)
        tokens_in = (len(system) + len(json.dumps(schema)) + len(text)) / 4 + pdf_pages * 2000 + image_tokens
        tokens_out = len(json.dumps(answer)) / 3.5
        self.calls.append({'which': ('recovery:' if recovery else '') + str(which), 'chars': len(text),
                           'pdf_pages': pdf_pages, 'images': len(images), 'tokens_in': round(tokens_in),
                           'tokens_out': round(tokens_out)})
        return answer, Decimal(str(round(tokens_in * PRICE_IN + tokens_out * PRICE_OUT, 6)))


def _document_block(data, media_type='application/pdf', name=''):
    import re
    return {'type': 'document', '_pages': max(1, len(re.findall(rb'/Type\s*/Page(?![s\w])', data or b''))),
            'name': name}


def _image_block(data, media_type):
    from scrape.crawler import _image_size
    return {'type': 'image', '_px': _image_size(data)}


# --- Google ------------------------------------------------------------------------------------------------------

TYPES = {'venue': (['premise', 'point_of_interest'], 'ROOFTOP'), 'corner': (['intersection'], 'GEOMETRIC_CENTER'),
         'street': (['route'], 'GEOMETRIC_CENTER'), 'city': (['locality', 'political'], 'APPROXIMATE')}


class _GoogleResponse:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class Geo:
    """The fixture's gazetteer: the first entry whose `q` words are all in the query (lower case) answers. Round 4:
    served as Google's HTTP answers under attnd/google.py (its key check, cache, counters and quota handling all
    run; the round-4 scorecard's 0 place searches were a quota latch a mocked helper can't show). `geo_refuse`
    ({api: 'day' | 'minute'}) answers that API's calls with Google's 429 for that quota."""

    def __init__(self, fx):
        self.entries, self.queries = fx.get('geo') or [], []
        self.refuse = fx.get('geo_refuse') or {}
        self.http_calls = []

    def request(self, method, url, **kwargs):
        """httpx.request as attnd/google.py calls it."""
        api = 'geocode' if 'geocode' in url else 'places_text' if 'searchText' in url else 'places_details'
        self.http_calls.append(api)
        if api in self.refuse:
            limit = 'SearchText per day' if self.refuse[api] == 'day' else 'SearchText per minute'
            return _GoogleResponse(429, {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED', 'message':
                                                   f"Quota exceeded for quota metric 'SearchText' and limit '{limit}'"}})
        if api == 'geocode':
            e = self._find((kwargs.get('params') or {}).get('address', ''), 'geocode')
            if not e:
                return _GoogleResponse(200, {'status': 'ZERO_RESULTS', 'results': []})
            types, location_type = TYPES.get(e.get('precision', 'venue'), TYPES['venue'])
            return _GoogleResponse(200, {'status': 'OK', 'results': [{
                'place_id': '', 'formatted_address': e.get('address', ''), 'types': types,
                'geometry': {'location': {'lat': e['pin'][0], 'lng': e['pin'][1]}, 'location_type': location_type}}]})
        if api == 'places_text':
            e = self._find((kwargs.get('json') or {}).get('textQuery', ''), 'places')
            if not e:
                return _GoogleResponse(200, {})
            return _GoogleResponse(200, {'places': [{
                'id': '', 'displayName': {'text': e.get('label', '')}, 'formattedAddress': e.get('address', ''),
                'location': {'latitude': e['pin'][0], 'longitude': e['pin'][1]}, 'websiteUri': e.get('website', '')}]})
        return _GoogleResponse(200, {})

    def _find(self, query, kind):
        q = ' '.join((query or '').lower().replace(',', ' ').split())
        self.queries.append((kind, query))
        for e in self.entries:
            if e.get('only') and e['only'] != kind:
                continue
            words = e['q'] if isinstance(e['q'], list) else [e['q']]
            if all(w.lower() in q for w in words) and not any(w.lower() in q for w in e.get('unless', [])):
                return e
        return None

    def geocode(self, address):
        e = self._find(address, 'geocode')
        return {'place_id': '', 'lat': e['pin'][0], 'lng': e['pin'][1], 'address': e.get('address', ''),
                'precision': e.get('precision', 'venue')} if e else None

    def text_search(self, query, near=None, radius=50000, limit=1, website=False):
        e = self._find(query, 'places')
        return [{'place_id': '', 'lat': e['pin'][0], 'lng': e['pin'][1], 'label': e.get('label', ''),
                 'address': e.get('address', ''), **({'website': e.get('website', '')} if website else {})}] \
            if e else []


# --- Running and scoring -----------------------------------------------------------------------------------------

def _day(value):
    return date.fromisoformat(value) if value else None


def run(fx, owner):
    """Import one fixture as a prospect's test event. Returns {'event', 'job', 'web', 'ai', 'geo'}."""
    from attnd import fetch
    from prospects import testing
    from prospects.models import Prospect
    from scrape import jobs
    p = fx['prospect']
    prospect = Prospect.objects.create(name=p['name'], city=p.get('city', ''), venue=p.get('venue', ''),
                                       start_date=_day(p.get('start')), end_date=_day(p.get('end')),
                                       urls=p.get('urls', []), summary=p.get('summary', ''),
                                       notes=p.get('notes', ''), fit_reasons=p.get('fit_reasons', []))
    if fx.get('previous_items'):
        _previous_import(prospect, owner, fx['previous_items'])
    web, ai, geo = Web(fx), AI(fx), Geo(fx)
    from django.core.cache import cache
    cache.clear()  # the throwaway database's cache: no fixture's Google answers (or quota) carry to the next
    with ExitStack() as stack:
        stack.enter_context(override_settings(INGEST_RUN_INLINE=False, GOOGLE_PLACES_API_KEY='eval',
                                              PLACE_IMAGES_ENABLED=False, DIAGNOSTICS_CAPTURE='off'))
        for target, value in (
                ('attnd.fetch._opener', mock.Mock(open=web.open)),
                ('attnd.fetch._public_host', lambda host: True),
                ('attnd.claude.available', lambda: True),
                ('attnd.claude.structured', ai.structured),
                ('attnd.claude.document_block', _document_block),
                ('attnd.claude.image_block', _image_block),
                ('httpx.request', geo.request),
                ('scrape.jobs._pick_theme', lambda *a, **k: None),
                ('scrape.detail_fill.targets', lambda data: [])):
            stack.enter_context(mock.patch(target, value))
        if fx.get('today'):  # round 6: a rhythm's next edition is counted from the case's own day
            stack.enter_context(mock.patch('prospects.testing._today', lambda: _day(fx['today'])))
        job = testing.create_test_event(prospect, owner, timezone_name='America/Chicago',
                                        replace=bool(prospect.event_id))
        jobs.run_job(job.pk)
    del fetch
    job.refresh_from_db()
    return {'job': job, 'event': job.event, 'web': web, 'ai': ai, 'geo': geo}


def _previous_import(prospect, owner, n):
    """The prospect's earlier test event with `n` schedule items (round 1's Denton had 119)."""
    from django.utils import timezone

    from events.models import Event, ScheduledItem, generate_event_code
    start = timezone.now()
    event = Event.objects.create(name=prospect.name, event_code=generate_event_code(), user=owner, start_time=start,
                                 testing_only=True, timezone='America/Chicago')
    ScheduledItem.objects.bulk_create([ScheduledItem(event=event, name=f'Set {i}', start_time=start)
                                       for i in range(n)])
    prospect.event = event
    prospect.save(update_fields=['event'])


def _km(a, b):
    from scrape.service import _km as km
    return km(a[0], a[1], b[0], b[1])


def _matches(name, truth):
    n = ' '.join(str(name or '').lower().replace('&', 'and').split())
    return any(a.lower() in n for a in truth.get('aliases', [truth['name']]))


def score(fx, result):
    """{'D', 'A', 'P', 'S', 'total', 'notes'} for one fixture (rubric.md, without T)."""
    from attnd.zones import tz_or_utc
    truth, event, notes = fx['truth'], result['event'], []
    if event is None:
        return {'D': 0, 'A': 0, 'P': 0, 'S': 0, 'total': 0, 'X': 0, 'notes': ['no event: ' + (result['job'].error or '')[:160]]}
    tz = tz_or_utc(event.timezone)
    start = event.start_time.astimezone(tz)
    end = event.end_time.astimezone(tz) if event.end_time else None
    if end is not None and (end.hour, end.minute) == (0, 0) and end.date() > start.date():
        end = end - timedelta(minutes=1)  # an end at 00:00 ends the event as its last day begins (Thin Line, West Main)
    # D
    if truth.get('dates_unknown'):
        d = 2 if event.dates_unknown else 0  # no date anywhere: none is invented (round 5)
        if not d:
            notes.append(f'D: dated {start.date()} though nothing gives a date')
    elif event.dates_unknown or start.date() != _day(truth['start']):
        d = 0
        notes.append(f'D: start {start.date()} (truth {truth["start"]})')
    elif truth.get('open_end') and end is not None and (end.date() - start.date()).days < 7:
        d = 1  # a season with no announced end: open, or at least its weeks (Christmas: not one day)
        notes.append(f'D: a season squashed to {end.date()}')
    elif not truth.get('open_end') and (end is None or end.date() != _day(truth['end'])):
        d = 1
        notes.append(f'D: end {end.date() if end else None} (truth {truth["end"]})')
    elif truth.get('open') and start.strftime('%H:%M') != truth['open']:
        d = 1
        notes.append(f'D: opens {start:%H:%M} (truth {truth["open"]})')
    else:
        d = 2
    # A
    pin = [float(event.latitude), float(event.longitude)] if event.latitude is not None else None
    office = any(o.lower() in (event.address or '').lower() for o in truth.get('not_venue', []))
    if pin is None:
        a = 0
        notes.append('A: no event pin')
    else:
        off = _km(pin, truth['pin'])
        a = 2 if off <= 1 else 1 if off <= 5 else 0
        if office:
            a = min(a, 1)
            notes.append(f'A: address is not the venue ({event.address[:60]})')
        if a < 2:
            notes.append(f'A: pin {off:.1f} km off')
    # P
    places = list(event.location_set.all())
    real = [t for t in truth['places'] if any(_matches(loc.name, t) for loc in places)]
    junk = [loc for loc in places if not any(_matches(loc.name, t) for t in truth['places'])]
    bad_pin = [loc for loc in places if loc.latitude is not None and
               _km([float(loc.latitude), float(loc.longitude)], truth['pin']) > truth.get('area_km', 3)]
    share = len(real) / max(len(truth['places']), 1)
    if not truth['places']:  # the sources name none: no invented ones
        p = 2 if not places else 1
    else:
        p = 2 if share >= 0.6 and len(junk) <= max(1, len(places) // 10) and not bad_pin else \
            1 if (share >= 0.25 or real) and len(bad_pin) < max(len(places), 1) else 0
    if truth['places'] and p < 2:
        notes.append(f'P: {len(real)}/{len(truth["places"])} real, {len(junk)} junk, {len(bad_pin)} pinned outside')
    # S
    items = list(event.scheduleditem_set.all())
    if truth.get('items'):
        hit = 0
        for t in truth['items']:
            for it in items:
                local = it.start_time.astimezone(tz)
                if _matches(it.name, t) and local.date() == _day(t['day']) and \
                        (not t.get('time') or local.strftime('%H:%M') == t['time']):
                    hit += 1
                    break
        share_s = hit / len(truth['items'])
        s = 2 if share_s >= 0.6 else 1 if hit else 0
        if s < 2:
            notes.append(f'S: {hit}/{len(truth["items"])} items')
    else:
        s = 2
    return {'D': d, 'A': a, 'P': p, 'S': s, 'total': d + a + p + s, 'notes': notes,
            'X': checks(fx, event, places, items, notes)}


def attendee_text(event, places=None, items=None):
    """Everything the apps show or answer from: the event, its places and items (names, texts, context)."""
    places = places if places is not None else list(event.location_set.all())
    items = items if items is not None else list(event.scheduleditem_set.all())
    parts = [event.name, event.description, event.address, json.dumps(event.context, ensure_ascii=False)]
    for loc in places:
        parts += [loc.name, loc.snippet, loc.description, loc.address, json.dumps(loc.context, ensure_ascii=False)]
    for it in items:
        parts += [it.name, it.description, json.dumps(it.context, ensure_ascii=False)]
    return '\n'.join(str(p or '') for p in parts)


def checks(fx, event, places, items, notes):
    """Failed checks outside the 0-8 score: internal notes or the past edition's dates in attendee text, and places
    stacked on one pin. Returns how many failed (each is in `notes`)."""
    truth, failed = fx['truth'], 0
    text = attendee_text(event, places, items).lower()
    for phrase in truth.get('leak', []):
        if phrase.lower() in text:
            failed += 1
            notes.append(f'X: internal text reached attendees: "{phrase}"')
    for phrase in truth.get('stale', []):
        hay = event.name.lower() if phrase.startswith('name:') else text
        needle = phrase.removeprefix('name:').lower()
        if needle in hay:
            failed += 1
            notes.append(f'X: past-edition text: "{phrase}"')
    if truth.get('name') and truth['name'].lower() not in event.name.lower():
        failed += 1
        notes.append(f'X: the event is "{event.name}", not {truth["name"]}')
    unread = (fx.get('_job_result') or {}).get('unread') or ''
    if truth.get('unread') and truth['unread'].lower() not in unread.lower():
        failed += 1
        notes.append(f'X: the job doesn\'t say up front that it couldn\'t read {truth["unread"]} ({unread[:80]!r})')
    for alias in truth.get('pinned', []):
        hit = [loc for loc in places if alias.lower() in loc.name.lower()]
        if not hit or any(loc.latitude is None for loc in hit):
            failed += 1
            notes.append(f'X: "{alias}" has no pin' if hit else f'X: no place "{alias}"')
    for alias in truth.get('unpinned', []):
        if any(alias.lower() in loc.name.lower() and loc.latitude is not None for loc in places):
            failed += 1
            notes.append(f'X: "{alias}" got a pin it shouldn\'t have')
    from attnd.zones import tz_or_utc
    tz = tz_or_utc(event.timezone)
    for alias, hhmm in (truth.get('times') or {}).items():
        hit = [it for it in items if alias.lower() in it.name.lower()]
        if not hit or any(it.start_time.astimezone(tz).strftime('%H:%M') != hhmm for it in hit):
            failed += 1
            notes.append(f'X: "{alias}" starts at '
                         f'{[it.start_time.astimezone(tz).strftime("%H:%M") for it in hit]} (truth {hhmm})')
    for item_alias, place_alias in (truth.get('linked') or {}).items():
        hit = [it for it in items if item_alias.lower() in it.name.lower()]
        if not hit or any(not it.location_id or place_alias.lower() not in it.location.name.lower() for it in hit):
            failed += 1
            notes.append(f'X: "{item_alias}" isn\'t at {place_alias}')
    if truth.get('no_items') and items:
        failed += 1
        notes.append(f'X: {len(items)} items from a stale source (truth: none)')
    for phrase in truth.get('text_has', []):
        if phrase.lower() not in text:
            failed += 1
            notes.append(f'X: attendee text lost "{phrase}"')
    # Round 4: what must not reach attendees (source talk, dead links), what the job must say, its first step, the
    # widgets it must name as not read and the fetches a rejected alternate may cost.
    for phrase in truth.get('text_lacks', []):
        if phrase.lower() in text:
            failed += 1
            notes.append(f'X: attendee text has "{phrase}"')
    result = fx.get('_job_result') or {}
    for word in truth.get('no_search', []):
        spent = [q for kind, q in fx.get('_geo_queries') or [] if kind == 'places' and word.lower() in q.lower()]
        if spent:
            failed += 1
            notes.append(f'X: a Places search was spent on {spent[0]!r}')
    if 'estimated' in truth and bool(result.get('dates_estimated')) != truth['estimated']:
        failed += 1
        notes.append('X: the guessed dates aren\'t marked as estimated' if truth['estimated'] else
                     'X: announced dates are marked as estimated')
    said = ' '.join([result.get('notes') or '', result.get('unread') or '']).lower()
    for phrase in truth.get('job_says', []):
        if phrase.lower() not in said:
            failed += 1
            notes.append(f'X: the job doesn\'t say "{phrase}"')
    steps = fx.get('_job_steps') or []
    if truth.get('first_step') and not (steps and steps[0].get('text', '').lower().startswith(
            truth['first_step'].lower())):
        failed += 1
        notes.append(f'X: the first step is {(steps[0].get("text", "") if steps else "")[:60]!r}')
    not_read = ' '.join(((result.get('fetch') or {}).get('summary') or {}).get('not_read') or []).lower()
    for widget in truth.get('not_read', []):
        if widget.lower() not in not_read:
            failed += 1
            notes.append(f'X: {widget} isn\'t named as not read')
    if truth.get('max_fetches') and fx.get('_requests', 0) > truth['max_fetches']:
        failed += 1
        notes.append(f'X: {fx["_requests"]} fetches (at most {truth["max_fetches"]})')
    from scrape import service
    venue_km = getattr(service, 'VENUE_KM', 0.15)
    event_pin = [float(event.latitude), float(event.longitude)] if event.latitude is not None else None
    pins = {}
    for loc in places:
        if loc.latitude is not None:
            at = (round(float(loc.latitude), 5), round(float(loc.longitude), 5))
            if event_pin is None or _km(list(at), event_pin) > venue_km:
                pins.setdefault(at, []).append(loc)
    # A group is a stack unless its places are described against one of them ("adjacent to Ariat Arena").
    stacked = [[p.name for p in group] for group in pins.values() if len(group) >= truth.get('stack_max', 3)
               and not any(a.name.lower() in (b.address or '').lower() for a in group for b in group if a is not b)]
    if stacked:
        failed += 1
        notes.append(f'X: {sum(len(n) for n in stacked)} places stacked on {len(stacked)} pin(s)')
    return failed


def evaluate(owner, fixtures=None, keys=None):
    """Every fixture (or `keys`): rows of scores, cost and the import path, and the totals."""
    from prospects.eval_fixtures import FIXTURES
    from prospects.eval_fixtures_round2 import FIXTURES as ROUND2
    from prospects.eval_fixtures_round3 import FIXTURES as ROUND3
    from prospects.eval_fixtures_round4 import FIXTURES as ROUND4
    from prospects.eval_fixtures_round5 import FIXTURES as ROUND5
    from prospects.eval_fixtures_round6 import FIXTURES as ROUND6
    rows = []
    for fx in fixtures or FIXTURES + ROUND2 + ROUND3 + ROUND4 + ROUND5 + ROUND6:
        if keys and fx['key'] not in keys:
            continue
        result = run(fx, owner)
        fx = {**fx, '_job_result': result['job'].result or {}, '_job_steps': result['job'].steps or [],
              '_requests': len(result['web'].requests), '_geo_queries': result['geo'].queries}
        row = {'key': fx['key'], **score(fx, result)}
        job = result['job']
        row['path'] = 'prospect details' if (job.result or {}).get('source') == 'prospect_details' else \
            'failed' if job.status != 'done' else 'website'
        extraction = [c for c in result['ai'].calls]
        row['ai_calls'] = len([c for c in extraction if c['which'] != 'refused'])
        row['tokens_in'] = sum(c['tokens_in'] for c in extraction)
        row['tokens_out'] = sum(c['tokens_out'] for c in extraction)
        row['cost'] = round(row['tokens_in'] * PRICE_IN + row['tokens_out'] * PRICE_OUT, 5)
        row['requests'] = len(result['web'].requests)
        rows.append(row)
    total = {k: sum(r[k] for r in rows) for k in ('D', 'A', 'P', 'S', 'total', 'X', 'requests')}
    total['max'] = 8 * len(rows)
    total['cost'] = round(sum(r['cost'] for r in rows), 5)
    return {'rows': rows, 'total': total, 'when': datetime.now().isoformat(timespec='seconds')}
