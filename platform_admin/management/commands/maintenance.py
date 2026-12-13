"""The weekly maintenance run's server side (docs/ops/weekly-maintenance.md), locally or as a Heroku one-off:

    python manage.py maintenance snapshot --since 7d            baseline: p95 per route + error groups (JSON lines)
    python manage.py maintenance snapshot --minutes 45          a soak window (JSON lines)
    python manage.py maintenance compare baseline.json window.json [--start ISO]   regressions; exit 1 if any
    python manage.py maintenance record --status ok --summary "…" [--released "…"]   the Last run strip
    python manage.py maintenance last                            the latest recorded run
    python manage.py maintenance steps                           the runbook's step ids, in order
    python manage.py maintenance selfcheck [--json]             what an upgrade can break that tests can't see; exit 1
    python manage.py maintenance docs                            rewrite the runbook's generated step index

Read-only except `record` (one JobRun row, `maintenance:weekly`); `selfcheck` sends nothing.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from platform_admin import maintenance as M


class Command(BaseCommand):
    help = 'Weekly maintenance: log snapshots and their comparison, the run record, the step ids.'

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest='subcommand', required=True)
        s = sub.add_parser('snapshot', help='p95 per route and error groups since a time (JSON lines)')
        s.add_argument('--since', default='', help='7d, 2h or an ISO time')
        s.add_argument('--minutes', type=int, default=0, help='instead of --since: the last N minutes')
        c = sub.add_parser('compare', help='a soak window against the baseline; exit 1 on a regression')
        c.add_argument('baseline')
        c.add_argument('window')
        c.add_argument('--start', default='', help="ISO time of the deploy: error groups first seen after it are new")
        r = sub.add_parser('record', help='record a finished run (the Last run strip)')
        r.add_argument('--status', required=True, choices=M.STATUSES)
        r.add_argument('--summary', required=True)
        r.add_argument('--released', default='')
        sub.add_parser('last', help='the latest recorded run')
        sub.add_parser('steps', help='the step ids, in order')
        sc = sub.add_parser('selfcheck', help="upgrade checks on the deployed app (nothing sent); exit 1 on a failure")
        sc.add_argument('--json', action='store_true')
        sub.add_parser('docs', help="rewrite the runbook's generated step index (scripts/docs/check.py --write)")

    def handle(self, *args, **o):
        cmd = o['subcommand']
        if cmd == 'snapshot':
            since = M.window_since(o['minutes']) if o['minutes'] else (o['since'] or '7d')
            for line in M.snapshot_lines(M.snapshot(since)):
                self.stdout.write(line)
        elif cmd == 'compare':
            try:
                baseline = M.read_snapshot(Path(o['baseline']).read_text())
                window = M.read_snapshot(Path(o['window']).read_text())
            except (OSError, ValueError) as exc:
                raise CommandError(f'unreadable snapshot: {exc}') from exc
            problems = M.compare(baseline, window, o['start'])
            for p in problems:
                self.stdout.write(f'REGRESSION {p}')
            if problems:
                raise CommandError(f'{len(problems)} regression(s) against the baseline')
            self.stdout.write('No regressions against the baseline.')
        elif cmd == 'record':
            run = M.record(o['status'], o['summary'], o['released'])
            self.stdout.write(f'Recorded run {run.pk}: {run.detail}')
        elif cmd == 'last':
            last = M.last_run()
            self.stdout.write(json.dumps(last, default=str) if last else 'No run recorded yet.')
        elif cmd == 'selfcheck':
            results = M.selfcheck()
            if o['json']:
                self.stdout.write(json.dumps(results))
            for r in results if not o['json'] else ():
                mark = 'ok  ' if r['ok'] else ('FAIL' if r['required'] else 'warn')
                self.stdout.write(f"{mark} {r['name']}: {r['detail']}")
            failed = [r['name'] for r in results if r['required'] and not r['ok']]
            if failed:
                raise CommandError(f"selfcheck failed: {', '.join(failed)}")
        elif cmd == 'docs':
            changed = M.write_runbook_index()
            self.stdout.write('docs/ops/weekly-maintenance.md: step index ' + ('updated' if changed else 'current'))
        elif cmd == 'steps':
            for step_id in M.STEP_IDS:
                self.stdout.write(step_id)
