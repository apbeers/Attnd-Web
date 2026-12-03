#!/usr/bin/env python3
"""The platform graph's console screenshots (docs/system/platform-graph.md → Screens): a local console on the DEMO
fixture for scripts/story/console_screens.cjs.

    uv run python scripts/story/console_screens.py build/screens/plan.json &   # port 8791
    node scripts/story/console_screens.cjs build/screens/plan.json build/screens/web

The story server (console_server.py: its own local database, recorded AI, no AI calls) with the DEMO event loaded for
the story account; writes the plan the capture reads: the console pages of platform_admin/screens.json with their
URLs on that event (the first place and schedule item for the edit pages).
"""
import argparse
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import console_server  # noqa: E402  (the story server next to this file)

ROOT = Path(__file__).resolve().parents[2]


def plan(out):
    from django.core.management import call_command
    from django.urls import reverse

    from events.models import Event, Location, ScheduledItem

    event = Event.objects.filter(user__email=console_server.EMAIL, event_code='DEMO').first()
    if event is None:
        call_command('load_demo_event', '--owner', console_server.EMAIL, '--seed', '7', '--devices', '24',
                     stdout=io.StringIO())
        event = Event.objects.get(user__email=console_server.EMAIL, event_code='DEMO')
    ids = {'event_id': event.pk,
           'location_id': Location.objects.filter(event=event).order_by('id').values_list('id', flat=True).first(),
           'item_id': ScheduledItem.objects.filter(event=event).order_by('start_time', 'id')
           .values_list('id', flat=True).first()}
    pages = []
    screens = json.loads((ROOT / 'platform_admin' / 'screens.json').read_text(encoding='utf-8'))
    for page in screens['console']:
        url = None
        for keys in ((), ('event_id',), ('event_id', 'location_id'), ('event_id', 'item_id')):
            try:
                url = reverse(page['url'], kwargs={k: ids[k] for k in keys})
                break
            except Exception:  # Not logged: NoReverseMatch, trying the next argument shape
                continue
        if url:
            pages.append({'id': page['id'], 'title': page['title'], 'path': url})
        else:
            print(f'  no URL for {page["url"]} (skipped)')
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps({'event': event.pk, 'pages': pages}, indent=2), encoding='utf-8')
    print(f'Plan: {len(pages)} console pages on event {event.pk} → {out}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('plan', help='Where to write the capture plan (JSON)')
    parser.add_argument('--port', type=int, default=int(os.environ.get('STORY_PORT', '8791')))
    args = parser.parse_args()
    console_server.environment()
    import django
    django.setup()
    console_server.patch_ai(console_server.recorded())
    console_server.prepare()
    plan(args.plan)
    from django.core.management import call_command
    call_command('runserver', f'127.0.0.1:{args.port}', use_reloader=False, use_threading=True)


if __name__ == '__main__':
    main()
