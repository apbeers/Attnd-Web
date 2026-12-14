# Attnd log events (record format v2)

<!-- GENERATED from attnd-web diagnostics/log_catalogue.json by scripts/logging/gen.py: do not edit. -->

The one logging contract for attnd-web, attnd-ios and attnd-android (API-013, record format v2). Edit this file, then run scripts/logging/gen.py --ios ../Attnd-iOS --android ../Attnd-Android — never the generated files. docs/shared/logging.md explains it.

How to log, query and extend it: `docs/shared/logging.md`.

## Record envelope

Call sites give `event`, `msg`, `f` (and `error`); everything else is filled in by the logger from the process and the current context.

| Key | Type | Required | Set by | Meaning |
|-----|------|----------|--------|---------|
| `event` | string | yes | call | a name from `events` |
| `level` | level | yes | call | defaults to the event's level |
| `cat` | string | yes | catalogue | the event's category (may be overridden for error.caught) |
| `msg` | string |  | call | short human text, redacted, ≤ 2,000 chars |
| `f` | object |  | call | the event's fields, ≤ 4 KB |
| `error` | object |  | call | errors only: {type, code, domain, where, stack (list of frames, ≤ 40), fingerprint (optional; the server computes one)} |
| `v` | int | yes | logger | 2 (the server still accepts 1) |
| `ts` | datetime | yes | logger | UTC ISO 8601 with ms and Z |
| `mono_ms` | int |  | logger | monotonic ms since process start |
| `seq` | int |  | logger | per-install (app) / per-process (server) counter |
| `source` | enum:sources | yes | process | ios / android / server / browser |
| `env` | enum:prod,dev | yes | process | prod = App Store / Play production / attnd.app; dev = everything else |
| `app` | string |  | process | app version / server git sha (short) |
| `build` | string |  | process | app build number / Heroku release (v240) |
| `os` | string |  | process | apps: "iOS 27.2" / "Android 16"; browser: user agent family |
| `model` | string |  | process | apps: hardware model |
| `state` | enum:fg,bg |  | context | apps |
| `net` | enum:wifi,cell,none,other |  | context | apps |
| `event_id` | int |  | context | the Attnd event (joined in the app; of the page/API call on the server) |
| `req_id` | string |  | context | the API request this line belongs to (X-Request-Id), shared by app and server |
| `session_id` | string |  | context | random per app launch / browser tab (16 hex) |
| `anon_id` | string |  | context | apps only: random install code that changes every calendar month (16 hex); never the device id |
| `user_id` | int |  | context | server and browser only: the signed-in console user |
| `diag` | string |  | context | the debug code D-XXXXX of a debug session |
| `screen` | string |  | context | app screen ("schedule_detail") / console URL name ("console:event_billing") |
| `task` | string |  | context | server: the background task / job / run ("ingest:412", "studio:88", "scheduler") |
| `crumb` | bool |  | logger | production apps: a line sent only as context before an error |

## Levels

`trace` 0, `debug` 1, `info` 2, `notice` 3, `warning` 4, `error` 5, `fault` 6

## Redaction

- Never search, Ask or plan-request text in production: log its length (`query_len`).
- Never tokens, keys, push tokens, JWTs, emails, the device id or the support code.
- URLs only as path templates (ids → {id}), no host or query string.
- Coordinates rounded to 0.01°, or distances only.
- Exception messages: first line, ≤ 280 chars, never user text.
- Apps never send who someone is: anon_id changes monthly and is never linked to the device id.
- Keys starting with `has_` are true/false flags (has_push_token), never values: they are kept even when the rest of the name looks sensitive.

The server also drops keys containing `token`, `password`, `secret`, `authorization`, `api_key`, `apikey`, `email`, `device_id`, `deviceid`, `support_code`, `cookie`, `jwt`, cuts query strings from `url`, `path`, `href`, `uri`, `link` and rounds `lat`, `lng`, `lon`, `latitude`, `longitude` to 2 decimals.

## Categories

| Category | What |
|----------|------|
| `net` | API calls, image downloads, walking routes, reachability |
| `push` | APNs / FCM tokens and messages |
| `background` | Background refresh, BGTask / WorkManager / alarms, silent-push wakes |
| `live` | Live Activity (iOS) / Live Update (Android), reminders, venue arrival |
| `location` | Permission, position and heading sources (no coordinates beyond 0.01°) |
| `map` | Map rendering, clustering, pins, routes |
| `planner` | My plan: preference extraction, the planner run, swaps, plan edits and undo |
| `assistant` | Siri / App Intents / Spotlight, Gemini AppFunctions, Ask (on-device model), the event assistant's turns, blocks and actions — "CRI requests" |
| `search` | Local search |
| `storage` | Bundle cache, image cache, preferences |
| `ui` | Screens, sheets, tabs, banners, errors shown, share links |
| `perf` | Signposts / trace sections and measured durations |
| `auth` | App Attest / Play Integrity, JWT, 401 retries |
| `lifecycle` | Launch, foreground/background, memory warnings, update prompt |
| `logging` | The logging system itself: debug mode, uploads, the ring buffer |
| `tickets` | My tickets and door mode (API-017): fetches, QR shown, manifest downloads, scans, check-in sync |
| `server` | Server only: requests, captured log lines, errors (attnd-web) |
| `task` | Server only: background tasks, the scheduler, AI jobs, Studio runs, website checks |
| `ext` | Server only: calls to outside services (Anthropic, Stripe, Google, Mailgun, APNs, FCM, Cloudinary) |
| `db` | Server only: slow SQL queries |
| `mail` | Server only: emails sent (kind and status, never the body) |
| `browser` | The organizer console in the browser: script errors, failed fetches |

## Events

Fields in **bold** are required.

### assistant

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `assistant.action` | `assistant` | info | ios/android | **`name`** (action registry name, e.g. `like`/`plan_edit`/`follow_lock_screen`/`share_plan`), **`result`** (`applied`/`confirmed`/`declined`/`undone`/`failed`), `confirm` (`none`/`chip`/`sheet`) | an action was run from the assistant |
| `assistant.answer` | `assistant` | debug | ios/android | **`ms`**, **`citations`**, `tool_calls`, `fallback` (bool) | the model answered (no text) |
| `assistant.block` | `assistant` | debug | ios/android | **`type`** (block type, e.g. `item_card`/`carousel`/`timeline`/`map`/`plan_diff`), **`ids`** (count), `dropped` (unknown ids dropped) | a response block was rendered |
| `assistant.error` | `assistant` | warning | ios/android | **`kind`**, **`error`**, `domain`, `code` | the model or an intent failed |
| `assistant.index` | `assistant` | debug | ios/android | **`ms`**, **`entities`**, `action` (`reindexed`/`removed`) | Spotlight entities / shortcuts updated (Android dynamic shortcuts only; Spotlight removed on iOS Nov 19, 2026) |
| `assistant.model.download` | `assistant` | info | ios/android | **`state`** (`started`/`progress`/`finished`/`failed`), `pct` | Gemini Nano download |
| `assistant.model.status` | `assistant` | info | ios/android | **`status`** (`available`/`downloadable`/`downloading`/`unavailable`), `reason` | Apple Intelligence / Gemini Nano availability |
| `assistant.prompt_trimmed` | `assistant` | debug | ios/android | **`dropped`**, `tokens`, `budget` | the on-device model prompt was trimmed to fit its token budget (`dropped` = turns / items left out) |
| `assistant.report` | `assistant` | info | ios/android | **`result`** (`sent`/`failed`/`refused`), `reason` (`wrong`/`harmful`/`inappropriate`/`other`, none when not chosen), `answer_len` | the attendee sent "Report this answer" for an assistant answer (API-033; never the text) |
| `assistant.request` | `assistant` | info | ios/android | **`kind`** (`intent`/`appfunction`/`ask`/`spotlight`/`shortcut`), **`name`** (intent / function name), **`ms`**, **`ok`** (bool), `results`, `query_len` | a Siri intent, AppFunction or Ask finished (`intent`/`spotlight`/`shortcut`: removed on iOS Nov 19, 2026) |
| `assistant.turn` | `assistant` | info | ios/android | **`path`** (`model`/`rules`), **`intent`** (router intent, e.g. `search`/`plan_edit`/`like`/`why_not`/`question`), **`ms`**, **`blocks`**, `query_len`, `fallback` (bool: model output invalid → rules), `tool_calls`, `opened` (API-037: what the chat was opened from: `schedule_item`/`location`/`update`/`tab`) | one assistant turn finished (event assistant, spec §3; never the text in production) |

### auth

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `auth.attest.failed` | `auth` | warning | ios/android | **`kind`**, **`error`**, `domain`, `code`, `status`, `retry_after_s` | it failed (10-minute back-off on Android) |
| `auth.attest.finished` | `auth` | info | ios/android | **`kind`**, **`ms`**, **`ok`** (bool), `status` | it finished (never the JWT) |
| `auth.attest.started` | `auth` | info | ios/android | **`kind`** (`app_attest`/`play_integrity`/`static_key`) | attestation began |
| `auth.token.expired` | `auth` | info | ios/android | **`reason`** (`401`/`expiry`) | the stored JWT was dropped |

### background

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `background.refresh.expired` | `background` | warning | ios/android | **`task`**, `ms` | the system ended it early (expiration handler / stopped worker) |
| `background.refresh.failed` | `background` | warning | ios/android | **`task`**, **`ms`**, **`error`** | it failed |
| `background.refresh.finished` | `background` | info | ios/android | **`task`**, **`ms`**, `result` (`new_data`/`no_data`) | it finished |
| `background.refresh.started` | `background` | info | ios/android | **`task`** (`bundle`/`live`/`reminders`/`images`), `reason` | background work started |
| `background.task.scheduled` | `background` | debug | ios/android | **`task`**, **`at`** (ISO time), `window_s` | the next wake (BGAppRefreshTask / `AlarmManager.setWindow`) |
| `background.wake` | `background` | info | ios/android | **`reason`** (`silent_push`/`app_refresh`/`alarm`/`geofence`/`boot`/`region`/`intent`) | the system woke the app (`app_refresh`, `region`, `geofence`: Android only / removed on iOS Nov 19, 2026) |

### browser

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `browser.error` | `browser` | error | browser | **`message`**, `source`, `line`, `col`, `page` | an uncaught script error in the console (window.onerror); `error.stack` when the browser gives one |
| `browser.fetch_failed` | `browser` | warning | browser | **`path`**, **`status`**, `req_id`, `ms`, `page` | a console fetch got no answer or a 5xx (`path` as a template) |
| `browser.rejection` | `browser` | error | browser | **`message`**, `page` | an unhandled promise rejection in the console |

### db

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `db.slow` | `db` | warning | server | **`ms`**, **`sql`**, `rows` | one SQL query over 300 ms (`sql` as a template: values replaced by ?) |

### error

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `error.assertion` | `ui` | fault | ios/android/server/browser | **`where`**, `detail` | an internal invariant broke (dev builds also assert) |
| `error.caught` | `ui` | error | ios/android/server/browser | **`domain`** (Swift error domain / Kotlin exception class), **`code`**, **`type`**, `where` (function or screen), `pending`, `silent`, `detail` | an unexpected error was caught. Log it in the category of the code that caught it (`net`, `storage`, … are all allowed); the panel groups by (`event`, `domain`, `code`, `type`) |

### ext

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `ext.call` | `ext` | debug | server | **`service`**, **`op`**, **`ms`**, `status`, `ok`, `cost_usd`, `model`, `tokens_in`, `tokens_out`, `ref` | a call to an outside service finished (warning when it failed); `ref` = the service's own id (request id, pi_…) |

### lifecycle

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `lifecycle.anr` | `lifecycle` | fault | ios/android | **`kind`**, `report_id`, `reason` | the server stored an ANR report (Android: the app stopped answering) from `diagnostics/reports/`; `error` holds the exception type and the top frames |
| `lifecycle.background` | `lifecycle` | info | ios/android | `fg_s` | the app went to the background |
| `lifecycle.crash` | `lifecycle` | fault | ios/android | **`kind`**, `report_id`, `reason` | the server stored a crash report (MetricKit / ApplicationExitInfo + the crash handler) from `diagnostics/reports/`; `error` holds the exception type and the top frames |
| `lifecycle.deep_link` | `lifecycle` | info | ios/android | **`kind`** (`join`/`open`/`live`/`referrer`/`shortcut`), `target` (template, no code) | the app was opened by a link |
| `lifecycle.journey_mark` | `lifecycle` | info | ios/android | **`step`** (`device.joined`/`device.push`/`device.urgent`/`device.live`), **`status`** (`sent`/`failed`), `http` (the answer's status), `error` (the request's failure kind) | an attended customer journey run (dev server builds only; attnd-web docs/system/journey.md → Attended runs): this phone posted, or failed to post, one of its marks |
| `lifecycle.event.joined` | `lifecycle` | notice | ios/android | **`event_id`**, `via` (`qr`/`link`/`search`/`nearby`/`referrer`/`rejoin`) | an event was joined |
| `lifecycle.event.left` | `lifecycle` | notice | ios/android | **`event_id`**, `reason` (`user`/`switch`/`404`) | the event was left or forgotten |
| `lifecycle.exit_reason` | `lifecycle` | notice | ios/android | **`reason`** (Android `ApplicationExitInfo` reason name / iOS MetricKit kind), `status`, `importance` | the previous run's exit, read at launch |
| `lifecycle.foreground` | `lifecycle` | info | ios/android | `since_bg_s` | the app came to the foreground |
| `lifecycle.hang` | `lifecycle` | fault | ios/android | **`kind`**, `report_id`, `reason` | the server stored a hang report (iOS MetricKit) from `diagnostics/reports/`; `error` holds the exception type and the top frames |
| `lifecycle.launch` | `lifecycle` | info | ios/android | **`kind`** (`cold`/`warm`), **`ms`** (to first event UI frame), `restored` (bool: bundle from disk) | the app is usable after a launch / return |
| `lifecycle.memory_warning` | `lifecycle` | warning | ios/android | `level` (Android trim level) | memory warning / `onTrimMemory` |
| `lifecycle.server_switch` | `lifecycle` | notice | ios/android | `to` (`production`/`dev`) | Dev and local builds (TestFlight / Xcode, Play internal testing / debug): Options → Test server chose another server for the next launch |
| `lifecycle.terminate` | `lifecycle` | info | ios/android | — | the system says the app will terminate (when told) |
| `lifecycle.update_prompt` | `lifecycle` | notice | ios/android | **`update`** (`none`/`available`/`required`), `min_version`, `latest_version` | `/api/app-status/` answered |

### live

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `live.action` | `live` | info | ios/android | **`action`** (`heart`/`unheart`/`skip`/`dismiss_urgent`/`show_on_map`/`open`) | a button on it was used |
| `live.arrival` | `live` | notice | ios/android | **`action`** (`entered`/`prompted`/`started`), `radius_m` | the venue geofence (Android only, still off there; iOS `CLMonitor` removed Nov 19, 2026) |
| `live.checkoff` | `live` | info | ios/android | **`item_id`**, **`source`** (`auto`/`tap`), **`done`** (bool), `minutes_near` | a planned item was checked off (or un-checked) |
| `live.end` | `live` | notice | ios/android | **`reason`** (`day_over`/`user`/`unfollowed`/`left_event`/`system`) | it ended |
| `live.follow.changed` | `live` | notice | ios/android | **`on`** (bool), `default` (bool) | "Follow on Lock Screen" changed |
| `live.push.received` | `live` | info | ios/android | **`kind`** (`urgent`) | an ActivityKit push updated it (iOS, when the app sees it) |
| `live.reminder.scheduled` | `live` | debug | ios/android | **`count`** | reminders were (re)scheduled |
| `live.reminder.shown` | `live` | info | ios/android | **`item_id`**, `walk_min` | a reminder fired |
| `live.running_late` | `live` | notice | ios/android | **`item_id`**, **`minutes_left`**, `walk_min`, `action` (`shown`/`left_now`/`swap_offered`/`swapped`/`dismissed`) | the running-late check fired at departure time (assistant spec §6; no coordinates) |
| `live.start` | `live` | notice | ios/android | **`mode`** (`before`/`active`/`end_of_day`/`urgent`), **`source`** (`plan`/`hearts`/`event`), `scheduled` (bool), `items` | a Live Activity / Live Update started (or was scheduled) |
| `live.start.failed` | `live` | warning | ios/android | **`reason`** (`disabled`/`denied`/`limit`/`error`), `domain`, `code` | it could not start (also counted as `perf_live_start_fail`) |
| `live.token` | `live` | info | ios/android | **`action`** (`received`/`sent`/`cleared`), `status` | the ActivityKit push token (iOS; never the token) |
| `live.update` | `live` | debug | ios/android | **`mode`**, `changed` (list of keys), `stale_at` | its content was updated |
| `live.wake.scheduled` | `live` | debug | ios/android | **`at`**, **`reason`**, `window_s` | the next recompute was scheduled |

### location

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `location.error` | `location` | warning | ios/android | **`error`**, `domain`, `code` | location failed |
| `location.fix` | `location` | trace | ios/android | **`accuracy_m`**, `age_s`, `lat`, `lng` (0.01°) | a position fix (sampled, at most 1 per 30 s) |
| `location.heading.source` | `location` | debug | ios/android | **`source`** (`clheading`/`fused_orientation`/`rotation_vector`), `accuracy` | which compass source is used |
| `location.permission` | `location` | notice | ios/android | **`status`** (`granted`/`denied`/`not_determined`/`restricted`), **`precision`** (`precise`/`approximate`), `background` (bool), `asked` | permission changed or was asked |
| `location.updates` | `location` | debug | ios/android | **`on`** (bool), `heading` (bool), `consumers` | position/heading tracking started or stopped |

### logging

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `logging.breadcrumbs` | `logging` | debug | ios/android | **`count`** | production: the lines before an error, sent with it (each carries `crumb: true`) |
| `logging.debug_mode` | `logging` | notice | ios/android | **`on`** (bool), `minutes`, `reason` (`user`/`expired`/`restart`) | debug mode started / ended (production) |
| `logging.dropped` | `logging` | warning | ios/android | **`count`**, **`reason`** (`ring_full`/`rate`/`cap`) | records were dropped |
| `logging.export` | `logging` | info | ios/android | **`entries`** | the viewer exported a .jsonl |
| `logging.report.sent` | `logging` | info | ios/android | **`kind`**, **`count`**, **`status`** | crash/hang reports were uploaded |
| `logging.ring.trimmed` | `logging` | trace | ios/android | **`bytes`** | the ring buffer was trimmed to ~2 MB |
| `logging.upload` | `logging` | debug | ios/android | **`entries`**, **`bytes`**, **`status`**, `retry_after_s`, `preroll` (bool) | a log batch was uploaded (never logged into the batch it reports on twice) |
| `logging.upload.failed` | `logging` | warning | ios/android | **`error`**, `status`, `entries` | an upload failed or was rejected (session uploads keep their lines for the next try; error uploads drop theirs) |

### mail

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `mail.sent` | `mail` | info | server | **`kind`**, **`status`**, `recipients` | an email was sent, logged, blocked or failed (never addresses or body) |

### map

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `map.first_render` | `map` | info | ios/android | **`ms`**, `pins`, `clustered` (bool) | the Map tab drew its first pins (also `perf_map_first_render`) |
| `map.fit` | `map` | trace | ios/android | **`pins`**, `reason` (`open`/`reselect`/`filter`) | the camera fit the pins |
| `map.pin.selected` | `map` | debug | ios/android | **`location_id`** | a pin was tapped |
| `map.route.shown` | `map` | debug | ios/android | **`location_id`**, **`kind`** (`route`/`estimate`), `min` | a walking route / estimate was drawn |
| `map.tiles.error` | `map` | warning | ios/android | **`error`** | the map failed to load (e.g. a rejected Maps key) |

### net

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `net.app_status` | `net` | debug | ios/android | **`status`**, **`ms`** | `/api/app-status/` |
| `net.bundle.applied` | `net` | info | ios/android | **`content_version`**, `previous_version`, `source` (`join`/`foreground`/`poll`/`push`/`pull`), `locations`, `items`, `notifications` | a new bundle replaced the shown one |
| `net.bundle.not_modified` | `net` | debug | ios/android | **`content_version`**, `source` | a bundle refresh answered 304 |
| `net.device.registered` | `net` | info | ios/android | **`status`**, `has_push_token`, `subscribed`, `has_live_activity_token` | `POST devices/` |
| `net.image.failed` | `net` | warning | ios/android | **`error`**, `status`, `kind`, `domain` | an image download failed |
| `net.image.fetched` | `net` | debug | ios/android | **`ms`**, `bytes`, `status`, `kind` (`location`/`logo`/`flyer`) | an image download finished (no URL) |
| `net.offline_notice` | `net` | notice | ios/android | **`shown`** (bool), `failures` | the offline notice appeared / cleared |
| `net.poll.scheduled` | `net` | trace | ios/android | **`interval_s`** (60 or 300), `has_push_token` | the safety poll interval was (re)set |
| `net.reachability` | `net` | info | ios/android | **`net`** (`wifi`/`cell`/`none`/`other`), `constrained`, `expensive` | the network path changed |
| `net.request.failed` | `net` | warning | ios/android | **`method`**, **`path`**, **`req_id`**, **`ms`**, **`error`** (`timeout`/`offline`/`tls`/`dns`/`cancelled`/`decode`/`other`), `domain`, `code` | an API call got no HTTP answer, or the body didn't decode |
| `net.request.finished` | `net` | debug | ios/android | **`method`**, **`path`**, **`status`**, **`ms`**, **`req_id`**, `bytes`, `cache` (`304`/`etag`/`none`), `attempt` | an API call got an HTTP answer (any status) |
| `net.request.retry` | `net` | info | ios/android | **`path`**, **`req_id`**, **`reason`** (`401`/`backoff`) | the call is retried (after re-attesting on 401) |
| `net.request.started` | `net` | trace | ios/android | **`method`**, **`path`**, **`req_id`** | an API call is sent (`X-Request-Id` = `req_id`) |
| `net.route.fetched` | `net` | debug | ios/android | **`ms`**, **`ok`**, `fallback` (bool: dashed estimate), `m`, `legs` | a walking route (MKDirections / Routes API) |
| `net.usage.flushed` | `net` | debug | ios/android | **`entries`**, **`status`**, `retry` (bool) | a usage batch was sent |

### perf

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `perf.frame_drops` | `perf` | debug | ios/android | **`screen`**, **`dropped`**, `ms` | janky frames on a screen (when measured) |
| `perf.hang` | `perf` | warning | ios/android | **`ms`**, `signpost` (the interval running, if any) | Debug/Dev builds: the main thread didn't answer for > 100 ms |
| `perf.metric` | `perf` | debug | ios/android | **`name`** (an API-014 metric, e.g. `perf_bundle_fetch`), **`bucket`** | a value went into the anonymous perf counts |
| `perf.signpost` | `perf` | debug | ios/android | **`name`** (`launch`/`bundle_fetch`/`bundle_decode`/`bundle_apply`/`bundle_save`/`planner`/`map_first_render`/`search_index`), **`ms`** | an `OSSignposter` interval / Android `Trace` section ended |

### plan

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `plan.edit` | `planner` | info | ios/android | **`ops`** (list of op names: `replace`/`remove`/`add`/`move`/`keep`/`unkeep`/`constraint`), **`source`** (`assistant`/`plan`/`live`/`siri`/`appfunction`), `applied` (bool), `removed`, `added`, `moved`, `ms` | a plan edit was previewed or applied (assistant spec §4; never the typed text) |
| `plan.undo` | `planner` | info | ios/android | **`depth`** (undo stack size after), `ok` (bool) | the last plan edit was undone |

### planner

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `planner.availability` | `planner` | info | ios/android | **`status`** (`available`/`downloadable`/`downloading`/`unavailable`), `reason` | the on-device model's availability |
| `planner.changed` | `planner` | notice | ios/android | **`removed`**, **`moved`** | a content update changed the plan ("Your plan changed") |
| `planner.extract` | `planner` | info | ios/android | **`ms`**, **`ok`** (bool), `model` (`foundation_models`/`gemini_nano`/`rules`), `liked_tags`, `disliked_tags`, `days` (counts) | preferences were extracted |
| `planner.request` | `planner` | info | ios/android | **`query_len`**, `source` (`card`/`ask`/`onboarding`/`example`) | a plan was asked for (never the text) |
| `planner.run` | `planner` | info | ios/android | **`ms`**, **`items`**, `candidates`, `days`, `meals`, `pace` | the planner made a plan (also `perf_planner_ms`) |
| `planner.swap` | `planner` | info | ios/android | **`item_id`**, `alternatives` | Swap was used |

### push

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `push.dropped` | `push` | warning | ios/android | **`type`**, **`reason`** | a push the app couldn't use (bad payload, no event) |
| `push.handled` | `push` | info | ios/android | **`type`**, **`action`** (`refreshed`/`skipped_not_newer`/`shown`/`ignored_other_event`/`urgent`), `ms`, `delay_ms` (the 0–10 s random delay) | the app finished handling it |
| `push.content.scheduled` | `push` | info | server | **`delay_ms`** (0: sent at once), `joined` (true: a follow-up was already waiting and sends this change too), `pending_s` (how long that follow-up has waited) | an attendee-visible change was committed and its silent `content_updated` push is due (API-026: the first at once, later ones within 15 s grouped into one follow-up); every one is followed by `push.content.sent` from the same dyno, or the push was lost |
| `push.content.sent` | `push` | info | server | **`kind`** (`draft`: preview phones only / `published`: attendees and preview phones), **`content_version`**, **`attendees`** / **`previews`** (devices with a push token targeted), **`delivered`**, **`failed`**, **`skipped`** (no APNs / FCM credentials), **`ms`** (sending), `waited_ms` (from the change to the send), `reasons` (failures by APNs / FCM reason, e.g. `BadDeviceToken`, `Unregistered`, `TopicDisallowed`), `preview_results` (each preview phone: `<device_ref>:<platform>:<result>`), `trigger` (`timer` / `exit`) | a silent content push went out (warning when one failed or none was delivered) |
| `push.content.timer_lost` | `push` | warning | server | **`pending_s`** | a waiting follow-up push never ran (its thread died); replaced by a new one |
| `push.opened` | `push` | info | ios/android | **`type`**, `notification_id` | the user tapped a notification |
| `push.permission` | `push` | notice | ios/android | **`status`** (`granted`/`denied`/`provisional`/`not_determined`), `asked` (bool) | notification permission changed or was asked |
| `push.received` | `push` | info | ios/android | **`type`** (`notification`/`content_updated`/`liveactivity`/`unknown`), `priority`, `content_version`, `notification_id`, `state` | a push arrived (foreground or background) |
| `push.token` | `push` | info | ios/android | **`kind`** (`apns`/`fcm`), `changed` (bool), `length` | the system gave the app a push token (never the token) |
| `push.token.failed` | `push` | warning | ios/android | **`error`**, `domain`, `code` | push registration failed |

### search

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `search.open` | `search` | debug | ios/android | **`kind`** (`schedule`/`location`/`notification`/`event`), **`id`** | a result was opened |
| `search.query` | `search` | debug | ios/android | **`query_len`**, **`results`**, **`ms`**, `time_words` (bool), `source` (`sheet`/`tab`/`suggestion`) | a search settled (never the text, except dev builds: `query`) |

### server

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `server.event.hidden` | `server` | info | server | **`event_id`**, **`hidden`** (true = hidden, false = shown again), `archived` (hiding ended a published event) | an organizer or staff hid an event from their event lists or showed it again (console event_status hide / unhide, Ask Attnd and MCP hide_event / unhide_event) |
| `server.event.unpublished_batch` | `server` | info | server | **`event_ids`** (the events moved back to draft), **`count`**, `refused` (how many ids in the batch were left as they were: unknown, not theirs, not published, the DEMO event) | staff moved several events back to draft with one approval (unpublish_events over Ask Attnd / MCP) |
| `server.event.delete_refused` | `server` | info | server | **`event_id`**, `where` (`console`) | deleting an event was refused because its paid or open invoices or its payments are kept (platform_admin.models.protect_billing); the organizer is offered Hide |
| `server.event.created_by_staff` | `server` | info | server | **`event_id`**, **`for_someone_else`** (true = an owner email was given, false = the staff member owns it) | staff created a regular draft event from the Platform or over Ask Attnd / MCP (create_event, create_event_for_owner) |
| `server.billing.price_set` | `server` | info | server | **`event_id`**, **`plan`** (`standard` / `studio`), **`voided`** (open invoices at the old amount made void), `price_usd` (the event's own price; empty = back to the platform price), `via` (`platform`: the Platform page, Ask Attnd, MCP; `journey`: the customer journey on dev) | an event's own plan price was set or cleared (set_event_price on the Platform event page, Ask Attnd, MCP; the customer journey's stripe.pay step on dev) |
| `server.billing.refunded` | `server` | info | server | **`event_id`**, **`invoice`** (its number), **`amount_usd`** (this refund), **`status`** (`partial` / `full`: the invoice's refund status after it), **`via`** (`stripe`: a card payment refunded through Stripe from the Platform, Ask Attnd or MCP; `manual`: a payment recorded by hand, only recorded; `stripe_dashboard`: made in Stripe, recorded from the `charge.refunded` webhook), `back_to_free` (the event went back to the Free plan) | an invoice was refunded (refund_invoice on the Platform event page, Ask Attnd, MCP) or a refund made in Stripe was recorded |
| `server.books.statement_imported` | `server` | info | server | **`lines`** (lines read), **`new`** (not imported before), **`duplicates`** (already imported, skipped), **`payouts`** (Stripe payouts recognised), **`suggested`** (possible matches waiting), **`drafts`** (draft expenses and owner entries made). Never the descriptions or amounts | a bank statement CSV was imported into the books (upload_bank_statement) |
| `server.books.stripe_permission` | `server` | warning | server | **`type`** (the Stripe error class), **`mode`** (`test` / `live`), **`via`** | the Stripe key could not read balance transactions (a restricted key without Balance: Read); the books say which permissions to add |
| `server.books.stripe_sync` | `server` | info | server | **`status`** (`ok` / `failed` / `permission`), **`fetched`** (balance transactions read), **`created`** (new rows), **`updated`** (rows Stripe changed since), **`via`** (`scheduler` / `button`: Sync now, Ask Attnd, MCP / `command`: `manage.py sync_stripe_books`), **`mode`** (`test` / `live`: the key's mode, never the key), **`ms`** | a Stripe sync of the books ran (Platform → Books; platform_admin/books_stripe.py) |
| `server.exception` | `server` | error | server | **`logger`**, `func`, `line`, `module` | an exception logged with its traceback (logger.exception, a 500, a failed task); `error` holds type, stack and fingerprint |
| `server.log` | `server` | warning | server | **`logger`**, `func`, `line`, `module` | a Python log line at warning or above (Django, our code, libraries), with the context of its request or task |
| `server.mcp.confirm` | `server` | info | server | **`tool`**, **`path`** (`chat` = an approval prompt in the chat / `link` = the confirmation link), `outcome` (`accept`/`decline`/`cancel`/`timeout`/`error`/`no_capability`/`no_back_channel`/`guarded`/`stale`), `protocol` | an MCP always-ask tool call was answered: approved or declined in the chat (elicitation), or given the confirmation link, and why |
| `server.preview.poll` | `server` | info | server | **`outcome`** (`changed`: newer at once / `changed_waiting`: changed while it waited / `timeout`: nothing in ~25 s / `busy`: a cap was reached, `retry_after` 15 / `not_preview`: not a live preview phone, `retry_after` 300), **`since`**, **`version`**, **`path`** (`asgi`: waited on the event loop / `thread`: waited in a Django thread / `none`), `wait_ms`, `device_ref` (first 8 hex of SHA-256 of the device id), `timeouts` (timeouts summarised since this phone's last record) | a preview phone's `GET events/<id>/changes/` was answered (API-026); every answer except timeouts, which are logged at most every 5 minutes per phone with their count |
| `server.sandbox.created` | `server` | info | server | **`sandbox_ref`** (first 8 hex of the sandbox id), **`live`** (sandboxes live now, this one included), `event_code` (the copy's code) | See it work's remote-control demo made a visitor's copy of DEMO (home/sandbox.py; no visitor identifier is logged) |
| `server.sandbox.expired` | `server` | info | server | **`sandboxes`** (how many were deleted), `actions` (buttons pressed in them, together) | remote-control copies of DEMO past their hour were deleted (run_scheduled_tasks, or before a new one is made) |
| `server.sandbox.refused` | `server` | info | server | **`reason`** (`rate_limited`: too many from one address / `full`: the cap of live sandboxes / `no_demo`: no DEMO event / `error`: making the copy failed), `live` | See it work couldn't make a remote-control demo; the page shows DEMO's own join QR instead (level warning for `full` and `no_demo`, error for `error`) |
| `server.journey.started` | `server` | info | server | **`run`** (the run's token), `web_sha` (the commit dev runs) | a customer journey run started on dev (journey.yml's setup job; docs/system/journey.md) |
| `server.journey.finished` | `server` | info | server | **`run`**, **`status`** (`passed` / `failed` / `blocked` / `cancelled`) | a customer journey run ended (journey.yml's teardown job) |
| `server.journey.cleanup` | `server` | info | server | **`run`**, `ms`, and how many of each the run made were deleted: `stripe_customers` (`stripe_errors` not deleted), `devices_deleted` (its CI devices), `devices_left` (real phones that left its events), `events`, `prospects`, `jobs` (AI imports), `accounts` | a customer journey run's teardown deleted what the run made (only its own rows) |
| `server.journey.stripe_cleanup_failed` | `server` | warning | server | **`type`** (the exception's type) | a customer journey cleanup couldn't delete a Stripe test-mode customer (it stays in Stripe's sandbox) |
| `server.pitch_page.created` | `server` | info | server | **`prospect_id`**, **`page_id`** (the pitch page row; the token is never logged) | staff made a prospect's pitch page link, attnd.app/for/<token>/ (prospects/pitch_page.py: the console, Ask Attnd or MCP pitch_page_link) |
| `server.pitch_page.revoked` | `server` | info | server | **`prospect_id`**, **`pages`** (links revoked), `views` (their views together) | staff revoked a prospect's pitch page link (revoke_pitch_page_link); the page answers a friendly 404 from then on |
| `server.request` | `server` | info | server | **`method`**, **`path`**, **`status`**, **`ms`**, **`req_id`** | the server handled a request it keeps (errors, slow, sampled, debug sessions); warning ≥ 400, error ≥ 500 |

### share

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `share.created` | `ui` | info | ios/android | **`target`** (`plan`/`item`), **`items`**, `payload_len`, `via` (`share_sheet`/`qr`/`copy`) | a share link was made (API-015; never the link) |
| `share.opened` | `ui` | notice | ios/android | **`target`** (`plan`/`item`), **`items`**, `known` (ids found in the bundle), **`action`** (`viewed`/`use`/`merge`), `joined` (bool: the link joined the event) | a shared plan link was opened in the app |

### storage

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `storage.bundle.failed` | `storage` | error | ios/android | **`op`** (`save`/`restore`), **`error`** | reading or writing it failed |
| `storage.bundle.restored` | `storage` | info | ios/android | **`bytes`**, **`ms`**, **`content_version`**, `age_s` | the saved bundle was loaded at launch |
| `storage.bundle.saved` | `storage` | debug | ios/android | **`bytes`**, **`ms`**, **`content_version`** | the bundle was written to disk |
| `storage.images.prefetch` | `storage` | debug | ios/android | **`total`**, **`fetched`**, `failed`, `ms` | an image prefetch round finished |
| `storage.images.pruned` | `storage` | debug | ios/android | **`files`**, **`bytes`** | unreferenced images were deleted |
| `storage.prefs.migrated` | `storage` | notice | ios/android | **`from`**, **`to`** | stored preferences were migrated |

### task

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `task.run` | `task` | info | server | **`name`**, **`outcome`**, **`ms`**, `trigger`, `event_id`, `attempt`, `detail` | a background task / scheduler step / AI job / Studio run finished (`outcome` ok/failed/skipped; failed = error) |
| `task.ingest.no_content` | `task` | warning | server | **`kind`**, **`trigger`**, `job_id`, `pages`, `statuses` | an AI import, refresh or Fill in details got no text from its sources (a site that blocks readers, needs a sign-in or is down): an expected outcome, not an error. The job ends with a message saying what to do (another page, pasted text, a flyer); its task run is `skipped`; a watched refresh backs off those pages |
| `task.ingest.pages` | `task` | info | server | refused: {HTTP status: count}; followed: the event's own site found from a listing page; alternate: a public page about the same edition, used because the event's own site refuses AttndBot | an AI import or refresh read its websites: how many pages were used, refused (by HTTP status), failed or skipped for robots.txt (the job keeps every page's status, time and bytes; jobs(job_id) shows them) |
| `task.ingest.schedule_retry` | `task` | info | server | before / after: schedule items of the first extraction and of the schedule-only second look; previous: items in the last import of the same prospect; sources: schedule pages and files read again; kept: which result was kept (first / retry) | an AI import read schedule sources but its extraction returned no items or far fewer than the prospect's last import: the schedule sources alone were read again (Claude Haiku) and the better result kept |
| `task.ingest.image_dropped` | `task` | warning | server | images: how many images were left out of the retried call; reason: the API's error, shortened | Claude refused an image the AI import sent (its dimensions or size, after Attnd downscaled it): the call was retried once without it |
| `task.ingest.no_event_retry` | `task` | warning | server | keys: the top-level keys of the answer that had no event name (names only, never values) | The AI import's answer had no event name (the submit tool's input isn't held to the schema): the sources were read once more before the import says there is no event |
| `task.ingest.unread` | `task` | warning | server | hosts: the sites that gave nothing (their host names); reasons: why, one per host (refused with HTTP 403, closed the connection, not there...); alternate: the other page used instead, when one named the edition; rejected: alternate pages turned down because they did not name the event and its edition | a prospect's AI import couldn't read the event's own website: the event was built from another page that names this edition, or from the prospect's details only, and the job says so up front |
| `task.ingest.places_refused` | `task` | warning | server | refused: Google place searches and geocodes answered "nothing" because a Google quota ran out (attnd/google.py); unpinned: the import's places left without a pin; alternate_search: true when the search for another public page about the edition was the one refused | an AI import's Google lookups were refused for a quota (a per-day or per-minute limit): the pins or the other-page search it needed were not made, and the job says so instead of reporting the places as not found |
| `task.ingest.items_dropped` | `task` | info | server | dropped: schedule items the extraction gave that had no day or time to save; names: the first few item names | an AI import created an event and left out schedule items that had neither a day nor a time (the job says which) |
| `task.scheduler.db_wait` | `task` | warning | server | **`attempts`**, **`ms`**, **`ok`** | the scheduler needed more than one try to reach the database before its steps (`ok` true: info) or gave up (`ok` false: this run is skipped, the next one 10 minutes later does the work) |
| `task.scheduler.history_purge` | `task` | info | server | **`runs`**, **`steps`**, **`attachments`**, **`sessions`**, **`calls`**, **`days`**, `more` | the scheduler deleted Ask Attnd chat history (runs with their steps, proposals and attachments; a conversation goes whole once its last activity is older than `days`) and MCP history (sessions with their calls) past CHAT_HISTORY_DAYS; one line per scheduler run that deleted something; `more` true: a table hit the batch cap and the next run continues |
| `task.job.record_failed` | `task` | warning | server | **`where`**, **`name`**, `type` | the job-run row of a background job (Platform → Jobs, background/runs.py) could not be written at its start or end (`where` start / finish); the job itself runs on |
| `task.job.lost` | `task` | warning | server | **`name`**, **`key`**, **`why`** | the scheduler's jobs step closed a job run that still said running but whose worker is gone (a newer run of the same job started, its own row has ended, or nothing heard for 6 h) |
| `task.job.stuck` | `task` | error | server | **`name`**, **`key`**, **`minutes`**, **`threshold`** | a background job has been running longer than its kind's limit (`threshold` minutes; scheduler steps 15, AI imports 20, Studio and Ask Attnd runs their own cap + 5, others 30-45): once per run, an error group per kind, so the alert email goes out |
| `task.job.failing` | `task` | error | server | **`name`**, **`failures`**, **`hours`** | one kind of background job failed `failures` times in a row within `hours` (Platform → Jobs): once per streak, an error group per kind, so the alert email goes out |
| `task.job.action` | `task` | info | server | **`action`**, **`name`**, **`key`**, **`ok`** | a staff member stopped or retried a background job from Platform → Jobs (`action` stop / retry; Ask Attnd `stop_job` / `retry_job`, always ask) |
| `task.job.cost_forecast` | `task` | warning | server | **`spent_usd`**, **`projected_usd`**, **`alert_usd`** | this month's AI spend, projected in a straight line to the month's end, passes the platform alert before the spend itself does (once a month; Platform → Jobs shows the forecast) |

### tickets

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `tickets.door.manifest` | `tickets` | info | ios/android | **`event_id`**, **`tickets`**, **`status`**, `ms`, `bytes`, `cache` | the door ticket list was downloaded (or `304`) *(parked)* |
| `tickets.door.revocations` | `tickets` | debug | ios/android | **`count`**, `cursor` | revocations fetched *(parked)* |
| `tickets.door.scan` | `tickets` | info | ios/android | **`result`** (`ok`/`duplicate`/`revoked`/`void`/`invalid`/`wrong_day`/`unreadable`), **`offline`** (bool), `kind` (`in`/`out`), `manual` (bool), `ms` | one scan, as the device judged it *(parked)* |
| `tickets.door.signin` | `tickets` | info | ios/android | **`step`**, `events` (count), `error` | door mode sign-in *(parked)* |
| `tickets.door.sync` | `tickets` | info | ios/android | **`sent`**, **`status`**, `flagged`, `queued`, `ms` | a batch of check-ins was uploaded *(parked)* |
| `tickets.mine.fetched` | `tickets` | info | ios/android | **`status`**, **`count`**, `ms`, `cache` (`304`/`none`), `offline` (bool) | My tickets loaded (or shown from the stored copy) *(parked)* |
| `tickets.mine.signin` | `tickets` | info | ios/android | **`step`** (`code_sent`/`verified`/`failed`), `error` | the email-code sign-in for My tickets *(parked)* |
| `tickets.qr.shown` | `tickets` | debug | ios/android | **`event_id`**, `offline` (bool) | a ticket's QR was shown *(parked)* |
| `tickets.wallet.add` | `tickets` | info | ios/android | **`platform`** (`apple`/`google`), **`ok`** (bool), `error` | Add to Apple Wallet / Save to Google Wallet *(parked)* |

### ui

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `ui.action` | `ui` | debug | ios/android | **`name`** (`heart`/`unheart`/`refresh`/`share`/`directions`/`copy_support`/`tour`/…), `id`, `event_id` | a user action worth seeing in a timeline |
| `ui.banner` | `ui` | debug | ios/android | **`kind`** (`update`/`urgent`/`offline`/`demo`/`ended`/`update_available`), **`shown`** (bool) | a banner appeared / was dismissed |
| `ui.error.shown` | `ui` | warning | ios/android | **`kind`** (`join`/`lookup`/`refresh`/`scan`/`other`), `status` | an error message was shown to the user |
| `ui.hang` | `ui` | warning | ios/android | **`ms`** | the main thread was blocked > 250 ms (debug sessions only) |
| `ui.layout_loop` | `ui` | warning | ios | **`view`** (`reserved_region`), **`changes`** (changes allowed per second before the next was held) | a view that measures its own layout kept changing it (a layout feedback loop); the change is held for a second |
| `ui.link_tap` | `ui` | info | ios/android | **`target`** (`event`/`involved`/`location`/`schedule_item`/`performer`), **`kind`** (the link's `kind`: `website`/`instagram`/…), `id` (the location or schedule item id), `host` (the link's host, never the full URL) | an attendee opened a link (API-036; also counted as usage `link_tap`) |
| `ui.screen` | `ui` | debug | ios/android | **`name`** (`launch`/`map`/`locations`/`location`/`schedule`/`schedule_item`/`flyer`/`updates`/`options`/`search`/`plan`/`onboarding`/`update_required`), `id` | a screen / tab / sheet appeared |

### usage

| Event | Category | Level | Sources | Fields | When |
|-------|----------|-------|---------|--------|------|
| `usage.link_tap` | `server` | info | server | **`event_id`**, **`target`** (`event`/`location`/`schedule_item`), **`kind`** (the link's kind), **`count`**, `host`, `platform` | the apps reported link taps (API-036 usage `link_tap`), one record per link and batch |
