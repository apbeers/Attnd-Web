"""Stage F5: django.tasks on our database queue: enqueue, claim, run, results, retries, the worker command."""

from contextlib import contextmanager
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.tasks import TaskResultStatus, task, task_backends
from django.test import TestCase, override_settings
from django.utils import timezone

import background
from background.backend import claim, requeue_stale
from background.models import QueuedTask

DB = {'default': {'BACKEND': 'background.backend.DatabaseBackend'}}
CALLS = []


@task
def add(a, b):
    CALLS.append((a, b))
    return a + b


@task(priority=10)
def urgent():
    return 'first'


@task
def boom():
    raise ValueError('nope')


def _reset():
    task_backends.__dict__.pop('settings', None)
    task_backends._settings = None
    for alias in ('default',):
        try:
            del task_backends[alias]
        except AttributeError:
            pass


@contextmanager
def database_tasks():
    with override_settings(TASKS=DB):
        _reset()
        try:
            yield
        finally:
            _reset()


class QueueTests(TestCase):
    def setUp(self):
        CALLS.clear()

    def test_off_by_default_runs_the_fallback(self):
        self.assertFalse(background.database_queue())
        seen = []
        self.assertIsNone(background.enqueue(add, 1, 2, fallback=lambda a, b: seen.append(a + b)))
        self.assertEqual(seen, [3])

    def test_enqueue_and_the_worker_runs_by_priority(self):
        with database_tasks():
            self.assertTrue(background.database_queue())
            first = add.enqueue(2, 3)
            later = urgent.enqueue()
            deferred = add.using(run_after=timezone.now() + timedelta(hours=1)).enqueue(9, 9)
            self.assertEqual(first.status, TaskResultStatus.READY)
            self.assertEqual(CALLS, [])
            out = StringIO()
            call_command('run_tasks', once=True, stdout=out)
            self.assertIn('Ran 2 task(s)', out.getvalue())
            first.refresh()
            later.refresh()
            self.assertEqual(first.return_value, 5)
            self.assertEqual(later.return_value, 'first')
            self.assertLess(QueuedTask.objects.get(pk=later.id).started_at, QueuedTask.objects.get(pk=first.id).started_at)
            deferred.refresh()
            self.assertEqual(deferred.status, TaskResultStatus.READY)
            self.assertEqual(CALLS, [(2, 3)])

    def test_failures_are_recorded_and_lost_workers_retried(self):
        with database_tasks():
            result = boom.enqueue()
            call_command('run_tasks', once=True, stdout=StringIO())
            result.refresh()
            self.assertEqual(result.status, TaskResultStatus.FAILED)
            self.assertEqual(result.errors[0].exception_class_path, 'builtins.ValueError')
            stuck = add.enqueue(1, 1)
            claim('dead-worker')
            QueuedTask.objects.filter(pk=stuck.id).update(last_attempted_at=timezone.now() - timedelta(hours=1))
            self.assertEqual(requeue_stale(), 1)
            self.assertEqual(QueuedTask.objects.get(pk=stuck.id).status, TaskResultStatus.READY)

    def test_place_images_go_through_the_queue_when_it_is_on(self):
        from django.contrib.auth.models import User

        from events.models import Event, Location
        owner = User.objects.create_user('o', 'o@example.com', 'pw')
        event = Event.objects.create(name='Fest', event_code='FESTQ', user=owner, start_time=timezone.now())
        with database_tasks(), override_settings(PLACE_IMAGES_ON_CREATE=True), \
                self.captureOnCommitCallbacks(execute=True):
            loc = Location.objects.create(event=event, name='Taco Row')
        row = QueuedTask.objects.get()
        self.assertEqual((row.task_path, row.args), ('events.tasks.find_place_image', [loc.pk]))
        with database_tasks(), mock.patch('events.place_images.find_for', return_value='none') as find:
            call_command('run_tasks', once=True, stdout=StringIO())
        find.assert_called_once()
        self.assertEqual(QueuedTask.objects.get().return_value, 'none')


@override_settings(DIAGNOSTICS_CAPTURE='sync')
class SchedulerDatabaseTests(TestCase):
    """Dec 1, 2026 (dev): the scheduler's first connection timed out while the database stalled and the whole run
    stopped with an error. It now waits for the database, and skips the run (a warning, no error group) when it
    doesn't answer."""

    def test_wait_for_database_retries_then_answers(self):
        from django.db import OperationalError

        from events.management.commands import run_scheduled_tasks as cmd
        pauses = []
        cursor = mock.MagicMock()
        cursor.return_value.__enter__.side_effect = [OperationalError("couldn't get a connection after 20.00 sec"),
                                                     mock.MagicMock()]
        with mock.patch('django.db.connection.cursor', cursor):
            ok, tries, _ms = cmd.wait_for_database(attempts=3, pause=7, sleep=pauses.append)
        self.assertEqual((ok, tries, pauses), (True, 2, [7]))

    def test_a_database_that_never_answers_skips_the_run_without_an_error(self):
        from diagnostics.models import ErrorGroup, LogRecord, TaskRun
        from events.management.commands import run_scheduled_tasks as cmd
        out = StringIO()
        with mock.patch.object(cmd, 'wait_for_database', return_value=(False, 3, 80000)), \
                mock.patch('events.push.send_due_notifications') as send:
            call_command('run_scheduled_tasks', stdout=out)
        send.assert_not_called()
        self.assertIn('run skipped', out.getvalue())
        record = LogRecord.objects.get(name='task.scheduler.db_wait')
        self.assertEqual((record.level, record.fields['ok'], record.fields['attempts']), (4, False, 3))
        self.assertFalse(ErrorGroup.objects.exists())
        self.assertFalse(TaskRun.objects.filter(outcome='failed').exists())

    def test_a_run_after_a_wait_says_so_and_does_its_steps(self):
        from diagnostics.models import LogRecord
        from events.management.commands import run_scheduled_tasks as cmd
        with mock.patch.object(cmd, 'wait_for_database', return_value=(True, 2, 21000)), \
                mock.patch('events.push.send_due_notifications', return_value=0) as send, \
                mock.patch('scrape.watch.check_watched_events', return_value=(0, 0)), \
                mock.patch.object(cmd, 'keep_demo_current'):
            call_command('run_scheduled_tasks', stdout=StringIO())
        send.assert_called_once()
        record = LogRecord.objects.get(name='task.scheduler.db_wait')
        self.assertEqual((record.level, record.fields['ok']), (2, True))
