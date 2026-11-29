---
kind: shared-spec
summary: Unified logging, record format v2: the catalogue, envelope, levels, redaction, uploads, storage and how to query.
read-when: logging anything, adding a log event, or reading logs (all three repos)
owns:
  - "diagnostics/log_catalogue.json"
  - "diagnostics/log.py"
  - "diagnostics/capture.py"
  - "diagnostics/context.py"
  - "diagnostics/query.py"
  - "scripts/logging/**"
  - "LOG_EVENTS.md"
---
# Logging (record format v2): how it works, where it is, how to query it

Owner decisions (Nov 29, 2026): one unified logging setup for attnd-web, attnd-ios and attnd-android; production
apps send their errors automatically and **anonymously** (no sign-in, no identifier tied to a person or device);
the web console records what signed-in organizers do, with their account; everything lands in Postgres where staff
(the UI) and Claude Code (`manage.py logs`, the MCP tools) can query it; 300 MB cap on the 1 GB database; alerts go to
a **role** (permission), never to fixed addresses; no scheduled AI review.

## 1. The contract: `diagnostics/log_catalogue.json`

The one source of truth for all three repos:

- `envelope`: every key of a record, its type, whether it is required and **who sets it** (`call` = the call site,
  `catalogue`, `logger`, `process` = once per process, `context` = from the current context).
- `levels`, `sources` (`ios`, `android`, `server`, `browser`), `categories`, `redaction`, `production_upload`.
- `events`: every event name → `category`, default `level`, `required` / `optional` fields, `sources`, `when`.

`scripts/logging/gen.py` generates from it: `LOG_EVENTS.md` (the human catalogue), and with `--ios` / `--android`
the apps' `Attnd/LogCatalogue.generated.swift` / `domain/LogCatalogue.kt` (an enum of every event with its category,
level and fields) plus a copy of the JSON in each app's test resources. **Never edit generated files**; edit the
catalogue, run `python3 scripts/logging/gen.py --ios ../Attnd-iOS --android ../Attnd-Android`, commit all three repos.
`gen.py --check` fails when anything is stale (a test in each repo runs the equivalent).

Adding an event: add it to `events` (name `cat.thing[.detail]`, 2–5 lower-case parts), run gen, use the generated
case. Never rename or reuse a name (old builds keep sending it).

## 2. The record (v2)

A call site gives only **`event`, `msg`, `f`** (fields) and, for errors, **`error`**. Everything else is filled in:

| Group | Keys | Set by |
|-------|------|--------|
| what | `event`, `level` (default from the catalogue), `cat` (from the catalogue), `msg`, `f`, `error {type, code, domain, where, stack[], fingerprint}` | call |
| when | `v` (2), `ts` (UTC ms Z), `mono_ms`, `seq` | logger |
| where | `source`, `env` (`prod`/`dev`), `app`, `build`, `os`, `model`, `state`, `net` | process / context |
| context | `event_id`, `req_id`, `session_id`, `anon_id` (apps), `user_id` (web), `diag`, `screen`, `task` | context |
| upload | `crumb` (a line sent only as context before an error) | logger |

Identity rules:
- **Apps**: never a person. `anon_id` = 16 random hex made on the first launch of each calendar month and kept until
  the month ends (never derived from the device id, never sent with usage counts or anything else). `session_id` =
  16 random hex per launch. No device id, support code or push token in any record.
- **Web**: `user_id` of the signed-in console user (the privacy policy says so). Anonymous visitors: none.

## 3. Each platform: one logger, one context

| | Call | Context | Destination |
|---|---|---|---|
| iOS | `Log.error(.netRequestFailed, "…", ["status": 500])`, `Log.caught(error, .storage, where: "save")` | `LogContext`: process facts, app state (event, screen, state, net), task-local `req_id` | ring buffer → upload |
| Android | `Log.error(LogEvent.NET_REQUEST_FAILED, "…", "status" to 500)`, `Log.caught(e, LogCategory.STORAGE, "save")` | `LogContext`: same, `req_id` as a coroutine context element | ring buffer → upload |
| Server | `log.error('net.request.failed', '…', status=500)`; plus every `logging` WARNING+ line from any logger | `contextvars` set by middleware (request), task runner (task), agent (run) | in-memory queue → Postgres every ~2 s |
| Browser | `attndLog.error('browser.fetch_failed', {...})`; `window.onerror` / unhandled rejections automatically | page data (`user_id`, `event_id`, `screen`) + `req_id` from response headers | `POST /console/log/` |

`caught` logs `error.caught` at **error** level by default (fault for assertions); a handled, expected failure passes
`level: .warning` explicitly. Silent catches fail the lint test in each repo.

## 4. Upload from the apps (`POST /api/v2/diagnostics/logs/`, API-032)

Body (gzip JSON), v2:

```json
{"v": 2, "source": "ios", "env": "prod", "reason": "error", "anon_id": "9f2c41d07a3b5e68", "session_id": "1b7e…",
 "app": "2.0.194", "build": "194", "os": "iOS 27.2", "model": "iPhone18,1",
 "session": "D-7K3QX",
 "entries": [ {record}, … ]}
```

- `reason`: `dev` (dev builds: everything, with their install's debug code in `session`), `debug_mode` (production
  debug mode: everything for 10 minutes, `session` = its code), **`error`** (production: one warning-or-higher record
  plus up to 50 records before it with `crumb: true`; no `session`).
- `anon_id` required for `error`; optional otherwise. At most 20 `error` uploads per `anon_id` per hour and the usual
  per-IP caps (`429` + `Retry-After`).
- v1 bodies (`session` required, records `v: 1`) are still accepted unchanged.
- Each record is validated against the catalogue: unknown events or missing required fields are **stored and flagged**
  (`flags` column), never dropped, so a new app build is never blind; broken records (bad `ts`, level) are rejected.

Crash / ANR / hang reports (`POST diagnostics/reports/`) are unchanged on the wire; the server stores each as a
`fault` record (`event` `lifecycle.crash` / `lifecycle.anr` / `lifecycle.hang`) and groups it like any error.

## 5. Storage (Postgres, app `diagnostics`)

| Table | One row per | Key columns (indexed) | Kept |
|-------|-------------|-----------------------|------|
| `LogRecord` | stored log line, from any source | `ts` (BRIN), `source`, `env`, `level`, `event`, `event_id`, `req_id`, `session_id`, `anon_id`, `user_id`, `diag`, `task`, `group_id`, `release` | error+ 90 d · warning 30 d · info and below 14 d (debug sessions) |
| `RequestLog` | kept request (API + console) | `req_id` (unique), `router_id` (Heroku), `ts`, `route`, `status`, `ms`, `event_id`, `user_id`, `keep` | errors 90 d · slow 30 d · sampled 7 d |
| `Span` | timed step inside a request or task | `req_id` / `task`, `kind` (`anthropic`, `stripe`, `google`, `mailgun`, `apns`, `fcm`, `cloudinary`, `sql`), `ms`, `status`, `cost_usd` | with its request / task |
| `TaskRun` | background task, scheduler step, AI job, Studio run, website check, email batch | `name`, `ts`, `outcome`, `ms`, `event_id`, `group_id` | failed 90 d · ok 14 d |
| `ErrorGroup` | distinct error (fingerprint) | `fingerprint` (unique), `source`, `status` (`new`/`known`/`fixed`), `first_seen`, `last_seen`, `count` | 90 d after last seen |
| `EndpointTiming` | route × hour histogram (every request) | as before | 30 d |

`RequestLog.keep`: `error` (status ≥ 500, or ≥ 400 on the API except 401/404 noise), `slow` (≥ 1 s), `sampled` (2 %),
`diag` (a debug session). Everything else only updates `EndpointTiming`.

**Fingerprint**: source + error type + the top 3 frames of our own code (paths and function names, no line numbers);
without a stack, source + event + `error.domain` + `error.code`. A `fixed` group that occurs again on a newer release
reopens (`new`) and alerts.

**Cap**: the diagnostics tables share 300 MB (`DIAGNOSTICS_MAX_BYTES`). The purge step (below) deletes expired rows,
then, while over the cap, the oldest rows of the lowest value first: debug/info lines → sampled requests → warnings
→ slow requests → errors (groups survive with their counts).

## 6. Purge, alerts

- **Purge** runs inside the existing `run_scheduled_tasks` (Heroku Scheduler, every 10 min; no new schedule): bounded
  batches (5,000 rows per table per run, oldest first by the `ts` index), the cap check by `pg_total_relation_size`,
  `VACUUM` after a large delete. `manage.py logs purge [--dry-run]` runs it by hand.
- **Alerts**: a new error group, a fixed one reopening, or a spike (≥ 10× the group's hourly average and ≥ 20 in an
  hour) emails everyone with the permission **`diagnostics.receive_alerts`** (part of the *Platform admins* role);
  `ADMIN_EMAILS` only when nobody has it. At most one email per group per 6 h. Other internal emails use the same
  rule with their own permissions (`platform_admin.receive_upgrade_requests`, `prospects.receive_claims`,
  `agent.receive_support_messages`, `credit.receive_spend_alerts`): `attnd.recipients.with_perm(codename)`.

## 7. Querying

One query module, **`diagnostics/query.py`**, serves all three readers, so they never disagree.

### `manage.py logs` (Claude Code's main tool; works locally and as a Heroku one-off)

```
logs search  [--event CODE|ID] [--level warning] [--source ios] [--name net.request.failed] [--req ID]
             [--session ID] [--anon ID] [--user EMAIL|ID] [--diag D-XXXXX] [--task NAME] [--text WORDS]
             [--since 2h|2026-11-29T14:00] [--until …] [--limit 200]
logs request REQ_ID          the request, its spans, server lines, the app lines around it (same req_id /
                             session ±2 min), the same session's previous and next requests
logs errors  [--new] [--source S] [--since 7d]      error groups, newest first, with counts
logs error   GROUP_ID        the group + its latest occurrences, each with the 10 lines before it
logs slow    [--route R] [--since 24h]              p50/p95/max per route, example request ids
logs event   CODE [--around "2026-11-29 14:30"] [--minutes 5]   one event's timeline across server and phones
logs session ID | logs diag D-XXXXX | logs tasks [--failed] | logs stats (sizes, counts, cap) | logs purge [--dry-run]
```

`--json` on any command prints JSON lines (the record shape above) for analysis.

### MCP (staff, read-only)

`search_logs`, `get_request`, `list_error_groups`, `get_error_group`, `slow_endpoints`, `event_timeline`,
`log_stats`: the same functions with the same parameters (`mcp_server/logs_tools.py`, appended to
`mcp_server/business.TOOLS`, permission `diagnostics.view_diagnosticsession` = the Staff role). Output is compact and
bounded: records without `v` / `received_at` / `mono_ms` / `seq` / `model` / `state` / `net`, stacks cut to 6 frames
(`frames_cut`), `search_logs` ≤ 200 records (default 50), a request's server and app lines ≤ 200 each, an error group's
occurrences ≤ 10 (default 5), an event timeline ≤ 300 items; a bad filter answers `{"error": …}`. Tests:
`diagnostics/tests_logs_ui.py` (`McpLogToolsTests`).

### UI: Platform → Logs

Search with filters; Errors (groups, status new / known / fixed); Slow (routes); a request page (spans waterfall,
server lines, app lines around it, the session's neighbours); an event timeline; **Copy for Claude** on every page
(a compact text block with the ids and the lines).

Built (Nov 29, 2026; `diagnostics/views_logs.py`, templates `diagnostics/templates/diagnostics/logs/`): the Platform
sub-tab **Logs** (`platform_admin/areas.py`, key `diagnostics`) opens on the search; the Diagnostics tabs are Search ·
Errors · Slow · Event timeline · Tasks · Debug sessions · Crash & hang reports · Endpoint timings · Android mappings.
All staff (`diagnostics.view_diagnosticsession`, 404 otherwise); every page reads `diagnostics/query.py` only.

| Page | URL (`diagnostics:`) | Notes |
|------|----------------------|-------|
| Search | `/console/diagnostics/logs/` (`logs`) | every `records_qs` filter as a field (event code or id, level, source, name, req, session, anon, user = email or id, diag, task, text, since / until), newest first, 50 a page (`console/paging.py`); each row links to its request, session, debug session, event timeline, error group and task |
| Errors | `logs/errors/` (`log_errors`) | groups (status, count, first / last seen, source, releases, affected events from `query.group_events`), ?status / source / since |
| Error group | `logs/errors/<id>/` (`log_error`) | facts, affected events, releases, task runs, the latest occurrences each with its 10 lines before; **Mark new / known / fixed** = `POST logs/errors/<id>/status/` (`log_error_status`, agent write `set_error_group_status`, permission `diagnostics.change_errorgroup` in the Staff role, `errors.set_status`, a History `LogEntry`) |
| Slow | `logs/slow/` (`log_slow`) | `slow_routes`: p50 / p95 / max per route, example request ids; ?since=1h/24h/7d/30d, ?route= |
| Request | `logs/request/<req_id>/` (`log_request`) | the RequestLog facts, a spans waterfall (CSS bars: `--start` / `--width` custom properties, `.waterfall__bar--span`), server lines, app lines around it, previous / next request of the same app session |
| Event timeline | `logs/event/?event=&around=&minutes=` (`log_event`) | records, kept requests and task runs interleaved |
| Session | `logs/session/<session_id or D-code>/` (`log_session`) | an app launch or a debug session (the debug session's own canvas page stays at `s/<code>/`) |
| Tasks | `logs/tasks/` (`log_tasks`), `logs/tasks/<id>/` (`log_task`) | task runs (?failed, ?name, ?event, ?since); one run with its spans (`query.task_run`) and lines |

Every page is a read action in the Ask Attnd registry (`logs_search`, `logs_errors`, `logs_error_group`, `logs_slow`,
`logs_request`, `logs_event_timeline`, `logs_session`, `logs_tasks`, `logs_task_run`; staff only, bespoke in
`docs/web/parity.md`). **Copy for Claude** (`views_logs.copy_text`) puts `data-copy` text on the clipboard: what the page
is, its ids and filters (never an email: a `user` filter shows as "given"), then ≤ 40 lines as
`ts LEVEL source event msg [req_id=… session_id=… event_id=… group_id=… error=Type@where]`, ≤ 8,000 characters. App
text is untrusted: templates escape it and the pages have no scripts of their own.

### Browser capture: `POST /console/log/`

`console/static/console/log.js` (deferred, first of the console's scripts, only for signed-in people; base.html passes
the URL as `data-log-url`) sends `window.onerror` (`browser.error`: message, script path, line, col, the stack's lines
without query strings), unhandled rejections (`browser.rejection`) and same-origin fetches that got no answer or a
5xx (`browser.fetch_failed`: the path as a template, status, the response's `X-Request-Id`, ms), ≤ 30 per page, in
batches every 2 s (and on `pagehide`), with a random 16-hex id per tab as `session_id`; `window.attndLog.error(event,
fields)` logs one by hand. The view (`views_logs.browser_log`, `console:log`, `@signed_in`, ≤ 20 entries and 32 KB
per batch, rate limit `browser_log_user` 60 per 10 min) keeps only the three `browser.*` events and their catalogue
fields (redacted, paths without query), sets `source: browser`, `user_id` from the session, `screen` / `f.page` = the
page's URL name, `event_id` only when the page is one of the person's events, `os` = "Chrome on Mac"
(`console.user_sessions.describe`), and stores it through `log.build` + `capture.store_record` (grouped like any error).
Never page text or form values. Tests: `BrowserCaptureTests`.

## 7b. The server's implementation (attnd-web, Nov 29, 2026)

| Piece | Where |
|-------|-------|
| Context (`contextvars`): process facts + the current scope (req_id, router_id, user_id, event_id, screen, diag, task) | `diagnostics/context.py` |
| The facade: `log.debug/info/notice/warning/error/fault(event, msg, error=None, **f)`, `log.caught(exc, cat, where=, level=)`, `log.span(kind, op)`, `log.task_run(name, key)` | `diagnostics/log.py` |
| Capture: queue → background writer (~2 s, flushed at exit), `CaptureHandler` on the root logger (and `scrape`, `attnd.csp`, `attnd.agent`, `django.request`) at WARNING | `diagnostics/capture.py` |
| Request log + RequestLog, database time, `db.slow` | `diagnostics/middleware.py` (`RequestLogMiddleware` first, `UserContextMiddleware` after auth), `diagnostics/db_watch.py` |
| Fingerprints, groups, alerts | `diagnostics/errors.py`, `attnd/recipients.py` |
| v2 uploads, crash reports → fault records | `diagnostics/ingest.py`, `records.clean_entry_v2` |
| Purge + cap | `diagnostics/purge.py` |
| Reading | `diagnostics/query.py`, `manage.py logs`, Platform → Logs (`diagnostics/views_logs.py`), MCP (`mcp_server/logs_tools.py`) |

- `settings.DIAGNOSTICS_CAPTURE`: `thread` (default), `sync` (written at once), `off` (nothing stored; the default in
  tests, so query counts don't change; the logging tests turn on `sync`).
- **What a server record is stored with**: info and above always; debug / trace records (e.g. every `ext.call`) and
  spans wait in their request's or task's buffer: stored with a kept request (and the `server.request` line), with
  every task run (spans) and a failed task (its debug lines); outside any scope spans are stored, debug lines dropped.
  Over the cap only error and fault records are stored.
- **Tasks** (`TaskRun.name` · context `task`): `scheduler:<step>` (every step of `run_scheduled_tasks`), `ingest` ·
  `ingest:<job>`, `agent:run` / `agent:resume` · `agent:<run>`, `studio:run` · `studio:<run>`, `task:<function>` ·
  `task:<id>` (django.tasks queue).
- **Spans** (`Span.kind`): `anthropic` (attnd/claude.py `traced`: every Claude call incl. Ask Attnd and Studio,
  tokens, cost, request id), `openai` (Studio's Responses API and images), `stripe`, `google`, `apns` / `fcm` (one span
  per send with delivered / failed counts), `mailgun` (SMTP send), `sql` (slow queries). Cloudinary is not
  instrumented yet (uploads go through the storage backend).
- **router_id**: the X-Request-Id the router delivered, stored when it differs from the req_id the server used (a value
  that isn't a valid request id gets a new one). Every response but static files carries `X-Request-Id`.
- **process facts**: `app` = HEROKU_SLUG_COMMIT (short), `build` = HEROKU_RELEASE_VERSION; both need Heroku's
  `runtime-dyno-metadata` lab on the app. `release` (what reopening compares) = build, else the sha.
- **Columns vs the record**: `LogRecord.name` = `event` (`event` would read like the event FK), `fields` = `f`,
  `session_key` = `session_id` (`session_id` is the debug session's FK column), `app_version` = `app`.
- **Retention below warning** keeps the debug session's reason: dev builds 7 days, everything else 14. Spans 30 days,
  ok / skipped task runs 14, error groups 90 days after last seen. Cap tiers (lowest value first): debug / info lines →
  sampled and debug-session requests → spans → ok tasks → warnings → slow requests → errors → error requests → failed
  tasks → crash reports.
- **Crash reports**: kinds `crash`, `anr`, `hang` become `lifecycle.crash` / `lifecycle.anr` / `lifecycle.hang` fault
  records (in the catalogue); other report kinds (exit, low_memory, metrics…) stay reports only. Android frames of
  `com.arcu.attnd` and iOS frames of the `Attnd` binary count as own code.
- **Redaction**: `has_*` keys (catalogue `redaction.flag_prefixes`) are kept only when their value is true / false.
- **Reading side** (Nov 29, 2026): Platform → Logs, the MCP log tools and the browser's `POST /console/log/` (§7).

## 8. Privacy (what the policy says)

- Mobile apps: anonymous; error reports with what the app did just before (screen, event, timings), a random code
  that changes monthly; kept up to 90 days; used only to fix problems.
- Console (signed in): we record what you do in the console (pages, changes, requests, errors) with your account,
  for support, security and improving Attnd; kept up to 90 days (your event's change history stays with the event).
