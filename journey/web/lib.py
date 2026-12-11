"""The web journey's toolkit (docs/system/journey.md): the run API, the attendees' API, TOTP, sign-in helpers and the
step recorder that writes the screenshots, results.json and the GitHub step summary.

Standard library + Playwright only (installed by the workflow, never a dependency of the server). Not collected by
`manage.py test` (no `test*.py` names, no `__init__.py`).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import struct
import time
import traceback
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit


class Skip(Exception):
    """The step can't run (a step it needs failed, or an input turned it off): recorded as skipped."""


class Blocked(Exception):
    """The step can't run for a reason outside the code (a missing secret, the quota): recorded as blocked."""


# The app participants (docs/system/journey.md → Participant protocol): the console steps a phone checks, how long the
# web participant waits for each ready phone's mark on one (then for the first `app.ready` before the edits and every
# `participant.done` before the health step), and after how many missed steps it stops waiting for that phone.
APP_CHECKED = frozenset({
    'console.place_add_draft', 'console.place_publish', 'console.place_edit_and_pin', 'console.place_hide',
    'console.place_delete', 'console.item_add_edit', 'console.item_hide_delete', 'console.existing_item_time',
    'console.theme', 'console.tabs', 'console.ask_attnd', 'console.notify_now', 'console.notify_scheduled',
    'console.notify_urgent',
    # During the event (phase 4): live changes, a real urgent push, offline and catching up.
    'live.setup', 'live.item_move', 'live.item_cancel', 'live.urgent', 'live.offline'})
APP_STEP_TIMEOUT = 180
APP_MISSES = 2
FINISHED = ('done', 'failed', 'skipped')
# Each phone's job in the workflow (journey.yml): when it has ended, or never started (no runner) within
# JOURNEY_APP_START_TIMEOUT, the web participant stops waiting for that phone ("no participant").
APP_JOBS = {'android': 'Android (emulator)', 'ios': 'iOS (simulator)'}
APP_START_TIMEOUT = 420  # a Mac runner that never shows up; Linux runners start within a minute


def env_flag(name):
    return (os.getenv(name) or '').strip().lower() in ('1', 'true', 'yes', 'on')


# ---------------------------------------------------------------------------
# HTTP (the run API, the attendees' API)
# ---------------------------------------------------------------------------

def http(method, url, *, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        'Content-Type': 'application/json', 'User-Agent': 'attnd-ci journey/1', **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw and 'json' in resp.headers.get('Content-Type', '') else raw), \
                dict(resp.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw)
        except ValueError:  # an HTML error page: keep the start of it for the report
            payload = raw[:300].decode('utf-8', 'replace')
        return exc.code, payload, dict(exc.headers)


class WorkflowJobs:
    """The phones' jobs in this workflow run (the GitHub REST API with the job's token; `actions: read`). Off outside
    Actions (no GH_TOKEN / GITHUB_RUN_ID): then only the timeouts end a wait."""

    def __init__(self):
        self.token, self.repo = os.getenv('GH_TOKEN', ''), os.getenv('GITHUB_REPOSITORY', '')
        self.run_id = os.getenv('GITHUB_RUN_ID', '')
        self.on = bool(self.token and self.repo and self.run_id)
        self.created, self.checked, self.jobs = time.monotonic(), 0.0, {}

    def state(self, app):
        """None (unknown), 'waiting', 'running' or 'ended:<conclusion>' for the app's job; read at most every 20 s."""
        if not self.on:
            return None
        if time.monotonic() - self.checked > 20:
            self.checked = time.monotonic()
            status, data, _ = http('GET', f'https://api.github.com/repos/{self.repo}/actions/runs/{self.run_id}/jobs'
                                   '?per_page=50', headers={'Authorization': f'Bearer {self.token}',
                                                            'Accept': 'application/vnd.github+json'})
            if status == 200 and isinstance(data, dict):
                self.jobs = {j['name']: j for j in data.get('jobs', [])}
            else:
                print(f'  (workflow jobs not read: HTTP {status})')
        job = self.jobs.get(APP_JOBS.get(app, ''))
        if not job:
            return None
        if job['status'] == 'completed':
            return f'ended:{job.get("conclusion")}'
        return 'running' if job['status'] == 'in_progress' else 'waiting'

    def gone(self, app):
        """Why the app's participant will never post another mark, or ''."""
        state = self.state(app)
        if state and state.startswith('ended:'):
            return f'no participant: its job ended ({state[6:]})'
        start_timeout = int(os.getenv('JOURNEY_APP_START_TIMEOUT') or APP_START_TIMEOUT)
        if state == 'waiting' and time.monotonic() - self.created > start_timeout:
            return f'no participant: its job has not started after {start_timeout} s (no runner)'
        return ''


class RunApi:
    """The run record on dev (/journey/api/runs/…), JOURNEY_CI_KEY as a bearer token."""

    def __init__(self, server, key):
        self.base, self.key = server.rstrip('/') + '/journey/api/runs/', key

    def call(self, method, path='', body=None):
        status, data, _ = http(method, self.base + path, body=body, headers={'Authorization': f'Bearer {self.key}',
                                                                        'X-Journey-Key': self.key})
        if status >= 400:
            raise RuntimeError(f'run API {method} {path or "/"}: HTTP {status} {data}')
        return data

    def create(self, **body):
        return self.call('POST', '', body)

    def get(self, token):
        return self.call('GET', f'{token}/')

    def mark(self, token, step, status, detail=None, participant='web'):
        try:
            return self.call('POST', f'{token}/marks/', {'participant': participant, 'step': step,
                                                         'status': status, 'detail': detail or {}})
        except Exception as exc:  # a lost mark never fails the journey; it is printed for the log
            print(f'  (mark {step} {status} not saved: {exc})')
            return None


class AttendeeApi:
    """The apps' API v2 as a phone uses it (the dev API key; device ids `ci-journey-<run>-…`, never counted)."""

    def __init__(self, server, key, device_id):
        self.base, self.key, self.device = server.rstrip('/') + '/api/v2/', key, device_id

    def _h(self):
        return {'Authorization': f'Bearer {self.key}', 'X-Device-Id': self.device}

    def join(self, event_id, preview_token=None):
        body = {'device_id': self.device, 'platform': 'android', 'app_version': 'journey-web'}
        if preview_token:
            body['preview_token'] = preview_token
        status, data, _ = http('POST', f'{self.base}events/{event_id}/join/', body=body, headers=self._h())
        if status >= 400:
            raise AssertionError(f'join: HTTP {status} {data}')
        return data

    def bundle(self, event_id):
        status, data, headers = http('GET', f'{self.base}events/{event_id}/bundle/', headers=self._h())
        if status != 200:
            raise AssertionError(f'bundle: HTTP {status} {str(data)[:200]}')
        data['_etag'] = headers.get('ETag', '')
        return data

    def wait_for(self, event_id, check, what, timeout=90, every=1):
        """Poll bundle/ until check(bundle) is truthy (as a phone's refresh would); the time it took is returned."""
        started, last = time.monotonic(), None
        while True:
            last = self.bundle(event_id)
            if check(last):
                return round(time.monotonic() - started, 1), last
            if time.monotonic() - started > timeout:
                raise AssertionError(f'{what}: not in the bundle after {timeout} s (content_version '
                                     f'{last.get("content_version")})')
            time.sleep(every)


# ---------------------------------------------------------------------------
# TOTP (RFC 6238, SHA-1, 6 digits, 30 s): the CI staff account's second factor
# ---------------------------------------------------------------------------

def totp(secret_b32, at=None):
    key = base64.b32decode(secret_b32.replace(' ', '').upper() + '=' * (-len(secret_b32.replace(' ', '')) % 8))
    counter = int((at or time.time()) // 30)
    digest = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f'{code:06d}'


def fresh_totp(secret_b32, used=None):
    """A code the server hasn't seen: each 30 s step is accepted once, so wait for the next step after a use."""
    while True:
        step = int(time.time() // 30)
        if step != used and 30 - time.time() % 30 > 3:
            return totp(secret_b32), step
        time.sleep(1)


# ---------------------------------------------------------------------------
# The journey: state, steps, artifacts
# ---------------------------------------------------------------------------

def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:60]


class Journey:
    def __init__(self, *, server, out, api, run, attendee=None, apps=()):
        self.server, self.out, self.api, self.run = server.rstrip('/'), out, api, run
        self.token = run['run']
        # The phones in this run ('android', 'ios') and whether the web participant still waits for each.
        # `ready`: it posted `app.ready`, so the edits wait for its mark (a phone that is still joining isn't waited for;
        # it catches up on the edits made meanwhile by checking the latest state).
        self.apps = {app: {'active': True, 'misses': 0, 'gone': '', 'ready': False} for app in apps}
        self.jobs = WorkflowJobs()
        self.app_marks, self.app_seq = {}, 0
        self.attendee = attendee
        self.results, self.state = [], {}
        self.page = None  # the page whose screenshot each step takes (set by the steps)
        self.contexts = []  # every browser context (run.py traces each; a failed step keeps its chunk)
        os.makedirs(os.path.join(out, 'screens'), exist_ok=True)
        os.makedirs(os.path.join(out, 'traces'), exist_ok=True)

    def url(self, path):
        return self.server + path

    def need(self, *keys):
        missing = [k for k in keys if not self.state.get(k)]
        if missing:
            raise Skip(f'needs {", ".join(missing)} from an earlier step')

    def shot(self, name, page=None):
        page = page or self.page
        if page is None or page.is_closed():
            return ''
        path = os.path.join(self.out, 'screens', f'{len(self.results) + 1:02d}-{slug(name)}.png')
        try:
            page.screenshot(path=path, full_page=False)
        except Exception as exc:  # a screenshot that fails never fails the step; the result says so
            print(f'  (screenshot of {name} failed: {exc})')
            return ''
        return os.path.relpath(path, self.out)

    @contextmanager
    def step(self, name, *, group=''):
        started = time.monotonic()
        record = {'step': name, 'group': group or name.split('.')[0], 'status': 'passed', 'detail': '',
                  'started': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'facts': {}}
        print(f'▶ {name}')
        self.api.mark(self.token, name, 'reached')
        try:
            yield record['facts']
        except Skip as exc:
            record.update(status='skipped', detail=str(exc))
        except Blocked as exc:
            record.update(status='blocked', detail=str(exc))
        except Exception as exc:
            record.update(status='failed', detail=f'{type(exc).__name__}: {str(exc)[:600]}')
            traceback.print_exc()
        record['seconds'] = round(time.monotonic() - started, 1)
        record['screenshot'] = self.shot(name) if record['status'] in ('passed', 'failed') else ''
        self.results.append(record)
        record['trace'] = self.trace_chunk(name, keep=record['status'] == 'failed')
        icon = {'passed': '✓', 'failed': '✗', 'skipped': '–', 'blocked': '!'}[record['status']]
        print(f'  {icon} {name} {record["status"]} in {record["seconds"]} s {record["detail"][:300]}')
        # A step that failed on a page we can't see from here (Stripe's) leaves `diagnostics`: what the page showed.
        # It goes to the job log, summary.md and the run's mark (readable through the run API without the artifact).
        diagnostics = record['facts'].pop('diagnostics', '')
        if diagnostics:
            record['diagnostics'] = diagnostics
            print(f'  diagnostics {name}: {diagnostics}')
        status = {'passed': 'done', 'failed': 'failed'}.get(record['status'], 'skipped')
        self.api.mark(self.token, name, status, {'seconds': record['seconds'], 'detail': record['detail'][:300],
                                                 **({'diagnostics': diagnostics[:3500]} if diagnostics else {}),
                                                 **{k: v for k, v in record['facts'].items()
                                                    if isinstance(v, (int, float, str, bool))}})
        if record['status'] == 'passed' and name in APP_CHECKED:
            # Each phone checks this edit before the next one changes it (a place added, then edited, then hidden).
            waited = time.monotonic()
            record['facts'].update(self.wait_apps(name, APP_STEP_TIMEOUT))
            # The step's own time excludes this wait: the phones' share of the run shows here (results, summary).
            record['facts']['apps_wait_s'] = round(time.monotonic() - waited, 1)

    def trace_chunk(self, name, *, keep):
        """End the step's trace chunk in every open context (kept as traces/NN-<step>-<i>.zip for a failed step only,
        so passing steps cost no trace files) and start the next one."""
        kept = []
        if not getattr(self, 'tracing', False):  # off unless JOURNEY_TRACE=1 (run.py): never in CI
            return ''
        for i, ctx in enumerate(self.contexts):
            path = os.path.join(self.out, 'traces', f'{len(self.results):02d}-{slug(name)}-{i + 1}.zip') if keep else None
            try:
                ctx.tracing.stop_chunk(path=path)
                ctx.tracing.start_chunk()
                if path:
                    kept.append(os.path.relpath(path, self.out))
            except Exception:  # a closed context has no chunk left; nothing to keep
                continue
        return ', '.join(kept)

    # -- the app participants ------------------------------------------------
    def _poll_app_marks(self):
        try:
            for m in self.api.call('GET', f'{self.token}/marks/?since={self.app_seq}')['marks']:
                self.app_seq = max(self.app_seq, m['seq'])
                if m['participant'] in self.apps:
                    self.app_marks[(m['participant'], m['step'])] = m
        except Exception as exc:  # a lost poll is retried by the caller's loop
            print(f'  (marks not read: {exc})')

    def promote_ready(self):
        """A phone that posted `app.ready` since the edits began: the edits wait for it from now on."""
        self._poll_app_marks()
        for app, state in self.apps.items():
            m = self.app_marks.get((app, 'app.ready'))
            if not state['ready'] and m and m['status'] in FINISHED:
                state['ready'] = True
                print(f'  ({app} is ready: the edits wait for it from here; it checks the earlier ones as they are now)')

    def wait_apps(self, step, timeout, *, only_active=True, first=False):
        """Wait until every phone posted `step` (done, failed or skipped); {app: its status, 'timeout', or
        'no participant: …' when its job ended or never started (then it is not waited for again). A console step
        (APP_CHECKED) waits only for the ready phones. `first`: return once one phone posted it; the others are
        'late' (still coming)."""
        if step in APP_CHECKED:
            self.promote_ready()
        waiting = [a for a, s in self.apps.items() if (s['active'] or not only_active) and not s['gone']
                   and (s['ready'] or step not in APP_CHECKED)]
        out = {a: s['gone'] for a, s in self.apps.items() if s['gone']}
        started = time.monotonic()
        while waiting:
            self._poll_app_marks()
            for app in list(waiting):
                m = self.app_marks.get((app, step))
                if m and m['status'] in FINISHED:
                    out[app] = m['status']
                    self.apps[app]['misses'] = 0
                    waiting.remove(app)
                elif why := self.jobs.gone(app):
                    self._poll_app_marks()  # a last mark it posted just before its job ended
                    m = self.app_marks.get((app, step))
                    if m and m['status'] in FINISHED:
                        out[app] = m['status']
                    else:
                        out[app] = why
                        self.apps[app].update(active=False, gone=why)
                        print(f'  ({app}: {why}; not waiting for it any more)')
                    waiting.remove(app)
            if not waiting:
                break
            if first and any(status in FINISHED for status in out.values()):
                out.update({app: 'late' for app in waiting})
                break
            if time.monotonic() - started > timeout:
                for app in waiting:
                    out[app] = 'timeout'
                    self.apps[app]['misses'] += 1
                    if self.apps[app]['misses'] >= APP_MISSES:
                        self.apps[app]['active'] = False
                        print(f'  ({app} missed {APP_MISSES} steps in a row: not waiting for it any more)')
                break
            time.sleep(1)  # the phones post a mark as soon as they have checked
        return out

    def totals(self):
        out = {'passed': 0, 'failed': 0, 'skipped': 0, 'blocked': 0}
        for r in self.results:
            out[r['status']] += 1
        return out

    def write(self, extra=None):
        totals = self.totals()
        data = {'run': self.token, 'server': self.server, 'totals': totals, 'steps': self.results,
                'state': {k: v for k, v in self.state.items() if k in ('event_code', 'event_id', 'claimed_code',
                                                                        'test_event_code')},
                **(extra or {})}
        with open(os.path.join(self.out, 'results.json'), 'w') as fh:
            json.dump(data, fh, indent=1, default=str)
        lines = [f'## Customer journey · web · run `{self.token}`', '',
                 f'{totals["passed"]} passed · {totals["failed"]} failed · {totals["blocked"]} blocked · '
                 f'{totals["skipped"]} skipped · against {urlsplit(self.server).hostname}', '',
                 '| | Step | Time | Detail |', '|---|---|---:|---|']
        for r in self.results:
            icon = {'passed': '✅', 'failed': '❌', 'skipped': '⏭️', 'blocked': '⛔'}[r['status']]
            detail = (r['detail'] or ', '.join(f'{k} {v}' for k, v in r['facts'].items()
                                                if isinstance(v, (int, float, str)) and len(str(v)) < 60))
            lines.append(f'| {icon} | `{r["step"]}` | {r["seconds"]} s | {detail[:200].replace("|", "/")} |')
        for r in self.results:
            if r.get('diagnostics'):
                lines += ['', f'**Diagnostics `{r["step"]}`**:', '```', r['diagnostics'][:6000], '```']
        for key, value in (extra or {}).items():
            if key in ('health', 'cleanup', 'cost'):
                lines += ['', f'**{key.title()}**: `{json.dumps(value, default=str)[:900]}`']
        with open(os.path.join(self.out, 'summary.md'), 'w') as fh:
            fh.write('\n'.join(lines) + '\n')
        return totals


# ---------------------------------------------------------------------------
# Browser helpers
# ---------------------------------------------------------------------------

def csrf_post(page, path, data, *, server, accept_json=False):
    """POST a console form the way its own <form> would (the page's session and CSRF cookie). For actions whose button
    lives in a menu or a dialog; most steps click the real button instead."""
    token = next((c['value'] for c in page.context.cookies() if c['name'] == 'csrftoken'), '')
    headers = {'X-CSRFToken': token, 'Referer': server + path}
    if accept_json:
        headers['Accept'] = 'application/json'
    return page.request.post(server + path, form=data, headers=headers, max_redirects=0)


def sign_up(page, server, email, password, *, next_path=''):
    page.goto(server + '/console/signup/' + (f'?next={next_path}' if next_path else ''))
    page.fill('input[name=email]', email)
    page.fill('input[name=password]', password)
    page.get_by_role('button', name=re.compile('sign up', re.I)).click()
    page.wait_for_load_state()
    if '/signup/' in page.url:
        raise AssertionError(f'sign-up stayed on the form: {page.locator("main").inner_text()[:300]}')


def sign_in(page, server, email, password, totp_secret=None):
    page.goto(server + '/accounts/login/')
    page.locator('input[name=username]').fill(email)
    page.locator('input[name=password]').fill(password)
    page.locator('input[name=password]').press('Enter')
    page.wait_for_load_state()
    if '/accounts/2fa/' in page.url:
        if not totp_secret:
            raise AssertionError('the account asks for a second factor and no TOTP secret is set')
        code, _ = fresh_totp(totp_secret)
        page.locator('input[name=code]').fill(code)
        page.locator('input[name=code]').press('Enter')
        page.wait_for_load_state()
    if '/accounts/' in page.url:
        raise AssertionError(f'sign-in stayed on {page.url}: {page.locator("body").inner_text()[:300]}')


def chat_default_off(page, server):
    """New accounts open the console in the full-screen chat; the journey drives the classic pages (the same views)."""
    resp = csrf_post(page, '/console/chat-default/', {'on': '', 'next': '/console/'}, server=server)
    if resp.status >= 400:
        raise AssertionError(f'chat default: HTTP {resp.status}')
