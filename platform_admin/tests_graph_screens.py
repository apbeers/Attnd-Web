"""The platform graph's screens (docs/system/platform-graph.md → Screens): element ids and their annotations in the
apps, the capture join and its export, the Screens pages, and screens.json."""

import json
import tempfile
from pathlib import Path

from django.contrib.auth.models import Permission, User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from console.testing import TwoFactorClient
from platform_admin import graph as G
from platform_admin import graph_apps as A
from platform_admin import graph_screens as S

PAGES = [{'id': 'places', 'title': 'Places', 'tab': True, 'ios': {'screen': 'locations'}, 'hide': ['ghost']},
         {'id': 'place', 'title': 'A place', 'ios': {'screen': 'location'}},
         {'id': 'home', 'title': 'Home', 'tab': True, 'ios': {'screen': 'home'}}]

SWIFT = '''
struct PlacesView: View {
    let locations: [Location]
    var body: some View {
        List(locations) { location in
            Text(location.name)
                // graph: reads locations[].name
                // graph: navigates place
                .storyElement("places.row", when: location.id == locations.first?.id)
        }
    }
}

struct PlaceView: View {
    let sections: [Section]
    var body: some View {
        ForEach(sections) { section in
            // graph: reads locations[].context
            SectionView(section).storyElement("place.\\(section.type)")
        }
        Text("x").storyElement("Bad Id")
    }
}

struct RootView: View {
    var body: some View {
        // graph: element tabs
        // graph: navigates places, home
        TabView { }
        // graph: navigates nowhere
    }
}
'''

KOTLIN = '''
@Composable
fun PlacesScreen(places: List<EventLocation>) {
    LazyColumn {
        items(places) { place ->
            // graph: navigates place
            Box(Modifier.testTag("places.row")) { Text(place.name) }
        }
    }
}
'''


def _graph():
    g = G.Graph()
    for path in ('locations', 'locations[].name', 'locations[].context'):
        g.node(f'api:field:{path}')
    g.node('api:section:hours')
    return g


def _scan(repo, files):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    g = _graph()
    scan = A.AppScan(repo, root, g, pages=PAGES)
    scan.add_pages()
    scan.scan_screens()
    return g, scan, tmp


def _edges(g):
    return {(e['from'], e['to'], e['kind']) for e in g.edges.values()}


def _png(path, size=(100, 200)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', size, (200, 200, 200)).save(path)


class ElementScanTests(SimpleTestCase):
    def test_ios_tags_annotations_templates_and_declared_elements(self):
        g, scan, tmp = _scan('ios', {'Attnd/Places.swift': SWIFT})
        self.addCleanup(tmp.cleanup)
        edges = _edges(g)
        self.assertIn(('ios:screen:PlacesView', 'ios:element:places.row', 'contains'), edges)
        self.assertIn(('ios:element:places.row', 'api:field:locations[].name', 'reads'), edges)
        self.assertIn(('ios:element:places.row', 'ios:page:place', 'navigates'), edges)
        self.assertNotIn(('ios:screen:PlacesView', 'api:field:locations[].name', 'reads'), edges)  # the element's
        self.assertIn(('ios:element:tabs', 'ios:page:home', 'navigates'), edges)
        self.assertEqual(scan.templates[0]['prefix'], 'place.')
        self.assertEqual(scan.template_element('place.hours'), 'ios:element:place.hours')
        self.assertIn(('ios:element:place.hours', 'api:section:hours', 'renders'), _edges(g))
        self.assertIn(('ios:element:place.hours', 'api:field:locations[].context', 'reads'), _edges(g))
        self.assertIsNone(scan.template_element('other.thing'))
        problems = sorted(p['target'] for p in scan.annotation_problems)
        self.assertEqual(problems, ['Bad Id', 'nowhere'])
        self.assertEqual(g.problems(), [])

    def test_android_test_tags(self):
        g, _scan_, tmp = _scan('android', {'app/src/main/java/com/arcu/attnd/ui/PlacesScreen.kt': KOTLIN})
        self.addCleanup(tmp.cleanup)
        self.assertIn(('android:element:places.row', 'android:page:place', 'navigates'), _edges(g))
        self.assertIn(('android:screen:PlacesScreen', 'android:element:places.row', 'contains'), _edges(g))


class AttachTests(SimpleTestCase):
    def test_captures_join_the_graph_and_export_boxes(self):
        g, scan, tmp = _scan('ios', {'Attnd/Places.swift': SWIFT})
        self.addCleanup(tmp.cleanup)
        cap = Path(tmp.name) / 'capture' / 'ios'
        _png(cap / 'screens' / 'places.png')
        _png(cap / 'screens' / 'places.dark.png')
        (cap / 'screens' / 'places.elements.json').write_text(json.dumps([
            {'id': 'places.row', 'x': 0, 'y': 10, 'w': 100, 'h': 8.5},
            {'id': 'place.hours', 'x': 0, 'y': 30, 'w': 50, 'h': 10},
            {'id': 'ghost.thing', 'x': 1, 'y': 1, 'w': 2, 'h': 2},
            {'id': 'other.thing', 'x': 1, 'y': 1, 'w': 2, 'h': 2},
            {'id': 'broken', 'x': 'a'}]))
        (cap / 'capture.json').write_text(json.dumps({'app': 'ios', 'sha': 'f' * 40, 'run': 7}))
        out = Path(tmp.name) / 'out'
        plan = {'pages': PAGES, 'console': []}
        export = S.attach(g, 'ios', cap, plan, out, scan)
        self.assertEqual(export['source']['sha'], 'f' * 40)
        self.assertEqual([s['id'] for s in export['screens']], ['places'])
        self.assertEqual([p['id'] for p in export['not_captured']], ['place', 'home'])
        screen = export['screens'][0]
        self.assertEqual((screen['image'], screen['width'], screen['height']), ('ios/places.webp', 100, 200))
        self.assertTrue((out / 'ios' / 'places.webp').is_file())
        rows = {e['id']: e for e in screen['elements']}
        self.assertEqual(rows['places.row']['target'], 'place')
        self.assertEqual(rows['places.row']['node'], 'ios:element:places.row')
        self.assertEqual(rows['place.hours']['node'], 'ios:element:place.hours')  # from the template
        self.assertNotIn('ghost.thing', rows)  # the page hides ghost.* (a screen under a sheet)
        self.assertIsNone(rows['other.thing']['node'])
        self.assertEqual([u['id'] for u in export['unmatched']], ['other.thing'])
        edges = _edges(g)
        self.assertIn(('ios:page:places', 'ios:element:places.row', 'contains'), edges)
        self.assertIn(('ios:page:places', 'ios:page:place', 'navigates'), edges)  # through its row
        self.assertIn(('ios:page:places', 'ios:element:tabs', 'contains'), edges)  # a tab page
        self.assertNotIn('places', S.coverage(g, 'ios', export))
        self.assertIn('tabs', S.coverage(g, 'ios', export))
        self.assertEqual(g.problems(), [])

    def test_no_capture(self):
        g, scan, tmp = _scan('ios', {'Attnd/Places.swift': SWIFT})
        self.addCleanup(tmp.cleanup)
        export = S.attach(g, 'ios', None, {'pages': PAGES, 'console': []}, Path(tmp.name) / 'out', scan)
        self.assertEqual((export['screens'], export['source']), ([], {}))
        self.assertIn(('ios:page:places', 'ios:page:place', 'navigates'), _edges(g))  # from the code alone


class PlanTests(SimpleTestCase):
    def test_screens_json(self):
        plan = S.load_plan()
        ids = [p['id'] for p in plan['pages']]
        self.assertEqual(len(ids), len(set(ids)))
        for page in plan['pages']:
            self.assertRegex(page['id'], S.SCREEN_ID)
            for app in ('ios', 'android'):
                if app in page:
                    self.assertIn('screen', page[app], page['id'])
        console = [p['id'] for p in plan['console']]
        self.assertEqual(len(console), len(set(console)))
        for page in plan['console']:
            self.assertRegex(page['id'], S.SCREEN_ID)
            reverse(page['url'], kwargs=_url_kwargs(page['url']))


def _url_kwargs(name):
    """Dummy arguments for a console URL name (only checks the name exists)."""
    from django.urls import NoReverseMatch
    for kwargs in ({}, {'event_id': 1}, {'event_id': 1, 'location_id': 1}, {'event_id': 1, 'item_id': 1}):
        try:
            reverse(name, kwargs=kwargs)
            return kwargs
        except NoReverseMatch:  # Not logged: trying the next argument shape
            continue
    return {}


class ScreensPageTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.file = root / 'platform-graph.json'
        self.shots = root / 'platform-screens'
        g = G.Graph()
        g.node('ios:page:places', label='Places')
        g.node('ios:page:place', label='A place')
        g.node('ios:screen:PlacesView', repo='ios', path='Attnd/Places.swift')
        g.node('ios:element:places.row', repo='ios', path='Attnd/Places.swift', line=9)
        g.node('api:field:locations[].name')
        g.edge('ios:screen:PlacesView', 'ios:element:places.row', 'contains')
        g.edge('ios:element:places.row', 'api:field:locations[].name', 'reads')
        g.edge('ios:element:places.row', 'ios:page:place', 'navigates')
        screens = {'ios': {'source': {'sha': 'f' * 40, 'run': 7, 'captured': '2026-12-03'}, 'not_captured': [
            {'id': 'place', 'title': 'A place', 'reason': 'no capture'}], 'screens': [
            {'id': 'places', 'title': 'Places', 'node': 'ios:page:places', 'image': 'ios/places.webp', 'width': 100,
             'height': 200, 'elements': [{'id': 'places.row', 'x': 0, 'y': 10, 'w': 100, 'h': 8.5,
                                          'node': 'ios:element:places.row', 'target': 'place'}]}]}}
        self.file.write_text(json.dumps(g.to_dict({'generated': 'now', 'repos': {}, 'screens': screens})))
        _png(self.shots / 'ios' / 'places.png')
        S.write_image(self.shots / 'ios' / 'places.png', self.shots / 'ios' / 'places.webp', 640)
        self.admin = User.objects.create_superuser('screens-admin', 'sa@example.com', 'pw')
        self.client = TwoFactorClient()
        self.client.force_login(self.admin)

    def get(self, url, client=None):
        with override_settings(PLATFORM_GRAPH_FILE=str(self.file), PLATFORM_SCREENS_DIR=str(self.shots)):
            return (client or self.client).get(url, secure=True)

    def test_screens_page_boxes_each_element(self):
        r = self.get('/console/platform/architecture/screens/?app=ios&screen=places')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn('id="hs-places-row"', body)
        self.assertIn('--x: 0%; --y: 10%; --w: 100%; --h: 8.5%', body)
        self.assertIn('locations[].name', body)
        self.assertIn('?node=ios%3Aelement%3Aplaces.row', body)
        self.assertIn('A place', body)
        self.assertIn('ffffffffff', body)
        self.assertIn('No Android screenshots', self.get('/console/platform/architecture/screens/?app=android')
                      .content.decode())

    def test_image_and_json(self):
        r = self.get('/console/platform/architecture/screens/ios/places.webp')
        self.assertEqual((r.status_code, r['Content-Type']), (200, 'image/webp'))
        self.assertEqual(self.get('/console/platform/architecture/screens/ios/missing.webp').status_code, 404)
        self.assertEqual(self.get('/console/platform/architecture/screens/tv/places.webp').status_code, 404)
        data = self.get('/console/platform/architecture/elements.json').json()
        self.assertEqual(data['screens']['ios']['screens'][0]['elements'][0]['target'], 'place')

    def test_only_with_the_architecture_permission(self):
        staff = User.objects.create_user('screens-staff', 'ss@example.com', 'pw', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_platformsettings'))
        client = TwoFactorClient()
        client.force_login(staff)
        for url in ('/console/platform/architecture/screens/', '/console/platform/architecture/screens/ios/places.webp',
                    '/console/platform/architecture/elements.json'):
            self.assertIn(self.get(url, client).status_code, (302, 403, 404), url)
