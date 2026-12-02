"""The apps carry copies of scripts/docs/check.py. Whether the docs pass the check (front matter, ownership, paths,
budgets, no history, generated parts, the data model doc) is reported by the architecture check's docs-check and
docs-data-model-current rules (scripts/arch/check.py; docs/README.md → Keeping docs true)."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class DocsTests(SimpleTestCase):
    def test_app_repos_use_the_same_checker(self):
        """The apps carry a copy of scripts/docs/check.py; when they sit next to this repo they must match."""
        mine = (Path(settings.BASE_DIR) / 'scripts' / 'docs' / 'check.py').read_text()
        for folder in ('Attnd-iOS', 'Attnd-Android'):
            other = Path(settings.BASE_DIR).parent / folder / 'scripts' / 'docs' / 'check.py'
            if other.exists():
                self.assertEqual(other.read_text(), mine, f'{folder}/scripts/docs/check.py differs: copy it from attnd-web')
