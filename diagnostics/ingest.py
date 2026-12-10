"""Uploads from the apps (API-013): debug log batches and anonymous crash/hang reports.

Limits (API_V2.md → Diagnostics):
- a request body is at most 256 KB as sent (gzip or plain JSON) and 2 MB once decompressed (413 otherwise);
- a log batch has at most 500 entries (413);
- a session accepts at most 20,000 entries per 10 minutes (429 + Retry-After until the window ends);
- while the diagnostics tables are above their size cap (storage.py), uploads answer 429 + Retry-After 3600.
Invalid records are dropped one by one (counted in `rejected`); a bad batch never fails because of one record.
"""
import hashlib
import json
import re
import zlib
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from diagnostics import errors, records, storage
from diagnostics.models import (LEVEL_ERROR, LEVEL_WARNING, REASON_DEV, REASON_ERROR, REASONS, DiagnosticReport,
                                DiagnosticSession, LogRecord)

MAX_BODY_BYTES = 256 * 1024
MAX_DECOMPRESSED_BYTES = 2 * 1024 * 1024
MAX_ENTRIES = 500
MAX_REPORTS = 20
MAX_REPORT_BYTES = 256 * 1024
MAX_STACK_CHARS = 128 * 1024
PLATFORMS = ('ios', 'android')


class Refused(Exception):
    """An upload the server won't take: answered with `status` (and Retry-After when set)."""

    def __init__(self, status, error, retry_after=None):
        super().__init__(error)
        self.status = status
        self.error = error
        self.retry_after = retry_after


def read_json(request, max_body=MAX_BODY_BYTES, max_decompressed=MAX_DECOMPRESSED_BYTES):
    """The request's JSON object, gzip-decoded when it is gzip (Content-Encoding: gzip or the gzip magic)."""
    try:
        length = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:  # Not logged: a bad Content-Length counts as unknown
        length = 0
    if length > max_body:
        raise Refused(413, f'Body larger than {max_body // 1024} KB')
    raw = request.read(max_body + 1)
    if len(raw) > max_body:
        raise Refused(413, f'Body larger than {max_body // 1024} KB')
    if request.headers.get('Content-Encoding', '').lower() == 'gzip' or raw[:2] == b'\x1f\x8b':
        raw = gunzip(raw, max_decompressed)
    try:
        data = json.loads(raw or b'{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise Refused(400, 'Body is not JSON')
    if not isinstance(data, dict):
        raise Refused(400, 'Body must be a JSON object')
    return data


def gunzip(raw, limit):
    """Decompress gzip without ever holding more than `limit` bytes (zip bombs)."""
    inflater = zlib.decompressobj(wbits=31)
    try:
        out = inflater.decompress(raw, limit + 1)
    except zlib.error:
        raise Refused(400, 'Body is not valid gzip')
    if len(out) > limit or inflater.unconsumed_tail:
        raise Refused(413, f'Body larger than {limit // 1024} KB once decompressed')
    return out


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ''


def _check_room():
    if storage.over_cap():
        raise Refused(429, 'Diagnostics storage is full', retry_after=3600)


def ingest_logs(body, *, save=True, now=None):
    """Validate and store one log batch (v1, or v2 when the body says "v": 2). Returns (accepted, rejected).
    Raises Refused."""
    now = now or timezone.now()
    if body.get('v') == 2:
        return ingest_logs_v2(body, save=save, now=now)
    code = records.clean_code(body.get('session'))
    if not code:
        raise Refused(400, 'session must be a debug code like "D-7K3QX"')
    platform = body.get('platform')
    if platform not in PLATFORMS:
        raise Refused(400, 'platform must be "ios" or "android"')
    reason = body.get('reason')
    if reason not in REASONS:
        raise Refused(400, 'reason must be "dev" or "debug_mode"')
    entries = _entries(body)

    oldest = settings.DIAGNOSTICS_RETENTION_DAYS.get(reason, 14)
    cleaned = []
    for entry in entries:
        row = records.clean_entry(entry, code, now=now, oldest_days=oldest, allow_text=reason == REASON_DEV)
        if row is not None:
            row.update(source=platform, diag=code, env='dev' if reason == REASON_DEV else 'prod')
            cleaned.append(row)
    rejected = len(entries) - len(cleaned)
    if not save:
        return len(cleaned), rejected  # CI keys: the same answer, nothing stored (API-008)
    _check_room()
    if not cleaned:
        return 0, rejected
    return _store_session(code, platform, reason, body, cleaned, now), rejected


def _entries(body, limit=MAX_ENTRIES):
    entries = body.get('entries')
    if not isinstance(entries, list):
        raise Refused(400, 'entries must be a list')
    if len(entries) > limit:
        raise Refused(413, f'At most {limit} entries per request')
    return entries


def _store_session(code, platform, reason, body, cleaned, now):
    """Store cleaned rows in their debug session (made on the first upload), with the per-session cap."""
    window = timedelta(seconds=settings.DIAGNOSTICS_SESSION_WINDOW)
    limit = settings.DIAGNOSTICS_SESSION_MAX_ENTRIES
    with transaction.atomic():
        session, _ = DiagnosticSession.objects.select_for_update().get_or_create(
            code=code, defaults={'platform': platform, 'reason': reason, 'last_entry_at': now})
        if session.window_start is None or now - session.window_start >= window:
            session.window_start, session.window_count = now, 0
        if session.window_count + len(cleaned) > limit:
            retry = max(1, int((session.window_start + window - now).total_seconds()) + 1)
            raise Refused(429, f'At most {limit} entries per session every {window.seconds // 60} minutes',
                          retry_after=retry)
        session.window_count += len(cleaned)
        session.platform = platform
        session.reason = reason
        for key, limit_ in (('app', 32), ('build', 32), ('os', 48), ('model', 48)):
            value = _text(body.get(key), limit_)
            if value:
                setattr(session, 'app_version' if key == 'app' else key, value)
        objs, alerts = _rows(cleaned, now, session=session, defaults=body)
        session.bytes += sum(o._bytes for o in objs)
        stamps = [o.ts for o in objs]
        session.first_ts = min([session.first_ts, *stamps] if session.first_ts else stamps)
        session.last_ts = max([session.last_ts, *stamps] if session.last_ts else stamps)
        session.entry_count += len(objs)
        session.error_count += sum(1 for o in objs if o.level >= LEVEL_ERROR)
        latest_event = next((o.event_id for o in sorted(objs, key=lambda o: o.ts, reverse=True) if o.event_id), None)
        if latest_event:
            session.event_id = latest_event
        session.last_entry_at = now
        session.save()
    errors.send_alerts(alerts)
    return len(objs)


def _rows(cleaned, now, session=None, defaults=None):
    """LogRecords for cleaned rows (bulk created), errors counted into their groups. Returns (rows, alerts)."""
    defaults = defaults or {}
    objs, alerts = [], []
    for row in cleaned:
        size = row.pop('_bytes')
        for key, field, limit in (('app', 'app_version', 40), ('build', 'build', 32), ('os', 'os', 48),
                                  ('model', 'model', 48)):
            if not row.get(field):
                row[field] = _text(defaults.get(key), limit)
        row.setdefault('release', row.get('build') or row.get('app_version') or '')
        group, reason = None, None
        if row['level'] >= LEVEL_ERROR and not row.get('crumb'):
            group, reason = errors.assign({
                'source': row.get('source', ''), 'event': row['name'], 'error': row.get('error'), 'f': row['fields'],
                'env': row.get('env', ''), 'msg': row['msg'], 'release': row['release'], '_ts': row['ts']}, now)
        obj = LogRecord(session=session, received_at=now, group=group, **row)
        if group is not None and reason:
            alerts.append((group, reason, obj))  # obj has its id once bulk_create ran (the alert's reference)
        obj._bytes = size
        objs.append(obj)
    LogRecord.objects.bulk_create(objs, batch_size=500)
    return objs, alerts


ERROR_UPLOAD_MAX = 51  # one warning-or-higher record + up to 50 crumbs before it
HEX_ID = re.compile(r'^[0-9a-f]{8,32}$')


def _hex_id(value, length=None):
    if not isinstance(value, str):
        return ''
    value = value.strip().lower()
    if not HEX_ID.match(value) or (length and len(value) != length):
        return ''
    return value


def ingest_logs_v2(body, *, save=True, now=None):
    """A v2 upload (docs/shared/logging.md §4, API-032): reason dev / debug_mode (a debug code in `session`) or error
    (anonymous: `anon_id`, no debug code, one warning-or-higher record + ≤ 50 crumbs)."""
    now = now or timezone.now()
    platform = body.get('source') or body.get('platform')
    if platform not in PLATFORMS:
        raise Refused(400, 'source must be "ios" or "android"')
    reason = body.get('reason')
    if reason not in (*REASONS, REASON_ERROR):
        raise Refused(400, 'reason must be "error", "dev" or "debug_mode"')
    env = body.get('env') if body.get('env') in ('prod', 'dev') else ('dev' if reason == REASON_DEV else 'prod')
    anon_id = _hex_id(body.get('anon_id'), 16)
    session_id = _hex_id(body.get('session_id'))
    code = ''
    if reason == REASON_ERROR:
        if not anon_id:
            raise Refused(400, 'anon_id (16 hex) is required for reason "error"')
        entries = _entries(body, ERROR_UPLOAD_MAX)
    else:
        code = records.clean_code(body.get('session'))
        if not code:
            raise Refused(400, 'session must be a debug code like "D-7K3QX"')
        entries = _entries(body)
    oldest = 30 if reason == REASON_ERROR else settings.DIAGNOSTICS_RETENTION_DAYS.get(reason, 14)
    cleaned = []
    for entry in entries:
        row = records.clean_entry_v2(entry, code, now=now, oldest_days=oldest, allow_text=reason == REASON_DEV)
        if row is None:
            continue
        row.update(source=platform, env=env, diag=code, anon_id=anon_id)
        if not row.get('session_key'):
            row['session_key'] = session_id
        cleaned.append(row)
    rejected = len(entries) - len(cleaned)
    if reason == REASON_ERROR and cleaned and not any(r['level'] >= LEVEL_WARNING and not r['crumb'] for r in cleaned):
        raise Refused(400, 'an error upload needs one record at warning or above that is not a crumb')
    if not save:
        return len(cleaned), rejected
    _check_room()
    if not cleaned:
        return 0, rejected
    if code:
        return _store_session(code, platform, reason, body, cleaned, now), rejected
    with transaction.atomic():
        objs, alerts = _rows(cleaned, now, defaults=body)
    errors.send_alerts(alerts)
    return len(objs), rejected


# ---------------------------------------------------------------------------
# Crash / hang / exit reports (anonymous)
# ---------------------------------------------------------------------------

def _first_line(value, limit=500):
    return (value.strip().splitlines() or [''])[0][:limit] if isinstance(value, str) else ''


def signature_for(platform, kind, summary, stack, payload):
    """A stable hash that groups reports of the same problem: kind, exception type and the top frames."""
    exc_type = summary.split(':', 1)[0].strip()
    frames = []
    if stack:
        frames = [ln.strip() for ln in stack.splitlines() if ln.strip().startswith('at ')][:4]
    elif isinstance(payload, dict):
        from diagnostics.symbolicate import frames_of
        frames = [f"{f['binary']}+{f['offset']}" for f in frames_of(payload)[:4]]
    text = '\n'.join([platform, kind, exc_type, *frames])
    return hashlib.sha1(text.encode()).hexdigest()


def clean_report(report, platform, defaults, now):
    if not isinstance(report, dict):
        return None
    kind = report.get('kind')
    if kind not in DiagnosticReport.KINDS:
        return None
    occurred = parse_datetime(report['occurred_at']) if isinstance(report.get('occurred_at'), str) else None
    if occurred is not None and (timezone.is_naive(occurred) or occurred > now + timedelta(days=1)):
        occurred = None
    exception = report.get('exception') if isinstance(report.get('exception'), dict) else {}
    exc_type = _text(exception.get('type'), 200)
    exc_message = _first_line(exception.get('message'), 280)
    summary = _text(report.get('summary'), 500) or (f'{exc_type}: {exc_message}' if exc_message else exc_type)
    stack = report.get('stack') if isinstance(report.get('stack'), str) else ''
    stack = stack[:MAX_STACK_CHARS]
    payload = report.get('payload') if isinstance(report.get('payload'), dict) else None
    size = len(stack) + (len(json.dumps(payload)) if payload is not None else 0)
    if size > MAX_REPORT_BYTES:
        return None
    return DiagnosticReport(
        occurred_at=occurred, platform=platform, kind=kind,
        app_version=_text(report.get('app'), 32) or defaults['app_version'],
        build=_text(report.get('build'), 32) or defaults['build'],
        os=_text(report.get('os'), 48) or defaults['os'],
        model=_text(report.get('model'), 48) or defaults['model'],
        reason=_text(report.get('reason'), 200), summary=summary[:500],
        signature=signature_for(platform, kind, summary, stack, payload),
        stack=stack, payload=payload, diag=records.clean_code(report.get('diag')), bytes=size + 300)


def ingest_reports(body, *, save=True, now=None):
    """Validate and store a batch of reports. Returns (accepted, rejected). Raises Refused."""
    now = now or timezone.now()
    platform = body.get('platform')
    if platform not in PLATFORMS:
        raise Refused(400, 'platform must be "ios" or "android"')
    reports = body.get('reports')
    if not isinstance(reports, list):
        raise Refused(400, 'reports must be a list')
    if len(reports) > MAX_REPORTS:
        raise Refused(413, f'At most {MAX_REPORTS} reports per request')
    defaults = {'app_version': _text(body.get('app'), 32), 'build': _text(body.get('build'), 32),
                'os': _text(body.get('os'), 48), 'model': _text(body.get('model'), 48)}
    cleaned = [r for r in (clean_report(r, platform, defaults, now) for r in reports) if r is not None]
    rejected = len(reports) - len(cleaned)
    if not save:
        return len(cleaned), rejected
    _check_room()
    DiagnosticReport.objects.bulk_create(cleaned)
    env = body.get('env') if body.get('env') in ('prod', 'dev') else ''
    try:
        with transaction.atomic():
            objs, alerts = _rows([fault_row(r, env, now) for r in cleaned if r.kind in FAULT_EVENTS], now)
        errors.send_alerts(alerts)
    except Exception:  # the report itself is stored; its record is a convenience
        errors.logger.exception('Could not store the fault records of %d reports', len(cleaned))
    return len(cleaned), rejected


FAULT_EVENTS = {'crash': 'lifecycle.crash', 'anr': 'lifecycle.anr', 'hang': 'lifecycle.hang'}
OWN_FRAME = re.compile(r'com\.arcu\.attnd|\bAttnd\b')


def report_frames(report):
    """The report's top frames for its fault record: Android stack lines, or iOS binary + offset (≤ 40)."""
    frames = []
    if report.stack:
        for line in report.stack.splitlines():
            line = line.strip()
            if line.startswith('at '):
                frames.append({'func': line[3:].split('(', 1)[0][:200], 'file': re.sub(r':\d+$', '', line.split('(', 1)[-1].rstrip(')'))[:120],
                               'own': bool(OWN_FRAME.search(line))})
            if len(frames) >= 40:
                break
    elif isinstance(report.payload, dict):
        from diagnostics.symbolicate import frames_of
        for f in frames_of(report.payload)[:40]:
            frames.append({'file': str(f.get('binary', ''))[:120], 'func': str(f.get('offset', ''))[:40],
                           'own': bool(OWN_FRAME.search(str(f.get('binary', ''))))})
    return frames


def fault_row(report, env, now):
    """A crash / ANR / hang report as a fault record (docs/shared/logging.md §4), grouped like any error."""
    exc_type, _, message = report.summary.partition(':')
    error = {'type': (exc_type.strip() or report.kind)[:200], 'domain': report.kind, 'where': '',
             'message': records.first_line(message or report.reason), 'stack': report_frames(report)}
    own = next((f for f in error['stack'] if f.get('own')), None)
    if own:
        error['where'] = f"{own['file']}:{own['func']}"[:200]
    fields = {'kind': report.kind, 'report_id': report.pk, **({'reason': report.reason[:200]} if report.reason else {})}
    return {'ts': report.occurred_at or now, 'level': len(records.LEVELS) - 1, 'cat': 'lifecycle',
            'name': FAULT_EVENTS[report.kind], 'msg': records.first_line(report.summary or report.kind), 'fields': fields,
            'error': error, 'source': report.platform, 'env': env, 'app_version': report.app_version[:40],
            'build': report.build, 'os': report.os, 'model': report.model, 'diag': report.diag,
            'release': report.build or report.app_version, '_bytes': 400}

