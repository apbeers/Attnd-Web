#!/usr/bin/env python3
"""Post-deploy smoke checks for the weekly maintenance run (docs/ops/weekly-maintenance.md → dev.smoke, prod.smoke).

    python3 scripts/maint/smoke.py https://dev.attnd.app [--json out.json]
    python3 scripts/maint/smoke.py https://attnd.app
    python3 scripts/maint/smoke.py http://127.0.0.1:8123 --forwarded-https   (a local server, as behind the router:
                                                                              the Postgres rehearsal, rehearse_db.sh)

GET only, no keys, no cookies: the public pages, the hashed static files the home page links (collectstatic and the
manifest worked), the well-known files the apps' links need, health (database reached), the console's sign-in, and
the admin path hidden. It never sends a POST and refuses any path with "webhook" in it (the Stripe webhook must never
see a smoke request: an unsigned POST raises a staff alert). Exits 1 on any failure. Standard library only.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request

UA = 'attnd-ci smoke (weekly maintenance)'
SLOW_S = 5.0
# (path, expected statuses, a string the body must contain or '')
CHECKS = (
    ('/health/', (200,), '"database": "ok"'),
    ('/', (200,), 'Attnd'),
    ('/robots.txt', (200,), 'User-agent'),
    ('/sitemap.xml', (200,), '<urlset'),
    ('/llms.txt', (200,), ''),
    ('/privacy/', (200,), ''),
    ('/brand/', (200,), ''),
    ('/.well-known/apple-app-site-association', (200,), 'applinks'),
    ('/.well-known/assetlinks.json', (200,), 'android_app'),
    ('/accounts/login/', (200,), '<form'),
    ('/console/', (302,), ''),
    ('/admin/', (404,), ''),
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


EXTRA_HEADERS = {}


def get(base, path):
    if 'webhook' in path.lower():
        raise SystemExit(f'refusing {path}: smoke checks never touch a webhook')
    req = urllib.request.Request(base + path, method='GET', headers={'User-Agent': UA, **EXTRA_HEADERS})
    start = time.monotonic()
    try:
        with OPENER.open(req, timeout=20) as resp:
            status, body = resp.status, resp.read(400_000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as exc:  # 3xx (no redirects followed) and 4xx / 5xx land here
        status, body = exc.code, exc.read(20_000).decode('utf-8', 'replace')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        status, body = 0, str(exc)
    return status, body, time.monotonic() - start


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('base', help='https://dev.attnd.app or https://attnd.app')
    ap.add_argument('--json', metavar='FILE')
    ap.add_argument('--forwarded-https', action='store_true',
                    help='send X-Forwarded-Proto: https (a local server reached without the Heroku router)')
    args = ap.parse_args(argv)
    if args.forwarded_https:
        EXTRA_HEADERS['X-Forwarded-Proto'] = 'https'
    base = args.base.rstrip('/')
    results, home = [], ''
    for path, ok, needle in CHECKS:
        status, body, secs = get(base, path)
        problem = '' if status in ok else f'status {status}, wanted {"/".join(map(str, ok))}'
        if not problem and needle and needle not in body:
            problem = f'body lacks {needle!r}'
        if not problem and secs > SLOW_S:
            problem = f'slow: {secs:.1f} s'
        if path == '/':
            home = body
        results.append({'path': path, 'status': status, 'ms': round(secs * 1000), 'problem': problem})
    statics = sorted(set(re.findall(r'(?:href|src)="(/static/[^"?#]+\.[0-9a-f]{12}\.(?:css|js))"', home)))[:4]
    if not statics:
        results.append({'path': '/static/ (hashed)', 'status': 0, 'ms': 0,
                        'problem': 'the home page links no hashed static file (collectstatic / manifest?)'})
    for path in statics:
        status, _body, secs = get(base, path)
        results.append({'path': path, 'status': status, 'ms': round(secs * 1000),
                        'problem': '' if status == 200 else f'status {status}'})
    failed = [r for r in results if r['problem']]
    for r in results:
        print(f"{'FAIL' if r['problem'] else 'ok  '} {r['status']:>3} {r['ms']:>5} ms  {r['path']}"
              + (f"  ← {r['problem']}" if r['problem'] else ''))
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed · {base}")
    if args.json:
        with open(args.json, 'w') as fh:
            json.dump({'base': base, 'results': results}, fh, indent=1)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
