#!/usr/bin/env python3
"""The apps' story captures as JSON: home/story/apps.json, generated from home/story/*.toml.

    python3 scripts/story/app_plan.py --write    # regenerate (after changing a story file)
    python3 scripts/story/app_plan.py --check    # fail when it is out of date (home.tests_story runs this)

The iOS and Android store-screenshot workflows (input story: true) download apps.json from attnd-web develop
(raw.githubusercontent.com) and capture each entry: plain JSON, so their scripts need no TOML parser (macOS's
system python3 has no tomllib). Format: docs/web/see-it-work-story.md.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'home' / 'story' / 'apps.json'


def _story_files():
    spec = importlib.util.spec_from_file_location('story_files', ROOT / 'home' / 'story_files.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['story_files'] = module  # dataclasses look the module up while building the classes
    spec.loader.exec_module(module)
    return module


def plan():
    files = _story_files()
    tracks = files.load_tracks()
    out = {'schema': 1, 'about': 'Generated from home/story/*.toml by scripts/story/app_plan.py; do not edit.'}
    for platform in files.APP_PLATFORMS:
        out[platform] = [{
            'track': track.id, 'step': step.id, 'event': track.event, 'screen': app['screen'],
            'clock': step.time, 'opens': track.opens, 'location': app.get('location'), 'lock': bool(app.get('lock')),
            'element': step.highlight.element if step.highlight else None, 'seconds': step.seconds,
        } for track, step, app in files.app_plan(tracks, platform)]
    return json.dumps(out, indent=2) + '\n'


def main(argv):
    text = plan()
    if '--write' in argv:
        OUT.write_text(text, encoding='utf-8')
        print(f'wrote {OUT.relative_to(ROOT)}')
    elif '--check' in argv:
        if not OUT.is_file() or OUT.read_text(encoding='utf-8') != text:
            print(f'{OUT.relative_to(ROOT)} is out of date: python3 scripts/story/app_plan.py --write', file=sys.stderr)
            return 1
    else:
        sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
