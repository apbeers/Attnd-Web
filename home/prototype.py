"""The clickable prototype (/see-it-work/try/ and every pitch page, owner Dec 3, 2026): the app in a phone frame in
the browser, made of the real screenshots of the latest screens capture that ships with the deploy
(docs/system/platform-graph.md → Screens: `platform-graph.json`'s `screens` export and `platform-screens/<app>/*.webp`).

`data()` turns the export into what the page draws, per app (`ios`, `android`; the console capture is left out):

- **screens**: the captured pages in `platform_admin/screens.json` order, each with its image URL (served by
  `home:try_image`), size, whether it is a tab and its **taps**: the element boxes (percent of the image) that go
  somewhere. An element's target is its `navigates` page from the graph; an element with none whose name after the dot
  is a captured page (`home.map` → `map`, `home.my_schedule` → `my-schedule`) goes there (`via: 'name'`); a `tabs`
  box is split evenly between the tab pages. Boxes that go nowhere aren't drawn.
- **targets** that weren't captured (a navigation target only, e.g. `item`) get a plain screen with their title.
- **tabs**: the tab pages that were captured (the tab row under the phone).
- **start**: Home when captured, else the first tab, else the first screen (Launch is in the screen list: scan →
  Home).

Light screenshots only (the capture has no dark ones). No capture shipped (a local checkout, a deploy without a
graph) → `available` is False and the pages say so with a link to /see-it-work/. Never raises.

The files are read as the documented data contract they are (the same paths and settings as the Platform pages:
`PLATFORM_GRAPH_FILE`, `PLATFORM_SCREENS_DIR`, the plan `platform_admin/screens.json`), not through
`platform_admin`'s code, which sits above `home` in the layering graph. Only the `screens` part of the graph file is
kept in memory, re-read when the file changes.
"""

import json
import re
import threading
from pathlib import Path

from django.conf import settings
from django.urls import reverse

APPS = ('ios', 'android')
APP_LABELS = {'ios': 'iPhone', 'android': 'Android'}
SCREEN_ID = re.compile(r'^[a-z][a-z0-9-]{0,59}$')  # platform_admin.graph_screens.SCREEN_ID
GRAPH_FILE = 'platform-graph.json'
SCREENS_DIR = 'platform-screens'
PLAN = Path(settings.BASE_DIR) / 'platform_admin' / 'screens.json'

_lock = threading.Lock()
_cache = {'key': None, 'screens': {}}


def graph_file():
    return Path(getattr(settings, 'PLATFORM_GRAPH_FILE', '') or Path(settings.BASE_DIR) / GRAPH_FILE)


def screens_dir():
    return Path(getattr(settings, 'PLATFORM_SCREENS_DIR', '') or Path(settings.BASE_DIR) / SCREENS_DIR)


def _export():
    """The graph file's `screens` export ({} when none is shipped), cached until the file changes."""
    file = graph_file()
    try:
        stat = file.stat()
    except OSError:  # Not logged: no capture shipped (a local checkout); the pages say so
        return {}
    key = (str(file), stat.st_mtime_ns, stat.st_size)
    with _lock:
        if _cache['key'] != key:
            with file.open(encoding='utf-8') as fh:
                screens = json.load(fh).get('screens')
            _cache.update(key=key, screens=screens if isinstance(screens, dict) else {})
        return _cache['screens']


def _plan():
    try:
        return json.loads(PLAN.read_text(encoding='utf-8'))
    except (OSError, ValueError):  # Not logged: the plan ships with the code; without it there is no prototype
        return {'pages': []}


def _num(value):
    try:
        return max(0.0, min(100.0, float(value)))
    except (TypeError, ValueError):  # Not logged: a bad box is skipped
        return None


def _box(raw):
    box = {k: _num(raw.get(k)) for k in ('x', 'y', 'w', 'h')}
    if any(v is None for v in box.values()) or box['w'] <= 0 or box['h'] <= 0:
        return None
    return {k: round(v, 2) for k, v in box.items()}


def _image_file(app, screen_id):
    if not SCREEN_ID.match(screen_id or ''):
        return None
    file = screens_dir() / app / f'{screen_id}.webp'
    return file if file.is_file() else None


def _app(app, export, plan):
    """One app's screens, tabs, extra targets and start (or None when nothing of it was captured)."""
    pages = {p['id']: p for p in plan.get('pages', []) if isinstance(p, dict) and p.get('id')}
    order = {pid: i for i, pid in enumerate(pages)}
    raw = [s for s in (export or {}).get('screens', []) if isinstance(s, dict)]
    shots = {}
    for s in raw:
        sid = str(s.get('id') or '')
        if sid in shots or _image_file(app, sid) is None:
            continue
        shots[sid] = s
    if not shots:
        return None
    tabs = [pid for pid, p in pages.items() if p.get('tab') and pid in shots]
    screens, missing = [], {}
    for sid in sorted(shots, key=lambda i: (order.get(i, 999), i)):
        s = shots[sid]
        taps = []
        for el in s.get('elements') or []:
            if not isinstance(el, dict):
                continue
            box = _box(el)
            if box is None:
                continue
            eid = str(el.get('id') or '')
            target, via = (str(el.get('target') or ''), 'graph')
            if not target:
                guess = eid.split('.', 1)[1].replace('_', '-') if '.' in eid else ''
                target, via = (guess, 'name') if guess in shots and guess != sid else ('', '')
            if not target and eid == 'tabs' and tabs:  # the tab bar: one slice per tab page
                width = box['w'] / len(tabs)
                for i, tab in enumerate(tabs):
                    taps.append({'id': f'tabs.{tab}', **box, 'x': round(box['x'] + i * width, 2),
                                 'w': round(width, 2), 'target': tab, 'via': 'tabs',
                                 'label': pages.get(tab, {}).get('title') or tab})
                continue
            if not target or target == sid or target not in pages:
                continue
            if target not in shots:
                missing[target] = pages[target].get('title') or target
            taps.append({'id': eid, **box, 'target': target, 'via': via,
                         'label': pages[target].get('title') or target})
        width, height = int(s.get('width') or 640), int(s.get('height') or 1391)
        screens.append({'id': sid, 'title': s.get('title') or pages.get(sid, {}).get('title') or sid,
                        'image': reverse('home:try_image', args=[app, sid]), 'width': width, 'height': height,
                        'tab': sid in tabs, 'taps': taps})
    start = 'home' if 'home' in shots else (tabs[0] if tabs else screens[0]['id'])
    source = (export or {}).get('source') or {}
    return {'id': app, 'label': APP_LABELS[app], 'screens': screens, 'start': start,
            'tabs': [{'id': t, 'title': _tab_title(pages[t])} for t in tabs],
            'targets': [{'id': k, 'title': v} for k, v in sorted(missing.items())],
            'captured': str(source.get('captured') or '')[:10], 'sha': str(source.get('sha') or '')[:7]}


def _tab_title(page):
    title = page.get('title') or page['id']
    return title.split(' (')[0]


def data():
    """{'available', 'apps': [app, …], 'by_app': {id: app}, 'captured'}. Never raises."""
    try:
        export = _export()
        plan = _plan()
        apps = [a for a in (_app(app, export.get(app), plan) for app in APPS) if a]
    except Exception as exc:
        from diagnostics import log
        log.caught(exc, 'server', where='home.prototype.data', level='warning')
        apps = []
    return {'available': bool(apps), 'apps': apps, 'by_app': {a['id']: a for a in apps},
            'captured': max((a['captured'] for a in apps), default='')}


def image_file(app, screen_id):
    """The WebP file of a captured app screen (for home:try_image), or None."""
    if app not in APPS:
        return None
    return _image_file(app, screen_id)
