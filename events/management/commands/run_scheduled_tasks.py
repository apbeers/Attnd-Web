"""
Periodic housekeeping. Add to Heroku Scheduler "every 10 minutes":

    python manage.py run_scheduled_tasks
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand

from events import push
from scrape import jobs, watch


# Dec 1, 2026 (dev): the scheduler dyno's first connection didn't open within the pool's 20 s while the database stalled
# (a trivial query on the web dyno took 2.8 s), the first step failed and the whole run stopped with it. The run now
# starts once the database answers: up to DB_ATTEMPTS tries (each the pool's timeout), DB_PAUSE_SECONDS apart.
DB_ATTEMPTS = 3
DB_PAUSE_SECONDS = 10


def wait_for_database(attempts=DB_ATTEMPTS, pause=DB_PAUSE_SECONDS, sleep=None):
    """True once a connection answers `SELECT 1`. Returns (ok, tries, ms)."""
    import time

    from django.db import OperationalError, connection
    sleep = sleep or time.sleep
    started = time.monotonic()
    for attempt in range(1, attempts + 1):
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
            return True, attempt, round((time.monotonic() - started) * 1000)
        except OperationalError:  # Not logged: the caller logs task.scheduler.db_wait with the tries
            if not connection.in_atomic_block:
                connection.close()  # a half-open connection goes back; the next try asks the pool afresh
            if attempt < attempts:
                sleep(pause)
    return False, attempts, round((time.monotonic() - started) * 1000)


def keep_demo_current(stdout=None):
    """Reload the demo event (same id, same owner) when it is about to end or has ended."""
    from datetime import timedelta

    from django.conf import settings
    from django.utils import timezone

    from events.models import Event
    code = getattr(settings, 'DEMO_EVENT_CODE', '')
    event = Event.objects.filter(event_code=code.upper()).select_related('user').first() if code else None
    if event is None:
        return False
    if event.timing == 'now' and event.effective_end - timezone.now() > timedelta(hours=12):
        return False
    args = ['load_demo_event', '--code', code]
    if event.user_id:
        args += ['--owner', event.user.email]
    call_command(*args, stdout=stdout)
    return True


class Command(BaseCommand):
    help = 'Send due notifications, check watched event websites, recover stuck jobs, expire trials.'

    def handle(self, *args, **options):
        import time

        from diagnostics import capture
        self.started = time.monotonic()
        try:
            with jobs.one_off():  # this dyno's AI job threads run only what it queued itself
                self._handle()
        finally:
            from events import push
            push.flush()  # content pushes this run scheduled (DEMO reloads, plan suggestions) go out before it exits
            capture.flush()  # this one-off dyno exits soon: write the task runs and records now

    def _handle(self):
        from diagnostics import log
        from diagnostics.log import task_run

        ok, tries, ms = wait_for_database()
        if not ok:
            log.warning('task.scheduler.db_wait', f'The database did not answer after {tries} tries ({ms} ms): '
                        'this run is skipped, the next one does the work', attempts=tries, ms=ms, ok=False)
            self.stdout.write('database unavailable: run skipped')
            return
        if tries > 1:
            log.info('task.scheduler.db_wait', f'The database answered on try {tries} ({ms} ms)', attempts=tries, ms=ms,
                     ok=True)

        def step(name, fn, guarded=True):
            """One scheduler step as a task run `scheduler:<name>` (docs/shared/logging.md); guarded steps never stop the
            others (their failure is a failed task run with its traceback)."""
            with task_run(f'scheduler:{name}', trigger='scheduler', reraise=not guarded) as task:
                result = fn()
                if result not in (None, '', 0, False, {}, []):
                    task.detail = str(result)[:300]
                return result

        sent = step('notifications', push.send_due_notifications, guarded=False)
        recovered = step('recover_jobs', jobs.recover_stale, guarded=False)
        from studio.agent import recover_stale as recover_studio_runs
        step('recover_studio', recover_studio_runs, guarded=False)  # Studio AI runs interrupted by a restart
        from agent.loop import recover_stale as recover_agent_runs
        step('recover_agent', recover_agent_runs, guarded=False)  # Ask Attnd runs interrupted by a restart; unanswered confirmations after a day
        watched, queued = step('watch', watch.check_watched_events, guarded=False)
        # Platform → Jobs (platform_admin/jobs.py): runs whose worker is gone are closed, stuck runs and kinds failing
        # in a row are alerted (error records → the error group email), the month's AI cost forecast is checked.
        from platform_admin import jobs as job_runs
        step('jobs', job_runs.watch)

        def purge_expired():
            from attestation.views import purge_expired_nonces
            from console.undo import purge as purge_undo
            from console.user_sessions import purge as purge_sessions
            from platform_admin.models import EmailLog
            purge_expired_nonces()
            purge_undo()  # Undo entries a day past their 24 h
            purge_sessions()  # signed-in sessions that have ended (Account → Signed in on other devices)
            EmailLog.purge()  # the Emails log keeps EMAIL_LOG_DAYS (90) days
        step('purge_expired', purge_expired, guarded=False)
        from agent import retention
        # Ask Attnd chat history and MCP sessions 90 days after their last activity (CHAT_HISTORY_DAYS; notes stay)
        step('purge_chat_history', retention.purge)
        from events import showcase
        step('showcase', showcase.refresh, guarded=False)  # the home page's showcase events stay happening now (dev only for now)
        from home.onboarding import purge_pending
        from home import sandbox, story_page
        if story_page.enabled():  # SEE_IT_WORK off (production for now): no sandboxes are made, nothing to do
            step('sandboxes', sandbox.purge)  # See it work's remote-control copies of DEMO, an hour after they were made

        def purge_stale():
            from datetime import timedelta

            from django.utils import timezone

            from events.models import Device
            purge_pending()  # home page composer submissions nobody signed up for, after a day
            # Privacy policy: device records unused for 12 months are deleted
            return Device.objects.filter(last_seen__lt=timezone.now() - timedelta(days=365)).delete()[0]
        step('purge_stale', purge_stale, guarded=False)
        self.stdout.write(f'notifications sent: {sent}; stale jobs recovered: {recovered}; '
                          f'websites checked: {watched}; AI updates queued: {queued}')

        # Diagnostics (docs/shared/logging.md §6): retention per level, the 300 MB cap, bounded batches. Cheap when there is
        # nothing to delete, so it runs every time.
        from diagnostics.purge import purge as purge_diagnostics
        purged = step('purge_logs', purge_diagnostics)
        if purged:
            self.stdout.write('diagnostics purged: ' + ', '.join(f'{k} {v}' for k, v in purged.items() if v))

        # App versions (events/versions.py): today's and yesterday's active devices per version (idempotent, every run),
        # and VERSION_DAYS_KEPT days of those snapshots and of the API request counts.
        from events import versions
        step('versions', versions.daily)

        # Platform → Books (platform_admin/books.py): the Stripe sync every 6 hours, receipts no expense uses.
        from platform_admin import books
        step('books', books.scheduled)

        # Emails the mail service refused for now (platform_admin/outbox.py); the task worker sends them sooner.
        from platform_admin import outbox
        step('waiting_emails', outbox.flush)

        # Staff alerts (platform_admin/alerts.py): the visitor digest, the weekly summary, unpaid started events and the
        # daily AI spend, each once (its dedupe key); the alert log and visit sessions past their days.
        from platform_admin import alerts as staff_alerts
        step('staff_alerts', staff_alerts.scheduled)

        from attnd import indexnow
        step('indexnow', indexnow.flush)  # IndexNow: the queued page changes, one POST per host (production only)
        # Idempotent and cheap: delete unclaimed trial events past their expiry
        step('trials', lambda: call_command('expire_trial_events', stdout=self.stdout), guarded=False)

        # The demo event (store reviewers and sales demos use it) must always be happening now.
        step('demo', lambda: keep_demo_current(self.stdout), guarded=False)
        from events.management.commands.seed_test_data import keep_schedule_only_current
        step('schedule_only_sample', keep_schedule_only_current)  # LSPS2026 (API-034) stays happening now

        # The home page gallery's covers (events/covers.py) for test / showcase events that never got a look.
        from events import covers
        step('covers', lambda: covers.refresh_due(self.stdout))

        # Prospects (staff): a discovery run when its schedule is on and due (inline; never overlaps another run).
        from prospects.schedule import maybe_run
        run = step('prospects', maybe_run)
        if run is not None:
            self.stdout.write(f'prospects run {run.pk}: {run.status}, {run.new} new, ${run.cost_usd:.4f}')

        # API-021: "Plan your day" suggestions of events whose content changed (Claude Haiku 5.5; skipped without a key).
        from events.plan_suggestions import refresh_due
        refreshed = step('plan_suggestions', refresh_due)
        if refreshed:
            self.stdout.write(f'plan suggestions refreshed: {refreshed}')

        # API-035: the About summaries of events whose About text changed (Claude Haiku; skipped without a key).
        from events.about_summary import refresh_due as summaries_due
        summarised = step('about_summary', summaries_due)
        if summarised:
            self.stdout.write(f'about summaries refreshed: {summarised}')

        # F5: with the database task queue and no `tasks` dyno, drain what is due (≤ 4 minutes, before the next run).
        import background
        if background.database_queue():
            call_command('run_tasks', once=True, max_seconds=240, stdout=self.stdout)

        # Inline jobs run in daemon threads; give them time to finish in this one-off dyno (Heroku stops a scheduler
        # dyno by the next run, 10 minutes after it started).
        import threading
        import time

        from django.db import connection
        if not connection.in_atomic_block:
            connection.close()  # the wait below needs no connection: give it back while the job threads finish
        deadline = max(self.started + 510, time.monotonic() + 60)
        while time.monotonic() < deadline and any(t.name.startswith('ingest-') for t in threading.enumerate()):
            time.sleep(2)
