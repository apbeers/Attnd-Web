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
`log_stats`: the same functions with the same parameters.

### UI: Platform → Logs

Search with filters; Errors (groups, status new / known / fixed); Slow (routes); a request page (spans waterfall,
server lines, app lines around it, the session's neighbours); an event timeline; **Copy for Claude** on every page
(a compact text block with the ids and the lines).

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
| Reading | `diagnostics/query.py`, `manage.py logs` |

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
- **Not built yet**: the browser's `POST /console/log/` endpoint and `attndLog` (comes with the UI explorer), the
  Platform → Logs UI and the MCP tools (they will call `diagnostics/query.py`).

## 8. Privacy (what the policy says)

- Mobile apps: anonymous; error reports with what the app did just before (screen, event, timings), a random code
  that changes monthly; kept up to 90 days; used only to fix problems.
- Console (signed in): we record what you do in the console (pages, changes, requests, errors) with your account,
  for support, security and improving Attnd; kept up to 90 days (your event's change history stays with the event).
