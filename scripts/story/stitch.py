#!/usr/bin/env python3
"""Stitch the "See it work" captures into captioned clips (docs/web/see-it-work-story.md → Videos).

    uv run python scripts/story/stitch.py <set dir> [--check]

<set dir> holds ios/attendee/*.png, android/attendee/*.png and web/organizer/*.png (with their .elements.json), as
the capture jobs leave them. For each step it draws a frame with Pillow (brand gradient, the capture(s) with the
step's highlight box, the caption, the story clock), then ffmpeg turns the frames into clips with a slow zoom and
cross-fades: MP4 (H.264, yuv420p, faststart) + WebM (VP9) + a poster JPEG for

    hero       1920x1080  both tracks, shorter steps (<= 30 s)
    attendee   1080x1920  the iPhone and the Android phone side by side
    organizer  1920x1080  the console

and the store preview files (artifacts only, never uploaded): videos/store/app-store-preview-886x1920.mp4 (App
Store app preview: 886x1920 portrait, 15-30 s, 30 fps, H.264 High <= 4.0, stereo AAC 256 kbps 48 kHz silent track)
and videos/store/play-preview-1080x1920.mp4 (for a YouTube upload: Play links a YouTube video, not a file).
Writes videos/videos.json (sizes, lengths) and videos/segments.json (each step's start / end in each clip) for
publish_story. --check validates the outputs against those specs. Needs ffmpeg / ffprobe on the PATH.
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FPS = 30
FADE = 0.4
TOP, BOTTOM = (0x43, 0x1F, 0x86), (0x7B, 0x4F, 0xD6)
HIGHLIGHT = (0xFF, 0xD2, 0x4D)
FONTS = ['/usr/share/fonts/opentype/inter/Inter-Bold.otf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
         '/System/Library/Fonts/SFNS.ttf', '/Library/Fonts/Arial Bold.ttf']
SPECS = {
    'hero': {'size': (1920, 1080), 'max': 30.5},
    'attendee': {'size': (1080, 1920), 'min': 20, 'max': 40},
    'organizer': {'size': (1920, 1080), 'min': 20, 'max': 40},
}
APP_STORE = {'size': (886, 1920), 'min': 15, 'max': 30}
PLAY = {'size': (1080, 1920), 'min': 15, 'max': 120}


def story_files():
    spec = importlib.util.spec_from_file_location('story_files', ROOT / 'home' / 'story_files.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['story_files'] = module
    spec.loader.exec_module(module)
    return module


def font(size):
    for path in FONTS:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def gradient(size):
    w, h = size
    column = Image.new('RGB', (1, h))
    for y in range(h):
        t = y / max(h - 1, 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)))
    return column.resize(size)


def boxes(png):
    try:
        return json.loads(png.with_suffix('.elements.json').read_text())
    except (OSError, ValueError):  # Not logged: no exported boxes → the story file's hand-set box
        return []


def highlight(step, png):
    wanted = step.highlight
    if not wanted:
        return None
    for box in boxes(png):
        if box.get('id') == wanted.element:
            return box['x'], box['y'], box['w'], box['h']
    return wanted.box


def place(canvas, png, step, box_xywh, radius):
    """The capture fitted into box_xywh (pixels) with rounded corners, a shadow and the highlight box."""
    x, y, w, h = box_xywh
    shot = Image.open(png).convert('RGB')
    scale = min(w / shot.width, h / shot.height)
    sw, sh = int(shot.width * scale), int(shot.height * scale)
    shot = shot.resize((sw, sh), Image.LANCZOS)
    ox, oy = x + (w - sw) // 2, y + (h - sh) // 2
    mask = Image.new('L', (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=radius, fill=255)
    shadow = Image.new('L', canvas.size, 0)
    ImageDraw.Draw(shadow).rounded_rectangle((ox, oy + 12, ox + sw, oy + sh + 12), radius=radius, fill=110)
    canvas.paste((20, 8, 50), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)))
    canvas.paste(shot, (ox, oy), mask)
    hl = highlight(step, png)
    if hl:
        hx, hy, hw, hh = hl
        draw = ImageDraw.Draw(canvas)
        pad = 6
        draw.rounded_rectangle((ox + sw * hx / 100 - pad, oy + sh * hy / 100 - pad, ox + sw * (hx + hw) / 100 + pad,
                                oy + sh * (hy + hh) / 100 + pad), radius=max(10, radius // 2), outline=HIGHLIGHT,
                               width=max(4, sw // 120))


def text_block(canvas, caption, time, area, size):
    x, y, w, h = area
    draw = ImageDraw.Draw(canvas)
    big = font(size)
    words, lines, line = caption.split(), [], ''
    for word in words:
        trial = f'{line} {word}'.strip()
        if draw.textlength(trial, font=big) > w and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    top = y
    if time:
        small = font(int(size * 0.7))
        label = time
        tw = draw.textlength(label, font=small)
        draw.rounded_rectangle((x + (w - tw) / 2 - 18, top, x + (w + tw) / 2 + 18, top + size * 1.05), radius=size,
                               fill=(255, 255, 255))
        draw.text((x + w / 2, top + size * 0.52), label, font=small, fill=TOP, anchor='mm')
        top += size * 1.5
    for n, text in enumerate(lines[:3]):
        draw.text((x + w / 2, top + n * size * 1.22), text, font=big, fill='white', anchor='ma')


def clock12(time):
    if not time:
        return None
    h, m = (int(v) for v in time.split(':'))
    return f'{(h % 12) or 12}:{m:02d} {"AM" if h < 12 else "PM"}'


def frame(size, step, pngs, kind):
    """One step's frame: `pngs` are the captures to show (1 or 2 phones, or the console)."""
    w, h = size
    canvas = gradient(size)
    portrait = h > w
    if kind == 'web':
        text_block(canvas, step.caption, None, (80, int(h * 0.80), w - 160, int(h * 0.2)), int(h * 0.05))
        place(canvas, pngs[0], step, (int(w * 0.08), int(h * 0.05), int(w * 0.84), int(h * 0.72)), 18)
        return canvas
    if portrait:
        text_block(canvas, step.caption, clock12(step.time), (60, int(h * 0.04), w - 120, int(h * 0.2)), int(w * 0.05))
        area = (40, int(h * 0.22), w - 80, int(h * 0.75))
    else:
        text_block(canvas, step.caption, clock12(step.time), (80, int(h * 0.80), w - 160, int(h * 0.2)), int(h * 0.04))
        area = (int(w * 0.2), int(h * 0.05), int(w * 0.6), int(h * 0.72))
    x, y, aw, ah = area
    n = len(pngs)
    gap = 40
    each = (aw - gap * (n - 1)) // n
    for i, png in enumerate(pngs):
        place(canvas, png, step, (x + i * (each + gap), y, each, ah), 36)
    return canvas


def encode(frames, out, size, *, webm=True, audio=False):
    """frames: [(png path, seconds)] → out.mp4 (+ .webm, .jpg); returns the length in seconds."""
    w, h = size
    args, filters = ['ffmpeg', '-y', '-loglevel', 'error'], []
    for n, (png, seconds) in enumerate(frames):
        args += ['-loop', '1', '-t', f'{seconds:.3f}', '-i', str(png)]
        d = int(seconds * FPS)
        filters.append(f'[{n}:v]scale={w * 2}:{h * 2},zoompan=z=\'min(zoom+0.00035,1.035)\':d={d}:'
                       f'x=\'iw/2-(iw/zoom/2)\':y=\'ih/2-(ih/zoom/2)\':s={w}x{h}:fps={FPS},setsar=1,format=yuv420p[v{n}]')
    last, offset = 'v0', 0.0
    for n in range(1, len(frames)):
        offset += frames[n - 1][1] - FADE
        filters.append(f'[{last}][v{n}]xfade=transition=fade:duration={FADE}:offset={offset:.3f}[x{n}]')
        last = f'x{n}'
    length = sum(s for _, s in frames) - FADE * (len(frames) - 1)
    graph = ';'.join(filters)
    mp4 = ['-filter_complex', graph, '-map', f'[{last}]']
    if audio:
        args += ['-f', 'lavfi', '-t', f'{length:.3f}', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000']
        mp4 += ['-map', f'{len(frames)}:a', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-ac', '2']
    # Store previews: Apple's target 10-12 Mbps; the site's clips: quality-based and much smaller.
    rate = ['-b:v', '10M', '-maxrate', '12M', '-bufsize', '24M'] if audio else ['-crf', '23', '-maxrate', '5M', '-bufsize', '10M']
    mp4 += ['-c:v', 'libx264', '-profile:v', 'high', '-level', '4.0', '-pix_fmt', 'yuv420p', '-r', str(FPS),
            *rate, '-movflags', '+faststart', '-t', f'{length:.3f}',
            str(out.with_suffix('.mp4'))]
    subprocess.run(args + mp4, check=True)
    if webm:
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(out.with_suffix('.mp4')), '-c:v', 'libvpx-vp9',
                        '-b:v', '0', '-crf', '34', '-row-mt', '1', '-deadline', 'good', '-cpu-used', '4', '-an',
                        str(out.with_suffix('.webm'))], check=True)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', '1', '-i', str(out.with_suffix('.mp4')),
                        '-frames:v', '1', '-q:v', '3', str(out.with_suffix('.jpg'))], check=True)
    return round(length, 2)


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height,'
                          'r_frame_rate,channels,sample_rate:format=duration', '-of', 'json', str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def check(root):
    """Problems with the produced files (empty: all within spec)."""
    problems = []
    videos = root / 'videos'
    for name, spec in list(SPECS.items()) + [('store/app-store-preview-886x1920', APP_STORE),
                                              ('store/play-preview-1080x1920', PLAY)]:
        path = videos / f'{name}.mp4'
        if not path.is_file():
            problems.append(f'missing {path.relative_to(root)}')
            continue
        info = probe(path)
        v = next(s for s in info['streams'] if s['codec_type'] == 'video')
        seconds = float(info['format']['duration'])
        if (v['width'], v['height']) != spec['size']:
            problems.append(f'{name}: {v["width"]}x{v["height"]}, wanted {spec["size"][0]}x{spec["size"][1]}')
        if seconds < spec.get('min', 0) - 0.05 or seconds > spec['max'] + 0.05:
            problems.append(f'{name}: {seconds:.1f} s, outside {spec.get("min", 0)}-{spec["max"]} s')
        if v['codec_name'] != 'h264' or eval(v['r_frame_rate']) > 30.01:  # noqa: S307 (ffprobe's "30/1")
            problems.append(f'{name}: {v["codec_name"]} at {v["r_frame_rate"]} fps')
        if name.startswith('store/app-store'):
            a = [s for s in info['streams'] if s['codec_type'] == 'audio']
            if not a or a[0].get('channels') != 2 or a[0].get('codec_name') != 'aac':
                problems.append(f'{name}: needs a stereo AAC track')
    return problems


def main(argv):
    if not argv or argv[0].startswith('-'):
        print(__doc__)
        return 2
    root = Path(argv[0]).resolve()
    if '--check' in argv:
        problems = check(root)
        print('\n'.join(problems) or 'All clips within spec.')
        return 1 if problems else 0
    if not shutil.which('ffmpeg'):
        sys.exit('ffmpeg is not installed')
    files = story_files()
    tracks = {t.id: t for t in files.load_tracks()}
    videos = root / 'videos'
    (videos / 'store').mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='story-frames-'))
    meta, segments = {}, {}

    def png(platform, track, step):
        path = root / platform / track / f'{step}.png'
        return path if path.is_file() else None

    def make(name, size, plan, scale=1.0, **kw):
        """plan: [(track, step, [pngs], kind)] → the clip; records each step's segment."""
        frames, starts, t = [], {}, 0.0
        for n, (track, step, pngs, kind) in enumerate(plan):
            seconds = round(step.seconds * scale, 2)
            path = tmp / f'{name.replace("/", "-")}-{n:02d}.png'
            frame(size, step, pngs, kind).save(path)
            frames.append((path, seconds))
            starts[(track, step.id)] = (t, t + seconds)
            t += seconds - FADE
        if not frames:
            return None
        out = videos / name
        length = encode(frames, out, size, **kw)
        print(f'  {out.relative_to(root)}.mp4  {size[0]}x{size[1]}  {length} s')
        return length, starts

    attendee = tracks.get('attendee')
    organizer = tracks.get('organizer')
    phone_plan = []
    for step in attendee.steps if attendee else []:
        pngs = [p for p in (png('ios', 'attendee', step.id), png('android', 'attendee', step.id)) if p]
        if pngs:
            phone_plan.append(('attendee', step, pngs, 'app'))
    console_plan = [('organizer', step, [png('web', 'organizer', step.id)], 'web')
                    for step in (organizer.steps if organizer else []) if png('web', 'organizer', step.id)]

    for name, plan, scale in (('attendee', phone_plan, 1.0), ('organizer', console_plan, 1.0)):
        made = make(name, SPECS[name]['size'], plan, scale)
        if made:
            meta[name] = {'width': SPECS[name]['size'][0], 'height': SPECS[name]['size'][1], 'seconds': made[0]}
            for (track, step), (start, end) in made[1].items():
                segments.setdefault(track, {})[step] = {'clip': name, 'start': round(start, 2), 'end': round(end, 2)}
    hero_plan = phone_plan + console_plan
    total = sum(s.seconds for _, s, _, _ in hero_plan)
    if hero_plan:
        scale = min(1.0, 29.0 / max(total - FADE * (len(hero_plan) - 1), 1))
        made = make('hero', SPECS['hero']['size'], hero_plan, scale)
        meta['hero'] = {'width': 1920, 'height': 1080, 'seconds': made[0]}
    # Store preview files (artifacts only): one platform each, a phone per frame.
    for platform, name, size, audio in (('ios', 'store/app-store-preview-886x1920', APP_STORE['size'], True),
                                        ('android', 'store/play-preview-1080x1920', PLAY['size'], True)):
        plan = [('attendee', step, [png(platform, 'attendee', step.id)], 'app')
                for step in (attendee.steps if attendee else []) if png(platform, 'attendee', step.id)]
        length = sum(s.seconds for _, s, _, _ in plan) - FADE * max(len(plan) - 1, 0)
        scale = 1.0 if length <= 29 else 29.0 / length
        if length and length * scale < 15.5:
            scale = 15.5 / length
        if plan:
            make(name, size, plan, scale, webm=False, audio=audio)
    (videos / 'videos.json').write_text(json.dumps(meta, indent=2))
    (videos / 'segments.json').write_text(json.dumps(segments, indent=2))
    shutil.rmtree(tmp, ignore_errors=True)
    problems = check(root)
    for line in problems:
        print(f'::warning::{line}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
