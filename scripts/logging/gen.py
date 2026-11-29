"""Generate everything that comes from diagnostics/log_catalogue.json (the one logging contract, record v2).

    python3 scripts/logging/gen.py                      # LOG_EVENTS.md (attnd-web)
    python3 scripts/logging/gen.py --ios ../Attnd-iOS --android ../Attnd-Android   # + the apps' generated code

Never edit the generated files by hand; edit the catalogue and run this again. `--check` fails (exit 1) when a
generated file is out of date (CI and the tests use it).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / 'diagnostics' / 'log_catalogue.json'
HEADER = 'GENERATED from attnd-web diagnostics/log_catalogue.json by scripts/logging/gen.py: do not edit.'


def camel(name):
    parts = re.split(r'[._]', name)
    return parts[0] + ''.join(p[:1].upper() + p[1:] for p in parts[1:])


def upper(name):
    return re.sub(r'[.]', '_', name).upper()


def markdown(c):
    out = [f'# Attnd log events (record format v{c["version"]})', '',
           f'<!-- {HEADER} -->', '',
           c['about'], '', 'How to log, query and extend it: `docs/shared/logging.md`.', '',
           '## Record envelope', '', 'Call sites give `event`, `msg`, `f` (and `error`); everything else is filled in by the '
           'logger from the process and the current context.', '',
           '| Key | Type | Required | Set by | Meaning |', '|-----|------|----------|--------|---------|']
    for e in c['envelope']:
        out.append(f'| `{e["key"]}` | {e["type"]} | {"yes" if e["required"] else ""} | {e["set_by"]} | {e["doc"]} |')
    out += ['', '## Levels', '', ', '.join(f'`{k}` {v}' for k, v in c['levels'].items()), '',
            '## Redaction', ''] + [f'- {r}' for r in c['redaction']['rules']] + [
        '', 'The server also drops keys containing ' + ', '.join(f'`{k}`' for k in c['redaction']['sensitive_keys'])
        + ', cuts query strings from ' + ', '.join(f'`{k}`' for k in c['redaction']['url_keys'])
        + ' and rounds ' + ', '.join(f'`{k}`' for k in c['redaction']['coord_keys']) + ' to 2 decimals.', '',
        '## Categories', '', '| Category | What |', '|----------|------|']
    out += [f'| `{k}` | {v} |' for k, v in c['categories'].items()]
    out += ['', '## Events', '', 'Fields in **bold** are required.', '']
    by_cat = {}
    for name, e in c['events'].items():
        by_cat.setdefault(name.split('.')[0], []).append((name, e))
    for group in sorted(by_cat):
        out += [f'### {group}', '', '| Event | Category | Level | Sources | Fields | When |',
                '|-------|----------|-------|---------|--------|------|']
        for name, e in by_cat[group]:
            fields = e['fields_doc'] or ', '.join([f'**`{f}`**' for f in e['required']] + [f'`{f}`' for f in e['optional']]) or '—'
            when = e['when'] + (' *(parked)*' if e.get('status') == 'parked' else '')
            out.append(f'| `{name}` | `{e["category"]}` | {e["level"]} | {"/".join(e["sources"])} | {fields} | {when} |')
        out.append('')
    return '\n'.join(out)


def swift(c):
    lines = [f'// {HEADER}', '// The log catalogue (record format v2): every event name, its category, default level and fields.', '',
             'enum LogEvent: String, CaseIterable, Sendable {']
    events = {n: e for n, e in c['events'].items() if {'ios', 'android'} & set(e['sources'])}
    for name in events:
        lines.append(f'    case {camel(name)} = "{name}"')
    lines += ['', '    /// The category the event is logged in (error.caught may be logged in the caller\'s category).',
              '    var category: LogCategory {', '        switch self {']
    for name, e in events.items():
        lines.append(f'        case .{camel(name)}: return .{camel(e["category"])}')
    lines += ['        }', '    }', '', '    var defaultLevel: LogLevel {', '        switch self {']
    for name, e in events.items():
        lines.append(f'        case .{camel(name)}: return .{e["level"]}')
    lines += ['        }', '    }', '', '    /// Fields every record of this event must carry (unit-tested).', '    var requiredFields: [String] {',
              '        switch self {']
    for name, e in events.items():
        lines.append(f'        case .{camel(name)}: return [{", ".join(json.dumps(f) for f in e["required"])}]')
    lines += ['        }', '    }', '', '    var allowedFields: Set<String> {', '        switch self {']
    for name, e in events.items():
        lines.append(f'        case .{camel(name)}: return [{", ".join(json.dumps(f) for f in e["required"] + e["optional"])}]')
    lines += ['        }', '    }', '}', '', 'enum LogCatalogue {',
              f'    static let recordVersion = {c["version"]}',
              f'    static let breadcrumbs = {c["production_upload"]["breadcrumbs"]}',
              '    static let sensitiveKeys: [String] = [' + ', '.join(json.dumps(k) for k in c['redaction']['sensitive_keys']) + ']',
              '    static let textKeys: [String] = [' + ', '.join(json.dumps(k) for k in c['redaction']['text_keys']) + ']',
              '    static let flagPrefixes: [String] = [' + ', '.join(json.dumps(k) for k in c['redaction'].get('flag_prefixes', [])) + ']',
              '}', '']
    return '\n'.join(lines)


def kotlin(c):
    events = {n: e for n, e in c['events'].items() if {'ios', 'android'} & set(e['sources'])}
    lines = [f'// {HEADER}', 'package com.arcu.attnd.domain', '',
             '/** The log catalogue (record format v2): every event name, its category, default level and fields. */',
             'enum class LogEvent(', '    val key: String,', '    val category: LogCategory,', '    val defaultLevel: LogLevel,',
             '    val requiredFields: List<String>,', '    val allowedFields: Set<String>,', ') {']
    for name, e in events.items():
        req = ', '.join(json.dumps(f) for f in e['required'])
        allowed = ', '.join(json.dumps(f) for f in e['required'] + e['optional'])
        lines.append(f'    {upper(name)}("{name}", LogCategory.{e["category"].upper()}, LogLevel.{e["level"].upper()}, '
                     f'listOf({req}), setOf({allowed})),')
    lines[-1] = lines[-1][:-1] + ';'
    lines += ['', '    companion object {', '        private val byKey = entries.associateBy { it.key }',
              '        fun of(key: String): LogEvent? = byKey[key]', '    }', '}', '',
              'object LogCatalogue {', f'    const val RECORD_VERSION = {c["version"]}',
              f'    const val BREADCRUMBS = {c["production_upload"]["breadcrumbs"]}',
              '    val SENSITIVE_KEYS = listOf(' + ', '.join(json.dumps(k) for k in c['redaction']['sensitive_keys']) + ')',
              '    val TEXT_KEYS = listOf(' + ', '.join(json.dumps(k) for k in c['redaction']['text_keys']) + ')',
              '    val FLAG_PREFIXES = listOf(' + ', '.join(json.dumps(k) for k in c['redaction'].get('flag_prefixes', [])) + ')',
              '}', '']
    return '\n'.join(lines)


def outputs(args):
    c = json.loads(CATALOGUE.read_text())
    files = {ROOT / 'LOG_EVENTS.md': markdown(c)}
    if args.ios:
        files[Path(args.ios) / 'Attnd' / 'LogCatalogue.generated.swift'] = swift(c)
        files[Path(args.ios) / 'AttndTests' / 'Resources' / 'log_catalogue.json'] = CATALOGUE.read_text()
    if args.android:
        base = Path(args.android) / 'app' / 'src'
        files[base / 'main' / 'java' / 'com' / 'arcu' / 'attnd' / 'domain' / 'LogCatalogue.kt'] = kotlin(c)
        files[base / 'test' / 'resources' / 'log_catalogue.json'] = CATALOGUE.read_text()
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ios')
    parser.add_argument('--android')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    stale = []
    for path, text in outputs(args).items():
        if args.check:
            if not path.exists() or path.read_text() != text:
                stale.append(str(path))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print('wrote', path)
    if stale:
        print('Out of date (run scripts/logging/gen.py):\n  ' + '\n  '.join(stale))
        sys.exit(1)


if __name__ == '__main__':
    main()
