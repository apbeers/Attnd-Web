---
kind: reference
summary: The server side of unified logging: the logger and capture, request log, uploads, storage and purge, error groups, symbols and retrace, the staff panel and Logs explorer, the browser capture.
read-when: changing diagnostics uploads, storage, retention, symbols or the staff diagnostics pages
owns:
  - "diagnostics/**"
  - "scripts/logging/**"
  - "LOG_EVENTS.md"
shared:
  - shared/logging.md
---
# Diagnostics (server side)

The rules every source follows (catalogue, record, redaction, uploads, retention, fingerprints, reading) are in
[`docs/shared/logging.md`](../shared/logging.md); `LOG_EVENTS.md` is the generated human catalogue. This doc is how
attnd-web implements them. App logs, crash reports and server timings are for staff only; nothing here is
organizer-facing.

## The pieces

| Piece | Where |
|-------|-------|
| The contract and its generator | `diagnostics/log_catalogue.json`, `scripts/logging/gen.py` (`scripts/logging/catalogue_from_md.py` made the first JSON from the old markdown catalogue) |
| Context (`contextvars`): process facts + the current scope (req_id, router_id, user_id, event_id, screen, diag, task) | `diagnostics/context.py` |
| The facade: `log.trace/debug/info/notice/warning/error/fault(event, msg, error=None, **f)`, `log.caught(exc, cat, where=, level=)`, `log.span(kind, op)`, `log.task_run(name, key)` | `diagnostics/log.py` |
| Capture: queue → background writer (~2 s, flushed at exit), `CaptureHandler` on the root logger (and `scrape`, `attnd.csp`, `attnd.agent`, `django.request`) at WARNING | `diagnostics/capture.py` |
| Request log, RequestLog, database time, `db.slow` | `diagnostics/middleware.py` (`RequestLogMiddleware` first, `UserContextMiddleware` after auth), `diagnostics/db_watch.py`, `diagnostics/timing.py` |
| Redaction, record validation | `diagnostics/records.py` (`scrub`, `redact_text`, `clean_entry_v2`, `clean_entry` for v1) |
| Fingerprints, groups, alerts | `diagnostics/errors.py`, `attnd/recipients.py` |
| Uploads and crash reports | `diagnostics/api.py`, `diagnostics/ingest.py` |
| Purge and the cap | `diagnostics/purge.py`, `diagnostics/storage.py` |
| Reading | `diagnostics/query.py`, `manage.py logs`, Platform → Logs (`diagnostics/views_logs.py`), MCP and the chat (`diagnostics/reads.py`) |
| The older panel: debug sessions, reports, endpoints, symbols | `diagnostics/views.py`, `diagnostics/symbolicate.py`, `diagnostics/retrace.py`, `diagnostics/summary.py` |

## Server logging

- Each record is printed as one Python log line (logger `attnd.log`, Heroku's log) and stored by `capture`. Messages
  go through `records.redact_text`, fields through `records.scrub`.
- `settings.DIAGNOSTICS_CAPTURE`: `thread` (default), `sync` (written at once), `off` (nothing stored; the default in
  tests, so query counts don't change; the logging tests turn on `sync`).
- **What a server record is stored with**: info and above always; debug / trace records (e.g. every `ext.call`) and
  spans wait in their request's or task's buffer: stored with a kept request (and the `server.request` line), with
  every task run (spans) and a failed task (its debug lines); outside any scope spans are stored, debug lines dropped.
  Over the cap only error and fault records are stored. The capture never records its own logger
  (`diagnostics.capture`), so the purge and the writer can't log about themselves into the tables.
- **Tasks** (`TaskRun.name` · context `task`): `scheduler:<step>` (every step of `run_scheduled_tasks`), `ingest` ·
  `ingest:<job>`, `agent:run` / `agent:resume` · `agent:<run>`, `studio:run` · `studio:<run>`, `task:<function>` ·
  `task:<id>` (django.tasks queue), `prospects:discover` · `prospects:<run>`. `task_run` also writes the job's
  `background.JobRun` at its start and end (Platform → Jobs; [background-work](background-work.md) → Job runs).
  A task that catches its own failure calls `handle.fail(detail, code=…, exc=…)`: with `exc` the run's error carries
  that exception's stack (grouped by where it was raised), else `code` goes into the `TaskFailed` error, whose group
  is the task name + code (an AI import's failures: `scrape.jobs.failure_code`, one group per kind of failure).
- **Spans** (`Span.kind`): `anthropic` (`attnd/claude.py` `traced`: every Claude call incl. Ask Attnd and Studio,
  tokens, cost, request id), `openai` (Studio's Responses API and images), `stripe`, `google`, `apns` / `fcm` (one span
  per send with delivered / failed counts), `mailgun` (SMTP send), `sql` (slow queries), `http`. Cloudinary is not
  instrumented (uploads go through the storage backend). A failed span is a warning.
- **Process facts**: `app` = the git sha (HEROKU_SLUG_COMMIT, 12 characters), `build` = HEROKU_RELEASE_VERSION (both
  need Heroku's `runtime-dyno-metadata` lab on the app), `os` = the Python version, `model` = the dyno, `env` = `prod`
  when SITE_URL is `https://attnd.app`. `release` (what reopening compares) = build, else the sha.

## Request log

- `RequestLogMiddleware` (first in `MIDDLEWARE`, everything but static files, media and icons): takes the app's
  `X-Request-Id` when it is a valid request id (else a new 16-hex id; `router_id` keeps the router's value when it
  differs), returns it in every response's `X-Request-Id`, and opens the request's log scope; `process_view` adds
  `screen` (the URL name) and `event_id`, `UserContextMiddleware` the signed-in user's id.
- Every `/api/` request is one JSON line on logger `attnd.request` (`type`, method, path *template* with `{id}`,
  status, ms, `req_id`, `diag`, platform; never the query string). API and console requests feed `EndpointTiming`
  (`timing.py`, in memory, flushed once a minute; `DIAGNOSTICS_TIMING` is off in tests unless a test turns it on).
- **Kept requests** (`RequestLog.keep`): `error` (status ≥ 500, or ≥ 400 on the API except 401 / 404), `slow`
  (≥ 1 s), `diag` (a debug session), `sampled` (2 %, `DIAGNOSTICS_REQUEST_SAMPLE`); a kept request stores its
  `server.request` record and its buffered lines. Everything else only updates `EndpointTiming`. CI keys are never kept.
- With `X-Diag-Session` on an API request that passed authentication (`request.api_authenticated`, set by
  `ApiKeyRequired`), not a CI key and not the uploads themselves, the line is also stored in that debug session as
  `server.request` (category `server`, made before the session's first upload if needed), unless over the cap.

## Uploads (`diagnostics/api.py`, `ingest.py`, `records.py`)

The two app uploads are v2 API views (`events/apis_v2.py`: the API's `ApiKeyRequired` with `ci_scope =
'diagnostics'`), which read through `diagnostics.ingest` and answer refusals with `diagnostics.api.refused`;
`diagnostics/api.py` keeps the symbol uploads and the symbolicate callback (the static / CI key checks are
`attnd/api_keys.py`). The staff pages and the log queries read events only through `diagnostics/hooks.py` (event names
and codes, ids for a code, "may this person edit it", the API-014 performance table, the Apple Music counters), which
`events` provides from its `AppConfig.ready`: diagnostics is in the kit and never imports events.

- `POST /api/v2/diagnostics/logs/` (`DiagnosticLogsV2`): v2 bodies by `reason` (`ingest_logs_v2`), v1 bodies
  unchanged (`ingest_logs`, `clean_entry`). `dev` / `debug_mode` records are stored in their `DiagnosticSession`
  (keyed only by the debug code, made on the first upload; platform, reason, app/build/os/model, counts, bytes, the
  last event); `error` records have no session. Records older than the session's retention (dev 7 days, debug mode
  14) or 30 days for error uploads are rejected.
- Limits: body 256 KB as sent / 2 MB decompressed (`read_json`, a bounded `gunzip` against zip bombs), 500 entries
  (51 for `error`), 20,000 entries per session per 10 minutes (`DIAGNOSTICS_SESSION_MAX_ENTRIES`,
  `DIAGNOSTICS_SESSION_WINDOW`), `RATE_LIMITS['diagnostics_ip']` 600 per 10 min, `diagnostics_anon` 20 error uploads
  per `anon_id` per hour, and the storage cap (`429` + `Retry-After: 3600`). Answer: `{"status": "ok", "accepted",
  "rejected"}`. CI keys get the same answer and nothing is stored.
- `POST /api/v2/diagnostics/reports/` (`DiagnosticReportsV2`, `diagnostics_reports_ip` 60 per hour): ≤ 20 reports,
  each ≤ 256 KB (stack ≤ 128 KB), stored as `DiagnosticReport` with a `signature` (kind, exception type and the top 4
  frames) that groups the panel's report list, and `crash` / `anr` / `hang` also as a fault record (`fault_row`).
- Every record at error or above that isn't a crumb goes through `errors.assign` (its group, counts, alerts).

## Storage (`models.py`)

| Table | One row per | Indexed | Kept |
|-------|-------------|---------|------|
| `LogRecord` | stored log line, any source | `ts` and `received_at` (BRIN), (session, ts), level, cat, name, (source, level), env, a pg_trgm GIN on `UPPER(msg)`; partial indexes on `req_id`, `session_key`, `anon_id`, `diag`, `task`, `release`, `event_id`, `user_id` | error+ 90 d · warning 30 d · below: dev 7 d, else 14 d |
| `RequestLog` | kept request (API + console) | `req_id` (unique), `ts` (BRIN), (route, ts), status, (keep, ts), `event_id`, `user_id`, `router_id` | errors 90 d · slow 30 d · sampled and diag 7 d |
| `Span` | timed step in a request or task | `ts` (BRIN), `req_id`, `task_run`, (kind, ts) | 30 d |
| `TaskRun` | task, scheduler step, AI job, Studio or agent run | `ts` (BRIN), (name, ts), (outcome, ts), `event_id`, `key` | failed 90 d · ok / skipped 14 d |
| `ErrorGroup` | distinct error (fingerprint) | `fingerprint` (unique), last seen, (status, last seen) | 90 d after last seen |
| `DiagnosticSession` | debug code (a debug-mode session or a dev install) | `code` (unique), `last_entry_at` | until its records are gone |
| `DiagnosticReport` | crash / hang / exit report | `received_at`, `signature` | 30 d |
| `SymbolFile` | Android R8 mapping (gzip) per build | (platform, kind, build) unique | the newest 20 (`DIAGNOSTICS_MAX_SYMBOL_FILES`) |
| `EndpointTiming` | route × method × hour histogram | (hour, method, route) unique | 30 d |
| `AnswerReport` | Ask Attnd answer an attendee reported (API-033) | `received_at`, (status, received_at) | 180 d |

- **Columns vs the record**: `LogRecord.name` = `event` (`event` would read like the event FK), `fields` = `f`,
  `session_key` = `session_id` (`session_id` is the debug session's FK column), `app_version` = `app`; `flags` holds
  the catalogue problems (`unknown_event`, `unknown_category`, `missing:<field>`); `group` links its `ErrorGroup`.
  The pg_trgm extension comes from migration 0001 (needs `django.contrib.postgres`).
- `storage.used_bytes()` = `pg_total_relation_size` of every diagnostics table but the mappings, cached 60 s per
  process, so uploads can check it on every request; the cap is `DIAGNOSTICS_MAX_BYTES` (`DIAGNOSTICS_MAX_MB`, 300).

## Purge and the cap (`purge.py`)

Runs inside `run_scheduled_tasks` (Heroku Scheduler, every 10 minutes), and by hand with `manage.py logs purge
[--dry-run]` (or `manage.py purge_diagnostics`). Every step is idempotent and cheap when there is nothing to do.

- Retention as in the table, in bounded batches: at most 5,000 rows per table per kind per run
  (`DIAGNOSTICS_PURGE_BATCH`), oldest first; `DIAGNOSTICS_LEVEL_DAYS` and `DIAGNOSTICS_RETENTION_DAYS` (`dev` 7,
  `debug_mode` 14) set the log record days. Debug sessions with nothing left go too. Job runs
  (`background.JobRun`, Platform → Jobs) go 90 days after they started (`JOB_RUN_DAYS`).
- Over the cap: the oldest rows of the lowest tier go first until the estimate (measured size ÷ rows) is under 80 %
  of the cap, at most 100,000 rows a run. Tiers: debug / info lines → sampled and debug-session requests → spans →
  ok tasks → warnings → slow requests → errors → error requests → failed tasks → crash reports. Then `VACUUM FULL`
  (outside a transaction only, i.e. not in tests; `DIAGNOSTICS_VACUUM_FULL`) so the measured size drops.

## Error groups and alerts (`errors.py`)

- `errors.from_exception` builds the server's `error` object (type with its module, domain, first line of the message,
  `where` = the first own frame, frames innermost first with `own`). `fingerprint` and `assign` follow the shared rule;
  `set_status` marks a group (`fixed` keeps the release it was fixed in).
- Alerts are staff alerts of kind `error` ([emails](emails.md) → Staff alerts: `staff_alerts.send`), so they go to
  everyone given `diagnostics.receive_alerts` (not superusers for being one; `ADMIN_EMAILS` when nobody has it) plus every address in
  `STAFF_ALERT_EMAILS` (both apps: `andrew@attnd.app`, so Duet can read them), each address once, unless
  `STAFF_ALERTS_OFF` names `error`; one per group per 6 h (`alerted_at`).
- **The alert's reference**: `ATTND-ERR-<ENV>-<group id>-<log record id>` (`errors.reference`; e.g.
  `ATTND-ERR-DEV-42-918273`; ENV is the sending server's, PROD or DEV), at the end of the subject (`[Attnd dev] New
  error: <title> [ATTND-ERR-DEV-42-918273]`) and in the body's details with the occurrence's request id, app session,
  task and event. The record is the occurrence that set the alert off: the writers pass it along
  (`capture._write`, `ingest._rows`: `(group, reason, row)`, its id set by `bulk_create`); without one, the group's
  newest record. `errors.parse_reference` reads one back from any text (case-insensitive; the env and the record are
  optional: `ATTND-ERR-42` is the group).
- **The alert's link** (the email's button): `SITE_URL` + `/console/diagnostics/logs/errors/<group id>/?ref=<reference>#ref`,
  the error group page with that occurrence first (staff only, sign-in and 2FA as every Logs page); the body also
  names `python manage.py logs ref <reference>` and the Heroku app (`attnd-web` / `attnd-dev`). Other internal emails use the same helper with their own permissions
  (`platform_admin.receive_upgrade_requests`, `prospects.receive_claims`, `agent.receive_support_messages`,
  `credit.receive_spend_alerts`), all in the *Platform admins* role.

## Reading

### `manage.py logs`

The commands are in the shared doc (§7); `logs ref ATTND-ERR-…` (`query.by_reference`) reads an alert's reference: the
group, then that occurrence with the 10 lines before and after it in its context and the command for its request
(a reference from the other server answers which Heroku app to ask). Text output is one line per record (`ts LEVEL source event msg !error
(crumb) ids fields flags`); `--json` prints the records. `logs error --mark fixed --release v240` sets a group's status.

### MCP and the chat (staff, read-only)

`search_logs`, `get_request`, `list_error_groups`, `get_error_group` (by `group_id`, or `ref` = an alert's reference:
then also `occurrence`, that record with the 10 lines before and after it), `slow_endpoints`, `event_timeline`,
`log_stats`: the same query functions with the same parameters (`diagnostics/reads.py`, function reads declared with
`@capability`, [capabilities](capabilities.md); permission `diagnostics.view_diagnosticsession` = the Staff role; in the
chat deferred tools it finds with tool search). Output is compact and
bounded: records without `v` / `received_at` / `mono_ms` / `seq` / `model` / `state` / `net`, stacks cut to 6 frames
(`frames_cut`), `search_logs` ≤ 200 records (default 50), a request's server and app lines ≤ 200 each, an error group's
occurrences ≤ 10 (default 5), an event timeline ≤ 300 items; a bad filter answers `{"error": …}`. Tests:
`diagnostics/tests_logs_ui.py` (`McpLogToolsTests`).

### Platform → Logs

`diagnostics/views_logs.py`, templates `diagnostics/templates/diagnostics/logs/`: the Platform sub-tab **Logs**
(`platform_admin/areas.py`, key `diagnostics`) opens on the search; the Diagnostics tabs are Search · Errors · Slow ·
Event timeline · Tasks · Debug sessions · Crash & hang reports · Endpoint timings · Android mappings. All staff
(`diagnostics.view_diagnosticsession`, 404 otherwise; the console's 2FA middleware applies); every page reads
`diagnostics/query.py` only.

| Page | URL (`diagnostics:`) | Notes |
|------|----------------------|-------|
| Search | `/console/diagnostics/logs/` (`logs`) | every `records_qs` filter as a field (event code or id, level, source, name, req, session, anon, user = email or id, diag, task, text, since / until), newest first, 50 a page (`console/paging.py`); each row links to its request, session, debug session, event timeline, error group and task. An alert's reference in the **Error reference** field (`?ref=`) or typed as text redirects to its occurrence; the results are the `log_search` component (`console/components/catalog_staff.py`; as a chat / MCP card with no rows, the last day's warnings and errors, 30 at most) |
| Errors | `logs/errors/` (`log_errors`) | groups (status, count, first / last seen, source, releases, affected events from `query.group_events`), ?status / source / since |
| Error group | `logs/errors/<id>/` (`log_error`) | facts and the status buttons are the `error_group` component (`console/components/catalog_staff.py`; also a chat / MCP card, with no ids the 20 newest not fixed); with `?ref=<reference>` (the alert's link) that occurrence first (`#ref`): the 10 lines before, the error highlighted (`.log-row--current`), the 10 after, a link to its request, and the reference in Copy for Claude (a reference to another group, another server or a purged record says so); affected events, releases, task runs, the latest occurrences each with its 10 lines before; **Mark new / known / fixed** = `POST logs/errors/<id>/status/` (`log_error_status`, agent write `set_error_group_status`, permission `diagnostics.change_errorgroup` in the Staff role, `errors.set_status`, a History `LogEntry`) |
| Slow | `logs/slow/` (`log_slow`) | `slow_routes`: p50 / p95 / max per route, example request ids; ?since=1h/24h/7d/30d, ?route= |
| Request | `logs/request/<req_id>/` (`log_request`) | the RequestLog facts, a spans waterfall (CSS bars: `--start` / `--width` custom properties, `.waterfall__bar--span`), server lines, app lines around it (same req_id / session ±2 min), previous / next request of the same app session |
| Event timeline | `logs/event/?event=&around=&minutes=` (`log_event`) | records, kept requests and task runs interleaved |
| Session | `logs/session/<session_id or D-code>/` (`log_session`) | an app launch or a debug session (the debug session's own canvas page stays at `s/<code>/`) |
| Tasks | `logs/tasks/` (`log_tasks`), `logs/tasks/<id>/` (`log_task`) | task runs (?failed, ?name, ?event, ?since); one run with its spans (`query.task_run`) and lines |

Every page is a read action in the Ask Attnd registry (`logs_search`, `logs_errors`, `logs_error_group`, `logs_slow`,
`logs_request`, `logs_event_timeline`, `logs_session`, `logs_tasks`, `logs_task_run`; staff only, bespoke in
`docs/web/parity.md`). **Copy for Claude** (`views_logs.copy_text`) puts `data-copy` text on the clipboard: what the
page is, its ids and filters (never an email: a `user` filter shows as "given"), then ≤ 40 lines as
`ts LEVEL source event msg [req_id=… session_id=… event_id=… group_id=… error=Type@where]`, ≤ 8,000 characters. App
text is untrusted: templates escape it and the pages have no scripts of their own.

### The older panel (`views.py`, `templates/diagnostics/`, `static/diagnostics/diagnostics.js`)

`/console/diagnostics/` (`overview`: debug sessions list and search, the API-014 performance buckets from
`events/usage.py` `PERF_METRICS`), a debug session page `s/<code>/` (summaries, canvas lanes timeline, filters, entry
list, network waterfall, server lines joined by `req_id`, `.jsonl` export, delete), crash reports grouped by
signature (`reports/`, one report with retrace or Symbolicate), endpoint p50 / p95 (`endpoints/`), Android mappings
with paste-and-retrace (`symbols/`), Ask Attnd answer reports (`answers/`, below). The JS only uses `textContent`; no
inline scripts.

### Ask Attnd answer reports (API-033, `answer_reports.py`)

"Report this answer" in the apps' assistant chat (Google Play's policy for AI-generated content) posts
`events/<id>/assistant/reports/` (`events/apis_v2.AnswerReportV2`: the v2 auth, `answer_report_ip` 30 / hour per
network and `answer_report_device` 10 / hour per device id, `429` with `Retry-After`; a CI key or a `ci-` device is
answered and nothing is stored). An optional `context` (API-037: what the chat was opened from) is checked against
the event by `events.assistant_context.clean` and shown as "Chat opened from: …" (`answer_reports.describe`).
`answer_reports.receive` cuts the text to its caps (answer 8,000, question 2,000,
note 1,000 characters), stores an unknown `reason` as `other`, and refuses only a missing answer (`400`). The answer
was written on the phone, so the report is the only copy the server has: it keeps the app's install id (`device_id`)
for support and the per-device limit. Staff read them on **Diagnostics → Answer reports** (`answers/`, New by
default; reads `diagnostics_answer_reports`, `diagnostics_answer_report`) and mark one reviewed or new again
(`review_answer_report`, `reopen_answer_report`, never ask). Each report fires the staff alert `answer_report`, at
most once an hour per event. Kept 180 days.

## Symbols

- **Android**: CI uploads R8's `mapping.txt` to `POST /api/diagnostics/symbols/?platform=android&version=…&build=…`
  (plain or gzip, ≤ 25 MB compressed / 200 MB; a CI key, or the static key where enabled; the same build again
  replaces it). `retrace.py` is a pure-Python R8 retrace (line ranges, inline chains, ambiguous frames with `<OR>`,
  exception class names), applied automatically to Android reports of a build with a mapping.
- **iOS**: the report page's **Symbolicate** dispatches `symbolicate.yml` in Attnd-iOS through the GitHub REST API
  (`GITHUB_SYMBOLICATE_TOKEN`, SETUP.md step 14) with a one-time token (2 h, SHA-256 stored); the workflow reads the
  frames from and posts symbols to `/api/diagnostics/symbolicate/<id>/` (`symbolicate.py`).

## Browser capture: `POST /console/log/`

`console/static/console/log.js` (deferred, first of the console's scripts, only for signed-in people; base.html passes
the URL as `data-log-url`) sends `window.onerror` (`browser.error`: message, script path, line, col, the stack's lines
without query strings), unhandled rejections (`browser.rejection`) and same-origin fetches that got no answer or a
5xx (`browser.fetch_failed`: the path as a template, status, the response's `X-Request-Id`, ms), ≤ 30 per page, in
batches every 2 s (and on `pagehide`), with a random 16-hex id per tab as `session_id`; `window.attndLog.error(event,
fields)` logs one by hand. The view (`views_logs.browser_log`, `console:log`, `@signed_in`, ≤ 20 entries and 32 KB
per batch, rate limit `browser_log_user` 60 per 10 min) keeps only the three `browser.*` events and their catalogue
fields (redacted, paths without query), sets `source: browser`, `user_id` from the session, `screen` / `f.page` = the
page's URL name, `event_id` only when the page is one of the person's events, `os` = "Chrome on Mac"
(`attnd.user_agents.describe`), and stores it through `log.build` + `capture.store_record` (grouped like any error).
Never page text or form values. Tests: `BrowserCaptureTests`.

## Tests

`diagnostics/tests_logging.py` (`RedactionTests`, `ContextTests`, `CaptureTests`, `RequestMiddlewareTests`,
`UploadV2Tests`, `ErrorGroupTests`, `PurgeV2Tests`, `QueryAndCommandTests`), `diagnostics/tests_logs_ui.py`
(`PageTests`, `QueryAdditionTests`, `McpLogToolsTests`, `BrowserCaptureTests`), `diagnostics/tests.py` (the panel,
v1 uploads, reports, symbols, retrace).
