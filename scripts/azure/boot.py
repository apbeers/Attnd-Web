"""Runs Attnd on Azure App Service (docs/ops/azure.md). The startup command is `python scripts/azure/boot.py`.

One container does what Heroku's release phase, web dyno, tasks dyno and Scheduler do: it loads the settings, runs the
release steps (Procfile), then keeps gunicorn, the task worker and the 10-minute scheduler running. Only the standard
library: it must work before the app does.

Settings come from App Service (they win) and from /home/attnd/env.json, the keys that came straight from Heroku.
That file is written by the intake: while INTAKE_SHA256 names a token that was not used yet, the container serves one
thing, a POST to /intake with that token and a JSON object, and then starts normally. No value is ever logged.
"""
import hashlib
import hmac
import http.server
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = Path(os.environ.get('ATTND_STATE_DIR') or '/home/attnd')
PORT = int(os.environ.get('PORT') or 8000)
RELEASE = [  # the Procfile's release line; True = the site must not start without it
    (True, 'migrate --noinput'), (True, 'createcachetable'), (True, 'collectstatic --noinput -v0'),
    (True, 'start_event_ids'), (False, 'seed_test_data'), (False, 'load_showcase_events --if-enabled'),
    (False, 'publish_snapshots'), (False, 'store_graph')]
SCHEDULE_SECONDS = 600
stopping = threading.Event()
children = []


def say(text):
    print(f'[boot] {text}', flush=True)


# ---- Settings

def private_write(path, text):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = path.with_suffix('.part')
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as out:
        out.write(text)
    os.replace(part, path)


def valid_settings(raw):
    values = json.loads(raw)
    if not isinstance(values, dict) or not values or not all(
            re.fullmatch(r'[A-Z][A-Z0-9_]*', k) and isinstance(v, str) for k, v in values.items()):
        raise ValueError('not an object of settings')
    return values


def intake(wanted):
    """Serve /intake until the settings arrive. True once they are stored."""
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def answer(self, status, text):
            self.send_response(status)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            self.answer(503, 'Waiting for the settings')

        def do_POST(self):
            token = self.headers.get('Authorization', '').removeprefix('Bearer ').encode()
            if self.path != '/intake' or not hmac.compare_digest(hashlib.sha256(token).hexdigest(), wanted):
                return self.answer(404, 'Not found')
            try:
                values = valid_settings(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 200_000)))
            except ValueError:
                return self.answer(400, 'Not an object of settings')
            private_write(STATE / 'env.json', json.dumps(values))
            private_write(STATE / 'intake-used', wanted)
            self.answer(200, f'Stored {len(values)} settings')
            done.set()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    say('Waiting for the settings at /intake')
    while not done.wait(1) and not stopping.is_set():
        pass
    time.sleep(1)  # the answer goes out first
    server.shutdown()
    server.server_close()
    return done.is_set()


def own_address():
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return ''


def load_settings():
    wanted = os.environ.pop('INTAKE_SHA256', '').strip().lower()
    used = STATE / 'intake-used'
    if wanted and (not used.exists() or used.read_text() != wanted) and not intake(wanted):
        sys.exit(0)
    stored = STATE / 'env.json'
    values = valid_settings(stored.read_text()) if stored.exists() else {}
    off = {k.strip() for k in os.environ.get('LEAVE_OFF', '').split(',') if k.strip()}
    added = [k for k in values if k not in os.environ and k not in off]
    os.environ.update({k: values[k] for k in added})
    os.environ.update(dict.fromkeys(off, ''))
    if off:
        say(f'Left off: {", ".join(sorted(off))}')
    say(f'{len(added)} settings from the stored file')
    commit = (ROOT / 'scripts/azure/COMMIT').read_text().strip()
    if re.fullmatch(r'[0-9a-f]{40}', commit):
        os.environ['HEROKU_SLUG_COMMIT'] = commit  # the app's name for "the commit that runs"
    if os.environ.get('WEBSITE_SITE_NAME'):  # on App Service: its start-up check asks the container's own address
        hosts = [os.environ.get('ALLOWED_HOSTS_EXTRA', ''), own_address()]
        os.environ['ALLOWED_HOSTS_EXTRA'] = ','.join(filter(None, hosts))
    say(f'Python {sys.version.split()[0]}, commit {commit[:12]}')


# ---- Processes

def environment(name):
    """DYNO says which kind of process this is (background/runs.py, events/covers.py, attnd/geoip.py)."""
    return {**os.environ, 'DYNO': name, 'PYTHONUNBUFFERED': '1'}


def manage(command, name):
    started = time.monotonic()
    code = subprocess.run([sys.executable, 'manage.py', *shlex.split(command)], cwd=ROOT, env=environment(name)).returncode
    say(f'{command.split()[0]}: exit {code} after {time.monotonic() - started:.0f} s')
    return code


def start(args, name):
    child = subprocess.Popen(args, cwd=ROOT, env=environment(name))
    children.append(child)
    return child


def keep_tasks_running():
    while not stopping.is_set():
        child = start([sys.executable, 'manage.py', 'run_tasks'], 'tasks.1')
        child.wait()
        children.remove(child)
        if not stopping.wait(10):
            say(f'run_tasks ended ({child.returncode}); starting it again')


def schedule():
    number = 0
    stopping.wait(60)
    while not stopping.is_set():
        began = time.monotonic()
        number += 1
        child = start([sys.executable, 'manage.py', 'run_scheduled_tasks'], f'scheduler.{number}')
        child.wait()
        children.remove(child)
        if child.returncode:
            say(f'run_scheduled_tasks: exit {child.returncode}')
        stopping.wait(max(5, SCHEDULE_SECONDS - (time.monotonic() - began)))


def run_once():
    """RUN_ONCE = one manage.py command, run one time for each new value (the one-off dyno)."""
    command = os.environ.get('RUN_ONCE', '').strip()
    marker = STATE / 'run-once'
    digest = hashlib.sha256(command.encode()).hexdigest()
    if command and not (marker.exists() and marker.read_text() == digest):
        private_write(marker, digest)
        manage(command, 'run.1')


def stop(*_):
    stopping.set()
    for child in list(children):
        child.terminate()


def main():
    os.chdir(ROOT)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    load_settings()
    for needed, command in RELEASE:
        if manage(command, 'release.1') and needed:
            say('The release failed: the site does not start')
            sys.exit(1)
    web = start([sys.executable, '-m', 'gunicorn', 'attnd.asgi', '--worker-class', 'asgi', '--workers', '1',
                 '--timeout', '300', '--bind', f'0.0.0.0:{PORT}'], 'web.1')
    jobs = [run_once, keep_tasks_running]
    if os.environ.get('SCHEDULER', '1') != '0':
        jobs.append(schedule)
    for job in jobs:
        threading.Thread(target=job, daemon=True).start()
    code = web.wait()
    stop()
    for child in list(children):
        try:
            child.wait(20)
        except subprocess.TimeoutExpired:
            child.kill()
    sys.exit(code)


if __name__ == '__main__':
    main()
