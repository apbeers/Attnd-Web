"""The weekly maintenance flow (docs/ops/weekly-maintenance.md): its phases, steps and gates as data, the one source
both the runbook and Platform → Architecture → Maintenance draw from. `tests_maintenance.py` fails when a step id is
missing from the runbook, so the diagram and the runbook can't drift. Step ids are stable: a later live view
(ROADMAP.md → Live weekly-maintenance diagram) attaches each run's per-step state to them.

Also the run record (the page's Last run strip: a `JobRun` named `maintenance:weekly`, written by
`manage.py maintenance record`) and the soak comparison (`compare`: a window of `manage.py maintenance snapshot`
against last week's baseline)."""
from datetime import timedelta

from django.http import Http404
from django.urls import reverse

from console.components import component

RULE = ("Nothing reaches production that wasn't proven on dev this run; if a step can't be proven, stop and "
        "report.")
# The owner, Dec 14, 2026: "Whenever you find issues during these just keep fixing them until we can deploy to prod."
FIX_RULE = ("A run that finds an issue fixes it on develop and proves it on dev again, until it can go to production; "
            "only what can't be fixed in the run is held back, with the reason.")
RUN_NAME = 'maintenance:weekly'

# kind: step (work), gate (pass / fail; fail goes to `fail`), release (reaches production or a store),
# stop (the red exit), rollback, report. lane: '' (the main line) or 'db' (the database / stack / Python branch).
PHASES = (
    ('health', 'Health', 'Errors and API performance on dev and production, against last week.'),
    ('upgrades', 'Upgrades', 'Everything to its latest version, on develop.'),
    ('build', 'Build and test on develop', 'Every repo green on the commits about to go to dev.'),
    ('dev', 'Deploy to dev and the dev gate', 'Proven on dev: the suites, the launch suite, smoke, the soak.'),
    ('release', 'Release the proven commits', 'Only the SHAs that passed on dev, then watched on production.'),
    ('stores', 'App stores', 'The builds of the proven commits: staged, watched, halted on a spike.'),
    ('rollback', 'Rollback', 'When production regresses after the release.'),
    ('report', 'Report', 'What changed, what was fixed, what was released, in plain words.'),
)

STEPS = (
    # Health
    {'id': 'health.baseline', 'phase': 'health', 'kind': 'step', 'title': "Last week's baseline",
     'does': 'p95 per route, error groups and router codes for 7 days on dev and production (manage.py maintenance '
             'snapshot, heroku_watch.py router).'},
    {'id': 'health.errors', 'phase': 'health', 'kind': 'step', 'title': 'Errors, 7 days',
     'does': 'New and recurring error groups on dev and production, grouped by root cause.'},
    {'id': 'health.perf', 'phase': 'health', 'kind': 'step', 'title': 'API performance',
     'does': 'p95 per endpoint, slow queries, router service times, H / R codes and 5xx.'},
    {'id': 'health.fix', 'phase': 'health', 'kind': 'step', 'title': 'Fix on develop',
     'does': 'One fix per root cause, committed to develop with its test.'},
    # Upgrades
    {'id': 'up.web', 'phase': 'upgrades', 'kind': 'step', 'title': 'Web / Python',
     'does': 'uv packages to latest (upgrade_deps.py), Django, psycopg, Playwright pins; a new Python in '
             '.python-version and CI.'},
    {'id': 'up.heroku', 'phase': 'upgrades', 'kind': 'step', 'title': 'Heroku stack + Postgres',
     'does': 'A newer stack or Postgres major: planned here, done on dev first (the database branch).'},
    {'id': 'up.actions', 'phase': 'upgrades', 'kind': 'step', 'title': 'GitHub Actions',
     'does': 'Every uses: version and runner image in the three repos; Dependabot security pull requests folded in.'},
    {'id': 'up.android', 'phase': 'upgrades', 'kind': 'step', 'title': 'Android',
     'does': 'Gradle wrapper, AGP, Kotlin, AndroidX / Jetpack, Google SDKs; compile / target SDK when stable.'},
    {'id': 'up.ios', 'phase': 'upgrades', 'kind': 'step', 'title': 'iOS',
     'does': 'Xcode version and runner image in CI; the deployment target only when the docs say so.'},
    # Build
    {'id': 'build.web', 'phase': 'build', 'kind': 'step', 'title': 'Web suite',
     'does': 'Checks & tests on Postgres, migrations check, deprecations, the contract snapshot, collectstatic, '
             'check --deploy.'},
    {'id': 'build.checks', 'phase': 'build', 'kind': 'step', 'title': 'Docs + arch checks',
     'does': 'docs check and arch check (--changed origin/develop) in all three repos.'},
    {'id': 'build.android', 'phase': 'build', 'kind': 'step', 'title': 'Android',
     'does': 'testDebugUnitTest lintDebug, the signed dev bundle, Play internal testing.'},
    {'id': 'build.ios', 'phase': 'build', 'kind': 'step', 'title': 'iOS',
     'does': 'ios.yml on develop by hand: unit tests + the Dev archive to TestFlight.'},
    {'id': 'build.gate', 'phase': 'build', 'kind': 'gate', 'title': 'All green?', 'fail': 'stop.fix',
     'does': 'Every run above passed on the same commits.'},
    # Dev
    {'id': 'dev.db_backup', 'phase': 'dev', 'kind': 'step', 'lane': 'db', 'title': 'Dev backup',
     'does': 'Only with a Postgres major, stack or Python change: a backup of the dev database first.'},
    {'id': 'dev.db_upgrade', 'phase': 'dev', 'kind': 'step', 'lane': 'db', 'title': 'Upgrade dev',
     'does': 'pg:upgrade on attnd-dev (or the new stack / Python), then the full suite again.'},
    {'id': 'dev.db_rehearse', 'phase': 'dev', 'kind': 'step', 'lane': 'db', 'title': 'Rehearse on prod data',
     'does': 'Dev already on the target major: a fresh production backup restored into a temporary database on that '
             'major (attnd-dev), migrations, selfcheck and read-only checks on it, then the database destroyed '
             '(upgrade-deps.yml db-rehearse).'},
    {'id': 'dev.deploy', 'phase': 'dev', 'kind': 'step', 'title': 'Deploy to dev',
     'does': 'web.yml deploys develop; release phase and migrations succeed; the slug is the recorded SHA.'},
    {'id': 'dev.launch', 'phase': 'dev', 'kind': 'step', 'title': 'Launch suite · dev',
     'does': 'The Customer journey (web + Android emulator + iOS simulator) and the live tests against dev.'},
    {'id': 'dev.smoke', 'phase': 'dev', 'kind': 'step', 'title': 'Smoke · dev',
     'does': 'smoke.py: pages, static files, well-known files, the bundle; GET only.'},
    {'id': 'dev.soak', 'phase': 'dev', 'kind': 'step', 'title': 'Soak 30–60 min',
     'does': 'No new error groups, 5xx, H / R codes or p95 regressions against the baseline.'},
    {'id': 'dev.gate', 'phase': 'dev', 'kind': 'gate', 'title': 'Proven on dev?', 'fail': 'stop.fix',
     'does': 'Record the proven SHAs, the TestFlight build and the Play version code.'},
    # Release
    {'id': 'prod.db_backup', 'phase': 'release', 'kind': 'step', 'lane': 'db', 'title': 'Fresh prod backup',
     'does': 'Only when dev was upgraded or the rehearsal passed this run: a fresh production backup, its id '
             'written down, the restore steps written out.'},
    {'id': 'prod.db_upgrade', 'phase': 'release', 'kind': 'release', 'lane': 'db', 'title': 'Upgrade production',
     'does': 'The same upgrade on attnd-web; the app is down for a few minutes.'},
    {'id': 'prod.merge', 'phase': 'release', 'kind': 'release', 'title': 'Merge the proven SHA',
     'does': 'That exact develop SHA into main (not a newer develop); main\'s tree must equal it.'},
    {'id': 'prod.deploy', 'phase': 'release', 'kind': 'release', 'title': 'Deploy production',
     'does': 'web.yml deploys main; the slug check proves it is the proven tree.'},
    {'id': 'prod.launch', 'phase': 'release', 'kind': 'step', 'title': 'Launch suite · prod',
     'does': 'The live tests against attnd.app with the DEMO-only CI key.'},
    {'id': 'prod.smoke', 'phase': 'release', 'kind': 'step', 'title': 'Smoke · prod',
     'does': 'GET only; never a POST, never the Stripe webhook.'},
    {'id': 'prod.watch', 'phase': 'release', 'kind': 'step', 'title': 'Watch 30 min',
     'does': 'Production logs against the baseline.'},
    {'id': 'prod.gate', 'phase': 'release', 'kind': 'gate', 'title': 'Production healthy?', 'fail': 'rb.heroku',
     'does': 'Any regression rolls back.'},
    # Stores
    {'id': 'store.ios_build', 'phase': 'stores', 'kind': 'step', 'title': 'iOS release build',
     'does': 'The merge runs ios.yml on main: tests, the Release archive to TestFlight, attached to the App Store '
             'version.'},
    {'id': 'store.ios_submit', 'phase': 'stores', 'kind': 'release', 'title': 'App Store review',
     'does': 'app-review.yml with that build number and a phased release.'},
    {'id': 'store.android_draft', 'phase': 'stores', 'kind': 'step', 'title': 'Play production draft',
     'does': 'android.yml on main with play_draft: the release bundle of the proven SHA, nothing rolled out.'},
    {'id': 'store.android_rollout', 'phase': 'stores', 'kind': 'release', 'title': 'Play staged rollout',
     'does': 'play_action promote: that version code at 10 %, then wider in later weeks.'},
    {'id': 'store.watch', 'phase': 'stores', 'kind': 'gate', 'title': 'Crash / ANR spike?', 'fail': 'store.halt',
     'does': 'Play vitals, App Store vitals (crashes per session) and the app error groups after the rollout starts.'},
    {'id': 'store.halt', 'phase': 'stores', 'kind': 'rollback', 'title': 'Halt / pause',
     'does': 'play_action halt; pause the iOS phased release; report.'},
    {'id': 'store.ios_brake', 'phase': 'stores', 'kind': 'rollback', 'title': 'iOS crash brake',
     'does': 'app-review.yml vitals with brake: a crash spike (exit 3) pauses the phased release by itself.'},
    {'id': 'store.hotfix', 'phase': 'stores', 'kind': 'release', 'title': 'Hotfix after a halt',
     'does': 'The fix proven on dev, then to everyone: iOS submit with phased off (or complete); Play promote at '
             'rollout 1 (or complete).'},
    # Rollback
    {'id': 'rb.heroku', 'phase': 'rollback', 'kind': 'rollback', 'title': 'Heroku rollback',
     'does': 'Roll back to the release before this run\'s deploy, then check health and smoke.'},
    {'id': 'rb.db', 'phase': 'rollback', 'kind': 'rollback', 'lane': 'db', 'title': 'Database recovery',
     'does': 'After a bad Postgres upgrade: a new database on the old major, restore the fresh backup, promote.'},
    # Report
    {'id': 'stop.fix', 'phase': 'report', 'kind': 'step', 'title': 'Fix and prove again',
     'does': 'A red step or a finding: the fix on develop, then the steps it touches again on dev, until it can go '
             'to production.', 'fail': 'stop.report'},
    {'id': 'stop.report', 'phase': 'report', 'kind': 'stop', 'title': 'Stop: leave it on develop',
     'does': 'Only what truly can\'t be fixed in the run: nothing more is released for that part; the failing step, '
             'its evidence and why it can\'t be fixed now go into the report.'},
    {'id': 'report.owner', 'phase': 'report', 'kind': 'report', 'title': 'Weekly report',
     'does': 'Upgrades from → to, errors fixed, performance, what was released where (versions).'},
    {'id': 'report.record', 'phase': 'report', 'kind': 'report', 'title': 'Record the run',
     'does': 'manage.py maintenance record on dev and production (the Last run strip).'},
)

STEP_IDS = tuple(s['id'] for s in STEPS)
KIND_LABELS = {'step': '', 'gate': 'Gate', 'release': 'Reaches production', 'stop': 'Stop', 'rollback': 'Rollback',
               'report': 'Report'}


def flow():
    """The phases with their steps (main line and database branch apart), each step with its fail target's title."""
    titles = {s['id']: s['title'] for s in STEPS}
    out = []
    for key, title, about in PHASES:
        steps = [{**s, 'lane': s.get('lane', ''), 'fail_title': titles.get(s.get('fail', ''), ''),
                  'kind_label': KIND_LABELS[s['kind']]} for s in STEPS if s['phase'] == key]
        out.append({'key': key, 'title': title, 'about': about,
                    'main': [s for s in steps if not s['lane']], 'db': [s for s in steps if s['lane'] == 'db']})
    return out


def runbook_index():
    """The runbook's generated step index (Markdown): one line per phase with its step ids in order."""
    lines = []
    for n, p in enumerate(flow(), 1):
        ids = [f"`{s['id']}`" for s in p['main']]
        db = [f"`{s['id']}`" for s in p['db']]
        lines.append(f"{n}. **{p['title']}**: {' → '.join(ids)}" + (f" · branch: {' → '.join(db)}" if db else ''))
    return '\n'.join(lines)


def write_runbook_index(path=None):
    """Rewrite the block between the generated markers in docs/ops/weekly-maintenance.md; True when it changed."""
    import re
    from pathlib import Path

    from django.conf import settings
    path = Path(path or Path(settings.BASE_DIR) / 'docs' / 'ops' / 'weekly-maintenance.md')
    text = path.read_text()
    start, end = '<!-- generated:maintenance-steps -->', '<!-- /generated:maintenance-steps -->'
    new = re.sub(re.escape(start) + r'.*?' + re.escape(end), lambda m: f'{start}\n{runbook_index()}\n{end}', text,
                 flags=re.S)
    if new != text:
        path.write_text(new)
    return new != text


# ---------------------------------------------------------------------------
# Run record (the Last run strip)
# ---------------------------------------------------------------------------

STATUSES = ('ok', 'failed', 'partial', 'nothing')


def record(status, summary, released=''):
    """One finished weekly run as a JobRun (`maintenance:weekly`): ok / failed / partial (some parts held back) /
    nothing (nothing needed). The summary is the report's first line; released says what went where."""
    from django.utils import timezone

    from background.models import JobRun
    if status not in STATUSES:
        raise ValueError(f'status is one of {", ".join(STATUSES)}')
    now = timezone.now()
    label = {'ok': 'Released', 'failed': 'Failed', 'partial': 'Partly released', 'nothing': 'Nothing needed'}[status]
    detail = f'{label} · {summary.strip()}' + (f' · Released: {released.strip()}' if released.strip() else '')
    return JobRun.objects.create(name=RUN_NAME, key=RUN_NAME, trigger='session',
                                 status=JobRun.FAILED if status == 'failed' else JobRun.OK,
                                 started_at=now, finished_at=now, ms=0, detail=detail[:300])


def last_run():
    """The latest recorded run for the strip, or None."""
    from background.models import JobRun
    run = JobRun.objects.filter(name=RUN_NAME).order_by('-started_at').first()
    if run is None:
        return None
    return {'when': run.started_at, 'ok': run.status == JobRun.OK, 'detail': run.detail}


# ---------------------------------------------------------------------------
# Soak comparison (pure; tests_maintenance.py)
# ---------------------------------------------------------------------------

P95_FACTOR = 1.5     # a route regresses when its p95 is this much higher than the baseline's …
P95_MIN_MS = 150     # … and at least this many ms higher (noise on fast routes)
MIN_COUNT = 20       # routes with fewer requests in the window are not compared
SERVER_ERROR_RATE = 0.01  # more than 1 % 5xx on a route in the window is a regression when the baseline had less


def snapshot(since):
    """What `manage.py maintenance snapshot` prints: p95 per route and the error groups seen since `since`."""
    from diagnostics import query
    return {'since': since, 'routes': query.slow_routes({'since': since, 'limit': 500}),
            'errors': query.error_groups({'since': since, 'limit': 500})}


def snapshot_lines(snap):
    """A snapshot as JSON lines (Heroku cuts a log line at 10,000 bytes, so a one-off prints one object per line)."""
    import json
    yield json.dumps({'kind': 'since', 'since': str(snap['since'])})
    for r in snap['routes']:
        yield json.dumps({'kind': 'route', **{k: r.get(k) for k in ('method', 'route', 'count', 'client_errors',
                                                                     'server_errors', 'avg', 'p50', 'p95', 'max')}})
    for g in snap['errors']:
        yield json.dumps({'kind': 'error', **{k: g.get(k) for k in ('id', 'fingerprint', 'source', 'type', 'count',
                                                                     'first_seen', 'last_seen', 'status')},
                          'title': (g.get('title') or '')[:300]}, default=str)


def read_snapshot(text):
    """A snapshot from `snapshot` output: JSON lines (or one JSON object); lines that aren't JSON are skipped."""
    import json
    text = text.strip()
    if text.startswith('{') and '\n' not in text:
        data = json.loads(text)
        if 'routes' in data:
            return data
    snap = {'since': '', 'routes': [], 'errors': []}
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:  # Not logged: a stray log line in the one-off's output
            continue
        kind = row.pop('kind', '')
        if kind == 'since':
            snap['since'] = row.get('since', '')
        elif kind in ('route', 'error'):
            snap['routes' if kind == 'route' else 'errors'].append(row)
    return snap


def compare(baseline, window, window_start=None):
    """Regressions of a soak window against the baseline: error groups first seen in the window (or since
    `window_start`, an ISO time), 5xx above SERVER_ERROR_RATE and p95 regressions per route. [] = clean."""
    problems = []
    start = window_start or ''
    known = {g.get('fingerprint') for g in baseline.get('errors', [])}
    for g in window.get('errors', []):
        if g.get('fingerprint') not in known and (not start or (g.get('first_seen') or '') >= start):
            problems.append(f"new error group {g.get('id')}: {g.get('title') or g.get('type')} ({g.get('count')}×)")
    base = {(r['method'], r['route']): r for r in baseline.get('routes', [])}
    for r in window.get('routes', []):
        count = r.get('count') or 0
        if count < MIN_COUNT:
            continue
        b = base.get((r['method'], r['route']))
        rate = (r.get('server_errors') or 0) / count
        base_rate = ((b.get('server_errors') or 0) / b['count']) if b and b.get('count') else 0
        if rate > SERVER_ERROR_RATE and rate > base_rate:
            problems.append(f"{r['method']} {r['route']}: {rate:.1%} 5xx (baseline {base_rate:.1%})")
        if b and b.get('p95') and r.get('p95') and r['p95'] > b['p95'] * P95_FACTOR \
                and r['p95'] - b['p95'] >= P95_MIN_MS:
            problems.append(f"{r['method']} {r['route']}: p95 {r['p95']} ms (baseline {b['p95']} ms)")
    return problems


def selfcheck():
    """What an upgrade can break that the test suite can't see, checked on the deployed app (manage.py maintenance
    selfcheck, a one-off dyno after each deploy): versions, migrations all applied, the static manifest, the GeoIP
    files, the cache table, push credentials signing (APNs JWT, an FCM access token; nothing sent), an SMTP login
    to Mailgun (nothing sent), the Stripe key's mode for this server and the AI SDKs importing. Never prints a
    secret: names, versions, modes and counts only. [{name, ok, detail, required}]"""
    import platform

    import django
    from django.conf import settings

    from attnd import environment
    out = []

    def check(name, fn, required=True):
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001  Not logged: the check reports the failure as its result
            ok, detail = False, f'{type(exc).__name__}: {str(exc)[:160]}'
        out.append({'name': name, 'ok': bool(ok), 'detail': detail, 'required': required})

    def database():
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('SHOW server_version')
            return True, f'PostgreSQL {cursor.fetchone()[0]}'

    def migrations():
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        return not plan, f'{len(plan)} unapplied' if plan else 'all applied'

    def static_manifest():
        from django.contrib.staticfiles.storage import staticfiles_storage
        url = staticfiles_storage.url('design/site.css')  # the manifest storage raises when the file is missing
        return '.' in url.rsplit('/', 1)[-1], url

    def geoip():
        from attnd import geoip as G
        found = {kind: G._reader(kind) is not None for kind in G.KINDS}  # noqa: SLF001  (opens; no lookup)
        return all(found.values()), ', '.join(f"{k} {'loaded' if v else 'missing'}" for k, v in found.items())

    def cache():
        from django.core.cache import caches
        caches['default'].get('maintenance-selfcheck')
        return True, 'database cache table reachable'

    def apns():
        from events import push
        cfg = push._apns_config()  # noqa: SLF001
        if cfg is None:
            return False, 'APNs not configured'
        return bool(push._apns_token(cfg)), f"JWT signed for {cfg['host'].split('//')[1]}"  # noqa: SLF001

    def fcm():
        from events import push
        token, project = push._fcm_access_token()  # noqa: SLF001
        return bool(token), f'access token minted for {project}' if token else 'FCM not configured'

    def mail():
        from django.core.mail import get_connection
        if not getattr(settings, 'EMAIL_ENABLED', False):
            return False, 'email not configured'
        if settings.ACS_CONNECTION_STRING:
            from attnd import azure
            return azure.email_key_works(), 'Azure took the key (nothing sent)'
        connection = get_connection()
        connection.open()
        connection.close()
        return True, 'SMTP login ok (nothing sent)'

    def files():
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage
        name = default_storage.save('selfcheck/file.txt', ContentFile(b'selfcheck'))
        with default_storage.open(name) as stored:
            same = stored.read() == b'selfcheck'
        default_storage.delete(name)
        return same and not default_storage.exists(name), f'{settings.AZURE_STORAGE_ACCOUNT}: saved, read, deleted'

    def stripe_mode():
        key = getattr(settings, 'STRIPE_SECRET_KEY', '') or ''
        if not key:
            return True, 'no key (billing off)'
        live = '_live_' in key
        want_live = environment.is_production()
        return live == want_live, f"{'live' if live else 'test'} key on {environment.name()}"

    def sdks():
        import importlib
        names = ('anthropic', 'openai', 'stripe', 'httpx', 'google.auth', 'mcp', 'PIL', 'psycopg', 'jwt', 'cbor2')
        versions = []
        for name in names:
            module = importlib.import_module(name)
            versions.append(f"{name} {getattr(module, '__version__', '')}".strip())
        return True, ', '.join(versions)

    check('versions', lambda: (True, f'Python {platform.python_version()}, Django {django.get_version()}, '
                                     f'{environment.name()}'))
    check('database', database)
    check('migrations', migrations)
    check('static manifest', static_manifest)
    check('cache', cache)
    check('geoip', geoip, required=False)
    check('push: APNs', apns)
    check('push: FCM', fcm)
    provider = 'Azure' if settings.ACS_CONNECTION_STRING else 'Mailgun SMTP'
    check(f'email: {provider}', mail, required=environment.is_production())
    if settings.AZURE_STORAGE_ACCOUNT:
        check('files: Blob Storage', files)
    check('stripe key mode', stripe_mode)
    check('SDKs import', sdks)
    return out


def window_since(minutes):
    """The ISO start of a soak window of `minutes`, for snapshot --since."""
    from django.utils import timezone
    return (timezone.now() - timedelta(minutes=minutes)).isoformat(timespec='seconds')


# ---------------------------------------------------------------------------
# The component (Platform → Architecture → Maintenance, and as a chat / MCP card)
# ---------------------------------------------------------------------------

VIEW = 'platform_admin.view_architecture'


@component('maintenance_flow', 'Weekly maintenance', 'Superusers: the weekly maintenance flow, step by step, '
           'with its gates and the last run.',
           help='Every phase with its steps in order; gates with their red exit (stop and report, or roll back); the '
                'database / stack / Python branch beside the main line (dev first, then production); the rule at the '
                'top and the latest recorded run (Last run). The steps are the ones in docs/ops/weekly-maintenance.md.',
           ids=(), audience='superuser', permission=VIEW,
           page=lambda ids: reverse('platform:architecture_maintenance'))
def maintenance_flow(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(VIEW)):
        raise Http404
    last = last_run()
    if last:
        last = {**last, 'when': last['when'].strftime('%b %-d, %Y %H:%M UTC')}
    return {'name': 'Weekly maintenance', 'rule': RULE, 'phases': flow(), 'last': last,
            'url': reverse('platform:architecture_maintenance'),
            'runbook': 'docs/ops/weekly-maintenance.md'}
