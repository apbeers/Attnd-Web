"""The platform graph, phases 3 and 4 (docs/system/platform-graph.md → Roots, Releases, Deprecation): the 3D layout
and its payload, the Roots and Changes pages and their JSON, snapshots and their purge, the diff and its red flags,
the deprecation link, store_graph and the MCP tools' new modes."""

import gzip
import io
import json
import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from console.testing import TwoFactorClient
from platform_admin import graph as G
from platform_admin import graph_apps as A
from platform_admin import graph_history as H
from platform_admin import graph_roots as R
from platform_admin import graph_usage as U
from platform_admin.tests_graph import small_graph

SITE = 'https://graph.example.com'


def graph_dict(g=None, web='a' * 40, ios='b' * 40, android='c' * 40, main=(), versions=None, screens=None):
    g = g or small_graph()
    versions = versions or {'ios': '1.0.44', 'android': '1.0.224'}
    data = g.to_dict({'generated': '2026-12-03T12:00:00+00:00',
                      'repos': {'web': {'sha': web}, 'ios': {'sha': ios}, 'android': {'sha': android}},
                      'apps': {app: {'version': v} for app, v in versions.items()},
                      'production_commits': list(main), 'screens': screens or {}})
    data['roots'] = R.layout(data)
    return data


def without(g, node_id):
    """A copy of a Graph without one node (and its edges)."""
    out = G.Graph()
    for nid, n in g.nodes.items():
        if nid != node_id:
            out.nodes[nid] = dict(n)
    out.edges = {k: dict(e) for k, e in g.edges.items() if node_id not in k[:2]}
    return out


class LayoutTests(SimpleTestCase):
    def test_canopy_trunk_and_roots(self):
        data = graph_dict()
        roots = data['roots']
        index = {n['id']: i for i, n in enumerate(data['nodes'])}
        y = {nid: roots['xyz'][3 * i + 1] for nid, i in index.items()}
        self.assertEqual(len(roots['xyz']), 3 * len(data['nodes']))
        self.assertGreater(y['ios:screen:PlaceView'], y['ios:field:LocationContext.hours'])  # the canopy rises
        self.assertGreater(y['ios:field:LocationContext.hours'], y['api:field:locations[].context.hours'])
        self.assertLess(y['web:view:console:location_edit'], 0)  # the roots go down
        self.assertLess(y['db:column:events_location.context'], y['web:view:console:location_edit'])
        # the app field hangs from the API field it maps to; the MCP tool from its action
        parent = {nid: roots['parent'][i] for nid, i in index.items()}
        self.assertEqual(parent['ios:field:LocationContext.hours'], index['api:field:locations[].context.hours'])
        self.assertEqual(parent['mcp:tool:edit_location'], index['agent:action:edit_location'])
        self.assertEqual(R.layout(data), roots)  # deterministic

    def test_payload_is_compact_and_complete(self):
        data = graph_dict()
        p = R.payload(G.Loaded(data))
        self.assertEqual(len(p['nodes']['id']), len(data['nodes']))
        self.assertEqual(len(p['edges']), 3 * len(data['edges']))
        kinds = {k['id']: k for k in p['kinds']}
        self.assertEqual(p['filters'][kinds['db:column']['filter']]['id'], 'db')
        self.assertEqual(p['filters'][kinds['ios:screen']['filter']]['id'], 'ios')
        self.assertEqual(p['edge_kinds'], list(G.EDGE_KINDS))
        old = dict(data)
        del old['roots']  # a graph built before the layout: laid out on the fly
        self.assertEqual(R.payload(G.Loaded(old))['nodes']['xyz'], p['nodes']['xyz'])

    def test_app_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'Attnd.xcodeproj').mkdir()
            (root / 'Attnd.xcodeproj' / 'project.xcproj').write_text(
                '{"MARKETING_VERSION": "1.0.44", "x": {"MARKETING_VERSION": "1.0"}, "MARKETING_VERSION": "1.0.44"}')
            self.assertEqual(A.app_version('ios', root), '1.0.44')
            (root / 'version.properties').write_text('VERSION_CODE=224\n')
            self.assertEqual(A.app_version('android', root), '1.0.224')
            self.assertEqual(A.app_version('android', root / 'missing'), '')


@override_settings(SITE_URL=SITE)
class DiffTests(TestCase):
    def test_flags_removed_renamed_and_lost_fields(self):
        old = H.Side.from_graph(graph_dict())
        g = small_graph()
        g.node('ios:screen:Other', repo='ios')
        g.edge('ios:screen:Other', 'api:field:locations[].context.hours', 'reads')
        before = H.Side.from_graph(graph_dict(g))
        # the field renamed: same column, new key; PlaceView now reads nothing
        renamed = without(g, 'api:field:locations[].context.hours')
        renamed.node('api:field:locations[].context.opening_hours')
        renamed.edge('api:field:locations[].context.opening_hours', 'db:column:events_location.context', 'maps_to')
        after = H.Side.from_graph(graph_dict(renamed))
        d = H.diff(before, after)
        kinds = {(f['kind'], f['node']) for f in d['flags']}
        self.assertIn(('renamed', 'api:field:locations[].context.hours'), kinds)
        self.assertIn(('lost_field', 'ios:screen:Other'), kinds)
        self.assertIn(('lost_field', 'ios:screen:PlaceView'), kinds)  # through its model field
        self.assertEqual(d['counts']['nodes_added'], 1)
        self.assertEqual(d['counts']['nodes_removed'], 1)
        self.assertEqual(H.diff(old, old)['counts'], {'nodes_added': 0, 'nodes_removed': 0, 'edges_added': 0,
                                                      'edges_removed': 0, 'flags': 0})
        gone = H.diff(before, H.Side.from_graph(graph_dict(without(g, 'api:field:locations[].context.hours'))))
        self.assertIn('removed', [f['kind'] for f in gone['flags']])

    def test_store_keeps_the_last_ones_and_picks_the_previous_production_release(self):
        from platform_admin.models import GraphSnapshot
        now = timezone.now()
        for n in range(GraphSnapshot.KEEP + 3):
            H.store(graph_dict(web=f'{n:040d}'), now=now - timedelta(hours=100 - n))
        self.assertEqual(GraphSnapshot.objects.count(), GraphSnapshot.KEEP)
        self.assertFalse(GraphSnapshot.objects.filter(web_sha=f'{0:040d}').exists())
        again = H.store(graph_dict(web=f'{32:040d}'), now=now)  # the same commits again: one row, refreshed
        self.assertEqual(GraphSnapshot.objects.count(), GraphSnapshot.KEEP)
        self.assertEqual(again.deployed_at, now)
        snaps = H.snapshots()
        self.assertEqual(H.default_from('9' * 40, snaps, [f'{20:040d}', f'{19:040d}']).web_sha, f'{20:040d}')
        self.assertEqual(H.default_from(f'{32:040d}', snaps, []).web_sha, f'{31:040d}')
        side = H.snapshot_side(snaps[0])
        self.assertIn('api:field:locations[].context.hours', side.nodes)
        self.assertEqual(snaps[0].reads['ios'], ['api:field:locations[].context.hours'])


@override_settings(SITE_URL=SITE)
class UsageTests(TestCase):
    def setUp(self):
        from events.models import ApiRequestDay, Device
        now = timezone.now()
        for pk, platform, version in (('d1', 'ios', '1.0.40'), ('d2', 'ios', '1.0.44'), ('d3', 'android', '1.0.200'),
                                      ('ci-x', 'ios', '1.0.40')):
            Device.objects.create(id=pk, platform=platform, app_version=version, last_seen=now)
        Device.objects.create(id='old', platform='ios', app_version='1.0.30', last_seen=now - timedelta(days=60))
        ApiRequestDay.objects.create(day=now.date(), method='GET', route='/api/v2/events/{id}/bundle/',
                                     platform='ios', app_version='1.0.40', count=7)
        self.g = small_graph()
        self.g.node('api:endpoint:GET /api/v2/events/{id}/bundle/')
        self.g.edge('api:endpoint:GET /api/v2/events/{id}/bundle/', 'api:field:locations[].context.hours', 'contains')

    def loaded(self, g=None):
        return G.Loaded(graph_dict(g or self.g))

    def test_read_by_the_current_code_is_not_safe(self):
        u = U.usage(self.loaded(), 'api:field:locations[].context.hours')
        self.assertEqual(u['route'], '/api/v2/events/{id}/bundle/')
        ios = u['apps']['ios']
        self.assertEqual(ios['status'], 'reads')
        self.assertEqual(ios['devices'], 2)  # not the CI device, not the one last seen 60 days ago
        self.assertEqual(ios['requests'], 7)
        self.assertFalse(u['safe'])
        self.assertIn('Not safe', u['verdict'])
        self.assertIn('v2 contract', u['verdict'])

    def test_stopped_reading_counts_the_older_versions(self):
        g = small_graph()
        g.node('api:endpoint:GET /api/v2/events/{id}/bundle/')
        g.edge('api:endpoint:GET /api/v2/events/{id}/bundle/', 'api:field:locations[].context.hours', 'contains')
        earlier = timezone.now() - timedelta(days=3)
        H.store(graph_dict(g, web='1' * 40, versions={'ios': '1.0.40', 'android': '1.0.200'}), now=earlier)
        stopped = without(without(g, 'ios:field:LocationContext.hours'), 'ios:screen:PlaceView')
        H.store(graph_dict(stopped, web='2' * 40, versions={'ios': '1.0.44', 'android': '1.0.200'}))
        u = U.usage(self.loaded(stopped), 'api:field:locations[].context.hours')
        ios = u['apps']['ios']
        self.assertEqual(ios['status'], 'stopped')
        self.assertEqual(ios['min_version'], '1.0.44')
        self.assertEqual(ios['devices'], 1)  # d1 on 1.0.40
        self.assertEqual(ios['requests'], 7)
        self.assertFalse(u['safe'])
        from events.models import Device
        Device.objects.filter(app_version='1.0.40').delete()
        from events.models import ApiRequestDay
        ApiRequestDay.objects.all().delete()
        u = U.usage(self.loaded(stopped), 'api:field:locations[].context.hours')
        self.assertTrue(u['safe'], u)

    def test_mcp_deprecation_check_takes_a_node(self):
        from agent import registry
        admin = User.objects.create_superuser('dep-admin', 'da@example.com', 'pw')
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'g.json'
            file.write_text(json.dumps(graph_dict(self.g)))
            with override_settings(PLATFORM_GRAPH_FILE=str(file)):
                out = registry.call_function(admin, 'deprecation_check', {'node': 'api:field:locations[].context.hours'})
                self.assertFalse(out['safe'])
                self.assertEqual(out['apps']['ios']['status'], 'reads')
                both = registry.call_function(admin, 'deprecation_check', {'node': 'api:field:locations[].context.hours',
                                                                 'platform': 'ios', 'min_version': '1.0.44'})
                self.assertEqual(both['version_check']['devices']['below'], 1)
                self.assertIn('matches', registry.call_function(admin, 'deprecation_check', {'node': 'context hours'}))
        classic = registry.call_function(admin, 'deprecation_check', {'platform': 'ios', 'min_version': '1.0.44'})
        self.assertEqual(classic['devices']['below'], 1)


@override_settings(SITE_URL=SITE)
class ReleasePagesTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / 'platform-graph.json'
        g = small_graph()
        g.node('ios:element:places.row', repo='ios')
        g.edge('ios:screen:PlaceView', 'ios:element:places.row', 'contains')
        g.node('ios:screen:Legacy', repo='ios')  # still there, but no longer reads the legacy field
        screens = {'ios': {'source': {}, 'not_captured': [], 'screens': [
            {'id': 'locations', 'title': 'Places', 'node': 'ios:page:locations', 'image': 'ios/locations.webp',
             'width': 640, 'height': 1391, 'elements': [{'id': 'places.row', 'x': 1, 'y': 2, 'w': 90, 'h': 8,
                                                         'node': 'ios:element:places.row'}]}]}}
        self.current = graph_dict(g, web='f' * 40, screens=screens)
        self.file.write_text(json.dumps(self.current))
        previous_g = small_graph()
        previous_g.node('api:field:locations[].legacy')
        previous_g.node('ios:screen:Legacy', repo='ios')
        previous_g.edge('ios:screen:Legacy', 'api:field:locations[].legacy', 'reads')
        self.prev = H.store(graph_dict(previous_g, web='e' * 40, main=['e' * 40]),
                            now=timezone.now() - timedelta(days=1))
        self.admin = User.objects.create_superuser('rel-admin', 'ra@example.com', 'pw')
        self.client = TwoFactorClient()
        self.client.force_login(self.admin)

    def get(self, url, client=None, **extra):
        with override_settings(PLATFORM_GRAPH_FILE=str(self.file)):
            return (client or self.client).get(url, secure=True, **extra)

    def test_roots_page_and_json(self):
        r = self.get('/console/platform/architecture/roots/')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn('data-roots', body)
        self.assertIn('platform_admin/roots', body)
        self.assertIn('data-roots-fallback', body)  # the no-WebGL link to the 2D Trace
        self.assertIn('/console/platform/architecture/trace/', body)
        self.assertIn('data-usage=', body)  # superusers see usage
        self.assertNotIn('onclick', body)
        r = self.get('/console/platform/architecture/roots.json', HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(r['Content-Encoding'], 'gzip')
        data = json.loads(gzip.decompress(r.content))
        self.assertEqual(len(data['nodes']['id']), len(self.current['nodes']))
        plain = json.loads(self.get('/console/platform/architecture/roots.json').content)
        self.assertEqual(plain['nodes']['xyz'], self.current['roots']['xyz'])
        i = plain['nodes']['id'].index('ios:element:places.row')
        self.assertEqual(plain['shots'][str(i)], ['ios', 'locations', 'places.row'])

    def test_changes_page_flags_and_overlay(self):
        r = self.get('/console/platform/architecture/changes/')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn('locations[].legacy', body)
        self.assertIn('graph-flag', body)
        self.assertIn('Legacy no longer reads', body)
        data = self.get('/console/platform/architecture/changes.json').json()
        self.assertEqual(data['from']['ref'], str(self.prev.pk))
        self.assertIn('api:field:locations[].legacy', [x['id'] for x in data['removed']])
        self.assertIn('ios:element:places.row', data['added'])
        self.assertIn('ios:screen:Legacy', data['flagged'])
        explicit = self.get(f'/console/platform/architecture/changes/?from={self.prev.pk}&to=current')
        self.assertContains(explicit, 'locations[].legacy')
        self.assertContains(self.get('/console/platform/architecture/changes/?from=99999'), 'no longer kept')

    def test_usage_on_the_trace_page_and_json(self):
        r = self.get('/console/platform/architecture/trace/?node=api:field:locations[].context.hours')
        self.assertContains(r, 'Who still reads it')
        self.assertContains(r, 'Not safe to remove')
        self.assertContains(r, 'See it in Roots 3D')
        u = self.get('/console/platform/architecture/usage.json?node=api:field:locations[].context.hours').json()
        self.assertEqual(u['apps']['ios']['status'], 'reads')
        shot = self.get('/console/platform/architecture/trace/?node=ios:element:places.row')
        self.assertContains(shot, 'screen=locations#hs-places-row')

    def test_only_with_the_architecture_permission(self):
        staff = User.objects.create_user('rel-staff', 'rs@example.com', 'pw', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_platformsettings'))
        client = TwoFactorClient()
        client.force_login(staff)
        for url in ('roots/', 'roots.json', 'changes/', 'changes.json', 'usage.json?node=x'):
            self.assertIn(self.get('/console/platform/architecture/' + url, client).status_code, (302, 403, 404), url)
        arch = User.objects.create_user('rel-arch', 'rx@example.com', 'pw', is_staff=True)
        arch.user_permissions.add(Permission.objects.get(codename='view_architecture'))
        client.force_login(arch)
        self.assertEqual(self.get('/console/platform/architecture/roots/', client).status_code, 200)
        self.assertNotContains(self.get('/console/platform/architecture/roots/', client), 'data-usage=')
        self.assertEqual(self.get('/console/platform/architecture/usage.json?node=x', client).status_code, 404)

    def test_mcp_trace_diff_mode_and_screens(self):
        from agent import registry
        with override_settings(PLATFORM_GRAPH_FILE=str(self.file)):
            out = registry.call_function(self.admin, 'trace', {'node': 'ios:screen:Legacy', 'mode': 'diff'})
            self.assertEqual(out['status'], 'changed')
            self.assertEqual(out['reads'], {'before': ['api:field:locations[].legacy'], 'after': []})
            self.assertEqual(out['flags'][0]['kind'], 'lost_field')
            self.assertTrue(out['releases'])
            whole = registry.call_function(self.admin, 'trace', {'mode': 'diff'})
            self.assertEqual(whole['counts']['nodes_removed'], 1)
            self.assertIn('flags', whole)
            paths = registry.call_function(self.admin, 'trace', {'node': 'ios:screen:PlaceView', 'depth': 1})
            self.assertEqual(paths['screens'][0]['element'], 'places.row')
            self.assertEqual(paths['screens'][0]['box']['w'], 90)
            self.assertIn('#hs-places-row', paths['screens'][0]['url'])
            node = registry.call_function(self.admin, 'trace', {'node': 'ios:element:places.row', 'depth': 1})
            self.assertEqual(node['node']['screen']['screen'], 'locations')

    def test_store_graph_command_never_fails(self):
        from platform_admin.models import GraphSnapshot
        out = io.StringIO()
        call_command('store_graph', '--file', str(self.file), stdout=out)
        self.assertIn('stored', out.getvalue())
        self.assertTrue(GraphSnapshot.objects.filter(web_sha='f' * 40).exists())
        out = io.StringIO()
        call_command('store_graph', '--file', str(Path(self.tmp.name) / 'missing.json'), stdout=out)
        self.assertIn('nothing stored', out.getvalue())
        bad = Path(self.tmp.name) / 'bad.json'
        bad.write_text('{not json')
        out = io.StringIO()
        call_command('store_graph', '--file', str(bad), stdout=out)
        self.assertIn('unreadable', out.getvalue())
