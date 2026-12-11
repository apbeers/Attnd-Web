"""The platform connection graph (docs/system/platform-graph.md): the SQL recorder, bundle field provenance, the app
scanners on small fixtures, validation and trace, the Platform pages and the MCP tool."""

import json
import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import Permission, User
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from console.testing import TwoFactorClient
from platform_admin import graph as G
from platform_admin import graph_apps as A
from platform_admin import graph_recorder as R
from platform_admin import graph_server as S


class SqlParsingTests(SimpleTestCase):
    def test_select_with_join_and_alias(self):
        reads, writes = R.parse_sql(
            'SELECT "events_location"."id", "events_location"."name", T3."title" FROM "events_location" '
            'INNER JOIN "events_scheduleditem" T3 ON ("events_location"."id" = T3."location_id") '
            'WHERE "events_location"."event_id" = %s')
        self.assertEqual(writes, set())
        self.assertIn(('events_location', 'name'), reads)
        self.assertIn(('events_location', 'event_id'), reads)
        self.assertIn(('events_scheduleditem', 'title'), reads)
        self.assertIn(('events_scheduleditem', 'location_id'), reads)

    def test_count_reads_the_table(self):
        reads, _ = R.parse_sql('SELECT COUNT(*) AS "__count" FROM "events_device"')
        self.assertEqual(reads, {('events_device', None)})

    def test_insert_update_delete(self):
        _, writes = R.parse_sql('INSERT INTO "events_location" ("event_id", "name") VALUES (%s, %s) '
                                'RETURNING "events_location"."id"')
        self.assertEqual(writes, {('events_location', 'event_id'), ('events_location', 'name')})
        reads, writes = R.parse_sql('UPDATE "events_event" SET "content_version" = ("events_event"."content_version" '
                                    '+ %s), "name" = %s WHERE "events_event"."id" = %s')
        self.assertEqual(writes, {('events_event', 'content_version'), ('events_event', 'name')})
        self.assertIn(('events_event', 'id'), reads)
        _, writes = R.parse_sql('DELETE FROM "events_notification" WHERE "events_notification"."id" IN (%s)')
        self.assertEqual(writes, {('events_notification', None)})

    def test_control_statements_are_ignored(self):
        self.assertEqual(R.parse_sql('SAVEPOINT "s1_x"'), (set(), set()))
        self.assertEqual(R.parse_sql('RELEASE SAVEPOINT "s1_x"'), (set(), set()))


def _event(name='Graph Fair'):
    from events.models import Event, Location
    user = User.objects.create_user('graph-owner', 'go@example.com', 'pw')
    start = timezone.now() + timedelta(hours=2)
    event = Event.objects.create(name=name, event_code='GRAPH', start_time=start, end_time=start + timedelta(hours=6),
                                 timezone='America/Chicago', user=user, latitude=32.75, longitude=-97.33)
    Location.objects.create(event=event, user=user, name='Stage', category='Stage', latitude=32.751,
                            longitude=-97.331, context={'hours': '9-5', 'about': 'Big'})
    Location.objects.create(event=event, user=user, name='Tacos', category='Food', latitude=32.752,
                            longitude=-97.332)
    return user, event


class RecorderTests(TestCase):
    def test_records_columns_per_node(self):
        from events.models import Location
        _user, event = _event()
        recorder = R.Recorder()
        with connection.execute_wrapper(recorder):
            with recorder.on('web:view:test'):
                list(Location.objects.filter(event=event).values_list('name', flat=True))
                Location.objects.filter(event=event, name='Stage').update(category='Main')
            list(Location.objects.all())  # outside any node: not recorded
        found = recorder.found['web:view:test']
        self.assertIn(('events_location', 'name'), found.reads)
        self.assertIn(('events_location', 'event_id'), found.reads)
        self.assertIn(('events_location', 'category'), found.writes)
        self.assertEqual(set(recorder.found), {'web:view:test'})

    def test_outgoing_connections_are_refused_and_recorded(self):
        import urllib.request
        recorder = R.Recorder()
        with R.guarded(recorder, db_hosts=[connection.settings_dict.get('HOST')]):
            with recorder.on('job:test'):
                with self.assertRaises(OSError):
                    urllib.request.urlopen('https://places.googleapis.com/v1/places:searchText', timeout=1)
        self.assertIn('places.googleapis.com', recorder.found['job:test'].hosts)


class BundleProvenanceTests(TestCase):
    def test_known_bundle_keys_map_to_their_columns(self):
        user, event = _event()
        user.is_superuser = user.is_staff = True
        user.save()
        g = G.Graph()
        tracer = S.ServerTracer(g, R.Recorder(), user, event)
        tracer.models()
        tracer.bundle_provenance()

        def columns(field):
            return {e['to'] for e in g.edges.values() if e['from'] == f'api:field:{field}' and e['kind'] == 'maps_to'}
        self.assertIn('db:column:events_location.name', columns('locations[].name'))
        self.assertIn('db:column:events_location.context', columns('locations[].context.hours'))
        self.assertIn('db:column:events_event.name', columns('event.name'))
        # A column that hides rows filters the list rather than feeding a value.
        hidden = [e for e in g.edges.values() if e['to'] == 'db:column:events_location.hidden']
        self.assertTrue(any(e['from'] == 'api:field:locations' and e.get('detail') == 'filters' for e in hidden))

    def test_diff_tells_filters_orders_and_values_apart(self):
        base = {'locations': [{'name': 'A'}, {'name': 'B'}], 'event': {'name': 'X'}}
        flat, lists = S._flatten(base)
        self.assertEqual(S._diff(base, flat, lists, {'locations': [{'name': 'A'}], 'event': {'name': 'X'}}),
                         [('locations', 'filters')])
        self.assertEqual(S._diff(base, flat, lists, {'locations': [{'name': 'B'}, {'name': 'A'}],
                                                     'event': {'name': 'X'}}), [('locations', 'orders')])
        self.assertEqual(S._diff(base, flat, lists, {'locations': [{'name': 'A'}, {'name': 'B'}],
                                                     'event': {'name': 'Xzq9'}}), [('event.name', 'value')])


SWIFT = '''
struct Location: Identifiable {
    var id: Int
    var name: String
    var openHours: String = ""
    var context: LocationContext? = nil
}

extension Location: Decodable {
    private enum CodingKeys: String, CodingKey {
        case id, name, context
        case openHours = "hours"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        name = c.lenient(String.self, .name) ?? ""
        openHours = c.lenient(String.self, .openHours) ?? ""
    }
}

struct PlaceView: View {
    let location: Location
    var body: some View {
        Text(location.name)
        Text(location.openHours)
    }
}

struct HoursLine: View {
    // graph: reads locations[].context.hours
    let hours: String
    var body: some View { Text(hours) }
}

struct BrokenLine: View {
    // graph: reads locations[].nope
    var body: some View { Text("x") }
}
'''

KOTLIN_DTO = '''
@Serializable
data class LocationDto(
    val id: Int? = null,
    val name: String? = null,
    @SerialName("hours") val openHours: String? = null,
)
'''
KOTLIN_MAPPER = '''
object ApiMapper {
    fun location(dto: LocationDto?): EventLocation? {
        dto ?: return null
        return EventLocation(
            id = dto.id ?: 0,
            name = dto.name.orEmpty(),
            hours = dto.openHours.orEmpty(),
        )
    }
}
'''
KOTLIN_SCREEN = '''
@Composable
fun PlaceScreen(place: EventLocation) {
    Text(place.name)
    Text(place.hours)
}
'''


def _contract_graph():
    g = G.Graph()
    g.node('api:endpoint:GET /api/v2/events/{id}/bundle/')
    for path in ('locations', 'locations[].id', 'locations[].name', 'locations[].hours', 'locations[].context',
                 'locations[].context.hours', 'event', 'event.name', 'event.id'):
        g.node(f'api:field:{path}')
    return g


class AppScannerTests(SimpleTestCase):
    def test_swift_models_views_and_annotations(self):
        models = A.swift_models(SWIFT)
        owner, cases, props, _pos = models[0]
        self.assertEqual(owner, 'Location')
        self.assertEqual(cases['openHours'], 'hours')
        self.assertEqual(props['openHours'], 'openHours')
        self.assertEqual([v[0] for v in A.swift_views(SWIFT)], ['PlaceView', 'HoursLine', 'BrokenLine'])
        self.assertEqual([(k, t) for _l, k, t in A.annotations(SWIFT)],
                         [('reads', 'locations[].context.hours'), ('reads', 'locations[].nope')])

    def test_kotlin_dtos_and_mappers(self):
        name, keys, _ = A.kotlin_dtos(KOTLIN_DTO)[0]
        self.assertEqual((name, keys), ('LocationDto', {'id': 'id', 'name': 'name', 'openHours': 'hours'}))
        domain, props, dto = A.kotlin_mappers(KOTLIN_MAPPER, {'LocationDto'})[0]
        self.assertEqual((domain, dto), ('EventLocation', 'LocationDto'))
        self.assertEqual(props['hours'], ['openHours'])

    def test_best_objects_picks_the_matching_object(self):
        objects = A.object_keys(_contract_graph())
        self.assertEqual(A.best_objects({'id', 'name', 'hours'}, objects), ['locations[]'])
        self.assertEqual(A.best_objects({'unknown', 'other'}, objects), [])

    def _scan(self, repo, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
        g = _contract_graph()
        scan = A.AppScan(repo, root, g)
        scan.scan_models(A.object_keys(g))
        scan.scan_screens()
        return g, scan

    def test_ios_scan_maps_fields_and_screens(self):
        g, scan = self._scan('ios', {'Attnd/Models.swift': SWIFT})
        edges = {(e['from'], e['to'], e['kind']) for e in g.edges.values()}
        self.assertIn(('ios:field:Location.openHours', 'api:field:locations[].hours', 'maps_to'), edges)
        self.assertIn(('ios:screen:PlaceView', 'ios:field:Location.openHours', 'reads'), edges)
        self.assertIn(('ios:screen:HoursLine', 'api:field:locations[].context.hours', 'reads'), edges)
        self.assertEqual([p['target'] for p in scan.annotation_problems], ['locations[].nope'])
        self.assertEqual(g.problems(), [])

    def test_android_scan_follows_domain_to_dto_to_api(self):
        base = 'app/src/main/java/com/arcu/attnd/'
        g, _scan = self._scan('android', {base + 'data/api/ApiDtos.kt': KOTLIN_DTO,
                                          base + 'data/api/ApiMapper.kt': KOTLIN_MAPPER,
                                          base + 'ui/screens/PlaceScreen.kt': KOTLIN_SCREEN})
        edges = {(e['from'], e['to'], e['kind']) for e in g.edges.values()}
        self.assertIn(('android:field:LocationDto.openHours', 'api:field:locations[].hours', 'maps_to'), edges)
        self.assertIn(('android:field:EventLocation.hours', 'android:field:LocationDto.openHours', 'maps_to'), edges)
        self.assertIn(('android:screen:PlaceScreen', 'android:field:EventLocation.hours', 'reads'), edges)


class GraphTests(SimpleTestCase):
    def test_validation_finds_dangling_edges(self):
        g = G.Graph()
        g.node('db:column:events_location.name')
        g.edge('api:field:locations[].name', 'db:column:events_location.name', 'maps_to')
        self.assertEqual(len(g.problems()), 1)
        g.node('api:field:locations[].name')
        self.assertEqual(g.problems(), [])
        self.assertEqual(g.counts()['nodes'], {'api:field': 1, 'db:column': 1})
        with self.assertRaises(ValueError):
            g.edge('a:b:c', 'd:e:f', 'likes')

    def test_kinds(self):
        self.assertEqual(G.kind_of('web:view:console:location_edit'), 'web:view')
        self.assertEqual(G.kind_of('api:endpoint:GET /api/v2/events/{id}/bundle/'), 'api:endpoint')
        self.assertEqual(G.kind_of('job:ingest'), 'job')
        self.assertEqual(G.kind_of('doc:docs/web/console.md'), 'doc')


def small_graph():
    """iOS screen → iOS field → API field ← column ← view ← page / action ← MCP tool; the view also reads a column."""
    g = G.Graph()
    for node in ('ios:screen:PlaceView', 'ios:field:LocationContext.hours', 'api:field:locations[].context.hours',
                 'db:column:events_location.context', 'db:column:auth_user.email', 'web:view:console:location_edit',
                 'web:page:/console/events/{id}/locations/{location_id}/', 'agent:action:edit_location',
                 'mcp:tool:edit_location', 'doc:docs/web/console.md'):
        g.node(node, repo='web', path='console/views_events.py')
    g.edge('ios:screen:PlaceView', 'ios:field:LocationContext.hours', 'reads')
    g.edge('ios:field:LocationContext.hours', 'api:field:locations[].context.hours', 'maps_to')
    g.edge('api:field:locations[].context.hours', 'db:column:events_location.context', 'maps_to')
    g.edge('web:view:console:location_edit', 'db:column:events_location.context', 'writes')
    g.edge('web:view:console:location_edit', 'db:column:auth_user.email', 'reads')
    g.edge('web:page:/console/events/{id}/locations/{location_id}/', 'web:view:console:location_edit', 'calls')
    g.edge('agent:action:edit_location', 'web:view:console:location_edit', 'calls')
    g.edge('mcp:tool:edit_location', 'agent:action:edit_location', 'calls')
    g.edge('web:view:console:location_edit', 'doc:docs/web/console.md', 'described_by')
    return g


class TraceTests(SimpleTestCase):
    def test_trace_from_the_screen_to_the_column_and_the_console(self):
        g = G.Loaded(small_graph().to_dict({'generated': 'now', 'repos': {}}))
        t = G.trace(g, 'api:field:locations[].context.hours', depth=4)
        up = [i for lv in t['up'] for i in lv]
        self.assertEqual(t['up'][0], ['db:column:events_location.context'])
        self.assertIn('web:view:console:location_edit', up)
        self.assertIn('web:page:/console/events/{id}/locations/{location_id}/', up)
        self.assertIn('mcp:tool:edit_location', up)
        self.assertNotIn('db:column:auth_user.email', up)  # past the writer only who runs it is followed
        self.assertEqual(t['down'], [['ios:field:LocationContext.hours'], ['ios:screen:PlaceView']])
        only_calls = G.trace(g, 'web:view:console:location_edit', depth=2, kinds=['calls'])
        self.assertEqual(only_calls['down'], [])

    def test_search_and_tool(self):
        g = G.Loaded(small_graph().to_dict())
        self.assertEqual(G.search(g, 'location_edit')[0]['id'], 'web:view:console:location_edit')
        self.assertEqual(G.search(g, 'api:field:locations[].context.hours')[0]['kind'], 'api:field')


class GraphPageTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / 'platform-graph.json'
        data = small_graph().to_dict({'generated': '2026-12-02T12:00:00+00:00', 'repos': {
            'web': {'sha': 'a' * 40}, 'ios': {'sha': 'b' * 40}, 'android': {'sha': 'c' * 40}},
            'apps': {'ios': {'label': 'iOS', 'layers': [{'name': 'views', 'files': [
                {'path': 'Attnd/LocationsView.swift', 'about': 'Places'}]}], 'layer_edges': [],
                'arch': {'rules': [{'id': 'no-print', 'severity': 'error', 'area': 'conventions', 'count': 0}]},
                'storage': [{'key': 'pref.server', 'file': 'Attnd/Preferences.swift', 'line': 3}],
                'dependencies': [{'name': 'SwiftUI', 'detail': '20 files'}]}},
            'matrix': {'sections': [{'type': 'hours', 'server': True, 'ios': True, 'android': True}], 'blocks': []},
            'coverage': {'skipped': []}})
        self.file.write_text(json.dumps(data))
        self.admin = User.objects.create_superuser('graph-admin', 'ga@example.com', 'pw')
        self.client = TwoFactorClient()
        self.client.force_login(self.admin)

    def get(self, url, client=None):
        with override_settings(PLATFORM_GRAPH_FILE=str(self.file)):
            return (client or self.client).get(url, secure=True)

    def test_trace_page_draws_the_paths(self):
        r = self.get('/console/platform/architecture/trace/?node=api:field:locations[].context.hours&depth=3')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn('graph-svg', body)
        self.assertIn('events_location.context', body)
        self.assertIn('console:location_edit', body)
        self.assertIn('https://github.com/apbeers/Attnd-Web/blob/develop/console/views_events.py', body)
        self.assertIn('attnd-ios bbbbbbbbbb', body)

    def test_search_lists_matches(self):
        body = self.get('/console/platform/architecture/trace/?q=location').content.decode()
        self.assertIn('match', body)
        self.assertIn('?node=agent%3Aaction%3Aedit_location', body)

    def test_app_tabs_and_json(self):
        r = self.get('/console/platform/architecture/ios/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'pref.server')
        self.assertContains(r, 'no-print')
        self.assertContains(self.get('/console/platform/architecture/android/'), 'without the android app')
        data = self.get('/console/platform/architecture/trace.json?node=mcp:tool:edit_location&depth=2').json()
        self.assertEqual(data['node']['id'], 'mcp:tool:edit_location')
        self.assertEqual(data['downstream'][0][0]['id'], 'agent:action:edit_location')

    def test_no_graph_says_so(self):
        with override_settings(PLATFORM_GRAPH_FILE=str(Path(self.tmp.name) / 'missing.json')):
            r = self.client.get('/console/platform/architecture/trace/', secure=True)
        self.assertContains(r, 'No platform graph on this server yet')

    def test_only_with_the_architecture_permission(self):
        staff = User.objects.create_user('graph-staff', 'gs@example.com', 'pw', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_platformsettings'))
        client = TwoFactorClient()
        client.force_login(staff)
        for url in ('/console/platform/architecture/trace/', '/console/platform/architecture/ios/',
                    '/console/platform/architecture/android/', '/console/platform/architecture/trace.json'):
            self.assertIn(self.get(url, client).status_code, (302, 403, 404), url)

    def test_mcp_trace_tool(self):
        from agent import registry
        names = [d['name'] for d in registry.function_definitions(self.admin)]
        self.assertIn('trace', names)
        with override_settings(PLATFORM_GRAPH_FILE=str(self.file)):
            out = registry.call_function(self.admin, 'trace', {'node': 'api:field:locations[].context.hours', 'depth': 2})
            self.assertEqual(out['downstream'][0][0]['id'], 'ios:field:LocationContext.hours')
            matches = registry.call_function(self.admin, 'trace', {'search': 'location'})
            self.assertIn('matches', matches)
        organizer = User.objects.create_user('graph-org', 'org@example.com', 'pw')
        self.assertNotIn('trace', [d['name'] for d in registry.function_definitions(organizer)])
