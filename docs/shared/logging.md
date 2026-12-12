---
kind: shared-spec
summary: Unified logging, record format v2: the catalogue, envelope, levels per build, redaction, request ids, debug mode, uploads, crash reports, perf counts, how to read logs.
read-when: logging anything, adding a log event, or reading logs (all three repos)
owns:
---
# Logging (record format v2)

One logging setup for attnd-web, attnd-ios and attnd-android. Four sources write the same record: `ios`, `android`,
`server` and `browser` (the organizer console). Production apps send their errors automatically and **anonymously**
(no sign-in, nothing tied to a person or a device); the console records what signed-in organizers do, with their
account; everything lands in Postgres, where staff (Platform → Logs) and Claude Code (`manage.py logs`, the MCP log
tools) read it. How each piece is built: the server in [`docs/web/diagnostics.md`](../web/diagnostics.md), iOS in
`../Attnd-iOS/docs/logging.md`, Android in `../Attnd-Android/docs/logging.md`.

## 1. The contract: `diagnostics/log_catalogue.json`

The one source of truth for all three repos (attnd-web):

- `envelope`: every key of a record, its type, whether it is required and **who sets it** (`call` = the call site,
  `catalogue`, `logger`, `process` = once per process, `context` = from the current context).
- `levels` (`trace` 0, `debug` 1, `info` 2, `notice` 3, `warning` 4, `error` 5, `fault` 6), `sources`, `categories`,
  `redaction` (`sensitive_keys`, `text_keys`, `url_keys`, `coord_keys`, `rules`, `flag_prefixes`),
  `production_upload` (`min_level` warning, `breadcrumbs` 50).
- `events`: every event name → `category`, default `level`, `required` / `optional` fields, `sources`, `when`.

`scripts/logging/gen.py` generates from it `LOG_EVENTS.md` (the human catalogue) and, with `--ios` / `--android`, the
apps' event enums (`Attnd/LogCatalogue.generated.swift`, `domain/LogCatalogue.kt`: every event shared with the apps,
with its category, default level, required and allowed fields, plus the record version, the breadcrumb count, the
sensitive, text and flag keys) and a copy of the JSON in each app's test resources. **Never edit generated files**:
edit the catalogue, run `python3 scripts/logging/gen.py --ios ../Attnd-iOS --android ../Attnd-Android`, commit all
three repos. `gen.py --check` exits 1 when a generated file is stale; each app's catalogue test compares its enum
with its JSON copy (and with attnd-web's file when it sits next to the app).

Adding an event: add it to `events` (name `cat.thing[.detail]`: 2–5 dot-separated parts of lower-case letters,
digits and `_`, ≤ 64 characters), run gen, use the generated case. **Never rename or reuse a name**: old builds keep
sending it.

## 2. The record

A call site gives only **`event`, `msg`, `f`** (fields) and, for errors, **`error`**. Everything else is filled in:

| Group | Keys | Set by |
|-------|------|--------|
| what | `event`, `level` (default from the catalogue), `cat` (from the catalogue; `error.caught` takes the caller's category), `msg` (≤ 2,000 chars), `f` (≤ 4 KB), `error {type, code, domain, where, message, stack[] (≤ 40 frames), fingerprint?}` | call |
| when | `v` (2), `ts` (UTC ISO 8601 with ms and `Z`), `mono_ms` (since process start), `seq` (per install on the apps, continuing across launches; per process on the server) | logger |
| where | `source`, `env` (`prod` / `dev`), `app` (version / server git sha), `build` (build number / Heroku release), `os`, `model`, `state` (`fg`/`bg`), `net` (`wifi`/`cell`/`none`/`other`) | process / context |
| context | `event_id`, `req_id`, `session_id`, `anon_id` (apps), `user_id` (server, browser), `diag`, `screen`, `task` (server) | context |
| upload | `crumb` (`true` on a line sent only as context before an error) | logger |

`env` is `prod` only for a production build talking to the production server (`attnd.app`), else `dev`. `screen` is
the app's current screen (tab, sheet or detail) or the console's URL name (`console:event_billing`).

### Identity

- **Apps: never a person.** `session_id` = 16 random lower-case hex per launch. `anon_id` = 16 random lower-case hex
  made on the first launch of each calendar month (UTC) and kept until the month ends; never derived from the device
  id, sent only in log uploads (never with usage counts, support info or `devices/`). No device id, support code or
  push token in any record.
- **Web**: `user_id` of the signed-in console user (the privacy policy says so; never the email). Anonymous visitors:
  none.

### Redaction

Every message and string field is redacted where the record is made, and the server scrubs it again on arrival:

- Never search, Ask or plan-request text in production: log its length (`query_len`). Dev builds may add the text
  (the server keeps text keys only from `reason: "dev"` uploads).
- Never tokens, keys, push / Live Activity tokens, JWTs, emails, the device id or the support code. Keys naming one
  (`sensitive_keys`, also as a word of the key: `apns_token`, `userEmail`) are dropped, and in production the
  `text_keys` too; keys about a length (`*_len`, `*_count`, …) are kept. A message is cut to 2,000 characters, a
  string field to 500. Free text (messages, exception messages, stack lines) has URL query strings,
  bearer tokens, JWTs, emails, UUIDs, long hex and `key=value` secrets masked.
- `has_*` keys (`flag_prefixes`) are true / false flags (`has_push_token`): kept only when the value is a boolean,
  whatever the rest of the name looks like.
- URLs and paths only as templates (ids → `{id}`), no host, query string or fragment. API calls log the path
  relative to the API root (`events/{id}/bundle/`; outside it the full path, `/api/app-status/`).
- Coordinates rounded to 0.01° (2 decimals), or distances only.
- Exception messages: the first line, ≤ 280 characters, never user text.

## 3. One logger, one context per source

| | Call | Context | Destination |
|---|---|---|---|
| iOS | `AppLog.error(.netRequestFailed, "…", ["status": 500])`, `AppLog.caught(error, .storage, "save")` | `LogContext`: process facts, app state (event, screen, state, net), task-local `req_id` | ring buffer → upload |
| Android | `AppLog.error(LogEvent.NET_REQUEST_FAILED, "…", "status" to 500)`, `AppLog.caught(e, LogCategory.STORAGE, "save")` | `LogContext`: the same, `req_id` as a coroutine context element | ring buffer → upload |
| Server | `log.error('net.request.failed', '…', status=500)`, `log.caught(exc, 'storage', where='save')`; plus every Python `logging` WARNING+ line | `contextvars` set by the middleware (request), the task runner (task), the agent (run) | queue → Postgres every ~2 s |
| Browser | `attndLog.error('browser.fetch_failed', {...})`; `window.onerror` and unhandled rejections automatically | page data (`user_id`, `event_id`, `screen`) + `req_id` from response headers | `POST /console/log/` |

- Each logger has one call per level plus `log(event, …)` at the event's catalogue level; the category always comes
  from the catalogue. The level is checked before the message and fields are built.
- **`caught`** logs `error.caught` in the caller's category at **error** level, with `f` = `domain`, `code`, `type`,
  `where` and the record's `error` object (the stack's top 40 frames). An expected, handled failure passes a lower
  level explicitly (`warning` or below); assertions log `error.assertion` at `fault`.
- An expected failure at a venue logs below warning (a request cancelled, the device offline), so it neither counts as
  an error nor starts an upload.
- **No silent catch**: every `catch` / `except` logs, rethrows or names why not; a lint in each repo reports it
  (the apps' lint tests; on the server the architecture check's `no-silent-except` rule, an error: CI fails), and the apps' lint also checks that call sites with literal fields give their event's required fields.
- The logging system logs about itself in the `logging` category (`logging.upload`, `logging.debug_mode`,
  `logging.dropped`, …) and nothing it logs starts an error upload.

### Levels per build (apps)

| Build | Kept on the device | Uploaded |
|-------|--------------------|----------|
| Local build (Xcode Debug, Android `debug`) | `debug` and above | never |
| Dev build (Dev configuration → TestFlight; Android dev → Play internal testing) | `debug` and above | everything, continuously (`reason: "dev"`), under one debug code per install |
| Production | errors (`error`, `fault`) on disk and in the system log; the last 50 records at `debug`+ in memory as breadcrumbs (every captured record gets its `seq`) | each record at `warning`+ with its breadcrumbs (`reason: "error"`, §4) |
| Production in debug mode (10 minutes) | `debug` and above | everything from the moment it was turned on (`reason: "debug_mode"`) |

Dev and local builds may log typed text (`query`); production never. Screenshot mode logs locally only: no uploads,
no `X-Diag-Session`, no perf counts.

### Request ids

Every API call, and each retry of it, sends a new random `X-Request-Id` (32 lower-case hex) and logs it as `req_id` in
`net.request.started` (trace) / `net.request.finished` (debug: method, path template, status, ms, bytes, `cache`
`304`/`etag`/`none`, attempt) / `net.request.failed` (warning: `error` = `timeout`/`offline`/`tls`/`dns`/`cancelled`/
`decode`/`other`; `debug` when cancelled and `notice` when offline, so a venue without signal starts no error
upload); a 401 re-attest logs `net.request.retry`. Every line logged while the call runs carries the same
`req_id`. The server takes an id of 8–64 characters of `A-Z a-z 0-9 . _ : -` (else it makes a 16-hex one), uses it for
its own lines and the request log, and returns it in the response's `X-Request-Id`, so app and server lines join on
`req_id`. While a debug session uploads (dev builds, debug mode) every call also sends **`X-Diag-Session: D-XXXXX`**;
the server then stores its request line (`server.request`) in that session. Log uploads themselves are not logged as
requests.

## 4. Uploads from the apps

### Debug codes and debug mode

- A **debug code** is `D-` + 5 Crockford base32 characters (`0-9 A-Z` without I, L, O, U), random, never derived from
  or linked to the device id, never in support info or `devices/`. It names one upload session on the server.
- **Dev builds** make one code per install and keep it.
- **Debug mode** (production): Options → About & support → "Turn on debug logging for 10 minutes", never remote. A
  new code each time, shown with Copy, a countdown and Turn off. For 10 minutes the app keeps `debug` and uploads
  everything **from the moment it is turned on** (no pre-roll of what came before). The code, start and expiry are
  stored, so debug mode survives a restart and turns itself off at the expiry (`logging.debug_mode` with `on`,
  `minutes`, `reason` `user`/`expired`/`restart`).

### `POST /api/v2/diagnostics/logs/` (API-032)

Body (gzip JSON):

```json
{"v": 2, "source": "ios", "env": "prod", "reason": "error", "anon_id": "9f2c41d07a3b5e68", "session_id": "1b7e…",
 "app": "2.0.194", "build": "194", "os": "iOS 27.2", "model": "iPhone18,1",
 "session": "D-7K3QX",
 "entries": [ {record}, … ]}
```

- `reason` **`dev`** and **`debug_mode`**: the session's debug code in `session`; the records after the last one
  uploaded (a stored cursor), ≤ 500 entries per request, every ~10 s in debug mode and every ~30 s or 200 records in
  dev builds, and when the app goes to the background.
- `reason` **`error`** (production outside debug mode): every record at `warning`+ (not the `logging` category, not a
  crumb) is sent with up to 50 records before it, each marked `crumb: true`; no `session`, `anon_id` required. The
  server takes at most **51 entries** in an error upload (one trigger + 50 crumbs; `413` otherwise) and needs at
  least one non-crumb record at `warning`+. A burst within a short debounce is sent as **uploads of at most 51
  entries**, oldest first, one after the other: each error with the crumbs before it (the oldest cut past 50), and
  the next errors in the same upload while they fit whole, so every upload ends with an error. At most **20 error
  uploads per hour** per install, and **each request counts as one** (counted on the device across restarts, and
  per `anon_id` on the server): a busy burst can spend several. The hour is a sliding one (the send times of the
  last 60 minutes), and an upload is spent when it is sent. The debounce is **2 s**, and at most 300 lines wait
  (the newest kept). What the hour can't take is dropped with `logging.dropped` (`reason: "rate"`, `count` = the
  lines left). A `400` / `413` drops that one upload with `logging.upload.failed` (`error: "rejected"`, warning in the
  `logging` category, so it starts no upload itself); the rest of the burst still goes. A `429` / `503` sets a
  not-before time from `Retry-After` and ends the burst (what comes before then is dropped like the hour's
  overflow); a failed upload (no answer, another status) ends the burst too and is not retried: the error stays on
  disk in "Recent logs", and the budget keeps a crash loop small. An accepted upload logs `logging.breadcrumbs`.
- Every request: ≤ 256 KB as sent and ≤ 2 MB decompressed (`413`), per-IP caps, a debug session ≤ 20,000 entries per
  10 minutes, and the storage cap: all answered `429` + `Retry-After`, which the apps honour. A `413` means the batch is
  too large. A CI key gets the normal answer and nothing is stored.
- Each record is validated on its own: broken ones (not `v: 2`, a bad `ts` or level, a bad event name, `ts` older than
  the retention or more than a day ahead, a `diag` of another session) are rejected and counted; unknown events,
  unknown categories and missing required fields are **stored and flagged** (`flags`), never dropped, so a new app
  build is never blind.
- v1 bodies (`platform`, `session` required, records `v: 1`) are still accepted. Apps upgrade v1 lines left on disk
  to v2 before they send them.

### `POST /api/v2/diagnostics/reports/`: crash, hang and exit reports

Anonymous, from every build: `{platform, app, build, os, model, env?, reports: [≤ 20]}`, each report `{kind,
occurred_at, summary, reason, exception {type, message}, stack (Android text) | payload (iOS MetricKit JSON), diag?,
app?, build?, os?, model?}` (≤ 256 KB). Kinds: `crash`, `hang`, `anr`, `low_memory`, `exit`, `launch`, `cpu`,
`disk_write`, `memory`, `metrics`. The apps keep unsent reports (≤ 20) and retry them, and drop them after 7 days;
each report is logged as `lifecycle.exit_reason` and each upload as `logging.report.sent`.
`build` is the build number the symbols are keyed by (iOS dSYMs, Android R8 mapping). The server stores each
`crash` / `anr` / `hang` report also as a `fault` record (`lifecycle.crash` / `lifecycle.anr` / `lifecycle.hang`, `f`
`kind`, `report_id`, `reason`; `error` = the exception type and top frames) grouped like any error.

## 5. Storage, retention and error groups

Everything lands in the server's `diagnostics` app: `LogRecord` (every source), `RequestLog` (kept requests),
`Span`, `TaskRun`, `ErrorGroup`, the debug sessions, crash reports and endpoint timings (tables and columns:
[`docs/web/diagnostics.md`](../web/diagnostics.md)).

- **Retention** of log records: `error` and `fault` 90 days, `warning` 30 days, below warning 7 days from dev builds
  and 14 days otherwise. Crash reports 30 days; error groups 90 days after they were last seen.
- **Cap**: the diagnostics tables share 300 MB of the 1 GB database. Over it, the oldest rows of the lowest value go
  first (debug / info lines → sampled requests → … → errors → crash reports; error groups survive with their counts),
  uploads answer `429` + `Retry-After: 3600`, and the server keeps only its own error and fault records.
- **Fingerprint** (one `ErrorGroup` per distinct error, from any source): source + `error.type` + the top 3 frames of
  our own code (file and function, no line numbers or addresses; a stack without own frames uses its top frames);
  without a stack, source + event + `error.domain` + `error.code`. Own code: the server's files outside
  site-packages, Android frames of `com.arcu.attnd`, iOS frames of the `Attnd` binary. Crumbs never group. A group is
  `new`, `known` or `fixed`; a `fixed` group that occurs again on a newer release reopens as `new`.

## 6. Alerts

A new error group, a fixed one reopening, or a spike (≥ 10× the group's hourly average and ≥ 20 in an hour) emails
everyone given the permission **`diagnostics.receive_alerts`** (the *Platform admins* role; superusers only when given
it too; `ADMIN_EMAILS` only when nobody has it) and the addresses in `STAFF_ALERT_EMAILS` (attnd-web's staff alerts). At most one email per group per 6 hours. Each alert names
the occurrence that set it off as **`ATTND-ERR-<ENV>-<group id>-<log record id>`** (e.g. `ATTND-ERR-DEV-42-918273`)
in its subject and body, and links to it on Platform → Logs; `logs ref <reference>` and the MCP tool
`get_error_group` (`ref`) read it back. No scheduled AI review.

## 7. Reading logs

One query module, `diagnostics/query.py`, serves all readers, so they never disagree. From any repo, Claude Code's main
tool is `manage.py logs` in attnd-web (locally or as a Heroku one-off):

```
logs search  [--event CODE|ID] [--level warning] [--source ios] [--name net.request.failed] [--req ID]
             [--session ID|D-XXXXX] [--anon ID] [--user EMAIL|ID] [--diag D-XXXXX] [--task NAME] [--text WORDS]
             [--cat CAT] [--env prod|dev] [--group ID] [--since 2h|7d|2026-11-29T14:00] [--until …] [--limit 200]
logs request REQ_ID          the request, its spans, server lines, the app lines around it, the session's neighbours
logs errors  [--new] [--status S] [--source S] [--since 7d]    error groups, newest first, with counts
logs error   GROUP_ID [--mark new|known|fixed [--release R]]   the group + its latest occurrences with the lines before
logs ref     ATTND-ERR-DEV-42-918273                            an alert's reference: the group + that occurrence, ±10 lines
logs slow    [--route R] [--since 24h]                          p50 / p95 / max per route, example request ids
logs event   CODE [--around "2026-11-29 14:30"] [--minutes 5]   one event's timeline across server and phones
logs session ID | logs diag D-XXXXX | logs tasks [--failed] | logs stats | logs purge [--dry-run]
```

`--json` on any command prints JSON lines (the record shape above). Staff also read the same data in the console
(Platform → Logs, with **Copy for Claude** on every page) and through the staff MCP tools (`search_logs`,
`get_request`, `list_error_groups`, `get_error_group`, `slow_endpoints`, `event_timeline`, `log_stats`). On a phone,
the app's own viewer shows what its ring buffer keeps (§9).

Finding a user's problem: a production error has no debug code; search by `--source`, `--name`, `--since` or the
`anon_id` / `session_id` of a record you already have. For a reproducible problem ask for debug mode and its code
(`logs diag D-XXXXX`).

## 8. Privacy (what the policy says)

- Mobile apps: anonymous; error reports with what the app did just before (screen, event, timings), a random code
  that changes monthly; kept up to 90 days; used only to fix problems. Store labels: diagnostics (crash data,
  performance data, other diagnostic data) collected, not linked to identity, not used for tracking, not shared.
- Console (signed in): we record what you do in the console (pages, changes, requests, errors) with your account,
  for support, security and improving Attnd; kept up to 90 days (your event's change history stays with the event).

## 9. On the device: ring buffer and viewer

- **Ring buffer**: JSON lines (one record each) in two files, current.jsonl and previous.jsonl, in the app's
  private storage, excluded from backup; when the current file is full it becomes the previous one and the older half
  is dropped (`logging.ring.trimmed`). `seq` continues across launches (read from the last stored record). Every
  kept record also goes to the system log (`os.Logger` / logcat) under the category.
- **Viewer** (Options → About & support): "Logs" in dev builds and local builds, "Recent logs" in production, debug
  mode included (what the ring buffer kept, plus whatever a debug session captured); not in screenshot mode. Filters: errors only, level,
  category, text; newest first; tap a line for its fields. Share exports the filtered lines as a `.jsonl` file
  (`logging.export`).

## 10. Performance: signposts, hangs and perf counts (API-014)

- **Signposts / trace sections** (iOS `OSSignposter`, Android `android.os.Trace`) with one name each, also logged as
  `perf.signpost` (`name`, `ms`): `launch`, `bundle_fetch` (request → decoded), `bundle_apply`, `bundle_save`,
  `search_index`, `planner` (the planner run), `map_first_render`; Android also times `bundle_decode` (the JSON decode
  inside `bundle_fetch`). The record's `perf.hang` names the one running.
- **Hang watchdog** (dev and local builds only): a background thread pings the main thread every 50 ms and logs
  `perf.hang` (warning: `ms`, `signpost`) for a stall over 100 ms.
- **Perf counts** go with the anonymous usage batch (`POST events/<id>/usage/`) as metric names whose detail is a
  bucket label, exactly as attnd-web's `events/usage.py` `PERF_METRICS` (anything else is dropped there). Counts
  made outside an event wait for the next one (≤ 50 waiting). Each is also logged as `perf.metric` (`name`,
  `bucket`). Staff see them in the Diagnostics panel; organizers never do and they never count as interactions.

| Metric | What | Buckets |
|--------|------|---------|
| `perf_launch_cold` | process start → first frame of the event UI | `<0.5s` `<1s` `<2s` `<4s` `>=4s` |
| `perf_launch_warm` | back to the foreground → interactive | as cold |
| `perf_bundle_fetch` | `GET bundle/` answered 200 (request start → decoded) | `<250ms` `<500ms` `<1s` `<2s` `<5s` `>=5s` |
| `perf_bundle_304` | `GET bundle/` answered 304 | as fetch |
| `perf_api_error` | an API call failed (diagnostics uploads and the first 401, which re-attests and retries, excluded) | `4xx` `5xx` `timeout` `offline` |
| `perf_push_refresh_delay` | `content_updated` push received → new bundle applied | `<5s` `<10s` `<15s` `<30s` `<60s` `>=60s` |
| `perf_live_start_fail` | the Live Activity / Live Update didn't start | `disabled` `denied` (Android: notifications not allowed) `limit` (iOS: ActivityKit's limit) `error` |
| `perf_planner_ms` | one planner run | `<100ms` `<250ms` `<500ms` `<1s` `<2s` `>=2s` |
| `perf_map_first_render` | Map tab opened → first pins drawn | `<250ms` `<500ms` `<1s` `<2s` `<4s` `>=4s` |

## Tests on each side

| Rule | attnd-web | iOS | Android |
|------|-----------|-----|---------|
| Catalogue and generated code agree | `gen.py --check` | `LogCatalogueTests` | `LogCatalogueTest` |
| Redaction (sensitive keys, `has_*` flags, text, paths, coordinates, free text) | `RedactionTests` | `LoggingTests`, `LogCatalogueTests` | `LogRedactionTest` |
| No silent catch, required fields at call sites | arch rules `no-silent-except`, `log-events-in-catalogue` | `LogCatalogueTests` (lints over `Attnd/*.swift`) | `LogLintTest` |
| Envelope, `anon_id`, breadcrumbs, the hourly budget, upload body | `UploadV2Tests`, `ContextTests` | `LoggingTests`, `LogCatalogueTests` | `LoggingTest`, `DiagnosticsUploadTest` |
| Fingerprints, groups, alerts | `ErrorGroupTests` | | |
