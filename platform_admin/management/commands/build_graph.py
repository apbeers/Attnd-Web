"""Build the platform connection graph (docs/system/platform-graph.md): trace the server on the DEMO fixture in a
throwaway database, scan the apps, validate, write platform-graph.json.

    uv run python manage.py build_graph --apps ../Attnd-iOS ../Attnd-Android
    uv run python manage.py build_graph --out /tmp/platform-graph.json --keepdb
    uv run python manage.py build_graph --screens captures/   # + the screenshots (captures/ios, android, web)

CI (web.yml) runs it after the tests and ships the file with the deploy (scripts/ci/heroku_deploy.sh)."""

import datetime as dt
import io
import json
import time
import tomllib
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from platform_admin import graph as G
from platform_admin import graph_roots, graph_screens

ROOT = Path(settings.BASE_DIR)
GRAPH_EMAIL = 'platform-graph@example.com'
DUMMY_KEYS = ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'GOOGLE_PLACES_API_KEY', 'STRIPE_SECRET_KEY', 'INDEXNOW_KEY')


class Command(BaseCommand):
    help = 'Build platform-graph.json: the server traced on the DEMO fixture + the apps scanned.'

    def add_arguments(self, parser):
        parser.add_argument('--apps', nargs='*', default=None,
                            help='App checkouts to scan (default ../Attnd-iOS ../Attnd-Android when present)')
        parser.add_argument('--out', default=str(ROOT / G.FILE_NAME))
        parser.add_argument('--keepdb', action='store_true', help='Keep the throwaway test database between runs')
        parser.add_argument('--no-server', action='store_true', help='Skip tracing the server (apps and the contract '
                                                                     'only; for trying the scanners)')
        parser.add_argument('--screens', default='', help='Folder with the screen captures (ios/, android/, web/: the '
                                                          'screens-* artifacts) to join to the graph')
        parser.add_argument('--screens-out', default='', help='Where the screenshots go (default platform-screens/ '
                                                              'next to --out)')

    def handle(self, *args, **options):
        from django.test.runner import DiscoverRunner
        from django.test.utils import setup_test_environment, teardown_test_environment
        started = time.monotonic()
        apps = self._apps(options['apps'])
        setup_test_environment()
        runner = DiscoverRunner(verbosity=0, interactive=False, keepdb=options['keepdb'])
        old = runner.setup_databases()
        try:
            out_dir = Path(options['screens_out'] or Path(options['out']).resolve().parent / graph_screens.DIR_NAME)
            data = self.build(apps, trace_server=not options['no_server'], screens=options['screens'],
                              screens_out=out_dir)
        finally:
            runner.teardown_databases(old)
            teardown_test_environment()
        out = Path(options['out'])
        out.write_text(json.dumps(data, separators=(',', ':'), ensure_ascii=False))
        for line in G.summary_lines(data):
            self.stdout.write(line)
        self.stdout.write(f'wrote {out} ({out.stat().st_size // 1024} KB) in {time.monotonic() - started:.0f} s')

    def _apps(self, given):
        if given is None:
            given = [p for p in (ROOT.parent / 'Attnd-iOS', ROOT.parent / 'Attnd-Android') if p.exists()]
        apps = {}
        for p in given:
            path = Path(p).resolve()
            if (path / 'Attnd.xcodeproj').exists() or (path / 'Attnd').is_dir():
                apps['ios'] = path
            elif (path / 'app' / 'src').is_dir():
                apps['android'] = path
            else:
                raise CommandError(f'{p}: neither attnd-ios nor attnd-android')
        return apps

    def build(self, apps, trace_server=True, screens='', screens_out=None):
        from django.contrib.auth.models import User
        from django.core.management import call_command
        from django.db import connection

        from events.models import Event
        from platform_admin import graph_apps, graph_recorder, graph_server
        g = G.Graph()
        contract = json.loads((ROOT / 'contract' / 'v2.json').read_text())
        user = User.objects.filter(username='platform-graph').first() or User.objects.create_user(
            'platform-graph', GRAPH_EMAIL, 'pw', is_staff=True, is_superuser=True)
        event = Event.objects.filter(user=user).first()
        if event is None:  # (with --keepdb the fixture of the last run is still there)
            call_command('load_demo_event', '--owner', GRAPH_EMAIL, '--seed', '7', '--devices', '24',
                         stdout=io.StringIO())
            event = Event.objects.get(user=user)
        recorder = graph_recorder.Recorder()
        tracer = graph_server.ServerTracer(g, recorder, user, event, out=self.stdout.write)
        stats = {}
        if trace_server:
            from contextlib import ExitStack

            from django.test import override_settings
            keys = ExitStack()
            # Dummy keys so the code that calls an outside service tries to (and the refused call is recorded).
            dummies = {name: 'graph-dummy-key' for name in DUMMY_KEYS if not getattr(settings, name, '')}
            keys.enter_context(override_settings(**dummies))
            import logging
            logging.disable(logging.WARNING)  # the traced pages' and refused calls' log lines are noise here
            try:
                with connection.execute_wrapper(recorder), \
                        graph_recorder.guarded(recorder, db_hosts=[connection.settings_dict.get('HOST')]):
                    stats = tracer.run(contract)
                    self.mcp_tools(g, tracer, user)
            finally:
                logging.disable(logging.NOTSET)
                keys.close()
        else:
            tracer.models()
            tracer.externals()
            tracer.docs.add_nodes(g)
            self._contract_only(tracer, contract)
        matrix = self.catalogues(g, apps)
        app_data, coverage = {}, {'skipped': tracer.skipped}
        objects = graph_apps.object_keys(g)
        plan = graph_screens.load_plan()
        scans = {}
        for repo, path in sorted(apps.items()):
            docs = graph_server.Docs(path, repo)
            docs.add_nodes(g)
            scan = scans[repo] = graph_apps.AppScan(repo, path, g, docs, pages=plan['pages'])
            app_data[repo] = scan.run(objects, self._renderer_sources(repo, path))
            coverage[f'{repo}_unmatched'] = app_data[repo].pop('unmatched')
            coverage[f'{repo}_annotations'] = app_data[repo]['annotation_problems']
            self.stdout.write(f'  {repo}: {app_data[repo]["screens"]} screens, {len(app_data[repo]["models"])} model '
                              f'types matched, {len(coverage[f"{repo}_unmatched"])} unmatched')
        shots = self.screens(g, scans, plan, screens, screens_out, coverage)
        problems = g.problems()
        if problems:
            raise CommandError('the graph has dangling edges or unknown kinds:\n  ' + '\n  '.join(problems[:30]))
        repos = {'web': {'sha': graph_apps.git_sha(ROOT)}}
        for repo, info in app_data.items():
            repos[repo] = {'sha': info.pop('sha')}
            info['version'] = graph_apps.app_version(repo, apps[repo])
        data = g.to_dict({'generated': dt.datetime.now(dt.UTC).isoformat(timespec='seconds'), 'repos': repos,
                          'apps': app_data, 'matrix': matrix, 'coverage': coverage, 'stats': stats,
                          'screens': shots, 'production_commits': graph_apps.main_commits(ROOT)})
        data['roots'] = graph_roots.layout(data)  # the 3D layout, computed here so the browser never runs one
        return data

    def screens(self, g, scans, plan, folder, out_dir, coverage):
        """The captures joined to the graph (graph_screens.attach): {app: export}; the screenshots go to out_dir."""
        import shutil
        if out_dir is not None and Path(out_dir).is_dir():
            shutil.rmtree(out_dir)  # never a screenshot of an older capture next to this graph
        shots = {}
        for app in graph_screens.APPS:
            if app != 'web' and app not in scans:
                continue
            root = Path(folder) / app if folder else None
            export = graph_screens.attach(g, app, root, plan, out_dir, scans.get(app))
            if app != 'web':
                coverage[f'{app}_elements_without_box'] = graph_screens.coverage(g, app, export)
            coverage[f'{app}_boxes_unmatched'] = export.pop('unmatched')
            shots[app] = export
            boxes = sum(len(s['elements']) for s in export['screens'])
            mapped = sum(1 for s in export['screens'] for e in s['elements'] if e['node'])
            self.stdout.write(f"  screens {app}: {len(export['screens'])} captured, {boxes} element boxes "
                              f"({mapped} on graph nodes), source {(export['source'].get('sha') or 'none')[:10]}")
        return shots

    def _contract_only(self, tracer, contract):
        """--no-server: the API nodes from the contract (enough for the app scanners)."""
        from platform_admin import graph_server
        for key, fields in graph_server.contract_fields(contract).items():
            eid = graph_server.endpoint_for_response(key)
            tracer.g.node(eid, label=eid.split(':', 2)[2])
            prefix = graph_server.response_prefix(key)
            for path, kind in fields:
                fid = f'api:field:{prefix}{path}'
                tracer.g.node(fid, label=f'{prefix}{path}', type=kind)
                tracer.g.edge(eid, fid, 'contains')
        for push in contract.get('push', {}):
            tracer.g.node(f'api:push:{push}', label=push)

    def mcp_tools(self, g, tracer, user):
        """Every MCP tool: the registry's writes call their Ask Attnd action; the function reads (``@capability``)
        are run (read-only) and traced; the rest (read_page, list_events, cards…) are listed."""
        from agent import registry
        from mcp_server import service
        from platform_admin.graph_server import where
        writes = registry.registry()['writes']
        business_tools = {n: r.fn for n, r in registry.function_reads().items() if r.fn is not None}
        for d in service.tools(user):
            name = d['name']
            tid = f'mcp:tool:{name}'
            read_only = (d.get('annotations') or {}).get('readOnlyHint', True)
            if name in writes:
                tracer.code(tid, writes[name].view, label=name, summary=d['description'][:200], read_only=read_only)
                g.edge(tid, f'agent:action:{name}', 'calls', via='registry')
                continue
            if name in business_tools:
                path, line = where(business_tools[name])
                tracer.code(tid, path=path or 'agent/registry.py', line=line, label=name,
                            summary=d['description'][:200], read_only=read_only)
                with tracer.traced(tid) as found:
                    try:
                        registry.call_function(user, name, {})
                    except Exception as exc:  # Not logged: a tool that needs arguments is listed, not traced
                        found.errors.append(type(exc).__name__)
                continue
            tracer.code(tid, path='mcp_server/service.py', label=name, summary=d['description'][:200],
                        read_only=read_only)
            if name in ('read_page', 'list_pages'):
                g.edge(tid, 'web:view:console:home' if g.has('web:view:console:home') else tid, 'calls')

    def _renderer_sources(self, repo, path):
        cfg = tomllib.loads((ROOT / 'docs' / 'arch.toml').read_text())
        prefix = '../Attnd-iOS/' if repo == 'ios' else '../Attnd-Android/'
        out = {}
        for rule in cfg.get('rule', []):
            what = {'shared-section-types': 'sections', 'shared-block-types': 'blocks'}.get(rule.get('id'))
            if not what:
                continue
            for source in rule.get('sources', []):
                if source['file'].startswith(prefix):
                    out[what] = {**source, 'file': source['file'][len(prefix):], '_base': str(path)}
        return out

    def catalogues(self, g, apps):
        """The section and block types: the server's (events.layout.CATALOGUE, docs/shared/assistant.md §3) and each
        app's, for the components matrix; api:section / api:block nodes."""
        from events import layout
        from platform_admin import graph_apps
        cfg = tomllib.loads((ROOT / 'docs' / 'arch.toml').read_text())
        found = {'sections': {}, 'blocks': {}}
        for screen, types in layout.CATALOGUE.items():
            for t in types:
                found['sections'].setdefault(t, set()).add('server')
        for rule in cfg.get('rule', []):
            what = {'shared-section-types': 'sections', 'shared-block-types': 'blocks'}.get(rule.get('id'))
            if not what:
                continue
            for source in rule.get('sources', []):
                file = source['file']
                if file.startswith('../Attnd-iOS/'):
                    who, base = 'ios', apps.get('ios')
                    file = file[len('../Attnd-iOS/'):]
                elif file.startswith('../Attnd-Android/'):
                    who, base = 'android', apps.get('android')
                    file = file[len('../Attnd-Android/'):]
                else:
                    who, base = ('doc' if what == 'sections' else 'server'), ROOT
                if base is None:
                    continue
                for name in graph_apps.same_set(Path(base), {**source, 'file': file}):
                    found[what].setdefault(name, set()).add(who)
        docs = {'sections': 'docs/shared/screens.md', 'blocks': 'docs/shared/assistant.md'}
        matrix = {}
        for what, names in found.items():
            kind = 'section' if what == 'sections' else 'block'
            rows = []
            for name, where_ in sorted(names.items()):
                node = f'api:{kind}:{name}'
                g.node(node, label=name, repo='web', path=docs[what], doc=docs[what])
                g.edge(node, f'doc:{docs[what]}', 'described_by')
                if what == 'sections' and g.has('api:field:layout'):
                    g.edge('api:field:layout', node, 'contains')
                rows.append({'type': name, 'server': 'server' in where_ or 'doc' in where_,
                             'ios': 'ios' in where_, 'android': 'android' in where_})
            matrix[what] = rows
        return matrix
