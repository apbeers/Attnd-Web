"""The architecture check engine (scripts/arch/check.py, docs/system/architecture-checks.md): rule loading, each matcher,
severities and the exit code, --changed, the JSON report, GitHub output, and the copies in the app repos."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import textwrap
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR)
ENGINE = ROOT / 'scripts' / 'arch' / 'check.py'
_spec = importlib.util.spec_from_file_location('arch_check', ENGINE)
arch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(arch)


class Repo:
    """A throwaway repo: files + docs/arch.toml."""

    def __init__(self, files, toml, git=False):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for rel, text in files.items():
            self.write(rel, text)
        self.write('docs/arch.toml', textwrap.dedent(toml))
        if git:
            self.git('init', '-q', '-b', 'main')
            self.git('add', '-A')
            self.git('-c', 'user.email=t@example.com', '-c', 'user.name=t', 'commit', '-q', '-m', 'base')

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True)

    def run(self, *argv, env=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, env or {}, clear=False):
            os.environ.pop('GITHUB_ACTIONS', None) if not env or 'GITHUB_ACTIONS' not in env else None
            code = arch.main(['--root', str(self.root), *argv])
        return code, out.getvalue()

    def findings(self, *argv):
        report = self.root / 'report.json'
        code, out = self.run('--json', str(report), *argv)
        return code, json.loads(report.read_text())

    def close(self):
        self.tmp.cleanup()


def rule(rid, matcher, severity='warn', area='conventions', **options):
    lines = ['[[rule]]', f'id = "{rid}"', f'area = "{area}"', f'severity = "{severity}"', f'matcher = "{matcher}"',
             f'description = "{rid}"', 'hint = "fix it"', 'doc = "docs/x.md"']
    for key, value in options.items():
        lines.append(f'{key} = {json.dumps(value)}' if not isinstance(value, dict) else
                     f'{key} = {{ ' + ', '.join(f'{json.dumps(k)} = {json.dumps(v)}' for k, v in value.items()) + ' }')
    return '\n'.join(lines) + '\n'


class ArchTestCase(SimpleTestCase):
    def repo(self, files, *rules, git=False, extra=''):
        r = Repo(files, '[repo]\nname = "t"\n' + extra + '\n'.join(rules), git=git)
        self.addCleanup(r.close)
        return r

    def found(self, repo, *argv):
        _, report = repo.findings(*argv)
        return [(f['rule'], f['file'], f['line']) for f in report['findings']]


class LoadingTests(ArchTestCase):
    def test_bad_config_exits_2(self):
        for bad in (rule('a', 'pattern', severity='fatal', pattern='x'), rule('a', 'pattern', area='misc', pattern='x'),
                    rule('a', 'nope'), rule('a', 'pattern', pattern='x') + rule('a', 'pattern', pattern='y'),
                    '[[rule]]\nid = "a"\n'):
            code, out = self.repo({'a.py': ''}, bad).run()
            self.assertEqual(code, 2, bad)
            self.assertIn('bad config', out)

    def test_unknown_rule_and_list(self):
        r = self.repo({'a.py': ''}, rule('one', 'pattern', pattern='x'))
        self.assertEqual(r.run('--rule', 'two')[0], 2)
        code, out = r.run('--list')
        self.assertEqual(code, 0)
        self.assertIn('one', out)

    def test_this_repos_rules_load(self):
        cfg = arch.load_config(str(ROOT))
        rules = arch.load_rules(cfg)
        self.assertTrue(all(r.severity in arch.SEVERITIES for r in rules))
        from attnd import arch_rules
        for r in rules:
            if r.matcher.startswith('django:'):
                self.assertTrue(hasattr(arch_rules, r.matcher.split(':')[1]), r.id)


class MatcherTests(ArchTestCase):
    def test_pattern(self):
        r = self.repo({
            'a.css': '@media (max-width: 600px) {}\n@media (max-width: 700px) {}\n',
            'b.css': '@media (max-width: 700px) {}\n',
            'c.js': 'alert(1) // confirm(2)\nx.alert(3)\n',
            'd.html': '<img src="a" width="1" height="2">\n<img src="b">\n<img src="c">\n',
            'e.html': '{% component "x" %}<img src="b">\n',
        }, rule('media', 'pattern', paths=['*.css'], pattern=r'@media[^{]*?(\((?:min|max)-width:[^)]*\))',
                allow_values=['(max-width: 600px)'], allow=['b.css']),
            rule('dialogs', 'pattern', paths=['*.js'], pattern=r'(?<![\w.])(?:confirm|alert)\s*\(', ignore_after='//'),
            rule('img', 'pattern', paths=['*.html'], pattern=r'<img\b[^>]*>', unless=r'(?=.*\bwidth=)(?=.*\bheight=)',
                 file_unless=r'\{% component', once_per_file=True))
        self.assertEqual(self.found(r), [('dialogs', 'c.js', 1), ('img', 'd.html', 2), ('media', 'a.css', 2)])

    def test_required(self):
        r = self.repo({'a.css': 'phone\n', 'b.css': 'wide\n'}, rule('req', 'required', paths=['*.css'], patterns=['phone']))
        self.assertEqual(self.found(r), [('req', 'b.css', 1)])

    def test_python_imports_and_calls(self):
        r = self.repo({
            'app/a.py': 'import requests\nfrom django.core.mail import send_mail\nprint("x")\nsend_mail()\n',
            'app/ok.py': 'import requests\n',
            'app/c.py': 'from django.core import mail\nmail.send_mail()\nimport requests_toolbelt\n',
        }, rule('http', 'python', imports=['requests'], allow={'app/ok.py': 'the client'}),
            rule('mail', 'python', imports=['django.core.mail.send_mail'], calls=['send_mail']),
            rule('print', 'python', calls=['print']))
        self.assertEqual(self.found(r), [('http', 'app/a.py', 1), ('mail', 'app/a.py', 2), ('mail', 'app/a.py', 4),
                                         ('mail', 'app/c.py', 2), ('print', 'app/a.py', 3)])

    def test_layering_and_graph(self):
        r = self.repo({
            'core/models.py': 'from feature import views\nimport kit.helpers\n',
            'feature/views.py': 'from core.models import X\nfrom other import service\nfrom other.views import v\n',
            'other/service.py': 'from feature import views\n',
            'other/tests.py': 'from feature import views\n',
            'kit/helpers.py': '',
        }, rule('layers', 'layering', area='layering', packages=['kit', 'core', 'feature', 'other'], shared=['kit'],
                allow={'feature': ['core', 'other'], 'other': ['feature.views']},
                deny={'feature': ['other.views']}, exempt={'**/tests.py': 'tests'}))
        _, report = r.findings()
        got = [(f['file'], f['message']) for f in report['findings']]
        self.assertEqual(got, [('core/models.py', 'core imports feature.views (not in core\'s allowed imports)'),
                               ('feature/views.py', 'feature imports other.views (not in feature\'s allowed imports)')])
        graph = report['graphs']['layers']
        self.assertEqual(graph['core']['edges'], {'feature': 1, 'kit': 1})
        self.assertEqual(graph['feature']['flagged'], {'other.views': 1})
        self.assertEqual(graph['other']['edges'], {'feature': 1})  # tests are exempt

    def test_queries(self):
        r = self.repo({'app/views.py': '''
            def a(request, pk):
                return Event.objects.get(pk=pk)
            def b(request, event, pk):
                return Location.objects.filter(event=event, pk=pk)
            def c(request, pk):
                return get_object_or_404(Location, pk=pk)
            @requires('x.view')
            def d(request, pk):
                def inner():
                    return Event.objects.get(pk=pk)
                return inner()
            def e(request, pk):
                return Event.objects.get(pk=pk)
            def f(request):
                return Other.objects.get(pk=1)
        '''}, rule('q', 'queries', area='data', paths=['app/views.py'], models=['Event', 'Location'],
                   scoped_by=['event'], scoping_decorators=['requires'], allow={'app/views.py::e': 'checked after'}))
        self.assertEqual(self.found(r), [('q', 'app/views.py', 3), ('q', 'app/views.py', 7)])

    def test_silent_except(self):
        r = self.repo({'a.py': '''
            try: x()
            except ValueError:
                pass
            try: x()
            except ValueError as e:
                logger.warning('no %s', e)
            try: x()
            except ValueError:
                raise
            try: x()
            except ValueError:  # Not logged: junk input is refused below
                pass
            try: x()
            except:
                log.error('x')
            try: x()
            except KeyError:
                return log.caught(e, 'x')
        '''}, rule('ex', 'silent_except', paths=['*.py']))
        self.assertEqual(self.found(r), [('ex', 'a.py', 3), ('ex', 'a.py', 15)])

    def test_log_catalogue(self):
        r = self.repo({
            'cat.json': json.dumps({'events': {'net.ok': {}}}),
            'a.py': 'from diagnostics import log\nlog.info("net.ok")\nlog.warning("net.nope", "x")\nlog.info(name)\n',
            'b.py': 'import logging\nlog = logging.getLogger()\nlog.info("anything %s", 1)\n',
        }, rule('cat', 'log_catalogue', paths=['*.py'], catalogue='cat.json'))
        self.assertEqual(self.found(r), [('cat', 'a.py', 3)])

    def test_dependencies(self):
        r = self.repo({
            'pyproject.toml': '[project]\ndependencies = ["Django==6.1", "left_pad>=1", "psycopg[binary]==3"]\n'
                              '[dependency-groups]\ndev = ["tblib==3"]\n',
            'libs.versions.toml': '[libraries]\na = { module = "androidx.core:core-ktx", version.ref = "x" }\n'
                                  'b = "com.squareup.okhttp3:okhttp:4.12.0"\n',
        }, rule('py', 'dependencies', area='packages', manifest='pyproject.toml', approved=['django', 'psycopg']),
            rule('kt', 'dependencies', area='packages', manifest='libs.versions.toml', format='gradle-catalog',
                 approved=['androidx.*']))
        _, report = r.findings()
        self.assertEqual([(f['rule'], f['message']) for f in report['findings']],
                         [('kt', 'com.squareup.okhttp3:okhttp is not an approved dependency'),
                          ('py', 'left_pad is not an approved dependency'), ('py', 'tblib is not an approved dependency')])

    def test_docs_check(self):
        r = self.repo({'scripts/docs/check.py': 'print("error: docs/a.md:3: a broken link")\nprint("warning: x: y")\n'
                                                'print("error: coverage: 2 file(s) no doc owns")\nraise SystemExit(1)\n'},
                      rule('docs', 'docs_check'))
        _, report = r.findings()
        self.assertEqual([(f['file'], f['line'], f['message']) for f in report['findings']],
                         [('', 0, '2 file(s) no doc owns'), ('docs/a.md', 3, 'a broken link')])

    def test_plugin_rules_and_crashes(self):
        r = self.repo({'tools/arch_plugin_t1.py': '''
            def ok(rule, ctx):
                yield 'a.py', 2, f"{rule.opt('word')} found"
                yield {'file': '', 'message': 'repo-wide'}
            def broken(rule, ctx):
                raise RuntimeError('boom')
        ''', 'a.py': ''}, rule('p1', 'mine:ok', word='thing'), rule('p2', 'mine:broken'), rule('p3', 'mine:missing'),
            extra='[plugins.mine]\nmodule = "arch_plugin_t1"\npath = "tools"\n')
        code, out = r.run('--rule', 'p1,p2')
        self.assertEqual(code, 0)
        self.assertIn('a.py:2  thing found', out)
        self.assertIn('the rule crashed: RuntimeError: boom', out)
        self.assertEqual(r.run('--rule', 'p3')[0], 2)  # a matcher the module doesn't have is a config error


class BraceLanguageTests(ArchTestCase):
    """The Swift / Kotlin matchers the app repos use (silent_catch, code_only patterns)."""

    def test_blank_code_keeps_offsets(self):
        src = 'let a = "x { // y" // catch {\n/* catch { /* nested */ } */ f("\\(g("}")) {")\nval s = "${m("}")} catch {"\n'
        out = arch.blank_code(src)
        self.assertEqual(len(out), len(src))
        self.assertEqual(out.count('\n'), src.count('\n'))
        self.assertNotIn('catch', out)
        self.assertNotIn('{', out)
        self.assertIn('let a = "', out)

    def test_silent_catch_swift(self):
        r = self.repo({'App/A.swift': '''
            func a() {
                do { try x() } catch { }
                do { try x() } catch let error { AppLog.caught(error, .net, "x") }
                do { try x() } catch is CancellationError { }
                do { try x() } catch APIError.notFound { return }
                do { try x() } catch { throw Wrapped(error) }
                do { try x() } catch {
                    // Not logged: a best-effort cache write
                }
                do { try x() } catch let e as URLError {
                    let s = "AppLog. in a string doesn't count"
                }
                do { try x() } catch { return .failed(error) }
            }
        '''}, rule('catch', 'silent_catch', paths=['App/*.swift'], clause_ok=r'^(?!let\b|var\b)\S',
                    allow={'App/A.swift::return .failed(': 'an upload never logs itself'}))
        self.assertEqual(self.found(r), [('catch', 'App/A.swift', 3), ('catch', 'App/A.swift', 11)])

    def test_silent_catch_kotlin(self):
        r = self.repo({'src/A.kt': '''
            fun a() {
                try { x() } catch (e: Exception) { }
                try { x() } catch (e: CancellationException) { }
                try { x() } catch (e: IOException) { AppLog.warning(LogEvent.NET, "x", error = e) }
                try { x() } catch (e: IOException) {
                    null // Logged by the caller
                }
                flow.catch { emit(null) }
                runCatching { x() }
                val s = "${try { y() } catch (e: Exception) { 0 }}"
            }
        '''}, rule('catch', 'silent_catch', paths=['src/*.kt'], clause_ok='CancellationException',
                    markers=['Not logged:', 'Logged (?:below|by|in) ']))
        self.assertEqual(self.found(r), [('catch', 'src/A.kt', 3)])

    def test_pattern_code_only(self):
        r = self.repo({'A.swift': 'print("x")\n// print("y")\nlet s = "print(z)"\nfingerprint(a)\n'},
                      rule('print', 'pattern', paths=['*.swift'], pattern=r'(?<![\w.])print\s*\(', code_only=True))
        _, report = r.findings()
        self.assertEqual([(f['line'], f['message']) for f in report['findings']], [(1, 'print(')])


class ProjectMatcherTests(ArchTestCase):
    def test_file_paths(self):
        r = self.repo({'res/values/a.xml': '', 'res/values-sw600dp/a.xml': '', 'res/values-sw600dp/b.xml': '',
                       'res/layout-land/c.xml': '', 'res/values-night/d.xml': ''},
                      rule('qual', 'file_paths', paths=['res/**'], pattern=r'/[a-z]+-(?:sw\d+dp|land)/',
                           once_per_dir=True, message='{dir}'))
        _, report = r.findings()
        self.assertEqual([f['message'] for f in report['findings']], ['res/layout-land', 'res/values-sw600dp'])

    def test_xcode_membership(self):
        project = '''{
          "files": [
            { "kind": "group", "path": "App", "children": [
                { "path": "A.swift", "target-membership": [ "App/compile-sources", "Clip/compile-sources", ], },
                { "path": "B.swift", "target-membership": [ "App/compile-sources" ] },
                { "kind": "group", "path": "Sub", "children": [
                    { "path": "C.swift", "target-membership": [ "App/compile-sources", "Clip/compile-sources" ] },
                ] },
                { "path": "x.app", "target-membership": [ { "build-phase": "App/copy/Embed" } ] },
            ] },
          ],
        }'''
        r = self.repo({'P.xcproj': project, 'App/A.swift': '', 'App/B.swift': '', 'App/Sub/C.swift': '',
                       'App/D.swift': ''},
                      rule('clip', 'xcode_membership', paths=['App/**/*.swift'], project='P.xcproj',
                           memberships=['App/compile-sources', 'Clip/compile-sources']))
        _, report = r.findings()
        self.assertEqual([(f['file'], f['message']) for f in report['findings']],
                         [('App/B.swift', 'not in Clip/compile-sources (P.xcproj)'), ('App/D.swift', 'not in P.xcproj')])

    def test_same_set_and_requires(self):
        files = {'doc.md': '# x\n## Blocks\n| `a` | x |\n| `b` | x |\n## Next\n| `z` | x |\n',
                 'ios/A.swift': 'switch type {\ncase "a": 1\ncase "c", "b": 2\ndefault: 3\n}\n',
                 'and/A.kt': 'when (type) {\n"a" -> 1\nelse -> 2\n}\n'}
        sources = '\n'.join([
            '[[rule.sources]]\nfile = "doc.md"\nlabel = "the doc"\nstart = \'^## Blocks\'\nend = \'^## \'\n'
            'pattern = \'^\\| `([a-z]+)`\'',
            '[[rule.sources]]\nfile = "ios/A.swift"\nlabel = "iOS"\nstart = \'switch type\'\nend = \'default:\'\n'
            'pattern = \'"([a-z]+)"(?=(?:\\s*,\\s*"[a-z]+")*\\s*:)\'',
            '[[rule.sources]]\nfile = "and/A.kt"\nlabel = "Android"\npattern = \'"([a-z]+)" ->\'',
            '[rule.sources.allow]\nb = "not on Android yet"'])
        r = self.repo(files, rule('same', 'same_set') + sources + '\n'
                      + rule('far', 'same_set', requires=['../nowhere-' + 'x' * 8]) + sources + '\n')
        code, out = r.run()
        _, report = r.findings()
        self.assertEqual([(f['rule'], f['file'], f['message']) for f in report['findings']],
                         [('same', 'ios/A.swift', '`c` is in iOS but not in the doc')])
        self.assertEqual(report['skipped'][0]['rule'], 'far')
        self.assertIn('[skipped] far: needs ../nowhere-xxxxxxxx (not checked out here)', out)

    def test_command(self):
        r = self.repo({'gen.py': 'import sys\nprint("Out of date:\\n  a/b.json\\n  c.kt")\nsys.exit(1)\n',
                       'ok.py': 'print("  fine")\n'},
                      rule('gen', 'command', args=['{python}', 'gen.py'], finding=r'^\s+(?P<file>\S+)$',
                           message='stale {file}'),
                      rule('ok', 'command', args=['{python}', 'ok.py']))
        _, report = r.findings()
        self.assertEqual([(f['rule'], f['file'], f['message']) for f in report['findings']],
                         [('gen', 'a/b.json', 'stale a/b.json'), ('gen', 'c.kt', 'stale c.kt')])


class RunTests(ArchTestCase):
    def two_rules(self, severity='warn', git=False):
        return self.repo({'a.py': 'print(1)\n', 'b.py': 'print(2)\n'},
                         rule('print', 'python', severity=severity, calls=['print']), git=git)

    def test_warnings_pass_errors_and_strict_fail(self):
        self.assertEqual(self.two_rules().run()[0], 0)
        self.assertEqual(self.two_rules().run('--strict')[0], 1)
        code, out = self.two_rules('error').run()
        self.assertEqual(code, 1)
        self.assertIn('2 error(s), 0 warning(s)', out)

    def test_changed(self):
        r = self.two_rules(git=True)
        r.write('b.py', 'print(3)\nprint(4)\n')
        r.write('c.py', 'print(5)\n')  # untracked counts too
        self.assertEqual(self.found(r, '--changed', 'HEAD'), [('print', 'b.py', 1), ('print', 'b.py', 2),
                                                               ('print', 'c.py', 1)])
        r2 = self.repo({'a.py': 'print(1)\n', 'x.md': ''}, rule('print', 'python', calls=['print'], paths=['*.py']),
                       git=True)
        r2.write('x.md', 'changed')
        _, report = r2.findings('--changed', 'HEAD')
        self.assertEqual(report['findings'], [])
        self.assertEqual(report['skipped'][0]['rule'], 'print')  # no changed file matches its paths: not run

    def test_json_shape(self):
        _, report = self.two_rules().findings()
        self.assertEqual(set(report), {'version', 'repo', 'rev', 'changed_since', 'totals', 'rules', 'skipped',
                                       'graphs', 'findings'})
        self.assertEqual(report['totals'], {'error': 0, 'warn': 2})
        self.assertEqual(set(report['findings'][0]), {'rule', 'severity', 'area', 'file', 'line', 'message', 'hint',
                                                      'doc'})
        self.assertEqual(report['rules'][0]['count'], 2)

    def test_github_annotations_and_summary(self):
        r = self.repo({f'f{i}.py': 'print(1)\n' for i in range(4)}, rule('print', 'python', calls=['print']),
                      extra='[report]\nannotations_per_rule = 3\n')
        summary = r.root / 'summary.md'
        code, out = r.run('--github', env={'GITHUB_STEP_SUMMARY': str(summary)})
        self.assertEqual(code, 0)
        lines = [l for l in out.splitlines() if l.startswith('::')]
        self.assertEqual(lines[0], '::warning file=f0.py,line=1,title=arch/print::print() — fix it')
        self.assertEqual(len([l for l in lines if l.startswith('::warning')]), 3)
        self.assertIn('::notice title=arch/print::1 more', lines[-1])
        text = summary.read_text()
        self.assertIn('| `print` | conventions | warn | 4 |', text)


class CopiesTests(SimpleTestCase):
    def test_app_repos_rules_load(self):
        """The app repos' docs/arch.toml (when checked out next to this repo) load with this engine."""
        for folder in ('Attnd-iOS', 'Attnd-Android'):
            other = ROOT.parent / folder
            if (other / 'docs' / 'arch.toml').exists():
                rules = arch.load_rules(arch.load_config(str(other)))
                self.assertTrue(rules, folder)
                self.assertTrue(all(r.severity in arch.SEVERITIES for r in rules), folder)

    def test_app_repos_use_the_same_engine(self):
        """The apps carry a copy of scripts/arch/check.py; when they sit next to this repo they must match."""
        mine = ENGINE.read_text()
        for folder in ('Attnd-iOS', 'Attnd-Android'):
            other = ROOT.parent / folder / 'scripts' / 'arch' / 'check.py'
            if other.exists():
                self.assertEqual(other.read_text(), mine, f'{folder}/scripts/arch/check.py differs: copy it from attnd-web')
