"""Error groups (docs/shared/logging.md §5–6): fingerprints, the error object of an exception, grouping and alerts.

- **Fingerprint**: source + error type + the top 3 frames of our own code (file and function, no line numbers);
  without a stack: source + event + error.domain + error.code. sha1, 40 hex.
- **Grouping** (`assign`, called by the writer for every record at error or above that isn't a crumb): the group is
  created or counted; a `fixed` group that occurs again on another (newer) release reopens as `new`.
- **Alerts**: a new group, a reopened one, or a spike (≥ 10× the group's hourly average and ≥ 20 in the hour) emails
  as a staff alert of kind `error` (attnd.staff_alerts: everyone with `diagnostics.receive_alerts`, ADMIN_EMAILS
  when nobody has it, plus STAFF_ALERT_EMAILS), at most one email per group per 6 hours.
- **Reference**: each alert names the occurrence that set it off as `ATTND-ERR-<ENV>-<group id>-<record id>`
  (`reference` / `parse_reference`), in the subject and the body, with a link to that occurrence on Platform → Logs
  (`?ref=`); `manage.py logs ref`, the MCP tool `get_error_group` (`ref`) and the Logs search read it back.
"""
import hashlib
import logging
import os
import re
import traceback
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from attnd import staff_alerts
from diagnostics import records

logger = logging.getLogger('diagnostics.capture')  # never captured (no recursion)
MAX_FRAMES = 40
ALERT_GAP = timedelta(hours=6)
SPIKE_MIN = 20
SPIKE_FACTOR = 10
_LINE_NO = re.compile(r'(:\d+(:\d+)?|\+0x[0-9a-fA-F]+|\+\d+|\bline \d+)')
_ADDRESS = re.compile(r'0x[0-9a-fA-F]+')


def _relative(path):
    base = str(settings.BASE_DIR)
    path = str(path or '')
    if path.startswith(base):
        return path[len(base):].lstrip(os.sep)
    marker = 'site-packages' + os.sep
    if marker in path:
        return path.split(marker, 1)[1]
    return os.path.basename(path)


def _own(path):
    path = str(path or '')
    return path.startswith(str(settings.BASE_DIR)) and 'site-packages' not in path and '.venv' not in path


def frames_of(exc):
    """The exception's traceback as frames, innermost first: {file, func, line, own}."""
    out = []
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        out.append({'file': _relative(frame.filename), 'func': frame.name, 'line': frame.lineno,
                    'own': _own(frame.filename)})
        if len(out) >= MAX_FRAMES:
            break
    return out


def type_name(exc):
    cls = type(exc)
    module = cls.__module__
    return cls.__qualname__ if module in ('builtins', '__main__') else f'{module}.{cls.__qualname__}'


def from_exception(exc, where=''):
    """The record's `error` object for an exception (message: its first line, redacted)."""
    frames = frames_of(exc)
    own = next((f for f in frames if f['own']), None)
    code = getattr(exc, 'code', None)
    if not isinstance(code, (int, str)) or isinstance(code, bool):
        code = getattr(exc, 'errno', None) if isinstance(getattr(exc, 'errno', None), int) else None
    error = {'type': type_name(exc), 'domain': type(exc).__module__, 'message': records.first_line(exc),
             'where': where or (f"{own['file']}:{own['func']}" if own else ''), 'stack': frames}
    if code not in (None, ''):
        error['code'] = code if isinstance(code, int) else str(code)[:40]
    return error


def _frame_key(frame):
    """A frame without line numbers or addresses, from a server frame dict or an app's frame (dict or text)."""
    if isinstance(frame, dict):
        text = f"{frame.get('file') or frame.get('module') or frame.get('binary') or ''}:" \
               f"{frame.get('func') or frame.get('function') or frame.get('symbol') or frame.get('method') or ''}"
    else:
        text = str(frame)
    text = _LINE_NO.sub('', text)
    return _ADDRESS.sub('', text).strip()[:200]


def _own_frames(stack):
    if not isinstance(stack, list):
        return []
    own = [f for f in stack if isinstance(f, dict) and f.get('own')]
    frames = own or stack  # no frame of our own code (a library-only stack): its top frames
    return [_frame_key(f) for f in frames[:MAX_FRAMES] if _frame_key(f)][:3]


def fingerprint(source, event, error, fields=None):
    """The group key of an error record (40 hex)."""
    error = error if isinstance(error, dict) else {}
    fields = fields if isinstance(fields, dict) else {}
    top = _own_frames(error.get('stack'))
    if top and error.get('type'):
        parts = [source, str(error['type']), *top]
    else:
        domain = error.get('domain', fields.get('domain', ''))
        code = error.get('code', fields.get('code', ''))
        parts = [source, event, str(domain), str(code)]
    return hashlib.sha1('\n'.join(parts).encode()).hexdigest()


def title_of(record):
    error = record.get('error') if isinstance(record.get('error'), dict) else {}
    kind = str(error.get('type') or record.get('event') or '')
    message = error.get('message') or record.get('msg') or ''
    return (f'{kind}: {message}' if message else kind)[:300]


def _newer(release, fixed_release):
    """True when `release` is after the release the group was fixed in (numbers compare as numbers: v241 > v240)."""
    if not release or release == fixed_release:
        return False
    a, b = re.sub(r'\D', '', release), re.sub(r'\D', '', fixed_release or '')
    if a and b and len(a) < 12 and len(b) < 12:
        return int(a) > int(b)
    return True  # a different release we can't order (a git sha): treat as newer


def assign(record, now=None):
    """Count one error record into its group. Returns (group, alert reason or None). The record gets the group's
    fingerprint in its error object."""
    from diagnostics.models import ErrorGroup
    now = now or timezone.now()
    error = record.get('error') if isinstance(record.get('error'), dict) else None
    fp = fingerprint(record.get('source', ''), record.get('event', ''), error, record.get('f'))
    if error is not None:
        error['fingerprint'] = fp
    ts = record.get('_ts') or now
    hour = ts.replace(minute=0, second=0, microsecond=0)
    release = record.get('release', '') or ''
    for _ in range(2):
        try:
            with transaction.atomic():
                group = ErrorGroup.objects.select_for_update().filter(fingerprint=fp).first()
                if group is None:
                    group = ErrorGroup.objects.create(
                        fingerprint=fp, source=record.get('source', '')[:8], env=record.get('env', '')[:4],
                        event=record.get('event', '')[:64], error_type=str((error or {}).get('type', ''))[:200],
                        title=title_of(record), where=str((error or {}).get('where', ''))[:200], first_seen=ts,
                        last_seen=ts, count=1, first_release=release[:40], last_release=release[:40], hour_start=hour,
                        hour_count=1)
                    return group, _alert(group, 'new', now)
                reason = None
                if group.status == ErrorGroup.FIXED and _newer(release, group.fixed_release):
                    group.status = ErrorGroup.NEW
                    reason = 'reopened'
                if group.hour_start != hour:
                    group.hour_start, group.hour_count = hour, 0
                group.hour_count += 1
                previous = group.count
                group.count += 1
                group.last_seen = max(group.last_seen, ts)
                if release:
                    group.last_release = release[:40]
                if reason is None and group.hour_count >= SPIKE_MIN:
                    hours = max(1.0, (hour - group.first_seen).total_seconds() / 3600)
                    average = (previous - (group.hour_count - 1)) / hours
                    if group.hour_count >= SPIKE_FACTOR * max(average, 0.1):
                        reason = 'spike'
                reason = _alert(group, reason, now) if reason else None
                group.save()
                return group, reason
        except IntegrityError:  # Not logged: another process created the group; counted into that one
            continue
    return None, None


def _alert(group, reason, now):
    """The reason when this group may alert now (and marks it), else None."""
    if group.alerted_at and now - group.alerted_at < ALERT_GAP:
        return None
    group.alerted_at = now
    if group.pk:
        type(group).objects.filter(pk=group.pk).update(alerted_at=now)
    return reason


REASONS = {'new': 'New error', 'reopened': 'Error is back after a fix', 'spike': 'Error spike'}
REF_PREFIX = 'ATTND-ERR'
HEROKU_APPS = staff_alerts.HEROKU_APPS


def reference(group_id, record_id=None, env=None):
    """The alert's reference id: ATTND-ERR-<ENV>-<group>-<record> (no record part when it is unknown)."""
    return staff_alerts.reference('error', group_id, record_id, env_name=env)


def parse_reference(text):
    """{'env', 'group_id', 'record_id', 'ref'} of the first error reference in `text` (env / record_id None when
    absent; ATTND-ERR-42 is the group), else None."""
    found = staff_alerts.parse(text, 'error')
    if found is None or len(found['ids']) > 2:
        return None
    ids = found['ids']
    return {'env': found['env'], 'group_id': ids[0], 'record_id': ids[1] if len(ids) > 1 else None,
            'ref': found['ref']}


def alert_recipients():
    """Who gets error alerts: staff_alerts.recipients('error')."""
    return staff_alerts.recipients('error')


def _record_of(group, record):
    """The LogRecord id of the occurrence that set the alert off (else the group's newest stored record)."""
    if getattr(record, 'pk', None):
        return record.pk
    if isinstance(record, int):
        return record
    return group.records.order_by('-id').values_list('id', flat=True).first()


def alert_parts(group, reason, record=None):
    """One alert as staff_alerts.send's arguments: {kind, ref, subject, summary, link, context, after}."""
    from urllib.parse import quote

    from django.urls import reverse

    from diagnostics.models import LogRecord
    record_id = _record_of(group, record)
    ref = reference(group.pk, record_id)
    row = LogRecord.objects.filter(pk=record_id).only('req_id', 'session_key', 'task', 'event_id').first() \
        if record_id else None
    context = [('Error group', f'#{group.pk}'), ('Occurrence', f'log record #{record_id}' if record_id else '')]
    if row is not None:
        context += [('Request', row.req_id), ('App session', row.session_key), ('Task', row.task),
                    ('Event', row.event_id)]
    label = REASONS.get(reason, 'Error')
    return {
        'kind': 'error', 'ref': ref, 'heading': label,
        'subject': f'[Attnd {group.env or "?"}] {label}: {group.title[:100]}',
        'summary': [f'{group.source} · {group.event} · {group.count} times since '
                    f'{group.first_seen:%b %-d %H:%M} UTC ({group.hour_count} in the last hour).',
                    f'Where: {group.where or "—"}. Release: {group.last_release or "—"}.'],
        'link': f"{reverse('diagnostics:log_error', args=[group.pk])}?ref={quote(ref)}#ref",
        'link_label': 'Open this error in Platform → Logs',
        'context': context,
        'after': [f'Look it up with: python manage.py logs ref {ref}. '
                  f'Reference format: {REF_PREFIX}-<env>-<error group id>-<log record id>.'],
    }


def send_alerts(alerts):
    """Email each (group, reason[, record]) as a staff alert of kind `error` (attnd.staff_alerts). Never raises."""
    if not alerts:
        return 0
    try:
        sent = 0
        for alert in alerts:
            parts = alert_parts(alert[0], alert[1], alert[2] if len(alert) > 2 else None)
            sent += staff_alerts.send(parts.pop('kind'), parts.pop('ref'), parts.pop('subject'), parts.pop('summary'),
                                      parts.pop('link'), key=None, **parts)  # throttled per group (ALERT_GAP)
        return sent
    except Exception:
        logger.exception('Could not send error alerts')
        return 0


def set_status(group, status, release=''):
    """Mark a group new / known / fixed (fixed remembers the release, so a later one reopens it)."""
    from diagnostics.models import ErrorGroup
    if status not in dict(ErrorGroup.STATUSES):
        raise ValueError(f'status must be one of {", ".join(dict(ErrorGroup.STATUSES))}')
    group.status = status
    if status == ErrorGroup.FIXED:
        from diagnostics import context
        group.fixed_release = (release or group.last_release or context.release())[:40]
        group.fixed_at = timezone.now()
    group.save(update_fields=['status', 'fixed_release', 'fixed_at'])
    return group
