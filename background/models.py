"""Stage F5: Django's tasks framework (django.tasks) with our own database-backed queue (no third-party package)."""

from django.db import models
from django.tasks import TaskResultStatus

from attnd.db import json_is


class QueuedTask(models.Model):
    id = models.CharField(primary_key=True, max_length=32)
    task_path = models.CharField(max_length=255)  # module.function of the @task
    queue_name = models.CharField(max_length=64, default='default')
    priority = models.SmallIntegerField(default=0)
    args = models.JSONField(default=list, blank=True)
    kwargs = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=TaskResultStatus.choices, default=TaskResultStatus.READY)
    # (no db_index: queued_next starts with status)
    run_after = models.DateTimeField(null=True, blank=True)
    enqueued_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    last_attempted_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    worker_ids = models.JSONField(default=list, blank=True)
    errors = models.JSONField(default=list, blank=True)  # [{exception_class_path, traceback}]
    return_value = models.JSONField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['status', 'queue_name', '-priority', 'enqueued_at'], name='queued_next')]

    def __str__(self):
        return f'{self.task_path} ({self.status})'


class JobRun(models.Model):
    """One background job as Platform → Jobs shows it (docs/web/background-work.md → Job runs): written when the job
    starts (status running) and when it ends, by `diagnostics.log.task_run` through `background.runs`, so every AI
    import, Studio run, Ask Attnd run, scheduler step, queued task and prospect discovery has one. Lean on purpose:
    the job's own rows (IngestJob, StudioRun, AgentRun, ProspectRun, QueuedTask, through `key`), the ledger
    (`AiSpend.job_run`), History (`changes`: LogEntry ids) and the logs (`LogRecord.task` = key or name,
    `fingerprint` → ErrorGroup) are linked, never copied. Purged 90 days after it started (diagnostics.purge)."""
    RUNNING, OK, FAILED, SKIPPED, LOST = 'running', 'ok', 'failed', 'skipped', 'lost'
    STATUSES = [(RUNNING, 'Running'), (OK, 'Done'), (FAILED, 'Failed'), (SKIPPED, 'Skipped'),
                (LOST, 'Lost (its worker stopped)')]

    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=80)  # the task run's name: ingest, studio:run, agent:run, scheduler:<step>, task:<fn>
    key = models.CharField(max_length=80, blank=True)  # its context key, e.g. ingest:<uuid>, studio:12 (the job's own row)
    trigger = models.CharField(max_length=24, blank=True)
    status = models.CharField(max_length=8, choices=STATUSES, default=RUNNING)
    started_at = models.DateTimeField()  # = the TaskRun's ts
    finished_at = models.DateTimeField(null=True, blank=True)
    ms = models.PositiveIntegerField(null=True, blank=True)
    cpu_ms = models.PositiveIntegerField(null=True, blank=True)  # this thread's CPU time (time.thread_time)
    peak_rss_kb = models.PositiveIntegerField(null=True, blank=True)  # the process's peak RSS when it ended (getrusage)
    rss_growth_kb = models.PositiveIntegerField(null=True, blank=True)  # how much that peak grew while it ran
    event_id = models.IntegerField(null=True, blank=True)  # no FKs: the job outlives its event in the history
    user_id = models.IntegerField(null=True, blank=True)
    detail = models.CharField(max_length=300, blank=True)
    ai_cost_usd = models.DecimalField(max_digits=10, decimal_places=5, default=0)  # the ledger rows it wrote
    ai_calls = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    changes = models.JSONField(default=list, blank=True)  # History LogEntry ids it made (≤ 200)
    fingerprint = models.CharField(max_length=40, blank=True)  # its ErrorGroup when it failed
    dyno = models.CharField(max_length=32, blank=True)
    alerted_at = models.DateTimeField(null=True, blank=True)  # the stuck alert went out (once per run)

    class Meta:
        indexes = [
            models.Index(fields=['-started_at'], name='jobrun_recent'),
            models.Index(fields=['name', '-started_at'], name='jobrun_name_recent'),
            models.Index(fields=['status'], name='jobrun_running', condition=models.Q(status='running')),
            models.Index(fields=['key'], name='jobrun_key', condition=~models.Q(key='')),
        ]
        constraints = [json_is('changes', 'array')]

    def __str__(self):
        return f'{self.name} {self.status} ({self.started_at:%Y-%m-%d %H:%M})'
