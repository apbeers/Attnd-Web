"""Diagnostics (API-013, record v2: docs/shared/logging.md): log records from every source, kept requests, spans, task runs,
error groups, app log sessions, crash/hang reports, Android symbol files, endpoint timings, Ask Attnd answer reports.

Everything here is operator data for staff, never shown to organizers, and kept small (see purge.py):
log sessions are deleted after 7 days (dev builds) / 14 days (production debug mode), reports after
30 days, and the tables together stay under settings.DIAGNOSTICS_MAX_BYTES (250 MB), oldest sessions first.
Nothing links a session or crash report to a device id or a person: a session is keyed by its random debug code. Ask
Attnd answer reports are the exception: they keep the reporting app's install id.
"""
from django.contrib.postgres.indexes import BrinIndex, GinIndex, OpClass
from django.db import models
from django.db.models.functions import Upper

from attnd.db import json_is

LEVELS = ('trace', 'debug', 'info', 'notice', 'warning', 'error', 'fault')
LEVEL_ERROR = LEVELS.index('error')
LEVEL_WARNING = LEVELS.index('warning')
# Categories the apps may send. "server" is only written by the server (its request lines).
APP_CATEGORIES = ('net', 'push', 'background', 'live', 'location', 'map', 'planner', 'assistant', 'search',
                  'storage', 'ui', 'perf', 'auth', 'lifecycle', 'logging', 'tickets')
# Categories only the server writes (record v2, log_catalogue.json).
SERVER_CATEGORIES = ('server', 'task', 'ext', 'db', 'mail')
SERVER_CATEGORY = 'server'
REASON_DEV = 'dev'
REASON_DEBUG = 'debug_mode'
REASON_ERROR = 'error'  # v2: a production error upload (anonymous, no debug code)
REASONS = (REASON_DEV, REASON_DEBUG)


class DiagnosticSession(models.Model):
    """One debug code (`D-XXXXX`): a 10-minute production debug session, or a dev build's install."""
    code = models.CharField(max_length=8, unique=True)
    platform = models.CharField(max_length=12, blank=True)
    reason = models.CharField(max_length=12, default=REASON_DEBUG)
    app_version = models.CharField(max_length=32, blank=True)
    build = models.CharField(max_length=32, blank=True)
    os = models.CharField(max_length=48, blank=True)
    model = models.CharField(max_length=48, blank=True)
    event_id = models.IntegerField(null=True, blank=True)  # the last event the app was in (no FK: may be deleted)
    started_at = models.DateTimeField(auto_now_add=True)
    last_entry_at = models.DateTimeField(db_index=True)
    first_ts = models.DateTimeField(null=True, blank=True)
    last_ts = models.DateTimeField(null=True, blank=True)
    entry_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    bytes = models.BigIntegerField(default=0)  # approximate stored size of its entries
    # Per-session upload cap: entries accepted in the current window (settings.DIAGNOSTICS_SESSION_WINDOW).
    window_start = models.DateTimeField(null=True, blank=True)
    window_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-last_entry_at']

    def __str__(self):
        return self.code

    @property
    def has_errors(self):
        return self.error_count > 0


class ErrorGroup(models.Model):
    """One distinct error (docs/shared/logging.md §5): every error / fault record with the same fingerprint, from any source.

    Fingerprint = source + error type + the top 3 frames of our own code (no line numbers); without a stack, source +
    event + error.domain + error.code (diagnostics.errors.fingerprint). `fixed` groups that occur again on a newer
    release reopen as `new` and alert (diagnostics.errors)."""
    NEW, KNOWN, FIXED = 'new', 'known', 'fixed'
    STATUSES = ((NEW, 'New'), (KNOWN, 'Known'), (FIXED, 'Fixed'))

    fingerprint = models.CharField(max_length=40, unique=True)
    source = models.CharField(max_length=8)
    env = models.CharField(max_length=4, blank=True)
    event = models.CharField(max_length=64)  # the record's event name of the first occurrence
    error_type = models.CharField(max_length=200, blank=True)
    title = models.CharField(max_length=300, blank=True)  # type: first line of the message (redacted)
    where = models.CharField(max_length=200, blank=True)  # the top frame of our own code
    status = models.CharField(max_length=8, choices=STATUSES, default=NEW)
    first_seen = models.DateTimeField()
    last_seen = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)
    first_release = models.CharField(max_length=40, blank=True)
    last_release = models.CharField(max_length=40, blank=True)
    fixed_release = models.CharField(max_length=40, blank=True)  # the release it was marked fixed in
    fixed_at = models.DateTimeField(null=True, blank=True)
    # Spike detection: occurrences in the current clock hour.
    hour_start = models.DateTimeField(null=True, blank=True)
    hour_count = models.PositiveIntegerField(default=0)
    alerted_at = models.DateTimeField(null=True, blank=True)  # at most one alert per group per 6 h
    last_record = models.BigIntegerField(null=True, blank=True)  # the newest LogRecord id (no FK: purged first)

    class Meta:
        ordering = ['-last_seen']
        indexes = [models.Index(fields=['-last_seen'], name='diag_group_last_seen'),
                   models.Index(fields=['status', '-last_seen'], name='diag_group_status')]
        permissions = [('receive_alerts', 'Get emails about new, reopened and spiking errors')]

    def __str__(self):
        return f'{self.source}: {self.title or self.event}'


class LogRecord(models.Model):
    """One stored log line (record format v2, docs/shared/logging.md §2), from any source: the apps' uploads (ios, android),
    the server itself (server) and the console in the browser (browser). Was DiagnosticEntry (record v1)."""
    SOURCE_IOS, SOURCE_ANDROID, SOURCE_SERVER, SOURCE_BROWSER = 'ios', 'android', 'server', 'browser'
    SOURCES = (SOURCE_IOS, SOURCE_ANDROID, SOURCE_SERVER, SOURCE_BROWSER)
    APP_SOURCES = (SOURCE_IOS, SOURCE_ANDROID)

    id = models.BigAutoField(primary_key=True)
    # The debug session (D-XXXXX) the line was uploaded in; none for production error uploads and server lines.
    session = models.ForeignKey(DiagnosticSession, on_delete=models.CASCADE, related_name='entries', db_index=False,
                                null=True, blank=True)  # db_review §4: the (session, ts) index covers it
    received_at = models.DateTimeField()
    ts = models.DateTimeField()
    mono_ms = models.BigIntegerField(null=True, blank=True)
    seq = models.BigIntegerField(null=True, blank=True)
    level = models.PositiveSmallIntegerField()
    cat = models.CharField(max_length=16)
    name = models.CharField(max_length=64)  # the record's "event" (dotted name; "event" would clash with event_id)
    msg = models.TextField(blank=True)
    fields = models.JSONField(default=dict, blank=True)  # the record's "f"
    error = models.JSONField(null=True, blank=True)  # {type, code, domain, where, message, stack[], fingerprint}
    state = models.CharField(max_length=4, blank=True)
    net = models.CharField(max_length=8, blank=True)
    event_id = models.IntegerField(null=True, blank=True)
    app_version = models.CharField(max_length=40, blank=True)  # the record's "app" (version / server git sha)
    build = models.CharField(max_length=32, blank=True)
    os = models.CharField(max_length=48, blank=True)
    model = models.CharField(max_length=48, blank=True)
    req_id = models.CharField(max_length=64, blank=True)
    source = models.CharField(max_length=8, default=SOURCE_SERVER)
    env = models.CharField(max_length=4, blank=True)  # prod / dev
    # The record's "session_id" (random per app launch / browser tab); `session_id` is the debug session's FK column.
    session_key = models.CharField(max_length=32, blank=True)
    anon_id = models.CharField(max_length=16, blank=True)  # apps: random, changes monthly; never the device id
    user_id = models.IntegerField(null=True, blank=True)  # server / browser: the signed-in console user (no FK)
    diag = models.CharField(max_length=8, blank=True)
    screen = models.CharField(max_length=80, blank=True)
    task = models.CharField(max_length=80, blank=True)
    crumb = models.BooleanField(default=False)  # sent only as context before an error
    flags = models.JSONField(default=list, blank=True)  # catalogue problems: unknown_event, missing:<field>
    group = models.ForeignKey(ErrorGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name='records')
    release = models.CharField(max_length=40, blank=True)  # build (apps) / Heroku release (server)

    class Meta:
        indexes = [
            models.Index(fields=['session', 'ts'], name='diag_entry_session_ts'),
            models.Index(fields=['level'], name='diag_entry_level'),
            models.Index(fields=['cat'], name='diag_entry_cat'),
            models.Index(fields=['name'], name='diag_entry_name'),
            # Text search on msg (icontains) across sessions; pg_trgm is created by migration 0001.
            GinIndex(OpClass(Upper('msg'), name='gin_trgm_ops'), name='diag_entry_msg_trgm'),
            # Append-only time columns: BRIN indexes are a few pages and make time ranges and the purge cheap.
            BrinIndex(fields=['received_at'], name='diag_entry_received_brin'),
            BrinIndex(fields=['ts'], name='diag_log_ts_brin'),
            models.Index(fields=['source', 'level'], name='diag_log_source_level'),
            models.Index(fields=['env'], name='diag_log_env'),
            # Sparse columns: partial indexes (only the rows that have a value).
            *(models.Index(fields=[f], name=f'diag_log_{f}', condition=~models.Q(**{f: ''}))
              for f in ('req_id', 'session_key', 'anon_id', 'diag', 'task', 'release')),
            *(models.Index(fields=[f], name=f'diag_log_{f}', condition=models.Q(**{f'{f}__isnull': False}))
              for f in ('event_id', 'user_id')),
        ]
        constraints = [json_is('fields', 'object'), json_is('flags', 'array')]


class RequestLog(models.Model):
    """A kept request (API + console, docs/shared/logging.md §5): errors, slow ones, a 2 % sample and debug sessions.
    Everything else only updates EndpointTiming."""
    KEEP_ERROR, KEEP_SLOW, KEEP_SAMPLED, KEEP_DIAG = 'error', 'slow', 'sampled', 'diag'

    id = models.BigAutoField(primary_key=True)
    req_id = models.CharField(max_length=64, unique=True)
    router_id = models.CharField(max_length=64, blank=True)  # the X-Request-Id Heroku's router delivered
    ts = models.DateTimeField()
    method = models.CharField(max_length=8)
    route = models.CharField(max_length=160)  # the path template, never the real URL or its query string
    screen = models.CharField(max_length=80, blank=True)  # the URL name
    status = models.PositiveSmallIntegerField()
    ms = models.PositiveIntegerField()
    db_ms = models.PositiveIntegerField(default=0)
    db_queries = models.PositiveIntegerField(default=0)
    ext_ms = models.PositiveIntegerField(default=0)
    bytes = models.PositiveIntegerField(null=True, blank=True)
    event_id = models.IntegerField(null=True, blank=True)
    user_id = models.IntegerField(null=True, blank=True)
    platform = models.CharField(max_length=12, blank=True)
    app_version = models.CharField(max_length=32, blank=True)
    diag = models.CharField(max_length=8, blank=True)
    keep = models.CharField(max_length=8)
    release = models.CharField(max_length=40, blank=True)
    env = models.CharField(max_length=4, blank=True)

    class Meta:
        indexes = [
            BrinIndex(fields=['ts'], name='diag_req_ts_brin'),
            models.Index(fields=['route', 'ts'], name='diag_req_route_ts'),
            models.Index(fields=['status'], name='diag_req_status'),
            models.Index(fields=['keep', 'ts'], name='diag_req_keep_ts'),
            models.Index(fields=['event_id'], name='diag_req_event', condition=models.Q(event_id__isnull=False)),
            models.Index(fields=['user_id'], name='diag_req_user', condition=models.Q(user_id__isnull=False)),
            models.Index(fields=['router_id'], name='diag_req_router', condition=~models.Q(router_id='')),
        ]


class Span(models.Model):
    """A timed step inside a request or a task: a call to an outside service, or a slow SQL query."""
    KINDS = ('anthropic', 'openai', 'stripe', 'google', 'mailgun', 'apns', 'fcm', 'cloudinary', 'sql', 'http')

    id = models.BigAutoField(primary_key=True)
    req_id = models.CharField(max_length=64, blank=True)
    task = models.CharField(max_length=80, blank=True)
    task_run = models.BigIntegerField(null=True, blank=True)  # TaskRun id (no FK: written in the same batch)
    ts = models.DateTimeField()  # when it started
    kind = models.CharField(max_length=12)
    op = models.CharField(max_length=120)
    ms = models.PositiveIntegerField()
    status = models.CharField(max_length=24, blank=True)
    ok = models.BooleanField(default=True)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)  # model, tokens, ref (the service's own id), sql template

    class Meta:
        indexes = [
            BrinIndex(fields=['ts'], name='diag_span_ts_brin'),
            models.Index(fields=['req_id'], name='diag_span_req', condition=~models.Q(req_id='')),
            models.Index(fields=['task_run'], name='diag_span_task_run', condition=models.Q(task_run__isnull=False)),
            models.Index(fields=['kind', 'ts'], name='diag_span_kind_ts'),
        ]
        constraints = [json_is('detail', 'object')]


class TaskRun(models.Model):
    """A background task, scheduler step, AI job, Studio run, Ask Attnd run or website check (docs/shared/logging.md §5)."""
    OK, FAILED, SKIPPED = 'ok', 'failed', 'skipped'

    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=80)  # e.g. scheduler:watch, ingest:create, agent:run, studio:run, task:<path>
    key = models.CharField(max_length=80, blank=True)  # the context value, e.g. agent:123
    ts = models.DateTimeField()  # when it started
    outcome = models.CharField(max_length=8)
    ms = models.PositiveIntegerField()
    trigger = models.CharField(max_length=24, blank=True)
    attempt = models.PositiveSmallIntegerField(null=True, blank=True)
    event_id = models.IntegerField(null=True, blank=True)
    user_id = models.IntegerField(null=True, blank=True)
    detail = models.CharField(max_length=300, blank=True)
    db_ms = models.PositiveIntegerField(default=0)
    db_queries = models.PositiveIntegerField(default=0)
    group = models.ForeignKey(ErrorGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name='task_runs')
    release = models.CharField(max_length=40, blank=True)

    class Meta:
        indexes = [
            BrinIndex(fields=['ts'], name='diag_task_ts_brin'),
            models.Index(fields=['name', 'ts'], name='diag_task_name_ts'),
            models.Index(fields=['outcome', 'ts'], name='diag_task_outcome_ts'),
            models.Index(fields=['event_id'], name='diag_task_event', condition=models.Q(event_id__isnull=False)),
            models.Index(fields=['key'], name='diag_task_key', condition=~models.Q(key='')),
        ]


class DiagnosticReport(models.Model):
    """An anonymous crash / hang / exit report (iOS MetricKit, Android ApplicationExitInfo + crash handler)."""
    KINDS = ('crash', 'hang', 'anr', 'low_memory', 'exit', 'launch', 'cpu', 'disk_write', 'memory', 'metrics')
    SYMBOLICATE_NONE, SYMBOLICATE_REQUESTED, SYMBOLICATE_DONE, SYMBOLICATE_FAILED = '', 'requested', 'done', 'failed'

    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    occurred_at = models.DateTimeField(null=True, blank=True)
    platform = models.CharField(max_length=12)
    app_version = models.CharField(max_length=32, blank=True)
    build = models.CharField(max_length=32, blank=True)
    os = models.CharField(max_length=48, blank=True)
    model = models.CharField(max_length=48, blank=True)
    kind = models.CharField(max_length=16)
    reason = models.CharField(max_length=200, blank=True)
    summary = models.CharField(max_length=500, blank=True)  # exception type: message (first line)
    signature = models.CharField(max_length=40, db_index=True)  # groups the same problem
    stack = models.TextField(blank=True)  # Android: Java stack trace / ANR thread dump (obfuscated)
    payload = models.JSONField(null=True, blank=True)  # iOS: MetricKit diagnostic JSON
    diag = models.CharField(max_length=8, blank=True)  # the debug code, when sent during a debug session
    bytes = models.IntegerField(default=0)
    retraced = models.TextField(blank=True)  # Android stack after R8 retrace (cached)
    symbolication = models.JSONField(null=True, blank=True)  # iOS: {"<uuid>:<offset>": "symbol"}
    symbolicate_status = models.CharField(max_length=12, blank=True)
    symbolicate_token_hash = models.CharField(max_length=64, blank=True)
    symbolicate_requested_at = models.DateTimeField(null=True, blank=True)
    symbolicate_error = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ['-received_at']


class SymbolFile(models.Model):
    """An Android R8 mapping file for one build, gzip-compressed (uploaded by CI, API-013)."""
    KIND_R8 = 'r8_mapping'

    platform = models.CharField(max_length=12, default='android')
    kind = models.CharField(max_length=16, default=KIND_R8)
    app_version = models.CharField(max_length=32)
    build = models.CharField(max_length=32)
    data = models.BinaryField()  # gzip
    size = models.BigIntegerField()  # uncompressed bytes
    sha256 = models.CharField(max_length=64)
    uploaded_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['platform', 'kind', 'build'], name='diag_symbol_unique_build')]
        ordering = ['-uploaded_at']

    def text(self):
        import gzip
        return gzip.decompress(bytes(self.data)).decode('utf-8', 'replace')


class EndpointTiming(models.Model):
    """Server request timings per hour, method and path template (diagnostics.timing), for p50/p95."""
    hour = models.DateTimeField()
    method = models.CharField(max_length=8)
    route = models.CharField(max_length=160)
    count = models.PositiveIntegerField(default=0)
    client_errors = models.PositiveIntegerField(default=0)  # 4xx
    server_errors = models.PositiveIntegerField(default=0)  # 5xx
    total_ms = models.BigIntegerField(default=0)
    max_ms = models.PositiveIntegerField(default=0)
    hist = models.JSONField(default=list)  # counts per diagnostics.timing.BUCKETS_MS bucket

    class Meta:
        constraints = [models.UniqueConstraint(fields=['hour', 'method', 'route'], name='diag_timing_unique')]


class AnswerReport(models.Model):
    """An attendee reported one Ask Attnd answer (API-033, `POST events/<id>/assistant/reports/`; Google Play's policy
    for AI-generated content). The answer was written on the phone by the on-device model, so the report carries its
    text: staff read it on Diagnostics → Answer reports and mark it reviewed. Kept 180 days (purge.py)."""
    REASONS = ('wrong', 'harmful', 'inappropriate', 'other')
    NEW, REVIEWED = 'new', 'reviewed'
    MAX_ANSWER, MAX_QUESTION, MAX_NOTE = 8000, 2000, 1000

    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    event_id = models.IntegerField(null=True, blank=True)  # no FK: the event may be deleted
    event_name = models.CharField(max_length=200, blank=True)
    platform = models.CharField(max_length=12, blank=True)
    app_version = models.CharField(max_length=32, blank=True)
    device_id = models.CharField(max_length=64, blank=True)  # the app's install id (support; the per-device limit)
    question = models.TextField(blank=True)
    answer = models.TextField()
    reason = models.CharField(max_length=16, blank=True)  # one of REASONS, or '' when the attendee chose none
    note = models.TextField(blank=True)
    # API-037: what the attendee had open when they opened the chat (events/assistant_context.py), checked; {} = none
    context = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, default=NEW)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-received_at']
        indexes = [models.Index(fields=['status', 'received_at'], name='diag_answer_status')]

    def __str__(self):
        return f'Answer report {self.pk} ({self.reason or "no reason"})'
