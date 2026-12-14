"""Reading an event's website for the AI import (batch 7 A, owner Nov 22, 2026; event-creator round 1, Dec 4, 2026).

2VLQITGR had details on 2 of 43 schedule items: its listing pages show only names and times, each with an "Event
Details" link to a performer page the old crawl (15 pages per URL, breadth first) never reached, and three source
URLs of the same site crawled the same pages three times. This crawler:

- shares one budget across every source URL of a run (`MAX_PAGES` pages, `MAX_SECONDS` seconds) and never reads a
  page twice;
- respects robots.txt for `AttndBot` and reads the site's ``sitemap.xml`` (and ``Sitemap:`` lines in robots.txt, one
  level of sitemap index) for detail pages (artists, performers, speakers, vendors, sessions, menus…);
- visits pages in order of use (`page_priority`): the start pages, visitor pages (schedule, lineup, music, map,
  parking, FAQ, tickets, directions, info), listing pages (vendors, artists…), detail pages (from the sitemap, links
  like "Event details" / "More info", or URLs whose path names a detail kind), the rest, and last the low-value pages
  (blog, news, press, past years, forms, results); at most `PER_PREFIX` pages per path prefix (13 `?artistid=`
  variants of one page took MAIN ST's budget) and, on a city or tourism portal (a deep seed URL), only the seed's
  own section ranks above the rest;
- logs every page it asks for (`log`: URL, HTTP status, ms, bytes, used or skipped and why), for the job and
  `jobs(job_id)`;
- when the start pages give nothing, tries the site root and the https / www variants, then the other URLs it was
  given (`fallbacks`, e.g. the prospect's other links);
- follows one hop off a city, tourism or listing seed to the event's own site (`name` hint: a link whose domain or
  text matches the event's name, e.g. mayfest.org from the city's Mayfest page) and crawls that as the main site;
- keeps up to `MAX_PDFS` PDFs linked from the main site whose link or address says schedule / lineup / map / menu /
  vendors / program (≤ 10 MB, ≤ `MAX_PDF_PAGES` pages in all) and the largest 1–3 images (≥ 600 px) of schedule /
  lineup / stage / map pages, for the AI to read as documents / images;
- reads calendar feeds: iCal (``.ics`` links, The Events Calendar's ``?ical=1``) and The Events Calendar's
  ``/wp-json/tribe/events/v1/events`` on WordPress sites, as text the model reads first;
- reads the data JS sites embed (``__NEXT_DATA__``, ``__NUXT__``, ``window.__INITIAL_STATE__``) when a page's text is
  thin;
- drops boilerplate lines repeated on 3+ pages (menus, footers) and orders the text by page priority, so the 200K
  characters sent to the model are the useful ones.

Every request goes through the SSRF-guarded fetcher (attnd/fetch.py) (public hosts, ports 80/443, guarded redirects,
the honest AttndBot user agent)."""
import hashlib
import heapq
import io
import json
import logging
import re
import time
from collections import Counter
from datetime import date
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAX_PAGES = 40
MAX_SECONDS = 150
PAGE_LIMIT = 5 * 1024 * 1024
PDF_LIMIT = 10 * 1024 * 1024
IMAGE_LIMIT = 8 * 1024 * 1024
FEED_LIMIT = 2 * 1024 * 1024
MAX_PDFS = 4
MAX_PDF_PAGES = 24  # in all: a PDF page costs the model about 1.5-3K tokens (text and the page's image)
MAX_SCHEDULE_IMAGES = 3
MAX_FEEDS = 2
MIN_IMAGE_PX = 600
THIN_TEXT = 1500
SCRIPT_PAGE_CHARS = 120  # a visitor page with less text of its own than this is a script's empty shell
WIDGET_SCRIPT = re.compile(r'(elfsight|eapps-|eventon|tockify|timely|ai1ec|fullcalendar|boomte|calendarwiz|'
                           r'events-calendar|event-calendar|data-widget|widget-?id|eventscalendar|'
                           r'<iframe[^>]+(?:calendar|events|schedule))', re.I)
CLOCK_TIME = re.compile(r'\b\d{1,2}(?::\d\d)?\s*(?:a\.?m\.?|p\.?m\.?)|\b\d{1,2}:\d\d\b', re.I)
EMBEDDED_LIMIT = 40_000
PER_PREFIX = 6  # pages per path prefix (the first path segment, or the page itself with any query string)
PER_QUERY_VARIANTS = 2  # ?artistid=1, ?artistid=2…: the same page with another query string
MAX_LOG = 120

VISITOR_WORDS = ('schedule', 'lineup', 'line-up', 'agenda', 'timetable', 'map', 'parking', 'faq', 'ticket',
                 'direction', 'getting-there', 'plan-a-visit', 'plan-your-visit', 'visit', 'know-before',
                 'guide', 'info', 'hours', 'admission', 'shuttle', 'transport', 'accessib', 'music', 'entertainment',
                 'stage', 'program', 'programme', 'performance', 'venue', 'location')
LISTING_WORDS = ('vendor', 'exhibitor', 'food', 'speaker', 'artist', 'performer', 'event', 'show', 'activities',
                 'things-to-do', 'band', 'film', 'race', 'entertainer')
LOW_WORDS = {'blog', 'blogs', 'news', 'press', 'media', 'sponsor', 'sponsors', 'sponsorship', 'donate', 'donation',
             'donations', 'volunteer', 'volunteers', 'career', 'careers', 'jobs', 'employment', 'form', 'forms',
             'apply', 'application', 'applications', 'entry', 'entries', 'premium', 'premiums', 'results', 'archive',
             'archives', 'past', 'photos', 'videos', 'podcast', 'podcasts', 'store', 'shop', 'merch', 'newsletter',
             'subscribe', 'contact', 'staff', 'board', 'rfp', 'bids', 'minutes', 'council', 'salary', 'salaries',
             'recap', 'recaps', 'story', 'stories', 'article', 'articles', 'category', 'agendacenter',
             'thank', 'thanks', 'gallery', 'galleries', 'sitemap', 'search', 'reset', 'rsvp',
             'component', 'components', 'login', 'register', 'registration', 'grant', 'grants',
             # Round 3: Lone Star's honorees, winners, camps and supporters; Cowtown's training and sustainability
             'honorees', 'honoree', 'winners', 'award', 'awards', 'camp', 'camps', 'training', 'sustainability',
             'beneficiary', 'beneficiaries', 'supporters', 'donors', 'hotel', 'scroll',
             # Round 4: MAIN ST's artist pages (jury, team, going green, invitation instructions, key deadlines)
             'jury', 'jurors', 'team', 'green', 'invitation', 'instructions', 'deadlines'}
MAX_LOW_PAGES = 3  # low-value pages read at most (round 2: Denton's budget went to blogs and donation pages)
REFUSED = (401, 403)
BLOCK_AFTER = 2  # refusals from one host before the rest of its pages are left alone (it asked us not to read)
# Schedules kept on another service the crawler doesn't read (a ticketing or schedule widget): said in the job.
SCHEDULE_HOSTS = ('eventive.org', 'sched.com', 'eventbrite.', 'prekindle.com', 'etix.com', 'ticketleap.com',
                  'showclix.com', 'universe.com', 'bandsintown.com', 'axs.com', 'seetickets.', 'dice.fm',
                  'ticketmaster.', 'tixr.com', 'eventeny.com', 'whova.com', 'sessionize.com')
PDF_SKIP = re.compile(r'(applica|grant|guideline|form|forms|permit|w-?9|contract|sponsor|rfp|bid|minutes|'
                      r'agreement|waiver|registration|invoice|budget|report)', re.I)
IMAGE_GOOD = re.compile(r'(map|schedule|line-?up|program|timetable|agenda|site-?plan|layout|grid|glance|'
                        r'parking|music|band|perform|entertain)', re.I)
IMAGE_BAD = re.compile(r'(logo|wordmark|sponsor|present(ed|ing)|partner|banner|icon|badge|avatar|headshot|portrait|'
                       r'thank|donat|ticket-?button|social|facebook|instagram|award|hero|header|footer)', re.I)
OTHER_HOST_PAGES = 8  # pages for each source URL on another site (a city news page, a venue's calendar)
DETAIL_WORDS = ('artist', 'artists', 'performer', 'performers', 'speaker', 'speakers', 'vendor', 'vendors',
                'session', 'sessions', 'band', 'bands', 'exhibitor', 'exhibitors', 'menu', 'menus', 'lineup',
                'line-up', 'event', 'events', 'act', 'acts', 'program', 'talk', 'talks', 'workshop', 'workshops',
                'booth', 'booths', 'stage', 'stages', 'food-truck', 'food-trucks', 'maker', 'makers')
DETAIL_ANCHORS = re.compile(r'\b(event details?|more info|more information|details|learn more|read more|view( more)?|'
                            r'see more|bio|profile)\b', re.I)
PDF_WORDS = ('schedule', 'lineup', 'line-up', 'map', 'menu', 'vendor', 'program', 'programme', 'guide', 'agenda',
             'timetable', 'stage', 'music', 'parking')
IMAGE_PAGE_WORDS = ('schedule', 'lineup', 'line-up', 'program', 'timetable', 'agenda', 'entertainment', 'stage',
                    'music', 'bands', 'map')
SKIP_WORDS = ('login', 'signin', 'sign-in', 'cart', 'checkout', 'privacy', 'terms', 'cookie', 'account', 'wp-admin',
              'feed', 'mailto:', 'tel:', '.zip', '.mp3', '.mp4', '/tag/', '/author/', 'replytocom', '?share=',
              'wp-login', '.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.css', '.js')
# Never followed as "the event's own site" from a listing page.
NOT_EVENT_SITES = ('facebook.', 'instagram.', 'twitter.', 'x.com', 'youtube.', 'tiktok.', 'linkedin.', 'pinterest.',
                   'google.', 'apple.', 'eventbrite.', 'ticketmaster.', 'yelp.', 'tripadvisor.', 'wikipedia.',
                   'spotify.', 'flickr.', 'vimeo.', 'maps.', 'bit.ly', 'linktr.ee')
NAME_STOPWORDS = {'the', 'and', 'of', 'a', 'an', 'at', 'in', 'on', 'for', 'festival', 'fest', 'annual', 'arts', 'art',
                  'show', 'tx', 'texas', 'event', 'events', 'day', 'days', 'weekend', 'celebration', 'fair', 'market',
                  'city', 'downtown', 'county'}
EMBEDDED = (
    re.compile(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', re.S | re.I),
    re.compile(r'window\.__NUXT__\s*=\s*(.*?);?\s*</script>', re.S),
    re.compile(r'window\.__INITIAL_STATE__\s*=\s*(.*?);?\s*</script>', re.S),
)
PRI_START, PRI_VISITOR, PRI_LISTING, PRI_DETAIL, PRI_OTHER, PRI_LOW = 0, 1, 2, 3, 4, 5
YEAR = re.compile(r'(?<![0-9])(20[0-9]{2})(?![0-9])')


def default_fetch(url, limit):
    from attnd.fetch import fetch_page
    return fetch_page(url, limit)


def _host(url):
    return (urlparse(url).hostname or '').lower().removeprefix('www.')


def _clean(url):
    return urlparse(url)._replace(fragment='').geturl()


def _root(url):
    parts = urlparse(url)
    return f'{parts.scheme}://{parts.netloc}/'


def _key(url):
    """A page's identity for 'never read twice': no scheme, no www, no trailing slash, no fragment (round 2:
    /maps and /maps/, http and https, www and bare hosts were read as different pages)."""
    parts = urlparse(url)
    path = parts.path.rstrip('/') or '/'
    return f"{_host(url)}{path}{'?' + parts.query if parts.query else ''}".lower()


def file_name(url, default='file'):
    """The last non-empty segment of a URL's path ('festival-at-a-glance' for /events/festival-at-a-glance/)."""
    parts = [p for p in urlparse(url).path.split('/') if p]
    return (parts[-1] if parts else default)[:80]


CAMERA_NAME = re.compile(r'(^|[^a-z])(img|dsc|dscn|dcim|pxl|photo|flat)([_-]?\d|[^a-z]|$)', re.I)
THUMB_SUFFIX = re.compile(r'(-\d{2,4}x\d{2,4}|-scaled|-thumb(nail)?|-small|-medium|-large|@\dx)(?=\.\w+$)', re.I)


def image_stem(url):
    """The image's name without a size suffix ('map-1024x590.png' and 'map.png' are one map)."""
    return THUMB_SUFFIX.sub('', file_name(url).lower())


def image_score(src, alt='', on_schedule_page=False):
    """How likely an image is a schedule, lineup or map, from its file name and alt text (a logo, a sponsor's banner
    or a past year's photo scores below 1 and is never sent: ArtsGoggle's PNC banner beat its block map in round 2)."""
    words = f'{file_name(src)} {alt}'
    score = (2 if IMAGE_GOOD.search(words) else 0) + (1 if on_schedule_page else 0)
    if IMAGE_BAD.search(words):
        score -= 3
    if CAMERA_NAME.search(file_name(src)) and not IMAGE_GOOD.search(alt or ''):
        score -= 1  # IMG_4989.jpeg, a 2019 artwork photo: a picture, not a schedule (round 3)
    if _past_year(src) or any(int(y) < date.today().year for y in YEAR.findall(alt or '')):
        score -= 2
    return score


def _path_words(url):
    return [w for w in re.split(r'[/_.?=&]+', urlparse(url).path.lower()) if w]


def is_detail_url(url):
    """A page about one performer / vendor / session: a detail word followed by a slug (/artists/jane-doe/)."""
    parts = [p for p in urlparse(url).path.lower().split('/') if p]
    return any(p in DETAIL_WORDS and i + 1 < len(parts) for i, p in enumerate(parts))


SHORT_YEAR = re.compile(r'(?<=[a-uw-z])(\d\d)(?=[_\-. ]|$)', re.I)


UPLOAD_FOLDER = re.compile(r'/(?:wp-content/)?uploads/(?:sites/\d+/)?20\d\d/\d\d(?=/)', re.I)
NAME_DATE = re.compile(r'(?<![0-9])\d{1,2}[._-]\d{1,2}[._-](\d{2}|20\d\d)(?![0-9])')


def file_year(url, anchor=''):
    """The edition year a file's address names: a 4-digit year, a date in its name ('Schedule-9.3.26' is 2026), or a
    2-digit year glued to its name ('TLF24_Schedule' is 2024) within the last ten years; else the link's text
    ('2026 Schedule'); None without one. A WordPress upload folder ('/uploads/2025/07/') is when the file was
    uploaded, not its edition (round 4: Red Steagall's 2026 schedule skipped as 2025's), so it doesn't count."""
    path = UPLOAD_FOLDER.sub('', unquote(urlparse(url).path))
    this = date.today().year
    years = [int(y) for y in YEAR.findall(path)]
    if not years:
        name = path.rsplit('/', 1)[-1]
        years = [int(y) if len(y) == 4 else 2000 + int(y) for y in NAME_DATE.findall(name)]
        years = [y for y in years if this - 10 <= y <= this + 1]
    if not years:
        years = [2000 + int(y) for y in SHORT_YEAR.findall(path.rsplit('/', 1)[-1])
                 if this - 10 <= 2000 + int(y) <= this + 1]
    if not years and anchor:
        years = [int(y) for y in YEAR.findall(anchor)]
    return max(years) if years else None


def _past_year(url, this_year=None):
    """A path naming only years before this one (/2023-maps/, /featured-artists-2022/): a past edition's page."""
    years = [int(y) for y in YEAR.findall(urlparse(url).path)]
    return bool(years) and max(years) < (this_year or date.today().year)


def page_priority(url, anchor=''):
    """The visiting order of a link (None = never): visitor pages first, low-value pages (blog, news, press, past
    years, forms, results) last."""
    lower = url.lower()
    if any(w in lower for w in SKIP_WORDS):
        return None
    path = urlparse(lower).path + ('?' + urlparse(lower).query if urlparse(lower).query else '')
    words = f'{path} {anchor.lower()}'
    if _past_year(url) or LOW_WORDS & set(re.split(r'[^a-z0-9]+', urlparse(lower).path)) or \
            re.search(r'/page/\d+', path):
        return PRI_LOW
    if any(w in words for w in VISITOR_WORDS):
        return PRI_VISITOR
    if is_detail_url(url):
        return PRI_DETAIL
    return PRI_LISTING if any(w in words for w in LISTING_WORDS) else PRI_OTHER


def page_text(html):
    """Visible text with one line per block (so boilerplate lines can be dropped), JSON-LD kept, and the data a JS
    site embeds when its visible text is thin."""
    soup = BeautifulSoup(html, 'html.parser')
    jsonld = [t.get_text() for t in soup.find_all('script', type='application/ld+json')]
    for tag in soup(['script', 'style', 'noscript', 'meta', 'head', 'svg', 'template']):
        tag.decompose()
    lines = [' '.join(line.split()) for line in soup.get_text(separator='\n').splitlines()]
    text = '\n'.join(line for line in lines if line)
    if len(text) < THIN_TEXT:
        embedded = embedded_data(html)
        if embedded:
            text += '\n\n[Data embedded in the page]\n' + embedded
    if jsonld:
        text += '\n\n[JSON-LD structured data]\n' + '\n'.join(jsonld)
    return text


# API-036: page text drops every href, so a performer's Instagram icon or a sponsor's logo link never reached the
# extraction (owner, Dec 14, 2026: "collect links for the different locations, artists, the event planner").
SHARE_LINK = re.compile(r'/(sharer|share|intent|dialog/share|shareArticle|pin/create)\b|[?&](u|url|text)=http', re.I)
MAX_PAGE_LINKS = 60


def page_links(html, base_url, seen=None):
    """'[Links on this page]' lines (label, the heading above, URL) for links to other sites: places', performers',
    organizers' and sponsors' own sites and profiles. Share buttons, mailto / tel and links to the page's own site
    are left out; `seen` (a set, changed in place) skips links an earlier page already listed (a footer's)."""
    soup = BeautifulSoup(html, 'html.parser')
    own = _host(base_url)
    lines = []
    for a in soup.find_all('a', href=True):
        url = _clean(urljoin(base_url, a['href'].strip()))
        if not url.lower().startswith(('https://', 'http://')) or _host(url) == own or SHARE_LINK.search(url):
            continue
        if seen is not None:
            if url in seen:
                continue
            seen.add(url)
        img = a.find('img')
        label = ' '.join((a.get_text(' ') or '').split()) or a.get('aria-label') or a.get('title') or \
            (img.get('alt') if img else '') or ''
        head = a.find_previous(['h1', 'h2', 'h3', 'h4', 'h5', 'strong', 'b'])
        heading = ' '.join(head.get_text(' ').split())[:80] if head else ''
        where = f' (under “{heading}”)' if heading and heading.lower() != label.lower() else ''
        lines.append(f'- {label[:80] or "link"}{where}: {url}')
        if len(lines) == MAX_PAGE_LINKS:
            break
    return ('\n\n[Links on this page]\n' + '\n'.join(lines)) if lines else ''


def embedded_data(html):
    for pattern in EMBEDDED:
        match = pattern.search(html)
        if match:
            raw = match.group(1).strip()
            try:
                raw = json.dumps(json.loads(raw), ensure_ascii=False, separators=(',', ':'))
            except ValueError:  # Not logged: not JSON: the block is kept as text
                pass
            return raw[:EMBEDDED_LIMIT]
    return ''


def _links(html, base_url):
    """(url, anchor text) of every http(s) link, and the page's image sources."""
    soup = BeautifulSoup(html, 'html.parser')
    links = []
    for a in soup.find_all('a', href=True):
        href = a['href'].strip()
        if href.lower().startswith('webcal://'):
            href = 'https://' + href[len('webcal://'):]
        url = _clean(urljoin(base_url, href))
        if urlparse(url).scheme in ('http', 'https'):
            links.append((url, ' '.join(a.get_text(' ').split())[:120]))
    images = []  # (url, alt text, the enclosing link's text)
    for img in soup.find_all('img'):
        src = img.get('src') or img.get('data-src') or ''
        if src and not src.startswith('data:'):
            parent = img.find_parent('a')
            images.append((_clean(urljoin(base_url, src)), ' '.join((img.get('alt') or '').split())[:160],
                           ' '.join(parent.get_text(' ').split())[:120] if parent else ''))
    for a in soup.find_all('a', href=True):  # a linked image file (a schedule grid behind "View the map")
        href = _clean(urljoin(base_url, a['href'].strip()))
        if urlparse(href).path.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
            images.append((href, '', ' '.join(a.get_text(' ').split())[:120]))
    return links, images


def looks_html(body, ctype):
    if 'html' in ctype:
        return True
    head = body[:2048].lstrip().lower()
    return ctype in ('', 'text/plain', 'application/octet-stream') and (head.startswith(b'<!doctype html')
                                                                        or b'<html' in head)


# --- The event's own site ------------------------------------------------------------------------------------------

def _compact(text):
    return re.sub(r'[^a-z0-9]', '', (text or '').lower())


def name_keys(name, city=''):
    """What an event's own domain may be made of: the name without spaces ("mayfest"), its distinctive words (not the
    city's: fortworthtexas.gov isn't Fort Worth Food + Wine's site), and its initials ("fwfwf")."""
    words = [w for w in re.findall(r'[a-z0-9]+', (name or '').lower().replace('+', ' '))]
    words = [w for w in words if not YEAR.fullmatch(w)]
    keys = {_compact(' '.join(words))}
    city_words = set(re.findall(r'[a-z0-9]+', (city or '').lower()))
    distinctive = [w for w in words if w not in NAME_STOPWORDS and w not in city_words and len(w) >= 5]
    keys.update(distinctive)
    initials = ''.join(w[0] for w in words if w not in ('the', 'of', 'and', 'a', 'an'))
    if len(initials) >= 3:
        keys.add(initials)
    return {k for k in keys if len(k) >= 4 or (len(k) >= 3 and k == initials)}


def matches_name(host, name, city=''):
    """The host looks like the event's own site (its name, a distinctive word of it, or its initials)."""
    label = _compact(host.split(':')[0].rsplit('.', 1)[0])
    return bool(name) and any(k and k in label for k in name_keys(name, city))


def mentions(text, name, city=''):
    """The page's text names the event (its whole name, or a distinctive word of it)."""
    if not name:
        return True
    words = _compact(text or '')
    keys = [k for k in name_keys(name, city) if len(k) >= 5]
    return any(k in words for k in keys) if keys else True


NAME_DROP = {'the', 'annual', 'a', 'an'}
GENERIC_TAIL = {'festival', 'fest', 'fair', 'show', 'celebration', 'event', 'events', 'weekend', 'season'}
NEAR_CHARS = 600  # how close to the event's name the edition's year or date must be


def _name_variants(name, city=''):
    """The event's name as word lists a page about it would use: the whole name, without the city in front ("Gallery
    Night" for "Fort Worth Gallery Night"), cut before "of" / "at" ("Harvest Moon Festival" for "Harvest Moon
    Festival of the Arts"), and without a generic last word when two others remain. Each variant has two words or
    more, or one distinctive word of 6+ letters (Mayfest, ArtsGoggle): a single common word ("gallery") is not the
    event's name."""
    words = [w for w in re.findall(r'[a-z0-9]+', (name or '').lower().replace('+', ' and ').replace('&', ' and '))
             if not YEAR.fullmatch(w) and w not in NAME_DROP and not re.fullmatch(r'\d+(st|nd|rd|th)', w)]
    city_words = re.findall(r'[a-z0-9]+', (city or '').lower())
    variants = [words]
    if city_words and words[:len(city_words)] == city_words:
        variants.append(words[len(city_words):])
    for v in variants:  # grows while it is read: a cut name can lose its generic last word too
        for stop in ('of', 'at', 'in', 'on'):
            if stop in v[1:] and v[:v.index(stop, 1)] not in variants:
                variants.append(v[:v.index(stop, 1)])
        if len(v) >= 3 and v[-1] in GENERIC_TAIL and v[:-1] not in variants:
            variants.append(v[:-1])
    out = []
    for v in variants:
        v = [w for w in v if w != 'and']
        if (len(v) >= 2 or (len(v) == 1 and len(v[0]) >= 6 and v[0] not in NAME_STOPWORDS)) and v not in out:
            out.append(v)
    return out


def _name_pattern(words):
    """The words in order with at most a few non-letters (spaces, "&", "+", "and") between them; a last word may be
    plural or not (wine trail / wine trails)."""
    last = re.escape(words[-1].rstrip('s')) + 's?'
    parts = [re.escape(w) for w in words[:-1]] + [last]
    return re.compile(r'(?<![a-z0-9])' + r'(?:[^a-z0-9]{1,3}(?:and[^a-z0-9]{1,3})?)'.join(parts) + r'(?![a-z0-9])')


def page_subject(html):
    """The page's <title> and first H1, joined: what the page says it is about."""
    found = []
    for tag in ('title', 'h1'):
        m = re.search(rf'(?is)<{tag}\b[^>]*>(.*?)</{tag}>', html or '')
        if m:
            found.append(' '.join(re.sub(r'(?s)<[^>]+>', ' ', m.group(1)).split()))
    return ' | '.join(dict.fromkeys(f for f in found if f))[:300]


def about_event(subject, name, city=''):
    """The event is the page's subject: its name (`_name_variants`) is in the page's title or H1 (event-creator round
    4: Fort Works Art's exhibition page and the Lake Granbury Art Association's home page mention Gallery Night and
    Harvest Moon with a date, but are about a gallery's show and a club)."""
    if not name:
        return True
    from html import unescape
    lower = ' '.join(unescape(subject or '').lower().split())
    return any(_name_pattern(words).search(lower) for words in _name_variants(name, city))


def names_edition(text, name, city='', years=(), days=()):
    """The page is about this event and its edition (event-creator round 3: Google Places' listed websites for
    "Fort Worth Gallery Night" gave one gallery's exhibition, for Harvest Moon another club's December sale, for the
    spring wine trail a winery's HalloWine Trail): it names the event (`_name_variants`, not just one word of it) and,
    near that name, the edition (`edition_marks`: its dates, else its year). Returns '' when it does, else why not."""
    if not name:
        return ''
    lower = ' '.join((text or '').lower().split())
    spots = []
    for words in _name_variants(name, city):
        spots += [m.start() for m in _name_pattern(words).finditer(lower)]
    if not spots:
        return f"doesn't name {name}"
    marks = edition_marks(years, days)
    if not marks:
        return ''
    for at in spots:
        window = lower[max(0, at - NEAR_CHARS):at + NEAR_CHARS]
        if any(re.search(r'(?<![0-9a-z])' + re.escape(m) + r'(?![0-9])', window) for m in marks):
            return ''
    return f"names {name} but not this edition's year or dates"


def edition_marks(years=(), days=()):
    """What names the edition near the event's name: with the next edition's days, a date within 3 days of them or of
    the same days a year (52 weeks) earlier ("April 10", "Apr 11", "4/10", "April 2027"); without days, one of
    `years`. A winery's "HalloWine Trail, October 31, 2026" isn't the spring trail of April 10."""
    from datetime import timedelta
    days = sorted(d for d in days or () if d)
    if not days:
        return [str(y) for y in years if y]
    marks = [f'{days[0].year}']  # the next edition's own year ("Harvest Moon 2027")
    for back in (0, 364):
        first, last = days[0] - timedelta(days=back + 3), days[-1] - timedelta(days=back - 3)
        d = first
        while d <= last:
            month = MONTH_NAMES[d.month - 1]
            marks += [f'{month} {d.day}', f'{month[:3]} {d.day}', f'{month[:3]}. {d.day}', f'{d.month}/{d.day}']
            d += timedelta(days=1)
        marks += [f'{MONTH_NAMES[days[0].month - 1]} {(days[0] - timedelta(days=back)).year}']
    return list(dict.fromkeys(marks))


MONTH_NAMES = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
               'november', 'december']


def _own_site_link(links, page_host, name, city=''):
    """The link (off the page's host) to the event's own site, or None: its domain matches the event's name, or its
    text is the event's name."""
    best, best_score = None, 0
    target = _compact(re.sub(r'\b(20[0-9]{2})\b', '', name or ''))
    for url, anchor in links:
        host = _host(url)
        if not host or host == page_host or any(w in host for w in NOT_EVENT_SITES):
            continue
        if url.lower().split('?')[0].endswith(('.pdf', '.ics', '.jpg', '.png')):
            continue
        score = 0
        if matches_name(host, name, city):
            score += 2
        text = _compact(anchor)
        if target and len(target) >= 6 and (target in text or (text and len(text) >= 6 and text in target)):
            score += 1
        if score > best_score:
            best, best_score = url, score
    return best if best_score >= 2 else None


# --- Feeds -----------------------------------------------------------------------------------------------------

def _ics_unfold(text):
    return re.sub(r'\r?\n[ \t]', '', text)


def ics_text(raw, limit=EMBEDDED_LIMIT):
    """An iCal feed as short lines the model reads like a schedule: one line per VEVENT (title, start, end, place,
    a little of the description)."""
    text = _ics_unfold(raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else raw)
    rows = []
    for block in re.findall(r'BEGIN:VEVENT(.*?)END:VEVENT', text, re.S):
        fields = {}
        for line in block.strip().splitlines():
            if ':' not in line:
                continue
            key, value = line.split(':', 1)
            name, _, params = key.partition(';')
            value = value.replace('\\n', ' ').replace('\\,', ',').replace('\\;', ';').strip()
            fields.setdefault(name.upper(), (params, value))
        title = fields.get('SUMMARY', ('', ''))[1]
        if not title:
            continue

        def when(key):
            params, value = fields.get(key, ('', ''))
            m = re.match(r'(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?', value)
            if not m:
                return ''
            y, mo, d, hh, mm = m.groups()
            zone = re.search(r'TZID=([^;:]+)', params)
            out = f'{y}-{mo}-{d}' + (f' {hh}:{mm}' if hh else ' (all day)')
            return out + (' UTC' if value.endswith('Z') else '') + (f' ({zone.group(1)})' if zone else '')
        parts = [title, f'start {when("DTSTART")}']
        if 'DTEND' in fields:
            parts.append(f'end {when("DTEND")}')
        if fields.get('LOCATION', ('', ''))[1]:
            parts.append(f'at {fields["LOCATION"][1]}')
        desc = fields.get('DESCRIPTION', ('', ''))[1]
        if desc:
            parts.append(desc[:300])
        rows.append(' · '.join(parts))
    return '\n'.join(rows)[:limit]


def tribe_text(data, limit=EMBEDDED_LIMIT):
    """The Events Calendar's REST answer as compact JSON (title, dates, all-day, venue with its address, cost)."""
    events = (json.loads(data) if isinstance(data, (bytes, str)) else data).get('events') or []
    keep = []
    for e in events:
        if not isinstance(e, dict):
            continue
        row = {k: e.get(k) for k in ('title', 'start_date', 'end_date', 'all_day', 'description', 'url', 'cost',
                                     'categories') if e.get(k) not in (None, '', [], False)}
        venue = e.get('venue')
        if isinstance(venue, dict) and venue:
            row['venue'] = {k: venue.get(k) for k in ('venue', 'address', 'city', 'state', 'zip') if venue.get(k)}
        if isinstance(row.get('description'), str):
            row['description'] = BeautifulSoup(row['description'], 'html.parser').get_text(' ')[:400]
        if isinstance(row.get('categories'), list):
            row['categories'] = [c.get('name') for c in row['categories'] if isinstance(c, dict) and c.get('name')]
        keep.append(row)
    return json.dumps(keep, ensure_ascii=False)[:limit] if keep else ''


def _sitemap_urls(host_root, fetch, deadline, robots_text=None):
    """Same-site detail pages listed in sitemap.xml / robots.txt's sitemaps (one level of index)."""
    found, sitemaps = [], [urljoin(host_root, '/sitemap.xml')]
    if robots_text:
        sitemaps += re.findall(r'(?im)^\s*sitemap:\s*(\S+)', robots_text)
    seen, queue = set(), list(dict.fromkeys(sitemaps))[:3]
    while queue and len(seen) < 6 and time.monotonic() < deadline:
        url = queue.pop(0)
        if url in seen or _host(url) != _host(host_root):
            continue
        seen.add(url)
        try:
            body = fetch(url, 4 * 1024 * 1024)[0]
        except Exception:  # Not logged: a missing or unreachable sitemap is common; the crawl goes on
            continue
        locs = re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', body.decode('utf-8', 'replace'))
        for loc in locs:
            if loc.endswith('.xml') or 'sitemap' in loc.rsplit('/', 1)[-1]:
                if len(queue) < 4:
                    queue.append(loc)
            elif _host(loc) == _host(host_root) and is_detail_url(loc):
                found.append(_clean(loc))
    return list(dict.fromkeys(found))


def _dedupe_boilerplate(pages):
    """Lines (short ones) seen on 3+ pages stay only on the first page that has them."""
    counts = Counter()
    for _, _, text in pages:
        counts.update({line for line in text.split('\n') if len(line) < 200})
    common = {line for line, n in counts.items() if n >= 3}
    seen, out = set(), []
    for pri, url, text in pages:
        keep = []
        for line in text.split('\n'):
            if line in common:
                if line in seen:
                    continue
                seen.add(line)
            keep.append(line)
        out.append((pri, url, '\n'.join(keep)))
    return out


def _image_size(data):
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:  # Not logged: an image Pillow can't read counts as size 0
        return (0, 0)


def pdf_pages(data):
    """About how many pages a PDF has (its /Type /Page objects), at least 1."""
    return max(1, len(re.findall(rb'/Type\s*/Page(?![s\w])', data)))


def _prefix(url):
    parts = [p for p in urlparse(url).path.lower().split('/') if p]
    return parts[0] if parts else ''


class Crawl:
    """One run over every source URL. `pages` = [(priority, url, text)], `attachments` = PDFs and schedule images
    for the model, `colors` (optional Counter) = the pages' colours (API-023), `log` = every request with its outcome,
    `followed` = the event's own site found from a listing page (or '')."""

    def __init__(self, fetch=None, max_pages=MAX_PAGES, max_seconds=MAX_SECONDS, on_page=None, colors=None,
                 name='', city='', fallbacks=None, follow=True, edition_year=None):
        self.fetch = fetch or default_fetch
        self.edition_year = edition_year  # the next edition's year: files older than the one before it are old
        self.follow = follow  # False: another site's page (an alternate) never sends the crawl to a third site
        self.max_pages, self.on_page, self.colors = max_pages, on_page, colors
        self.name, self.city = name or '', city or ''
        self.fallbacks = [u for u in (fallbacks or []) if isinstance(u, str) and u.startswith(('http://', 'https://'))]
        self.deadline = time.monotonic() + max_seconds
        self.visited, self.pages, self.attachments = set(), [], []
        self.pdfs, self.images, self.feeds, self.wordpress = [], [], [], set()
        self._vet = set()  # site roots tried as a fallback: used only when they name the event
        self._queue, self._order = [], 0
        self.budget, self.used, self.primary = {}, {}, ''
        self.log, self.followed, self.tried_fallbacks = [], '', False
        self.refusals, self.blocked, self.widgets = Counter(), set(), {}
        self.subjects = {}  # url → its <title> and H1 (what the page is about: an alternate's test, round 4)
        self._image_bodies, self._anchors, self._old_seen = {}, {}, set()
        self._keys, self._hashes, self._low, self._prefetched = set(), set(), 0, []
        self._listed = set()  # API-036: off-site links already listed under an earlier page
        self._robots, self._prefixes, self._variants, self._sections = {}, Counter(), Counter(), {}

    # -- logging every request ------------------------------------------------------------------------------------

    def _note(self, url, status, ms, size, used, why='', **extra):
        """One row of the fetch log. `note=True` marks a row that isn't a request (a site followed, a schedule host
        not read): it counts as neither read nor failed."""
        if len(self.log) < MAX_LOG:
            self.log.append({'url': url[:300], 'status': status, 'ms': ms, 'bytes': size, 'used': used,
                             **({'why': why[:160]} if why else {}), **extra})

    def _get(self, url, limit, kind='page'):
        """(body, ctype, final) or None; every outcome is in `log`."""
        started = time.monotonic()
        try:
            got = self.fetch(url, limit)
        except Exception as exc:
            ms = round((time.monotonic() - started) * 1000)
            status = getattr(exc, 'status', None)
            logger.info('Crawl: %s (%s)', url, exc)
            if status in REFUSED:
                host = _host(url)
                self.refusals[host] += 1
                if self.refusals[host] >= BLOCK_AFTER and host not in self.blocked:
                    self.blocked.add(host)
                    logger.info('Crawl: %s refuses AttndBot (HTTP %s): its other pages are left alone', host, status)
            self._note(url, status, ms, 0, False, (f'{kind}: ' if kind != 'page' else '')
                       + (f'HTTP {status}' if status else str(exc).replace(url, '').strip(' :')[:140] or 'failed'))
            return None
        body, ctype, final = got[0], got[1], got[2]
        status = got[3] if len(got) > 3 else 200
        self._last = (round((time.monotonic() - started) * 1000), status, len(body or b''))
        return body, ctype, final

    # -- robots.txt -----------------------------------------------------------------------------------------------

    def _robots_for(self, url):
        root = _root(url)
        if root not in self._robots:
            parser, text = None, ''
            try:
                body = self.fetch(urljoin(root, '/robots.txt'), 256 * 1024)
                text = body[0].decode('utf-8', 'replace')
                if 'html' not in (body[1] or ''):
                    parser = RobotFileParser()
                    parser.parse(text.splitlines())
            except Exception:  # Not logged: no robots.txt (or unreachable) means no rules; the page fetch says more
                text = ''
            self._robots[root] = (parser, text)
        return self._robots[root]

    def allowed(self, url):
        from attnd.fetch import BOT_NAME
        parser, _ = self._robots_for(url)
        return parser is None or parser.can_fetch(BOT_NAME, url)

    # -- the queue --------------------------------------------------------------------------------------------------

    def _push(self, url, depth, priority=None, anchor=''):
        url = _clean(url)
        if url in self.visited or _key(url) in self._keys or _host(url) in self.blocked:
            return
        pri = page_priority(url, anchor) if priority is None else priority
        if pri is None:
            return
        if anchor:
            self._anchors.setdefault(url, anchor)
        section = self._sections.get(_host(url))
        if section and pri > PRI_START and not urlparse(url).path.lower().startswith(section) \
                and not any(w in url.lower() for w in VISITOR_WORDS[:9]):
            pri = PRI_LOW  # a city / tourism portal: pages outside the event's own section come last
        self._order += 1
        heapq.heappush(self._queue, (pri, self._order, url, depth))

    def _set_budgets(self, hosts):
        others = min(OTHER_HOST_PAGES, self.max_pages // max(len(hosts), 1))
        for h in hosts:
            self.budget[h] = others if h != self.primary else self.max_pages - others * (len(hosts) - 1)

    def _capped(self, url, pri):
        """Too many pages of one path prefix, or one page with many query strings (?artistid=…)."""
        if pri == PRI_START:
            return False
        parts = urlparse(url)
        if parts.query:
            key = (_host(url), parts.path)
            if self._variants[key] >= PER_QUERY_VARIANTS:
                return True
        prefix = (_host(url), _prefix(url))
        return bool(prefix[1]) and self._prefixes[prefix] >= PER_PREFIX and pri >= PRI_LISTING

    def _count(self, url):
        parts = urlparse(url)
        if parts.query:
            self._variants[(_host(url), parts.path)] += 1
        self._prefixes[(_host(url), _prefix(url))] += 1

    def run(self, urls, crawl=True, max_depth=2):
        # The organizer's own site (the first URL) gets most of the pages; each other site at most OTHER_HOST_PAGES,
        # so a big city or venue site can't starve the event's own lineup pages (2VLQITGR: arlingtontx.gov).
        hosts = list(dict.fromkeys(_host(u) for u in urls))
        self.primary = hosts[0] if hosts else ''
        self._set_budgets(hosts)
        for url in urls:
            parts = [p for p in urlparse(url).path.split('/') if p]
            if crawl and len(parts) >= 2 and not matches_name(_host(url), self.name, self.city):
                # A deep seed on a portal (/departments/public-events/events/mayfest): its own section first.
                own = self.name and any(k in _compact(parts[-1]) for k in name_keys(self.name, self.city))
                self._sections.setdefault(_host(url), '/' + '/'.join(parts if own else parts[:-1]).lower())
            self._push(url, 0, PRI_START)
        if crawl:
            for root in dict.fromkeys(_root(u) for u in urls):
                _, robots_text = self._robots_for(root)
                for detail in self._sitemap_details(_sitemap_urls(root, self.fetch, self.deadline, robots_text)):
                    self._push(detail, max_depth, PRI_DETAIL)
        budget = self.max_pages if crawl else len(urls)
        self._loop(budget, crawl, max_depth)
        if not self.pages and crawl:
            self._fall_back(urls, budget, max_depth)
        if crawl:
            self._extras()
        return self

    def _fall_back(self, urls, budget, max_depth):
        """Nothing read from the start pages: the site roots and their https / www variants, then the other URLs
        we were given (the prospect's other links)."""
        self.tried_fallbacks = True
        tries = []
        for url in urls:
            parts = urlparse(url)
            bare = (parts.hostname or '').removeprefix('www.')
            hosts = [bare, f'www.{bare}']
            tries += [f'https://{h}/' for h in hosts]  # the site root first
            tries += [f'{scheme}://{h}{parts.path}' for scheme in ('https', 'http') for h in hosts
                      if parts.path not in ('', '/')]
            tries.append(f'http://{bare}/')
        tries += self.fallbacks
        # A host that refused us (401 / 403) asked not to be read: its variants aren't tried either.
        tries = [t for t in dict.fromkeys(t for t in tries if t) if _clean(t) not in self.visited
                 and _host(t) not in self.blocked]
        for host in dict.fromkeys(_host(t) for t in tries):
            self.budget.setdefault(host, OTHER_HOST_PAGES)
        self._vet = {_clean(t) for t in tries[:12] if urlparse(t).path in ('', '/') and t not in self.fallbacks}
        for t in tries[:12]:
            self._push(t, 0, PRI_START)
        self._loop(budget + len(tries[:12]), True, max_depth)

    def _loop(self, budget, crawl, max_depth):
        while self._queue and len(self.visited) < budget and time.monotonic() < self.deadline:
            pri, _, url, depth = heapq.heappop(self._queue)
            host = _host(url)
            if url in self.visited or _key(url) in self._keys:
                continue
            if host in self.blocked:
                continue  # it refused AttndBot: respect that for the rest of the run
            if crawl and pri == PRI_LOW and self._low >= MAX_LOW_PAGES:
                continue
            if crawl and pri != PRI_START and self.used.get(host, 0) >= self.budget.get(host, 0):
                continue
            if crawl and self._capped(url, pri):
                continue
            if not self.allowed(url):
                self.visited.add(url)
                self._note(url, None, 0, 0, False, 'robots.txt asks bots not to read it')
                continue
            self.visited.add(url)
            self.used[host] = self.used.get(host, 0) + 1
            self._low += pri == PRI_LOW
            self._count(url)
            got = self._get(url, PAGE_LIMIT)
            if got is None:
                if url == self.followed and _root(url) != url and _host(url) not in self.blocked:
                    self._push(_root(url), 0, PRI_START)  # Mayfest: a dead guide page; the site's home has the facts
                continue
            body, ctype, final = got
            ms, status, size = self._last
            if 'pdf' in (ctype or '') or body[:5] == b'%PDF-':
                # A page URL that serves a PDF (Denton's /events/festival-at-a-glance/): read as a document.
                self._prefetched.append((url, body, (ms, status, size)))
                continue
            if not looks_html(body, ctype):
                if (ctype or '').startswith('image/') and host == self.primary:
                    # Mayfest's map is a JPEG behind a page link (/mayfestmap2025/): read as an image, not skipped.
                    self._image_bodies[url] = (body, ctype, final)
                    self.images.append((max(image_score(url, self._anchors.get(url, '')), 1), url))
                    self._note(url, status, ms, size, False, 'an image behind a page link: considered as an image',
                               note=True)
                    continue
                self._note(url, status, ms, size, False, f'not a web page ({ctype or "no type"})')
                continue
            html = body.decode('utf-8', 'replace')
            if self.colors is not None:
                from attnd.colors import html_colors
                html_colors(html, self.colors)
            text = page_text(html)
            self.subjects[url] = page_subject(html)
            self._find_widgets(html, url)
            self._find_script_page(html, url, pri)
            digest = hash(text)
            if text and digest in self._hashes:
                self._note(url, status, ms, size, False, 'the same text as a page already read')
                continue
            if url in self._vet and not mentions(text, self.name, self.city):
                # West Main's organizer's home page advertises another festival: not this event's page.
                self._note(url, status, ms, size, False, "site root: doesn't mention the event")
                continue
            if text:
                self._hashes.add(digest)
                self._keys.add(_key(url))
                self._keys.add(_key(final))
                text += page_links(html, final, self._listed)  # API-036: who the page links to
                self.pages.append((pri, url, text))
                self._note(url, status, ms, size, True)
                if self.on_page:
                    self.on_page(url)
            else:
                self._note(url, status, ms, size, False, 'no text (a script-only page?)')
            if 'wp-content' in html or 'tribe-events' in html:
                self.wordpress.add(_root(final))
            if not crawl:
                continue
            links, images = _links(html, final)
            page_host = _host(final)
            if pri == PRI_START and self.follow and not self.followed and self.name and \
                    not matches_name(page_host, self.name, self.city):
                own = _own_site_link(links, page_host, self.name, self.city)
                if own:
                    self._follow(own, host)
            for link, anchor in links:
                lower = link.lower()
                path = lower.split('?')[0]
                if path.endswith('.ics') or 'ical=1' in lower:
                    if host == self.primary:
                        self.feeds.append(link)
                    continue
                if path.endswith('.pdf'):
                    if host == self.primary and any(w in lower or w in anchor.lower() for w in PDF_WORDS) \
                            and not PDF_SKIP.search(f'{file_name(link)} {anchor}'):
                        if self._old_file(link, anchor):
                            if link in self._old_seen:
                                continue
                            self._old_seen.add(link)
                            self._note(link, None, 0, 0, False,
                                       f'pdf: the {file_year(link, anchor)} edition\'s, too old', note=True)
                        else:
                            self.pdfs.append(link)
                            self._anchors.setdefault(link, anchor)
                    continue
                if _host(link) != page_host:
                    continue  # other sites only as start pages (and the one hop to the event's own site)
                if depth < max_depth:
                    detail = bool(DETAIL_ANCHORS.search(anchor)) or is_detail_url(link)
                    base = page_priority(link, anchor)
                    # A low-value page stays low behind a "Learn more" link (round 4: MAIN ST read ~9 of them).
                    self._push(link, depth + 1, PRI_DETAIL if detail and base is not None and PRI_LISTING < base < PRI_LOW
                               else None, anchor)
            if host == self.primary and pri <= PRI_LISTING:
                schedule_page = any(w in url.lower() for w in IMAGE_PAGE_WORDS)
                for src, alt, around in images:
                    score = image_score(src, f'{alt} {around}', schedule_page)
                    if score >= 1 and len(self.images) < 16:
                        self.images.append((score, src))

    def _follow(self, url, from_host):
        """The seed is a city / tourism / listing page that links to the event's own site: crawl that as the main
        site (half the budget moves to it)."""
        host = _host(url)
        self.followed = url
        left = max(self.budget.get(from_host, 0) - self.used.get(from_host, 0), 0)
        keep = min(4, left)  # a few more pages of the seed's site (its own section ranks first)
        self.budget[host] = self.budget.get(host, 0) + max(left - keep, OTHER_HOST_PAGES)
        self.budget[from_host] = self.used.get(from_host, 0) + keep
        self.primary = host
        self._note(url, None, 0, 0, False, f'followed from {from_host}: the event\'s own site', note=True)
        self._push(url, 0, PRI_START)
        _, robots_text = self._robots_for(url)
        for detail in self._sitemap_details(_sitemap_urls(_root(url), self.fetch, self.deadline, robots_text)):
            self._push(detail, 2, PRI_DETAIL)

    def _sitemap_details(self, urls):
        """The sitemap's detail pages worth reading: on a city or venue site /event/ and /events/ pages are other
        events, so only those whose slug names this event are kept, first (Grapevine's sitemap sent the crawl to
        other festivals)."""
        keys = [k for k in name_keys(self.name, self.city) if len(k) >= 4] if self.name else []
        named, rest = [], []
        for url in urls:
            parts = [p for p in urlparse(url).path.lower().split('/') if p]
            slug = _compact(' '.join(parts[1:]))
            event_page = bool(parts) and any(p in ('event', 'events') for p in parts[:-1])
            if keys and any(k in slug for k in keys):
                named.append(url)
            elif not event_page or not keys:
                rest.append(url)
        return (named + rest)[:self.max_pages]

    def followed_read(self):
        """A page of the followed site came back (the job says it read the event's own site only then)."""
        host = _host(self.followed) if self.followed else ''
        return bool(host) and any(r['used'] and _host(r['url']) == host for r in self.log)

    def _find_widgets(self, html, url):
        """Schedule and ticketing services the page embeds or links (Eventive, Sched, Eventbrite…): not read, but
        said in the job, so a thin schedule has a reason."""
        lower = html.lower()
        for host in SCHEDULE_HOSTS:
            if host in lower and host not in self.widgets:
                found = re.search(r'https?://[^\s"\'<>]*' + re.escape(host) + r'[^\s"\'<>]*', html, re.I)
                self.widgets[host] = found.group(0)[:300] if found else url
                self._note(self.widgets[host], None, 0, 0, False,
                           f'a schedule or tickets on {host.strip(".")}: not read (another service)', note=True)

    def _old_file(self, url, anchor=''):
        """A file named for an edition before the last one (Mayfest's and Thin Line's 2024 schedules under a 2027
        event, Cowtown's 2024 weather advisory; round 3), by its address or, without a year there, its link's text."""
        year = file_year(url, anchor)
        newest = (self.edition_year or date.today().year) - 1
        return bool(year) and year < newest

    def _find_script_page(self, html, url, pri):
        """A visitor page whose content a script loads (MAIN ST's /entertainers/, Stock Show's /events): its own
        text, without links, menus and footers, is next to nothing. Named in `not_read` (round 3)."""
        if pri not in (PRI_VISITOR, PRI_LISTING, PRI_OTHER) or '<script' not in html.lower():
            return
        body = re.sub(r'(?is)<(script|style|nav|header|footer|a|noscript|template|svg)\b.*?</\1>', ' ', html)
        own = ' '.join(re.sub(r'(?s)<[^>]+>', ' ', body).split())
        # Round 4: a schedule widget on a page that has other text of its own (MAIN ST's /entertainers/, Stock Show's
        # /events): a calendar or events script, and not one clock time on the page.
        widget = pri in (PRI_VISITOR, PRI_LISTING) and WIDGET_SCRIPT.search(html) and not CLOCK_TIME.search(own)
        if len(own) < SCRIPT_PAGE_CHARS or widget:
            key = 'a script on ' + (urlparse(url).path or '/')
            if key not in self.widgets:
                self.widgets[key] = url
                self._note(url, None, 0, 0, False, 'its content is loaded by a script: not read', note=True)

    def _extras(self):
        pages_left = MAX_PDF_PAGES
        pdfs = [(url, None) for url in dict.fromkeys(self.pdfs) if _key(url) not in self._keys]
        for url, body, last in self._prefetched:  # page URLs that served a PDF, already fetched
            if self._old_file(url, self._anchors.get(url, '')):
                # Mayfest round 4: the 2024 stage schedule behind /2024-mayfest-oasis-riverbank-art-schedule/.
                self._note(url, last[1], last[0], last[2], False,
                           f'pdf: the {file_year(url, self._anchors.get(url, ""))} edition\'s, too old')
                continue
            pdfs.insert(0, (url, (body, last)))
        newest = max((y for y in (file_year(u, self._anchors.get(u, '')) for u, _ in pdfs) if y), default=None)
        for url, fetched in list(pdfs):
            year = file_year(url, self._anchors.get(url, ''))
            if newest and year and year < newest:
                # Thin Line: the 2025 guide over the page cap, and the 2024 grid read instead (round 3).
                pdfs.remove((url, fetched))
                self._note(url, None, 0, 0, False, f'pdf: the {year} edition\'s file; a {newest} one is linked')
        for url, fetched in pdfs[:MAX_PDFS + 2]:
            if time.monotonic() > self.deadline or pages_left <= 0 or \
                    sum(1 for a in self.attachments if a['mime'] == 'application/pdf') >= MAX_PDFS:
                break
            if fetched is not None:
                data, (ms, status, size) = fetched
            else:
                if not self.allowed(url) or _host(url) in self.blocked:
                    self._note(url, None, 0, 0, False, 'pdf: robots.txt asks bots not to read it')
                    continue
                got = self._get(url, PDF_LIMIT, 'pdf')
                if got is None:
                    continue
                data = got[0]
                ms, status, size = self._last
            if data[:5] != b'%PDF-':
                self._note(url, status, ms, size, False, 'pdf: not a PDF')
                continue
            n = pdf_pages(data)
            if n > pages_left:
                self._note(url, status, ms, size, False, f'pdf: {n} pages, over the {MAX_PDF_PAGES}-page cap')
                continue
            pages_left -= n
            self._keys.add(_key(url))
            self.attachments.append({'name': file_name(url, 'schedule.pdf'), 'mime': 'application/pdf', 'data': data,
                                     'pages': n})
            self._note(url, status, ms, size, True, f'pdf: {n} page{"s" if n != 1 else ""}', pages=n)
        best = {}
        for score, url in self.images:
            best[url] = max(score, best.get(url, score))
        sized = []
        for url, score in sorted(best.items(), key=lambda kv: -kv[1])[:10]:
            if time.monotonic() > self.deadline:
                break
            got = self._image_bodies.get(url) or self._get(url, IMAGE_LIMIT, 'image')
            if got is None:
                continue
            data, ctype, _ = got
            if ctype not in ('image/png', 'image/jpeg', 'image/webp', 'image/gif'):
                continue
            w, h = _image_size(data)
            if max(w, h) >= MIN_IMAGE_PX:
                sized.append((score, w * h, url, ctype, data, self._last, f'{w}x{h}'))
        # One image once: the same bytes, or the same name in another size (Day of the Dead's map and its thumbnail;
        # ArtsGoggle's lineup sent twice), keep the largest (round 3).
        seen_bytes, seen_stems = set(), set()
        picked = []
        for row in sorted(sized, key=lambda s: (-s[0], -s[1])):
            digest, stem = hashlib.sha1(row[4]).hexdigest(), image_stem(row[2])
            if digest in seen_bytes or stem in seen_stems:
                ms, status, size = row[5]
                self._note(row[2], status, ms, size, False, 'image: the same image as one already picked')
                continue
            seen_bytes.add(digest)
            seen_stems.add(stem)
            picked.append(row)
        for score, _, url, ctype, data, (ms, status, size), px in picked[:MAX_SCHEDULE_IMAGES]:
            self.attachments.append({'name': file_name(url, 'image'), 'mime': ctype, 'data': data})
            self._note(url, status, ms, size, True, 'image: a schedule / lineup / map image', px=px)
        self._read_feeds()

    def _read_feeds(self):
        """iCal links found on the pages, then The Events Calendar (REST, else its iCal) on WordPress sites."""
        feeds = list(dict.fromkeys(self.feeds))
        for root in self.wordpress:
            feeds.append(urljoin(root, '/wp-json/tribe/events/v1/events?per_page=50'))
        read = 0
        for url in dict.fromkeys(feeds):
            if read >= MAX_FEEDS + len(self.wordpress) or time.monotonic() > self.deadline:
                break
            if not self.allowed(url):
                continue
            tribe = '/wp-json/tribe/' in url
            got = self._get(url, FEED_LIMIT, 'feed')
            if got is None:
                if tribe:  # no REST API: The Events Calendar's iCal export of the list view
                    fallback = urljoin(url, '/events/?ical=1')
                    got = self._get(fallback, FEED_LIMIT, 'feed')
                    url, tribe = (fallback, False) if got else (url, tribe)
                if got is None:
                    continue
            data = got[0]
            ms, status, size = self._last
            try:
                text = tribe_text(data) if tribe else ics_text(data)
            except (ValueError, AttributeError) as exc:  # Not logged: noted in the fetch log (most sites have none)
                self._note(url, status, ms, size, False, f'feed: unreadable ({exc.__class__.__name__})')
                continue
            if not text:
                self._note(url, status, ms, size, False, 'feed: no events')
                continue
            read += 1
            label = '[The Events Calendar data]' if tribe else '[Calendar feed (iCal)]'
            self.pages.append((PRI_VISITOR, url.split('?per_page')[0], f'{label}\n{text}'))
            self._note(url, status, ms, size, True, 'feed: ' + ('The Events Calendar' if tribe else 'iCal'))

    def text(self):
        """The pages as one text, boilerplate dropped, most useful pages first (the 200K cut drops the low ones)."""
        pages = sorted(_dedupe_boilerplate(self.pages), key=lambda p: p[0])
        return '\n\n---\n\n'.join(f'## Source: {url}\n\n{text}' for _, url, text in pages if text.strip())

    def summary(self):
        """Counts for the job's step: pages read, refused (by status), skipped."""
        used = sum(1 for r in self.log if r['used'])
        statuses = Counter(r['status'] for r in self.log if not r['used'] and (r['status'] or 0) >= 400)
        skipped = sum(1 for r in self.log if not r['used'] and r['status'] and r['status'] < 400)
        errors = sum(1 for r in self.log if not r['used'] and not r['status'] and 'robots' not in r.get('why', '')
                     and not r.get('note'))
        robots = sum(1 for r in self.log if 'robots' in r.get('why', ''))
        return {'used': used, 'refused': dict(statuses), 'skipped': skipped, 'errors': errors, 'robots': robots,
                **({'blocked': sorted(self.blocked)} if self.blocked else {}),
                **({'not_read': sorted(h.strip('.') for h in self.widgets)} if self.widgets else {})}
