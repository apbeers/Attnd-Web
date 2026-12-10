#!/usr/bin/env python3
"""Keep a repo's docs/ true to its code (standard library only; the same file in attnd-web, attnd-ios, attnd-android).

    python3 scripts/docs/check.py            # check; exit 1 on errors
    python3 scripts/docs/check.py --write    # also rewrite the generated parts (rules, indexes, [generated] commands)
    python3 scripts/docs/check.py --changed origin/develop   # warn about docs whose files changed without them

What it checks (config: docs/docs.toml):
- every docs/**/*.md has front matter: kind, summary, read-when, owns (globs of the files it describes);
- every source file the config lists under [coverage] is owned by some doc;
- backticked file names and paths in CLAUDE.md and docs/ exist (here, or in a sibling repo checked out next to it);
- relative links resolve;
- size budgets: CLAUDE.md lines, characters per doc (Claude Code cuts on-demand files at 40,000 characters);
- reference docs and CLAUDE.md hold no history ("owner, Nov 21", "batch 7"…): that goes in docs/decisions.md;
- the generated parts are current: .claude/rules/docs/*.md (one path-scoped rule per doc, from its `owns`),
  the index in docs/README.md and the "Read before" list in CLAUDE.md;
- environment variables the code reads are listed in the env doc; files the config lists are named in their index doc.

Doc kinds: reference (how it works now), shared-spec (rules both apps implement, attnd-web only), spec (an agreed spec
of one repo, with its dated updates), decision (the dated log), plan (agreed, not built, or a running checklist),
snapshot (a dated review or handoff, frozen), generated.
"""
import argparse
import fnmatch
import os
import re
import subprocess
import sys

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 (older macOS runners)
    tomllib = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KINDS = {'reference', 'shared-spec', 'spec', 'decision', 'plan', 'snapshot', 'generated'}
NO_HISTORY_KINDS = {'reference', 'shared-spec'}  # generated text comes from code (docstrings), checked there
HISTORY = [
    (re.compile(r'\bowner[,:]? \(?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d'), 'an owner decision with a date'),
    (re.compile(r'\((?:owner|the owner)[,):]'), 'an "(owner…)" note'),
    (re.compile(r'\bbatch \d+\b', re.I), 'a batch number'),
    (re.compile(r'\bfix round\b', re.I), 'a fix round'),
    (re.compile(r'\b(?:build|TestFlight) 1\d\d\b'), 'a build number'),
    (re.compile(r'\((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}, 20\d\d\)'), 'a dated note'),
]
EXT = ('py|html|js|cjs|css|md|toml|json|jsonl|yml|yaml|sh|swift|kt|kts|gradle|plist|entitlements|xcconfig|m|xml|'
       'properties|command|txt|png|webp|svg|cfg|ini|lock')
PATH_TOKEN = re.compile(r'^(?:\.\./[A-Za-z-]+/)?[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)*\.(?:' + EXT + r')$')
START, END = '<!-- generated:{name} -->', '<!-- /generated:{name} -->'
SIBLINGS = {'attnd-web': 'Attnd-Web', 'attnd-ios': 'Attnd-iOS', 'attnd-android': 'Attnd-Android'}


# --- small parsers -------------------------------------------------------------------------------------------------

def load_config():
    path = os.path.join(ROOT, 'docs', 'docs.toml')
    with open(path, 'rb') as f:
        if tomllib:
            return tomllib.load(f)
        return _mini_toml(f.read().decode())


def _mini_toml(text):
    """Enough TOML for docs.toml when tomllib is missing: [tables], key = "str" | int | ["list", …] (one line)."""
    out, table = {}, None
    for raw in text.splitlines():
        line = raw.split(' #')[0].strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('['):
            table = out.setdefault(line.strip('[]').strip(), {})
            continue
        key, _, value = line.partition('=')
        target = table if table is not None else out
        target[key.strip().strip('"')] = _toml_value(value.strip())
    return out


def _toml_value(v):
    if v.startswith('['):
        return [x.strip().strip('"').replace('\\\\', '\\') for x in v.strip('[]').split(',') if x.strip()]
    if v.startswith('"'):
        return v[1:-1].replace('\\\\', '\\')
    return int(v)


def front_matter(text):
    """The YAML-ish block between --- lines: `key: value` and `key:` + `  - item` lists. (meta, body, ok)."""
    if not text.startswith('---\n'):
        return {}, text, False
    end = text.find('\n---\n', 4)
    if end < 0:
        return {}, text, False
    meta, key = {}, None
    for line in text[4:end].splitlines():
        if line.startswith('  - ') and key:
            meta.setdefault(key, []).append(line[4:].strip().strip('"'))
        elif ':' in line:
            key, _, value = line.partition(':')
            key, value = key.strip(), value.strip()
            meta[key] = value.strip('"') if value else []
    return meta, text[end + 5:], True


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


def repo_files(root):
    try:
        out = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard'], cwd=root,
                             capture_output=True, text=True, check=True).stdout
        return [p for p in out.splitlines() if os.path.exists(os.path.join(root, p))]
    except (OSError, subprocess.CalledProcessError):  # not a git checkout: walk it
        found = []
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith('.') and x not in ('build', 'node_modules', '.venv')]
            found += [os.path.relpath(os.path.join(d, f), root) for f in files]
        return found


# --- the checks ----------------------------------------------------------------------------------------------------

class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, where, msg):
        self.errors.append(f'{where}: {msg}')

    def warn(self, where, msg):
        self.warnings.append(f'{where}: {msg}')


def load_docs(report):
    docs = {}
    for d, _, files in os.walk(os.path.join(ROOT, 'docs')):
        for f in sorted(files):
            if not f.endswith('.md'):
                continue
            rel = os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, '/')
            with open(os.path.join(d, f), encoding='utf-8') as fh:
                text = fh.read()
            meta, body, ok = front_matter(text)
            if not ok:
                report.error(rel, 'no front matter (--- kind / summary / read-when / owns ---)')
                continue
            for key in ('kind', 'summary', 'read-when'):
                if not meta.get(key):
                    report.error(rel, f'front matter has no "{key}"')
            if meta.get('kind') and meta['kind'] not in KINDS:
                report.error(rel, f'unknown kind "{meta["kind"]}" (one of {", ".join(sorted(KINDS))})')
            owns = meta.get('owns') or []
            if isinstance(owns, str):
                owns = [owns]
            meta['owns'] = owns
            for key in ('shared', 'see'):
                if isinstance(meta.get(key), str):
                    meta[key] = [meta[key]]
            docs[rel] = {'meta': meta, 'body': body, 'text': text}
    return docs


def check_coverage(cfg, docs, files, report):
    cov = cfg.get('coverage', {})
    include = [glob_re(g) for g in cov.get('include', [])]
    exclude = [glob_re(g) for g in cov.get('exclude', [])]
    owners = [(rel, [glob_re(g) for g in d['meta']['owns']]) for rel, d in docs.items()]
    for rel, d in docs.items():
        for g in d['meta']['owns']:
            rx = glob_re(g)
            if not any(rx.match(f) for f in files):
                report.error(rel, f'owns "{g}", which matches no file')
    unowned = []
    for f in files:
        if not any(rx.match(f) for rx in include) or any(rx.match(f) for rx in exclude):
            continue
        if not any(any(rx.match(f) for rx in globs) for _, globs in owners):
            unowned.append(f)
    if unowned:
        dirs = sorted({os.path.dirname(f) or f for f in unowned})
        report.error('coverage', f'{len(unowned)} file(s) no doc owns (add a glob to a doc\'s owns): ' +
                     ', '.join(dirs[:25]) + (' …' if len(dirs) > 25 else ''))


def sibling_roots(cfg):
    roots = {}
    me = cfg.get('repo', {}).get('name', '')
    parent = os.path.dirname(ROOT)
    for key, folder in SIBLINGS.items():
        if key == me:
            continue
        path = os.path.join(parent, folder)
        if os.path.isdir(os.path.join(path, '.git')) or os.path.isfile(os.path.join(path, 'CLAUDE.md')):
            roots[key] = path
    return roots


def check_paths(cfg, sources, files, report, kinds):
    allow = set(cfg.get('paths', {}).get('allow_missing', []))
    names = {os.path.basename(f) for f in files}
    tails = set(files)
    siblings = sibling_roots(cfg)
    sib_files = {k: repo_files(p) for k, p in siblings.items()}
    for k, fs in sib_files.items():
        names |= {os.path.basename(f) for f in fs}
    all_paths = list(files) + [f for fs in sib_files.values() for f in fs]

    def exists(token):
        if token in allow or os.path.basename(token) in allow:
            return True
        if token.startswith('../'):
            folder, _, rest = token[3:].partition('/')
            if not os.path.isdir(os.path.join(os.path.dirname(ROOT), folder)):
                return None  # that repo isn't checked out here
            return os.path.exists(os.path.join(os.path.dirname(ROOT), folder, rest))
        if '/' not in token:
            return token in names
        if token in tails or os.path.exists(os.path.join(ROOT, token)):
            return True
        return any(p == token or p.endswith('/' + token) for p in all_paths)

    missing_siblings = len(siblings) < len(SIBLINGS) - 1
    for rel, text in sources.items():
        if kinds.get(rel) in ('snapshot', 'decision', 'plan'):  # history and plans may name files gone or to come
            continue
        in_fence = False
        for n, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith('```'):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for token in re.findall(r'`([^`\n]+)`', line):
                token = token.strip()
                if not PATH_TOKEN.match(token) or token.startswith(('http', '/')):
                    continue
                found = exists(token)
                if not found:
                    where = f'{rel}:{n}'
                    if found is None or missing_siblings:
                        report.warn(where, f'`{token}` not found (a sibling repo isn\'t checked out next to this one)')
                    else:
                        report.error(where, f'`{token}` doesn\'t exist (renamed or deleted? fix the doc, or drop the '
                                            'backticks if it is a runtime file)')
            for target in re.findall(r'\]\(([^)\s]+)\)', line):
                if target.startswith(('http', 'mailto:', '#', '/')):
                    continue
                path = target.split('#')[0]
                base = os.path.dirname(os.path.join(ROOT, rel))
                full = os.path.normpath(os.path.join(base, path))
                outside = not full.startswith(ROOT + os.sep) and full != ROOT
                if outside and not os.path.isdir(os.path.join(os.path.dirname(ROOT),
                                                              os.path.relpath(full, os.path.dirname(ROOT)).split(os.sep)[0])):
                    report.warn(f'{rel}:{n}', f'link to {target}: that repo isn\'t checked out here')
                    continue
                if path and not os.path.exists(full):
                    report.error(f'{rel}:{n}', f'link to {target} doesn\'t resolve')


def check_budgets(cfg, docs, report):
    b = cfg.get('budgets', {})
    max_lines, max_chars = b.get('claude_md_lines', 200), b.get('doc_chars', 40000)
    with open(os.path.join(ROOT, 'CLAUDE.md'), encoding='utf-8') as f:
        lines = f.read().count('\n')
    if lines > max_lines:
        report.error('CLAUDE.md', f'{lines} lines, over the budget of {max_lines}: move detail into a doc')
    for rel, d in docs.items():
        if len(d['text']) > max_chars:
            report.error(rel, f'{len(d["text"]):,} characters, over {max_chars:,} (Claude Code cuts on-demand files '
                              'there): split it')


def check_history(sources, docs, report):
    for rel, text in sources.items():
        kind = docs.get(rel, {}).get('meta', {}).get('kind', 'reference')
        if rel != 'CLAUDE.md' and kind not in NO_HISTORY_KINDS:
            continue
        text = re.sub(r'<!-- generated:([a-z-]+) -->.*?<!-- /generated:\1 -->', lambda m: '\n' * m.group(0).count('\n'),
                      text, flags=re.S)
        for n, line in enumerate(text.splitlines(), 1):
            for rx, what in HISTORY:
                if rx.search(line):
                    report.error(f'{rel}:{n}', f'{what} in a {kind} doc: say how it works now and put the decision '
                                               'in docs/decisions.md')
                    break


def check_env(cfg, files, report):
    env = cfg.get('env')
    if not env:
        return
    rx = re.compile(env['pattern'])
    wanted = set()
    for g in env['sources']:
        grx = glob_re(g)
        for f in files:
            if grx.match(f):
                with open(os.path.join(ROOT, f), encoding='utf-8', errors='replace') as fh:
                    wanted |= set(rx.findall(fh.read()))
    wanted -= set(env.get('ignore', []))
    with open(os.path.join(ROOT, env['doc']), encoding='utf-8') as fh:
        doc = fh.read()
    listed = set()
    for line in doc.splitlines():  # `APP_MIN_VERSION_IOS` / `_ANDROID` names APP_MIN_VERSION_ANDROID too
        last = ''
        for tok in re.findall(r'`([A-Z_][A-Z0-9_]*)(?:_\*|_<[A-Z]+>)?`', line):
            if tok.startswith('_') and last:
                listed.add(re.sub(r'_[A-Z0-9]+$', tok, last))
            elif not tok.startswith('_'):
                last = tok
                listed.add(tok)
    prefixes = [m[:-1] for m in re.findall(r'`([A-Z][A-Z0-9_]+_)(?:\*|<[A-Z]+>)`', doc)]
    missing = sorted(v for v in wanted if v not in listed and not any(v.startswith(p) for p in prefixes))
    if missing:
        report.error(env['doc'], 'environment variables the code reads but the doc doesn\'t list: ' + ', '.join(missing))


def check_index_lists(cfg, files, report):
    for doc, globs in cfg.get('must_list', {}).items():
        with open(os.path.join(ROOT, doc), encoding='utf-8') as fh:
            text = fh.read()
        words = set(re.findall(r'[A-Za-z0-9_.\-]+', text))  # in backticks, tables or a fenced tree alike
        rxs = [glob_re(g) for g in globs]
        missing = sorted(f for f in files if any(rx.match(f) for rx in rxs) and os.path.basename(f) not in words)
        if missing:
            report.error(doc, f'{len(missing)} file(s) not described: ' + ', '.join(missing[:30]) +
                         (' …' if len(missing) > 30 else ''))


# --- generated parts -----------------------------------------------------------------------------------------------

def shared_link(cfg, path):
    """A shared doc of attnd-web, as a relative path from this repo (the checkouts sit side by side)."""
    if cfg.get('repo', {}).get('name') == 'attnd-web':
        return f'docs/{path}'
    return f'../Attnd-Web/docs/{path}'


def render_rules(cfg, docs):
    out = {}
    for rel, d in sorted(docs.items()):
        m = d['meta']
        if not m['owns'] or m.get('kind') in ('snapshot', 'decision'):
            continue
        name = re.sub(r'[^a-z0-9]+', '-', rel[len('docs/'):-3].lower()).strip('-')
        shared = m.get('shared') or []
        lines = ['---', 'paths:'] + [f'  - "{g}"' for g in m['owns']] + ['---', '',
                 '<!-- Generated by scripts/docs/check.py --write from the front matter of ' + rel + '. -->', '',
                 f'These files are described in `{rel}`: {m["summary"]}', '',
                 f'Read `{rel}` before changing them. When their behaviour changes, update that doc in the same commit '
                 '(`python3 scripts/docs/check.py` says which doc owns a file).']
        if shared:
            lines += ['', 'How it works across the platform (attnd-web is the coordinating repo; if it isn\'t checked '
                      'out next to this one, add the repository apbeers/Attnd-Web to the session and read it there):']
            lines += [f'- `{shared_link(cfg, s)}`' for s in shared]
        out[f'.claude/rules/docs/{name}.md'] = '\n'.join(lines) + '\n'
    return out


def render_index(docs, compact):
    groups = {}
    for rel, d in sorted(docs.items()):
        groups.setdefault(os.path.dirname(rel), []).append((rel, d['meta']))
    lines = []
    for folder in sorted(groups):
        if not compact:
            lines += ['', f'### `{folder}/`', '', '| Doc | What it covers | Read when |', '|---|---|---|']
        for rel, m in groups[folder]:
            if compact:
                if m.get('kind') in ('snapshot', 'decision'):
                    continue
                lines.append(f'- `{rel}`: {m["read-when"]}')
            else:
                lines.append(f'| [`{os.path.basename(rel)}`]({os.path.relpath(rel, "docs")}) | {m["summary"]} '
                             f'({m["kind"]}) | {m["read-when"]} |')
    return '\n'.join(lines).strip('\n')


def splice(text, name, content):
    start, end = START.format(name=name), END.format(name=name)
    a, b = text.find(start), text.find(end)
    if a < 0 or b < 0:
        return None
    return text[:a + len(start)] + '\n' + content + '\n' + text[b:]


def generated_files(cfg, docs):
    out = render_rules(cfg, docs)
    for target, name, compact in (('docs/README.md', 'index', False), ('CLAUDE.md', 'read-before', True)):
        path = os.path.join(ROOT, target)
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                text = f.read()
            new = splice(text, name, render_index({k: v for k, v in docs.items() if k != 'docs/README.md'}, compact))
            if new is not None:
                out[target] = new
    return out


def sync_generated(cfg, docs, write, report):
    wanted = generated_files(cfg, docs)
    rules_dir = os.path.join(ROOT, '.claude', 'rules', 'docs')
    existing = set()
    if os.path.isdir(rules_dir):
        existing = {f'.claude/rules/docs/{f}' for f in os.listdir(rules_dir) if f.endswith('.md')}
    stale = []
    for rel, content in wanted.items():
        path = os.path.join(ROOT, rel)
        current = open(path, encoding='utf-8').read() if os.path.exists(path) else None
        if current != content:
            stale.append(rel)
            if write:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(content)
    for rel in sorted(existing - set(wanted)):
        stale.append(rel)
        if write:
            os.remove(os.path.join(ROOT, rel))
    if stale and not write:
        report.error('generated', 'out of date (run python3 scripts/docs/check.py --write): ' + ', '.join(stale))
    return stale


def run_generators(cfg, report):
    """--write also runs the repo's own doc generators (docs.toml [generated] commands, e.g. a Django management
    command); a generator that can't run here (no uv, no Django) is a warning, its own check reports a stale doc."""
    for command in cfg.get('generated', {}).get('commands', []):
        try:
            out = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            report.warn('generated', f'{" ".join(command)} did not run: {e}')
            continue
        if out.returncode:
            report.warn('generated', f'{" ".join(command)} failed: {(out.stderr or out.stdout).strip()[-300:]}')
        else:
            print((out.stdout.strip().splitlines() or [' '.join(command)])[-1])


def changed_warnings(base, docs, report):
    try:
        out = subprocess.run(['git', 'diff', '--name-only', f'{base}...HEAD'], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as e:
        report.warn('changed', f'git diff against {base} failed: {e}')
        return
    changed = set(out)
    for rel, d in sorted(docs.items()):
        if rel in changed or d['meta'].get('kind') in ('snapshot', 'decision', 'generated'):
            continue
        rxs = [glob_re(g) for g in d['meta']['owns']]
        hit = sorted(f for f in changed if any(rx.match(f) for rx in rxs))
        if hit:
            report.warn(rel, f'{len(hit)} file(s) it owns changed and it didn\'t (still true?): ' + ', '.join(hit[:6]))


def owners_of(path, docs):
    return [rel for rel, d in docs.items() if any(glob_re(g).match(path) for g in d['meta']['owns'])]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--write', action='store_true', help='rewrite the generated parts first')
    ap.add_argument('--changed', metavar='GIT_REV', help='warn about docs whose owned files changed since GIT_REV')
    ap.add_argument('--owner', metavar='PATH', help='print the docs that own PATH and exit')
    args = ap.parse_args(argv)
    cfg, report = load_config(), Report()
    docs = load_docs(report)
    if args.owner:
        print('\n'.join(owners_of(args.owner, docs)) or 'no doc owns it')
        return 0
    files = [f.replace(os.sep, '/') for f in repo_files(ROOT)]
    if args.write:
        run_generators(cfg, report)
    written = sync_generated(cfg, docs, args.write, report)
    if written and args.write:
        print('rewrote: ' + ', '.join(written))
        files = [f.replace(os.sep, '/') for f in repo_files(ROOT)]
    sources = {rel: d['text'] for rel, d in docs.items()}
    with open(os.path.join(ROOT, 'CLAUDE.md'), encoding='utf-8') as f:
        sources['CLAUDE.md'] = f.read()
    check_coverage(cfg, docs, files, report)
    check_paths(cfg, sources, files, report, {rel: d['meta'].get('kind') for rel, d in docs.items()})
    check_budgets(cfg, docs, report)
    check_history(sources, docs, report)
    check_env(cfg, files, report)
    check_index_lists(cfg, files, report)
    if args.changed:
        changed_warnings(args.changed, docs, report)
    for w in report.warnings:
        print('warning: ' + w)
    for e in report.errors:
        print('error: ' + e)
    print(f'docs check: {len(docs)} docs, {len(report.errors)} error(s), {len(report.warnings)} warning(s)')
    return 1 if report.errors else 0


if __name__ == '__main__':
    sys.exit(main())
