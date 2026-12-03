"""The "See it work" manifest (``story.json``): built from a capture set, read by the ``/see-it-work/`` page.

Format: ``docs/web/see-it-work-story.md`` → The manifest. ``build(tracks, root, url_for, …)`` is pure apart from
reading the artifact directory (PNG sizes, element boxes, the stitcher's ``videos/*.json``); ``publish_story`` passes
the storage URLs. ``current()`` is what the page calls: the current ``home.StorySet``'s manifest, or None.

Artifact directory (what the CI jobs and ``scripts/story/stitch.py`` write):

    <root>/<platform>/<track>/<step>.png            ios, android, web
    <root>/<platform>/<track>/<step>.dark.png       the same in dark mode (optional)
    <root>/<platform>/<track>/<step>.elements.json  [{"id", "x", "y", "w", "h"}] in percent (optional)
    <root>/videos/<name>.mp4 | .webm | .jpg         hero, attendee, organizer
    <root>/videos/videos.json                       {"<name>": {"width", "height", "seconds"}}
    <root>/videos/segments.json                     {"<track>": {"<step>": {"clip", "start", "end"}}}
    <root>/videos/store/…                           store preview files (artifacts only, never published)
    <root>/sources.json                             {"web": sha, "ios": sha, "android": sha}
"""
import json
import struct
from pathlib import Path

SCHEMA = 1
VIDEO_NAMES = ('hero', 'attendee', 'organizer')
VIDEO_KINDS = (('mp4', '.mp4'), ('webm', '.webm'), ('poster', '.jpg'))
# The 1x width the page shows a capture at (the 2x is twice that).
DISPLAY_WIDTH = {'ios': 430, 'android': 430, 'web': 1440}
CACHE_KEY = 'home:story-manifest'
CACHE_SECONDS = 300


def png_size(path):
    """(width, height) of a PNG from its header, or None."""
    try:
        with open(path, 'rb') as fh:
            head = fh.read(24)
    except OSError:  # Not logged: no file is "no size" (the caller reports a missing capture)
        return None
    if len(head) < 24 or head[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    return struct.unpack('>II', head[16:24])


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):  # Not logged: a missing or broken optional file means "none"
        return default


def _box(raw):
    try:
        x, y, w, h = (round(float(raw[k]), 2) for k in ('x', 'y', 'w', 'h'))
    except (KeyError, TypeError, ValueError):  # Not logged: a malformed box falls back to the hand-set one
        return None
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > 100.5 or y + h > 100.5:
        return None
    return {'x': x, 'y': y, 'w': w, 'h': h}


def highlight(step, elements):
    """The step's highlight: the exported box of its element when the capture has one, else its hand-set box."""
    wanted = step.highlight
    if wanted is None:
        return None
    if wanted.element:
        for raw in elements if isinstance(elements, list) else []:
            if isinstance(raw, dict) and raw.get('id') == wanted.element and (box := _box(raw)):
                return {'id': wanted.element, **box}
    if wanted.box:
        x, y, w, h = wanted.box
        return {'id': wanted.element, 'x': x, 'y': y, 'w': w, 'h': h}
    return None


def dark_path(rel):
    """A capture's dark-mode twin: ``ios/attendee/home.png`` → ``ios/attendee/home.dark.png``."""
    return rel[:-len('.png')] + '.dark.png'


def dark_files(tracks, root):
    """The relative paths of the dark twins that exist (of captures that exist)."""
    root = Path(root)
    return [dark_path(rel) for *_, rel, exists in captures(tracks, root)
            if exists and (root / dark_path(rel)).is_file()]


def captures(tracks, root):
    """Every capture the story files ask for: (track, step, platform, relative PNG path, exists)."""
    root = Path(root)
    out = []
    for track in tracks:
        for step in track.steps:
            for platform in step.platforms:
                rel = f'{platform}/{track.id}/{step.id}.png'
                out.append((track, step, platform, rel, (root / rel).is_file()))
    return out


def video_files(root):
    """{relative path: (name, kind)} of the published clips that exist."""
    root = Path(root)
    found = {}
    for name in VIDEO_NAMES:
        for kind, ext in VIDEO_KINDS:
            rel = f'videos/{name}{ext}'
            if (root / rel).is_file():
                found[rel] = (name, kind)
    return found


def build(tracks, root, url_for, *, set_name, generated_at, sources=None, variant=None):
    """The manifest dict. ``url_for(relative path)`` → its published URL (None: not published);
    ``variant(url, width)`` → a resized URL (default: the URL unchanged)."""
    root = Path(root)
    variant = variant or (lambda url, width: url)
    segments = read_json(root / 'videos' / 'segments.json', {})
    meta = read_json(root / 'videos' / 'videos.json', {})
    by_step = {}
    for track, step, platform, rel, exists in captures(tracks, root):
        url = url_for(rel) if exists else None
        if not url:
            continue
        size = png_size(root / rel) or (0, 0)
        elements = read_json((root / rel).with_suffix('.elements.json'), [])
        width = DISPLAY_WIDTH.get(platform, 430)
        shot = {
            'image': variant(url, width), 'image_2x': variant(url, width * 2), 'original': url,
            'width': size[0], 'height': size[1], 'highlight': highlight(step, elements),
        }
        dark = dark_path(rel)
        dark_url = url_for(dark) if (root / dark).is_file() else None
        if dark_url:
            shot.update(image_dark=variant(dark_url, width), image_dark_2x=variant(dark_url, width * 2),
                        original_dark=dark_url)
        by_step.setdefault((track.id, step.id), {})[platform] = shot
    out_tracks = []
    for track in tracks:
        steps = []
        for step in track.steps:
            platforms = by_step.get((track.id, step.id))
            if not platforms:
                continue
            segment = (segments.get(track.id) or {}).get(step.id) if isinstance(segments, dict) else None
            video = None
            if isinstance(segment, dict) and segment.get('clip') in VIDEO_NAMES:
                try:
                    video = {'clip': segment['clip'], 'start': round(float(segment['start']), 2),
                             'end': round(float(segment['end']), 2)}
                except (KeyError, TypeError, ValueError):  # Not logged: a malformed segment means no video
                    video = None
            steps.append({'id': step.id, 'caption': step.caption, 'time': step.time,
                          'platforms': {p: platforms[p] for p in step.platforms if p in platforms},
                          'video': video})
        out_tracks.append({'id': track.id, 'title': track.title, 'summary': track.summary, 'order': track.order,
                           'steps': steps})
    videos = {}
    for rel, (name, kind) in sorted(video_files(root).items()):
        url = url_for(rel)
        if not url:
            continue
        entry = videos.setdefault(name, {})
        entry[kind] = url
        info = meta.get(name) if isinstance(meta, dict) else None
        if isinstance(info, dict):
            for key in ('width', 'height', 'seconds'):
                if isinstance(info.get(key), (int, float)) and not isinstance(info.get(key), bool):
                    entry[key] = info[key]
    videos = {name: entry for name, entry in videos.items() if 'mp4' in entry or 'webm' in entry}
    return {'schema': SCHEMA, 'set': set_name, 'generated_at': generated_at,
            'sources': {k: str(v) for k, v in (sources or {}).items() if v},
            'videos': videos, 'tracks': out_tracks}


def problems(tracks, root):
    """What is missing from a capture set, as readable lines (empty: complete). Missing captures don't stop a publish
    (the page shows what exists) but a set with no capture at all does."""
    out = [f'missing {rel}' for _, _, _, rel, exists in captures(tracks, root) if not exists]
    for name in VIDEO_NAMES:
        if not (Path(root) / 'videos' / f'{name}.mp4').is_file():
            out.append(f'missing videos/{name}.mp4')
    return out


def current():
    """The current published manifest (dict) or None. Cached for 5 minutes; ``forget()`` drops it."""
    from django.core.cache import cache

    from home.models import StorySet
    cached = cache.get(CACHE_KEY)
    if cached is not None:
        return cached or None
    row = StorySet.objects.filter(current=True).only('manifest').first()
    manifest = row.manifest if row else {}
    cache.set(CACHE_KEY, manifest, CACHE_SECONDS)
    return manifest or None


def forget():
    from django.core.cache import cache
    cache.delete(CACHE_KEY)
