"""The docs stay true to the code: scripts/docs/check.py (front matter, ownership, paths, budgets, no history in
reference docs, generated rules and indexes) and the generated data model (docs/README.md → Keeping docs true)."""
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase


class DocsTests(SimpleTestCase):
    def test_docs_check_passes(self):
        script = Path(settings.BASE_DIR) / 'scripts' / 'docs' / 'check.py'
        run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, cwd=settings.BASE_DIR)
        self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])

    def test_data_model_doc_is_current(self):
        call_command('docs_models', check=True, stdout=open('/dev/null', 'w'))

    def test_app_repos_use_the_same_checker(self):
        """The apps carry a copy of scripts/docs/check.py; when they sit next to this repo they must match."""
        mine = (Path(settings.BASE_DIR) / 'scripts' / 'docs' / 'check.py').read_text()
        for folder in ('Attnd-iOS', 'Attnd-Android'):
            other = Path(settings.BASE_DIR).parent / folder / 'scripts' / 'docs' / 'check.py'
            if other.exists():
                self.assertEqual(other.read_text(), mine, f'{folder}/scripts/docs/check.py differs: copy it from attnd-web')
