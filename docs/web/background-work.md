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

- **AI jobs** run in a daemon thread of the web dyno by default (`INGEST_RUN_INLINE=1`). To use a worker dyno instead: `heroku ps:scale worker=1` and set `INGEST_RUN_INLINE=0`.
- **django.tasks** (F5, `background/`): Django's tasks framework on our own Postgres queue
  (`background.backend.DatabaseBackend`, `QueuedTask`; claims with `SKIP LOCKED`, priority, `run_after`, results,
  3 attempts, stale RUNNING requeued after 30 min). Off by default (`TASKS_BACKEND=threads`: today's in-process threads,
  TASKS = Django's immediate backend). With `TASKS_BACKEND=database`, `background.enqueue` / the tasks in
  `events/tasks.py` (place images, plan suggestions with a 95 s `run_after`) go to the queue, run by the `tasks`
  dyno (`manage.py run_tasks`, Procfile, scaled to 0 by default) or, without one, by `run_scheduled_tasks`
  (`run_tasks --once --max-seconds 240`). AI imports keep their own `IngestJob` queue, Ask Attnd and Studio runs their
  threads (they need seconds, not minutes). Tests: `background/tests.py`.
- **Heroku Scheduler** (every 10 min): `python manage.py run_scheduled_tasks` — sends due notifications, checks watched event websites (AI only on change), re-queues interrupted jobs, purges diagnostics (retention + 250 MB cap), expires leftover trial events, finds gallery card covers, keeps the DEMO event happening now and runs a scheduled prospect discovery when it is on and due, and refreshes out-of-date "Plan your day" suggestions (API-021).
- **Push**: `events/push.py` (APNs token auth over HTTP/2, FCM HTTP v1). Platforms without credentials are skipped and logged. Urgent notifications (API-011) go to every device with a token (time-sensitive APNs alert, high-priority FCM data message) plus an APNs `liveactivity` update to every `Device.live_activity_token` in the event; at most `URGENT_MAX_PER_HOUR` (3) per event, beyond that they go out as normal. iOS tokens are sent per APNs topic (API-019, `send_apns_groups`): App Clip devices (`Device.app_clip`) on `APNS_CLIP_TOPIC` (default `<APNS_TOPIC>.clip`, Live Activities `+ .push-type.liveactivity`), the app's on `APNS_TOPIC`.
