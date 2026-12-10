"""The server part of the platform graph, traced on the DEMO fixture (docs/system/platform-graph.md): every console page
GET and write action, the Ask Attnd registry, the components, every API endpoint (and where each bundle key comes
from), the scheduler steps and the background work they start, all run under `graph_recorder.Recorder` in a throwaway
database. `manage.py build_graph` drives it; the MCP tools are added there (the management command may import
mcp_server, which sits above this app)."""

import copy
import datetime as dt
import inspect
import json
import re
import tomllib
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

from platform_admin import graph_recorder as rec

ROOT = Path(settings.BASE_DIR)
KWARG = re.compile(r'<(?:(\w+):)?(\w+)>')


def route_label(route):
    """'console/events/<int:event_id>/locations/' → '/console/events/{id}/locations/'."""
    route = KWARG.sub(lambda m: '{id}' if m.group(2) == 'event_id' else '{' + m.group(2) + '}', route)
    return route if route.startswith('/') else '/' + route


def where(obj):
    """(repo-relative path, line) of a function / class, or ('', 0)."""
    try:
        obj = inspect.unwrap(getattr(obj, 'view_class', None) or getattr(obj, 'cls', None) or obj)
        path = Path(inspect.getsourcefile(obj)).resolve()
        line = inspect.getsourcelines(obj)[1]
        rel = path.relative_to(ROOT.resolve()).as_posix()
        if {'.venv', '.heroku', 'site-packages'} & set(rel.split('/')):
            return '', 0  # Django's own models (auth_user): no code of ours to link
        return rel, line
    except (TypeError, OSError, ValueError):  # Not logged: built-in or outside the repo; the node has no code link
        return '', 0


class Docs:
    """docs/**/*.md of a repo and the globs each owns (front matter `owns:`), for described_by edges."""

    def __init__(self, root, repo):
        self.root, self.repo = Path(root), repo
        self.owners = []
        for path in sorted(self.root.glob('docs/**/*.md')):
            text = path.read_text(encoding='utf-8', errors='replace')
            owns = []
            if text.startswith('---'):
                head = text.split('---', 2)[1] if text.count('---') >= 2 else ''
                owns = re.findall(r'^\s+-\s+"([^"]+)"', head, re.M)
            summary = re.search(r'^summary:\s*(.+)$', text[:2000], re.M)
            rel = path.relative_to(self.root).as_posix()
            self.owners.append((rel, [_glob_re(g) for g in owns], summary.group(1).strip() if summary else ''))

    def owner(self, rel_path):
        for doc, globs, _ in self.owners:
            if any(g.match(rel_path) for g in globs):
                return doc
        return ''

    def add_nodes(self, graph):
        for doc, _, summary in self.owners:
            graph.node(f'doc:{self.repo}:{doc}' if self.repo != 'web' else f'doc:{doc}', label=doc, repo=self.repo,
                       path=doc, summary=summary)

    def doc_id(self, doc):
        return f'doc:{self.repo}:{doc}' if self.repo != 'web' else f'doc:{doc}'


def _glob_re(pattern):
    out, i = '', 0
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
            end = pattern.find('}', i)
            out += '(?:' + '|'.join(re.escape(p) for p in pattern[i + 1:end].split(',')) + ')'
            i = end + 1
            continue
        else:
            out += re.escape(c)
        i += 1
    return re.compile(out + '$')


def contract_fields(contract):
    """{response key: [(key path, type)]} from contract/v2.json, paths like `locations[].name`."""
    out = {}

    def walk(shape, path, acc):
        if isinstance(shape, dict):
            for k, v in shape.items():
                p = f'{path}.{k}' if path else k
                acc.append((p, 'object' if isinstance(v, dict) else 'array' if isinstance(v, list) else v))
                walk(v, p, acc)
        elif isinstance(shape, list) and shape:
            walk(shape[0], path + '[]', acc)
    for key, shape in (contract.get('responses') or {}).items():
        acc = []
        walk(shape, '', acc)
        out[key] = acc
    return out


def response_prefix(key):
    """'GET events/<id>/bundle/' (and its X-Attnd-Sections variant) → '' (the bundle's fields have no prefix);
    'GET events/nearby/' → 'nearby:'."""
    if '/bundle/' in key:
        return ''
    route = key.split(' ', 1)[1].split(' (')[0].strip('/')
    route = route.replace('/api/', '').replace('api/', '')
    parts = [p for p in route.split('/') if p and not p.startswith('<') and p != 'events']
    return '/'.join(parts) + ':'


def endpoint_for_response(key):
    method, route = key.split(' ', 1)
    route = route.split(' (')[0]
    if not route.startswith('/'):
        route = '/api/v2/' + route
    return f'api:endpoint:{method} ' + route.replace('<id>', '{id}')


class ServerTracer:
    def __init__(self, graph, recorder, user, event, out=None):
        from console.testing import TwoFactorClient
        self.g, self.r, self.user, self.event = graph, recorder, user, event
        self.out = out or (lambda line: None)
        self.client = TwoFactorClient()
        self.client.force_login(user)
        self.docs = Docs(ROOT, 'web')
        self.skipped = []
        self.forms = {}  # POST action path -> [form dicts found on pages]
        self.page_components = {}
        self.ext_hosts = {}
        self.samples = {}

    # --- helpers ---------------------------------------------------------------------------------------------

    def code(self, node_id, obj=None, path='', line=0, **attrs):
        if obj is not None:
            path, line = where(obj)
        doc = self.docs.owner(path) if path else ''
        n = self.g.node(node_id, repo='web', path=path, line=line or None, doc=doc, **attrs)
        if doc:
            self.g.edge(node_id, self.docs.doc_id(doc), 'described_by')
        return n

    def column(self, table, col):
        tid = f'db:table:{table}'
        if not self.g.has(tid):
            self.g.node(tid, label=table)
        if col is None:
            return tid
        cid = f'db:column:{table}.{col}'
        if not self.g.has(cid):
            self.g.node(cid, label=f'{table}.{col}')
            self.g.edge(tid, cid, 'contains')
        return cid

    def apply(self, node_id, found):
        if found is None:
            return
        for table, col in sorted(found.reads, key=str):
            self.g.edge(node_id, self.column(table, col), 'reads', via='trace')
        for table, col in sorted(found.writes, key=str):
            self.g.edge(node_id, self.column(table, col), 'writes', via='trace')
        for host in sorted(found.hosts):
            ext = self.ext_hosts.get(host) or self.ext_for_host(host)
            self.g.edge(node_id, ext, 'calls', via='trace', detail=host)
        for push in sorted(found.pushes):
            pid = f'api:push:{push}'
            self.g.node(pid, label=push)
            self.g.edge(node_id, pid, 'pushes_to', via='trace')
            self.g.edge(pid, 'ext:apns' if push.startswith('apns') else 'ext:fcm', 'pushes_to')
        for job in sorted(found.jobs):
            self.g.node(f'job:{job}', label=job)
            self.g.edge(node_id, f'job:{job}', 'triggers', via='trace')
        if found.mail:
            self.g.edge(node_id, 'ext:mailgun', 'calls', via='trace', detail='email')

    def ext_for_host(self, host):
        for suffix, ext in self.ext_hosts.items():
            if host.endswith('.' + suffix):
                return ext
        # Any other host is an organizer's website (the AI import, website watching, Studio's site import).
        self.g.node('ext:event_websites', label="Organizers' websites (crawler, watching)", repo='web',
                    path='attnd/fetch.py')
        return 'ext:event_websites'

    @contextmanager
    def traced(self, node_id, rollback=True):
        """Run under the recorder, in a savepoint rolled back afterwards (the fixture stays as it was)."""
        from django.core import mail
        from django.db import transaction
        before = len(getattr(mail, 'outbox', []))
        found = None
        try:
            with transaction.atomic():
                with self.r.on(node_id) as found:
                    yield found
                    rec.run_pending(self.r, node_id)
                found.mail += max(0, len(getattr(mail, 'outbox', [])) - before)
                if rollback:
                    transaction.set_rollback(True)
        finally:
            if found is not None:
                self.apply(node_id, found)
                for name, f in list(self.r.found.items()):
                    if name.startswith('job:') and (f.reads or f.writes or f.hosts):
                        self.g.node(name, label=name[4:])
                        self.apply(name, f)
                        del self.r.found[name]

    # --- static parts ----------------------------------------------------------------------------------------

    def models(self):
        from django.apps import apps
        for model in apps.get_models():
            path, line = where(model)
            if not path and model._meta.db_table != 'auth_user':
                continue
            table = model._meta.db_table
            tid = f'db:table:{table}'
            self.code(tid, path=path, line=line, label=table, model=f'{model._meta.app_label}.{model.__name__}')
            for f in model._meta.concrete_fields:
                cid = f'db:column:{table}.{f.column}'
                self.g.node(cid, label=f'{table}.{f.column}', field=f.name, type=f.get_internal_type(), repo='web',
                            path=path, line=line)
                self.g.edge(tid, cid, 'contains')

    def externals(self):
        data = tomllib.loads((ROOT / 'docs' / 'system' / 'architecture.toml').read_text())
        for n in data.get('node', []):
            if n.get('layer') not in ('external', 'data') or n['id'] == 'postgres':
                continue
            ext = f"ext:{n['id']}"
            code = (n.get('code') or [''])[0]
            self.g.node(ext, label=n.get('label', n['id']), repo='web', summary=n.get('description', ''),
                        path=code if code and ':' not in code and '*' not in code else '', hosts=n.get('hosts', []))
            for host in n.get('hosts', []):
                self.ext_hosts[host] = ext
        self.g.node('ext:mailgun', label='Mailgun')
        self.g.node('ext:apns', label='Apple Push (APNs)')
        self.g.node('ext:fcm', label='Firebase Cloud Messaging')

    # --- console pages and writes ------------------------------------------------------------------------------

    def sample_kwargs(self):
        from console import parity
        s = {k: v[0] for k, v in parity.sample_ids(self.event).items()}
        s['user_id'] = self.user.pk
        s['code'] = self.event.event_code
        if 'prospect_id' in s:
            s['pk'] = s['prospect_id']
        self.samples = s
        return s

    def kwargs_for(self, route):
        kwargs, missing = {}, []
        for conv, name in KWARG.findall(route):
            if name in self.samples:
                kwargs[name] = self.samples[name]
            else:
                missing.append(name)
        return kwargs, missing

    def pages(self):
        from django.urls import reverse

        from agent import pages as agent_pages
        from agent import registry
        from console import parity
        self.sample_kwargs()
        views = {}
        for route, name, pattern in registry.console_patterns():
            if not name:
                continue
            label = route_label(route)
            page_id = f'web:page:{label}'
            view_id = f'web:view:{name}'
            if view_id not in views:
                views[view_id] = self.code(view_id, pattern.callback, label=name, route=label)
            if registry.off_limits('/' + route):
                self.skipped.append({'node': page_id, 'reason': 'off-limits to tracing (account security)'})
                continue
            kwargs, missing = self.kwargs_for(route)
            if missing:
                self.g.node(page_id, label=label, route=label, url_name=name)
                self.g.edge(page_id, view_id, 'calls')
                self.skipped.append({'node': page_id, 'reason': 'needs ' + ', '.join(missing) + ' (special state)'})
                continue
            url = reverse(name, kwargs=kwargs)
            self.g.node(page_id, label=label, route=label, url_name=name, repo='web',
                        path=views[view_id].get('path'), line=views[view_id].get('line'))
            self.g.edge(page_id, view_id, 'calls')
            with self.traced(page_id) as found:
                response = self.client.get(url, secure=True)
                status = response.status_code
                html = ''
                if status == 200 and 'text/html' in response.get('Content-Type', ''):
                    html = response.content.decode('utf-8', 'replace')
            if status == 405:  # a POST-only URL: the view is the node, there is no page
                del self.g.nodes[page_id]
                self.g.edges.pop((page_id, view_id, 'calls'), None)
                for key in [k for k in self.g.edges if page_id in k[:2]]:
                    del self.g.edges[key]
                continue
            if status != 200:
                reason = f'HTTP {status}' + (f" → {response.get('Location', '')[:80]}" if 300 <= status < 400 else '')
                self.skipped.append({'node': page_id, 'reason': reason})
                self.g.node(page_id, status=status)
                found.errors.append(reason)
                continue
            for comp in sorted(set(parity.COMPONENT_CLASS.findall(html))):
                self.page_components.setdefault(page_id, set()).add(comp)
            for form in agent_pages.forms(html, url):
                if form['method'] == 'post' and form['action']:
                    self.forms.setdefault(form['action'], []).append(form)

    def writes(self):
        from django.urls import NoReverseMatch, reverse

        from agent import registry
        reg = registry.registry()
        for name, action in sorted(reg['writes'].items()):
            aid = f'agent:action:{name}'
            self.code(aid, action.view, label=name, summary=action.description[:200], confirm=action.ask == 'always',
                      mcp=action.mcp, kind_detail='write')
            view_id = f'web:view:{action.url_name}'
            self.g.edge(aid, view_id, 'calls', via='registry')
            kwargs, missing = self.kwargs_for(action.route)
            if missing:
                self.skipped.append({'node': aid, 'reason': 'needs ' + ', '.join(missing) + ' (special state)'})
                continue
            try:
                url = reverse(action.url_name, kwargs=kwargs)
            except NoReverseMatch:  # Not logged: recorded as a coverage gap
                self.skipped.append({'node': aid, 'reason': 'URL does not reverse with the samples'})
                continue
            data = {}
            names = set(registry.form_field_names(action))
            forms = self.forms.get(url, [])
            if forms:
                best = max(forms, key=lambda f: len(names & f['names']))
                for key, value in best['fields']:
                    data.setdefault(key, []).append(value)
            for key, value in action.fixed.items():
                data[key] = [str(value)]
            if action.form:
                prefix = f'{action.prefix}-' if action.prefix else ''
                fields = registry.form_fields(action.form)
                for fname in names:
                    key = prefix + fname
                    if fields[fname].required and not any(v not in ('', None) for v in data.get(key, [])):
                        sample = _sample_value(fields[fname], self.event)
                        if sample is not None:
                            data[key] = [sample]
            with self.traced(view_id) as found:
                headers = {'HTTP_ACCEPT': 'application/json'} if action.json else {}
                try:
                    response = self.client.post(url, {k: v for k, v in data.items()}, secure=True, **headers)
                    status = response.status_code
                except Exception as exc:  # Not logged: a view that fails on sample data is a recorded coverage gap
                    status = f'{type(exc).__name__}'
            ok = isinstance(status, int) and status < 400
            self.g.node(aid, traced=('ok' if ok else f'HTTP {status}' if isinstance(status, int) else status),
                        form_found=bool(forms))
            if not ok:
                self.skipped.append({'node': aid, 'reason': f'POST answered {status} with the page\'s form values'})
            elif not (found.writes or found.hosts or found.jobs):
                self.skipped.append({'node': aid, 'reason': 'POST wrote nothing with the page\'s own form values '
                                                            '(validation or no change)'})

    def reads(self):
        from agent import registry
        reg = registry.registry()
        for url_name, action in sorted(reg['reads'].items()):
            aid = f'agent:action:{action.name}'
            self.code(aid, action.view, label=action.name, summary=action.description[:200], kind_detail='read')
            page_id = f'web:page:{route_label(action.route)}'
            if self.g.has(page_id):
                self.g.edge(aid, page_id, 'calls', via='registry')

    def components(self):
        from console import components as C
        from console import parity
        coverage, pages = parity.chat_coverage(self.user, self.event)
        for name, comp in sorted(C.registry().items()):
            cid = f'web:component:{name}'
            self.code(cid, comp.data, label=name, summary=comp.title, template=comp.template)
            for tool, _label in comp.actions:
                if self.g.has(f'agent:action:{tool}'):
                    self.g.edge(cid, f'agent:action:{tool}', 'calls', via='registry')
            ids = {'event_id': self.event.pk} if 'event_id' in comp.all_ids else {}
            for key in comp.ids:
                if key in self.samples:
                    ids[key] = self.samples[key]
            if all(k in ids for k in comp.ids):
                with self.traced(cid) as found:
                    try:
                        C.instances(self.user, name, [ids], limit=2)
                    except Exception as exc:  # Not logged: a component that needs other ids is a coverage gap
                        found.errors.append(type(exc).__name__)
        for tool, where_ in coverage.items():
            for w in where_:
                comp = w.split(' (')[0]
                if self.g.has(f'web:component:{comp}') and self.g.has(f'agent:action:{tool}'):
                    self.g.edge(f'web:component:{comp}', f'agent:action:{tool}', 'calls', via='trace')
        for page_id, comps in self.page_components.items():
            for comp in comps:
                if self.g.has(f'web:component:{comp}'):
                    self.g.edge(page_id, f'web:component:{comp}', 'renders', via='trace')

    # --- API -----------------------------------------------------------------------------------------------------

    def api(self, contract):
        from django.test import Client
        from django.urls import get_resolver

        from agent.registry import walk
        endpoints = {}
        for route, name, pattern in walk(get_resolver().url_patterns):
            if not route.startswith('api/'):
                continue
            cls = getattr(pattern.callback, 'view_class', None)
            methods = [m.upper() for m in ('get', 'post', 'put', 'patch', 'delete') if cls and hasattr(cls, m)] or ['GET']
            for method in methods:
                eid = f'api:endpoint:{method} {route_label(route)}'
                endpoints[(method, route)] = eid
                self.code(eid, pattern.callback, label=f'{method} {route_label(route)}', url_name=name)
        for key, fields in contract_fields(contract).items():
            eid = endpoint_for_response(key)
            if not self.g.has(eid):
                self.g.node(eid, label=eid.split(':', 2)[2])
            prefix = response_prefix(key)
            for path, kind in fields:
                fid = f'api:field:{prefix}{path}'
                self.g.node(fid, label=f'{prefix}{path}', type=kind, endpoint=eid, repo='web', path='API_V2.md')
                parent = path.rsplit('.', 1)[0] if '.' in path else ''
                parent = parent[:-2] if parent.endswith('[]') else parent
                if parent and self.g.has(f'api:field:{prefix}{parent}'):
                    self.g.edge(f'api:field:{prefix}{parent}', fid, 'contains')
                else:
                    self.g.edge(eid, fid, 'contains')
        for push in contract.get('push', {}):
            pid = f'api:push:{push}'
            self.g.node(pid, label=push, repo='web', path='API_V2.md')
            self.g.edge(pid, 'ext:apns' if push.startswith('apns') else 'ext:fcm', 'pushes_to')
        # Every endpoint called like an app does (the contract test's bodies), with a fake device.
        client = Client()
        auth = {'HTTP_AUTHORIZATION': f'Bearer {settings.API_KEY}', 'HTTP_X_DEVICE_ID': 'graph-device'}
        e = self.event
        device = {'device_id': 'graph-device', 'platform': 'ios', 'push_token': 'graph-token', 'app_version': '2.0.1',
                  'subscribed': True}
        calls = [
            ('GET', 'api/v2/events/nearby/', f'/api/v2/events/nearby/?lat={e.latitude or 32.75}&lng={e.longitude or -97.33}', None),
            ('GET', 'api/v2/events/lookup/', f'/api/v2/events/lookup/?q={e.event_code}', None),
            ('POST', 'api/v2/events/<int:event_id>/join/', f'/api/v2/events/{e.pk}/join/', device),
            ('GET', 'api/v2/events/<int:event_id>/bundle/', f'/api/v2/events/{e.pk}/bundle/', None),
            ('GET', 'api/v2/events/<int:event_id>/changes/', f'/api/v2/events/{e.pk}/changes/?since=0', None),
            ('POST', 'api/v2/devices/', '/api/v2/devices/', device),
            ('POST', 'api/v2/events/<int:event_id>/usage/', f'/api/v2/events/{e.pk}/usage/',
             {'platform': 'ios', 'events': [{'name': 'tab_view', 'detail': 'map', 'count': 2}]}),
            ('POST', 'api/v2/events/<int:event_id>/leave/', f'/api/v2/events/{e.pk}/leave/', {'device_id': 'graph-device'}),
            ('GET', 'api/app-status/', '/api/app-status/?platform=ios&version=2.0.1&api=2', None),
            ('POST', 'api/v2/diagnostics/logs/', '/api/v2/diagnostics/logs/',
             {'session': 'D-GRAPH', 'platform': 'ios', 'reason': 'debug_mode', 'entries': [{
                 'v': 1, 'ts': dt.datetime.now(dt.UTC).isoformat(), 'level': 'info', 'cat': 'net',
                 'event': 'net.request.finished', 'msg': 'ok'}]}),
            ('POST', 'api/v2/diagnostics/reports/', '/api/v2/diagnostics/reports/',
             {'platform': 'android', 'reports': [{'kind': 'crash', 'stack': 'x'}]}),
        ]
        traced = set()
        for method, route, url, body in calls:
            eid = endpoints.get((method, route)) or f'api:endpoint:{method} {route_label(route)}'
            self.g.node(eid)
            traced.add(eid)
            with self.traced(eid, rollback=route.endswith(('leave/', 'usage/', 'logs/', 'reports/'))) as found:
                if method == 'GET':
                    response = client.get(url, secure=True, HTTP_X_ATTND_SECTIONS='2', **auth)
                else:
                    response = client.post(url, json.dumps(body), content_type='application/json', secure=True, **auth)
            if response.status_code >= 400:
                found.errors.append(f'HTTP {response.status_code}')
                self.skipped.append({'node': eid, 'reason': f'HTTP {response.status_code}'})
        for eid in endpoints.values():
            if eid not in traced:
                self.skipped.append({'node': eid, 'reason': 'not called (needs a CI key or an upload body)'})

    def bundle_provenance(self):
        """api:field (bundle) → db:column: change one column of the event's rows at a time, rebuild the bundle, and see
        which keys changed (lists that grow or shrink: the list is filtered by it; reordered: ordered by it)."""
        from django.apps import apps
        from django.core.cache import cache
        from django.core.serializers.json import DjangoJSONEncoder
        from django.db import models, transaction
        from django.test import RequestFactory

        from events import content
        from events import layout as screen_layout
        from events.models import Event
        request = RequestFactory().get(f'/api/v2/events/{self.event.pk}/bundle/', secure=True)

        def build():
            cache.clear()
            event = Event.objects.get(pk=self.event.pk)
            return json.loads(json.dumps(content.bundle(event, request, screen_layout.CATALOGUE_VERSION),
                                         cls=DjangoJSONEncoder))
        base = build()
        flat_base, lists_base = _flatten(base)
        targets = [(Event, {'pk': self.event.pk})]
        for model in apps.get_models():
            if model is Event or not where(model)[0]:
                continue
            for f in model._meta.concrete_fields:
                if isinstance(f, models.ForeignKey) and f.related_model is Event:
                    targets.append((model, {f.name: self.event.pk}))
                    break
        found = {}
        untraced = []
        for model, lookup in targets:
            rows = list(model.objects.filter(**lookup))
            if not rows:
                continue
            for f in model._meta.concrete_fields:
                if f.primary_key or f.is_relation:
                    continue
                changed_any = False
                try:
                    with transaction.atomic():
                        for row in rows:
                            new = _changed_value(f, getattr(row, f.attname))
                            if new is _SKIP:
                                continue
                            model.objects.filter(pk=row.pk).update(**{f.attname: new})
                            changed_any = True
                        after = build() if changed_any else base
                        transaction.set_rollback(True)
                except Exception as exc:  # Not logged: a value the model refuses; listed as not traced
                    untraced.append(f'{model._meta.db_table}.{f.column}: {type(exc).__name__}')
                    continue
                if not changed_any:
                    continue
                for path, how in _diff(base, flat_base, lists_base, after):
                    found.setdefault((path, how), set()).add((model._meta.db_table, f.column))
        edges = 0
        for (path, how), cols in found.items():
            fid = f'api:field:{path}'
            if not self.g.has(fid):
                self.g.node(fid, label=path, repo='web', path='API_V2.md', note='not in the contract sample')
            for table, col in sorted(cols):
                self.g.edge(fid, self.column(table, col), 'maps_to', via='bundle-trace', detail=how)
                edges += 1
        return {'edges': edges, 'untraced_columns': untraced}

    # --- scheduler and jobs ----------------------------------------------------------------------------------------

    def scheduler(self):
        """Run the scheduler once (outside calls refused), each `step(name, …)` of run_scheduled_tasks as its own node;
        what runs between steps is `sched:step:other`."""
        import io
        from unittest import mock

        from django.core.management import call_command
        from django.db import transaction

        from diagnostics import log as dlog
        real = dlog.task_run
        recorder = self.r

        @contextmanager
        def task_run(name, *args, **kwargs):
            node = 'sched:step:' + name.split(':', 1)[-1] if name.startswith('scheduler:') else None
            if node is None:
                with real(name, *args, **kwargs) as task:
                    yield task
                return
            self.g.node(node, label=name.split(':', 1)[-1], repo='web',
                        path='events/management/commands/run_scheduled_tasks.py')
            self.g.edge('job:scheduler', node, 'triggers', via='trace')
            with recorder.on(node):
                with real(name, *args, **kwargs) as task:
                    yield task
                rec.run_pending(recorder, node)
        self.code('job:scheduler', path='events/management/commands/run_scheduled_tasks.py', line=1,
                  label='Heroku Scheduler: run_scheduled_tasks (every 10 min)')
        with mock.patch.object(dlog, 'task_run', task_run), \
                mock.patch('events.management.commands.run_scheduled_tasks.wait_for_database',
                           return_value=(True, 1, 0)), \
                mock.patch('time.sleep', lambda s: None):
            try:
                with transaction.atomic():
                    with recorder.on('sched:step:other'):
                        call_command('run_scheduled_tasks', stdout=io.StringIO())
                    transaction.set_rollback(True)
            except Exception as exc:  # Not logged: recorded in the graph's coverage
                self.skipped.append({'node': 'job:scheduler', 'reason': f'{type(exc).__name__}: {str(exc)[:120]}'})
        self.g.node('sched:step:other', label='other housekeeping', repo='web',
                    path='events/management/commands/run_scheduled_tasks.py')
        self.g.edge('job:scheduler', 'sched:step:other', 'triggers')
        for name, f in list(recorder.found.items()):
            if name.startswith(('sched:step:', 'job:')):
                self.g.node(name)
                self.apply(name, f)
                del recorder.found[name]

    def tasks(self):
        """The django.tasks of events/tasks.py, run inline on a sample row."""
        from events import push, tasks
        self.code('job:content_push', push.notify_content_updated, label='content push (content_updated)')
        with self.traced('job:content_push'):
            push.notify_content_updated(self.event)
        for key in [n for n in self.g.nodes if n.startswith('api:push:') and n.endswith(':content_updated')]:
            self.g.edge('job:content_push', key, 'pushes_to')
        loc = self.samples.get('location_id')
        for name, call in (('find_place_image', lambda: tasks.find_place_image.func(loc)),
                           ('refresh_plan_suggestions', lambda: tasks.refresh_plan_suggestions.func(self.event.pk))):
            jid = f'job:{name}'
            self.code(jid, getattr(tasks, name).func, label=name)
            with self.traced(jid) as found:
                try:
                    call()
                except Exception as exc:  # Not logged: a task that needs its outside service is still traced
                    found.errors.append(type(exc).__name__)

    def run(self, contract):
        self.models()
        self.externals()
        self.docs.add_nodes(self.g)
        steps = [('pages', self.pages), ('writes', self.writes), ('reads', self.reads),
                 ('components', self.components), ('api', lambda: self.api(contract)),
                 ('bundle', self.bundle_provenance), ('tasks', self.tasks), ('scheduler', self.scheduler)]
        stats = {}
        for name, fn in steps:
            started = dt.datetime.now()
            result = fn()
            stats[name] = {'seconds': round((dt.datetime.now() - started).total_seconds(), 1)}
            if isinstance(result, dict):
                stats[name].update(result)
            self.out(f'  server: {name} done in {stats[name]["seconds"]} s')
        return stats


_SKIP = object()


def _sample_value(f, event):
    """A valid-looking value for a required form field the page left empty (an add form)."""
    from django import forms
    if isinstance(f, (forms.FileField, forms.BooleanField)):
        return None
    if isinstance(f, forms.ModelMultipleChoiceField):
        first = f.queryset.values_list('pk', flat=True).first() if f.queryset is not None else None
        return str(first) if first is not None else None
    if isinstance(f, forms.ModelChoiceField):
        first = f.queryset.values_list('pk', flat=True).first() if f.queryset is not None else None
        return str(first) if first is not None else None
    if isinstance(f, forms.ChoiceField):
        values = [str(v) for v, _ in f.choices if str(v) != '']
        return values[0] if values else None
    if isinstance(f, forms.DateTimeField):
        start = event.start_time or dt.datetime(2026, 11, 14, 20, tzinfo=dt.UTC)
        return (start + dt.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    if isinstance(f, forms.DateField):
        return (event.start_time or dt.datetime(2026, 11, 14)).strftime('%Y-%m-%d')
    if isinstance(f, (forms.IntegerField, forms.DecimalField, forms.FloatField)):
        return '1'
    if isinstance(f, forms.EmailField):
        return 'graph-sample@example.com'
    if isinstance(f, forms.URLField):
        return 'https://example.com/graph'
    return 'Graph sample'


def _changed_value(f, value):
    """A different valid value for one field (strings get a suffix, numbers +1, booleans flip, dates +1 day,
    JSON leaves change); _SKIP when there is nothing sensible to change."""
    from django.db import models
    if isinstance(f, models.BooleanField):
        return (not value) if value is not None else True
    if f.choices:
        values = [c for c, _ in f.flatchoices if c != value and c not in ('', None)]
        return values[0] if values else _SKIP
    if isinstance(f, (models.CharField, models.TextField)):
        text = value or ''
        limit = f.max_length or 10_000
        return (text[:max(0, limit - 3)] + 'zq9') if limit >= 3 else _SKIP
    if isinstance(f, (models.FloatField, models.DecimalField)):
        return (value or 0) + (0.25 if not isinstance(f, models.DecimalField) else 1)
    if isinstance(f, models.IntegerField):
        return (value or 0) + 1
    if isinstance(f, models.DateTimeField):
        return (value or dt.datetime(2026, 11, 14, 20, tzinfo=dt.UTC)) + dt.timedelta(days=1, minutes=7)
    if isinstance(f, models.DateField):
        return (value or dt.date(2026, 11, 14)) + dt.timedelta(days=1)
    if isinstance(f, models.JSONField):
        if not value:
            return _SKIP
        changed = _json_changed(copy.deepcopy(value))
        return changed if changed != value else _SKIP
    return _SKIP


def _json_changed(value):
    if isinstance(value, dict):
        return {k: _json_changed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_changed(v) for v in value]
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, str):
        return value + 'zq9'
    return value


def _flatten(value, path='', leaves=None, lists=None):
    leaves = {} if leaves is None else leaves
    lists = {} if lists is None else lists
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(v, f'{path}.{k}' if path else k, leaves, lists)
        if not value:
            leaves[path] = {}
    elif isinstance(value, list):
        lists[path] = value
        for i, v in enumerate(value):
            _flatten(v, f'{path}[{i}]', leaves, lists)
    else:
        leaves[path] = value
    return leaves, lists


INDEX = re.compile(r'\[\d+\]')


def _norm(path):
    return INDEX.sub('[]', path)


def _diff(base, flat_base, lists_base, after):
    """[(normalized key path, how)] that differ between two bundles: 'value', 'filters' (a list's length changed),
    'orders' (the same items in another order)."""
    flat_after, lists_after = _flatten(after)
    out = set()
    covered = []
    for path in sorted(set(lists_base) | set(lists_after), key=len):
        if any(path.startswith(c + '[') for c in covered):
            continue
        a, b = lists_base.get(path), lists_after.get(path)
        if a is None or b is None:
            continue
        if len(a) != len(b):
            out.add((_norm(path), 'filters'))
            covered.append(path)
        elif a != b and sorted(json.dumps(x, sort_keys=True) for x in a) == \
                sorted(json.dumps(x, sort_keys=True) for x in b):
            out.add((_norm(path), 'orders'))
            covered.append(path)
    for path in set(flat_base) | set(flat_after):
        if any(path.startswith(c + '[') for c in covered):
            continue
        if flat_base.get(path, _SKIP) != flat_after.get(path, _SKIP):
            out.add((_norm(path), 'value'))
    return sorted(out)
