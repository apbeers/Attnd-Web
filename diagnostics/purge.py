"""Retention and the size cap for diagnostics (docs/shared/logging.md §5–6). Run by `run_scheduled_tasks` every 10 minutes,
and by hand with `manage.py logs purge [--dry-run]` (or the older `purge_diagnostics`).

1. **Retention** (bounded: at most `DIAGNOSTICS_PURGE_BATCH` (5,000) rows per table per kind per run, oldest first):
   - log records: error and fault 90 days, warning 30 days, below warning by their debug session's reason (dev 7 days,
     production debug mode and everything else 14 days; settings.DIAGNOSTICS_RETENTION_DAYS);
   - kept requests: errors 90 days, slow 30, sampled and debug-session ones 7; spans 30 days;
   - task runs: failed 90 days, the rest 14; job runs (background.JobRun, Platform → Jobs) 90 days; error groups 90
     days after they were last seen;
   - crash reports and endpoint timings 30 days; Ask Attnd answer reports (API-033) 180 days; all but the newest DIAGNOSTICS_MAX_SYMBOL_FILES mappings; debug
     sessions with nothing left.
2. **The cap** (settings.DIAGNOSTICS_MAX_BYTES, 300 MB, measured with pg_total_relation_size): while over it, the
   oldest rows of the lowest value go first until the estimate is under 80 %: debug / info lines → sampled requests
   and spans → warnings → slow requests → errors, failed tasks and reports (error groups survive with their counts).
   Then VACUUM FULL gives the space back (outside a transaction only), so the size check sees it.
Every step is idempotent and cheap when there is nothing to do.
"""
import logging
import math
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from diagnostics import storage
from diagnostics.models import (LEVEL_ERROR, LEVEL_WARNING, AnswerReport, DiagnosticReport, DiagnosticSession,
                                EndpointTiming, ErrorGroup, LogRecord, RequestLog, Span, SymbolFile, TaskRun)

logger = logging.getLogger('diagnostics.capture')  # not captured: the purge must not write log records about itself
REPORT_DAYS = 30
ANSWER_REPORT_DAYS = 180
TIMING_DAYS = 30
SPAN_DAYS = 30
GROUP_DAYS = 90
TARGET_FRACTION = 0.8
CAP_MAX_ROWS = 100_000  # per run, all tiers together
REQUEST_DAYS = {'error': 90, 'slow': 30, 'sampled': 7, 'diag': 7}
TASK_DAYS = {'failed': 90}
TASK_DEFAULT_DAYS = 14
JOB_RUN_DAYS = 90


def trim_symbol_files(dry_run=False):
    keep = settings.DIAGNOSTICS_MAX_SYMBOL_FILES
    old = list(SymbolFile.objects.order_by('-uploaded_at').values_list('pk', flat=True)[keep:])
    if old and not dry_run:
        SymbolFile.objects.filter(pk__in=old).delete()
    return len(old)


def _batch(qs, order, limit, dry_run):
    """Delete (or count) at most `limit` rows of `qs`, oldest first by `order`. Returns how many."""
    if dry_run:
        return min(qs.count(), limit)
    pks = list(qs.order_by(order).values_list('pk', flat=True)[:limit])
    if not pks:
        return 0
    qs.model.objects.filter(pk__in=pks).delete()
    return len(pks)


def _vacuum():
    """Give deleted space back to the OS (only outside a transaction; tests run inside one)."""
    if connection.in_atomic_block or not settings.DIAGNOSTICS_VACUUM_FULL:
        return False
    with connection.cursor() as cursor:
        for table in storage.TABLES:
            cursor.execute(f'VACUUM FULL {table}')
    return True


def _log_retention(now, batch, dry_run):
    days = settings.DIAGNOSTICS_RETENTION_DAYS
    level_days = getattr(settings, 'DIAGNOSTICS_LEVEL_DAYS', {'error': 90, 'warning': 30})
    deleted = _batch(LogRecord.objects.filter(level__gte=LEVEL_ERROR,
                                              received_at__lt=now - timedelta(days=level_days['error'])),
                     'received_at', batch, dry_run)
    deleted += _batch(LogRecord.objects.filter(level=LEVEL_WARNING,
                                               received_at__lt=now - timedelta(days=level_days['warning'])),
                      'received_at', batch, dry_run)
    low = Q(level__lt=LEVEL_WARNING)
    for reason, n in days.items():
        deleted += _batch(LogRecord.objects.filter(low, session__reason=reason, received_at__lt=now - timedelta(days=n)),
                          'received_at', batch, dry_run)
    default = max(days.values()) if days else 14
    deleted += _batch(LogRecord.objects.filter(low, received_at__lt=now - timedelta(days=default))
                      .exclude(session__reason__in=list(days)), 'received_at', batch, dry_run)
    return deleted


def purge(now=None, dry_run=False):
    now = now or timezone.now()
    batch = getattr(settings, 'DIAGNOSTICS_PURGE_BATCH', 5000)
    result = {'entries': 0, 'sessions': 0, 'requests': 0, 'spans': 0, 'tasks': 0, 'job_runs': 0, 'groups': 0,
              'reports': 0, 'answer_reports': 0, 'timings': 0, 'symbols': 0, 'capped_rows': 0, 'vacuumed': False}
    result['entries'] = _log_retention(now, batch, dry_run)
    for keep, days in REQUEST_DAYS.items():
        result['requests'] += _batch(RequestLog.objects.filter(keep=keep, ts__lt=now - timedelta(days=days)), 'ts',
                                     batch, dry_run)
    result['spans'] = _batch(Span.objects.filter(ts__lt=now - timedelta(days=SPAN_DAYS)), 'ts', batch, dry_run)
    result['tasks'] = _batch(TaskRun.objects.filter(outcome=TaskRun.FAILED, ts__lt=now - timedelta(days=90)), 'ts',
                             batch, dry_run)
    result['tasks'] += _batch(TaskRun.objects.exclude(outcome=TaskRun.FAILED).filter(
        ts__lt=now - timedelta(days=TASK_DEFAULT_DAYS)), 'ts', batch, dry_run)
    from background.models import JobRun
    result['job_runs'] = _batch(JobRun.objects.filter(started_at__lt=now - timedelta(days=JOB_RUN_DAYS)), 'started_at',
                                batch, dry_run)
    result['groups'] = _batch(ErrorGroup.objects.filter(last_seen__lt=now - timedelta(days=GROUP_DAYS)), 'last_seen',
                              batch, dry_run)
    result['reports'] = _batch(DiagnosticReport.objects.filter(received_at__lt=now - timedelta(days=REPORT_DAYS)),
                               'received_at', batch, dry_run)
    result['answer_reports'] = _batch(AnswerReport.objects.filter(
        received_at__lt=now - timedelta(days=ANSWER_REPORT_DAYS)), 'received_at', batch, dry_run)
    result['timings'] = _batch(EndpointTiming.objects.filter(hour__lt=now - timedelta(days=TIMING_DAYS)), 'hour',
                               batch, dry_run)
    result['symbols'] = trim_symbol_files(dry_run)
    result['sessions'] = _empty_sessions(now, dry_run)

    used = storage.used_bytes(fresh=True)
    cap = storage.cap_bytes()
    if used >= cap:
        result['capped_rows'] = _enforce_cap(used, cap, batch, dry_run)
        if not dry_run:
            result['sessions'] += _empty_sessions(now, dry_run, any_age=True)
            result['vacuumed'] = _vacuum()
            storage.forget()
    return result


def _empty_sessions(now, dry_run, any_age=False):
    days = settings.DIAGNOSTICS_RETENTION_DAYS
    shortest = now - timedelta(days=min(days.values()) if days else 7)
    qs = DiagnosticSession.objects.filter(entries__isnull=True)
    if not any_age:
        qs = qs.filter(last_entry_at__lt=shortest)
    count = 0
    for session in qs.only('pk', 'reason', 'last_entry_at')[:1000]:
        limit = now - timedelta(days=days.get(session.reason, max(days.values()) if days else 14))
        if any_age or session.last_entry_at < limit:
            if not dry_run:
                session.delete()
            count += 1
    return count


def tiers():
    """(name, queryset, order) from the lowest value to the highest (docs/shared/logging.md §5)."""
    return [
        ('debug_info', LogRecord.objects.filter(level__lt=LEVEL_WARNING), 'received_at'),
        ('sampled_requests', RequestLog.objects.filter(keep__in=(RequestLog.KEEP_SAMPLED, RequestLog.KEEP_DIAG)), 'ts'),
        ('spans', Span.objects.all(), 'ts'),
        ('ok_tasks', TaskRun.objects.exclude(outcome=TaskRun.FAILED), 'ts'),
        ('warnings', LogRecord.objects.filter(level=LEVEL_WARNING), 'received_at'),
        ('slow_requests', RequestLog.objects.filter(keep=RequestLog.KEEP_SLOW), 'ts'),
        ('errors', LogRecord.objects.filter(level__gte=LEVEL_ERROR), 'received_at'),
        ('error_requests', RequestLog.objects.all(), 'ts'),
        ('failed_tasks', TaskRun.objects.all(), 'ts'),
        ('reports', DiagnosticReport.objects.all(), 'received_at'),
    ]


def _enforce_cap(used, cap, batch, dry_run):
    """Delete the oldest rows of the lowest value until the estimate is under TARGET_FRACTION of the cap.

    Deleted rows keep their space until VACUUM, so the size can't be re-measured row by row: each row's share is
    estimated as the measured size over the number of rows."""
    rows = sum(qs.model.objects.count() for qs in {t[1].model: t[1] for t in tiers()}.values())
    per_row = used / rows if rows else used
    budget = min(CAP_MAX_ROWS, math.ceil((used - cap * TARGET_FRACTION) / per_row) if per_row else 0)
    deleted = 0
    for name, qs, order in tiers():
        while deleted < budget:
            n = _batch(qs, order, min(batch, budget - deleted), dry_run)
            deleted += n
            if n == 0 or dry_run:
                break
        if deleted >= budget:
            break
    logger.warning('Diagnostics over their cap (%d of %d bytes): deleted %d rows', used, cap, deleted)
    return deleted
