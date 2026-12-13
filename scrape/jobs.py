"""
Running AI import / refresh jobs.

Jobs are rows in IngestJob. They are picked up either by
  * runner threads in the web dyno (INGEST_RUN_INLINE, the default — no extra dyno needed), at most ``MAX_RUNNING``
    at once per process: the rest wait as queued and the runners take them in turn, so a batch of 21 imports never
    asks the connection pool for 21 connections at once (Nov 30, 2026), or
  * ``python manage.py process_ingest_jobs`` running as a Heroku worker dyno.
``python manage.py run_scheduled_tasks`` (Heroku Scheduler, every 10 minutes) recovers jobs whose worker is gone
(``recover_stale``) and starts scheduled refreshes; ``check()`` does the same when someone looks at their jobs.
"""

import collections
import logging
import os
import re
import threading
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.db import close_old_connections, connection, transaction
from django.utils import timezone

from events.models import Event
from scrape import diff
from scrape.models import Change, ChangeSet, IngestJob
from scrape.service import NoContent, scrape_event

logger = logging.getLogger(__name__)

TRIAL_USERNAME = 'trialuser'
# A running job with no sign of life (no new step, no heartbeat) for this long has lost its worker.
STALE_AFTER = timedelta(minutes=15)
# AI jobs running at once in one process (each needs a database connection between its long AI calls).
MAX_RUNNING = 3
CHECK_EVERY = timedelta(seconds=60)  # check(): the sweep at most once a minute per process


def trial_user():
    user, created = User.objects.get_or_create(username=TRIAL_USERNAME, defaults={'email': 'trial@attnd.app'})
    if created:
        user.set_unusable_password()
        user.save()
    return user


# ---------------------------------------------------------------------------
# Queueing
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_pending = collections.deque()  # job ids enqueued in this process, waiting for a free runner
_current = set()  # job ids a runner of this process is running now
_local = threading.local()
_state = {'active': 0, 'one_off': False, 'checked': None, 'seq': 0}


class one_off:
    """A one-off dyno (the scheduler): its runners take only the jobs it enqueued itself, never the web dyno's queue
    (the dyno exits after a few minutes)."""

    def __enter__(self):
        _state['one_off'] = True
        return self

    def __exit__(self, *exc):
        _state['one_off'] = False


def enqueue(job):
    """Start the job after the current transaction commits (it waits as queued while MAX_RUNNING others run)."""
    if getattr(settings, 'INGEST_RUN_INLINE', True):
        transaction.on_commit(lambda: _start_background(job.pk))
    return job


def _start_background(job_id):
    with _lock:
        _pending.append(job_id)
    kick()


def kick(orphans=False):
    """Start runner threads up to MAX_RUNNING for this process's waiting jobs (and, with `orphans`, one for queued
    jobs nobody runs, e.g. after a restart). Returns how many started."""
    started = 0
    with _lock:
        want = len(_pending) + (1 if orphans and not _state['one_off'] else 0)
        while _state['active'] < MAX_RUNNING and started < want:
            _state['active'] += 1
            _state['seq'] += 1
            started += 1
            threading.Thread(target=_thread_main, daemon=True, name=f'ingest-{_state["seq"]}').start()
    return started


def _next_local():
    with _lock:
        return _pending.popleft() if _pending else None


def _thread_main():
    """One runner: this process's waiting jobs first, then (web dyno) queued jobs nobody runs, until none is left.
    The connection goes back to the pool between steps and after every job."""
    _local.background = True
    try:
        while True:
            close_old_connections()
            job_id, claimed = _next_local(), False
            if job_id is None and not _state['one_off']:
                try:
                    job = claim_next()
                except Exception:
                    logger.exception('Could not take the next queued AI job')
                    job = None
                job_id, claimed = (job.pk if job else None), job is not None
            if job_id is None:
                with _lock:
                    if _pending:
                        continue
                    _state['active'] -= 1
                    return
            with _lock:
                _current.add(job_id)
            try:
                run_job(job_id, already_claimed=claimed)
            except Exception:
                # The job stays queued / running; recover_stale() or check() picks it up again.
                logger.exception('AI job %s could not run', job_id)
            finally:
                with _lock:
                    _current.discard(job_id)
                connection.close()
    finally:
        _local.background = False
        connection.close()


def _release_connection():
    """In a runner thread: give the connection back to the pool between steps (the AI calls in between take
    minutes and need none)."""
    if getattr(_local, 'background', False) and not connection.in_atomic_block:
        connection.close()


def claim(job_id):
    """Atomically move a queued job to running. Returns the job, or None if someone else took it."""
    with transaction.atomic():
        job = IngestJob.objects.select_for_update().filter(pk=job_id, status=IngestJob.QUEUED).first()
        if job is None:
            return None
        job.status = IngestJob.RUNNING
        job.started_at = timezone.now()
        job.progress = 'Starting…'
        job.save(update_fields=['status', 'started_at', 'progress'])
        return job


def claim_next():
    with transaction.atomic():
        qs = IngestJob.objects.select_for_update(skip_locked=True).filter(status=IngestJob.QUEUED).order_by('created_at')
        job = qs.first()
        if job is None:
            return None
        job.status = IngestJob.RUNNING
        job.started_at = timezone.now()
        job.progress = 'Starting…'
        job.save(update_fields=['status', 'started_at', 'progress'])
        return job


def last_activity(job):
    """When the job last showed it was alive: started, a step started, or a step's heartbeat."""
    seen = [job.started_at or job.created_at]
    for step in job.steps or []:
        for key in ('at', 'beat'):
            try:
                seen.append(datetime.fromisoformat(step[key]))
            except (KeyError, TypeError, ValueError):
                continue  # Not logged: an older step without the key
    return max(s for s in seen if s)


def is_stale(job, now=None):
    """Running, not in a runner of this process, and no sign of life for STALE_AFTER: its worker is gone."""
    if job.status != IngestJob.RUNNING:
        return False
    with _lock:
        if job.pk in _current:
            return False
    return last_activity(job) < (now or timezone.now()) - STALE_AFTER


def _recover(job):
    """A stale job: queued again once (runs here), failed the second time."""
    if job.result.get('retried', False):
        _fail(job, 'The job was interrupted twice (its worker stopped). Start it again with Try again '
                   '(restart_import).', force=True)
        return 'failed'
    job.status = IngestJob.QUEUED
    job.result = {**job.result, 'retried': True}
    job.save(update_fields=['status', 'result'])
    enqueue(job)
    return 'requeued'


def recover_stale():
    """Jobs whose worker is gone. A running job with no sign of life for STALE_AFTER is queued again once and failed
    the second time; queued jobs nobody took for STALE_AFTER, while no job shows signs of life, start here (at most
    MAX_RUNNING). Returns how many were recovered."""
    now = timezone.now()
    count = 0
    running = list(IngestJob.objects.filter(status=IngestJob.RUNNING))
    for job in running:
        if is_stale(job, now):
            _recover(job)
            count += 1
    if not any(not is_stale(j, now) for j in running):
        waiting = list(IngestJob.objects.filter(status=IngestJob.QUEUED, created_at__lt=now - STALE_AFTER)
                       .order_by('created_at').values_list('pk', flat=True)[:MAX_RUNNING])
        for pk in waiting:
            if getattr(settings, 'INGEST_RUN_INLINE', True):
                transaction.on_commit(lambda pk=pk: _start_background(pk))
            count += 1
    return count


def check(job=None):
    """When someone looks at jobs (the task tray, a job page, task_status): a stale job is recovered now instead of
    at the next scheduler run, and queued jobs nobody runs get a runner in this process. The sweep runs at most once
    a minute per process; the job looked at is always checked. Returns the job, fresh."""
    if job is not None and is_stale(job):
        _recover(job)
        job.refresh_from_db()
    if not getattr(settings, 'INGEST_RUN_INLINE', True) or _state['one_off']:
        return job
    now = timezone.now()
    if _state['checked'] and now - _state['checked'] < CHECK_EVERY:
        return job
    _state['checked'] = now
    recover_stale()
    if IngestJob.objects.filter(status=IngestJob.QUEUED).exists():
        transaction.on_commit(lambda: kick(orphans=True))
    return job


def restart(job, user, **changes):
    """Stop a job if it is still queued or running (its old run is abandoned: nothing it finds is saved) and start a
    copy, optionally with other inputs (`urls`, `text`, `instructions`, `result`). The prospect it was importing
    follows the new job. Returns the new job."""
    if job.status in (IngestJob.QUEUED, IngestJob.RUNNING):
        _fail(job, f'Stopped by {user.get_username() if user else "Attnd"} and started again.', force=True)
    keep = {k: v for k, v in (job.result or {}).items() if k in ('fallback_text', 'replaces_event_id', 'hints')}
    again = IngestJob.objects.create(
        kind=job.kind, trigger=job.trigger if job.trigger != IngestJob.TRIGGER_WATCH else IngestJob.TRIGGER_CONSOLE,
        event=job.event, created_by=job.created_by or user,
        urls=changes.get('urls', job.urls), text=changes.get('text', job.text),
        instructions=changes.get('instructions', job.instructions), timezone=job.timezone,
        studio_import=job.studio_import, testing_only=job.testing_only, result=changes.get('result', keep))
    from scrape import hooks
    hooks.job_restarted.send(sender=IngestJob, job=job, again=again)  # the prospect follows (prospects/apps.py)
    enqueue(again)
    return again


def stop(job, user, reason=''):
    """Mark a queued / running job failed by hand (a stuck "Importing…"); its old run, if any, is abandoned.
    Returns False when it had already finished."""
    if job.status not in (IngestJob.QUEUED, IngestJob.RUNNING):
        return False
    _fail(job, reason or f'Stopped by {user.get_username() if user else "Attnd"}.', force=True)
    return True


class Abandoned(Exception):
    """The job was stopped or restarted while this run was busy: nothing it found is saved."""


def _still_ours(job):
    if not IngestJob.objects.filter(pk=job.pk, status=IngestJob.RUNNING, started_at=job.started_at).exists():
        raise Abandoned()


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------

class Steps:
    """Friendly steps for the task tray (`IngestJob.steps`): "Reading 3 web pages", "Found 12 locations and 34
    schedule items", "Waiting for your review". Calling it starts a step (the previous one is done, shown with its
    `done` text); `update` changes the running step's text. `job.progress` keeps the running step's text."""

    def __init__(self, job):
        self.job = job

    def _save(self):
        running = next((s['text'] for s in reversed(self.job.steps) if s['state'] == 'running'), '')
        self.job.progress = running[:256]
        if self.job.steps:
            self.job.steps[-1]['beat'] = timezone.now().isoformat()  # last_activity(): the worker is alive
        IngestJob.objects.filter(pk=self.job.pk).update(steps=self.job.steps, progress=self.job.progress)
        _release_connection()

    def _close(self, state='done'):
        for step in self.job.steps:
            if step['state'] == 'running':
                step['state'] = state
                if state == 'done' and step.get('done'):
                    step['text'] = step['done']
                step.pop('done', None)

    def __call__(self, text, done=None):
        self._close()
        self.job.steps = [*self.job.steps, {'text': text[:200], 'state': 'running', 'done': (done or '')[:200],
                                            'at': timezone.now().isoformat()}][-20:]
        self._save()

    def update(self, text, done=None):
        for step in reversed(self.job.steps):
            if step['state'] == 'running':
                step['text'] = text[:200]
                if done:
                    step['done'] = done[:200]
                break
        else:
            return self(text, done)
        self._save()

    def lead(self, text):
        """A done step first, ahead of the others ("Couldn't read <host>: …; built from …"), in place of the
        generic "Couldn't read any web pages" ones it explains. The running step stays running."""
        rest = [s for s in self.job.steps if not (s['state'] != 'running' and s['text'].startswith('Couldn’t read'))
                and s['text'] != text[:200]]
        self.job.steps = [{'text': text[:200], 'state': 'done', 'at': timezone.now().isoformat()}, *rest][-20:]
        self._save()

    def finish(self, text='', state='done'):
        """Close the running step and add a last one (done, or `waiting` for the person)."""
        self._close()
        if text:
            self.job.steps = [*self.job.steps, {'text': text[:200], 'state': state, 'at': timezone.now().isoformat()}]
        self.job.progress = ''

    def failed(self):
        self._close('failed')


def _progress(job, text, done=None):
    Steps(job)(text, done)


def _fail(job, message, force=False):
    """Fail the job; a job someone already stopped or restarted (no longer queued / running) is left as it is."""
    if not force and job.pk and not IngestJob.objects.filter(
            pk=job.pk, status__in=(IngestJob.QUEUED, IngestJob.RUNNING)).exists():
        return
    Steps(job).failed()
    job.status = IngestJob.FAILED
    job.error = message[:2000]
    job.progress = ''
    job.finished_at = timezone.now()
    job.upload_data = None
    job.save()


JOB_FEATURES = {IngestJob.KIND_CREATE: 'import', IngestJob.KIND_REFRESH: 'refresh', IngestJob.KIND_THEME: 'theme'}


def run_job(job_id, already_claimed=False):
    """One AI job (a task run `ingest:<kind>`, task context ingest:<id>; docs/shared/logging.md)."""
    from diagnostics import log
    with log.task_run('ingest', f'ingest:{job_id}') as task:
        job = _run_job_traced(job_id, already_claimed, task)
        return job


def _run_job_traced(job_id, already_claimed, task):
    job = IngestJob.objects.get(pk=job_id) if already_claimed else claim(job_id)
    if job is None:
        task.skip('already claimed')
        return None
    task.event_id, task.user_id = job.event_id, job.created_by_id
    from credit import ledger
    feature = 'paste' if job.trigger == IngestJob.TRIGGER_PASTE else JOB_FEATURES.get(job.kind, 'import')
    background = job.trigger in (IngestJob.TRIGGER_WATCH, IngestJob.TRIGGER_SCHEDULE)
    exempt = job.trigger == IngestJob.TRIGGER_PROSPECT  # staff prospect test copies
    with ledger.spend_context(user=job.created_by, event=job.event, feature=feature, background=background,
                              exempt=exempt):
        job = _run_job(job, task)
    task.detail = f'{job.kind} · {job.trigger}'
    if job.status == IngestJob.FAILED and (job.result or {}).get('no_content'):
        task.skip(f'{job.kind}: the sources gave no text')  # an expected outcome (_no_content), not an error
    elif job.status == IngestJob.FAILED:
        failure = (job.result or {}).get('failure') or {}
        task.fail(f'{job.kind}: {(job.error or "")[:200]}', code=failure.get('code') or job.kind)
    return job


def failure_code(exc):
    """A stable code for a failure the job caught: its type and the start of its message without numbers or quoted
    text ('ValueError: The AI couldn't read those sources'), so each kind of failure gets its own error group."""
    text = re.sub(r"\(.*|\s[\"“'‘«].*|\d+", '', str(exc).split('\n')[0])[:60].strip(' .:')
    return f'{type(exc).__name__}: {text}' if text else type(exc).__name__


def failure_result(exc):
    """What a failed job keeps of its exception (job.result['failure'], shown by jobs(job_id)): type, message, our own
    frames (where it was raised) and the code its error group is keyed on, plus the fetch block when the crawl ran."""
    import traceback
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if '/site-packages/' not in f.filename]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    where = [f'{os.path.relpath(f.filename, root)}:{f.lineno} {f.name}' for f in frames[-6:]]
    return {'failure': {'type': type(exc).__name__, 'message': str(exc)[:1000], 'where': where,
                        'code': failure_code(exc)},
            **fetch_result(getattr(exc, 'fetch', None) or {})}


def _run_job(job, task=None):
    try:
        if job.kind == IngestJob.KIND_CREATE:
            _run_create(job)
        elif job.kind == IngestJob.KIND_REFRESH:
            _run_refresh(job)
        elif job.kind == IngestJob.KIND_THEME:
            _run_theme(job)
        elif job.kind == IngestJob.KIND_DETAILS:
            _run_details(job)
        else:  # e.g. an old 'tickets' draft job (ticketing is parked on git branch parked/tickets)
            raise ValueError('This kind of job is no longer supported.')
    except Abandoned:
        logger.warning('Ingest job %s was stopped while it ran: its result is dropped', job.pk)
    except NoContent as exc:  # Not logged here: _no_content logs task.ingest.no_content (an expected outcome)
        _no_content(job, exc)
    except ValueError as exc:
        logger.warning('Ingest job %s failed: %s', job.pk, exc)
        job.result = {**(job.result or {}), **failure_result(exc)}
        _fail(job, str(exc))
    except Exception as exc:
        logger.exception('Ingest job %s crashed', job.pk)
        job.result = {**(job.result or {}), **failure_result(exc)}
        _fail(job, f'Something went wrong while reading your event: {exc}')
        if task is not None:
            task.fail(exc=exc)  # a crash groups by where it was raised (its stack), not with every failed import
    fresh = IngestJob.objects.filter(pk=job.pk).first()
    if fresh is None:  # deleted while it ran (its event deleted, e.g. a customer-journey run's cleanup): nothing to keep
        logger.warning('Ingest job %s was deleted while it ran', job.pk)
        return job
    return fresh


def no_content_message(job):
    """What a person reads when the sources gave no text: what happened and what to do instead."""
    why = 'it may block automated readers, need a sign-in or be down'
    if job.kind == IngestJob.KIND_REFRESH and job.trigger == IngestJob.TRIGGER_WATCH:
        return (f'The pages that changed gave no text this time ({why}). Nothing was changed: Attnd checks them again '
                'later, less often while they stay unreadable.')
    if job.kind == IngestJob.KIND_REFRESH:
        return (f'Couldn’t read the event’s websites: they gave no text ({why}). Nothing was changed. Check that the '
                'website is up and try again, or paste the new details or upload a flyer instead.')
    if job.kind == IngestJob.KIND_DETAILS:
        return (f'Couldn’t read the website: it gave no text ({why}). Nothing was changed. Try another page of the '
                'site (source_url) or paste the details as text (source_text).')
    prospect = (' For a prospect’s test event, import from the prospect’s details instead (from_prospect_fields).'
                if job.trigger == IngestJob.TRIGGER_PROSPECT else '')
    return (f'Couldn’t read anything at that website: it gave no text ({why}). Try another page of the site (its '
            f'schedule or event page), paste the event’s details as text, or upload a flyer or PDF.{prospect}')


def _no_content(job, exc=None):
    """The sources gave no text (NoContent): an expected outcome, not an error. The job ends failed with a message
    saying what to do, its task run is `skipped` and `task.ingest.no_content` (warning) is logged, so no error group
    opens; a watched refresh backs those pages off (scrape.watch.read_failed). Exceptions in our own code still go
    through the error path."""
    from diagnostics import log
    report = getattr(exc, 'fetch', None) or {}
    log.warning('task.ingest.no_content', f'{job.kind} ({job.trigger}): the sources gave no text', kind=job.kind,
                trigger=job.trigger, job_id=job.pk, pages=len(job.urls or []),
                statuses=sorted({str(r.get('status') or r.get('why', '')[:40]) for r in report.get('fetch_log') or []})[:10])
    if job.kind == IngestJob.KIND_REFRESH and job.trigger == IngestJob.TRIGGER_WATCH and job.event_id:
        from scrape import watch
        watch.read_failed(job.event, job.urls or [])
    job.result = {**(job.result or {}), 'no_content': True, **fetch_result(report)}
    _fail(job, no_content_message(job))


def fetch_result(report):
    """The crawl's report as the job keeps it (job.result['fetch'], shown by jobs(job_id)): every page asked for with
    its HTTP status, time, bytes and whether it was used (and why not), the summary and the site followed."""
    if not report or not report.get('fetch_log'):
        return {}
    return {'fetch': {'pages': report.get('fetch_log') or [], 'summary': report.get('summary') or {},
                      **({'followed': report['followed']} if report.get('followed') else {}),
                      **({'alternate': report['alternate']} if report.get('alternate') else {}),
                      **({'alternates_rejected': report['alternates_rejected']}
                         if report.get('alternates_rejected') else {}),
                      **({'tried_fallbacks': True} if report.get('fell_back') else {})}}


def _attachments(job):
    if job.upload_data:
        return [{'name': job.upload_name, 'mime': job.upload_type, 'data': bytes(job.upload_data)}]
    return []


def _plural(n, word):
    return f'{n} {word}{"" if n == 1 else "s"}'


def _run_create(job):
    steps = Steps(job)
    key = getattr(settings, 'GOOGLE_PLACES_API_KEY', '')
    fallback = (job.result or {}).get('fallback_text') or ''
    hints = (job.result or {}).get('hints') or {}
    used_fallback, fetched, why_fallback = False, {}, ''
    try:
        data = scrape_event(urls=job.urls, text=job.text, attachments=_attachments(job),
                            instructions=job.instructions, google_api_key=key, progress=steps, hints=hints)
        fetched = data.get('fetch') or {}
    except ValueError as exc:
        # A prospect's website that refuses the crawler (or shows no event): import from what Attnd knows about the
        # prospect instead (prospects.testing.facts). An AI outage is not retried this way.
        if not fallback or str(exc).startswith("The AI couldn't read"):
            raise
        fetched, why_fallback = getattr(exc, 'fetch', None) or {}, str(exc)[:300]
        from scrape.service import unread_note
        fetched['unread'] = unread_note(fetched, job.urls) or (
            f'Couldn’t read {", ".join(job.urls[:2])}: it gave nothing to read; built from the prospect’s details only.')
        logger.warning('Ingest job %s: the website gave nothing (%s); importing from the prospect\'s details', job.pk, exc)
        steps(fetched['unread'], done=fetched['unread'])
        data = scrape_event(text='\n\n'.join(filter(None, [job.text, fallback])), instructions=job.instructions,
                            google_api_key=key, progress=steps, hints=hints)
        used_fallback = True
    if fetched.get('unread'):
        _log_unread(job, fetched)
        steps.lead(fetched['unread'])  # the first thing the job says (round 4: GrapeFest's was its 4th step)
    from scrape.internal import drop_dead_links
    if drop_dead_links(data, fetched, job.urls):
        logger.info('Ingest job %s: dropped links the import found dead or refusing', job.pk)
    _still_ours(job)  # stopped or restarted meanwhile: don't create a second event
    # Every row the import writes would bump the version and schedule a push (35-100 "joins the follow-up" lines):
    # one bump and one push when the event is made (events.content.deferred_bumps).
    from events.content import deferred_bumps
    try:
        with deferred_bumps():
            _create_from(job, steps, data, used_fallback, fetched, why_fallback)
    except Exception as exc:  # Not logged here: re-raised; _run_job logs it and keeps the fetch block with it
        if not getattr(exc, 'fetch', None):
            exc.fetch = fetched
        raise


def _made_by(event):
    """The finished import that made a prospect's test event (None for other events: no query)."""
    if not event.testing_only:
        return None
    if not hasattr(event, '_made_by'):
        event._made_by = event.ingest_jobs.filter(kind=IngestJob.KIND_CREATE, status=IngestJob.DONE) \
            .order_by('-created_at').first()
    return event._made_by


def import_unread(event):
    """The import that made the event couldn't read its website ("Couldn't read <host>: <reason>; built from …"):
    said at the top of the overview's status line, in the console and in MCP's show_event_overview, where the event
    is reviewed (event-creator rounds 3-4). Only prospects' test imports read another site or fall back, so other
    events cost no query. '' otherwise."""
    job = _made_by(event)
    return ((job.result or {}).get('unread') or '') if job else ''


def import_dates_estimated(event):
    """"Dates not announced yet (estimated): … ; usually late October." while a test event is still on the
    prospect's guessed dates its import kept (`result.dates_estimated`, round 5): on the overview's status line next
    to the unread line. '' once someone set other dates, or for any other event."""
    from attnd.zones import tz_or_utc
    job = _made_by(event)
    estimate = ((job.result or {}).get('dates_estimated') or {}) if job else {}
    if not estimate.get('label') or event.dates_unknown or not event.start_time:
        return ''
    if event.start_time.astimezone(tz_or_utc(event.timezone)).date().isoformat() != estimate.get('start'):
        return ''  # someone set the dates since
    return estimate['label']


def _log_unread(job, fetched):
    """task.ingest.unread: the event's own site gave nothing (said up front in the job; event-creator round 3)."""
    from diagnostics import log
    from scrape.service import unread_hosts
    hosts = unread_hosts(fetched, job.urls)
    log.warning('task.ingest.unread', fetched['unread'][:500], hosts=[h for h, _ in hosts][:5],
                reasons=[r for _, r in hosts][:5], job_id=job.pk,
                **({'alternate': fetched['alternate'][:200]} if fetched.get('alternate') else {}),
                **({'rejected': [r['url'] for r in fetched['alternates_rejected']][:3]}
                   if fetched.get('alternates_rejected') else {}))


def _create_from(job, steps, data, used_fallback, fetched, why_fallback):
    n_loc, n_items = len(data.get('locations') or []), len(data.get('schedule') or [])
    steps(f'Saving {_plural(n_loc, "location")} and {_plural(n_items, "schedule item")}…',
          done=f'Found {_plural(n_loc, "location")} and {_plural(n_items, "schedule item")}')
    is_trial = job.created_by is None
    owner = trial_user() if is_trial else job.created_by
    event, notes = diff.create_event_from_extraction(
        data, owner,
        # Trial events are joinable by code/QR straight away but stay out of nearby search until claimed; so are
        # staff test copies of prospects' events (testing_only).
        status=Event.STATUS_PUBLISHED if is_trial or job.testing_only else Event.STATUS_DRAFT,
        public=False,
        fallback_tz=job.timezone or 'UTC',
        source_urls=job.urls,
        source_text=job.text,
    )
    if job.testing_only:
        # Unlisted Demo copy for staff testing: never in nearby search, never website-watched, no Studio.
        Event.objects.filter(pk=event.pk).update(testing_only=True, public=False, paid=False,
                                                 refresh_schedule=Event.REFRESH_OFF)
        event.refresh_from_db()
    dates_note = ''
    if job.trigger == IngestJob.TRIGGER_PROSPECT:
        # The prospect's dates are the next edition: a website still showing last year's never leaves it in the past.
        # Without them nothing is invented: a past or unknown date is said (prospects.testing.align_job_dates).
        from scrape import hooks
        # Built from the prospect's own details: any date in it is the prospect's, not a page's (round 5).
        data['_from_facts'] = bool(used_fallback)
        dates_note = hooks.test_import_dates(job, event, data)
        if dates_note:
            notes.append(dates_note)
    if data.get('single_venue'):
        # API-034: one building ("Single venue" on the import, or every place a room of it): a schedule-only event,
        # no map in the apps (App layout turns it back on).
        Event.objects.filter(pk=event.pk).update(display_config={**(event.display_config or {}), 'map': False})
        event.refresh_from_db()
        notes.append('One venue: its rooms have no map pins and the apps show no map (App layout turns it on).')
    from scrape import watch
    watch.sync_pages(event, discovered=data.get('source_pages', []))
    steps('Picking colours for the event…', done='Picked colours for the event')
    _pick_theme(event, data.get('page_colors') or [])
    job.event = event
    steps.finish(f'Created “{event.name[:80]}” as a draft: check it, then publish' if event.status == Event.STATUS_DRAFT
                 else f'Created “{event.name[:80]}”')
    job.status = IngestJob.DONE
    job.progress = ''
    job.finished_at = timezone.now()
    job.upload_data = None
    job.result = {
        'event_id': event.id,
        'event_code': event.event_code,
        'event_name': event.name,
        'location_count': event.location_set.count(),
        'item_count': event.scheduleditem_set.count(),
        'notes': ' '.join(filter(None, [fetched.get('unread', ''), data.get('notes', '')] + notes
                                 + (data.get('geo_notes') or []))),
        **({'unread': fetched['unread']} if fetched.get('unread') else {}),
        **({'source': 'prospect_details'} if used_fallback else {}),
        **({'fallback_reason': why_fallback} if why_fallback else {}),
        **fetch_result(fetched),
        **({'dates_note': dates_note} if dates_note else {}),
        **({'schedule_retry': data['schedule_retry']} if data.get('schedule_retry') else {}),
        **({'dates_unknown': True} if event.dates_unknown else {}),
        # The prospect's guessed dates, announced by no page (prospects.testing.mark_estimated): said on the job page
        # and the overview, "Dates not announced yet (estimated)" (round 5).
        **({'dates_estimated': event.dates_estimated} if getattr(event, 'dates_estimated', None) else {}),
        **{k: v for k, v in (job.result or {}).items() if k in ('replaces_event_id', 'hints')},
    }
    job.save()
    if job.created_by_id and job.trigger == IngestJob.TRIGGER_CONSOLE and not job.testing_only:
        from console import organizer_mail  # stage I16: "your event is ready" (each person can turn it off)
        organizer_mail.import_done(job, event)
    from scrape import hooks
    if job.studio_import and job.urls and job.created_by_id and not job.testing_only:
        hooks.studio_import_requested.send(sender=IngestJob, job=job, event=event)  # Studio (studio/apps.py)
    if job.testing_only:
        try:
            hooks.test_import_done.send(sender=IngestJob, job=job)  # Prospects links it (prospects/apps.py)
        except Exception:
            logger.exception('Could not link test event %s to its prospect', event.pk)
        # The home page card's cover (events/covers.py), after the place images had their chance.
        from django.db import transaction

        from events import covers
        transaction.on_commit(lambda: covers.schedule(event.pk, delay=covers.AFTER_IMPORT_SECONDS))


def _pick_theme(event, page_colors, instruction='', force=False):
    """API-023: the new event's colour theme (Claude Haiku from its website's colours and logo, else a fallback).
    Never fails the import."""
    try:
        from events import theme_ai
        return theme_ai.apply(event, page_colors=page_colors, instruction=instruction, force=force)
    except Exception:
        logger.exception('Could not pick colours for event %s', event.pk)
        return None


def _run_theme(job):
    """Generate with AI on the theme card (or Ask Attnd's generate_event_theme): a person asked, so a locked theme is
    replaced too."""
    steps = Steps(job)
    event = job.event
    steps('Picking colours for the event…', done='Picked colours for the event')
    from events import theme_ai
    theme = theme_ai.apply(event, instruction=job.instructions, force=True)  # (the import's website colours)
    source = (theme or {}).get('source')
    steps.finish('The AI wasn’t available: kept Attnd’s colours' if source == 'default' else
                 'Used your website’s colours' if source == 'site' else '')
    job.status = IngestJob.DONE
    job.progress = ''
    job.finished_at = timezone.now()
    job.result = {'event_id': event.id, 'event_name': event.name, 'theme_source': source or ''}
    job.save()


def _run_details(job):
    """"Fill in details" (batch 7 A1): read the event's websites again (or the page / pasted text fill_in_details was
    given) and give every item and place with an empty, unlocked assistant context one (scrape.detail_fill); nothing
    a person wrote is touched. A prospect's test event whose pages give nothing reads the prospect's details
    (`result.fallback_text`, like the import's fallback)."""
    from scrape import detail_fill
    from scrape.service import gather_sources
    event = job.event
    urls = job.urls if (job.urls or job.text) else event.source_urls
    fallback = (job.result or {}).get('fallback_text') or ''
    if not (urls or job.text or fallback):
        raise ValueError('This event has no website to read details from. Add its website first.')
    steps = Steps(job)
    read = []

    def on_page(url):
        read.append(url)
        steps.update(f'Reading web pages: {len(read)} so far…', done=f'Read {_plural(len(read), "web page")}')
    content = ''
    if urls:
        steps('Reading the website…', done='Read the website')
        content = gather_sources(urls, on_page=on_page)
    content = '\n\n'.join(filter(None, [content.strip(), (job.text or '').strip()]))
    used_fallback = False
    if not content and fallback:
        steps('Couldn’t read the website: using the prospect’s details instead…',
              done='Couldn’t read the website: used the prospect’s details instead')
        content, used_fallback = fallback, True
    if not content.strip():
        raise NoContent('The website gave no text.')
    steps('Adding details for the schedule and places…', done='Added details')
    done = detail_fill.fill_event(event, content, steps)
    steps.finish(detail_fill.done_text(done))
    job.status = IngestJob.DONE
    job.progress = ''
    job.finished_at = timezone.now()
    job.result = {'event_id': event.pk, 'details_items': done['items'], 'details_places': done['places'],
                  **({'source': 'prospect_details'} if used_fallback else {})}
    job.save()


def _run_refresh(job):
    event = job.event
    pasted = job.trigger == IngestJob.TRIGGER_PASTE  # only what was pasted or dropped (stage I3)
    urls = job.urls if pasted else (job.urls or event.source_urls)
    text = job.text or ''
    if not urls and not text and not job.upload_data:
        raise ValueError('This event has no sources to refresh from. Add a website or upload a flyer.')
    watched = job.trigger == IngestJob.TRIGGER_WATCH
    steps = Steps(job)
    if watched:
        steps(f'Reading the {_plural(len(urls), "page")} that changed…', done=f'Read the {_plural(len(urls), "page")} that changed')
    data = scrape_event(
        urls=urls, text=text, attachments=_attachments(job), instructions=job.instructions,
        current=diff.current_state(event), google_api_key='',  # geocode only what changes, below
        crawl=not (watched or pasted),  # the watcher re-reads only the pages that changed
        progress=None if watched else steps,
        details=not watched,  # the detail-fill pass on full refreshes and pastes, not on every watched change
    )
    steps('Comparing with your event…', done='Compared with your event')
    changes = diff.compute_changes(event, data)
    if pasted:  # a flyer or a sheet rarely lists everything: never suggest removing what it doesn't mention
        changes = [c for c in changes if c.get('op') != Change.OP_DELETE]
    if any(c['entity'] == 'location' and c['op'] == 'create' for c in changes) and getattr(settings, 'GOOGLE_PLACES_API_KEY', ''):
        steps('Checking addresses on the map…', done='Checked addresses on the map')
    _geocode_new_locations(event, changes)
    cs = diff.save_changeset(event, job, changes, notes=data.get('notes', ''))

    auto_applied, joined_draft = 0, False
    if event.update_mode != Event.UPDATE_REVIEW and cs.status == ChangeSet.PENDING and not pasted:
        decisions = diff.default_decisions(cs, minor_only=event.update_mode == Event.UPDATE_MINOR)
        # Even in automatic mode, removals wait for a person (default_decisions already leaves out
        # fields someone edited by hand).
        decisions = {cid: d for cid, d in decisions.items()
                     if cs.changes.filter(pk=cid).exclude(op=Change.OP_DELETE).exists()}
        if decisions:
            # §4: automatic mode keeps publishing straight to attendees only while the event has no unpublished
            # changes of a person; otherwise the website's changes join that draft and wait for their Publish.
            from events import drafts
            straight = drafts.enabled(event) and drafts.published(event) is not None and not drafts.has_changes(event)
            auto_applied = diff.apply_changeset(cs, decisions, user=None, partial_ok=True)
            if auto_applied and straight:
                drafts.publish(Event.objects.get(pk=event.pk))
            elif auto_applied and drafts.enabled(event):
                joined_draft = True

    from scrape import watch
    if watched:
        watch.mark_read(event, urls)
    elif urls:
        watch.sync_pages(event, discovered=data.get('source_pages', []))
        watch.forget_fingerprints(event)

    Event.objects.filter(pk=event.pk).update(last_refreshed_at=timezone.now())
    pending = cs.changes.filter(status='pending').count()
    if auto_applied:
        steps(f'Applying {_plural(auto_applied, "change")}…',
              done=f'Applied {_plural(auto_applied, "change")} automatically'
              + (': they joined your unpublished changes (Publish to send them)' if joined_draft else ''))
    if pending:
        steps.finish(f'Found {_plural(pending, "change")}: waiting for your review', state='waiting')
    else:
        steps.finish('Everything is up to date' if not auto_applied else '')
    job.status = IngestJob.DONE
    job.progress = ''
    job.finished_at = timezone.now()
    job.upload_data = None
    job.result = {'changeset_id': cs.id, 'summary': cs.summary, 'pending': pending, 'auto_applied': auto_applied}
    job.save()
    if pending and job.trigger in (IngestJob.TRIGGER_SCHEDULE, IngestJob.TRIGGER_WATCH):
        _email_owner(event, cs, pending)


def _geocode_new_locations(event, changes):
    """Fill coordinates for newly proposed locations, biased to the event's position."""
    key = getattr(settings, 'GOOGLE_PLACES_API_KEY', '')
    if not key:
        return
    from events.display import map_switch
    if not map_switch(event):  # API-034: a schedule-only event pins nothing
        return
    from scrape.service import _enrich_with_places

    new_locs = [c['data'] for c in changes if c['entity'] == 'location' and c['op'] == 'create']
    if not new_locs:
        return
    payload = {'name': event.name, 'address': event.address,
               'latitude': float(event.latitude) if event.latitude is not None else None,
               'longitude': float(event.longitude) if event.longitude is not None else None,
               'locations': [{**loc, 'latitude': loc.get('latitude'), 'longitude': loc.get('longitude'),
                              'address': loc.get('address', ''), 'image_url': loc.get('image_url')}
                             for loc in new_locs]}
    enriched = _enrich_with_places(payload, key)
    for target, result in zip(new_locs, enriched['locations']):
        for f in ('latitude', 'longitude', 'address', 'image_url'):
            if result.get(f) and not target.get(f):
                target[f] = result[f]


def _email_owner(event, changeset, pending):
    """Tell the owner and event admins that AI updates are waiting for review (each can turn it off, stage I16)."""
    from console import organizer_mail
    organizer_mail.review_waiting(event, changeset, pending)


