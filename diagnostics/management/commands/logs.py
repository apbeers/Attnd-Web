"""Query the unified logs (docs/shared/logging.md §7): Claude Code's main tool, locally and as a Heroku one-off.

    python manage.py logs search --event DEMO --level warning --since 2h
    python manage.py logs request 4f0c9a1b2c3d4e5f
    python manage.py logs errors --new --since 7d
    python manage.py logs error 12 [--mark fixed|known|new]
    python manage.py logs ref ATTND-ERR-DEV-12-918273     an error alert's reference: the group + that occurrence
    python manage.py logs slow --since 24h
    python manage.py logs event DEMO --around "2026-11-29 14:30" --minutes 5
    python manage.py logs session 1b7e0a… | logs diag D-7K3QX | logs tasks --failed | logs stats
    python manage.py logs purge [--dry-run]

`--json` on any command prints JSON (one object per line for lists) instead of text. Everything reads through
diagnostics/query.py, the same functions as the MCP tools and Platform → Logs.
"""
import json

from django.core.management.base import BaseCommand, CommandError

from diagnostics import query


def _short(value, limit=160):
    text = str(value)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def record_line(r):
    ts = str(r.get('ts', ''))[:23].replace('T', ' ')
    ids = ' '.join(f'{k}={r[k]}' for k in ('event_id', 'req_id', 'session_id', 'anon_id', 'user_id', 'diag', 'task',
                                           'group_id') if r.get(k) not in (None, ''))
    fields = json.dumps(r['f'], separators=(',', ':'), ensure_ascii=False) if r.get('f') else ''
    error = r.get('error') or {}
    err = f" !{error.get('type', '')}: {error.get('message', '')}" if error else ''
    crumb = ' (crumb)' if r.get('crumb') else ''
    flags = f" flags={','.join(r['flags'])}" if r.get('flags') else ''
    return (f"{ts} {str(r.get('level', '')).upper():7} {r.get('source', ''):7} {r.get('event', '')} "
            f"{_short(r.get('msg', ''), 200)}{err}{crumb}  {ids} {_short(fields, 300)}{flags}").rstrip()


class Command(BaseCommand):
    help = 'Search and read the unified logs (records, requests, error groups, tasks; docs/shared/logging.md).'

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest='subcommand', required=True)

        def command(name, help_text):
            p = sub.add_parser(name, help=help_text)
            p.add_argument('--json', action='store_true', help='JSON instead of text')
            return p

        s = command('search', 'records matching filters, newest first')
        for flag, help_text in (('--event', 'event code or id'), ('--level', 'at least this level'),
                                ('--source', 'ios / android / server / browser'), ('--name', 'event name (net.* ok)'),
                                ('--req', 'request id'), ('--session', 'session_id or a debug code'),
                                ('--anon', 'anon_id'), ('--user', 'email or user id'), ('--diag', 'D-XXXXX'),
                                ('--task', 'task name or prefix'), ('--text', 'words in the message'),
                                ('--cat', 'category'), ('--env', 'prod / dev'), ('--group', 'error group id'),
                                ('--since', '2h, 7d or an ISO time'), ('--until', '2h, 7d or an ISO time')):
            s.add_argument(flag, help=help_text)
        s.add_argument('--limit', type=int, default=200)
        command('request', 'one request with its spans and the lines around it').add_argument('req_id')
        e = command('errors', 'error groups, newest first')
        e.add_argument('--new', action='store_true')
        e.add_argument('--status', choices=('new', 'known', 'fixed'))
        e.add_argument('--source')
        e.add_argument('--since')
        e.add_argument('--limit', type=int, default=100)
        g = command('error', 'one error group with its latest occurrences')
        g.add_argument('group_id', type=int)
        g.add_argument('--mark', choices=('new', 'known', 'fixed'), help='set the group status')
        g.add_argument('--release', default='', help='with --mark fixed: the release it was fixed in')
        command('ref', "an error alert's reference (ATTND-ERR-<ENV>-<group>-<record>): the group and that "
                'occurrence with the lines before and after it').add_argument('ref')
        sl = command('slow', 'p50 / p95 / max per route')
        sl.add_argument('--route')
        sl.add_argument('--since', default='24h')
        sl.add_argument('--limit', type=int, default=50)
        ev = command('event', "one event's timeline across the server and the phones")
        ev.add_argument('event')
        ev.add_argument('--around')
        ev.add_argument('--minutes', type=int, default=5)
        command('session', 'an app launch (session_id) or a debug session').add_argument('session_id')
        command('diag', 'a debug session D-XXXXX').add_argument('code')
        t = command('tasks', 'task runs, newest first')
        t.add_argument('--failed', action='store_true')
        t.add_argument('--name')
        t.add_argument('--event')
        t.add_argument('--since')
        t.add_argument('--limit', type=int, default=100)
        command('stats', 'sizes, counts, the cap')
        command('purge', 'retention and the cap now').add_argument('--dry-run', action='store_true')

    def handle(self, *args, **o):
        name = o['subcommand']
        try:
            result = getattr(self, 'do_' + name)(o)
        except query.QueryError as error:
            raise CommandError(str(error))
        if result is None:
            raise CommandError('Nothing found.')
        if o.get('json'):
            if isinstance(result, list):
                for item in result:
                    self.stdout.write(json.dumps(item, ensure_ascii=False, default=str))
            else:
                self.stdout.write(json.dumps(result, ensure_ascii=False, default=str, indent=1))
            return
        self.stdout.write(getattr(self, 'text_' + name)(result, o))

    # -- queries --
    def do_search(self, o):
        keys = ('event', 'level', 'source', 'name', 'req', 'session', 'anon', 'user', 'diag', 'task', 'text', 'cat',
                'env', 'group', 'since', 'until', 'limit')
        return query.search({k: o.get(k) for k in keys})

    def do_request(self, o):
        return query.request_detail(o['req_id'])

    def do_errors(self, o):
        return query.error_groups({k: o.get(k) for k in ('new', 'status', 'source', 'since', 'limit')})

    def do_error(self, o):
        if o.get('mark'):
            from diagnostics import errors
            from diagnostics.models import ErrorGroup
            group = ErrorGroup.objects.filter(pk=o['group_id']).first()
            if group is None:
                return None
            errors.set_status(group, o['mark'], o.get('release', ''))
        return query.error_group(o['group_id'])

    def do_ref(self, o):
        return query.by_reference(o['ref'])

    def do_slow(self, o):
        return query.slow_routes({k: o.get(k) for k in ('route', 'since', 'limit')})

    def do_event(self, o):
        return query.event_timeline(o['event'], o.get('around'), o.get('minutes'))

    def do_session(self, o):
        return query.session(o['session_id'])

    def do_diag(self, o):
        return query.diag(o['code'])

    def do_tasks(self, o):
        return query.tasks({k: o.get(k) for k in ('failed', 'name', 'event', 'since', 'limit')})

    def do_stats(self, o):
        return query.stats()

    def do_purge(self, o):
        from diagnostics.purge import purge
        return purge(dry_run=o.get('dry_run', False))

    # -- text --
    def text_search(self, rows, o):
        return '\n'.join(record_line(r) for r in reversed(rows)) or '(no records)'

    def text_request(self, d, o):
        out = []
        r = d['request']
        if r:
            out.append(f"{r['ts']} {r['method']} {r['route']} → {r['status']} in {r['ms']} ms (db {r['db_ms']} ms / "
                       f"{r['db_queries']} queries, outside {r['ext_ms']} ms) keep={r['keep']} screen={r['screen']} "
                       f"event={r['event_id']} user={r['user_id']} release={r['release']}")
        else:
            out.append('(the request itself was not kept)')
        if d['spans']:
            out.append('Spans:')
            out += [f"  {s['ts'][11:23]} {s['kind']:9} {s['op']} {s['ms']} ms {s['status']}"
                    f"{'' if s['ok'] else ' FAILED'}" for s in d['spans']]
        if d['server']:
            out.append('Server lines:')
            out += ['  ' + record_line(x) for x in d['server']]
        if d['app']:
            out.append('App lines around it:')
            out += ['  ' + record_line(x) for x in d['app']]
        if d['previous_req_id'] or d['next_req_id']:
            out.append(f"Same app session: previous {d['previous_req_id'] or '—'}, next {d['next_req_id'] or '—'}")
        return '\n'.join(out)

    def text_errors(self, rows, o):
        lines = [f"#{g['id']:<5} {g['status']:5} {g['count']:>6}× {g['source']:7} last {g['last_seen'][:16]} "
                 f"{_short(g['title'], 120)}  [{g['where']}]" for g in rows]
        return '\n'.join(lines) or '(no error groups)'

    def text_error(self, d, o):
        g = d['group']
        out = [f"#{g['id']} {g['status']} · {g['source']} {g['env']} · {g['event']} · {g['count']} times "
               f"({g['first_seen'][:16]} → {g['last_seen'][:16]}) · releases {g['first_release']} → {g['last_release']}",
               f"  {g['title']}", f"  where: {g['where'] or '—'}  fingerprint {g['fingerprint']}"]
        for occ in d['occurrences']:
            out.append('—' * 40)
            out += ['  ' + record_line(x) for x in occ['before']]
            out.append('> ' + record_line(occ['record']))
            for frame in (occ['record'].get('error') or {}).get('stack', [])[:12]:
                out.append(f"    {frame.get('file', '')}:{frame.get('line', '')} {frame.get('func', '')}"
                           if isinstance(frame, dict) else f'    {frame}')
        return '\n'.join(out)

    def text_ref(self, d, o):
        out = [f"Reference {d['ref']}", self.text_error({**d, 'occurrences': []}, o), '—' * 40]
        occ = d['occurrence']
        if occ is None:
            out.append('(this occurrence is no longer stored; the group keeps its counts: python manage.py logs '
                       f"error {d['group']['id']})")
            return '\n'.join(out)
        out.append('This occurrence, with the lines before and after it in the same context:')
        out += ['  ' + record_line(x) for x in occ['before']]
        out.append('> ' + record_line(occ['record']))
        for frame in (occ['record'].get('error') or {}).get('stack', [])[:12]:
            out.append(f"    {frame.get('file', '')}:{frame.get('line', '')} {frame.get('func', '')}"
                       if isinstance(frame, dict) else f'    {frame}')
        out += ['  ' + record_line(x) for x in occ['after']]
        if occ['record'].get('req_id'):
            out.append(f"The request: python manage.py logs request {occ['record']['req_id']}")
        return '\n'.join(out)

    def text_slow(self, rows, o):
        lines = [f"{r['method']:6} {r['route'][:70]:70} n={r['count']:<6} p50={r['p50']} p95={r['p95']} max={r['max']} "
                 f"5xx={r['server_errors']} e.g. {' '.join(r['examples'])}" for r in rows]
        return '\n'.join(lines) or '(no requests in that window)'

    def text_event(self, d, o):
        out = [f"Event {d['event_id']} {d['from'][:19]} → {d['to'][:19]}"]
        for item in d['items']:
            if item['kind'] == 'record':
                out.append(record_line(item))
            elif item['kind'] == 'request':
                out.append(f"{item['ts'][:23]} REQUEST {item['method']} {item['route']} {item['status']} "
                           f"{item['ms']} ms req_id={item['req_id']}")
            else:
                out.append(f"{item['ts'][:23]} TASK    {item['name']} {item['outcome']} {item['ms']} ms {item['detail']}")
        return '\n'.join(out)

    def text_session(self, d, o):
        if 'code' in d:
            return self.text_diag(d, o)
        return '\n'.join(record_line(r) for r in d['records']) or '(no records)'

    def text_diag(self, d, o):
        info = d['session']
        head = (f"{d['code']}: {info['platform']} {info['reason']} {info['app']} ({info['build']}) {info['model']} "
                f"{info['entries']} entries, {info['errors']} errors" if info else f"{d['code']} (no session row)")
        return '\n'.join([head, *(record_line(r) for r in d['records'])])

    def text_tasks(self, rows, o):
        return '\n'.join(f"{t['ts'][:19]} {t['outcome']:7} {t['name']:28} {t['ms']:>7} ms {t['key']} "
                         f"{_short(t['detail'], 120)}" for t in rows) or '(no task runs)'

    def text_stats(self, d, o):
        out = [f"{d['used_bytes'] / 1024 / 1024:.1f} of {d['cap_bytes'] / 1024 / 1024:.0f} MB ({d['used_pct']} %); "
               f"oldest record {d['oldest_record'] or '—'}"]
        out += [f"  {t['table']:34} {t['bytes'] / 1024 / 1024:8.2f} MB  ~{t['rows_estimate']} rows" for t in d['tables']]
        day = d['last_24h']
        out.append(f"Last 24 h: levels {day['levels']}, sources {day['sources']}, {day['requests']} kept requests, "
                   f"{day['failed_tasks']} failed tasks")
        out.append(f"Error groups: {d['groups']}")
        return '\n'.join(out)

    def text_purge(self, d, o):
        return ('logs purge' + (' (dry run)' if o.get('dry_run') else '') + ': '
                + ', '.join(f'{k} {v}' for k, v in d.items()))
