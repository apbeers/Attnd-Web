"""See it work (/see-it-work/, Dec 2, 2026): what the page reads from the story manifest, the embed widget and
"Watch us build yours".

**The story manifest** is the capture pipeline's `story.json` (schema 1, docs/web/see-it-work-story.md →
The manifest): `home.story_manifest.current()`, the current published `StorySet`. Until a set is published the page
reads the placeholder `home/static/home/story/story.json`, in the same schema, whose images are the home page's two
app screenshots (relative paths under `home/static/home/`). `load()` turns either into the page's two tracks:

- `attendee` → **Going** (`going`), `organizer` → **Running** (`running`); other tracks are ignored.
- per step: `caption`, `time` (the time-lapse's clock; the time-lapse = the attendee steps with a time),
  `platforms.ios` / `.android` (`image`, `image_2x`, `width`, `height`, `highlight` {x, y, w, h} in % of the image)
  → the phone, `platforms.web` → the console; the highlight box becomes the ring's centre and radius;
  `image_dark` / `image_dark_2x` (when the set has dark captures) → a `<picture>` source under
  prefers-color-scheme: dark;
- `videos.attendee` (mp4 / webm / poster) replaces the time-lapse's frames with the clip when present.

Keys the page adds on top (readers ignore unknown keys, so the placeholder may carry them and a capture set may add
them later): `title` and `text` (else the caption is the title), `screen` (the HTML mock drawn when a step has no
image for a platform), `tap` (a tap ripple at the highlight), `connect` (the console's Save → phone line; default
for the `phones` step). Everything is read leniently: a bad step is skipped, a bad image falls back to its mock.
"""

import json
import logging
import posixpath
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.urls import reverse


def enabled():
    """Is See it work on (`SEE_IT_WORK`, off by default: dev.attnd.app only for now)? Off, its pages and endpoints
    answer 404, the home page has no link to it and it is out of the sitemap; the embed widget and pitch pages stay."""
    return bool(getattr(settings, 'SEE_IT_WORK', False))

logger = logging.getLogger(__name__)

PLACEHOLDER = 'home/story/story.json'  # a static file: home/static/home/story/story.json
BASE = 'home/story/'
PLATFORMS = ('ios', 'android')
TRACKS = {'attendee': 'going', 'organizer': 'running'}
# The mock screen for a step id when the step doesn't name one (the capture pipeline's ids).
MOCKS = {'lock-screen': 'lock', 'live': 'lock', 'import': 'import', 'phones': 'changed'}
DAY_SECONDS = 20


def _url(value):
    """An image / video address: our own manifest's https URLs as they are; a relative path → its static file."""
    if not isinstance(value, str) or not value:
        return ''
    if value.startswith('https://') or (value.startswith('http://') and '://localhost' in value):
        return value
    if ':' in value or value.startswith('/'):
        return value if value.startswith('/media/') and ':' not in value else ''
    rel = posixpath.normpath(posixpath.join(BASE, value))
    if not rel.startswith('home/') or not finders.find(rel):
        return ''
    return static(rel)


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):  # Not logged: a bad number in the manifest uses the default
        return default


def _text(value, limit=400):
    return str(value).strip()[:limit] if isinstance(value, (str, int, float)) else ''


def _shot(raw, default_size):
    """A platform's image → {src, src2x, w, h, highlight}, or None."""
    if not isinstance(raw, dict):
        return None
    src = _url(raw.get('image')) or _url(raw.get('original'))
    if not src:
        return None
    w, h = int(_number(raw.get('width'), 0)) or default_size[0], int(_number(raw.get('height'), 0)) or default_size[1]
    dark = _url(raw.get('image_dark')) or _url(raw.get('original_dark'))
    return {'src': src, 'src2x': _url(raw.get('image_2x')), 'w': w, 'h': h, 'highlight': raw.get('highlight'),
            'dark': dark, 'dark2x': _url(raw.get('image_dark_2x')) if dark else ''}


def _focus(shot, on):
    """The highlight box (% of the image) as the ring: its centre and a radius in % of the image's width."""
    box = shot.get('highlight') if shot else None
    if not isinstance(box, dict):
        return None
    x, y = _number(box.get('x'), -1), _number(box.get('y'), -1)
    w, h = _number(box.get('w')), _number(box.get('h'))
    if not (0 <= x <= 100 and 0 <= y <= 100) or w <= 0 or h <= 0:
        return None
    r = max(w, h * shot['h'] / max(shot['w'], 1)) / 2 * 1.08
    return {'on': on, 'x': round(min(100, x + w / 2), 2), 'y': round(min(100, y + h / 2), 2), 'r': round(min(r, 48), 2)}


def _step(raw, track, number):
    if not isinstance(raw, dict):
        return None
    sid = ''.join(ch for ch in _text(raw.get('id'), 40).lower() if ch.isalnum() or ch in '-_')
    platforms = raw.get('platforms') if isinstance(raw.get('platforms'), dict) else {}
    shots = {p: s for p in PLATFORMS if (s := _shot(platforms.get(p), (1206, 2622)))}
    if len(shots) == 1:  # one phone only: show it in both frames rather than a mock
        shots = {p: next(iter(shots.values())) for p in PLATFORMS}
    console = _shot(platforms.get('web'), (1440, 900))
    caption = _text(raw.get('caption'), 200)
    title = _text(raw.get('title'), 120) or caption
    if not sid or not title:
        return None
    focus = (_focus(console, 'console') if console else None) or _focus(next(iter(shots.values()), None), 'phone')
    if focus is None and isinstance(raw.get('focus'), dict):  # the placeholder's hand-set ring (no image to measure)
        f = raw['focus']
        focus = {'on': 'console' if f.get('on') == 'console' else 'phone', 'x': _number(f.get('x'), 50),
                 'y': _number(f.get('y'), 50), 'r': _number(f.get('r'), 14)}
    return {'id': sid, 'track': track, 'number': number, 'title': title,
            'text': _text(raw.get('text')) or (caption if caption != title else ''),
            'screen': _text(raw.get('screen'), 40) or MOCKS.get(sid, sid), 'clock': _text(raw.get('time'), 8),
            'label': caption or title, 'shots': shots, 'console': console, 'focus': focus,
            'tap': bool(raw.get('tap')), 'connect': bool(raw.get('connect', sid == 'phones'))}


def _video(raw):
    if not isinstance(raw, dict):
        return None
    video = {k: _url(raw.get(k)) for k in ('mp4', 'webm', 'poster')}
    if not (video['mp4'] or video['webm']):
        return None
    video.update(w=int(_number(raw.get('width'), 1080)), h=int(_number(raw.get('height'), 1920)))
    return video


def parse(data):
    """The manifest as the page uses it ({source, tracks: {going, running}}); never raises."""
    data = data if isinstance(data, dict) else {}
    out = {'set': _text(data.get('set'), 64), 'source': 'placeholder' if data.get('placeholder') else 'capture',
           'tracks': {key: {'title': '', 'intro': '', 'steps': [], 'timelapse': [], 'video': None, 'frame_ms': 4000}
                      for key in TRACKS.values()}}
    tracks = data.get('tracks') if isinstance(data.get('tracks'), list) else []
    videos = data.get('videos') if isinstance(data.get('videos'), dict) else {}
    for raw in tracks:
        if not isinstance(raw, dict) or raw.get('id') not in TRACKS:
            continue
        key = TRACKS[raw['id']]
        steps = [s for s in (_step(r, key, i + 1) for i, r in enumerate(raw.get('steps') or [])) if s] \
            if isinstance(raw.get('steps'), list) else []
        for i, s in enumerate(steps):
            s['number'] = i + 1
        frames = [s for s in steps if s['clock']] if key == 'going' else []
        out['tracks'][key] = {'title': _text(raw.get('title'), 120), 'intro': _text(raw.get('summary')), 'steps': steps,
                              'timelapse': frames, 'video': _video(videos.get(raw['id'])),
                              'frame_ms': int(DAY_SECONDS * 1000 / len(frames)) if frames else 4000}
    return out


@lru_cache(maxsize=4)
def _placeholder(path, mtime):
    try:
        return parse(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        logger.warning('The See it work placeholder manifest %s could not be read', path, exc_info=True)
        return parse({})


def load():
    """The published capture set's manifest, else the placeholder (cached until the file changes)."""
    from home import story_manifest
    try:
        published = story_manifest.current()
    except Exception:
        logger.warning('Could not read the current See it work story set', exc_info=True)
        published = None
    if published:
        page = parse(published)
        if page['tracks']['going']['steps'] or page['tracks']['running']['steps']:
            return page
    path = finders.find(PLACEHOLDER)
    if not path:
        return parse({})
    return _placeholder(path, Path(path).stat().st_mtime)


# ---------------------------------------------------------------------------
# The embed widget (/embed/<code>/)
# ---------------------------------------------------------------------------

def embeddable(event):
    """Organizers' own sites may embed only events people are meant to find: published, listed, not a test copy."""
    return bool(event is not None and event.status == event.STATUS_PUBLISHED and event.public
                and not event.testing_only and not event.showcase and not getattr(event, 'dates_unknown', False))


def embed_event(code):
    from events.models import Event
    event = Event.objects.filter(event_code__iexact=(code or '')[:16]).first()
    return event if embeddable(event) else None


def embed_snippet(event, site_url):
    """The copy-paste snippet (the console's Sharing kit shows it)."""
    url = f'{site_url.rstrip("/")}{reverse("home:embed", args=[event.event_code])}'
    return (f'<iframe src="{url}" title="{event.name} in the Attnd app" width="360" height="620" '
            f'style="border:0;max-width:100%" loading="lazy"></iframe>')


def why_not_embeddable(event):
    if event.status != event.STATUS_PUBLISHED:
        return 'Publish the event first.'
    if event.testing_only or event.showcase:
        return 'Test events can’t be embedded.'
    if not event.public:
        return 'It shows once the event is live and listed.'
    if getattr(event, 'dates_unknown', False):
        return 'Set the event’s dates first.'
    return ''


# ---------------------------------------------------------------------------
# "Watch us build yours": the visitor's own AI import as the story
# ---------------------------------------------------------------------------

def build_job(user, job_id):
    """The signed-in visitor's own AI import (never anyone else's)."""
    from scrape.models import IngestJob
    if not getattr(user, 'is_authenticated', False):
        return None
    return IngestJob.objects.filter(pk=job_id, created_by=user, kind=IngestJob.KIND_CREATE).select_related('event').first()


def build_status(job):
    """The import's steps and what it found so far, for the page's poll."""
    from attnd.links import open_in_app_links
    from events.models import Location, Notification, ScheduledItem
    from scrape import jobs
    job = jobs.check(job)
    steps = [{'text': s.get('text', ''), 'state': s.get('state', '')} for s in (job.steps or [])
             if isinstance(s, dict)][-8:]
    data = {'status': job.status, 'steps': steps, 'error': job.error or '', 'done': job.status == job.DONE,
            'failed': job.status == job.FAILED, 'found': None, 'event': None}
    event = job.event
    if event is not None:
        places = Location.objects.filter(event=event, hidden=False)
        data['found'] = {
            'places': places.count(), 'pins': places.exclude(latitude__isnull=True).count(),
            'sets': ScheduledItem.objects.filter(event=event, hidden=False).count(),
            'updates': Notification.objects.filter(event=event, sent=True).count(),
            'names': list(places.order_by('sort_order', 'pk').values_list('name', flat=True)[:4])}
        if data['done'] and event.status != event.STATUS_DRAFT:
            data['event'] = {'name': event.name, 'code': event.event_code,
                             'qr': reverse('join:join_qr', args=[event.event_code]),
                             'open': open_in_app_links(event),
                             'console': reverse('console:event', args=[event.pk])}
    return data
