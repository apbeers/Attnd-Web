"""The apps' part of the platform graph, scanned from their sources (standard library only; docs/system/platform-graph.md
→ How the apps are scanned). For attnd-ios and attnd-android checked out next to attnd-web:

* model fields: iOS `CodingKeys` (and the `prop = c.lenient(…, .key)` lines that fill each property), Android
  `@Serializable` DTOs (`@SerialName` or the property name) and ApiMapper's DTO → domain model arguments; each struct is
  matched to the contract snapshot's object with the most keys in common → `maps_to` api:field;
* the API client's paths → `calls` api:endpoint; push types the app handles;
* screens (SwiftUI `View` structs, top-level `@Composable` functions under ui/) → the model properties they read
  (`.hours` in the screen's code where the file names the model type) → `reads`;
* `// graph: reads locations[].hours` annotations where a scan can't be sure (the graph-annotations rule warns about
  ones that point at nothing);
* screen elements (docs/system/platform-graph.md → Screens): the ids screenshot mode reports boxes for (iOS
  `.storyElement("schedule.row")`, Android `testTag("schedule.row")`; `home.\\(section.type)` / `"home.${…}"` are
  templates for one element per section type) and `// graph: element <id>` for one without a tag; the `// graph:` lines
  right above a tag (or on its line, or right below an `element` line) belong to that element, `navigates <page>` among
  them (the pages of platform_admin/screens.json);
* the section and block renderers, stored keys, dependencies, layers and import edges, files with their files.md
  descriptions and the app's own architecture check status, for the iOS and Android tabs.
"""

import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ANNOTATION = re.compile(r'//\s*graph:\s*(reads|writes|calls|renders|maps_to|navigates|element)\s+(.+?)\s*(?:\*/)?$',
                        re.M)
EDGE_FOR_ANNOTATION = {'reads': 'reads', 'writes': 'writes', 'calls': 'calls', 'renders': 'renders',
                       'maps_to': 'maps_to', 'navigates': 'navigates'}
# A screen element's id where screenshot mode reports its box: iOS `.storyElement("…")` (also `, when: …`), Android
# `testTag("…")`. An interpolated id (`"home.\(section.type)"`, `"home.${section.type}"`) is a template: one element
# per section type, `home.<type>` renders api:section:<type>.
ELEMENT_TAG = {'ios': re.compile(r'\.storyElement\(\s*"([^"]+)"'), 'android': re.compile(r'\btestTag\(\s*"([^"]+)"')}
TEMPLATE = re.compile(r'^([a-z][\w-]*\.)(?:\\\(|\$\{)')
ELEMENT_ID = re.compile(r'^[a-z][a-z0-9-]*(?:\.[A-Za-z0-9_-]+)*$')
IGNORED_PROPS = {'id'}  # every model has one: a screen reading `.id` says nothing about which field it shows

APPS = {
    'ios': {'label': 'iOS', 'sources': ['Attnd', 'AttndWidgets'], 'ext': '.swift',
            'api_client': ['Attnd/APIClient.swift']},
    'android': {'label': 'Android', 'sources': ['app/src/main/java/com/arcu/attnd'], 'ext': '.kt',
                'api_client': ['app/src/main/java/com/arcu/attnd/data/api/AttndApi.kt']},
}
ANDROID_BASE = 'app/src/main/java/com/arcu/attnd/'


def annotations(text):
    """[(line, edge kind, target)] of the `// graph: <kind> <target>[, <target>…]` comments in a source file."""
    out = []
    for m in ANNOTATION.finditer(text):
        line = text.count('\n', 0, m.start()) + 1
        for target in re.split(r'\s*,\s*', m.group(2)):
            if target:
                out.append((line, m.group(1), target))
    return out


def page_id(repo, page):
    return f'{repo}:page:{page}'


def element_id(repo, element):
    return f'{repo}:element:{element}'


def annotation_target(target):
    """A node id from an annotation target: a full id (`api:field:…`, `db:column:…`) or a bare API key path."""
    return target if re.match(r'^[a-z]+:[a-z]+:', target) or target.startswith(('ext:', 'job:', 'doc:')) \
        else f'api:field:{target}'


def git_sha(root):
    try:
        return subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                              timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):  # Not logged: a copy without git; the graph says "unknown"
        return ''


def main_commits(root, limit=500):
    """The newest commits on origin/main (what production runs), newest first; [] when that ref isn't fetched. The
    Changes view takes the previous production release from these (graph_history.default_from)."""
    try:
        out = subprocess.run(['git', '-C', str(root), 'rev-list', f'--max-count={limit}', 'origin/main'],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):  # Not logged: a copy without git; no release marks
        return []
    return out.stdout.split() if out.returncode == 0 else []


_MARKETING = re.compile(r'"MARKETING_VERSION"\s*[:=]\s*"?([0-9][0-9.]*)')
_CODE = re.compile(r'^VERSION_CODE\s*=\s*(\d+)', re.M)


def app_version(repo, root):
    """The app version the scanned code builds as (best effort): iOS the most common MARKETING_VERSION of the
    project; Android `1.0.<VERSION_CODE>` from version.properties (CI may pass another code; app/build.gradle)."""
    root = Path(root)
    try:
        if repo == 'ios':
            found = []
            for proj in (p for p in root.glob('*.xcodeproj/project.*') if p.is_file()):
                found += _MARKETING.findall(proj.read_text(errors='replace'))
            return max(set(found), key=found.count) if found else ''
        match = _CODE.search((root / 'version.properties').read_text())
        return f'1.0.{match[1]}' if match else ''
    except OSError:  # Not logged: no project file in this checkout; the graph has no version for the app
        return ''


def object_keys(graph):
    """{object path: set of keys} of the contract's response objects, from the api:field nodes
    (`locations[]` → {name, hours, …}; '' = the bundle's top level; `nearby:results[]`…)."""
    objects = defaultdict(set)
    for node_id in graph.nodes:
        if not node_id.startswith('api:field:'):
            continue
        path = node_id[len('api:field:'):]
        prefix = ''
        if ':' in path:
            prefix, path = path.split(':', 1)
            prefix += ':'
        if '.' in path:
            parent, key = path.rsplit('.', 1)
        else:
            parent, key = '', path
        objects[prefix + parent].add(key)
        # a list of objects: `locations` holds `locations[]`
    return objects


def best_objects(keys, objects):
    """The contract objects with the most of these keys in common (≥ 60 % of the struct's keys, ≥ 2 keys or all of a
    one-key struct); ties within 5 % all count (Event is the bundle's `event` and lookup's `event`)."""
    keys = set(keys)
    if not keys:
        return []
    scored = []
    for path, have in objects.items():
        common = len(keys & have)
        if common < min(2, len(keys)):
            continue
        score = common / len(keys)
        if score >= 0.6:
            scored.append((score, common, path))
    if not scored:
        return []
    top = max(s for s, _, _ in scored)
    return sorted(p for s, _, p in scored if s >= top - 0.05)


def field_path(obj_path, key):
    if obj_path.endswith(':'):
        return obj_path + key
    if ':' in obj_path:
        prefix, rest = obj_path.split(':', 1)
        return f'{prefix}:{rest}.{key}' if rest else f'{prefix}:{key}'
    return f'{obj_path}.{key}' if obj_path else key


def line_of(text, pos):
    return text.count('\n', 0, pos) + 1


# ---------------------------------------------------------------------------
# Swift
# ---------------------------------------------------------------------------

SWIFT_DECL = re.compile(r'^[ \t]*(?:(?:public|private|fileprivate|internal|final|indirect|nonisolated|@MainActor)\s+)*'
                        r'(struct|class|enum|extension|actor|protocol)\s+(\w+)', re.M)
CODING_KEYS = re.compile(r'enum\s+CodingKeys\s*:\s*String\s*,\s*CodingKey\s*\{(.*?)\}', re.S)
SWIFT_VIEW = re.compile(r'^([ \t]*)(?:(?:public|private|fileprivate|internal)\s+)?struct\s+(\w+)\s*(?:<[^>]*>)?\s*:'
                        r'[^{\n]*\bView\b', re.M)
SWIFT_TOP = re.compile(r'^(?:(?:public|private|fileprivate|internal|final|@MainActor)\s+)*'
                       r'(?:struct|class|enum|extension|actor|protocol|func)\b|^// MARK', re.M)
ASSIGN = re.compile(r'^\s*(?:let\s+|var\s+)?(?:self\.)?(\w+)\s*=\s*(.+)$', re.M)


def swift_models(text):
    """[(type, {case: raw key}, {case: property}, position)] for every CodingKeys enum in a Swift file."""
    decls = [(m.start(), m.group(1), m.group(2)) for m in SWIFT_DECL.finditer(text) if m.group(2) != 'CodingKeys']
    out = []
    for m in CODING_KEYS.finditer(text):
        owner = None
        for pos, kind, name in decls:
            if pos < m.start() and kind in ('struct', 'class', 'extension', 'actor'):
                owner = name
        if owner is None:
            continue
        cases = {}
        for chunk in re.findall(r'case\s+([^\n]+)', m.group(1)):
            for item in chunk.split(','):
                item = item.strip()
                mm = re.match(r'^(\w+)(?:\s*=\s*"([^"]*)")?', item)
                if mm:
                    cases[mm.group(1)] = mm.group(2) or mm.group(1)
        nxt = [p for p, _, _ in decls if p > m.end()]
        body = text[m.end():min(nxt) if nxt else len(text)]
        props = {}
        for a in ASSIGN.finditer(body):
            for case in re.findall(r'\.(\w+)\b', a.group(2)):
                if case in cases and case not in props and a.group(1) not in ('c', 'container', 'let', 'var'):
                    props[case] = a.group(1)
        out.append((owner, cases, {c: props.get(c, c) for c in cases}, m.start()))
    return out


def swift_views(text):
    """[(view name, start, end)]: each SwiftUI View struct to the next top-level declaration."""
    tops = [m.start() for m in SWIFT_TOP.finditer(text)]
    out = []
    for m in SWIFT_VIEW.finditer(text):
        start = m.start()
        nested = len(m.group(1)) > 0
        if nested:
            nxt = [p.start() for p in SWIFT_VIEW.finditer(text) if p.start() > start]
            ends = [p for p in tops if p > start] + nxt
        else:
            ends = [p for p in tops if p > start]
        out.append((m.group(2), start, min(ends) if ends else len(text)))
    return out


# ---------------------------------------------------------------------------
# Kotlin
# ---------------------------------------------------------------------------

KT_DTO = re.compile(r'@Serializable\s*(?:\n\s*)?(?:internal\s+)?data class (\w+)\s*\((.*?)\n\)', re.S)
KT_PARAM = re.compile(r'(?:@SerialName\("([^"]+)"\)\s*)?val\s+(\w+)\s*:')
KT_MAPPER_FUN = re.compile(r'^\s*(?:private\s+|internal\s+)?fun\s+(?:\w+\.)?(\w+)\s*\(([^)]*)\)', re.M)
KT_COMPOSABLE = re.compile(r'^@Composable\s*\n(?:@\w+(?:\([^)]*\))?\s*\n)*(?:private\s+|internal\s+)?fun\s+(?:\w+\.)?'
                           r'([A-Z]\w*)\s*\(', re.M)
KT_TOP = re.compile(r'^(?:@Composable|(?:private\s+|internal\s+)?(?:fun|class|object|data class|enum class|'
                    r'sealed|val|private val|interface)\b)', re.M)
KT_CLASS = re.compile(r'^(?:@\w+\s*\n)*(?:data\s+|sealed\s+|enum\s+)?class\s+(\w+)\s*\((.*?)\n\)', re.M | re.S)


def kotlin_dtos(text):
    out = []
    for m in KT_DTO.finditer(text):
        keys = {}
        for p in KT_PARAM.finditer(m.group(2)):
            keys[p.group(2)] = p.group(1) or p.group(2)
        out.append((m.group(1), keys, m.start()))
    return out


def kotlin_mappers(text, dto_names):
    """[(domain type, {domain prop: [dto prop…]}, dto type)] from ApiMapper-style functions taking a DTO."""
    funs = list(KT_MAPPER_FUN.finditer(text))
    out = []
    for i, m in enumerate(funs):
        dto = next((t for t in re.findall(r':\s*(\w+)\??', m.group(2)) if t in dto_names), None)
        if dto is None:
            continue
        param = (re.match(r'\s*(\w+)\s*:', m.group(2)) or re.match('', '')).group(1) if ':' in m.group(2) else 'dto'
        body = text[m.end():funs[i + 1].start() if i + 1 < len(funs) else len(text)]
        domain = re.search(r'(?:return|=)\s+([A-Z]\w*)\s*\(', body)
        if domain is None:
            continue
        props = {}
        for a in re.finditer(r'^\s+(\w+)\s*=\s*(.+?),?\s*$', body, re.M):
            used = re.findall(rf'\b{re.escape(param)}\.(\w+)', a.group(2))
            if used:
                props.setdefault(a.group(1), []).extend(u for u in used if u not in props.get(a.group(1), []))
        out.append((domain.group(1), props, dto))
    return out


def kotlin_json_mappers(text):
    """[(domain type, {domain prop: JSON key})] from functions that read raw JSON (`hours = o.text("hours")`)."""
    funs = list(KT_MAPPER_FUN.finditer(text))
    out = []
    for i, m in enumerate(funs):
        body = text[m.end():funs[i + 1].start() if i + 1 < len(funs) else len(text)]
        domain = re.search(r'return\s+([A-Z]\w*)\s*\(', body)
        if domain is None:
            continue
        props = {}
        for a in re.finditer(r'^\s+(\w+)\s*=\s*[^\n]*?"([a-z_]+)"', body, re.M):
            props.setdefault(a.group(1), a.group(2))
        if props:
            out.append((domain.group(1), props))
    return out


def property_types(text, swift):
    """{type: {property: type it names}} (`var context: LocationContext?`, `val context: LocationContext?`)."""
    out = defaultdict(dict)
    if swift:
        decls = [(m.start(), m.group(2)) for m in SWIFT_DECL.finditer(text) if m.group(1) in ('struct', 'class')]
        for i, (pos, name) in enumerate(decls):
            body = text[pos:decls[i + 1][0] if i + 1 < len(decls) else len(text)]
            for p in re.finditer(r'^\s+(?:var|let)\s+(\w+)\s*:\s*\[?([A-Z]\w*)', body, re.M):
                out[name].setdefault(p.group(1), p.group(2))
    else:
        for m in KT_CLASS.finditer(text):
            for p in re.finditer(r'val\s+(\w+)\s*:\s*(?:List<|Map<\w+,\s*)?([A-Z]\w*)', m.group(2)):
                out[m.group(1)].setdefault(p.group(1), p.group(2))
    return out


def kotlin_composables(text):
    tops = [m.start() for m in KT_TOP.finditer(text)]
    out = []
    for m in KT_COMPOSABLE.finditer(text):
        ends = [p for p in tops if p > m.end()]
        out.append((m.group(1), m.start(), min(ends) if ends else len(text)))
    return out


def same_set(root, source):
    """Names a same_set source of docs/arch.toml reads (file, start, end, pattern), from `root`."""
    path = (root / source['file']).resolve()
    if not path.exists():
        return []
    text = path.read_text(encoding='utf-8', errors='replace')
    start = re.search(source['start'], text, re.M) if source.get('start') else None
    text = text[start.end():] if start else text
    end = re.search(source['end'], text, re.M) if source.get('end') else None
    text = text[:end.start()] if end else text
    return sorted(set(re.findall(source['pattern'], text, re.M)))


# ---------------------------------------------------------------------------
# The scan
# ---------------------------------------------------------------------------

class AppScan:
    def __init__(self, repo, root, graph, docs=None, pages=None):
        self.repo, self.root, self.g = repo, Path(root), graph
        self.cfg = APPS[repo]
        self.docs = docs
        self.pages = pages or []  # platform_admin/screens.json's pages
        self.templates = []  # element id templates (`home.\\(section.type)`): prefix, screen, path, line
        self.unmatched = []
        self.notes = []
        self.files = {}  # rel path -> text
        for src in self.cfg['sources']:
            for p in sorted((self.root / src).rglob('*' + self.cfg['ext'])):
                self.files[p.relative_to(self.root).as_posix()] = p.read_text(encoding='utf-8', errors='replace')
        self.models = {}  # type -> {prop: field node id}
        self.annotation_problems = []

    def nid(self, kind, name):
        return f'{self.repo}:{kind}:{name}'

    def file_node(self, rel):
        fid = self.nid('file', rel)
        if not self.g.has(fid):
            doc = self.docs.owner(rel) if self.docs else ''
            self.g.node(fid, label=rel.rsplit('/', 1)[-1], repo=self.repo, path=rel, doc=doc,
                        layer_name=self.layer_of(rel), doc_repo=self.repo)
            if doc:
                self.g.edge(fid, self.docs.doc_id(doc), 'described_by')
        return fid

    # -- layers -----------------------------------------------------------------------------------------------

    PURE_IOS = None

    def layer_of(self, rel):
        name = rel.rsplit('/', 1)[-1]
        if self.repo == 'android':
            sub = rel[len(ANDROID_BASE):] if rel.startswith(ANDROID_BASE) else rel
            parts = sub.split('/')
            if len(parts) == 1:
                return 'app'
            if parts[0] == 'data' and len(parts) > 2:
                return 'data/' + parts[1]
            return parts[0]
        if rel.startswith('AttndWidgets/'):
            return 'widgets'
        if name in ('APIClient.swift', 'Models.swift', 'AttestationManager.swift'):
            return 'api'
        if name in ('AppState.swift', 'PlanStore.swift', 'Preferences.swift', 'KeychainHelper.swift',
                    'ImageStore.swift', 'AppHandover.swift'):
            return 'state'
        if self.PURE_IOS and rel in self.PURE_IOS:
            return 'logic'
        if SWIFT_VIEW.search(self.files.get(rel, '')):
            return 'views'
        return 'system'

    # -- models -----------------------------------------------------------------------------------------------

    def scan_models(self, objects):
        if self.repo == 'ios':
            self.PURE_IOS = set(self._pure_ios())
            for rel, text in self.files.items():
                for owner, cases, props, pos in swift_models(text):
                    self._map_model(owner, {props[c]: raw for c, raw in cases.items()}, rel, line_of(text, pos), objects)
        else:
            dto_names = set()
            for rel, text in self.files.items():
                for name, keys, pos in kotlin_dtos(text):
                    dto_names.add(name)
                    self._map_model(name, keys, rel, line_of(text, pos), objects)
            for rel, text in self.files.items():
                if '/data/api/' not in rel:
                    continue
                for domain, keys in kotlin_json_mappers(text):
                    if domain not in self.models:
                        self._map_model(domain, keys, rel, 1, objects)
                for domain, props, dto in kotlin_mappers(text, dto_names):
                    for prop, dto_props in props.items():
                        fid = self.nid('field', f'{domain}.{prop}')
                        targets = [self.models.get(dto, {}).get(p) for p in dto_props]
                        targets = [t for t in targets if t]
                        if not targets:
                            continue
                        self.g.node(fid, label=f'{domain}.{prop}', repo=self.repo, path=rel, model=domain)
                        self.g.edge(self.file_node(rel), fid, 'contains')
                        for t in targets:
                            self.g.edge(fid, t, 'maps_to', via='scan')
                        self.models.setdefault(domain, {})[prop] = fid

    def _pure_ios(self):
        arch = self.root / 'docs' / 'arch.toml'
        if not arch.exists():
            return []
        import tomllib
        cfg = tomllib.loads(arch.read_text())
        for rule in cfg.get('rule', []):
            if rule.get('id') == 'pure-logic-imports':
                return rule.get('paths', [])
        return []

    def _map_model(self, owner, prop_keys, rel, line, objects):
        """prop_keys: {property: JSON key}."""
        matches = best_objects(prop_keys.values(), objects)
        if not matches:
            self.unmatched.append({'type': owner, 'file': rel, 'line': line, 'keys': sorted(prop_keys.values()),
                                   'reason': 'no response object of the contract has these keys (a request body, a '
                                             'stored type or a server-side object the sample leaves empty)'})
            return
        file_id = self.file_node(rel)
        for prop, key in sorted(prop_keys.items()):
            targets = [field_path(o, key) for o in matches if key in objects[o]]
            if not targets:
                self.unmatched.append({'type': owner, 'file': rel, 'line': line, 'keys': [key],
                                       'reason': f'key not in {", ".join(matches)[:80]}'})
                continue
            fid = self.nid('field', f'{owner}.{prop}')
            self.g.node(fid, label=f'{owner}.{prop}', repo=self.repo, path=rel, line=line, model=owner, json_key=key)
            self.g.edge(file_id, fid, 'contains')
            for t in targets:
                if self.g.has(f'api:field:{t}'):
                    self.g.edge(fid, f'api:field:{t}', 'maps_to', via='scan')
            self.models.setdefault(owner, {})[prop] = fid

    # -- screens ------------------------------------------------------------------------------------------------

    def model_closure(self, text):
        """The model types a file uses: the ones it names, then the types of their properties (a view that names
        Location reads `location.context.hours` of LocationContext too)."""
        used = {t for t in self.models if re.search(rf'\b{re.escape(t)}\b', text)}
        for t in list(self.prop_types):
            if re.search(rf'\b{re.escape(t)}\b', text):
                used.add(t)
        todo = list(used)
        while todo:
            t = todo.pop()
            for _prop, sub in self.prop_types.get(t, {}).items():
                if sub not in used and (sub in self.models or sub in self.prop_types):
                    used.add(sub)
                    todo.append(sub)
        return [t for t in used if t in self.models]

    def scan_screens(self):
        self.prop_types = {}
        for text in self.files.values():
            for t, props in property_types(text, self.repo == 'ios').items():
                self.prop_types.setdefault(t, {}).update(props)
        screens = 0
        regions_by_file = {}
        for rel, text in self.files.items():
            if self.repo == 'ios':
                regions = swift_views(text)
            else:
                regions = kotlin_composables(text) if '/ui/' in rel else []
            placed = []  # (start, end, screen id)
            if regions:
                used = self.model_closure(text)
                file_id = self.file_node(rel)
                for name, start, end in regions:
                    sid = self.nid('screen', name)
                    if self.g.has(sid) and self.g.nodes[sid].get('path') != rel:
                        sid = self.nid('screen', f'{name}@{rel.rsplit("/", 1)[-1]}')
                    screens += 1
                    self.g.node(sid, label=name, repo=self.repo, path=rel, line=line_of(text, start),
                                doc=self.g.nodes[file_id].get('doc'), doc_repo=self.repo)
                    self.g.edge(file_id, sid, 'contains')
                    placed.append((start, end, sid))
                    props_used = set(re.findall(r'\.([a-z]\w*)\b', text[start:end]))
                    for t in used:
                        for prop, fid in self.models[t].items():
                            if prop in props_used and prop not in IGNORED_PROPS:
                                self.g.edge(sid, fid, 'reads', via='scan')
            regions_by_file[rel] = placed
        # Annotations and elements once every screen node exists (an annotation may name another file's screen).
        for rel, placed in regions_by_file.items():
            text = self.files[rel]
            owned = self.scan_elements(rel, text, placed)
            for line, kind, target in annotations(text):
                if line in owned or kind == 'element':
                    continue  # an element's own lines (scan_elements)
                src = self._screen_at(text, line, placed) or self.file_node(rel)
                self._annotate(src, kind, target, rel, line)
        return screens

    @staticmethod
    def _screen_at(text, line, placed):
        pos = len('\n'.join(text.split('\n')[:line - 1]))
        inner = [p for p in placed if p[0] <= pos < p[1]]
        return min(inner, key=lambda p: p[1] - p[0])[2] if inner else None

    # -- screen elements -----------------------------------------------------------------------------------------

    def add_pages(self):
        """The pages of platform_admin/screens.json as `<app>:page:<id>` nodes (navigation targets, captures)."""
        for page in self.pages:
            entry = page.get(self.repo) or {}
            self.g.node(page_id(self.repo, page['id']), label=page.get('title') or page['id'], repo=self.repo,
                        page=page['id'], screen=entry.get('screen'), tab=bool(page.get('tab')))

    def scan_elements(self, rel, text, placed):
        """The element tags and `// graph: element <id>` lines of one file → element nodes (`contains` from the screen
        they sit in) with their own annotations; returns the annotation lines the elements own."""
        lines = text.split('\n')
        by_line = defaultdict(list)
        for line, kind, target in annotations(text):
            by_line[line].append((kind, target))

        def is_graph(n):  # 1-based
            return 1 <= n <= len(lines) and lines[n - 1].lstrip().startswith('//') and 'graph:' in lines[n - 1]

        owned, found = set(), []
        for m in ELEMENT_TAG[self.repo].finditer(text):
            line = line_of(text, m.start())
            own, n = list(by_line.get(line, [])), line - 1
            if own:
                owned.add(line)
            while is_graph(n):
                own += by_line.get(n, [])
                owned.add(n)
                n -= 1
            found.append((m.group(1), line, own))
        for line, items in sorted(by_line.items()):
            declared = [target for kind, target in items if kind == 'element']
            if not declared:
                continue
            own, n = [], line + 1
            owned.add(line)
            while is_graph(n) and not any(k == 'element' for k, _ in by_line.get(n, [])):
                own += by_line.get(n, [])
                owned.add(n)
                n += 1
            found.extend((el, line, own) for el in declared)
        for raw, line, own in found:
            screen = self._screen_at(text, line, placed)
            template = TEMPLATE.match(raw)
            if template:
                self.templates.append({'prefix': template.group(1), 'screen': screen, 'path': rel, 'line': line,
                                       'annotations': own})
                continue
            if not ELEMENT_ID.match(raw):
                self.annotation_problems.append({'file': rel, 'line': line, 'target': raw,
                                                 'message': f'element id {raw!r} is not <screen>.<element> '
                                                            '(lower case, dots)'})
                continue
            nid = element_id(self.repo, raw)
            if not self.g.has(nid):
                doc = self.docs.owner(rel) if self.docs else ''
                self.g.node(nid, label=raw, repo=self.repo, path=rel, line=line, element=raw, doc=doc,
                            doc_repo=self.repo)
            self.g.edge(screen or self.file_node(rel), nid, 'contains', via='scan')
            for kind, target in own:
                if kind != 'element':
                    self._annotate(nid, kind, target, rel, line)
        return owned

    def template_element(self, raw):
        """The node of a captured element a template declares (`home.countdown` from `home.\\(section.type)`), made
        on first use: `contains` from the template's screen, `renders` api:section:<type> when it exists."""
        for tpl in self.templates:
            if not raw.startswith(tpl['prefix']):
                continue
            nid = element_id(self.repo, raw)
            if not self.g.has(nid):
                self.g.node(nid, label=raw, repo=self.repo, path=tpl['path'], line=tpl['line'], element=raw,
                            template=tpl['prefix'] + '*', doc_repo=self.repo,
                            doc=self.docs.owner(tpl['path']) if self.docs else '')
            if tpl['screen']:
                self.g.edge(tpl['screen'], nid, 'contains', via='scan')
            section = f"api:section:{raw[len(tpl['prefix']):]}"
            if self.g.has(section):
                self.g.edge(nid, section, 'renders', via='scan')
            for kind, target in tpl['annotations']:
                if kind != 'element':
                    self._annotate(nid, kind, target, tpl['path'], tpl['line'])
            return nid
        return None

    def _annotate(self, src, kind, target, rel, line):
        node = page_id(self.repo, target) if kind == 'navigates' else annotation_target(target)
        if not self.g.has(node):
            self.annotation_problems.append({'file': rel, 'line': line, 'target': target,
                                             'message': f'graph annotation points at {node}, which is not in the '
                                                        'graph (a contract key path, a node id or, for navigates, a '
                                                        'page of platform_admin/screens.json)'})
            return
        self.g.edge(src, node, EDGE_FOR_ANNOTATION[kind], via='annotation', line=line)

    # -- API client, pushes -------------------------------------------------------------------------------------

    def scan_api_client(self):
        routes = {}
        for node_id, n in self.g.nodes.items():
            if n['kind'] == 'api:endpoint':
                method, route = node_id.split(':', 2)[2].split(' ', 1)
                short = route.replace('/api/v2/', '').lstrip('/')
                routes.setdefault(short, {})[method] = node_id
        calls = 0
        for rel in self.cfg['api_client']:
            text = self.files.get(rel)
            if text is None:
                continue
            fid = self.file_node(rel)
            for m in re.finditer(r'"((?:events|devices|diagnostics|api)[^"]*/)[^"]*"', text):
                literal = re.sub(r'\\\([^)]*\)|\$\{[^}]*\}|\$\w+', '{id}', m.group(1)).split('?')[0]
                literal = literal.replace('api/', '') if literal.startswith('api/') else literal
                hit = routes.get(literal) or routes.get(literal.replace('{id}', '{id}'))
                if not hit:
                    continue
                start = text.rfind('\n', 0, m.start())
                line_text = text[start:text.find('\n', m.end())]
                method = 'POST' if re.search(r'\bpost\w*\(|"POST"', line_text) else 'GET'
                eid = hit.get(method) or next(iter(hit.values()))
                fn = re.findall(r'func\s+(\w+)|fun\s+(\w+)', text[:m.start()])
                name = next((a or b for a, b in reversed(fn)), '') if fn else ''
                self.g.edge(fid, eid, 'calls', via='scan', detail=name, line=line_of(text, m.start()))
                calls += 1
        return calls

    def scan_pushes(self):
        svc = 'apns' if self.repo == 'ios' else 'fcm'
        types = {nid.split(':')[3] for nid in self.g.nodes if nid.startswith(f'api:push:{svc}:')}
        for rel, text in self.files.items():
            for t in sorted(types):
                if re.search(rf'"{re.escape(t)}"', text):
                    for pid in [n for n in self.g.nodes if n.startswith(f'api:push:{svc}:{t}')]:
                        self.g.edge(pid, self.file_node(rel), 'pushes_to', via='scan')

    # -- renderers ----------------------------------------------------------------------------------------------

    def scan_renderers(self, sources):
        """sources: {'sections': same_set source, 'blocks': same_set source} for this app (from docs/arch.toml)."""
        renderer = {'ios': {'sections': 'ScreenComponentView', 'blocks': 'AssistantBlockView'},
                    'android': {'sections': 'ComponentView', 'blocks': 'AssistantBlockView'}}[self.repo]
        out = {}
        for what, source in sources.items():
            names = same_set(Path(source['_base']), source)
            out[what] = names
            sid = self.nid('screen', renderer[what])
            if not self.g.has(sid):
                continue
            for name in names:
                node = f"api:{'section' if what == 'sections' else 'block'}:{name}"
                self.g.node(node, label=name)
                self.g.edge(sid, node, 'renders', via='scan')
        return out

    # -- storage, dependencies, layers ---------------------------------------------------------------------------

    STORAGE = {'ios': [r'forKey:\s*"([^"]+)"', r'(?:Key|key)\s*=\s*"((?:pref|log|com|attnd|plan|live)[\w.]*)"',
                       r'kSecAttrAccount\s+as\s+String\s*:\s*"([^"]+)"'],
               'android': [r'\w+PreferencesKey\("([^"]+)"\)', r'getSharedPreferences\("([^"]+)"',
                           r'(?:putString|putBoolean|putLong|putInt|getString|getBoolean|getLong|getInt)\("([^"]+)"',
                           r'preferencesDataStore\(name\s*=\s*"([^"]+)"']}

    def scan_storage(self):
        keys = []
        for rel, text in self.files.items():
            for pattern in self.STORAGE[self.repo]:
                for m in re.finditer(pattern, text):
                    key = m.group(1)
                    sid = self.nid('storage', key)
                    if not self.g.has(sid):
                        self.g.node(sid, label=key, repo=self.repo, path=rel, line=line_of(text, m.start()))
                        keys.append({'key': key, 'file': rel, 'line': line_of(text, m.start())})
                    self.g.edge(self.file_node(rel), sid, 'writes', via='scan')
        return sorted(keys, key=lambda k: k['key'])

    def dependencies(self):
        if self.repo == 'ios':
            counts = defaultdict(int)
            for text in self.files.values():
                for name in set(re.findall(r'^import\s+(?:class\s+|struct\s+)?(\w+)', text, re.M)):
                    counts[name] += 1
            return [{'name': k, 'detail': f'{v} files'} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]
        toml = self.root / 'gradle' / 'libs.versions.toml'
        if not toml.exists():
            return []
        import tomllib
        data = tomllib.loads(toml.read_text())
        versions = data.get('versions', {})
        out = []
        for alias, spec in sorted((data.get('libraries') or {}).items()):
            if isinstance(spec, dict):
                module = spec.get('module') or f"{spec.get('group')}:{spec.get('name')}"
                ref = spec.get('version', {})
                version = versions.get(ref.get('ref'), '') if isinstance(ref, dict) else ref
                out.append({'name': module, 'detail': version or 'BOM'})
            else:
                out.append({'name': str(spec), 'detail': ''})
        return out

    def layers(self):
        """(files by layer, edges between layers with counts). Edges: iOS = a file names a type declared in another
        file's layer; Android = `import com.arcu.attnd.<package>`."""
        by_layer = defaultdict(list)
        for rel in self.files:
            by_layer[self.layer_of(rel)].append(rel)
        edges = defaultdict(int)
        if self.repo == 'ios':
            declared = {}
            for rel, text in self.files.items():
                for m in SWIFT_DECL.finditer(text):
                    if m.group(1) != 'extension' and len(m.group(2)) > 3:
                        declared.setdefault(m.group(2), rel)
            pattern = re.compile(r'\b(' + '|'.join(sorted(map(re.escape, declared), key=len, reverse=True)) + r')\b') \
                if declared else None
            for rel, text in self.files.items():
                if pattern is None:
                    break
                src = self.layer_of(rel)
                for name in set(pattern.findall(text)):
                    dst = self.layer_of(declared[name])
                    if dst != src:
                        edges[(src, dst)] += 1
        else:
            for rel, text in self.files.items():
                src = self.layer_of(rel)
                for imp in set(re.findall(r'^import com\.arcu\.attnd\.([\w.]+)', text, re.M)):
                    parts = imp.split('.')
                    path = '/'.join(p for p in parts if p[:1].islower())
                    dst = self.layer_of(ANDROID_BASE + path + '/X.kt') if path else 'app'
                    if dst != src:
                        edges[(src, dst)] += 1
        return ({k: sorted(v) for k, v in sorted(by_layer.items())},
                [{'from': a, 'to': b, 'count': n} for (a, b), n in sorted(edges.items())])

    def file_descriptions(self):
        doc = self.root / 'docs' / 'files.md'
        if not doc.exists():
            return {}
        text = doc.read_text(encoding='utf-8', errors='replace')
        out = {}
        if self.repo == 'ios':
            for m in re.finditer(r'^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$', text, re.M):
                for name in re.findall(r'`([\w/]+\.swift)`', m.group(1)):
                    out[name] = m.group(2)
        else:
            for m in re.finditer(r'^\s+(\w+\.kt)\s+#\s*(.+)$', text, re.M):
                out[m.group(1)] = m.group(2).strip()
        return out

    def arch_status(self, python=sys.executable):
        script = self.root / 'scripts' / 'arch' / 'check.py'
        if not script.exists():
            return {'error': 'no scripts/arch/check.py'}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'arch.json'
            try:
                subprocess.run([python, str(script), '--json', str(out)], cwd=self.root, capture_output=True,
                               text=True, timeout=300)
                report = json.loads(out.read_text())
            except (OSError, ValueError, subprocess.SubprocessError) as exc:  # Not logged: shown on the tab
                return {'error': f'{type(exc).__name__}: {str(exc)[:200]}'}
        rules = []
        for r in report.get('rules', []) if isinstance(report.get('rules'), list) else []:
            rules.append({'id': r.get('id'), 'severity': r.get('severity'), 'area': r.get('area'),
                          'count': r.get('count', 0), 'description': (r.get('description') or '')[:200]})
        if not rules and isinstance(report.get('rules'), dict):
            for rid, r in report['rules'].items():
                if isinstance(r, dict):
                    rules.append({'id': rid, 'severity': r.get('severity'), 'area': r.get('area'),
                                  'count': r.get('count', 0), 'description': (r.get('description') or '')[:200]})
                else:
                    rules.append({'id': rid, 'count': r})
        return {'rules': rules, 'totals': report.get('totals', {}), 'skipped': report.get('skipped', [])}

    def run(self, objects, renderer_sources):
        self.scan_models(objects)
        self.add_pages()
        calls = self.scan_api_client()
        self.scan_pushes()
        screens = self.scan_screens()
        renderers = self.scan_renderers(renderer_sources)
        storage = self.scan_storage()
        files, layer_edges = self.layers()
        descriptions = self.file_descriptions()
        return {
            'label': self.cfg['label'], 'sha': git_sha(self.root), 'screens': screens, 'api_calls': calls,
            'models': {t: sorted(p) for t, p in sorted(self.models.items())},
            'unmatched': self.unmatched, 'annotation_problems': self.annotation_problems,
            'renderers': renderers, 'storage': storage, 'dependencies': self.dependencies(),
            'layers': [{'name': k, 'files': [{'path': f, 'about': descriptions.get(f.rsplit('/', 1)[-1], '')}
                                             for f in v]} for k, v in files.items()],
            'layer_edges': layer_edges, 'arch': self.arch_status(),
        }
