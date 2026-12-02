#!/usr/bin/env python3
"""Architecture check: the platform's structural rules as data (the same file in attnd-web, attnd-ios, attnd-android).

    python3 scripts/arch/check.py                          # every rule; exit 1 only when an `error` rule fires
    python3 scripts/arch/check.py --changed origin/develop # only files changed since that rev (what agents run)
    python3 scripts/arch/check.py --rule layering --all    # one rule, every finding
    python3 scripts/arch/check.py --json arch-report.json  # the full report as JSON (CI uploads it)
    python3 scripts/arch/check.py --strict                 # warnings fail too (local use)
    python3 scripts/arch/check.py --list                   # the rules

Rules live in docs/arch.toml (`[[rule]]`: id, area, severity `warn` | `error`, description, doc, hint, matcher and
the matcher's options). A `warn` finding never fails the run; an `error` finding exits 1. In GitHub Actions each run
also writes annotations (capped per rule), a table in $GITHUB_STEP_SUMMARY and, with --json, the full list.

Matchers (all standard library):
- pattern      a regex over files (`pattern`, `paths`, `exclude`, `allow`, `allow_values`, `unless`, `file_unless`,
               `ignore_after`, `code_only` (Swift / Kotlin: comments and string literals blanked), `once_per_file`,
               `message`)
- file_paths   files whose path matches `pattern` (e.g. Android size / orientation resource folders); `once_per_dir`
- required     every file in `paths` contains each of `patterns`
- python       forbidden `imports` (module or module.name prefixes) and `calls` (dotted call names) in Python files
- layering     which top-level packages may import which (`packages`, `allow`, `deny`, `exempt`); reports the graph
- queries      `Model.objects.<method>(…)` / get_object_or_404 on `models` not filtered by `scoped_by` keywords
               (outside `allow` "file::function" entries and functions under `scoping_decorators`)
- silent_except `except` blocks that neither log, re-raise nor say `# <marker>: why`; bare `except:`
- silent_catch `catch` blocks in brace languages (Swift, Kotlin) whose code matches none of `ok`, whose text has none
               of `markers` and whose clause doesn't match `clause_ok`; `allow` "file" or "file::text in the block"
- xcode_membership  files in `paths` listed in the Xcode project (`project`, JSON .xcproj) under every one of
               `memberships` (e.g. both targets' compile-sources)
- same_set     the names each of `sources` ({file, pattern, start, end, label, allow}) lists are the same set
- command      runs `args` ({python} = this interpreter); output lines matching `finding` are findings
- log_catalogue literal events passed to the `module`'s logger that aren't in the `catalogue` JSON's `events`
- dependencies a manifest's dependencies (pyproject.toml or a Gradle version catalog) are all in `approved`
- docs_check   runs scripts/docs/check.py and reports its errors
- <plugin>:<function>  a repo's own rule code: `[plugins.<name>]` says how to load it (`module`, `path`, and for
               `django` the `settings` module; rules with `needs_db = true` get a throwaway test database)

Any rule may say `requires = ["../Attnd-iOS", …]`: when one of those paths doesn't exist (a sibling repo that isn't
checked out) the rule is skipped with a notice instead of run.
"""
import argparse
import ast
import fnmatch
import importlib
import json
import os
import re
import subprocess
import sys
import time
import traceback

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AREAS = ('layering', 'permissions', 'data', 'calls', 'packages', 'components', 'api', 'conventions')
SEVERITIES = ('warn', 'error')
SKIP_DIRS = ('.git', '.venv', 'node_modules', 'build', '.gradle', 'DerivedData', 'staticfiles', '__pycache__')
COMMON_KEYS = {'id', 'area', 'severity', 'description', 'doc', 'hint', 'matcher', 'paths', 'exclude', 'trigger',
               'needs_db', 'annotations', 'requires'}


class ConfigError(Exception):
    pass


# --- small helpers -------------------------------------------------------------------------------------------------

def glob_re(pattern):
    """A glob with ** (any depth), * (one level), ? and {a,b} → a compiled regex on /-separated paths."""
    i, out = 0, ''
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith('**/', i):
            out += '(?:.*/)?'
            i += 3
            continue
        if pattern.startswith('**', i):
            out += '.*'
            i += 2
            continue
        if c == '*':
            out += '[^/]*'
        elif c == '?':
            out += '[^/]'
        elif c == '{':
            close = pattern.index('}', i)
            out += '(?:' + '|'.join(re.escape(p) for p in pattern[i + 1:close].split(',')) + ')'
            i = close
        else:
            out += re.escape(c)
        i += 1
    return re.compile('^' + out + '$')


def globs_match(globs, path):
    return any(glob_re(g).match(path) for g in globs)


def as_list(value):
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def as_allow(value):
    """An allow-list: ["path", …] or {"path" = "why", …} → {path: why}."""
    if isinstance(value, dict):
        return dict(value)
    return {v: '' for v in as_list(value)}


def git(root, *args):
    return subprocess.run(['git', *args], cwd=root, capture_output=True, text=True, check=True).stdout


def repo_files(root):
    try:
        out = git(root, 'ls-files', '--cached', '--others', '--exclude-standard')
        files = [p for p in out.splitlines() if os.path.isfile(os.path.join(root, p))]
    except (OSError, subprocess.CalledProcessError):  # not a git checkout: walk it
        files = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith('.')]
            files += [os.path.relpath(os.path.join(d, f), root) for f in names]
    files = [f.replace(os.sep, '/') for f in files]
    return sorted(f for f in files if not any(part in SKIP_DIRS for part in f.split('/')[:-1]))


def changed_files(root, rev):
    """Files changed since the merge base with `rev` (committed or not), plus untracked ones."""
    try:
        base = git(root, 'merge-base', rev, 'HEAD').strip() or rev
    except subprocess.CalledProcessError:
        base = rev
    out = git(root, 'diff', '--name-only', base)
    out += git(root, 'ls-files', '--others', '--exclude-standard')
    return {p.strip() for p in out.splitlines() if p.strip()}


def dotted(node):
    """`a.b.c` for a Name / Attribute chain, else ''."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return '.'.join(reversed(parts))
    return ''


# --- findings and context ------------------------------------------------------------------------------------------

class Finding:
    __slots__ = ('rule', 'file', 'line', 'message')

    def __init__(self, rule, file, line, message):
        self.rule, self.file, self.line, self.message = rule, file or '', int(line or 0), message

    def as_dict(self):
        r = self.rule
        return {'rule': r.id, 'severity': r.severity, 'area': r.area, 'file': self.file, 'line': self.line,
                'message': self.message, 'hint': r.hint, 'doc': r.doc}


class Rule:
    def __init__(self, data, index):
        missing = [k for k in ('id', 'area', 'severity', 'description', 'matcher') if not data.get(k)]
        if missing:
            raise ConfigError(f'rule #{index + 1} ({data.get("id", "?")}): missing {", ".join(missing)}')
        self.id, self.area, self.severity = data['id'], data['area'], data['severity']
        if self.area not in AREAS:
            raise ConfigError(f'{self.id}: area "{self.area}" is not one of {", ".join(AREAS)}')
        if self.severity not in SEVERITIES:
            raise ConfigError(f'{self.id}: severity "{self.severity}" is not one of {", ".join(SEVERITIES)}')
        self.description, self.matcher = data['description'], data['matcher']
        self.doc, self.hint = data.get('doc', ''), data.get('hint', '')
        self.paths, self.exclude = as_list(data.get('paths')), as_list(data.get('exclude'))
        self.trigger = as_list(data.get('trigger')) or self.paths
        self.needs_db = bool(data.get('needs_db'))
        self.annotations = data.get('annotations')
        self.requires = as_list(data.get('requires'))
        self.options = {k: v for k, v in data.items() if k not in COMMON_KEYS}
        self.data = data

    def opt(self, key, default=None):
        return self.options.get(key, default)


class Context:
    def __init__(self, root, cfg, scope=None):
        self.root, self.cfg, self.scope = root, cfg, scope
        self.files = repo_files(root)
        self._text, self._ast = {}, {}
        self.notes = {}  # rule id → extra report data (e.g. the layering graph)
        self.plugins = {}
        self._db = None

    def text(self, rel):
        if rel not in self._text:
            try:
                with open(os.path.join(self.root, rel), encoding='utf-8', errors='replace') as f:
                    self._text[rel] = f.read()
            except OSError:
                self._text[rel] = ''
        return self._text[rel]

    def tree(self, rel):
        if rel not in self._ast:
            try:
                self._ast[rel] = ast.parse(self.text(rel), filename=rel)
            except (SyntaxError, ValueError):  # Not logged: an unparsable file is reported by the caller
                self._ast[rel] = None
        return self._ast[rel]

    def targets(self, rule, default=('**',)):
        """The files a file-based rule looks at: its `paths` minus `exclude`, limited to the changed files."""
        include = rule.paths or list(default)
        rxs, ex = [glob_re(g) for g in include], [glob_re(g) for g in rule.exclude]
        out = [f for f in self.files if any(r.match(f) for r in rxs) and not any(r.match(f) for r in ex)]
        if self.scope is not None:
            out = [f for f in out if f in self.scope]
        return out


# --- generic matchers ----------------------------------------------------------------------------------------------

def _blank_comments(text, marker):
    """Blank out everything after `marker` on each line (keeps offsets, so line numbers stay right)."""
    out = []
    for line in text.split('\n'):
        i = line.find(marker)
        out.append(line if i < 0 else line[:i] + ' ' * (len(line) - i))
    return '\n'.join(out)


def match_pattern(rule, ctx):
    rx = re.compile(rule.opt('pattern'), re.M | (re.S if rule.opt('dotall') else 0))
    allow = as_allow(rule.opt('allow'))
    allow_values = set(as_list(rule.opt('allow_values')))
    unless = re.compile(rule.opt('unless'), re.S) if rule.opt('unless') else None
    file_unless = re.compile(rule.opt('file_unless'), re.M) if rule.opt('file_unless') else None
    message = rule.opt('message', '{match}')
    for rel in ctx.targets(rule):
        if rel in allow or globs_match([a for a in allow if '*' in a], rel):
            continue
        text = ctx.text(rel)
        if file_unless and file_unless.search(text):
            continue
        if rule.opt('ignore_after'):
            text = _blank_comments(text, rule.opt('ignore_after'))
        original = text
        if rule.opt('code_only'):
            text = blank_code(text)
        for m in rx.finditer(text):
            value = m.group(1) if m.re.groups else m.group(0)
            if value in allow_values or (unless and unless.search(m.group(0))):
                continue
            line = text.count('\n', 0, m.start()) + 1
            snippet = ' '.join(original[m.start():m.end()].split())[:120]
            if m.re.groups and m.group(1) is not None:
                value = original[m.start(1):m.end(1)]
            yield Finding(rule, rel, line, message.format(match=snippet, value=value, file=rel))
            if rule.opt('once_per_file'):
                break


def match_file_paths(rule, ctx):
    rx = re.compile(rule.opt('pattern', '.'))
    allow = as_allow(rule.opt('allow'))
    message = rule.opt('message', '{file}')
    seen = set()
    for rel in ctx.targets(rule):
        if rel in allow or globs_match([a for a in allow if '*' in a], rel) or not rx.search(rel):
            continue
        where = os.path.dirname(rel) if rule.opt('once_per_dir') else rel
        if where in seen:
            continue
        seen.add(where)
        yield Finding(rule, rel, 0, message.format(file=rel, dir=os.path.dirname(rel)))


def match_required(rule, ctx):
    for rel in ctx.targets(rule):
        text = ctx.text(rel)
        for p in as_list(rule.opt('patterns')):
            if not re.search(p, text):
                yield Finding(rule, rel, 1, rule.opt('message', 'missing {pattern}').format(pattern=p))


def _py_targets(rule, ctx):
    for rel in ctx.targets(rule, default=('**/*.py',)):
        if not rel.endswith('.py'):
            continue
        tree = ctx.tree(rel)
        if tree is None:
            yield rel, None
            continue
        yield rel, tree


def _imports(tree):
    """(module or module.name, line) for every import in a tree."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name, node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module, node.lineno
            for a in node.names:
                yield f'{node.module}.{a.name}', node.lineno


def _prefix_hit(name, prefixes):
    return next((p for p in prefixes if name == p or name.startswith(p + '.')), None)


def match_python(rule, ctx):
    imports, calls = as_list(rule.opt('imports')), as_list(rule.opt('calls'))
    allow = as_allow(rule.opt('allow'))
    message = rule.opt('message', '{name}')
    for rel, tree in _py_targets(rule, ctx):
        if rel in allow or tree is None:
            continue
        seen = set()
        for name, line in _imports(tree):
            hit = _prefix_hit(name, imports)
            if hit and (hit, line) not in seen:
                seen.add((hit, line))
                yield Finding(rule, rel, line, message.format(name=f'import {name}'))
        if calls:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    name = dotted(node.func)
                    if name and any(name == c or name.endswith('.' + c) for c in calls):
                        yield Finding(rule, rel, node.lineno, message.format(name=f'{name}()'))


def match_layering(rule, ctx):
    packages = as_list(rule.opt('packages'))
    allow = {k: as_list(v) for k, v in (rule.opt('allow') or {}).items()}
    deny = {k: as_list(v) for k, v in (rule.opt('deny') or {}).items()}
    shared = as_list(rule.opt('shared'))
    exempt = as_allow(rule.opt('exempt'))
    unknown = sorted(set(allow) - set(packages))
    if unknown:
        raise ConfigError(f'{rule.id}: allow names packages not in `packages`: {", ".join(unknown)}')
    edges = {p: {} for p in packages}
    flagged = {p: {} for p in packages}

    def allowed(src, module):
        for pat in deny.get(src, []) + deny.get('*', []):
            if fnmatch.fnmatchcase(module, pat):
                return False
        for entry in allow.get(src, []) + shared:
            if module == entry or module.startswith(entry + '.') or fnmatch.fnmatchcase(module, entry):
                return True
        return False

    pkg_paths = [f'{p}/**/*.py' for p in packages]
    for rel in ctx.targets(rule, default=pkg_paths):
        if not rel.endswith('.py') or globs_match(list(exempt), rel):
            continue
        src = rel.split('/')[0]
        if src not in edges:
            continue
        tree = ctx.tree(rel)
        if tree is None:
            continue
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                # `from console import mail` names the module console.mail
                mods = [f'{node.module}.{a.name}' if node.module in packages else node.module for a in node.names]
            for module in dict.fromkeys(mods):  # `from a.b import x, y` is one import of a.b
                dst = module.split('.')[0]
                if dst == src or dst not in edges:
                    continue
                edges[src][dst] = edges[src].get(dst, 0) + 1
                if not allowed(src, module):
                    flagged[src][module] = flagged[src].get(module, 0) + 1
                    yield Finding(rule, rel, node.lineno, f'{src} imports {module} (not in {src}\'s allowed imports)')
    ctx.notes[rule.id] = {'graph': {p: {'allowed': allow.get(p, []), 'edges': dict(sorted(edges[p].items())),
                                        'flagged': dict(sorted(flagged[p].items()))} for p in packages},
                          'shared': shared, 'partial': ctx.scope is not None}


def _decorator_names(fn):
    return {dotted(d.func if isinstance(d, ast.Call) else d).split('.')[-1] for d in fn.decorator_list}


def match_queries(rule, ctx):
    models = set(as_list(rule.opt('models')))
    methods = set(as_list(rule.opt('methods', ['get', 'filter'])))
    scoped_by = set(as_list(rule.opt('scoped_by')))
    allow = as_allow(rule.opt('allow'))
    allow_files = as_allow(rule.opt('allow_files'))
    scoping = set(as_list(rule.opt('scoping_decorators')))

    def model_of(node):
        f = node.func
        if isinstance(f, ast.Name) and f.id in ('get_object_or_404', 'get_list_or_404') and node.args:
            first = node.args[0]
            if isinstance(first, ast.Name):
                return first.id
            if isinstance(first, ast.Call) and isinstance(first.func, ast.Attribute):
                inner = first.func.value
                if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name):
                    return inner.value.id
            return None
        if (isinstance(f, ast.Attribute) and f.attr in methods and isinstance(f.value, ast.Attribute)
                and f.value.attr == 'objects' and isinstance(f.value.value, ast.Name)):
            return f.value.value.id
        return None

    def visit(rel, node, stack, scoped):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield from visit(rel, child, stack + [child.name], scoped or bool(_decorator_names(child) & scoping))
                continue
            if isinstance(child, ast.Call):
                model = model_of(child)
                if model in models and not ({k.arg for k in child.keywords} & scoped_by) and stack and not scoped:
                    if not any(f'{rel}::{name}' in allow for name in stack):
                        yield Finding(rule, rel, child.lineno, f'{stack[-1]}(): {model} looked up without '
                                                               'for_user or the checked event')
            yield from visit(rel, child, stack, scoped)

    for rel, tree in _py_targets(rule, ctx):
        if tree is not None and rel not in allow_files:
            yield from visit(rel, tree, [], False)


def match_silent_except(rule, ctx):
    marker = rule.opt('marker', 'Not logged')
    log_names = set(as_list(rule.opt('log_calls', ['debug', 'info', 'notice', 'warning', 'warn', 'error', 'exception',
                                                    'critical', 'fault', 'caught', 'log'])))
    for rel, tree in _py_targets(rule, ctx):
        if tree is None:
            continue
        lines = ctx.text(rel).splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            end = getattr(node, 'end_lineno', node.lineno)
            if any(marker in lines[i] for i in range(node.lineno - 1, min(end, len(lines)))):
                continue
            if node.type is None:
                yield Finding(rule, rel, node.lineno, 'bare `except:` (catch a type, and log or re-raise it)')
                continue
            handled = False
            for sub in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                if isinstance(sub, ast.Raise):
                    handled = True
                elif isinstance(sub, ast.Call):
                    name = dotted(sub.func).split('.')
                    if name[-1] in log_names or 'log' in name[0].lower():
                        handled = True
                if handled:
                    break
            if not handled:
                caught = ast.unparse(node.type) if hasattr(ast, 'unparse') else 'exception'
                yield Finding(rule, rel, node.lineno, f'`except {caught}` neither logs nor re-raises '
                                                      f'(log it, or add `# {marker}: <why>`)')


def match_log_catalogue(rule, ctx):
    with open(os.path.join(ctx.root, rule.opt('catalogue')), encoding='utf-8') as f:
        events = set(json.load(f).get('events', {}))
    module, name = rule.opt('module', 'diagnostics'), rule.opt('logger', 'log')
    levels = set(as_list(rule.opt('levels', ['trace', 'debug', 'info', 'notice', 'warning', 'error', 'fault'])))
    for rel, tree in _py_targets(rule, ctx):
        if tree is None:
            continue
        uses = any(isinstance(n, ast.ImportFrom) and n.module == module and any(a.name == name and not a.asname
                                                                                  for a in n.names)
                   for n in ast.walk(tree))
        if not uses:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in levels
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == name and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
                    and node.args[0].value not in events):
                yield Finding(rule, rel, node.lineno, f'log event "{node.args[0].value}" is not in '
                                                      f'{rule.opt("catalogue")}')


def _norm_pkg(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def match_dependencies(rule, ctx):
    manifest = rule.opt('manifest')
    path = os.path.join(ctx.root, manifest)
    if ctx.scope is not None and manifest not in ctx.scope:
        return
    approved = {_norm_pkg(a) for a in as_list(rule.opt('approved'))}
    text = ctx.text(manifest)
    found = []  # (name, line)
    if not os.path.exists(path):
        yield Finding(rule, manifest, 0, f'{manifest} not found')
        return
    data = tomllib.loads(text)
    if rule.opt('format', 'pyproject') == 'pyproject':
        specs = list(data.get('project', {}).get('dependencies', []))
        for group in data.get('project', {}).get('optional-dependencies', {}).values():
            specs += group
        for group in data.get('dependency-groups', {}).values():
            specs += [s for s in group if isinstance(s, str)]
        for spec in specs:
            found.append(re.match(r'\s*([A-Za-z0-9_.\-]+)', spec).group(1))
    else:  # gradle version catalog: [libraries] alias = { module = "group:name" } or "group:name:version"
        for lib in data.get('libraries', {}).values():
            if isinstance(lib, str):
                found.append(':'.join(lib.split(':')[:2]))
            elif 'module' in lib:
                found.append(lib['module'])
            elif 'group' in lib:
                found.append(f'{lib["group"]}:{lib.get("name", "")}')
    lines = text.splitlines()
    for name in found:
        if _norm_pkg(name) in approved or any(fnmatch.fnmatchcase(name, a) for a in as_list(rule.opt('approved'))):
            continue
        line = next((i for i, l in enumerate(lines, 1) if name in l), 0)
        yield Finding(rule, manifest, line, f'{name} is not an approved dependency')


def match_docs_check(rule, ctx):
    script = os.path.join(ctx.root, rule.opt('script', 'scripts/docs/check.py'))
    run = subprocess.run([sys.executable, script], cwd=ctx.root, capture_output=True, text=True)
    for line in run.stdout.splitlines():
        if not line.startswith('error: '):
            continue
        where, _, msg = line[len('error: '):].partition(': ')
        file, _, num = where.partition(':')
        yield Finding(rule, file if '.' in file or '/' in file else '', num if num.isdigit() else 0, msg or where)
    if run.returncode not in (0, 1):
        yield Finding(rule, '', 0, f'scripts/docs/check.py crashed: {run.stderr.strip()[-300:]}')


# --- brace languages (Swift, Kotlin) --------------------------------------------------------------------------------

_CHAR_LITERAL = re.compile(r"'(?:\\u[0-9a-fA-F]{4}|\\.|[^\\'\n])'")


def _interpolation_end(text, j, opener, closer):
    """Index just past the `closer` that ends an interpolation whose body starts at j (`\\(…)` or `${…}`)."""
    depth, n = 1, len(text)
    while j < n:
        c = text[j]
        if c == '"':
            j = _string_end(text, j)
            continue
        if c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return n


def _string_end(text, i):
    """Index just past the string literal starting at i: "…", \"\"\"…\"\"\", Swift #"…"#; interpolations skipped."""
    n = len(text)
    hashes = 0
    while i + hashes < n and text[i + hashes] == '#':
        hashes += 1
    q = i + hashes
    triple = text.startswith('"""', q)
    closing = ('"""' if triple else '"') + '#' * hashes
    j = q + (3 if triple else 1)
    while j < n:
        c = text[j]
        if c == '\n' and not triple:
            return j  # unterminated: stop at the line end
        if c == '\\':
            if text.startswith('#' * hashes + '(', j + 1):
                j = _interpolation_end(text, j + 2 + hashes, '(', ')')
                continue
            j += 2 if not hashes else 1
            continue
        if text.startswith('${', j):
            j = _interpolation_end(text, j + 2, '{', '}')
            continue
        if text.startswith(closing, j):
            return j + len(closing)
        j += 1
    return n


def blank_code(text):
    """Swift / Kotlin (any C-like) source with comments and string literal contents blanked to spaces: the same
    length and line breaks, so offsets and line numbers stay right."""
    out, n, i = list(text), len(text), 0

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] != '\n':
                out[k] = ' '

    while i < n:
        c = text[i]
        if c == '/' and text.startswith('//', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif c == '/' and text.startswith('/*', i):
            depth, j = 1, i + 2
            while j < n and depth:
                if text.startswith('/*', j):
                    depth, j = depth + 1, j + 2
                elif text.startswith('*/', j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            blank(i, j)
            i = j
        elif c == '"' or (c == '#' and re.match(r'#+"', text[i:i + 8])):
            j = _string_end(text, i)
            blank(i + 1, j - 1)
            i = max(j, i + 1)
        elif c == "'" and _CHAR_LITERAL.match(text, i):
            j = _CHAR_LITERAL.match(text, i).end()
            blank(i + 1, j - 1)
            i = j
        else:
            i += 1
    return ''.join(out)


def _block_end(code, open_index):
    """Index just past the `}` closing the `{` at open_index (in blanked code)."""
    depth = 0
    for j in range(open_index, len(code)):
        if code[j] == '{':
            depth += 1
        elif code[j] == '}':
            depth -= 1
            if depth == 0:
                return j + 1
    return len(code)


_CATCH = re.compile(r'(?<![\w.])catch\b')


def catch_blocks(text):
    """(line, clause, code body, raw body) for every `catch … { … }` in Swift / Kotlin source."""
    code = blank_code(text)
    for m in _CATCH.finditer(code):
        brace = code.find('{', m.end())
        if brace < 0 or brace - m.end() > 300 or '}' in code[m.end():brace] or ';' in code[m.end():brace]:
            continue
        end = _block_end(code, brace)
        yield (code.count('\n', 0, m.start()) + 1, code[m.end():brace].strip(), code[brace:end], text[m.start():end])


def match_silent_catch(rule, ctx):
    ok = [re.compile(p) for p in as_list(rule.opt('ok', [r'\bAppLog\.', r'\bthrow\b']))]
    markers = [re.compile(p) for p in as_list(rule.opt('markers', ['Not logged:']))]
    clause_ok = re.compile(rule.opt('clause_ok')) if rule.opt('clause_ok') else None
    allow = as_allow(rule.opt('allow'))
    whole = {a for a in allow if '::' not in a}
    snippets = [a.split('::', 1) for a in allow if '::' in a]
    for rel in ctx.targets(rule):
        if rel in whole or globs_match([a for a in whole if '*' in a], rel):
            continue
        for line, clause, body, raw in catch_blocks(ctx.text(rel)):
            if clause_ok and clause_ok.search(clause):
                continue
            if any(r.search(body) for r in ok) or any(r.search(raw) for r in markers):
                continue
            if any(f == rel and s in raw for f, s in snippets):
                continue
            shown = ' '.join(clause.split())[:80]
            yield Finding(rule, rel, line, f'`catch{" " + shown if shown else ""}` neither logs nor rethrows '
                                           '(log it, or add `// Not logged: <why>`)')


# --- project files and cross-file checks ---------------------------------------------------------------------------

def load_lenient_json(text):
    """JSON with trailing commas (Xcode 27's project.xcproj)."""
    return json.loads(re.sub(r',(\s*[\]}])', r'\1', text))


def xcode_memberships(project):
    """{path: set(memberships)} for every file in an Xcode JSON project's `files` tree (group paths joined)."""
    out = {}

    def walk(nodes, prefix):
        for node in nodes:
            if not isinstance(node, dict):
                continue
            path = '/'.join(p for p in (prefix, node.get('path', '')) if p)
            if 'children' in node:
                walk(node['children'], path if node.get('path') else prefix)
            elif node.get('path'):
                out[path] = {m if isinstance(m, str) else m.get('build-phase', '')
                             for m in as_list(node.get('target-membership'))}

    walk(project.get('files', []), '')
    return out


def match_xcode_membership(rule, ctx):
    project = rule.opt('project')
    wanted = as_list(rule.opt('memberships'))
    allow = as_allow(rule.opt('allow'))
    files = xcode_memberships(load_lenient_json(ctx.text(project)))
    for rel in ctx.targets(rule):
        if rel in allow:
            continue
        if rel not in files:
            yield Finding(rule, rel, 0, f'not in {project}')
            continue
        missing = [m for m in wanted if m not in files[rel]]
        if missing:
            yield Finding(rule, rel, 0, f'not in {", ".join(missing)} ({project})')


def _source_names(ctx, src):
    """The set of group-1 matches of one `same_set` source (between its `start` and `end` regexes) and its line."""
    text = ctx.text(src['file'])
    begin, line = 0, 1
    if src.get('start'):
        m = re.search(src['start'], text, re.M)
        if not m:
            raise ValueError(f'{src["file"]}: start {src["start"]!r} not found')
        begin, line = m.start(), text.count('\n', 0, m.start()) + 1
    end = len(text)
    if src.get('end'):
        m = re.compile(src['end'], re.M).search(text, begin + 1)
        end = m.start() if m else end
    rx = re.compile(src['pattern'], re.M)
    return {m.group(1) for m in rx.finditer(text, begin, end)}, line


def match_same_set(rule, ctx):
    sources = rule.opt('sources') or []
    if len(sources) < 2:
        raise ConfigError(f'{rule.id}: same_set needs at least two sources')
    sets = []
    for src in sources:
        if not os.path.exists(os.path.join(ctx.root, src['file'])):
            yield Finding(rule, src['file'], 0, f'{src["file"]} not found')
            return
        names, line = _source_names(ctx, src)
        if not names:
            yield Finding(rule, src['file'], line, f'no names found in {src.get("label", src["file"])}: the pattern '
                                                   'no longer matches the file')
            return
        sets.append((src, names, line))
    ref, ref_names, ref_line = sets[0]
    ref_label = ref.get('label', ref['file'])
    for src, names, line in sets[1:]:
        label, allow = src.get('label', src['file']), as_allow(src.get('allow'))
        for name in sorted(ref_names - names - set(allow)):
            yield Finding(rule, src['file'], line, f'`{name}` is in {ref_label} but not in {label}')
        for name in sorted(names - ref_names - set(allow)):
            yield Finding(rule, src['file'], line, f'`{name}` is in {label} but not in {ref_label}')


def match_command(rule, ctx):
    args = [sys.executable if a == '{python}' else a for a in as_list(rule.opt('args'))]
    rx = re.compile(rule.opt('finding', r'^(?P<message>.+)$'))
    done = subprocess.run(args, cwd=ctx.root, capture_output=True, text=True)
    found = 0
    if done.returncode not in as_list(rule.opt('ok_codes', [0])):
        for line in done.stdout.splitlines():
            m = rx.search(line)
            if m:
                g = m.groupdict()
                found += 1
                yield Finding(rule, g.get('file') or '', g.get('line') or 0,
                              rule.opt('message', '{line}').format(line=line.strip(), **{k: v or '' for k, v in g.items()}))
        if not found:
            yield Finding(rule, '', 0, f'{" ".join(as_list(rule.opt("args")))} exited {done.returncode}: '
                                       f'{(done.stderr or done.stdout).strip()[-300:]}')


MATCHERS = {
    'pattern': match_pattern, 'required': match_required, 'python': match_python, 'layering': match_layering,
    'queries': match_queries, 'silent_except': match_silent_except, 'log_catalogue': match_log_catalogue,
    'dependencies': match_dependencies, 'docs_check': match_docs_check, 'file_paths': match_file_paths,
    'silent_catch': match_silent_catch, 'xcode_membership': match_xcode_membership, 'same_set': match_same_set,
    'command': match_command,
}


# --- plugins (a repo's own rule code) ------------------------------------------------------------------------------

def plugin_function(ctx, name):
    plugin, _, func = name.partition(':')
    if plugin not in ctx.plugins:
        conf = ctx.cfg.get('plugins', {}).get(plugin)
        if conf is None:
            raise ConfigError(f'matcher "{name}": no [plugins.{plugin}] in docs/arch.toml')
        sys.path.insert(0, os.path.join(ctx.root, conf.get('path', '.')))
        if plugin == 'django':
            os.environ.setdefault('DJANGO_SETTINGS_MODULE', conf['settings'])
            import django
            django.setup()
        ctx.plugins[plugin] = importlib.import_module(conf['module'])
    fn = getattr(ctx.plugins[plugin], func, None)
    if fn is None:
        raise ConfigError(f'matcher "{name}": {ctx.cfg["plugins"][plugin]["module"]} has no {func}()')
    return fn


def ensure_test_db(ctx):
    """A throwaway test database for rules with needs_db (Django's test runner makes and drops it)."""
    if ctx._db is None:
        from django.test.runner import DiscoverRunner
        from django.test.utils import setup_test_environment
        setup_test_environment()
        runner = DiscoverRunner(verbosity=0, interactive=False, keepdb=bool(os.environ.get('ARCH_KEEPDB')))
        ctx._db = (runner, runner.setup_databases())
    return ctx._db


def teardown_test_db(ctx):
    if ctx._db is not None:
        runner, old = ctx._db
        runner.teardown_databases(old)
        from django.test.utils import teardown_test_environment
        teardown_test_environment()
        ctx._db = None


def run_plugin(rule, ctx):
    fn = plugin_function(ctx, rule.matcher)
    if rule.needs_db:
        ensure_test_db(ctx)
    for item in fn(rule, ctx) or ():
        if isinstance(item, Finding):
            yield item
        elif isinstance(item, dict):
            yield Finding(rule, item.get('file'), item.get('line'), item['message'])
        else:
            file, line, message = item
            yield Finding(rule, file, line, message)


# --- running -------------------------------------------------------------------------------------------------------

def load_rules(cfg):
    rules = [Rule(r, i) for i, r in enumerate(cfg.get('rule', []))]
    seen = set()
    for r in rules:
        if r.id in seen:
            raise ConfigError(f'rule id "{r.id}" is used twice')
        seen.add(r.id)
        if r.matcher not in MATCHERS and ':' not in r.matcher:
            raise ConfigError(f'{r.id}: unknown matcher "{r.matcher}" (one of {", ".join(MATCHERS)} or plugin:name)')
    return rules


def load_config(root, path=None):
    path = path or os.path.join(root, 'docs', 'arch.toml')
    if tomllib is None:
        raise ConfigError('Python 3.11+ is needed (tomllib)')
    with open(path, 'rb') as f:
        return tomllib.load(f)


def run(root, cfg, rules, scope=None):
    """(findings, skipped, ctx). A rule that crashes reports one finding saying so, at its own severity."""
    ctx = Context(root, cfg, scope)
    findings, skipped = [], []
    try:
        for rule in rules:
            if scope is not None and rule.trigger and not any(globs_match(rule.trigger, f) for f in scope):
                skipped.append({'rule': rule.id, 'reason': 'no changed file matches its paths'})
                continue
            missing = [p for p in rule.requires if not os.path.exists(os.path.join(root, p))]
            if missing:
                skipped.append({'rule': rule.id, 'reason': f'needs {", ".join(missing)} (not checked out here)'})
                continue
            started = time.monotonic()
            try:
                fn = MATCHERS.get(rule.matcher) or (lambda r, c: run_plugin(r, c))
                found = list(fn(rule, ctx) or ())
            except ImportError as e:
                skipped.append({'rule': rule.id, 'reason': f'cannot load its plugin here: {e}'})
                continue
            except ConfigError:
                raise
            except Exception as e:  # a broken rule must show, not pass quietly
                tb = traceback.format_exception(type(e), e, e.__traceback__)[-1].strip()
                found = [Finding(rule, '', 0, f'the rule crashed: {tb}')]
            if scope is not None:
                found = [f for f in found if not f.file or f.file in scope]
            ctx.notes.setdefault(rule.id, {})['seconds'] = round(time.monotonic() - started, 2)
            findings += found
    finally:
        teardown_test_db(ctx)
    findings.sort(key=lambda f: (f.rule.id, f.file, f.line))
    return findings, skipped, ctx


# --- reporting -----------------------------------------------------------------------------------------------------

def _esc(value, prop=False):
    value = str(value).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
    return value.replace(':', '%3A').replace(',', '%2C') if prop else value


def annotations(rules, findings, cap, strict=False):
    out = []
    by_rule = {}
    for f in findings:
        by_rule.setdefault(f.rule.id, []).append(f)
    for rule in rules:
        items = by_rule.get(rule.id, [])
        level = 'error' if rule.severity == 'error' or strict else 'warning'
        limit = rule.annotations if rule.annotations is not None else cap
        for f in items[:limit]:
            props = [f'file={_esc(f.file, True)}'] if f.file else []
            if f.file and f.line:
                props.append(f'line={f.line}')
            props.append(f'title={_esc("arch/" + rule.id, True)}')
            msg = f.message + (f' — {rule.hint}' if rule.hint else '')
            out.append(f'::{level} {",".join(props)}::{_esc(msg)}')
        if len(items) > limit:
            out.append(f'::notice title={_esc("arch/" + rule.id, True)}::{len(items) - limit} more '
                       f'{rule.id} finding(s) in arch-report.json')
    return out


def top_files(items, n=3):
    counts = {}
    for f in items:
        counts[f.file or '(repo)'] = counts.get(f.file or '(repo)', 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def graph_markdown(note):
    lines = ['| package | may import | imports now (✗ = not allowed) |', '|---|---|---|']
    for pkg, g in note['graph'].items():
        now = ', '.join(f'{"✗ " if any(m.split(".")[0] == dst for m in g["flagged"]) else ""}{dst} {n}'
                        for dst, n in g['edges'].items())
        lines.append(f'| `{pkg}` | {", ".join(g["allowed"]) or "—"} | {now or "—"} |')
    if note.get('shared'):
        lines.append('')
        lines.append('Anyone may import: ' + ', '.join(f'`{s}`' for s in note['shared']))
    return '\n'.join(lines)


def summary_markdown(cfg, rules, findings, skipped, ctx, scope_rev=None):
    by_rule = {}
    for f in findings:
        by_rule.setdefault(f.rule.id, []).append(f)
    warns = sum(1 for f in findings if f.rule.severity == 'warn')
    errors = len(findings) - warns
    repo = cfg.get('repo', {}).get('name', os.path.basename(ROOT))
    lines = [f'## Architecture check · {repo}', '',
             f'**{errors} error(s), {warns} warning(s)** from {len(rules) - len(skipped)} rule(s)' +
             (f', files changed since `{scope_rev}`' if scope_rev else '') +
             '. Full list: the `arch-report` artifact (arch-report.json).', '',
             '| rule | area | severity | count | top files |', '|---|---|---|---:|---|']
    for rule in sorted(rules, key=lambda r: (-len(by_rule.get(r.id, [])), r.id)):
        if any(s['rule'] == rule.id for s in skipped):
            continue
        items = by_rule.get(rule.id, [])
        tops = ', '.join(f'`{f}` {n}' for f, n in top_files(items))
        sev = '**error**' if rule.severity == 'error' else 'warn'
        lines.append(f'| `{rule.id}` | {rule.area} | {sev} | {len(items)} | {tops or "—"} |')
    for s in skipped:
        lines.append(f'| `{s["rule"]}` | | skipped | | {s["reason"]} |')
    for rid, note in ctx.notes.items():
        if 'graph' in note:
            lines += ['', f'### Package imports (`{rid}`)', '', graph_markdown(note)]
    return '\n'.join(lines) + '\n'


def report_json(cfg, rules, findings, skipped, ctx, scope_rev=None):
    by_rule = {}
    for f in findings:
        by_rule.setdefault(f.rule.id, []).append(f)
    try:
        rev = git(ctx.root, 'rev-parse', 'HEAD').strip()
    except (OSError, subprocess.CalledProcessError):  # Not logged: outside git the report just has no rev
        rev = ''
    return {
        'version': 1,
        'repo': cfg.get('repo', {}).get('name', ''),
        'rev': rev,
        'changed_since': scope_rev,
        'totals': {'error': sum(1 for f in findings if f.rule.severity == 'error'),
                   'warn': sum(1 for f in findings if f.rule.severity == 'warn')},
        'rules': [{'id': r.id, 'area': r.area, 'severity': r.severity, 'description': r.description, 'doc': r.doc,
                   'hint': r.hint, 'count': len(by_rule.get(r.id, [])),
                   'seconds': ctx.notes.get(r.id, {}).get('seconds')} for r in rules],
        'skipped': skipped,
        'graphs': {rid: n['graph'] for rid, n in ctx.notes.items() if 'graph' in n},
        'findings': [f.as_dict() for f in findings],
    }


def console_report(rules, findings, skipped, ctx, limit, show_graph):
    by_rule = {}
    for f in findings:
        by_rule.setdefault(f.rule.id, []).append(f)
    out = []
    for rule in rules:
        items = by_rule.get(rule.id, [])
        if not items:
            continue
        out.append(f'[{rule.severity}] {rule.id} ({rule.area}): {len(items)} · {rule.description}')
        for f in items[:limit]:
            where = f'{f.file}:{f.line}' if f.file and f.line else (f.file or '(repo)')
            out.append(f'    {where}  {f.message}')
        if len(items) > limit:
            out.append(f'    … {len(items) - limit} more (--all, or --json)')
        if rule.hint:
            out.append(f'    fix: {rule.hint}' + (f' ({rule.doc})' if rule.doc else ''))
    for s in skipped:
        if 'cannot load' in s['reason'] or 'not checked out' in s['reason']:
            out.append(f'[skipped] {s["rule"]}: {s["reason"]}')
    if show_graph:
        for rid, note in ctx.notes.items():
            if 'graph' in note:
                out.append(f'\n{rid}: package imports (✗ = not allowed)')
                for pkg, g in note['graph'].items():
                    now = ', '.join(f'{"✗" if any(m.split(".")[0] == d for m in g["flagged"]) else ""}{d}'
                                    for d in g['edges'])
                    out.append(f'    {pkg:15} → {now or "-"}')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--changed', metavar='GIT_REV', help='only files changed since GIT_REV (and rules they touch)')
    ap.add_argument('--rule', action='append', default=[], help='run only this rule id (repeatable, or a,b)')
    ap.add_argument('--area', action='append', default=[], help='run only rules of this area')
    ap.add_argument('--json', metavar='PATH', help='write the full report as JSON')
    ap.add_argument('--strict', action='store_true', help='treat warnings as errors (exit 1 on any finding)')
    ap.add_argument('--all', action='store_true', help='print every finding (default: 10 per rule)')
    ap.add_argument('--graph', action='store_true', help='print the package import graph')
    ap.add_argument('--list', action='store_true', help='list the rules and exit')
    ap.add_argument('--github', action='store_true', default=os.environ.get('GITHUB_ACTIONS') == 'true',
                    help='write GitHub annotations and the step summary (on by default in GitHub Actions)')
    ap.add_argument('--root', default=ROOT, help=argparse.SUPPRESS)
    ap.add_argument('--config', help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)
    try:
        cfg = load_config(root, args.config)
        rules = load_rules(cfg)
    except (ConfigError, OSError, ValueError) as e:
        print(f'arch check: bad config: {e}')
        return 2
    wanted = {r for item in args.rule for r in item.split(',') if r}
    unknown = wanted - {r.id for r in rules}
    if unknown:
        print('arch check: unknown rule(s): ' + ', '.join(sorted(unknown)))
        return 2
    rules = [r for r in rules if (not wanted or r.id in wanted) and (not args.area or r.area in args.area)]
    if args.list:
        for r in rules:
            print(f'{r.id:38} {r.area:12} {r.severity:5} {r.description}')
        return 0
    scope = None
    if args.changed:
        try:
            scope = changed_files(root, args.changed)
        except (OSError, subprocess.CalledProcessError) as e:
            print(f'arch check: git diff against {args.changed} failed: {e}')
            return 2
    try:
        findings, skipped, ctx = run(root, cfg, rules, scope)
    except ConfigError as e:
        print(f'arch check: bad config: {e}')
        return 2
    limit = 10 ** 9 if args.all else 10
    for line in console_report(rules, findings, skipped, ctx, limit, args.graph):
        print(line)
    errors = sum(1 for f in findings if f.rule.severity == 'error')
    warns = len(findings) - errors
    print(f'arch check: {len(rules) - len(skipped)} rule(s) run, {errors} error(s), {warns} warning(s)'
          + (f' in files changed since {args.changed}' if args.changed else ''))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(report_json(cfg, rules, findings, skipped, ctx, args.changed), f, indent=1)
    if args.github:
        cap = cfg.get('report', {}).get('annotations_per_rule', 10)
        for line in annotations(rules, findings, cap, args.strict):
            print(line)
        summary = os.environ.get('GITHUB_STEP_SUMMARY')
        if summary:
            with open(summary, 'a', encoding='utf-8') as f:
                f.write(summary_markdown(cfg, rules, findings, skipped, ctx, args.changed))
    if errors or (args.strict and findings):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
