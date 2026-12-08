"""`manage.py import_eval [key ...] [--json]`: the AI import's offline scorecard (prospects/import_eval.py).

Runs in its own throwaway test database (like `manage.py test`), with no network and no AI: safe anywhere."""

import json

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Score the AI import on the saved fixtures (no network, no AI, a throwaway database).'

    def add_arguments(self, parser):
        parser.add_argument('keys', nargs='*', help='Fixture keys (default: all)')
        parser.add_argument('--json', action='store_true', help='Print the rows as JSON')

    def handle(self, *args, **options):
        from django.contrib.auth.models import User
        from django.test.utils import setup_databases, setup_test_environment, teardown_databases, \
            teardown_test_environment

        from prospects import import_eval
        setup_test_environment()
        old = setup_databases(verbosity=0, interactive=False)
        try:
            owner = User.objects.create_user('import-eval', 'eval@example.com', 'x', is_staff=True,
                                             is_superuser=True)
            report = import_eval.evaluate(owner, keys=options['keys'] or None)
        finally:
            from django.db import connections
            for conn in connections.all():  # the pool keeps connections open: drop them before the database
                conn.close()
                if hasattr(conn, 'close_pool'):
                    conn.close_pool()
            teardown_databases(old, verbosity=0)
            teardown_test_environment()
        if options['json']:
            self.stdout.write(json.dumps(report, indent=1))
            return
        self.stdout.write(f'{"fixture":<18}{"path":<18}  D  A  P  S  total  X  fetches   cost')
        for r in report['rows']:
            self.stdout.write(f'{r["key"]:<18}{r["path"]:<18}  {r["D"]}  {r["A"]}  {r["P"]}  {r["S"]}  '
                              f'{r["total"]:>5}  {r["X"]}  {r["requests"]:>7}  ${r["cost"]:.4f}')
            for note in r['notes']:
                self.stdout.write(f'    {note}')
        t = report['total']
        self.stdout.write(f'{"total":<36}  {t["D"]:>2} {t["A"]:>2} {t["P"]:>2} {t["S"]:>2}  {t["total"]:>2}/{t["max"]}  '
                          f'{t["X"]}  {t["requests"]:>7}  ${t["cost"]:.4f}')
