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
each; T (details) needs a person and is left out. `cost` estimates the extraction call's tokens and dollars
(claude-haiku-5-5 prices) from what was sent: text at ~4 characters a token, a PDF page ~2,000 tokens, an image ~1,600.
"""

import json
from contextlib import ExitStack
from datetime import date, datetime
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


class AI:
    """The recorded extraction. Counts what each call was sent, for the cost estimate."""

    def __init__(self, fx):
        self.fx, self.calls = fx, []

    def structured(self, *, system, content, schema, **kwargs):
        from decimal import Decimal
        if 'locations' not in (schema.get('properties') or {}):  # tags and other small calls: nothing to add
            return {'tag_vocabulary': [], 'tagged': []}, Decimal(0)
        parts = content if isinstance(content, list) else [{'type': 'text', 'text': content}]
        text = '\n'.join(p.get('text', '') for p in parts if p.get('type') == 'text')
        pdf_pages = sum(p.get('_pages', 1) for p in parts if p.get('type') == 'document')
        images = sum(1 for p in parts if p.get('type') == 'image')
        seen = text.lower() + ''.join(f"\npdf:{p.get('name', '')}".lower() for p in parts
                                      if p.get('type') == 'document')
        marker = (self.fx.get('ai') or {}).get('site_marker', '').lower()
        which = 'site' if marker and marker in seen else 'fallback'
        answer = _keep(json.loads(json.dumps(self.fx['ai'][which])), seen)
        tokens_in = (len(system) + len(json.dumps(schema)) + len(text)) / 4 + pdf_pages * 2000 + images * 1600
        tokens_out = len(json.dumps(answer)) / 3.5
        self.calls.append({'which': which, 'chars': len(text), 'pdf_pages': pdf_pages, 'images': images,
                           'tokens_in': round(tokens_in), 'tokens_out': round(tokens_out)})
        return answer, Decimal(str(round(tokens_in * PRICE_IN + tokens_out * PRICE_OUT, 6)))


def _document_block(data, media_type='application/pdf', name=''):
    import re
    return {'type': 'document', '_pages': max(1, len(re.findall(rb'/Type\s*/Page(?![s\w])', data or b''))),
            'name': name}


def _image_block(data, media_type):
    return {'type': 'image'}


# --- Google ------------------------------------------------------------------------------------------------------

class Geo:
    """The fixture's gazetteer: the first entry whose `q` words are all in the query (lower case) answers."""

    def __init__(self, fx):
        self.entries, self.queries = fx.get('geo') or [], []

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
        return {'place_id': '', 'lat': e['pin'][0], 'lng': e['pin'][1], 'address': e.get('address', '')} if e else None

    def text_search(self, query, near=None, radius=50000, limit=1, website=False):
        e = self._find(query, 'places')
        return [{'place_id': '', 'lat': e['pin'][0], 'lng': e['pin'][1], 'label': e.get('label', ''),
                 'address': e.get('address', '')}] if e else []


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
                                       urls=p.get('urls', []), summary=p.get('summary', ''))
    web, ai, geo = Web(fx), AI(fx), Geo(fx)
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
                ('attnd.google.key_configured', lambda: True),
                ('attnd.google.geocode', geo.geocode),
                ('attnd.google.text_search', geo.text_search),
                ('scrape.jobs._pick_theme', lambda *a, **k: None),
                ('scrape.detail_fill.targets', lambda data: [])):
            stack.enter_context(mock.patch(target, value))
        job = testing.create_test_event(prospect, owner, timezone_name='America/Chicago')
        jobs.run_job(job.pk)
    del fetch
    job.refresh_from_db()
    return {'job': job, 'event': job.event, 'web': web, 'ai': ai, 'geo': geo}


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
        return {'D': 0, 'A': 0, 'P': 0, 'S': 0, 'total': 0, 'notes': ['no event']}
    tz = tz_or_utc(event.timezone)
    start = event.start_time.astimezone(tz)
    end = event.end_time.astimezone(tz) if event.end_time else None
    # D
    if event.dates_unknown or start.date() != _day(truth['start']):
        d = 0
        notes.append(f'D: start {start.date()} (truth {truth["start"]})')
    elif end is None or end.date() != _day(truth['end']):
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
    return {'D': d, 'A': a, 'P': p, 'S': s, 'total': d + a + p + s, 'notes': notes}


def evaluate(owner, fixtures=None, keys=None):
    """Every fixture (or `keys`): rows of scores, cost and the import path, and the totals."""
    from prospects.eval_fixtures import FIXTURES
    rows = []
    for fx in fixtures or FIXTURES:
        if keys and fx['key'] not in keys:
            continue
        result = run(fx, owner)
        row = {'key': fx['key'], **score(fx, result)}
        job = result['job']
        row['path'] = 'prospect details' if (job.result or {}).get('source') == 'prospect_details' else \
            'failed' if job.status != 'done' else 'website'
        extraction = [c for c in result['ai'].calls]
        row['tokens_in'] = sum(c['tokens_in'] for c in extraction)
        row['tokens_out'] = sum(c['tokens_out'] for c in extraction)
        row['cost'] = round(row['tokens_in'] * PRICE_IN + row['tokens_out'] * PRICE_OUT, 5)
        row['requests'] = len(result['web'].requests)
        rows.append(row)
    total = {k: sum(r[k] for r in rows) for k in ('D', 'A', 'P', 'S', 'total')}
    total['max'] = 8 * len(rows)
    total['cost'] = round(sum(r['cost'] for r in rows), 5)
    return {'rows': rows, 'total': total, 'when': datetime.now().isoformat(timespec='seconds')}
