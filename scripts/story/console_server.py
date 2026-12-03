#!/usr/bin/env python3
"""A local dev server for the "See it work" console captures, with recorded AI (docs/web/see-it-work-story.md).

    uv run python scripts/story/console_server.py [--port 8791]      # then: node scripts/story/console_capture.cjs

Runs `runserver` in this process (no reloader) with the AI replaced by recordings from
scripts/story/recorded_ai.json, so the organizer story is deterministic and free: the crawler "reads" the recorded
pages (with the pauses a real crawl has), the extraction returns the recorded festival, the detail-fill pass and every
other Claude call get nothing (no AI call is ever made: attnd.claude's client raises), and Ask Attnd's model is a
scripted provider that calls the real `add_location` tool for "Taco Loco" and then finishes. Before serving it
migrates its own database (DATABASE_URL, default attnd_story_capture on the local Postgres) and makes the story
account (STORY_EMAIL / STORY_PASSWORD, printed). Never point it at a shared or production database.
"""
import argparse
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECORDED = Path(__file__).resolve().parent / 'recorded_ai.json'
EMAIL = os.environ.get('STORY_EMAIL', 'story@example.org')
PASSWORD = os.environ.get('STORY_PASSWORD', 'see-it-work-story')


def environment():
    os.environ.setdefault('DEBUG', '1')
    os.environ.setdefault('SECRET_KEY', 'story-capture-only')
    os.environ.setdefault('API_KEY', 'story-key')
    os.environ.setdefault('DATABASE_URL', 'postgres://attnd:attnd@localhost:5432/attnd_story_capture')
    os.environ.setdefault('ANTHROPIC_API_KEY', 'recorded')  # Ask Attnd checks one is set; the provider is scripted
    for name, value in {'PLACE_IMAGES_ENABLED': '0', 'IMAGE_SELF_HOST_ON_SAVE': '0', 'SHOWCASE_EVENTS': '0',
                        'CHAT_DEFAULT_ON': '0', 'TASKS_BACKEND': 'threads', 'SITE_URL': 'http://127.0.0.1'}.items():
        os.environ[name] = value
    url = os.environ['DATABASE_URL']
    if any(host in url for host in ('amazonaws', 'heroku', 'attnd.app')):
        sys.exit(f'Refusing to run the story server against {url.split("@")[-1]}: use a local database.')
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'attnd.settings')


def recorded():
    return json.loads(RECORDED.read_text(encoding='utf-8'))


def extraction(data, day):
    """The recorded festival with real dates: `day` is the first day; times are "<day index> HH:MM"."""
    def when(value):
        if not value:
            return None
        index, clock = value.split(' ')
        return f'{(day + timedelta(days=int(index))).isoformat()}T{clock}:00'
    out = json.loads(json.dumps(data['extraction']))
    out['start_time'], out['end_time'] = when(out['start_time']), when(out['end_time'])
    for item in out['schedule']:
        item['start_time'], item['end_time'] = when(item['start_time']), when(item.get('end_time'))
    return out


def patch_ai(data):
    """Recorded answers for the import and the chat; nothing reaches an AI provider."""
    from attnd import claude
    from scrape import detail_fill, service

    day = date.today() + timedelta(days=data.get('days_ahead', 14))
    pace = float(os.environ.get('STORY_PACE', '1'))

    def gather_sources(urls, crawl=True, on_page=None, colors=None, extras=None, fetch=None):
        text = []
        for page in data['pages']:
            time.sleep(0.9 * pace)
            if on_page:
                on_page(page['url'])
            text.append(f"## Source: {page['url']}\n\n{page['text']}")
        return '\n\n'.join(text)

    def extract(content, current=None, attachments=None, instructions=''):
        time.sleep(3.5 * pace)
        return service._normalize(extraction(data, day))

    def fill(found, content, progress=None):
        time.sleep(2.0 * pace)
        return 0

    def no_client(*args, **kwargs):
        raise claude.ClaudeError('Story capture: no AI calls (recorded responses only).')

    service.gather_sources = gather_sources
    service._extract = extract
    detail_fill.fill = fill
    detail_fill.targets = lambda found: []
    claude.client = no_client

    from agent import providers
    from studio.ai import ToolCall, Turn

    class ScriptedProvider(providers.ClaudeProvider):
        """Ask Attnd's model, scripted: data['chat'] turns in order, then a plain finish."""

        def chat(self, system, messages, tools):
            done = sum(1 for m in messages if isinstance(m, dict) and m.get('role') == 'assistant')
            script = data['chat']
            step = script[min(done, len(script) - 1)]
            time.sleep(step.get('pause', 1.2) * pace)
            calls = [ToolCall(id=f'toolu_story_{done}_{n}', name=c['name'], args=self._args(c['args']))
                     for n, c in enumerate(step.get('calls', []))]
            blocks = ([{'type': 'text', 'text': step['text']}] if step.get('text') else []) + [
                {'type': 'tool_use', 'id': c.id, 'name': c.name, 'input': c.args} for c in calls]
            return Turn(text=step.get('text', ''), calls=calls, input_tokens=0, output_tokens=0, model=self.model,
                        raw={'role': 'assistant', 'content': blocks})

    def _args(self, args):
        from events.models import Event
        event = Event.objects.filter(user__email=EMAIL).order_by('-id').values_list('id', flat=True).first()
        return {k: (event if v == '$event' else v) for k, v in args.items()}

    ScriptedProvider._args = _args
    providers.get_provider = lambda name=None, model=None: ScriptedProvider(model='claude-haiku-5-5')


def prepare():
    from django.contrib.auth.models import User
    from django.core.management import call_command
    call_command('migrate', interactive=False, verbosity=0)
    call_command('createcachetable', verbosity=0)
    user = User.objects.filter(email=EMAIL).first() or User.objects.create_user(
        username=EMAIL, email=EMAIL, password=PASSWORD, first_name='Sam', last_name='Rivera')
    user.set_password(PASSWORD)
    user.save()
    try:
        from allauth.account.models import EmailAddress
        EmailAddress.objects.update_or_create(user=user, email=EMAIL, defaults={'verified': True, 'primary': True})
    except Exception as exc:  # Not logged: allauth isn't installed here: nothing to confirm
        print(f'(no email confirmation model: {type(exc).__name__})')
    print(f'Story account: {EMAIL} / {PASSWORD}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--port', type=int, default=int(os.environ.get('STORY_PORT', '8791')))
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    environment()
    import django
    django.setup()
    patch_ai(recorded())
    prepare()
    if args.prepare_only:
        return
    from django.core.management import call_command
    call_command('runserver', f'127.0.0.1:{args.port}', use_reloader=False, use_threading=True)


if __name__ == '__main__':
    main()
