---
kind: reference
summary: App log uploads, crash reports, request log, symbols and retrace, the staff panel and Logs explorer.
read-when: changing diagnostics uploads, storage, retention, symbols or the staff diagnostics pages
owns:
  - "diagnostics/**"
shared:
  - shared/logging.md
---
# Diagnostics (server side)

## Diagnostics (API-013, API-014)

App logs, crash reports and server timings for staff; nothing organizer-facing. The shared record format and every
event name the apps may log are in **`LOG_EVENTS.md`** (add a row there before an app logs a new name).
- **Unified logging, record v2** (Nov 29, 2026; the spec and the server's implementation: **`docs/shared/logging.md`**, the
  contract `diagnostics/log_catalogue.json`): one `LogRecord` table for every source (server, ios, android, browser;
  was `DiagnosticEntry`), plus `RequestLog` (kept requests: errors, ≥ 1 s, 2 % sampled, debug sessions), `Span`
  (Anthropic, OpenAI, Stripe, Google, APNs, FCM, Mailgun, slow SQL), `TaskRun` (scheduler steps, AI jobs, Ask Attnd
  and Studio runs, django.tasks) and `ErrorGroup` (fingerprints, new / known / fixed, alerts to
  `diagnostics.receive_alerts`). Server code logs with `from diagnostics import log; log.error('event.name', 'msg',
  field=…)` / `log.caught(exc, 'cat', where=…)` / `log.span(kind, op)` / `log.task_run(name)`; every Python warning or
  above is captured too (`diagnostics.capture`, a background writer; `DIAGNOSTICS_CAPTURE=off` in tests, the logging
  tests use `sync`). Query with **`manage.py logs search|request|errors|error|slow|event|session|diag|tasks|stats|purge`**
  (`--json`), all on `diagnostics/query.py`. Internal emails go to a permission (`attnd.recipients.with_perm`, the
  Platform admins role; `ADMIN_EMAILS` only when nobody has it). Purge + the 300 MB cap run in `run_scheduled_tasks`.
  Tests: `diagnostics/tests_logging.py`. **Reading** (docs/shared/logging.md §7, all on `query.py`): Platform → **Logs**
  (`diagnostics/views_logs.py`, `/console/diagnostics/logs/`: search, errors (mark known / fixed:
  `set_error_group_status`, `diagnostics.change_errorgroup`), slow, request (spans waterfall), event timeline,
  sessions, tasks; **Copy for Claude** on every page), the staff MCP tools `search_logs`, `get_request`,
  `list_error_groups`, `get_error_group`, `slow_endpoints`, `event_timeline`, `log_stats` (`mcp_server/logs_tools.py`)
  and the browser's own capture (`console/static/console/log.js` → `POST /console/log/`, signed in, rate limited,
  `browser.*` events only). Tests: `diagnostics/tests_logs_ui.py`.
- **Uploads** (`diagnostics/api.py`, `ingest.py`, `records.py`): `POST /api/v2/diagnostics/logs/` (a debug session's
  gzip JSON batch: ≤ 500 entries, ≤ 256 KB sent / 2 MB decompressed; each record validated on its own and scrubbed
  again server-side) and `POST /api/v2/diagnostics/reports/` (anonymous crash/hang/ANR/exit reports). A session is
  keyed only by its debug code `D-XXXXX` (Crockford base32), never a device id. Caps: 20,000 entries per session per
  10 min, uploads per IP (`RATE_LIMITS['diagnostics_ip']`, `diagnostics_reports_ip`) and the storage cap, all `429` +
  `Retry-After`. CI keys get the normal answer and nothing is stored.
- **Storage** (`models.py`): `DiagnosticSession`, `DiagnosticEntry` (indexes session+ts, level, cat, name, a pg_trgm
  GIN on `UPPER(msg)`, BRIN on `received_at`; needs `django.contrib.postgres` and the `pg_trgm` extension from
  migration 0001), `DiagnosticReport`, `SymbolFile` (gzip R8 mappings, newest 20), `EndpointTiming` (hourly
  histograms). `storage.used_bytes()` = `pg_total_relation_size` of the three log tables, cached 60 s.
- **Retention** (`purge.py`, every `run_scheduled_tasks` run, also `manage.py purge_diagnostics`): entries from dev
  builds 7 days, debug mode 14 days (`DIAGNOSTICS_RETENTION_DAYS`), reports and timings 30 days; above
  `DIAGNOSTICS_MAX_BYTES` (250 MB of the 1 GB essential-0 database) the oldest sessions go first, then `VACUUM FULL`
  so the measured size drops (skipped inside transactions, i.e. tests).
- **Request log** (`middleware.py`, first in `MIDDLEWARE`): one JSON line per `/api/` request on logger
  `attnd.request` (method, path *template* with `{id}`, status, ms, `req_id`, `diag`, platform; never the query
  string), `X-Request-Id` echoed or made; with `X-Diag-Session` on an authenticated, non-CI request (not the uploads
  themselves) the line is also stored in that session as `server.request` (category `server`). `ApiKeyRequired` sets
  `request.api_authenticated`. Timings go to `timing.py` (in memory, flushed once a minute; `DIAGNOSTICS_TIMING`
  is off in tests unless a test turns it on).
- **Symbols:** Android CI uploads `mapping.txt` to `POST /api/diagnostics/symbols/` (CI key, or the static key where
  enabled); `retrace.py` is a pure-Python R8 retrace (line ranges, inline chains, ambiguous frames with `<OR>`,
  exception class names), applied automatically to Android reports of a build with a mapping. iOS: the panel's
  **Symbolicate** dispatches `symbolicate.yml` in Attnd-iOS through the GitHub REST API (`GITHUB_SYMBOLICATE_TOKEN`,
  SETUP.md step 14) with a one-time token (2 h, SHA-256 stored); the workflow reads the frames from and posts
  symbols to `/api/diagnostics/symbolicate/<id>/` (`symbolicate.py`).
- **Panel** (`views.py`, `templates/diagnostics/`, `static/diagnostics/diagnostics.js`): `/console/diagnostics/`
  (`is_staff` or superuser, else 404; the console's 2FA middleware applies; a Platform sub-tab). Sessions
  list + search, session page (summaries, canvas lanes timeline, filters, entry list, network waterfall, server lines
  joined by `req_id`, `.jsonl` export, delete), reports grouped by signature, endpoint p50/p95 table, Android mappings
  with paste-and-retrace, API-014 performance buckets. App text is untrusted: templates escape it, the JS only uses
  `textContent`; no inline scripts.
- **API-014:** `perf_*` usage metrics with bucket details (`events/usage.py` `PERF_METRICS`); not interactions.
