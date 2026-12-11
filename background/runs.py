"""Job runs: the one row per background job that Platform → Jobs reads (docs/web/background-work.md → Job runs).

`diagnostics.log.task_run` (the wrapper every job entry point already goes through: AI imports, Studio and Ask Attnd
runs, scheduler steps, queued tasks, prospect discovery) calls `start` before the job and `finish` after it, so no job
is reworked. While it runs, the job's accumulator sits in the log context (`jobs`, innermost last): the AI ledger adds
each call's cost and tokens (`note_ai`, from `credit.ledger.record`) and History adds the LogEntry ids it writes
(`note_changes`, from `console.history.record`). Two writes per job (an INSERT and an UPDATE); recording never breaks
a job: a failed write is logged (`task.job.record_failed`) and the job runs on without its row.

Push sends are not jobs here (owner, Dec 3, 2026: too noisy, already in the logs): names starting with `push` are
never recorded.
"""
import os
import sys
import time
from decimal import Decimal

from django.utils import timezone

EXCLUDED_PREFIXES = ('push',)
MAX_CHANGES = 200


def _peak_rss_kb():
    """The process's peak resident set size in KB (getrusage: KB on Linux, bytes on macOS); None where unknown."""
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (ImportError, OSError, ValueError):  # Not logged: no getrusage on this platform; memory stays empty
        return None
    return int(peak / 1024) if sys.platform == 'darwin' else int(peak)


def recorded(name):
    return bool(name) and not name.startswith(EXCLUDED_PREFIXES)


def start(name, key='', *, trigger='', event_id=None, user_id=None, ts=None):
    """Write the job's row (running) and return its accumulator for the log context, or None (not recorded, or the
    write failed: logged)."""
    if not recorded(name):
        return None
    try:
        from background.models import JobRun
        row = JobRun.objects.create(name=name[:80], key=(key or '')[:80], trigger=(trigger or '')[:24],
                                    started_at=ts or timezone.now(), event_id=event_id, user_id=user_id,
                                    dyno=os.getenv('DYNO', '')[:32])
    except Exception as exc:
        from diagnostics import log
        log.warning('task.job.record_failed', f'Could not record the start of {name}: {type(exc).__name__}',
                    where='start', name=name[:80], type=type(exc).__name__)
        return None
    return {'id': row.pk, 'name': name, 'rss': _peak_rss_kb(), 'cpu': time.thread_time(), 'cost': Decimal('0'),
            'calls': 0, 'in': 0, 'out': 0, 'changes': []}


def finish(job, *, outcome, ms, detail='', event_id=None, user_id=None, fingerprint=''):
    """Write how the job ended (one UPDATE). The real outcome wins over a `lost` the sweep may have written."""
    if not job:
        return
    try:
        from background.models import JobRun
        peak = _peak_rss_kb()
        status = outcome if outcome in (JobRun.OK, JobRun.FAILED, JobRun.SKIPPED) else JobRun.OK
        values = {'status': status, 'finished_at': timezone.now(), 'ms': max(0, int(ms)),
                  'cpu_ms': max(0, round((time.thread_time() - job['cpu']) * 1000)),
                  'peak_rss_kb': peak, 'rss_growth_kb': (max(0, peak - job['rss']) if peak is not None and
                                                         job['rss'] is not None else None),
                  'detail': (detail or '')[:300], 'ai_cost_usd': job['cost'], 'ai_calls': job['calls'],
                  'input_tokens': job['in'], 'output_tokens': job['out'], 'changes': job['changes'][:MAX_CHANGES],
                  'fingerprint': (fingerprint or '')[:40]}
        if event_id:
            values['event_id'] = event_id
        if user_id:
            values['user_id'] = user_id
        JobRun.objects.filter(pk=job['id']).update(**values)
        if status == JobRun.FAILED:
            failed_alert(job, values)
    except Exception as exc:
        from diagnostics import log
        log.warning('task.job.record_failed', f'Could not record the end of {job.get("name", "")}: '
                    f'{type(exc).__name__}', where='finish', name=str(job.get('name', ''))[:80], type=type(exc).__name__)


def failed_alert(job, values):
    """The staff alert (kind `job_failed`, attnd/staff_alerts.py): at most one email an hour per kind of job (its
    name), so a scheduler step failing every 10 minutes is one email; Platform → Jobs has every run."""
    from django.urls import reverse

    from attnd import staff_alerts
    name, run_id = str(job.get('name', ''))[:80], job['id']
    hour = timezone.now().strftime('%Y%m%d%H')
    ref = staff_alerts.reference('job_failed', run_id)
    seconds = round(values.get('ms', 0) / 1000)
    return staff_alerts.send(
        'job_failed', ref, f'Job failed: {name}',
        [f'The background job {name} failed after {seconds} s: {values.get("detail") or "no detail"}.',
         'Platform → Jobs shows its timeline, log lines, AI calls and error group; Retry is there when the job has '
         'one. Further failures of this kind this hour are not emailed.'],
        f"{reverse('platform:job', args=[run_id])}?ref={ref}", link_label='Open the job in Platform → Jobs',
        context=[('Job run', f'#{run_id}'), ('Event', values.get('event_id') or ''),
                 ('User', values.get('user_id') or ''), ('Error group', values.get('fingerprint') or ''),
                 ('Dyno', os.getenv('DYNO', ''))],
        after=[f'Duet: jobs with job_id {run_id}.'], key=f'job_failed:{name}:{hour}')


def _open_jobs():
    from diagnostics import context
    return context.current().get('jobs') or ()


def current_id():
    """The innermost job run of this context (the ledger's `AiSpend.job_run`), or None."""
    jobs = _open_jobs()
    return jobs[-1]['id'] if jobs else None


def note_ai(cost, input_tokens=0, output_tokens=0):
    """One AI call made inside the job(s) of this context (credit.ledger.record)."""
    for job in _open_jobs():
        job['cost'] += Decimal(str(cost or 0))
        job['calls'] += 1
        job['in'] += int(input_tokens or 0)
        job['out'] += int(output_tokens or 0)


def note_changes(entry_ids):
    """History LogEntry ids written inside the job(s) of this context (console.history.record)."""
    ids = list(entry_ids)
    for job in _open_jobs():
        room = MAX_CHANGES - len(job['changes'])
        if room > 0:
            job['changes'].extend(ids[:room])
