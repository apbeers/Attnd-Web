"""Platform → Jobs (superusers: `background.view_jobrun` is in no role): the background jobs that ran, with their
totals, the scheduler's health, this month's AI cost and forecast, and the database connections; each job's page has
its timeline, what it changed (History with Undo), its AI calls, log lines and error group. Stop and Retry always ask
(page `data-confirm`, Ask Attnd `stop_job` / `retry_job`). The overview and a job's top are components. The data is platform_admin/jobs.py."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from agent.registry import agent_action
from agent.registry import param as P
from attnd.permissions import requires
from background.models import JobRun
from platform_admin import jobs

VIEW = 'background.view_jobrun'
CHANGE = 'background.change_jobrun'


@agent_action('platform_jobs', 'Background jobs (superusers).',
              help='Running and recent AI imports, Studio and Ask Attnd runs, scheduler steps, queued tasks and '
                   'prospect discovery, who each ran for, duration, status, memory, AI cost and changes; totals per '
                   "kind (24 h / 7 days, failure rate, AI cost), scheduler health, this month's AI cost forecast and "
                   'database connections. ?kind=<name>&status=running|failed|ok|skipped|lost&event=<id>&scheduler=1 '
                   '(ok scheduler steps are hidden unless asked).',
              kind='read')
@requires(VIEW)
def jobs_page(request):
    params = {k: request.GET.get(k, '') for k in ('kind', 'status', 'event', 'scheduler')}
    data = jobs.recent(params)  # the warnings, stats and Running now are the jobs_overview component
    return render(request, 'platform_admin/jobs.html', {
        **data, 'params': params, 'kinds': jobs.kinds(), 'statuses': JobRun.STATUSES, 'totals': jobs.totals(),
        'health': jobs.scheduler_health(), 'cost': jobs.cost(), 'db': jobs.db_connections()})


@agent_action('platform_job', 'One background job (superusers).',
              help='Who or what it ran for, when, duration, status, memory, AI tokens and cost (each call), its '
                   'steps as a timeline, what it changed (History, Undo), its log lines and its error group; Stop / '
                   'Retry when they apply.',
              kind='read')
@requires(VIEW)
def job_page(request, job_id):
    run = get_object_or_404(JobRun, pk=job_id)
    detail = jobs.detail(run, request.user)  # the top is the job_detail component (console/components/catalog_staff.py)
    return render(request, 'platform_admin/job.html', {**detail, 'detail': detail})


def _summary(verb):
    def summary(ctx):
        run = JobRun.objects.filter(pk=ctx.args.get('job_id')).first()
        if run is None:
            return f'{verb} a background job'
        return f'{verb} {jobs.kind_label(run.name)} (job {run.pk}{", " + run.detail[:80] if run.detail else ""})'
    return summary


@agent_action('stop_job', 'Stop a running background job that supports it (an AI import or update, an Ask Attnd '
              'run).',
              help='It is marked failed / stopped and its run saves nothing more.',
              ask='always',
              summary=_summary('Stop'), params={'job_id': P('integer', 'The job id (Platform → Jobs)')},
              title='Stopped a job',
              example={'job_id': '$jobrun:running'})
@requires(CHANGE)
@require_POST
def job_stop(request, job_id):
    run = get_object_or_404(JobRun, pk=job_id)
    ok, text = jobs.stop(run, request.user)
    (messages.success if ok else messages.error)(request, text)
    return redirect('platform:job', job_id=run.pk)


@agent_action('retry_job', 'Run a failed background job again.',
              help='Run a failed background job again (an AI import or update, a Studio run, prospect discovery, a '
                   'queued task) with the same inputs; it may spend AI credit.',
              ask='always',
              summary=_summary('Run again'), params={'job_id': P('integer', 'The job id (Platform → Jobs)')},
              title='Started a job again',
              example={'job_id': '$jobrun:failed'})
@requires(CHANGE)
@require_POST
def job_retry(request, job_id):
    run = get_object_or_404(JobRun, pk=job_id)
    ok, text = jobs.retry(run, request.user)
    (messages.success if ok else messages.error)(request, text)
    return redirect('platform:jobs') if ok else redirect('platform:job', job_id=run.pk)
