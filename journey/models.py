"""Customer journey runs (docs/system/journey.md): one row per run of the `journey.yml` workflow on dev, and one
mark per (participant, step) the participants post. Dev only: nothing here exists while JOURNEY_CI_KEY is unset
(every URL answers 404), and production never has the key."""
import secrets

from django.db import models
from django.utils import timezone


def new_token():
    return secrets.token_hex(6)  # 12 hex: in the test site's URL, the run's emails and the CI device ids


class JourneyRun(models.Model):
    RUNNING, PASSED, FAILED, BLOCKED, CANCELLED = 'running', 'passed', 'failed', 'blocked', 'cancelled'
    STATUSES = [(RUNNING, 'Running'), (PASSED, 'Passed'), (FAILED, 'Failed'), (BLOCKED, 'Blocked'),
                (CANCELLED, 'Cancelled')]

    token = models.CharField(max_length=24, unique=True, default=new_token)
    status = models.CharField(max_length=10, choices=STATUSES, default=RUNNING)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    web_sha = models.CharField(max_length=40, blank=True)  # the commit dev runs (HEROKU_SLUG_COMMIT) when it started
    refs = models.JSONField(default=dict, blank=True)  # {web, ios, android}: the refs the workflow was given
    options = models.JSONField(default=dict, blank=True)  # {skip_payments, skip_ai}
    ci_url = models.URLField(max_length=300, blank=True)  # the GitHub Actions run (artifacts live there)
    event_id = models.IntegerField(null=True, blank=True)  # the attendees' event (no FK: cleanup deletes it)
    event_code = models.CharField(max_length=16, blank=True)
    job_run_id = models.BigIntegerField(null=True, blank=True)  # its background.JobRun (name "journey")
    summary = models.JSONField(default=dict, blank=True)  # the workflow's totals + the cleanup's report
    cleaned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f'journey {self.token} {self.status}'


class JourneyMark(models.Model):
    """One participant's progress on one step: reached (working on it), done, failed or skipped. The newest write
    wins; `seq` orders every write of a run so a poller asks `?since=<seq>`."""
    REACHED, DONE, FAILED, SKIPPED = 'reached', 'done', 'failed', 'skipped'
    STATUSES = [(REACHED, 'Reached'), (DONE, 'Done'), (FAILED, 'Failed'), (SKIPPED, 'Skipped')]

    run = models.ForeignKey(JourneyRun, on_delete=models.CASCADE, related_name='marks')
    participant = models.CharField(max_length=10)  # web, ios, android
    step = models.CharField(max_length=60)
    status = models.CharField(max_length=8, choices=STATUSES)
    detail = models.JSONField(default=dict, blank=True)  # small facts: ms, version seen, the reason it failed
    at = models.DateTimeField(default=timezone.now)
    seq = models.BigIntegerField(default=0)

    class Meta:
        ordering = ['seq']
        constraints = [models.UniqueConstraint(fields=['run', 'participant', 'step'], name='journey_mark_once')]
