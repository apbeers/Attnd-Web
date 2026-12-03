"""What a piece of server code touched while it ran (docs/system/platform-graph.md → How the server part is traced): the
SQL tables and columns it read and wrote (Django's compiled SQL parsed back), the outside hosts it tried to reach
(every outgoing connection is refused and recorded), the emails it sent and the pushes and background work it started.
`manage.py build_graph` runs each console page, action, endpoint and scheduler step inside `Recorder.on(node_id)`."""

import queue
import re
import socket
import threading
from collections import defaultdict
from contextlib import contextmanager, ExitStack
from unittest import mock
from urllib.parse import urlsplit

# Django's own bookkeeping, read by every request: left out of the graph (they would connect everything to everything).
NOISE_TABLES = {'django_session', 'django_content_type', 'auth_permission', 'django_migrations', 'auth_group',
                'auth_group_permissions', 'auth_user_groups', 'auth_user_user_permissions', 'django_cache',
                'django_admin_log', 'otp_static_staticdevice', 'otp_totp_totpdevice'}
CONTROL = re.compile(r'^\s*(SAVEPOINT|RELEASE|ROLLBACK|BEGIN|COMMIT|SET|SHOW|LOCK|DECLARE|CLOSE|FETCH)\b', re.I)
TABLE_REF = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE)\s+"(\w+)"(?:\s+(?:AS\s+)?(?!(?:WHERE|ON|INNER|LEFT|RIGHT|FULL|'
                       r'CROSS|JOIN|GROUP|ORDER|LIMIT|OFFSET|SET|VALUES|USING|RETURNING|FOR|UNION|HAVING|WINDOW)\b)'
                       r'"?([A-Za-z]\w*)"?)?', re.I)
QUALIFIED = re.compile(r'(?:"(\w+)"|\b([A-Z]\d+))\."(\w+)"')
INSERT = re.compile(r'^\s*INSERT\s+INTO\s+"(\w+)"\s*\(([^)]*)\)', re.I)
UPDATE = re.compile(r'^\s*UPDATE\s+"(\w+)"\s+SET\s+(.*?)(?:\s+WHERE\s+(.*))?$', re.I | re.S)
DELETE = re.compile(r'^\s*DELETE\s+FROM\s+"(\w+)"', re.I)
SET_COLUMN = re.compile(r'(?:^|,)\s*"(\w+)"\s*=')
RETURNING = re.compile(r'\sRETURNING\s.*$', re.I | re.S)


def parse_sql(sql):
    """(reads, writes): sets of (table, column or None) from one statement Django compiled."""
    reads, writes = set(), set()
    if not sql or CONTROL.match(sql):
        return reads, writes
    sql = RETURNING.sub('', sql)
    aliases = {}
    tables = set()
    for m in TABLE_REF.finditer(sql):
        tables.add(m.group(1))
        if m.group(2):
            aliases[m.group(2)] = m.group(1)

    def columns(text):
        out = set()
        for m in QUALIFIED.finditer(text):
            name = m.group(1) or m.group(2)
            table = aliases.get(name, name)
            if table in tables or name in aliases:
                out.add((table, m.group(3)))
        return out

    m = INSERT.match(sql)
    if m:
        writes |= {(m.group(1), c) for c in re.findall(r'"(\w+)"', m.group(2))}
        rest = sql[m.end():]
        reads |= columns(rest)
        return reads, writes
    m = UPDATE.match(sql)
    if m:
        table = m.group(1)
        set_part = m.group(2)
        writes |= {(table, c) for c in SET_COLUMN.findall(set_part)}
        reads |= columns(set_part) | columns(m.group(3) or '')
        reads |= {(t, None) for t in tables if t != table}
        return reads, writes
    m = DELETE.match(sql)
    if m:
        writes.add((m.group(1), None))
        reads |= columns(sql[m.end():])
        return reads, writes
    found = columns(sql)
    reads |= found
    reads |= {(t, None) for t in tables if not any(t == ft for ft, _ in found)}
    return reads, writes


class Found:
    def __init__(self):
        self.reads, self.writes = set(), set()
        self.hosts, self.pushes, self.jobs = set(), set(), set()
        self.mail = 0
        self.queries = 0
        self.errors = []


class Recorder:
    """Collects, per node id, what ran while that node was the innermost `on()`."""

    def __init__(self):
        self.stack = []
        self.found = defaultdict(Found)
        self._local = threading.local()
        self.pending = []  # (job id, target, args, kwargs): thread targets started while recording

    @property
    def current(self):
        return self.stack[-1] if self.stack else None

    @contextmanager
    def on(self, node_id):
        self.stack.append(node_id)
        try:
            yield self.found[node_id]
        finally:
            self.stack.pop()

    def __call__(self, execute, sql, params, many, context):
        node = self.current
        if node is not None:
            reads, writes = parse_sql(sql)
            f = self.found[node]
            f.queries += 1
            f.reads |= {r for r in reads if r[0] not in NOISE_TABLES}
            f.writes |= {w for w in writes if w[0] not in NOISE_TABLES}
        return execute(sql, params, many, context)

    def note(self, what, value):
        node = self.current
        if node is not None:
            getattr(self.found[node], what).add(value)


LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1', '', None}


class Refused(OSError):
    """An outgoing connection the graph builder refused (and recorded)."""


@contextmanager
def guarded(recorder, db_hosts=()):
    """Refuse every outgoing connection (recording its host), record the pushes (events.push senders), the background
    work started (threads, background.enqueue, on_commit callbacks run at once) while recording."""
    import http.client
    import urllib.error
    import urllib.request

    import httpx
    allowed = set(LOCAL_HOSTS) | set(db_hosts)
    real_getaddrinfo = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if host in allowed:
            return real_getaddrinfo(host, *args, **kwargs)
        recorder.note('hosts', str(host))
        raise socket.gaierror(f'graph builder: no outgoing connections ({host})')

    def httpx_send(self, request, *args, **kwargs):
        recorder.note('hosts', request.url.host)
        raise httpx.ConnectError('graph builder: no outgoing connections', request=request)

    async def httpx_send_async(self, request, *args, **kwargs):
        recorder.note('hosts', request.url.host)
        raise httpx.ConnectError('graph builder: no outgoing connections', request=request)

    def opener_open(self, fullurl, *args, **kwargs):
        url = fullurl if isinstance(fullurl, str) else fullurl.full_url
        recorder.note('hosts', urlsplit(url).hostname or '')
        raise urllib.error.URLError('graph builder: no outgoing connections')

    real_connect = http.client.HTTPConnection.connect

    def http_connect(self):
        if self.host in allowed:
            return real_connect(self)
        recorder.note('hosts', self.host)
        raise Refused('graph builder: no outgoing connections')

    def send_apns(tokens, payload, push_type='alert', **kwargs):
        from events import push
        kind = 'liveactivity' if push_type == 'liveactivity' else str(payload.get('type', 'alert'))
        urgent = ':urgent' if payload.get('priority') == 'urgent' and push_type != 'liveactivity' else ''
        recorder.note('pushes', f'apns:{kind}{urgent}')
        return push.SendResult()

    def send_fcm(tokens, data, notification=None, **kwargs):
        from events import push
        urgent = ':urgent' if data.get('priority') == 'urgent' else ''
        recorder.note('pushes', f"fcm:{data.get('type', 'notification')}{urgent}")
        return push.SendResult()

    def content_changed(event_id, *args, **kwargs):
        recorder.note('jobs', 'content_push')

    real_start = threading.Thread.start

    def thread_start(self):
        if recorder.current is None:
            return real_start(self)
        name = re.sub(r'[-_]?\d+$', '', self.name or 'thread') or 'thread'
        if name.startswith(('Thread', 'api-request-counts', 'diagnostics-capture')):
            return None  # infrastructure threads (request counts, log capture): not part of the graph
        recorder.note('jobs', name)
        recorder.pending.append((name, getattr(self, '_target', None), getattr(self, '_args', ()),
                                 getattr(self, '_kwargs', {})))
        return None

    def on_commit(func, using=None, robust=False):
        if recorder.current is None:
            return None
        recorder.pending.append(('on_commit', func, (), {}))
        return None

    def enqueue(task, *args, fallback=None, **kwargs):
        name = getattr(task, 'name', '') or getattr(getattr(task, 'func', None), '__name__', '') or 'task'
        recorder.note('jobs', name.rsplit('.', 1)[-1])
        return None

    with ExitStack() as stack:
        stack.enter_context(mock.patch('socket.getaddrinfo', getaddrinfo))
        stack.enter_context(mock.patch.object(httpx.HTTPTransport, 'handle_request', httpx_send))
        stack.enter_context(mock.patch.object(httpx.AsyncHTTPTransport, 'handle_async_request', httpx_send_async))
        stack.enter_context(mock.patch.object(urllib.request.OpenerDirector, 'open', opener_open))
        stack.enter_context(mock.patch.object(http.client.HTTPConnection, 'connect', http_connect))
        stack.enter_context(mock.patch('events.push.send_apns', send_apns))
        stack.enter_context(mock.patch('events.push.send_fcm', send_fcm))
        stack.enter_context(mock.patch('events.push.content_changed', content_changed))
        stack.enter_context(mock.patch.object(threading.Thread, 'start', thread_start))
        stack.enter_context(mock.patch('django.db.transaction.on_commit', on_commit))
        stack.enter_context(mock.patch('background.enqueue', enqueue))
        stack.enter_context(mock.patch('time.sleep', lambda seconds: None))  # SDK retries and waits: no waiting
        from django.db.backends.base.base import BaseDatabaseWrapper
        real_close = BaseDatabaseWrapper.close

        def close(self):
            if self.in_atomic_block:
                return None  # a job giving its connection back inside the traced savepoint: keep it
            return real_close(self)
        stack.enter_context(mock.patch.object(BaseDatabaseWrapper, 'close', close))
        yield recorder


def run_pending(recorder, node_id, limit=6):
    """Run the on_commit callbacks and thread targets started under `node_id`, inline, each under its own job node
    (threads) or the same node (on_commit), at most `limit` of them; errors are recorded, never raised."""
    done = 0
    while recorder.pending and done < limit:
        name, target, args, kwargs = recorder.pending.pop(0)
        done += 1
        if target is None or any(isinstance(a, queue.Queue) for a in args):
            continue  # a queue worker waits for more work forever: its job node is enough
        where = node_id if name == 'on_commit' else f'job:{name}'
        with recorder.on(where) as found:
            try:
                target(*args, **(kwargs or {}))
            except Exception as exc:  # Not logged: a job that fails without its outside services is still traced
                found.errors.append(f'{type(exc).__name__}: {str(exc)[:120]}')
    recorder.pending.clear()
