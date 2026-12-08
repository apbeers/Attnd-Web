"""Platform → Jobs (docs/web/platform-and-billing.md → Jobs): the background jobs that ran, read from
`background.JobRun` (background/runs.py writes one per job) and the rows it links to: the job's own row (IngestJob,
StudioRun, AgentRun, ProspectRun, QueuedTask, by its key), the AI ledger (`AiSpend.job_run`), History (LogEntry ids),
the unified logs (`LogRecord.task`, the TaskRun and its spans) and the error group (fingerprint).

Also the scheduler's `jobs` step (`watch`): runs whose worker is gone are closed as lost, a run past its kind's limit
logs `task.job.stuck` and a kind failing FAIL_STREAK times in a row logs `task.job.failing` (both error level: an
error group, so the alert email of docs/shared/logging.md §6), and a month whose AI spend is on course to pass the
platform alert logs `task.job.cost_forecast` once. Stop and Retry (always ask) delegate to each kind's own functions.
The MCP `jobs` tool (superusers) returns `tool(args)`.
"""
import calendar
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models import Count, Max, Q, Sum
from django.urls import reverse
from django.utils import timezone

from background.models import JobRun
from diagnostics import log

FAIL_STREAK = 3  # this many failed runs of one kind in a row (within FAIL_HOURS) is an alert
FAIL_HOURS = 24
LOST_AFTER = timedelta(hours=6)  # still "running" this long with no source to ask: its worker is gone
SCHEDULER_OVERDUE = timedelta(minutes=25)  # Heroku Scheduler runs every 10 minutes
PAGE_ROWS = 100
ENDED = (JobRun.FAILED, JobRun.LOST)


def stuck_after(name):
    """Minutes a run of this kind may take before it counts as stuck."""
    if name.startswith('scheduler:'):
        return 15  # the scheduler dyno is stopped by the next run, 10 minutes later
    if name == 'ingest':
        return 20  # scrape.jobs.recover_stale requeues after 15 minutes without a sign of life
    if name.startswith('studio:'):
        return settings.STUDIO_RUN_MAX_MINUTES + 5
    if name.startswith('agent:'):
        return settings.AGENT_RUN_MAX_MINUTES + 5
    if name.startswith('prospects:'):
        return 45
    if name == 'journey':
        return 90  # a customer journey run on dev (docs/system/journey.md): the workflow's own timeout
    return 30  # queued tasks: background.backend requeues RUNNING ones after 30 minutes


def kind_label(name):
    if name == 'ingest':
        return 'AI import / update'
    if name.startswith('studio:'):
        return 'Studio run'
    if name.startswith('agent:'):
        return 'Ask Attnd run' + (' (resumed)' if name == 'agent:resume' else '')
    if name.startswith('prospects:'):
        return 'Prospect discovery'
    if name == 'journey':
        return 'Customer journey (dev CI)'
    if name.startswith('scheduler:'):
        return 'Scheduler · ' + name.split(':', 1)[1].replace('_', ' ')
    if name.startswith('task:'):
        return 'Task · ' + name.split(':', 1)[1].replace('_', ' ')
    return name


def kinds():
    """The job names seen in the last 7 days (the page's kind filter)."""
    since = timezone.now() - timedelta(days=7)
    names = JobRun.objects.filter(started_at__gte=since).values_list('name', flat=True).distinct()
    return sorted(({'name': n, 'label': kind_label(n)} for n in names), key=lambda k: k['label'])


# ---------------------------------------------------------------------------
# The job's own row
# ---------------------------------------------------------------------------

def source(run):
    """(kind, object) for the row the job ran for, or (None, None)."""
    prefix, _, ident = (run.key or '').partition(':')
    try:
        if prefix == 'ingest':
            from scrape.models import IngestJob
            return 'ingest', IngestJob.objects.select_related('event', 'created_by').filter(pk=ident).first()
        if prefix == 'studio':
            from studio.models import StudioRun
            return 'studio', StudioRun.objects.select_related('site__event', 'created_by').filter(pk=int(ident)).first()
        if prefix == 'agent':
            from agent.models import AgentRun
            return 'agent', AgentRun.objects.select_related('user').filter(pk=int(ident)).first()
        if prefix == 'prospects':
            from prospects.models import ProspectRun
            return 'prospects', ProspectRun.objects.filter(pk=int(ident)).first()
        if prefix == 'task':
            from background.models import QueuedTask
            return 'task', QueuedTask.objects.filter(pk=ident).first()
    except (ValueError, TypeError, ValidationError):  # Not logged: a key whose id isn't of its kind's type has no row
        return None, None
    return None, None


def _active(kind, obj):
    """Whether the job's own row still says queued / running (None: nothing to ask)."""
    if obj is None:
        return None
    if kind == 'task':
        return obj.status in ('READY', 'RUNNING')
    if kind == 'agent':
        return obj.status in obj.ACTIVE
    return obj.status in ('queued', 'running')


def can_stop(run, kind, obj):
    """Running jobs whose kind supports cancellation: AI imports (scrape.jobs.stop) and Ask Attnd runs (loop.stop)."""
    return run.status == JobRun.RUNNING and kind in ('ingest', 'agent') and bool(_active(kind, obj))


def can_retry(run, kind, obj):
    """Failed (or lost) jobs that can be run again: AI imports (not attached files), Studio runs, prospect discovery
    and queued tasks. Scheduler steps run again on their own 10 minutes later."""
    if run.status not in ENDED or obj is None:
        return False
    if kind == 'ingest':
        from scrape.tasks import retryable
        return obj.status == 'failed' and retryable(obj)
    if kind == 'studio':
        return obj.status == 'failed'
    if kind == 'prospects':
        return obj.status == 'failed'
    if kind == 'task':
        return obj.status == 'FAILED'
    return False


def stop(run, user):
    """(ok, message)."""
    kind, obj = source(run)
    if not can_stop(run, kind, obj):
        return False, 'This job is not running, or it can’t be stopped.'
    if kind == 'ingest':
        from scrape import jobs
        jobs.stop(obj, user, f'Stopped by {user.get_username()} from Platform → Jobs.')
    else:
        from agent import loop
        loop.stop(obj)
    log.info('task.job.action', f'{run.name} stopped from Platform → Jobs', action='stop', name=run.name,
             key=run.key, ok=True)
    return True, 'Stopped. Its run is abandoned and saves nothing more.'


def retry(run, user):
    """(ok, message). The new job gets its own row when it starts."""
    kind, obj = source(run)
    if not can_retry(run, kind, obj):
        return False, 'This job can’t be run again from here.'
    if kind == 'ingest':
        from scrape.models import IngestJob
        if obj.trigger == IngestJob.TRIGGER_PROSPECT and obj.kind == IngestJob.KIND_CREATE:
            from prospects import testing  # the prospect follows the new job
            try:
                testing.restart(obj, user)
            except testing.CannotCreate as exc:  # Not logged: the reason is shown to the person
                return False, str(exc)
        else:
            from scrape import jobs
            jobs.restart(obj, user)
    elif kind == 'studio':
        from django.db import transaction

        from studio import agent, ai
        from studio.models import Site, StudioRun
        if ai.budget_left(obj.site.event) <= 0:
            return False, 'Today’s Studio AI budget for this event is used up.'
        with transaction.atomic():
            Site.objects.select_for_update().get(pk=obj.site_id)
            if obj.site.runs.filter(status__in=[StudioRun.QUEUED, StudioRun.RUNNING]).exists():
                return False, 'Studio is still working on a newer request for this site.'
            agent.retry(obj, obj.created_by or user)
    elif kind == 'prospects':
        from prospects import discover
        if discover.running_run():
            return False, 'A discovery run is already running.'
        discover.start_background(user)
    else:
        import uuid

        from background.models import QueuedTask
        QueuedTask.objects.create(id=uuid.uuid4().hex, task_path=obj.task_path, queue_name=obj.queue_name,
                                  priority=obj.priority, args=obj.args, kwargs=obj.kwargs)
    log.info('task.job.action', f'{run.name} started again from Platform → Jobs', action='retry', name=run.name,
             key=run.key, ok=True)
    return True, 'Started again: the new run shows at the top of the list.'


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------

def _names(runs):
    from django.contrib.auth import get_user_model

    from events.models import Event
    users = {u.pk: u for u in get_user_model().objects.filter(pk__in={r.user_id for r in runs if r.user_id})}
    events = {e.pk: e for e in Event.objects.filter(pk__in={r.event_id for r in runs if r.event_id})
              .select_related('user')}
    return users, events


def _duration(ms):
    if ms is None:
        return ''
    if ms < 1000:
        return f'{ms} ms'
    seconds = ms / 1000
    if seconds < 90:
        return f'{seconds:.1f} s'
    minutes = seconds / 60
    return f'{minutes:.1f} min' if minutes < 90 else f'{minutes / 60:.1f} h'


def _memory(kb):
    if kb is None:
        return ''
    return f'{kb / 1024:.0f} MB' if kb >= 1024 else f'{kb} KB'


def _who(run, users, events):
    """Who or what it ran for: the person, the event (and its owner, the organization), else the system."""
    user, event = users.get(run.user_id), events.get(run.event_id)
    out = {'user': user.email if user else '', 'user_id': run.user_id if user else None,
           'event': f'{event.name} ({event.event_code})' if event else '', 'event_id': run.event_id if event else None,
           'owner': event.user.email if event and event.user_id and (not user or event.user_id != user.pk) else ''}
    if not (out['user'] or out['event']):
        out['system'] = ('Scheduler' if run.name.startswith('scheduler:') else 'Prospects (staff)'
                         if run.name.startswith('prospects:') else 'Attnd')
    return out


def row(run, users, events, now=None):
    now = now or timezone.now()
    ms = run.ms if run.ms is not None else round((now - run.started_at).total_seconds() * 1000)
    return {'id': run.pk, 'name': run.name, 'kind': kind_label(run.name), 'key': run.key, 'status': run.status,
            'status_label': run.get_status_display(), 'started_at': run.started_at, 'finished_at': run.finished_at,
            'ms': ms, 'duration': _duration(ms), 'running': run.status == JobRun.RUNNING,
            'stuck': run.status == JobRun.RUNNING and ms > stuck_after(run.name) * 60_000,
            'memory': _memory(run.peak_rss_kb), 'memory_growth': _memory(run.rss_growth_kb) if run.rss_growth_kb else '',
            'cpu': _duration(run.cpu_ms), 'ai_cost': run.ai_cost_usd, 'ai_calls': run.ai_calls,
            'tokens': run.input_tokens + run.output_tokens, 'input_tokens': run.input_tokens,
            'output_tokens': run.output_tokens, 'changes': len(run.changes or []), 'detail': run.detail,
            'trigger': run.trigger, 'dyno': run.dyno, 'failed': run.status in ENDED,
            **_who(run, users, events)}


def filtered(params):
    qs = JobRun.objects.all()
    name = (params.get('kind') or '').strip()[:80]
    if name:
        qs = qs.filter(name=name) if ':' in name or name == 'ingest' else qs.filter(name__startswith=name)
    status = params.get('status') or ''
    if status == 'failed':
        qs = qs.filter(status__in=ENDED)
    elif status in dict(JobRun.STATUSES):
        qs = qs.filter(status=status)
    if params.get('event'):
        try:
            qs = qs.filter(event_id=int(params['event']))
        except (TypeError, ValueError):  # Not logged: a hand-typed event id that isn't a number matches nothing
            qs = qs.none()
    if not params.get('scheduler') and not name.startswith('scheduler'):
        qs = qs.exclude(name__startswith='scheduler:', status=JobRun.OK)  # 15 ok steps every 10 minutes hide the rest
    return qs


def recent(params, limit=PAGE_ROWS):
    now = timezone.now()
    runs = list(filtered(params).order_by('-started_at', '-id')[:limit])
    running = list(JobRun.objects.filter(status=JobRun.RUNNING).order_by('started_at')[:50])
    users, events = _names(runs + running)
    return {'running': [row(r, users, events, now) for r in running],
            'rows': [row(r, users, events, now) for r in runs]}


# ---------------------------------------------------------------------------
# Totals, scheduler health, cost, database connections
# ---------------------------------------------------------------------------

def totals(now=None):
    """Per kind over the last 24 hours and 7 days: runs, failed, failure rate, total duration, AI cost."""
    now = now or timezone.now()
    out = []
    for label, hours in (('24 h', 24), ('7 days', 24 * 7)):
        qs = JobRun.objects.filter(started_at__gte=now - timedelta(hours=hours))
        by_name = list(qs.values('name').annotate(
            runs=Count('id'), failed=Count('id', filter=Q(status__in=ENDED)),
            running=Count('id', filter=Q(status=JobRun.RUNNING)), ms=Sum('ms'), cost=Sum('ai_cost_usd'))
            .order_by('-runs'))
        rows = [{'name': r['name'], 'kind': kind_label(r['name']), 'runs': r['runs'], 'failed': r['failed'],
                 'running': r['running'], 'failure_rate': round(100 * r['failed'] / r['runs'], 1) if r['runs'] else 0,
                 'ms': r['ms'] or 0, 'duration': _duration(r['ms'] or 0), 'cost': r['cost'] or Decimal('0')}
                for r in by_name]
        runs = sum(r['runs'] for r in rows)
        failed = sum(r['failed'] for r in rows)
        ms = sum(r['ms'] for r in rows)
        out.append({'label': label, 'hours': hours, 'rows': rows, 'runs': runs, 'failed': failed,
                    'failure_rate': round(100 * failed / runs, 1) if runs else 0, 'ms': ms, 'duration': _duration(ms),
                    'cost': sum((r['cost'] for r in rows), Decimal('0'))})
    return out


def scheduler_health(now=None):
    """Each scheduler step seen in the last 7 days: its last run, status, duration, and whether it is overdue."""
    now = now or timezone.now()
    last = list(JobRun.objects.filter(name__startswith='scheduler:', started_at__gte=now - timedelta(days=7))
                .order_by('name', '-started_at').distinct('name'))
    steps = [{'name': r.name, 'step': r.name.split(':', 1)[1], 'id': r.pk, 'last': r.started_at, 'status': r.status,
              'status_label': r.get_status_display(), 'duration': _duration(r.ms),
              'overdue': now - r.started_at > SCHEDULER_OVERDUE, 'failed': r.status in ENDED} for r in last]
    latest = max((s['last'] for s in steps), default=None)
    return {'steps': sorted(steps, key=lambda s: s['last']), 'last_run': latest,
            'overdue': [s['step'] for s in steps if s['overdue']],
            'scheduler_overdue': latest is None or now - latest > SCHEDULER_OVERDUE}


def cost(now=None):
    """This month's AI spend (the whole ledger), the part made inside jobs, a straight-line projection to the end of
    the month and whether it passes the platform alert (credit.AiLimits.platform_alert_usd)."""
    from credit import ledger
    now = now or timezone.now()
    start = ledger.month_start(now)
    spent = ledger.platform_total(start)
    in_jobs = JobRun.objects.filter(started_at__gte=start).aggregate(t=Sum('ai_cost_usd'))['t'] or Decimal('0')
    days = calendar.monthrange(now.year, now.month)[1]
    elapsed = max((now - start).total_seconds() / 86400, 1 / 24)  # at least an hour, so the 1st isn't wild
    projected = (spent / Decimal(str(elapsed)) * days).quantize(Decimal('0.01')) if spent else Decimal('0.00')
    alert = Decimal(ledger.limits().platform_alert_usd or 0)
    by_kind = [{'kind': kind_label(r['name']), 'cost': r['t']} for r in
               JobRun.objects.filter(started_at__gte=start, ai_cost_usd__gt=0).values('name')
               .annotate(t=Sum('ai_cost_usd')).order_by('-t')[:8]]
    return {'spent': spent, 'in_jobs': in_jobs, 'projected': projected, 'alert': alert, 'days': days,
            'day': now.day, 'warning': bool(alert) and projected >= alert, 'passed': bool(alert) and spent >= alert,
            'percent': round(100 * spent / alert) if alert else None, 'by_kind': by_kind}


def db_connections():
    """Connections to this database now (pg_stat_activity) against the server's max_connections, by state; the
    per-process pool size from settings. None when the server won't say."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT coalesce(state, 'background'), count(*) FROM pg_stat_activity "
                           'WHERE datname = current_database() GROUP BY 1 ORDER BY 2 DESC')
            states = [{'state': s, 'count': n} for s, n in cursor.fetchall()]
            cursor.execute('SHOW max_connections')
            limit = int(cursor.fetchone()[0])
    except Exception as exc:
        log.caught(exc, 'task', where='jobs.db_connections', level='warning')
        return None
    total = sum(s['count'] for s in states)
    pool = (settings.DATABASES['default'].get('OPTIONS', {}).get('pool') or {})
    return {'total': total, 'limit': limit, 'states': states, 'percent': round(100 * total / limit) if limit else None,
            'pool_max': pool.get('max_size') if isinstance(pool, dict) else None,
            'warning': bool(limit) and total >= 0.8 * limit}


# ---------------------------------------------------------------------------
# One job
# ---------------------------------------------------------------------------

def _source_view(kind, obj):
    """What the job's own row says: a title, a link, its steps and what it made."""
    if obj is None:
        return {}
    out = {'kind': kind, 'status': getattr(obj, 'status', ''), 'steps': [], 'links': [], 'error': ''}
    if kind == 'ingest':
        from scrape.tasks import task_json
        card = task_json(obj)
        out.update(title=card['title'], summary=card['summary'], error=card['error'],
                   steps=[{'at': s.get('at') or s.get('beat') or '', 'text': s.get('text', ''),
                           'state': s.get('state', 'done')} for s in (obj.steps or [])])
        if card['url']:
            out['links'].append({'label': card.get('result_label') or 'Open the result', 'url': card['url']})
        result = obj.result or {}
        fetched = result.get('fetch') or {}
        if result.get('unread'):
            out['unread'] = result['unread']  # "Couldn't read <host>: <reason>; built from …": at the top
        if (result.get('dates_estimated') or {}).get('label'):
            out['dates_estimated'] = result['dates_estimated']['label']  # the prospect's guess, announced by no page
        if fetched or result.get('source') == 'prospect_details' or result.get('no_content'):
            # Every page the crawl asked for: URL, HTTP status, ms, bytes, used or why not (scrape.crawler).
            out['fetch'] = {'pages': fetched.get('pages') or [], 'summary': fetched.get('summary') or {},
                            'followed': fetched.get('followed') or '',
                            'fell_back_to_prospect': result.get('source') == 'prospect_details',
                            'alternate': fetched.get('alternate') or '',
                            'why': result.get('fallback_reason') or ''}
        if result.get('failure'):
            # A failed job's exception: type, message and where it was raised (scrape.jobs.failure_result).
            out['failure'] = result['failure']
        changeset = getattr(obj, 'changeset', None) if hasattr(obj, 'changeset') else None
        if changeset is not None and not (card['url'] or '').endswith(f'/changes/{changeset.pk}/'):
            out['links'].append({'label': f'Change set ({changeset.get_status_display()})',
                                 'url': reverse('console:changeset', args=[changeset.pk])})
    elif kind == 'studio':
        from studio.tasks import run_task
        card = run_task(obj)
        out.update(title=card['title'], summary=card['summary'], error=card['error'],
                   steps=[{'at': s.get('at', ''), 'text': s.get('done') or s.get('text', ''), 'state': 'done'}
                          for s in (obj.steps or [])])
        out['links'].append({'label': 'Open Studio', 'url': reverse('studio:editor', args=[obj.site.event_id])})
        if obj.result_version_id:
            out['summary'] = out['summary'] or f'Draft version {obj.result_version.number}'
    elif kind == 'agent':
        steps = list(obj.steps.order_by('seq')[:200])
        out.update(title=f'Ask Attnd: {(obj.goal or "")[:120]}', summary=(obj.summary or '')[:300],
                   error=obj.error or '',
                   steps=[{'at': s.created_at.isoformat(), 'text': (s.text or s.tool or s.kind)[:200],
                           'state': 'failed' if not s.ok else ('changed' if s.changed else 'done')} for s in steps])
    elif kind == 'prospects':
        out.update(title=f'Prospect discovery ({obj.get_trigger_display()})', error=obj.error or '',
                   summary=f'{obj.found} found, {obj.new} new, {obj.updated} updated, ${obj.cost_usd:.4f}',
                   steps=[{'at': '', 'text': line[:200], 'state': 'done'}
                          for line in (obj.log or '').splitlines()[-60:] if line.strip()])
        out['links'].append({'label': 'Prospects', 'url': reverse('prospects:list')})
    elif kind == 'task':
        out.update(title=obj.task_path, summary=str(obj.return_value)[:200] if obj.return_value is not None else '',
                   error=((obj.errors or [{}])[-1].get('traceback') or '')[-1500:] if obj.errors else '')
    return out


def _timeline(run, src, spans):
    items = [{'at': run.started_at.isoformat(), 'text': 'Started' + (f' ({run.trigger})' if run.trigger else ''),
              'state': 'done', 'source': 'job'}]
    items += [{**s, 'source': 'step'} for s in src.get('steps', [])]
    items += [{'at': s['ts'], 'text': f"{s['kind']} {s['op']} · {s['ms']} ms" +
               (f" · ${s['cost_usd']:.4f}" if s.get('cost_usd') else ''), 'state': 'done' if s['ok'] else 'failed',
               'source': 'call'} for s in spans]
    if run.finished_at:
        items.append({'at': run.finished_at.isoformat(), 'text': f'{run.get_status_display()}'
                      + (f': {run.detail}' if run.detail else ''), 'state': 'failed' if run.status in ENDED else 'done',
                      'source': 'job'})
    timed = sorted((i for i in items if i['at']), key=lambda i: i['at'])
    return timed + [i for i in items if not i['at']]


def _history(run, user):
    if not run.changes:
        return []
    from django.contrib.admin.models import LogEntry

    from console import history
    entries = (LogEntry.objects.filter(pk__in=run.changes).select_related('user', 'content_type', 'attnd',
                                                                          'attnd__undo').order_by('-action_time'))
    out = []
    for entry in entries[:100]:
        r = history.row(entry, user)
        rec = getattr(entry, 'attnd', None)
        r['event_id'] = rec.event_id if rec else None
        out.append(r)
    return out


def detail(run, user):
    """Everything about one job for its page (and the MCP tool)."""
    from diagnostics.models import ErrorGroup, LogRecord, Span, TaskRun
    from diagnostics.query import span_dict

    from credit.models import AiSpend
    now = timezone.now()
    users, events = _names([run])
    kind, obj = source(run)
    src = _source_view(kind, obj)
    task = TaskRun.objects.filter(name=run.name, ts=run.started_at).first()
    spans = [span_dict(s) for s in Span.objects.filter(task_run=task.pk).order_by('ts', 'id')[:200]] if task else []
    end = (run.finished_at or now) + timedelta(seconds=2)
    lines = list(LogRecord.objects.filter(task=run.key or run.name, ts__gte=run.started_at - timedelta(seconds=1),
                                          ts__lte=end).order_by('ts', 'id')[:300])
    group = ErrorGroup.objects.filter(fingerprint=run.fingerprint).first() if run.fingerprint else None
    if group is None and task is not None and task.group_id:
        group = task.group
    calls = list(AiSpend.objects.filter(job_run=run.pk).order_by('created_at')[:200])
    return {'run': run, 'row': row(run, users, events, now), 'source': src, 'source_kind': kind,
            'timeline': _timeline(run, src, spans), 'history': _history(run, user), 'lines': lines, 'group': group,
            'task_run': task, 'ai_calls': calls, 'can_stop': can_stop(run, kind, obj),
            'can_retry': can_retry(run, kind, obj), 'stuck_after': stuck_after(run.name),
            'logs_url': reverse('diagnostics:logs') + f'?task={run.key or run.name}&since='
            + (run.started_at - timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M')}


# ---------------------------------------------------------------------------
# The scheduler's `jobs` step: lost runs, stuck and failing alerts, the cost forecast
# ---------------------------------------------------------------------------

def watch(now=None):
    """Close lost runs, alert on stuck ones and failing kinds, warn about the month's AI forecast. Returns counts."""
    now = now or timezone.now()
    result = {'lost': 0, 'stuck': 0, 'failing': 0, 'forecast': False}
    for run in JobRun.objects.filter(status=JobRun.RUNNING).order_by('started_at')[:200]:
        age = now - run.started_at
        kind, obj = source(run)
        newer = bool(run.key) and JobRun.objects.filter(key=run.key, started_at__gt=run.started_at).exclude(
            status=JobRun.SKIPPED).exists()  # a skipped one (another runner found it claimed) says nothing
        active = _active(kind, obj)
        if newer or active is False or (active is None and age > LOST_AFTER):
            why = ('a newer run of it started' if newer else 'its own row has ended' if active is False
                   else f'no sign of it for {LOST_AFTER.total_seconds() / 3600:.0f} h')
            JobRun.objects.filter(pk=run.pk, status=JobRun.RUNNING).update(
                status=JobRun.LOST, finished_at=now, ms=round(age.total_seconds() * 1000),
                detail=f'Its worker stopped ({why}).'[:300])
            log.warning('task.job.lost', f'{run.name} lost: {why}', name=run.name, key=run.key, why=why)
            result['lost'] += 1
        elif age > timedelta(minutes=stuck_after(run.name)) and run.alerted_at is None:
            minutes = round(age.total_seconds() / 60)
            log.error('task.job.stuck', f'{kind_label(run.name)} has been running for {minutes} min',
                      error={'type': 'JobStuck', 'domain': run.name,
                             'message': f'running for more than {stuck_after(run.name)} min'},
                      name=run.name, key=run.key, minutes=minutes, threshold=stuck_after(run.name))
            JobRun.objects.filter(pk=run.pk).update(alerted_at=now)
            result['stuck'] += 1
    result['failing'] = _failing(now)
    result['forecast'] = _forecast(now)
    return {k: v for k, v in result.items() if v}


def _failing(now):
    alerts = 0
    since = now - timedelta(hours=FAIL_HOURS)
    names = JobRun.objects.filter(started_at__gte=since, status__in=ENDED).values('name').annotate(
        n=Count('id')).filter(n__gte=FAIL_STREAK).values_list('name', flat=True)
    for name in names:
        last = list(JobRun.objects.filter(name=name, started_at__gte=since).exclude(status=JobRun.RUNNING)
                    .exclude(status=JobRun.SKIPPED).order_by('-started_at')[:FAIL_STREAK])
        if len(last) < FAIL_STREAK or any(r.status not in ENDED for r in last) or any(r.alerted_at for r in last):
            continue
        log.error('task.job.failing', f'{kind_label(name)} failed {FAIL_STREAK} times in a row',
                  error={'type': 'JobFailing', 'domain': name, 'message': last[0].detail[:200]},
                  name=name, failures=FAIL_STREAK, hours=FAIL_HOURS)
        JobRun.objects.filter(pk=last[0].pk).update(alerted_at=now)
        alerts += 1
    return alerts


def _forecast(now):
    """Once a month, when the projection first passes the platform alert before the spend itself does."""
    c = cost(now)
    if not c['warning'] or c['passed']:
        return False
    from credit import ledger
    from credit.models import AiCreditNotice
    _, created = AiCreditNotice.objects.get_or_create(user=None, month=ledger.month_key(now), level='forecast')
    if created:
        log.warning('task.job.cost_forecast', f'AI spend is on course for ${c["projected"]:.2f} this month '
                    f'(alert at ${c["alert"]:.0f})', spent_usd=float(c['spent']), projected_usd=float(c['projected']),
                    alert_usd=float(c['alert']))
    return created


# ---------------------------------------------------------------------------
# The MCP `jobs` tool (superusers, read-only)
# ---------------------------------------------------------------------------

def _iso(dt):
    return dt.isoformat(timespec='seconds') if dt else None


def _row_json(r):
    return {'id': r['id'], 'kind': r['kind'], 'name': r['name'], 'key': r['key'], 'status': r['status'],
            'started_at': _iso(r['started_at']), 'ms': r['ms'], 'user': r['user'] or None, 'event': r['event'] or None,
            'event_id': r['event_id'], 'ai_cost_usd': float(r['ai_cost']), 'tokens': r['tokens'],
            'peak_memory': r['memory'] or None, 'changes': r['changes'], 'detail': r['detail'] or None,
            'stuck': r['stuck'] or None}


def tool(user, args):
    """`job_id` → one job (timeline, changes, AI calls, log lines, error group); else running + recent jobs (filters
    `kind`, `status`, `event`), the totals, scheduler health, this month's AI cost and the database connections."""
    if args.get('job_id') not in (None, ''):
        try:
            run = JobRun.objects.filter(pk=int(args['job_id'])).first()
        except (TypeError, ValueError):  # Not logged: answered as unknown
            run = None
        if run is None:
            return {'error': 'No such job.'}
        d = detail(run, user)
        return {**({'unread': d['source']['unread']} if d['source'].get('unread') else {}),
                **({'dates_estimated': d['source']['dates_estimated']} if d['source'].get('dates_estimated') else {}),
                'job': _row_json(d['row']), 'what': {k: d['source'].get(k) for k in ('title', 'summary', 'error')
                                                     if d['source'].get(k)},
                'timeline': d['timeline'][:100], 'changes': [{'title': h['title'], 'when': h['when'], 'who': h['who']}
                                                             for h in d['history']],
                'ai_calls': [{'at': _iso(c.created_at), 'model': c.model, 'input_tokens': c.input_tokens,
                              'output_tokens': c.output_tokens, 'cost_usd': float(c.cost_usd)} for c in d['ai_calls']],
                'log_lines': [{'ts': _iso(r.ts), 'event': r.name, 'msg': r.msg[:300]} for r in d['lines'][:100]],
                'error_group': ({'id': d['group'].pk, 'title': d['group'].title, 'count': d['group'].count,
                                 'status': d['group'].status} if d['group'] else None),
                **({'fetch': d['source']['fetch']} if d['source'].get('fetch') else {}),
                **({'failure': d['source']['failure']} if d['source'].get('failure') else {}),
                'can_stop': d['can_stop'], 'can_retry': d['can_retry'],
                'url': reverse('platform:job', args=[run.pk])}
    params = {k: str(args.get(k) or '') for k in ('kind', 'status', 'event')}
    params['scheduler'] = '1' if args.get('include_scheduler') else ''
    data = recent(params, limit=max(1, min(int(args.get('limit') or 30), 100)))
    c = cost()
    health = scheduler_health()
    return {'running': [_row_json(r) for r in data['running']], 'recent': [_row_json(r) for r in data['rows']],
            'totals': [{'window': t['label'], 'runs': t['runs'], 'failed': t['failed'],
                        'failure_rate_pct': t['failure_rate'], 'duration_ms': t['ms'], 'ai_cost_usd': float(t['cost']),
                        'by_kind': [{'kind': r['kind'], 'runs': r['runs'], 'failed': r['failed'],
                                     'ai_cost_usd': float(r['cost'])} for r in t['rows'][:20]]} for t in totals()],
            'scheduler': {'last_run': _iso(health['last_run']), 'overdue_steps': health['overdue'],
                          'failed_steps': [s['step'] for s in health['steps'] if s['failed']]},
            'ai_cost_month': {'spent_usd': float(c['spent']), 'in_jobs_usd': float(c['in_jobs']),
                              'projected_usd': float(c['projected']), 'alert_usd': float(c['alert']),
                              'warning': c['warning']},
            'db_connections': db_connections(), 'url': reverse('platform:jobs')}
