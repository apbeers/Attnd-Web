"""Ask Attnd chat history and MCP history are kept CHAT_HISTORY_DAYS (90) days after their last activity (owner,
Dec 2, 2026; docs/web/ask-attnd-chat.md → How long the history is kept). run_scheduled_tasks calls ``purge`` every run.

What goes, per item, once its newest activity is older than the cutoff:
- **an MCP session** (agent.McpSession, last call `last_at`) with its calls (McpCall);
- **an Ask Attnd conversation**: every run of the person's thread (AgentRun.thread) goes together, and only when none
  of them was active since the cutoff; a run without a thread (MCP writes, older runs) on its own. A run's activity is
  the newest of created / started / finished / undone / feedback and its steps. Its steps (with any confirmation still
  waiting), its change proposals and the files attached to it go with it; a run an MCP call that is still kept points
  at stays.
- files attached in the chat that never reached a run.

What stays: Ask Attnd's notes about how the person works (ConsolePreference.agent_notes) until they remove them, the
AI cost rows (AgentUsage, credit.AiSpend: their run link is SET_NULL), History revisions, Undo entries (their own
24 hours), support messages (run SET_NULL). Deletes go in batches of BATCH rows, at most MAX_BATCHES per table
per call, so a big first purge never holds locks long; the next scheduler run
(10 minutes later) continues.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from agent.models import AgentAttachment, AgentRun, AgentStep, McpCall, McpSession
from diagnostics import log

BATCH = 500  # rows per delete
MAX_BATCHES = 20  # per table per call; the next scheduler run continues


def cutoff(now=None):
    return (now or timezone.now()) - timedelta(days=settings.CHAT_HISTORY_DAYS)


def _recent(when):
    """A run active since `when` (resolved inside the queryset it filters)."""
    return (Q(created_at__gte=when) | Q(started_at__gte=when) | Q(finished_at__gte=when) | Q(undone_at__gte=when)
            | Q(feedback_at__gte=when)
            | Q(Exists(AgentStep.objects.filter(run=OuterRef('pk'), created_at__gte=when))))


def stale_runs(when):
    """Runs to delete: not active since `when`, nor another run of their thread, nor pointed at by a kept MCP call."""
    recent_thread = AgentRun.objects.filter(_recent(when), user=OuterRef('user'), thread=OuterRef('thread'))
    return (AgentRun.objects.filter(created_at__lt=when).exclude(_recent(when))
            .exclude(Q(Exists(recent_thread)) & ~Q(thread=''))
            .exclude(Exists(McpCall.objects.filter(run=OuterRef('pk')))))


def stale_sessions(when):
    return McpSession.objects.filter(last_at__lt=when)


def _batched(queryset, delete, batch, max_batches):
    """Deletes `queryset` by primary key, `batch` at a time. Returns (deleted counts by model label, more left)."""
    counts = {}
    for _ in range(max_batches):
        ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:batch])
        if not ids:
            return counts, False
        for label, n in delete(ids).items():
            counts[label] = counts.get(label, 0) + n
    return counts, queryset.exists()


def _delete_runs(ids):
    counts = {'agent.AgentAttachment': AgentAttachment.objects.filter(run_id__in=ids).delete()[0]}
    counts.update(AgentRun.objects.filter(pk__in=ids).delete()[1])
    return counts


def _delete_sessions(ids):
    return McpSession.objects.filter(pk__in=ids).delete()[1]


def counts(now=None):
    """What a purge would delete now, without deleting (the first production run, `manage.py shell`)."""
    when = cutoff(now)
    runs = stale_runs(when)
    sessions = stale_sessions(when)
    return {'runs': runs.count(), 'steps': AgentStep.objects.filter(run__in=runs).count(),
            'attachments': (AgentAttachment.objects.filter(run__in=runs).count()
                            + AgentAttachment.objects.filter(run__isnull=True, created_at__lt=when).count()),
            'sessions': sessions.count(), 'calls': McpCall.objects.filter(session__in=sessions).count()}


def purge(now=None, batch=None, max_batches=None):
    """Delete chat and MCP history past CHAT_HISTORY_DAYS. Returns the counts (logged once when anything went)."""
    batch = batch or BATCH
    max_batches = max_batches or MAX_BATCHES
    when = cutoff(now)
    # Sessions first: their calls let go of the runs they point at, which then go below when they are old too.
    sessions, more_sessions = _batched(stale_sessions(when), _delete_sessions, batch, max_batches)
    runs, more_runs = _batched(stale_runs(when), _delete_runs, batch, max_batches)
    loose, more_loose = _batched(AgentAttachment.objects.filter(run__isnull=True, created_at__lt=when),
                                 lambda ids: AgentAttachment.objects.filter(pk__in=ids).delete()[1],
                                 batch, max_batches)
    result = {'runs': runs.get('agent.AgentRun', 0), 'steps': runs.get('agent.AgentStep', 0),
              'attachments': runs.get('agent.AgentAttachment', 0) + loose.get('agent.AgentAttachment', 0),
              'sessions': sessions.get('agent.McpSession', 0), 'calls': sessions.get('agent.McpCall', 0)}
    more = more_sessions or more_runs or more_loose
    if any(result.values()):
        log.info('task.scheduler.history_purge',
                 f'Chat and MCP history older than {settings.CHAT_HISTORY_DAYS} days: {result["runs"]} runs '
                 f'({result["steps"]} steps), {result["attachments"]} files, {result["sessions"]} MCP sessions '
                 f'({result["calls"]} calls)' + ('; more next run' if more else ''),
                 days=settings.CHAT_HISTORY_DAYS, more=more, **result)
    return {k: v for k, v in result.items() if v}
