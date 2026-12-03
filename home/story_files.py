"""The "See it work" story files (``home/story/<track>.toml``): parsing and validation.

Pure (no database, no Django settings): the capture scripts in ``scripts/story/`` and the apps' CI read the same
files. The format is in ``docs/web/see-it-work-story.md``. ``load_tracks()`` returns the tracks in page order;
``StoryError`` names the file and the step of the first problem.
"""
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

STORY_DIR = Path(__file__).resolve().parent / 'story'
PLATFORMS = ('ios', 'android', 'web')
APP_PLATFORMS = ('ios', 'android')
# The story states both apps' screenshot modes know (docs/web/see-it-work-story.md → App story states).
APP_SCREENS = ('launch', 'home', 'map', 'location', 'live', 'walk', 'urgent', 'wrap', 'heart', 'ask', 'clip')
# The captures scripts/story/console_capture.cjs makes.
CONSOLE_PAGES = ('poster', 'paste', 'import', 'review', 'chat', 'publish', 'phones')
CAPTION_MAX = 90
SECONDS_RANGE = (2.0, 8.0)
_ID = re.compile(r'^[a-z0-9][a-z0-9-]{0,39}$')
_CLOCK = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')
_ELEMENT = re.compile(r'^[A-Za-z0-9_.-]{1,64}$')


class StoryError(ValueError):
    pass


@dataclass(frozen=True)
class Highlight:
    element: str | None = None
    box: tuple[float, float, float, float] | None = None  # x, y, w, h in percent of the image


@dataclass(frozen=True)
class Step:
    id: str
    caption: str
    platforms: tuple[str, ...]
    seconds: float
    time: str | None = None
    app: dict = field(default_factory=dict)       # screen, location, lock
    console: dict = field(default_factory=dict)   # page
    highlight: Highlight | None = None


@dataclass(frozen=True)
class Track:
    id: str
    title: str
    summary: str
    event: str
    order: int
    steps: tuple[Step, ...]
    opens: str | None = None

    def step(self, step_id):
        return next((s for s in self.steps if s.id == step_id), None)


def _fail(where, message):
    raise StoryError(f'{where}: {message}')


def _clock(where, value, name):
    if not isinstance(value, str) or not _CLOCK.match(value):
        _fail(where, f'{name} must be "HH:MM" (24 h), not {value!r}')
    return value


def _highlight(where, raw):
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {'element', 'box'}:
        _fail(where, 'highlight takes element and/or box')
    element = raw.get('element')
    if element is not None and (not isinstance(element, str) or not _ELEMENT.match(element)):
        _fail(where, f'highlight element {element!r} must be letters, digits, ".", "_" or "-"')
    box = raw.get('box')
    if box is not None:
        if (not isinstance(box, list) or len(box) != 4
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in box)):
            _fail(where, 'highlight box must be [x, y, w, h] in percent')
        x, y, w, h = (float(v) for v in box)
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 100.0001 or y + h > 100.0001:
            _fail(where, f'highlight box {box} must lie inside the image (0-100 %)')
        box = (x, y, w, h)
    if element is None and box is None:
        return None
    return Highlight(element=element, box=box)


def parse_step(where, raw, *, timed):
    if not isinstance(raw, dict):
        _fail(where, 'a step must be a table')
    known = {'id', 'caption', 'platforms', 'seconds', 'time', 'app', 'console', 'highlight'}
    if unknown := set(raw) - known:
        _fail(where, f'unknown keys {sorted(unknown)}')
    step_id = raw.get('id')
    if not isinstance(step_id, str) or not _ID.match(step_id):
        _fail(where, f'id {step_id!r} must be lower case letters, digits and "-"')
    where = f'{where} ({step_id})'
    caption = raw.get('caption')
    if not isinstance(caption, str) or not caption.strip():
        _fail(where, 'caption is required')
    caption = ' '.join(caption.split())
    if len(caption) > CAPTION_MAX:
        _fail(where, f'caption is {len(caption)} characters (at most {CAPTION_MAX})')
    platforms = raw.get('platforms')
    if not isinstance(platforms, list) or not platforms or any(p not in PLATFORMS for p in platforms):
        _fail(where, f'platforms must be a non-empty list of {", ".join(PLATFORMS)}')
    if len(set(platforms)) != len(platforms):
        _fail(where, 'platforms repeats a platform')
    seconds = raw.get('seconds', 4.0)
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not (
            SECONDS_RANGE[0] <= seconds <= SECONDS_RANGE[1]):
        _fail(where, f'seconds must be {SECONDS_RANGE[0]:g}-{SECONDS_RANGE[1]:g}')
    time = raw.get('time')
    if timed and time is None:
        _fail(where, 'time is required on a track with a story clock (opens)')
    if time is not None:
        _clock(where, time, 'time')
    app = raw.get('app') or {}
    console = raw.get('console') or {}
    wants_app = any(p in APP_PLATFORMS for p in platforms)
    if wants_app:
        if not isinstance(app, dict) or app.get('screen') not in APP_SCREENS:
            _fail(where, f'app.screen must be one of {", ".join(APP_SCREENS)}')
        if unknown := set(app) - {'screen', 'location', 'lock'}:
            _fail(where, f'unknown app keys {sorted(unknown)}')
        if 'location' in app and (not isinstance(app['location'], str) or not app['location'].strip()):
            _fail(where, 'app.location must be a place name')
        if 'lock' in app and not isinstance(app['lock'], bool):
            _fail(where, 'app.lock must be true or false')
    elif app:
        _fail(where, 'app is only for ios / android steps')
    if 'web' in platforms:
        if not isinstance(console, dict) or console.get('page') not in CONSOLE_PAGES:
            _fail(where, f'console.page must be one of {", ".join(CONSOLE_PAGES)}')
        if unknown := set(console) - {'page'}:
            _fail(where, f'unknown console keys {sorted(unknown)}')
    elif console:
        _fail(where, 'console is only for web steps')
    return Step(id=step_id, caption=caption, platforms=tuple(platforms), seconds=float(seconds), time=time,
                app=dict(app), console=dict(console), highlight=_highlight(where, raw.get('highlight')))


def parse_track(text, name='story'):
    """One story file's text → Track. ``name`` (the file name) is used in errors and must match ``track``."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise StoryError(f'{name}: not valid TOML ({exc})') from exc
    known = {'track', 'title', 'summary', 'event', 'opens', 'order', 'steps'}
    if unknown := set(raw) - known:
        _fail(name, f'unknown keys {sorted(unknown)}')
    track_id = raw.get('track')
    if not isinstance(track_id, str) or not _ID.match(track_id):
        _fail(name, f'track {track_id!r} must be lower case letters, digits and "-"')
    for key in ('title', 'summary'):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            _fail(name, f'{key} is required')
    event = raw.get('event', 'DEMO')
    if not isinstance(event, str) or not re.match(r'^[A-Z0-9]{3,16}$', event):
        _fail(name, f'event {event!r} must be an event code')
    opens = raw.get('opens')
    if opens is not None:
        _clock(name, opens, 'opens')
    order = raw.get('order', 100)
    if isinstance(order, bool) or not isinstance(order, int):
        _fail(name, 'order must be a whole number')
    steps_raw = raw.get('steps')
    if not isinstance(steps_raw, list) or not steps_raw:
        _fail(name, 'a track needs at least one [[steps]]')
    steps = tuple(parse_step(f'{name} step {n}', s, timed=opens is not None) for n, s in enumerate(steps_raw, 1))
    ids = [s.id for s in steps]
    if dupes := sorted({i for i in ids if ids.count(i) > 1}):
        _fail(name, f'step ids repeat: {", ".join(dupes)}')
    times = [s.time for s in steps if s.time]
    if times != sorted(times):
        _fail(name, 'step times must not go back (the time-lapse runs forward)')
    return Track(id=track_id, title=raw['title'].strip(), summary=raw['summary'].strip(), event=event,
                 order=order, steps=steps, opens=opens)


def load_tracks(directory=STORY_DIR):
    """Every ``*.toml`` in ``directory`` → tracks in page order (``order``, then id). The file name is the track id."""
    tracks = []
    for path in sorted(Path(directory).glob('*.toml')):
        track = parse_track(path.read_text(encoding='utf-8'), path.name)
        if track.id != path.stem:
            _fail(path.name, f'track is {track.id!r}, the file must be named {track.id}.toml')
        tracks.append(track)
    if not tracks:
        raise StoryError(f'no story files in {directory}')
    return sorted(tracks, key=lambda t: (t.order, t.id))


def app_plan(tracks, platform):
    """What one app's capture script captures, in order: (track, step, app) for the steps on ``platform``.

    ``scripts/story/app_plan.py`` prints this as lines for the shell scripts (no TOML parser in bash 3.2)."""
    if platform not in APP_PLATFORMS:
        raise StoryError(f'{platform} is not an app platform')
    return [(t, s, s.app) for t in tracks for s in t.steps if platform in s.platforms]
