#!/usr/bin/env python3
"""Heroku side of the weekly maintenance run (docs/ops/weekly-maintenance.md), through the Platform API only.

    heroku_watch.py releases APP                         the latest releases (version, status, slug, source commit)
    heroku_watch.py slug APP SHA                         the running slug holds SHA's tree (the dev gate's proof)
    heroku_watch.py router APP --minutes 45 [--out f]    tail the router log: status codes, H / R codes, p95 per path
    heroku_watch.py router APP --lines 1500 [--out f]    the same over the newest lines (a snapshot, no waiting)
    heroku_watch.py router-compare BASE.json NOW.json    new H / R codes, a higher 5xx rate, p95 regressions; exit 1
    heroku_watch.py run APP -- python manage.py logs errors --since 7d     a one-off dyno, its output printed
    heroku_watch.py rollback APP --to vNNN --yes         roll back to an earlier release (production: the run only)

In a Claude cloud session the proxy adds the token for api.heroku.com; elsewhere set HEROKU_API_KEY. `slug` reads
GitHub through `gh api` (or GH_TOKEN with curl-like urllib when gh is missing). Never prints config vars or secrets.
Standard library only.
"""
import argparse
import http.client
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

API = 'https://api.heroku.com'
ROUTER = re.compile(r'heroku\[router\]: at=(?P<at>\w+)(?: code=(?P<code>[HR]\d+))?.*?method=(?P<method>\w+) '
                    r'path="(?P<path>[^"]*)".*?(?:service=(?P<service>\d+)ms )?status=(?P<status>\d+)')
DYNO_LINE = re.compile(r'^\S+ app\[(?P<dyno>run\.\d+)\]: ?(?P<text>.*)$')
P95_FACTOR, P95_MIN_MS, MIN_COUNT, RATE_5XX = 1.5, 150, 20, 0.01


def heroku(method, path, body=None, extra=None):
    headers = {'Accept': 'application/vnd.heroku+json; version=3', 'Content-Type': 'application/json',
               **(extra or {})}
    if os.environ.get('HEROKU_API_KEY'):
        headers['Authorization'] = f"Bearer {os.environ['HEROKU_API_KEY']}"
    req = urllib.request.Request(API + path, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def github(path):
    if shutil.which('gh'):
        out = subprocess.run(['gh', 'api', path], check=True, capture_output=True, text=True).stdout
        return json.loads(out)
    req = urllib.request.Request('https://api.github.com/' + path,
                                 headers={'Accept': 'application/vnd.github+json',
                                          'Authorization': f"Bearer {os.environ['GH_TOKEN']}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def releases(app, n=5):
    rows = heroku('GET', f'/apps/{app}/releases', extra={'Range': f'version ..; order=desc, max={n}'})
    out = []
    for r in rows:
        slug = heroku('GET', f"/apps/{app}/slugs/{r['slug']['id']}") if r.get('slug') else {}
        source = re.search(r'Deploy ([0-9a-f]{7,40}) with', slug.get('commit_description') or '')
        out.append({'version': r['version'], 'id': r['id'], 'status': r['status'], 'created_at': r['created_at'],
                    'current': r.get('current', False), 'description': r['description'][:80],
                    'slug_commit': slug.get('commit') or '', 'source': source.group(1) if source else '',
                    'stack': (slug.get('stack') or {}).get('name', ''), 'size': slug.get('size')})
    return out


def cmd_releases(a):
    for r in releases(a.app, a.n):
        print(f"v{r['version']} {r['status']:9} {r['created_at']} source={r['source'] or r['slug_commit'][:9]} "
              f"stack={r['stack']} size={r['size']} {r['description']}")


def cmd_slug(a):
    """The deployed slug's commit is either SHA itself or a throwaway deploy commit (heroku_deploy.sh adds the
    platform graph) whose message names a source commit; that source's tree must equal SHA's."""
    rel = next(r for r in releases(a.app, 5) if r['status'] == 'succeeded')
    source = rel['source'] or rel['slug_commit']
    want = github(f"repos/{a.repo}/commits/{a.sha}")['commit']['tree']['sha']
    got = github(f"repos/{a.repo}/commits/{source}")
    ok = got['commit']['tree']['sha'] == want
    print(f"{a.app} v{rel['version']}: slug from {got['sha'][:9]} ({'same tree as' if ok else 'DIFFERENT tree from'} "
          f"{a.sha[:9]})")
    return 0 if ok else 1


def tail(app, minutes=0, lines=1500, dyno='router', source='heroku', session=None):
    """Lines from a log session: the newest `lines`, or (minutes > 0) everything for that long. A window's stream that
    Heroku drops early (a connection reset 25 minutes into a soak, Dec 14, 2026) is reopened until the window ends;
    the reopened session's replayed lines are not counted twice."""
    session = session or (lambda body: heroku('POST', f'/apps/{app}/log-sessions', body)['logplex_url'])
    deadline = time.monotonic() + minutes * 60
    out, seen = [], set()
    want = lines
    while True:
        url = session({'lines': want, 'source': source, 'dyno': dyno, 'tail': minutes > 0})
        buffer, ended = b'', False
        try:
            with urllib.request.urlopen(url, timeout=60) as resp:
                while True:  # chunks, not lines: keep-alives would hold a readline past the window
                    chunk = resp.read1(65536)
                    if not chunk:
                        break
                    *got, buffer = (buffer + chunk).split(b'\n')
                    for raw in got:
                        line = raw.decode('utf-8', 'replace')
                        if line not in seen:
                            seen.add(line)
                            out.append(line)
                    if minutes and time.monotonic() > deadline:
                        ended = True
                        break
        except (TimeoutError, urllib.error.URLError, ConnectionError, http.client.HTTPException) as exc:
            # the stream ends by timing out, or Heroku drops it: keep what came
            print(f'(log stream ended: {exc.__class__.__name__}: {exc})', file=sys.stderr)
        if not minutes or ended or time.monotonic() > deadline:
            return out
        want = 100  # reopened: the last lines again (deduplicated) so nothing between the two sessions is lost


def summarise(lines):
    paths, codes, statuses, total = {}, {}, {}, 0
    for line in lines:
        m = ROUTER.search(line)
        if not m:
            continue
        total += 1
        status = int(m['status'])
        statuses[str(status // 100) + 'xx'] = statuses.get(str(status // 100) + 'xx', 0) + 1
        if m['code']:
            codes[m['code']] = codes.get(m['code'], 0) + 1
        key = (m['method'] + ' ' + re.sub(r'/\d+(?=/|$)', '/<n>', m['path'].split('?')[0]))[:120]
        p = paths.setdefault(key, {'count': 0, 'server_errors': 0, 'ms': []})
        p['count'] += 1
        p['server_errors'] += status >= 500
        if m['service']:
            p['ms'].append(int(m['service']))
    for p in paths.values():
        ms = sorted(p.pop('ms'))
        p['p95'] = ms[min(len(ms) - 1, int(len(ms) * .95))] if ms else None
    return {'requests': total, 'statuses': statuses, 'codes': codes, 'paths': paths}


def cmd_router(a):
    import datetime
    lines = tail(a.app, a.minutes, a.lines)
    since = a.since
    if a.minutes:  # a window: only lines from its start (or --since, e.g. the deploy), not the replayed history
        since = a.since or (datetime.datetime.now(datetime.timezone.utc)
                            - datetime.timedelta(minutes=a.minutes)).strftime('%Y-%m-%dT%H:%M:%S')
    if since:
        lines = [line for line in lines if line[:19] >= since[:19]]
    summary = summarise(lines)
    text = json.dumps(summary, indent=1)
    if a.out:
        with open(a.out, 'w') as fh:
            fh.write(text)
    print(f"{summary['requests']} requests · {summary['statuses']} · H/R codes {summary['codes'] or 'none'}")
    slow = sorted(((k, v) for k, v in summary['paths'].items() if v['p95'] is not None),
                  key=lambda kv: -kv[1]['p95'])[:10]
    for k, v in slow:
        print(f"  p95 {v['p95']:>6} ms  {v['count']:>5}×  {k}")


def router_compare(base, now):
    problems = [f'{code}: {n}× (baseline {base["codes"].get(code, 0)}×)' for code, n in now['codes'].items()
                if code not in base['codes']]
    for key, p in now['paths'].items():
        if p['count'] < MIN_COUNT:
            continue
        b = base['paths'].get(key)
        rate, base_rate = p['server_errors'] / p['count'], (b['server_errors'] / b['count']) if b else 0
        if rate > RATE_5XX and rate > base_rate:
            problems.append(f'{key}: {rate:.1%} 5xx (baseline {base_rate:.1%})')
        if b and b.get('p95') and p.get('p95') and p['p95'] > b['p95'] * P95_FACTOR and p['p95'] - b['p95'] >= P95_MIN_MS:
            problems.append(f"{key}: p95 {p['p95']} ms (baseline {b['p95']} ms)")
    return problems


def cmd_router_compare(a):
    with open(a.baseline) as fb, open(a.now) as fn:
        problems = router_compare(json.load(fb), json.load(fn))
    for p in problems:
        print('REGRESSION', p)
    print('No router regressions.' if not problems else f'{len(problems)} router regression(s).')
    return 1 if problems else 0


def one_command(parts):
    """The dyno's shell line: several words are quoted one by one, so `--summary 'a (b); c'` arrives as one argument
    (Dec 14, 2026: the runbook's `maintenance record` line broke on a parenthesis); a single word is taken as written."""
    if len(parts) == 1:
        return parts[0].strip()
    return shlex.join(parts)


def cmd_run(a):
    """Start a one-off dyno and print its output: a tailing log session per 30 s of silence, until the dyno is gone
    (a line seen twice across sessions is printed once)."""
    parts = list(a.command)
    while parts and parts[0] == '--':
        parts.pop(0)
    command = one_command(parts)
    if not command:
        raise SystemExit('give the command after --')
    dyno = heroku('POST', f'/apps/{a.app}/dynos', {'command': command, 'attach': False, 'type': 'run',
                                                    'time_to_live': a.ttl})
    name = dyno['name']
    print(f'# {a.app} {name}: {command}', file=sys.stderr)
    seen, deadline = set(), time.monotonic() + a.ttl + 60
    while time.monotonic() < deadline:
        url = heroku('POST', f'/apps/{a.app}/log-sessions', {'dyno': name, 'source': 'app', 'tail': True,
                                                              'lines': 1500})['logplex_url']
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                checked, buffer = time.monotonic(), b''
                while True:  # chunks, not lines: the stream's keep-alives would hold a readline forever
                    chunk = resp.read1(65536)
                    if not chunk:
                        break
                    *lines, buffer = (buffer + chunk).split(b'\n')
                    for raw in lines:
                        line = raw.decode('utf-8', 'replace')
                        m = DYNO_LINE.match(line)
                        if m and line not in seen:
                            seen.add(line)
                            print(m['text'], flush=True)
                    if time.monotonic() - checked > 10:
                        checked = time.monotonic()
                        if _dyno_gone(a.app, name) or time.monotonic() > deadline:
                            break
        except (TimeoutError, urllib.error.URLError, OSError):  # Not logged: 30 s of silence; is the dyno done?
            pass
        if _dyno_gone(a.app, name):
            return 0
    print(f'(stopped waiting for {name})', file=sys.stderr)
    return 1


def _dyno_gone(app, name):
    try:
        state = heroku('GET', f'/apps/{app}/dynos/{name}').get('state')
    except urllib.error.HTTPError as exc:
        return exc.code == 404
    return state in ('down', 'crashed')


def cmd_rollback(a):
    if not a.yes:
        raise SystemExit('add --yes: this changes what the app runs')
    target = a.to.lstrip('v')
    rel = heroku('GET', f'/apps/{a.app}/releases/{target}')
    new = heroku('POST', f'/apps/{a.app}/releases', {'release': rel['id']})
    print(f"{a.app}: rolled back to v{rel['version']} as v{new['version']} ({new['status']})")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('releases')
    p.add_argument('app')
    p.add_argument('-n', type=int, default=5)
    p.set_defaults(fn=cmd_releases)
    p = sub.add_parser('slug')
    p.add_argument('app')
    p.add_argument('sha')
    p.add_argument('--repo', default='apbeers/Attnd-Web')
    p.set_defaults(fn=cmd_slug)
    p = sub.add_parser('router')
    p.add_argument('app')
    p.add_argument('--minutes', type=int, default=0)
    p.add_argument('--lines', type=int, default=1500)
    p.add_argument('--since', default='', help='only lines from this UTC time (ISO), e.g. the deploy')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_router)
    p = sub.add_parser('router-compare')
    p.add_argument('baseline')
    p.add_argument('now')
    p.set_defaults(fn=cmd_router_compare)
    p = sub.add_parser('run')
    p.add_argument('app')
    p.add_argument('--ttl', type=int, default=900, help='seconds before Heroku stops the dyno')
    p.set_defaults(fn=cmd_run, command=[])
    p = sub.add_parser('rollback')
    p.add_argument('app')
    p.add_argument('--to', required=True, help='the release to return to, e.g. v181')
    p.add_argument('--yes', action='store_true')
    p.set_defaults(fn=cmd_rollback)
    command = []
    if '--' in argv:  # run APP [--ttl N] -- the command and its own flags
        at = argv.index('--')
        argv, command = argv[:at], argv[at + 1:]
    a = ap.parse_args(argv)
    if a.cmd == 'run':
        a.command = command
    return a.fn(a) or 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
