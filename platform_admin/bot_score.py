"""How likely a visitor journey is a bot (owner, Dec 12, 2026: "Add a bot score"; docs/web/platform-and-billing.md →
Visitor journeys → Bot score). Self-declared bots, staff, our CI and Ask Attnd never get a journey
(platform_admin/visits.py); this scores the rest, 0 (a person) to 100 (a bot), with the reasons, from what the server
already sees cheaply. Recomputed from the journey's own fields on every step (platform_admin/journeys.add, one UPDATE
it already makes), so its cost never grows with the journey. `likely_bot` = score ≥ THRESHOLD; the funnel, insights,
drop-offs and sessions count only likely humans unless asked (journey_stats `who`).

Signals and their points (WEIGHTS; a person's own evidence takes points off; the sum is kept within 0–100):

- **Crawler**: a user agent naming Google's or Bing's crawlers (CRAWLERS; the ones without "bot" in their name get
  this far) is checked by reverse DNS (the host must end in the crawler's domain) and a forward lookup back to the same
  address, in a thread after the response (DNS_TIMEOUT, results cached per process for DNS_TTL by a hash of the
  address, never stored): verified 80, failed 90, not checked yet / no answer 60.
- **Headless**: `Sec-CH-UA` or the user agent naming HeadlessChrome, PhantomJS, Puppeteer, Playwright, Selenium,
  Lighthouse: 60.
- **Probes**: a request for a path scanners try (PROBE: /wp-admin, /xmlrpc.php, .env, .git, *.php…) from the same
  visitor (its cookie, else the day's hash of address and user agent): 50.
- **Data-center network**: the address's network owner (DB-IP ASN Lite, attnd/geoip.network) is a cloud or hosting
  company (HOSTING_ASNS, else words in its name, HOSTING_WORDS), never the relays real people browse through
  (iCloud Private Relay's Akamai / Cloudflare / Fastly, Apple: NOT_HOSTING): 40.
- **Speed**: 5+ pages at under 2 s each on average: 35; 10+ under 1 s: 50.
- **No beacon**: pages carrying journey.js (home, see it work, prototype, pitch) but no section or tap ever came back.
  A real browser that runs the script reports the top section within a moment of loading; a quick bounce or JS
  turned off doesn't, so this weighs too little to decide alone: 30, 40 over 3+ such pages.
- **No fetch metadata**: a page request without `Sec-Fetch-Mode` from a user agent claiming a browser that always
  sends it (Chrome / Edge 80+, Firefox 90+, Safari 16.4+): 30.
- **Cookie not kept**: a later page came back without the `attnd_v` cookie the first one set: 20.
- **Old browser**: Chrome below 100 or Firefox below 100 (browsers update themselves; scripts copy old strings): 20.
- **HEAD requests**: 15.
- **A person's evidence**: a beacon came back −20; confirmed their email −40.

Missing `Accept-Language` or a non-`Mozilla/` user agent never get a journey at all (visits._browser). Nothing here
keeps the IP address: only the ASN and its owner's name are stored on the journey, and the flags in `signals`.
"""
import hashlib
import ipaddress
import re
import socket
import threading
import time

from django.conf import settings

THRESHOLD = 50
WEIGHTS = {
    'crawler_verified': 80, 'crawler_failed': 90, 'crawler_unchecked': 60, 'headless': 60, 'probe': 50,
    'datacenter': 40, 'fast': 35, 'very_fast': 50, 'no_beacon': 30, 'no_beacon_pages': 40, 'no_fetch_metadata': 30,
    'cookie_dropped': 20, 'old_browser': 20, 'head': 15, 'beacon': -20, 'verified_email': -40,
}
JS_STEPS = {'home', 'see_it_work', 'prototype', 'pitch'}  # pages that load home/static/home/journey.js
MAX_COUNT = 50  # probe / HEAD counts stop here (a scanner's thousand requests cost no more writes)
DNS_TIMEOUT = 2.0
DNS_TTL = 6 * 3600
DNS_CACHE_SIZE = 2000

# Cloud and hosting networks people don't browse from (ASN → name, for the reason).
HOSTING_ASNS = {
    16509: 'Amazon', 14618: 'Amazon', 8987: 'Amazon', 15169: 'Google', 396982: 'Google Cloud', 8075: 'Microsoft',
    14061: 'DigitalOcean', 16276: 'OVH', 24940: 'Hetzner', 213230: 'Hetzner', 212317: 'Hetzner', 63949: 'Linode',
    31898: 'Oracle', 45102: 'Alibaba', 37963: 'Alibaba', 132203: 'Tencent', 45090: 'Tencent', 20473: 'Vultr',
    12876: 'Scaleway', 51167: 'Contabo', 60781: 'Leaseweb', 16265: 'Leaseweb', 36351: 'IBM Cloud', 136907: 'Huawei Cloud',
    9009: 'M247', 47583: 'Hostinger', 36352: 'ColoCrossing', 60068: 'CDN77 / DataCamp', 26496: 'GoDaddy',
    54290: 'Hostwinds', 40676: 'Psychz', 8100: 'QuadraNet', 62240: 'Clouvider', 206264: 'Amarutu', 49981: 'WorldStream',
}
HOSTING_WORDS = ('amazon', 'aws', 'google cloud', 'microsoft', 'azure', 'digitalocean', 'ovh', 'hetzner', 'linode',
                 'oracle', 'alibaba', 'aliyun', 'tencent', 'vultr', 'choopa', 'scaleway', 'contabo', 'leaseweb',
                 'hosting', 'datacenter', 'data center', 'colocation', 'vps', 'dedicated server', 'servers', 'cloud')
# iCloud Private Relay egresses through Akamai, Cloudflare and Fastly: real people on iPhones and Macs.
NOT_HOSTING = {13335: 'Cloudflare', 36183: 'Akamai', 20940: 'Akamai', 54113: 'Fastly', 714: 'Apple', 6185: 'Apple'}
NOT_HOSTING_WORDS = ('cloudflare', 'akamai', 'fastly', 'apple')

PROBE = re.compile(
    r'(?:^|/)(?:wp-admin|wp-login\.php|wp-content|wp-includes|wordpress|xmlrpc\.php|phpmyadmin|pma|myadmin|cgi-bin|'
    r'\.env|\.git|\.svn|\.aws|\.ssh|\.htaccess|\.ds_store|config\.(?:php|json|yml)|vendor/phpunit|boaform|actuator|'
    r'hnap1|owa|autodiscover|server-status|debug/default)(?:/|$|\.|\?)|\.(?:php\d?|asp|aspx|jsp|cgi|bak|sql)$', re.I)
CRAWLERS = {
    'google': ('googlebot', 'google-inspectiontool', 'googleother', 'adsbot-google', 'mediapartners-google',
               'apis-google', 'feedfetcher-google', 'storebot-google', 'google-read-aloud', 'google-site-verification',
               'google-extended'),
    'bing': ('bingbot', 'bingpreview', 'adidxbot', 'msnbot'),
}
CRAWLER_DOMAINS = {'google': ('.googlebot.com', '.google.com', '.googleusercontent.com'),
                   'bing': ('.search.msn.com',)}
CRAWLER_NAMES = {'google': 'Google', 'bing': 'Bing'}
HEADLESS = ('headlesschrome', 'headless', 'phantomjs', 'puppeteer', 'playwright', 'selenium', 'webdriver',
            'chrome-lighthouse', 'lighthouse')

_dns_cache = {}  # sha256(address)[:16] → (result, expires)
_dns_lock = threading.Lock()


# ---------------------------------------------------------------------------
# What one request says (cheap: headers and the path, no lookups)
# ---------------------------------------------------------------------------

def datacenter(asn, org):
    """The network owner's name when it is a cloud or hosting company, else ''."""
    org_l = (org or '').lower()
    if asn in NOT_HOSTING or any(w in org_l for w in NOT_HOSTING_WORDS):
        return ''
    if asn in HOSTING_ASNS:
        return org or HOSTING_ASNS[asn]
    return org if org_l and any(w in org_l for w in HOSTING_WORDS) else ''


def crawler_claim(user_agent):
    """'google' / 'bing' when the user agent names one of their crawlers, else ''."""
    ua = (user_agent or '').lower()
    return next((family for family, names in CRAWLERS.items() if any(n in ua for n in names)), '')


def _major(pattern, ua):
    found = re.search(pattern, ua)
    return int(found.group(1)) if found else None


def _sends_fetch_metadata(ua):
    """The browser the user agent claims always sends Sec-Fetch-* on a navigation."""
    chrome = _major(r'Chrome/(\d+)', ua)
    if chrome is not None:
        return chrome >= 80
    firefox = _major(r'Firefox/(\d+)', ua)
    if firefox is not None:
        return firefox >= 90
    safari = re.search(r'Version/(\d+)(?:\.(\d+))?.*Safari/', ua)
    if safari and 'CriOS' not in ua and 'FxiOS' not in ua:
        return (int(safari.group(1)), int(safari.group(2) or 0)) >= (16, 4)
    return False


def page_hints(request):
    """The flags a page request (a navigation) raises: headless, no_fetch_metadata, old_browser."""
    ua = request.headers.get('User-Agent') or ''
    hints = set()
    brands = (request.headers.get('Sec-CH-UA') or '').lower()
    if any(h in ua.lower() for h in HEADLESS) or 'headless' in brands:
        hints.add('headless')
    if not request.headers.get('Sec-Fetch-Mode') and _sends_fetch_metadata(ua):
        hints.add('no_fetch_metadata')
    chrome, firefox = _major(r'Chrome/(\d+)', ua), _major(r'Firefox/(\d+)', ua)
    if (chrome is not None and chrome < 100) or (firefox is not None and firefox < 100):
        hints.add('old_browser')
    return hints


def suspect(request):
    """'head' (a HEAD request), 'probe' (a path scanners try) or '' for a request that isn't a page."""
    if request.method == 'HEAD':
        return 'head'
    return 'probe' if PROBE.search(request.path) else ''


# ---------------------------------------------------------------------------
# The score
# ---------------------------------------------------------------------------

def score(journey):
    """(score 0–100, reasons) from a Journey's own fields: [{'signal', 'points', 'why'}], largest first."""
    s = journey.signals if isinstance(getattr(journey, 'signals', None), dict) else {}
    reasons = []

    def add(signal, why, weight=None):
        reasons.append({'signal': signal, 'points': WEIGHTS[weight or signal], 'why': why})

    family = s.get('crawler')
    if family in CRAWLER_NAMES:
        name, check = CRAWLER_NAMES[family], s.get('crawler_check')
        if check == 'verified':
            add('crawler_verified', f'{name}’s crawler, verified by reverse and forward DNS')
        elif check == 'failed':
            add('crawler_failed', f'Says it is {name}’s crawler, but its address isn’t {name}’s (DNS)')
        else:
            add('crawler_unchecked', f'Says it is {name}’s crawler (DNS not checked yet)')
    if s.get('headless'):
        add('headless', 'A headless or automated browser')
    if s.get('probes'):
        paths = ', '.join(s.get('probe_paths') or [])
        add('probe', f'Asked for paths scanners try ({s["probes"]}×{": " + paths if paths else ""})')
    owner = datacenter(getattr(journey, 'asn', None), getattr(journey, 'network', ''))
    if owner:
        asn = getattr(journey, 'asn', None)
        add('datacenter', f'A data-center network: {owner}' + (f' (AS{asn})' if asn else ''))
    pages = getattr(journey, 'pages', 0) or 0
    if pages >= 5 and journey.started_at and journey.last_at:
        gap = (journey.last_at - journey.started_at).total_seconds() / (pages - 1)
        if pages >= 10 and gap < 1:
            add('very_fast', f'{pages} pages at {gap:.1f} s each')
        elif gap < 2:
            add('fast', f'{pages} pages at {gap:.1f} s each')
    beacons = getattr(journey, 'beacons', 0) or 0
    js_pages = s.get('js_pages') or 0
    if js_pages and not beacons:
        add('no_beacon', f'The page script never reported back ({js_pages} page{"s" if js_pages > 1 else ""} with it)',
            'no_beacon_pages' if js_pages >= 3 else None)
    if s.get('no_fetch_metadata'):
        add('no_fetch_metadata', 'A modern browser’s user agent without the Sec-Fetch headers browsers send')
    if s.get('cookie_dropped'):
        add('cookie_dropped', 'Came back without the cookie it was given')
    if s.get('old_browser'):
        add('old_browser', 'A years-old browser version')
    if s.get('heads'):
        add('head', f'HEAD requests ({s["heads"]}×)')
    if beacons:
        add('beacon', 'The page script reported a section or a tap')
    from platform_admin.journeys import STAGE_INDEX
    if (getattr(journey, 'reached', 0) or 0) >= STAGE_INDEX['verified']:
        add('verified_email', 'Confirmed their email')
    total = max(0, min(100, sum(r['points'] for r in reasons)))
    reasons.sort(key=lambda r: -r['points'])
    return total, reasons


def apply(journey):
    """Score `journey` in memory; returns the fields to write ({'bot_score', 'bot_reasons', 'likely_bot'})."""
    total, reasons = score(journey)
    journey.bot_score, journey.bot_reasons, journey.likely_bot = total, reasons, total >= THRESHOLD
    return {'bot_score': total, 'bot_reasons': reasons, 'likely_bot': total >= THRESHOLD}


def observe(journey, request, cookieless=False):
    """Fold a page request's flags into `journey.signals` (in memory; journeys.add writes them). Returns the crawler
    family to verify by DNS when this request is the first to claim one, else ''."""
    s = journey.signals if isinstance(journey.signals, dict) else {}
    journey.signals = s
    before = dict(s)
    for hint in page_hints(request):
        s[hint] = True
    if cookieless and journey.steps >= 1:
        s['cookie_dropped'] = True
    family = '' if s.get('crawler') else crawler_claim(request.headers.get('User-Agent'))
    if family:
        s['crawler'], s['crawler_check'] = family, 'pending'
    if s != before:
        journey.signals_changed = True
    return family


def count(journey, kind, path=''):
    """One more probe or HEAD request on `journey.signals`; False when the count is already at MAX_COUNT."""
    s = journey.signals if isinstance(journey.signals, dict) else {}
    journey.signals = s
    key = 'probes' if kind == 'probe' else 'heads'
    if (s.get(key) or 0) >= MAX_COUNT:
        return False
    s[key] = (s.get(key) or 0) + 1
    if kind == 'probe' and path:
        seen = s.setdefault('probe_paths', [])
        if len(seen) < 3 and path[:60] not in seen:
            seen.append(path[:60])
    return True


# ---------------------------------------------------------------------------
# Crawler verification by DNS (off the request path)
# ---------------------------------------------------------------------------

def _key(ip):
    return hashlib.sha256(str(ip).encode()).hexdigest()[:16]


def _resolve(ip, family):
    """'verified' / 'failed': the address's reverse name ends in the crawler's domain and resolves back to it."""
    try:
        host = socket.gethostbyaddr(ip)[0].lower().rstrip('.')
    except (socket.herror, socket.gaierror, OSError):  # Not logged: no reverse name is a failed check
        return 'failed'
    if not host.endswith(CRAWLER_DOMAINS[family]):
        return 'failed'
    try:
        found = {ipaddress.ip_address(a[4][0].split('%')[0]) for a in socket.getaddrinfo(host, None)}
    except (socket.gaierror, OSError, ValueError):  # Not logged: a name that doesn't resolve back fails the check
        return 'failed'
    return 'verified' if ipaddress.ip_address(ip) in found else 'failed'


def verify_crawler(ip, family, timeout=None):
    """'verified', 'failed' or 'unknown' (no answer within DNS_TIMEOUT); cached per process by a hash of `ip`."""
    key, now = (_key(ip), family), time.monotonic()
    with _dns_lock:
        hit = _dns_cache.get(key)
        if hit and hit[1] > now:
            return hit[0]
    box = {}

    def run():
        box['result'] = _resolve(ip, family)
    worker = threading.Thread(target=run, name='crawler-dns', daemon=True)
    worker.start()
    worker.join(DNS_TIMEOUT if timeout is None else timeout)
    result = box.get('result', 'unknown')
    if result != 'unknown':
        with _dns_lock:
            if len(_dns_cache) >= DNS_CACHE_SIZE:
                _dns_cache.clear()
            _dns_cache[key] = (result, now + DNS_TTL)
    return result


def clear_cache():
    with _dns_lock:
        _dns_cache.clear()


def _record_check(journey_id, ip, family):
    from platform_admin.models import Journey
    result = verify_crawler(ip, family)
    journey = Journey.objects.filter(pk=journey_id).first()
    if journey is None:
        return None
    signals = journey.signals if isinstance(journey.signals, dict) else {}
    signals['crawler_check'] = result
    journey.signals = signals
    Journey.objects.filter(pk=journey_id).update(signals=signals, **apply(journey))
    return result


def check_crawler_later(journey_id, ip, family):
    """Verify a crawler claim after the response, in a thread (inline in tests); never raises."""
    def run():
        try:
            _record_check(journey_id, ip, family)
        except Exception as exc:
            from diagnostics import log
            log.caught(exc, 'server', where='platform_admin.bot_score.crawler', level='warning')
    if getattr(settings, 'TESTING', False):
        return run()

    def thread():
        from django.db import connection
        try:
            run()
        finally:
            connection.close()
    threading.Thread(target=thread, name='crawler-check', daemon=True).start()
    return None


# ---------------------------------------------------------------------------
# Backfill and rescoring (the migration, manage.py rescore_journeys)
# ---------------------------------------------------------------------------

BEACON_STEPS = ('section', 'cta')


def rescore_all(Journey, JourneyStep, batch=500):
    """Recount pages, beacons and script pages from the steps and rescore every journey (models passed in, so the
    migration can use its historical ones). Returns how many were scored."""
    from platform_admin.journeys import PAGE_KINDS, PAGE_STEPS
    page_steps = set(PAGE_STEPS.values()) | PAGE_KINDS
    done = 0
    ids = list(Journey.objects.order_by('pk').values_list('pk', flat=True))
    for start in range(0, len(ids), batch):
        chunk = ids[start:start + batch]
        counts = {}
        for jid, step, detail in JourneyStep.objects.filter(journey_id__in=chunk).values_list(
                'journey_id', 'step', 'detail'):
            c = counts.setdefault(jid, [0, 0, 0])
            if step in BEACON_STEPS or (step == 'pricing' and detail == 'cost'):
                c[1] += 1
            elif step in page_steps:
                c[0] += 1
                c[2] += step in JS_STEPS
        for journey in Journey.objects.filter(pk__in=chunk):
            pages, beacons, js_pages = counts.get(journey.pk, [0, 0, 0])
            signals = journey.signals if isinstance(journey.signals, dict) else {}
            signals['js_pages'] = js_pages
            journey.pages, journey.beacons, journey.signals = pages, beacons, signals
            Journey.objects.filter(pk=journey.pk).update(pages=pages, beacons=beacons, signals=signals,
                                                         **apply(journey))
            done += 1
    return done
