"""Write docs/web/capabilities.md from agent/capabilities.py (docs/README.md → Generated docs).

    uv run python manage.py docs_capabilities          # rewrite it
    uv run python manage.py docs_capabilities --check  # exit 1 when out of date (docs-capabilities-current rule)
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from agent import capabilities

TARGET = Path(settings.BASE_DIR) / capabilities.DOC


class Command(BaseCommand):
    help = 'Write docs/web/capabilities.md from the capability registry (--check: fail when out of date).'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true')

    def handle(self, *args, check=False, **opts):
        text = capabilities.markdown()
        current = TARGET.read_text() if TARGET.exists() else ''
        if check:
            if current != text:
                raise CommandError(f'{capabilities.DOC} is out of date: uv run python manage.py docs_capabilities')
            self.stdout.write(f'{capabilities.DOC} is current')
            return
        TARGET.write_text(text)
        self.stdout.write(f'wrote {TARGET} ({len(text):,} characters)')
