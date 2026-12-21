"""The weekly maintenance flow (platform_admin/maintenance.py): the runbook names every step, the page and its card,
who may see them, the run record and the soak comparison."""
import json
import re
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.utils.html import escape

from console.testing import TwoFactorClient
from platform_admin import maintenance as M

RUNBOOK = Path(settings.BASE_DIR) / 'docs' / 'ops' / 'weekly-maintenance.md'
URL = '/console/platform/architecture/maintenance/'


class FlowSourceTests(SimpleTestCase):
    def test_every_step_is_in_the_runbook(self):
        text = RUNBOOK.read_text()
        missing = [s for s in M.STEP_IDS if f'`{s}`' not in text]
        self.assertEqual(missing, [], 'steps of platform_admin/maintenance.py missing from the runbook (as `id`)')

    def test_the_runbook_names_no_unknown_step(self):
        text = RUNBOOK.read_text()
        named = set(re.findall(r'^#+ .*?`((?:health|up|build|dev|prod|store|rb|stop|report)\.[a-z_]+)`', text, re.M))
        self.assertEqual(sorted(named - set(M.STEP_IDS)), [], 'runbook headings name steps the flow does not have')

    def test_the_rule_is_at_the_top_of_the_runbook(self):
        head = RUNBOOK.read_text().split('\n## ', 1)[0]
        self.assertIn(M.RULE, head)

    def test_the_fix_rule_is_at_the_top_of_the_runbook(self):
        head = RUNBOOK.read_text().split('\n## ', 1)[0]
        self.assertIn(M.FIX_RULE, head)

    def test_the_gates_go_to_fix_first_and_the_rehearsal_is_on_the_db_branch(self):
        steps = {s['id']: s for s in M.STEPS}
        self.assertEqual(steps['build.gate']['fail'], 'stop.fix')
        self.assertEqual(steps['dev.gate']['fail'], 'stop.fix')
        self.assertEqual(steps['stop.fix']['fail'], 'stop.report')
        self.assertEqual(steps['dev.db_rehearse'].get('lane'), 'db')
        self.assertIn('db-rehearse', (RUNBOOK.parent.parent.parent / '.github/workflows/upgrade-deps.yml').read_text())

    def test_ids_unique_phases_known_and_fail_targets_exist(self):
        self.assertEqual(len(M.STEP_IDS), len(set(M.STEP_IDS)))
        phases = {p[0] for p in M.PHASES}
        for s in M.STEPS:
            self.assertIn(s['phase'], phases, s['id'])
            self.assertIn(s['kind'], M.KIND_LABELS, s['id'])
            if s['kind'] == 'gate':
                self.assertIn(s.get('fail'), M.STEP_IDS, s['id'])
        self.assertEqual(sum(len(p['main']) + len(p['db']) for p in M.flow()), len(M.STEPS))


class CompareTests(SimpleTestCase):
    BASE = {'routes': [{'method': 'GET', 'route': 'api/v2/bundle', 'count': 900, 'server_errors': 0, 'p95': 120}],
            'errors': [{'id': 1, 'fingerprint': 'old', 'first_seen': '2026-12-01T00:00:00+00:00'}]}

    def test_clean_window(self):
        window = {'routes': [{'method': 'GET', 'route': 'api/v2/bundle', 'count': 80, 'server_errors': 0,
                              'p95': 150}], 'errors': [{'id': 1, 'fingerprint': 'old', 'first_seen': '2026-12-01'}]}
        self.assertEqual(M.compare(self.BASE, window), [])

    def test_regressions(self):
        window = {'routes': [{'method': 'GET', 'route': 'api/v2/bundle', 'count': 80, 'server_errors': 3,
                              'p95': 400},
                             {'method': 'GET', 'route': 'rare', 'count': 3, 'server_errors': 3, 'p95': 9000}],
                  'errors': [{'id': 7, 'fingerprint': 'new', 'title': 'KeyError', 'count': 2,
                              'first_seen': '2026-12-13T10:00:00+00:00'}]}
        problems = M.compare(self.BASE, window, '2026-12-13T09:00:00+00:00')
        self.assertEqual(len(problems), 3, problems)
        self.assertTrue(any('new error group 7' in p for p in problems))
        self.assertTrue(any('5xx' in p for p in problems))
        self.assertTrue(any('p95 400' in p for p in problems))

    def test_group_first_seen_before_the_deploy_is_not_new(self):
        window = {'routes': [], 'errors': [{'id': 8, 'fingerprint': 'x', 'first_seen': '2026-12-13T08:00:00+00:00'}]}
        self.assertEqual(M.compare(self.BASE, window, '2026-12-13T09:00:00+00:00'), [])


class PageTests(TestCase):
    def test_superuser_sees_the_flow_and_the_tab(self):
        client = TwoFactorClient()
        client.force_login(User.objects.create_superuser('maint-admin', 'ma@example.com', 'pw'))
        r = client.get(URL, secure=True)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('component--maintenance_flow', html)
        self.assertIn(escape(M.RULE), html)
        self.assertIn('No run recorded yet', html)
        for step_id in ('dev.gate', 'prod.merge', 'rb.heroku', 'store.halt', 'dev.db_upgrade'):
            self.assertIn(f'mflow-{step_id}', html)
        self.assertIn('aria-current="page">Maintenance', html)
        self.assertNotIn(' onclick=', html)

    def test_last_run_strip(self):
        M.record('partial', 'Web released; Android held back (Play upload key)', 'web v183')
        client = TwoFactorClient()
        client.force_login(User.objects.create_superuser('maint-admin2', 'mb@example.com', 'pw'))
        html = client.get(URL, secure=True).content.decode()
        self.assertIn('Partly released · Web released; Android held back', html)
        self.assertIn('Released: web v183', html)

    def test_others_are_refused(self):
        anon = TwoFactorClient().get(URL, secure=True)
        self.assertIn(anon.status_code, (302, 403, 404))
        for name, staff in (('maint-staff', True), ('maint-organizer', False)):
            client = TwoFactorClient()
            client.force_login(User.objects.create_user(name, f'{name}@example.com', 'pw', is_staff=staff))
            self.assertIn(client.get(URL, secure=True).status_code, (302, 403, 404), name)

    def test_component_refuses_without_the_permission(self):
        from django.http import Http404
        with self.assertRaises(Http404):
            M.maintenance_flow(User.objects.create_user('maint-plain', 'mp@example.com', 'pw', is_staff=True))


class CommandTests(TestCase):
    def test_record_last_steps_and_compare(self):
        out = StringIO()
        call_command('maintenance', 'record', '--status', 'nothing', '--summary', 'All current', stdout=out)
        self.assertIn('Nothing needed · All current', out.getvalue())
        out = StringIO()
        call_command('maintenance', 'last', stdout=out)
        self.assertIn('All current', out.getvalue())
        out = StringIO()
        call_command('maintenance', 'steps', stdout=out)
        self.assertEqual(out.getvalue().split(), list(M.STEP_IDS))
        out = StringIO()
        call_command('maintenance', 'snapshot', '--minutes', '45', stdout=out)
        snap = M.read_snapshot(out.getvalue())
        self.assertEqual(set(snap), {'since', 'routes', 'errors'})
        self.assertTrue(snap['since'])
        with tempfile.TemporaryDirectory() as tmp:
            base, window = Path(tmp, 'b.json'), Path(tmp, 'w.json')
            base.write_text(json.dumps(CompareTests.BASE))
            window.write_text(json.dumps({'routes': [], 'errors': [{'id': 9, 'fingerprint': 'n', 'count': 1}]}))
            with self.assertRaises(CommandError):
                call_command('maintenance', 'compare', str(base), str(window), stdout=StringIO())
            window.write_text(json.dumps({'routes': [], 'errors': []}))
            out = StringIO()
            call_command('maintenance', 'compare', str(base), str(window), stdout=out)
            self.assertIn('No regressions', out.getvalue())


class SelfcheckTests(TestCase):
    def test_reports_every_check_without_secrets(self):
        results = {r['name']: r for r in M.selfcheck()}
        for name in ('versions', 'database', 'migrations', 'static manifest', 'cache', 'geoip', 'push: APNs',
                     'push: FCM', 'email: Mailgun SMTP', 'stripe key mode', 'SDKs import'):
            self.assertIn(name, results)
        self.assertTrue(results['database']['ok'], results['database'])
        self.assertTrue(results['migrations']['ok'], results['migrations'])
        self.assertTrue(results['cache']['ok'], results['cache'])
        self.assertTrue(results['SDKs import']['ok'], results['SDKs import'])
        self.assertNotIn(settings.SECRET_KEY, json.dumps(results))


class RunbookIndexTests(SimpleTestCase):
    def test_generated_index_is_current(self):
        self.assertIn(M.runbook_index(), RUNBOOK.read_text(),
                      'run python3 scripts/docs/check.py --write (manage.py maintenance docs)')


class HerokuWatchRunTests(SimpleTestCase):
    """scripts/maint/heroku_watch.py run: the words after -- reach the dyno's shell as the same arguments."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'heroku_watch', Path(settings.BASE_DIR) / 'scripts' / 'maint' / 'heroku_watch.py')
        self.hw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.hw)

    def test_a_summary_with_brackets_and_semicolons_stays_one_argument(self):
        # Dec 14, 2026: the runbook's `maintenance record` line broke on a parenthesis.
        line = self.hw.one_command(['python', 'manage.py', 'maintenance', 'record', '--status', 'ok',
                                    '--summary', 'Fixed (a); b'])
        self.assertEqual(line, "python manage.py maintenance record --status ok --summary 'Fixed (a); b'")

    def test_a_single_quoted_line_is_taken_as_written(self):
        self.assertEqual(self.hw.one_command(['python manage.py logs errors --since 7d']),
                         'python manage.py logs errors --since 7d')

    def test_a_dropped_window_stream_is_reopened_without_counting_lines_twice(self):
        # Dec 14, 2026: the soak's router tail died with ConnectionResetError 25 minutes in and lost every line.
        from unittest.mock import MagicMock, patch

        class Stream:
            def __init__(self, chunks, then):
                self.chunks, self.then = list(chunks), then

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read1(self, n):
                if self.chunks:
                    return self.chunks.pop(0)
                if self.then:
                    raise self.then
                return b''

        streams = [Stream([b'a\nb\n'], ConnectionResetError('reset')), Stream([b'b\nc\n'], None)]
        clock = iter([0, 10, 20, 30, 400, 500, 600, 700])
        session = MagicMock(return_value='https://logs.example/x')
        with patch.object(self.hw.urllib.request, 'urlopen', side_effect=streams), \
                patch.object(self.hw.time, 'monotonic', side_effect=lambda: next(clock)):
            lines = self.hw.tail('attnd-dev', minutes=5, session=session)
        self.assertEqual(lines, ['a', 'b', 'c'])
        self.assertEqual(session.call_count, 2)
        self.assertEqual(session.call_args_list[1].args[0]['lines'], 100)
