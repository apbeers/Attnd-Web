"""Staff components (everything on the Platform and in Diagnostics but billing and the books): Platform health, the
background jobs, connected apps, error groups, the log search, staff alerts, visitors and the Emails log. Each one
checks its own permission (Http404 otherwise) and declares it, so only the people holding it get the component, its
chat and MCP cards and their buttons (agent/card_actions.py). Billing is platform_admin/components.py, the books
console/components/catalog_books.py."""
from django.http import Http404
from django.urls import reverse

from console.components import component


@component('platform_health', 'Platform health', 'Superusers only: AI spend this month against the alert, events '
           'live now, sign-ups this week.',
           help='Failed AI jobs and push failures in the last day, Google API calls today.',
           ids=(),
           audience='superuser', permission='platform_admin.change_platformsettings', page=lambda ids: reverse('platform:home'))
def platform_health(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm('platform_admin.change_platformsettings')):
        raise Http404
    from platform_admin import data
    h = data.health()
    return {'name': 'Platform health', 'ai_month': f"{h['ai_month']:,.2f}", 'ai_alert': f"{h['ai_alert']:,.0f}",
            'ai_percent': h['ai_percent'], 'events_live': h['events_live'], 'signups_week': h['signups_week'],
            'failed_jobs': h['failed_jobs'], 'push_failures': h['push_failures'],
            'google': [{'api': k, 'counts': str(v)} for k, v in (h['google'] or {}).items()],
            'url': reverse('platform:home')}


# ---------------------------------------------------------------------------
# Jobs (superusers: background.view_jobrun): the overview, one job's row and its detail with Stop / Retry. Platform
# → Jobs and a job's page draw them; so do the chat and MCP cards (Stop and Retry always ask).
# ---------------------------------------------------------------------------

JOBS_VIEW, JOBS_CHANGE = 'background.view_jobrun', 'background.change_jobrun'


def _jobs_viewer(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(JOBS_VIEW)):
        raise Http404


def _job_json(r):
    """A jobs.row() as plain JSON (cards are stored): who it ran for, when, how long, its status and AI cost."""
    return {'id': r['id'], 'kind': r['kind'], 'status': r['status'], 'status_label': r['status_label'],
            'running': r['running'], 'stuck': r['stuck'], 'failed': r['failed'], 'detail': r['detail'][:300],
            'started': f"{r['started_at']:%b %-d, %H:%M:%S}", 'started_iso': r['started_at'].isoformat(),
            'duration': r['duration'], 'cpu': r['cpu'], 'memory': r['memory'], 'memory_growth': r['memory_growth'],
            'ai_calls': r['ai_calls'], 'ai_cost': f"{r['ai_cost']:.4f}", 'tokens': r['tokens'],
            'input_tokens': r['input_tokens'], 'output_tokens': r['output_tokens'], 'changes': r['changes'],
            'key': r['key'], 'trigger': r['trigger'], 'dyno': r['dyno'],
            'user': r['user'], 'user_id': r['user_id'], 'event': r['event'], 'event_id': r['event_id'],
            'owner': r['owner'], 'system': r.get('system', ''), 'url': reverse('platform:job', args=[r['id']])}


def _jobs(user):
    from platform_admin import jobs
    _jobs_viewer(user)
    data = jobs.recent({}, limit=20)
    seen, out = set(), []
    for r in data['running'] + data['rows']:
        if r['id'] not in seen:
            seen.add(r['id'])
            out.append({'job_id': r['id'], 'job_row': r})
    return out


@component('job_row', 'Background job', 'Superusers: one background job: kind, who it ran for, status, duration, AI '
           'cost.',
           help='With no ids: the running ones and the 20 most recent. Platform → Jobs filters them all.',
           ids=('job_id',), expand=_jobs, detail='job_detail', audience='superuser', permission=JOBS_VIEW,
           page=lambda ids: reverse('platform:job', args=[ids['job_id']]),
           chat_only='Platform → Jobs is a filterable table; the chat and MCP cards show rows.')
def job_row(user, job_id=None, job_row=None):
    from background.models import JobRun
    from platform_admin import jobs
    _jobs_viewer(user)
    if job_row is None:
        run = JobRun.objects.filter(pk=job_id).first()
        if run is None:
            raise Http404
        users, events = jobs._names([run])
        job_row = jobs.row(run, users, events)
    return {**_job_json(job_row), 'name': job_row['kind']}


@component('job_detail', 'Background job detail', 'Superusers: one background job: what it ran for, its result, '
           'AI cost, memory, with Stop / Retry.',
           help="Stop (a running AI import or Ask Attnd run) and Retry (a failed one, same inputs) always ask. The "
                "job's page adds its timeline, History with Undo, AI calls and log lines.",
           ids=('job_id',), audience='superuser', permission=JOBS_VIEW,
           actions=(('stop_job', 'Stop'), ('retry_job', 'Retry')),
           page=lambda ids: reverse('platform:job', args=[ids['job_id']]))
def job_detail(user, job_id=None, detail=None):
    from background.models import JobRun
    from platform_admin import jobs
    _jobs_viewer(user)
    if detail is None:
        run = JobRun.objects.filter(pk=job_id).first()
        if run is None:
            raise Http404
        detail = jobs.detail(run, user)
    r, src, group = detail['row'], detail['source'], detail['group']
    can_change = user.has_perm(JOBS_CHANGE)
    actions = []
    if can_change and detail['can_stop']:
        actions.append({'name': 'stop_job', 'style': 'danger',
                        'confirm_text': f"Stop this {r['kind']}? Its run is abandoned and saves nothing more."})
    if can_change and detail['can_retry']:
        actions.append({'name': 'retry_job', 'style': 'secondary',
                        'confirm_text': f"Run this {r['kind']} again with the same inputs? It may spend AI credit."})
    return {**_job_json(r), 'name': src.get('title') or r['kind'], 'summary': src.get('summary') or '',
            'error': (src.get('error') or '')[:1500], 'unread': src.get('unread') or '',
            'dates_estimated': src.get('dates_estimated') or '',
            'links': [{'label': link['label'], 'url': link['url']} for link in src.get('links') or []],
            'group': ({'id': group.pk, 'title': group.title[:120], 'count': group.count,
                       'status': group.get_status_display(), 'url': reverse('diagnostics:log_error', args=[group.pk])}
                      if group else None),
            'stuck_after': detail['stuck_after'], 'can_stop': detail['can_stop'], 'logs_url': detail['logs_url'],
            'actions': actions}


@component('jobs_overview', 'Background jobs', 'Superusers: jobs running now, failures and AI cost in 24 h, the '
           "scheduler's health and the month's AI forecast.",
           help='Warnings when the scheduler is overdue, the AI forecast passes the alert or the database runs out '
                'of connections. Platform → Jobs adds the filters, totals per kind and recent jobs.',
           ids=(), audience='superuser', permission=JOBS_VIEW, page=lambda ids: reverse('platform:jobs'))
def jobs_overview(user):
    from django.utils.timesince import timesince

    from platform_admin import jobs
    _jobs_viewer(user)
    t = jobs.totals()[0]
    health, cost, db = jobs.scheduler_health(), jobs.cost(), jobs.db_connections()
    running = jobs.recent({}, limit=1)['running']
    last = health['last_run']
    return {'name': 'Background jobs', 'running': [_job_json(r) for r in running],
            'runs_24h': t['runs'], 'failed_24h': t['failed'], 'failure_rate': t['failure_rate'],
            'cost_24h': f"{t['cost']:.2f}", 'work_24h': t['duration'] or '0 ms',
            'spent': f"{cost['spent']:.2f}", 'projected': f"{cost['projected']:.2f}",
            'alert': f"{cost['alert']:.0f}" if cost['alert'] else '', 'cost_warning': cost['warning'],
            'cost_passed': cost['passed'], 'scheduler_overdue': health['scheduler_overdue'],
            'last_run': last.isoformat() if last else '', 'last_run_ago': f'{timesince(last)} ago' if last else '',
            'overdue_steps': list(health['overdue']),
            'db_warning': bool(db and db.get('warning')), 'db_total': (db or {}).get('total'),
            'db_limit': (db or {}).get('limit'), 'url': reverse('platform:jobs')}


# ---------------------------------------------------------------------------
# Connected apps (staff: mcp_server.use_mcp): MCP connections with Revoke (always asks). Staff see their own,
# mcp_server.manage_mcp everyone's (platform_admin/views_mcp.py _visible).
# ---------------------------------------------------------------------------

def _grants(user):
    from platform_admin import hooks
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(hooks.MCP_PERMISSION)):
        raise Http404
    from platform_admin.views_mcp import _visible
    return _visible(user)


def _active_grants(user):
    return [{'grant_id': g.pk, 'grant': g} for g in _grants(user).filter(revoked_at__isnull=True)[:100]]


@component('connected_app_row', 'Connected app', "One MCP connection (Claude or another assistant): who it acts "
           'for, when it connected and was last used, with Revoke.',
           help='Revoke always asks; its tokens stop working at once. Staff see their own connections, MCP admins '
                "everyone's. With no ids: every active connection.",
           ids=('grant_id',), expand=_active_grants, audience='staff', permission='mcp_server.use_mcp',
           actions=(('revoke_connected_app', 'Revoke'),), page=lambda ids: reverse('platform:connected_apps'))
def connected_app_row(user, grant_id=None, grant=None):
    from django.utils.timesince import timesince
    grant = grant or _grants(user).select_related('user').filter(pk=grant_id).first()
    if grant is None:
        raise Http404
    name = grant.client_name or 'MCP client'
    active = grant.revoked_at is None
    return {'id': grant.pk, 'name': name, 'person': grant.user.email,
            'show_person': user.has_perm('mcp_server.manage_mcp'),
            'connected': f'{grant.created_at:%b %-d, %H:%M}', 'connected_iso': grant.created_at.isoformat(),
            'last_used': f'{timesince(grant.last_used_at)} ago' if grant.last_used_at else '',
            'returns_to': grant.redirect_host, 'active': active,
            'ended': f'{grant.revoked_at:%b %-d, %H:%M} · {grant.revoked_reason}' if not active else '',
            'actions': [{'name': 'revoke_connected_app', 'style': 'danger', 'fields': {'grant_id': grant.pk},
                         'confirm_text': f'Revoke {name}’s connection for {grant.user.email}? It has to connect '
                                         'again.'}] if active else []}


@component('connected_apps', 'Connected apps', 'Every MCP connection this person may see (Claude and other '
           'assistants), each with Revoke, and the recently ended ones.',
           help="Staff see their own, MCP admins everyone's. Revoke always asks.",
           ids=(), audience='staff', permission='mcp_server.use_mcp', parts=('connected_app_row',),
           page=lambda ids: reverse('platform:connected_apps'))
def connected_apps(user):
    from console.components import get
    rows = _grants(user).select_related('user', 'application')
    parts = [{**get('connected_app_row').data(user, grant=g), 'component': 'connected_app_row',
              'ids': {'grant_id': g.pk}} for g in rows.filter(revoked_at__isnull=True)[:100]]
    ended = [{'name': g.client_name or 'MCP client', 'person': g.user.email,
              'ended': f'{g.revoked_at:%b %-d, %H:%M}', 'reason': g.revoked_reason}
             for g in rows.filter(revoked_at__isnull=False).order_by('-revoked_at')[:20]]
    return {'name': 'Connected apps', 'parts': parts, 'ended': ended,
            'everyone': user.has_perm('mcp_server.manage_mcp'), 'url': reverse('platform:connected_apps')}


# ---------------------------------------------------------------------------
# Diagnostics error groups (staff: diagnostics.view_diagnosticsession): one group's status, counts and where, with
# Mark new / known / fixed (diagnostics.change_errorgroup; never asks: History takes it back). The error group page
# draws it above its occurrences; the chat and MCP cards show it with the same buttons.
# ---------------------------------------------------------------------------

LOGS_VIEW = 'diagnostics.view_diagnosticsession'


def _group(user, error_group_id):
    from diagnostics.models import ErrorGroup
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(LOGS_VIEW)):
        raise Http404
    group = ErrorGroup.objects.filter(pk=error_group_id).first()
    if group is None:
        raise Http404
    return group


def _open_groups(user):
    from diagnostics.models import ErrorGroup
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(LOGS_VIEW)):
        raise Http404
    return [{'error_group_id': g.pk, 'error_group': g}
            for g in ErrorGroup.objects.exclude(status=ErrorGroup.FIXED).order_by('-last_seen')[:20]]


@component('error_group', 'Error group', 'Staff: one error group (the same error, grouped): status, counts, where, '
           'first and last seen, with Mark new / known / fixed.',
           help='Fixed remembers the release, so the error reopens when it comes back on a newer one. The page adds '
                "the latest occurrences with the lines before each. With no ids: the 20 newest that aren't fixed.",
           ids=('error_group_id',), expand=_open_groups, audience='staff', permission=LOGS_VIEW,
           kwarg_map={'group_id': 'error_group_id'},
           actions=(('set_error_group_status', 'Mark'),),
           page=lambda ids: reverse('diagnostics:log_error', args=[ids['error_group_id']]))
def error_group(user, error_group_id=None, error_group=None):
    from django.utils.timesince import timesince

    from diagnostics.models import ErrorGroup
    g = error_group or _group(user, error_group_id)
    actions = [{'name': 'set_error_group_status', 'label': f'Mark {label.lower()}', 'fields': {'status': value},
                'style': 'primary' if value == ErrorGroup.FIXED else 'secondary'}
               for value, label in ErrorGroup.STATUSES
               if value != g.status and user.has_perm('diagnostics.change_errorgroup')]
    return {'id': g.pk, 'name': g.title or g.event, 'status': g.status,
            'status_label': g.get_status_display(), 'fixed_release': g.fixed_release, 'count': g.count,
            'hour_count': g.hour_count, 'source': g.source, 'env': g.env, 'event': g.event, 'where': g.where,
            'first_seen': f'{timesince(g.first_seen)} ago' if g.first_seen else '',
            'last_seen': f'{timesince(g.last_seen)} ago' if g.last_seen else '',
            'first_release': g.first_release, 'last_release': g.last_release, 'fingerprint': g.fingerprint[:16],
            'url': reverse('diagnostics:log_error', args=[g.pk]), 'actions': actions}


# ---------------------------------------------------------------------------
# Staff alerts, Visitors (platform admins: change_platformsettings) and the Emails log (staff: view_emaillog). Platform
# → Staff alerts draws the switchboard (save_staff_alerts never asks: History shows the change) and one alert by its
# reference; Platform → Visitors one day's sessions; Platform → Emails the status and the log. The chat and MCP cards
# draw the same, the switchboard with its working Save.
# ---------------------------------------------------------------------------

ALERTS_ADMIN = 'platform_admin.change_platformsettings'
EMAILS_VIEW = 'platform_admin.view_emaillog'


def _needs(user, permission):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(permission)):
        raise Http404


@component('staff_alerts', 'Staff alerts', 'Platform admins: every staff alert kind with its on / off switch, who '
           'gets it, when it last went out; Save.',
           help='Saving switches kinds on or off (never asks; History shows the change). STAFF_ALERTS_OFF on the server '
                'still overrides. Each kind goes to the people holding its permission, plus STAFF_ALERT_EMAILS.',
           ids=(), audience='superuser', permission=ALERTS_ADMIN, renders=('save_staff_alerts',),
           opens=('platform:staff_alerts',), page=lambda ids: reverse('platform:staff_alerts'))
def staff_alerts(user):
    from django.conf import settings

    from attnd import staff_alerts as S
    from platform_admin import alerts
    _needs(user, ALERTS_ADMIN)
    kinds = alerts.kind_rows()
    rows = [{'kind': k['kind'], 'label': k['label'], 'prefix': k['prefix'], 'permission': k['permission'],
             'permission_name': k['permission_name'], 'on': k['switched_on'], 'env_off': k['env_off'],
             'last': f"{k['last']:%b %-d}" if k['last'] else '',
             'log_url': f"{reverse('platform:staff_alerts')}?kind={k['kind']}"} for k in kinds]
    groups = [{'name': g, 'kinds': [r for r, k in zip(rows, kinds) if k['group'] == g]} for g in S.GROUPS]
    return {'name': 'Staff alerts', 'groups': [g for g in groups if g['kinds']],
            'on': sum(1 for r in rows if r['on'] and not r['env_off']), 'total': len(rows),
            'env_off': sorted(S.env_off()), 'extra': list(getattr(settings, 'STAFF_ALERT_EMAILS', [])),
            'save_url': reverse('platform:staff_alerts_save'), 'url': reverse('platform:staff_alerts')}


def _recent_alerts(user):
    from platform_admin.models import StaffAlert
    _needs(user, ALERTS_ADMIN)
    return [{'staff_alert_id': a.pk, 'alert': a} for a in StaffAlert.objects.order_by('-created_at')[:20]]


@component('staff_alert', 'Staff alert', 'Platform admins: one staff alert (ATTND-…): subject, when, who was emailed, '
           'its summary, context and record link.',
           help='With no ids: the 20 latest. Platform → Staff alerts shows one with ?ref=<reference>.',
           ids=('staff_alert_id',), expand=_recent_alerts, audience='superuser', permission=ALERTS_ADMIN,
           page=lambda ids: reverse('platform:staff_alerts'))
def staff_alert(user, staff_alert_id=None, alert=None):
    from attnd import staff_alerts as S
    from platform_admin.models import StaffAlert
    _needs(user, ALERTS_ADMIN)
    a = alert or StaffAlert.objects.filter(pk=staff_alert_id).first()
    if a is None:
        raise Http404
    kind = S.KINDS.get(a.kind)
    return {'id': a.pk, 'name': a.subject, 'ref': a.ref, 'kind': a.kind, 'kind_label': kind.label if kind else a.kind,
            'when': f'{a.created_at:%b %-d, %Y %H:%M}', 'when_iso': a.created_at.isoformat(), 'sent': a.sent,
            'summary': [str(p) for p in a.summary or []], 'context': [[str(k), str(v)] for k, v in a.context or []],
            'link': a.link, 'url': f"{reverse('platform:staff_alerts')}?ref={a.ref}"}


@component('visitors', 'Visitors', "Platform admins: one day's real visitor sessions: where, pages, referrer, "
           'coarse city, device.',
           help='attnd.app, Studio sites, the App Clip and the app. Today (the owner’s time zone) in the chat; the page steps through the days kept. Never IP addresses, '
                'bots or signed-in staff.',
           ids=(), audience='superuser', permission=ALERTS_ADMIN, page=lambda ids: reverse('platform:visitors'))
def visitors(user, day=None, ref=''):
    from collections import Counter
    from datetime import timedelta

    from django.conf import settings

    from attnd import staff_alerts as S
    from platform_admin.models import VisitSession
    _needs(user, ALERTS_ADMIN)
    day = day or S.today()
    found = S.parse(ref, 'visitor') if ref else None
    rows = list(VisitSession.objects.filter(day=day).order_by('-started_at')[:500])
    labels = dict(VisitSession.SITES)
    url = reverse('platform:visitors')
    later = day + timedelta(days=1)
    return {'name': 'Visitors', 'day': day.isoformat(), 'day_label': f'{day:%A, %b %-d, %Y}',
            'zone': S.time_zone().key, 'days': getattr(settings, 'VISIT_DAYS', 90),
            'prev_url': f'{url}?day={day - timedelta(days=1):%Y-%m-%d}', 'prev_label': f'{day - timedelta(days=1):%b %-d}',
            'next_url': f'{url}?day={later:%Y-%m-%d}' if day < S.today() else '', 'next_label': f'{later:%b %-d}',
            'count': len(rows), 'first': sum(1 for r in rows if r.first_visit), 'views': sum(r.views for r in rows),
            'by_site': [{'site': labels[s], 'count': n} for s, n in Counter(r.site for r in rows).most_common()],
            'rows': [{'id': r.pk, 'started': f'{r.started_at:%H:%M}', 'started_iso': r.started_at.isoformat(),
                      'site': labels[r.site], 'label': r.label, 'new': r.first_visit, 'views': r.views,
                      'pages': ' → '.join(r.pages or [])[:160], 'referrer': r.referrer, 'city': r.city,
                      'client': r.client, 'mark': bool(found and found['ids'][0] == r.pk)} for r in rows],
            'url': f'{url}?day={day:%Y-%m-%d}'}


@component('email_log', 'Emails log', 'Staff: whether email is sending, 24 hours by status, the emails sent (to, kind, '
           'subject, status; never the body).',
           help='With Mailgun\'s later events. The chat shows the 20 latest; Platform → Emails filters by kind, status and address.',
           ids=(), audience='staff', permission=EMAILS_VIEW, page=lambda ids: reverse('platform:emails'))
def email_log(user, rows=None):
    from django.conf import settings
    from django.db.models import Count
    from django.utils import timezone

    from console import mail
    from platform_admin.models import EmailLog
    _needs(user, EMAILS_VIEW)
    if rows is None:
        rows = EmailLog.objects.order_by('-created_at')[:20]
    since = timezone.now() - timezone.timedelta(hours=24)
    counts = dict(EmailLog.objects.filter(created_at__gte=since).values_list('status').annotate(n=Count('pk')))
    labels = dict(EmailLog.STATUSES)
    tones = {'sent': 'success', 'delivered': 'success', 'failed': 'danger', 'bounced': 'danger',
             'complained': 'danger', 'deferred': 'warning', 'waiting': 'warning'}
    return {'name': 'Emails', 'enabled': mail.email_enabled(), 'allow_list': bool(settings.EMAIL_ALLOWED_RECIPIENTS),
            'webhook_on': bool(settings.MAILGUN_WEBHOOK_SIGNING_KEY or settings.ACS_EVENTS_KEY),
            'retention_days': getattr(settings, 'EMAIL_LOG_DAYS', 90), 'total_24h': sum(counts.values()),
            'counts': [{'label': labels.get(s, s), 'count': n, 'status': s} for s, n in sorted(counts.items())],
            'rows': [{'id': r.pk, 'when': f'{r.created_at:%b %-d, %H:%M}', 'when_iso': r.created_at.isoformat(),
                      'to': r.to, 'kind': mail.KINDS.get(r.kind, (r.kind, ''))[0],
                      'optional': mail.KINDS.get(r.kind, ('', ''))[1] == 'optional', 'subject': r.subject,
                      'status': r.status, 'status_label': r.get_status_display(), 'tone': tones.get(r.status, ''),
                      'error': r.error,
                      'events': [{'event': e.get('event', ''), 'reason': e.get('reason', '')} for e in r.events or []]}
                     for r in rows],
            'url': reverse('platform:emails')}


# ---------------------------------------------------------------------------
# Diagnostics log search (staff: diagnostics.view_diagnosticsession): the matching lines. Logs → Search draws it under
# its filters (the page keeps the filter form, the pager and Copy for Claude); a chat or MCP card shows the latest
# warnings and errors of the last day (the search_logs read takes any filters).
# ---------------------------------------------------------------------------

LOG_KEYS = ('id', 'ts', 'when', 'tone', 'row_class', 'level', 'source', 'app', 'event', 'msg', 'fields_text',
            'error_text', 'req_id', 'session_id', 'diag', 'event_id', 'event_name', 'event_code', 'group_id', 'task')


@component('log_search', 'Log lines', 'Staff: log lines from every source (server, console, apps), newest first, '
           'with links to their request, session, event, group.',
           help='With no filters (the chat and MCP cards): warnings and errors of the last 24 hours, 30 lines. Logs → '
                'Search filters by event, level, source, name, request, session, account, text and time.',
           ids=(), audience='staff', permission=LOGS_VIEW, page=lambda ids: reverse('diagnostics:logs'))
def log_search(user, rows=None, count=None, problem=''):
    from diagnostics import query
    from diagnostics.views_logs import _label_events, _rows
    _needs(user, LOGS_VIEW)
    if rows is None:
        records = query.records_qs({'level': 'warning', 'since': '24h'}).order_by('-ts', '-id')[:30]
        rows = _label_events(_rows(query.record_dict(r) for r in records))
        count = len(rows)
    return {'name': 'Log lines', 'count': count if isinstance(count, int) else None, 'problem': problem,
            'rows': [{k: r[k] for k in LOG_KEYS if r.get(k) not in (None, '')} for r in rows],
            'url': reverse('diagnostics:logs') + '?level=warning&since=24h'}
