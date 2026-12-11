"""Write docs/web/capabilities.md and its per-area pages (capabilities-*.md) from agent/capabilities.py
(docs/README.md → Generated docs).

    uv run python manage.py docs_capabilities          # rewrite them
    uv run python manage.py docs_capabilities --check  # exit 1 when one is out of date (docs-capabilities-current rule)
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from agent import capabilities


class Command(BaseCommand):
    help = 'Write docs/web/capabilities.md and its area pages from the capability registry (--check: fail when out of date).'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true')

    def handle(self, *args, check=False, **opts):
        root = Path(settings.BASE_DIR)
        stale = []
        for rel, text in capabilities.pages().items():
            target = root / rel
            current = target.read_text() if target.exists() else ''
            if check:
                if current != text:
                    stale.append(rel)
                continue
            target.write_text(text)
            self.stdout.write(f'wrote {target} ({len(text):,} characters)')
        if stale:
            raise CommandError(f'{", ".join(stale)} out of date: uv run python manage.py docs_capabilities')
        if check:
            self.stdout.write('the capability docs are current')
