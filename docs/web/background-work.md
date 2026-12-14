---
kind: reference
summary: AI jobs, django.tasks on Postgres, the 10-minute scheduler, push sending.
read-when: adding background or scheduled work, or changing push sending
owns:
  - "background/**"
  - "events/push.py"
  - "events/tasks.py"
  - "events/management/commands/run_scheduled_tasks.py"
---
# Background work

## Background work

- **AI jobs** run in runner threads of the web dyno by default (`INGEST_RUN_INLINE=1`), at most
  `scrape.jobs.MAX_RUNNING` (3) at once per process: more wait as queued and the runners take them in turn (oldest
  first), so a batch of 21 test event imports never asks the connection pool (`DB_POOL_MAX` 12, 10 s timeout) for 21
  connections at once. A runner gives its connection back between steps (the AI calls in between need none) and after
  every job. **Stale jobs**: a running job with no sign of life (a new step or a step's heartbeat) for 15 minutes,
  not in a runner of this process, has lost its worker: queued again once, failed the second time; queued jobs nobody
  took for 15 minutes while no job shows signs of life are started. The scheduler sweeps (`recover_stale`), and so
  does looking at jobs (`jobs.check`: the task tray, a job page, `task_status`; the sweep at most once a minute per
  process, the job looked at always; queued jobs nobody runs get a runner). By hand: `restart_import` (stops a stuck
  job, its old run abandoned so it saves nothing, and starts a copy; the prospect follows the new job) and
  `stop_import` (`console:task_restart`). The scheduler dyno runs only the jobs it queued itself (`jobs.one_off`) and
  waits for them until 8.5 minutes after it started. To use a worker dyno instead: `heroku ps:scale worker=1` and set
  `INGEST_RUN_INLINE=0`. Tests: `prospects/tests_imports.py`.
- **django.tasks** (F5, `background/`): Django's tasks framework on our own Postgres queue
  (`background.backend.DatabaseBackend`, `QueuedTask`; claims with `SKIP LOCKED`, priority, `run_after`, results,
  3 attempts, stale RUNNING requeued after 30 min). Off by default (`TASKS_BACKEND=threads`: today's in-process threads,
  TASKS = Django's immediate backend). With `TASKS_BACKEND=database`, `background.enqueue` / the tasks in
  `events/tasks.py` (place images, plan suggestions with a 95 s `run_after`) go to the queue, run by the `tasks`
  dyno (`manage.py run_tasks`, Procfile, scaled to 0 by default) or, without one, by `run_scheduled_tasks`
  (`run_tasks --once --max-seconds 240`). AI imports keep their own `IngestJob` queue, Ask Attnd and Studio runs their
  threads (they need seconds, not minutes). Tests: `background/tests.py`.
- **Job runs** (`background/runs.py`, `background.JobRun`; read by Platform → Jobs,
  [platform-and-billing](platform-and-billing.md) → Jobs): one row per background job, written when it starts (status
  `running`) and when it ends (`ok` / `failed` / `skipped`; the scheduler's `jobs` step closes rows whose worker is
  gone as `lost`). The wrapper is `diagnostics.log.task_run`, which every entry point already goes through (AI imports
  `ingest`, `studio:run`, `agent:run` / `agent:resume`, every `scheduler:<step>`, queued `task:<fn>`, and
  `prospects:discover` for discovery runs, manual or scheduled), so no job was reworked: two writes per job (an INSERT,
  an UPDATE). It keeps who / what it ran for (`user_id`, `event_id`), start, duration, the thread's CPU time, the
  process's peak RSS when it ended and how much that peak grew while it ran (`resource.getrusage`: cheap, process-wide,
  so concurrent threads share it), the AI calls the ledger made inside it (`credit.ledger.record` → `runs.note_ai`:
  cost, tokens, calls; each `AiSpend` row gets `job_run`), the History LogEntry ids it wrote (`console.history.record`
  → `runs.note_changes`, ≤ 200) and its error group's fingerprint when it failed. Its own row (IngestJob, StudioRun,
  AgentRun, ProspectRun, QueuedTask), log lines (`LogRecord.task`) and TaskRun (same name and start) are found by
  `key`, never copied. Nested jobs (a scheduler step that runs discovery) each get a row; the outer one counts what
  ran inside it. Push sends are never job runs (too noisy, already in the logs; names starting `push`).
  Recording never breaks a job: a failed write logs `task.job.record_failed` and the job runs on. Kept 90 days
  (`diagnostics.purge`, the scheduler's `purge_logs` step). Tests: `platform_admin/tests_jobs.py`.
- **Heroku Scheduler** (every 10 min): `python manage.py run_scheduled_tasks` first waits for the database (`wait_for_database`: `SELECT 1`, up to 3 tries of the pool's 20 s, 10 s apart; a wait is logged as `task.scheduler.db_wait`, and when it never answers the run is skipped with that warning, no error group: the next run does the work; it gives its connection back before waiting for its job threads), then — sends due notifications, checks watched event websites (AI only on change), recovers interrupted and orphaned AI jobs, watches the job runs (`jobs`: lost runs closed, `task.job.stuck` / `task.job.failing` alerts, the AI cost forecast; Platform → Jobs), purges expired nonces, Undo entries, signed-in sessions and the Emails log (`purge_expired`), purges diagnostics (retention + 250 MB cap) and Ask Attnd chat history and MCP sessions 90 days after their last activity (`agent.retention.purge`, `CHAT_HISTORY_DAYS`; batches of 500, at most 20 per table per run, one `task.scheduler.history_purge` line when anything went; Ask Attnd's notes stay), expires leftover trial events (`trials`), drops composer submissions nobody signed up for and devices unused for a year (`purge_stale`), finds gallery card covers, syncs Stripe into the books every 6 hours and deletes receipts no expense uses (`books`, [bookkeeping](bookkeeping.md)), sends the scheduled staff alerts once each (yesterday's visitor digest after 7:00 owner time, the Monday weekly summary, published events that started unpaid, the daily AI spend alert) and purges the alert log and visit sessions past their days (`staff_alerts`, `platform_admin/alerts.py`, [emails](emails.md) → Staff alerts), keeps the DEMO event and the schedule-only sample LSPS2026 (API-034, `schedule_only_sample`) happening now and runs a scheduled prospect discovery when it is on and due, and refreshes out-of-date "Plan your day" suggestions (API-021) and About summaries (`about_summary`, API-035).
- **Push**: `events/push.py` (APNs token auth over HTTP/2, FCM HTTP v1). Platforms without credentials are skipped and logged. Devices with `ci-` ids are never pushed to, except the customer journey's (`ci-journey-…`) on dev while `JOURNEY_CI_KEY` is set (`journey_pushes`, `pushable`; never on production), whose iOS tokens go to APNs' sandbox host (simulators) ([journey](../system/journey.md) → Live pushes). Urgent notifications (API-011) go to every device with a token (time-sensitive APNs alert, high-priority FCM data message) plus an APNs `liveactivity` update to every `Device.live_activity_token` in the event; at most `URGENT_MAX_PER_HOUR` (3) per event, beyond that they go out as normal. iOS tokens are sent per APNs topic (API-019, `send_apns_groups`): App Clip devices (`Device.app_clip`) on `APNS_CLIP_TOPIC` (default `<APNS_TOPIC>.clip`, Live Activities `+ .push-type.liveactivity`), the app's on `APNS_TOPIC`. Every send keeps each token's outcome (`SendResult.outcomes`: `delivered`, the APNs reason such as `BadDeviceToken` / `Unregistered` / `TopicDisallowed`, FCM's code such as `UNREGISTERED`, `HTTP <status>`, `request_failed`, `not_configured`) for the logs, never the tokens themselves. **Content pushes** (`content_changed`, API-026) wait in a timer thread of the process that made the change (a web request, an Ask Attnd or AI-job thread, the scheduler's one-off dyno); an `atexit` hook and the end of `run_scheduled_tasks` call `push.flush()`, which sends what still waits and waits for sends in flight, so a one-off dyno or a restart no longer drops them; a follow-up whose thread never ran (60 s past its delay) is replaced by the next change (`push.content.timer_lost`); no thread → sent inline. Each logs `push.content.scheduled` and `push.content.sent` (kind, version, targets, results, per preview phone; how to read them: [console](console.md) → Live editing). Tests: `events/tests_preview.py` (PushReliabilityTests, PollLogTests), `attnd/tests_asgi.py` (PreviewEndToEndTests).
