"""
Periodic housekeeping. Add to Heroku Scheduler "every 10 minutes":

    python manage.py run_scheduled_tasks
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand

from events import push
from scrape import jobs, watch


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
            capture.flush()  # this one-off dyno exits soon: write the task runs and records now

    def _handle(self):
        from diagnostics.log import task_run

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
        from attestation.views import purge_expired_nonces
        purge_expired_nonces()
        from console.undo import purge as purge_undo
        purge_undo()  # Undo entries a day past their 24 h
        from console.user_sessions import purge as purge_sessions
        purge_sessions()
        from platform_admin.models import EmailLog
        EmailLog.purge()  # the Emails log keeps EMAIL_LOG_DAYS (90) days
        from events import showcase
        step('showcase', showcase.refresh, guarded=False)  # the home page's showcase events stay happening now (dev only for now)
        from home.onboarding import purge_pending
        purge_pending()  # home page composer submissions nobody signed up for, after a day  # signed-in sessions that have ended (Account → Signed in on other devices)
        # Privacy policy: device records unused for 12 months are deleted
        from datetime import timedelta
        from django.utils import timezone
        from events.models import Device
        Device.objects.filter(last_seen__lt=timezone.now() - timedelta(days=365)).delete()
        self.stdout.write(f'notifications sent: {sent}; stale jobs recovered: {recovered}; '
                          f'websites checked: {watched}; AI updates queued: {queued}')

        # Diagnostics (docs/shared/logging.md §6): retention per level, the 300 MB cap, bounded batches. Cheap when there is
        # nothing to delete, so it runs every time.
        from diagnostics.purge import purge as purge_diagnostics
        purged = step('purge_logs', purge_diagnostics)
        if purged:
            self.stdout.write('diagnostics purged: ' + ', '.join(f'{k} {v}' for k, v in purged.items() if v))

        from attnd import indexnow
        step('indexnow', indexnow.flush)  # IndexNow: the queued page changes, one POST per host (production only)
        # Idempotent and cheap: delete unclaimed trial events past their expiry
        call_command('expire_trial_events', stdout=self.stdout)

        # The demo event (store reviewers and sales demos use it) must always be happening now.
        step('demo', lambda: keep_demo_current(self.stdout), guarded=False)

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

        # F5: with the database task queue and no `tasks` dyno, drain what is due (≤ 4 minutes, before the next run).
        import background
        if background.database_queue():
            call_command('run_tasks', once=True, max_seconds=240, stdout=self.stdout)

        # Inline jobs run in daemon threads; give them time to finish in this one-off dyno (Heroku stops a scheduler
        # dyno by the next run, 10 minutes after it started).
        import threading
        import time
        deadline = max(self.started + 510, time.monotonic() + 60)
        while time.monotonic() < deadline and any(t.name.startswith('ingest-') for t in threading.enumerate()):
            time.sleep(2)
