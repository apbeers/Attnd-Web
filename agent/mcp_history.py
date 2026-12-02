"""What Claude did in Attnd: MCP tool calls grouped into sessions (docs/web/mcp.md → Sessions and history).

Attnd sees only the calls and their results over MCP, never the conversation in the client, so this is "what Claude
did in Attnd", not a transcript. ``mcp_server.service.call`` records every call (reads included) with ``record``: a
light ``McpCall`` row in the connection's current ``McpSession`` (one select, one update or insert, one insert). The
chat's history (agent/views.py ``mcp_sessions`` / ``mcp_session``) and Platform → Connected apps read it back.
"""

import re
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from agent.models import AgentStep, McpCall, McpSession
from diagnostics import log

SESSION_GAP = timedelta(minutes=30)  # a call this long after the previous one starts a new session
RETENTION = timedelta(days=365)  # purged by run_scheduled_tasks (purge below)
MAX_EVENTS = 20

# Argument summaries: ids, names and query text only. Keys that look like credentials are dropped whole; other
# strings (descriptions, bodies, emails, notes) appear only as the name of the field that was sent.
SECRET_KEY_RE = re.compile(r'token|secret|passw|api_?key|auth|credential|cookie|session|signature|hash|otp',
                           re.IGNORECASE)
TEXT_KEYS = {'q', 'query', 'name', 'title', 'component', 'status', 'organizer', 'since', 'kind', 'level', 'tool',
             'city', 'decision', 'value', 'path', 'source_url', 'page'}
EMAIL_RE = re.compile(r'[^\s@]+@[^\s@]+')
TEXT_MAX = 60


def _is_id(key):
    return key in ('id', 'pk') or key.endswith(('_id', '_ids', '_pk'))


def summarize(args):
    """A short, safe line about a call's arguments: `location_id 12 · q “gallery” · fields: address, name`."""
    if not isinstance(args, dict):
        return ''
    parts, fields = [], []
    for key, value in list(args.items())[:30]:
        key = str(key)[:40]
        if SECRET_KEY_RE.search(key) or key == 'event_id':  # the event has its own column
            continue
        if _is_id(key):
            if isinstance(value, list):
                ids = [str(v) for v in value if isinstance(v, int) and not isinstance(v, bool)]
                if ids:
                    parts.append(f'{key} {", ".join(ids[:5])}{"…" if len(ids) > 5 else ""}')
            elif isinstance(value, int) and not isinstance(value, bool):
                parts.append(f'{key} {value}')
            continue
        if isinstance(value, bool) or (isinstance(value, (int, float)) and abs(value) < 10 ** 9):
            parts.append(f'{key} {str(value).lower() if isinstance(value, bool) else value}')
        elif key in TEXT_KEYS and isinstance(value, str) and value.strip():
            text = ' '.join(EMAIL_RE.sub('…@…', value).split())
            parts.append(f'{key} “{text[:TEXT_MAX]}{"…" if len(text) > TEXT_MAX else ""}”')
        else:
            fields.append(key)
    if fields:
        parts.append('fields: ' + ', '.join(fields[:8]) + ('…' if len(fields) > 8 else ''))
    return ' · '.join(parts)[:300]


def result_count(structured):
    """How many rows / cards a structured result holds, when it says (count, or the length of its first list)."""
    if isinstance(structured, list):
        return len(structured)
    if not isinstance(structured, dict):
        return None
    if isinstance(structured.get('count'), int):
        return structured['count']
    return next((len(v) for v in structured.values() if isinstance(v, list)), None)


def is_write(user, tool):
    """A registry write offered over MCP (the same split as the tool annotations, mcp_server/service.annotate)."""
    from agent import registry
    action = registry.registry()['writes'].get(tool)
    return action is not None and bool(action.mcp)


def record(user, grant, tool, args, out, started, run_id=None, event_id=None):
    """One MCP call into its session. Never fails the call: a problem here is logged and the result goes back."""
    try:
        with transaction.atomic():  # a savepoint: a failure here never spoils the caller's transaction
            return _record(user, grant, tool, args, out, started, run_id, event_id)
    except Exception as exc:
        log.caught(exc, 'server', where='agent.mcp_history.record', level='warning')
        return None


def _record(user, grant, tool, args, out, started, run_id, event_id):
    now = timezone.now()
    kind = McpCall.WRITE if is_write(user, tool) else McpCall.READ
    if out.get('step') is not None:
        outcome = McpCall.WAITING
    else:
        outcome = McpCall.ERROR if out.get('is_error') else McpCall.OK
    if event_id is None and isinstance(args, dict) and isinstance(args.get('event_id'), int):
        event_id = args['event_id']
    session = McpSession.objects.filter(grant_id=grant.pk).order_by('-last_at').first()
    if session is None or session.user_id != user.pk or session.last_at < started - SESSION_GAP:
        session = McpSession.objects.create(user=user, grant_id=grant.pk, client=grant.client_name[:120],
                                            started_at=started, last_at=now)
    events = list(session.event_ids or [])
    if event_id and event_id not in events and len(events) < MAX_EVENTS:
        events.append(event_id)
    McpSession.objects.filter(pk=session.pk).update(
        last_at=now, calls=F('calls') + 1, changes=F('changes') + int(kind == McpCall.WRITE),
        errors=F('errors') + int(outcome == McpCall.ERROR), event_ids=events)
    return McpCall.objects.create(
        session=session, tool=str(tool)[:64], kind=kind, summary=summarize(args), outcome=outcome,
        result_count=result_count(out.get('structured')), result_size=len(str(out.get('text') or '')),
        duration_ms=max(0, int((now - started).total_seconds() * 1000)), event_id=event_id, run_id=run_id,
        step_id=out.get('step'), created_at=started)


def settled(step_id, approved, path):
    """An always-ask call was answered: in the client's chat (`path` 'chat') or on the confirm page ('link')."""
    outcome = (McpCall.APPROVED_CHAT if path == 'chat' else McpCall.APPROVED_LINK) if approved else McpCall.DECLINED
    McpCall.objects.filter(step_id=step_id, outcome=McpCall.WAITING).update(outcome=outcome)


def purge(now=None):
    """Sessions whose last call is older than RETENTION go, with their calls (run_scheduled_tasks). A write's own
    Ask Attnd run stays like any chat run; everything goes when the account is deleted."""
    cutoff = (now or timezone.now()) - RETENTION
    return McpSession.objects.filter(last_at__lt=cutoff).delete()[0]


# ---------------------------------------------------------------------------
# Reading it back (the chat's history, Connected apps)
# ---------------------------------------------------------------------------

def has_history(user):
    """The chat shows its "Claude (MCP)" side: an active connection, or sessions from before."""
    from agent import hooks
    return McpSession.objects.filter(user=user).exists() or hooks.has_mcp_connection(user)


def _event_names(ids):
    from events.models import Event
    return dict(Event.objects.filter(pk__in=set(ids)).values_list('pk', 'name')) if ids else {}


def _waiting(sessions):
    from django.db.models import Count
    rows = (McpCall.objects.filter(session__in=sessions, outcome=McpCall.WAITING).values('session_id')
            .annotate(n=Count('pk')))
    return {r['session_id']: r['n'] for r in rows}


def duration_text(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return 'under a minute'
    minutes = seconds // 60
    if minutes < 60:
        return f'{minutes} min'
    return f'{minutes // 60} h {minutes % 60} min' if minutes % 60 else f'{minutes // 60} h'


def session_rows(sessions):
    """Sessions with their numbers, events (names) and waiting count, for a list (one query each for names and
    waiting)."""
    sessions = list(sessions)
    names = _event_names([e for s in sessions for e in (s.event_ids or [])])
    waiting = _waiting(sessions)
    out = []
    for s in sessions:
        out.append({'session': s, 'id': s.pk, 'client': s.client or 'MCP client', 'started_at': s.started_at,
                    'last_at': s.last_at, 'duration': duration_text((s.last_at - s.started_at).total_seconds()),
                    'calls': s.calls, 'changes': s.changes, 'reads': s.reads, 'errors': s.errors,
                    'waiting': waiting.get(s.pk, 0),
                    'events': [names[e] for e in (s.event_ids or []) if e in names]})
    return out


def session_json(row):
    return {'id': row['id'], 'client': row['client'], 'started_at': row['started_at'].isoformat(),
            'last_at': row['last_at'].isoformat(), 'duration': row['duration'], 'calls': row['calls'],
            'changes': row['changes'], 'reads': row['reads'], 'errors': row['errors'], 'waiting': row['waiting'],
            'events': row['events'][:5]}


def tool_title(tool):
    return tool.replace('_', ' ').capitalize()


APPROVAL = {AgentStep.CONFIRM_EXPIRED: 'expired', AgentStep.CONFIRM_CANCELLED: McpCall.DECLINED}


def call_rows(session, viewer):
    """A session's calls for display: each with its line, approval state and the Undo of its change (only the
    viewer's own changes can be undone: UndoEntry belongs to the person)."""
    from agent.views import step_label, undo_states
    calls = list(session.call_rows.order_by('created_at', 'pk'))
    names = _event_names([c.event_id for c in calls if c.event_id])
    run_ids = [c.run_id for c in calls if c.run_id and c.kind == McpCall.WRITE]
    steps = {}
    for step in (AgentStep.objects.filter(run_id__in=run_ids, kind__in=(AgentStep.KIND_TOOL, AgentStep.KIND_BUTTON))
                 .exclude(tool='').order_by('run_id', 'seq')):
        steps[step.run_id] = step  # the run's last tool step is the call's own
    states = undo_states(viewer, list(steps.values())) if session.user_id == viewer.pk else {}
    out = []
    for c in calls:
        step = steps.get(c.run_id)
        outcome = c.outcome
        if outcome == McpCall.WAITING and step is not None and step.confirm_state in APPROVAL:
            outcome = APPROVAL[step.confirm_state]
        failed = outcome == McpCall.ERROR or (step is not None and not step.ok)
        row = {'id': c.pk, 'at': c.created_at, 'tool': c.tool, 'title': tool_title(c.tool), 'kind': c.kind,
               'summary': c.summary, 'outcome': outcome, 'failed': failed,
               'outcome_label': OUTCOME_LABELS.get(outcome, outcome), 'count': c.result_count,
               'size': c.result_size, 'ms': c.duration_ms, 'event_id': c.event_id,
               'event': names.get(c.event_id, ''), 'text': '', 'undo': None, 'changed': False}
        if step is not None:
            row['text'] = step_label(step).rstrip(' ✓') if step.confirm_state != AgentStep.CONFIRM_PENDING \
                else (step.confirm_summary or '')[:160]
            row['changed'] = step.changed
            if step.undo_id and session.user_id == viewer.pk:
                row['undo'] = {'id': step.undo_id, 'state': states.get(step.undo_id, 'expired')}
        out.append(row)
    return out


OUTCOME_LABELS = {McpCall.OK: 'Done', McpCall.ERROR: 'Error', McpCall.WAITING: 'Waiting for approval',
                  McpCall.APPROVED_CHAT: 'Approved in the chat', McpCall.APPROVED_LINK: 'Approved with the link',
                  McpCall.DECLINED: 'Declined', 'expired': 'Expired (not approved)'}


def call_json(row):
    return {k: (v.isoformat() if k == 'at' else v) for k, v in row.items()}
