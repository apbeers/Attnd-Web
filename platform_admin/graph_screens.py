"""The platform graph's screens (docs/system/platform-graph.md → Screens): real screenshots of the apps' main screens
and of console pages, with the boxes of their elements, joined to the graph.

The captures come from the apps' store-screenshots.yml (`screens: true`, artifacts `screens-ios` / `screens-android`)
and web.yml's console capture (`screens-web`), the newest successful ones, which CI puts in one folder:

    <dir>/ios/**/<page>.png + <page>.elements.json + capture.json ({app, sha, run, captured})
    <dir>/android/…   <dir>/web/…

`attach()` makes the page and element nodes and edges (`<app>:page:<id>` contains `<app>:element:<id>`; an element
that navigates makes its page navigate too), writes a smaller copy of each screenshot (WebP) next to the graph and
returns the export the views and later tools read: per app its source commit and, per screen, the image, its size and
the elements with their box in percent of the image, their graph node and the screen they navigate to.
"""

import json
import re
from pathlib import Path

PLAN = Path(__file__).with_name('screens.json')
APPS = ('ios', 'android', 'web')
IMAGE_WIDTH = {'ios': 640, 'android': 640, 'web': 1440}
DIR_NAME = 'platform-screens'
SCREEN_ID = re.compile(r'^[a-z][a-z0-9-]{0,59}$')


def load_plan():
    return json.loads(PLAN.read_text(encoding='utf-8'))


def path():
    """Where the deployed screenshots are (next to platform-graph.json)."""
    from django.conf import settings
    return Path(getattr(settings, 'PLATFORM_SCREENS_DIR', '') or Path(settings.BASE_DIR) / DIR_NAME)


def captures(root):
    """{page id: (png, elements json or None)} under one app's capture folder (any depth), light images only."""
    found = {}
    if not root or not Path(root).is_dir():
        return found
    for png in sorted(Path(root).rglob('*.png')):
        if png.name.endswith('.dark.png'):
            continue
        boxes = png.with_name(png.stem + '.elements.json')
        found.setdefault(png.stem, (png, boxes if boxes.exists() else None))
    return found


def source(root):
    """The capture's capture.json ({app, sha, run, captured}), or {}."""
    for f in sorted(Path(root).rglob('capture.json')) if root and Path(root).is_dir() else []:
        try:
            return json.loads(f.read_text(encoding='utf-8'))
        except ValueError:  # Not logged: a broken capture.json; the views say the source is unknown
            return {}
    return {}


def read_boxes(file):
    if file is None:
        return []
    try:
        rows = json.loads(Path(file).read_text(encoding='utf-8'))
    except ValueError:  # Not logged: a broken elements file counts as no boxes (coverage lists the screen)
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        try:
            box = {k: round(float(r[k]), 2) for k in ('x', 'y', 'w', 'h')}
        except (KeyError, TypeError, ValueError):  # Not logged: a malformed row is skipped
            continue
        if isinstance(r.get('id'), str) and box['w'] > 0 and box['h'] > 0:
            out.append({'id': r['id'], **box})
    return out


def write_image(png, dest, width):
    """A smaller WebP copy of the screenshot at `dest`; returns its (width, height)."""
    from PIL import Image
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(png) as im:
        im = im.convert('RGB')
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.LANCZOS)
        im.save(dest, 'WEBP', quality=80, method=6)
        return im.width, im.height


def _targets(g, node_id):
    """The pages a node navigates to (a graph.Graph being built)."""
    return sorted(b for (a, b, k) in g.edges if a == node_id and k == 'navigates')


def attach(g, app, root, plan, out_dir, scan=None):
    """Join one app's (or the console's) captures to the graph `g` (a graph.Graph being built). `scan` is the app's
    AppScan (its element templates); returns the export for this app (see the module doc)."""
    from platform_admin.graph_apps import element_id, page_id
    found = captures(root)
    export = {'source': source(root), 'screens': [], 'not_captured': [], 'unmatched': []}
    pages = plan['console'] if app == 'web' else plan['pages']
    for page in pages:
        if app == 'web':
            node = next((n['id'] for n in g.nodes.values() if n['kind'] == 'web:page'
                         and n.get('url_name') == page['url']), None)
        else:
            node = page_id(app, page['id'])
            if not page.get(app):
                continue  # a navigation target only (no capture)
        if page['id'] not in found or node is None:
            export['not_captured'].append({'id': page['id'], 'title': page.get('title', ''),
                                           'reason': 'no console page node' if node is None else 'no capture'})
            continue
        png, boxes_file = found[page['id']]
        rel = f"{app}/{page['id']}.webp"
        width, height = write_image(png, Path(out_dir) / rel, IMAGE_WIDTH[app])
        elements = []
        seen = set()
        hidden = tuple(f'{prefix}.' for prefix in page.get('hide', []))
        for box in read_boxes(boxes_file):
            if box['id'] in seen or (hidden and box['id'].startswith(hidden)):
                continue
            seen.add(box['id'])
            if app == 'web':
                nid = f"web:component:{box['id'].removeprefix('component:')}"
            else:
                nid = element_id(app, box['id'])
                if not g.has(nid) and scan is not None:
                    nid = scan.template_element(box['id']) or nid
            if not g.has(nid):
                export['unmatched'].append({'screen': page['id'], 'id': box['id'],
                                            'reason': 'no element with this id in the code'})
                nid = None
            else:
                g.edge(node, nid, 'renders' if app == 'web' else 'contains', via='capture')
            targets = [t for t in (_targets(g, nid) if nid else []) if t.startswith(f'{app}:page:')]
            elements.append({**box, 'node': nid, 'target': targets[0].split(':', 2)[2] if targets else None})
        # Larger boxes first: the smaller ones sit on top of them (and are drawn last).
        elements.sort(key=lambda e: -(e['w'] * e['h']))
        export['screens'].append({'id': page['id'], 'title': page.get('title', ''), 'node': node, 'image': rel,
                                  'width': width, 'height': height, 'elements': elements})
        g.node(node, image=rel)
    if app != 'web':
        _page_navigation(g, app, plan, export)
    return export


def _page_navigation(g, app, plan, export):
    """Every element sits on the page its id starts with (`schedule.row` on `schedule`; the tab bar on every tab page),
    captured or not; a page navigates where its elements navigate."""
    from platform_admin.graph_apps import page_id
    pages = {p['id']: p for p in plan['pages'] if g.has(page_id(app, p['id']))}
    for n in [n for n in g.nodes.values() if n['kind'] == f'{app}:element']:
        name = n['id'].split(':', 2)[2]
        if name == 'tabs':
            homes = [pid for pid, p in pages.items() if p.get('tab')]
        else:
            homes = [pid for pid in [name.split('.', 1)[0]] if pid in pages]
        for pid in homes:
            g.edge(page_id(app, pid), n['id'], 'contains', via='id')
    members = {}
    for (a, b, kind) in list(g.edges):
        if kind == 'contains' and a.startswith(f'{app}:page:') and b.startswith(f'{app}:element:'):
            members.setdefault(a, set()).add(b)
    for node, elements in members.items():
        for nid in sorted(elements):
            for target in _targets(g, nid):
                if target != node:
                    g.edge(node, target, 'navigates', via='element', detail=nid.split(':', 2)[2])


def coverage(g, app, export):
    """Element nodes of the app with no box on any captured screen (their screen wasn't captured, or the view isn't on
    it in screenshot mode)."""
    boxed = {e['node'] for s in export.get('screens', []) for e in s['elements'] if e.get('node')}
    return sorted(n['id'].split(':', 2)[2] for n in g.nodes.values()
                  if n['kind'] == f'{app}:element' and n['id'] not in boxed)
