"""Studio runs (design_website, bring_into_studio) as the console's task feed, Ask Attnd's live task cards and the
MCP `task_status` tool show them: `run_task(run)` (AI import tasks: scrape/tasks.py)."""

from django.urls import reverse

from studio.models import StudioRun


def run_task(run):
    """A Studio run as the console's task feed shows it (Ask Attnd's live task card, the tray)."""
    running = run.status in (StudioRun.QUEUED, StudioRun.RUNNING)
    title = ('Bringing your website into Studio' if run.kind == StudioRun.KIND_IMPORT else 'Working on the website')
    steps = [{'text': st.get('done') or st.get('text', ''), 'state': 'done', 'running_text': st.get('text', '')}
             for st in (run.steps or [])][-8:]
    if steps and running:
        steps[-1]['state'] = 'running'
        steps[-1]['text'] = steps[-1]['running_text']  # still counting: "Copied 34 of 52…"
    for st in steps:
        st.pop('running_text', None)
    if run.status == StudioRun.FAILED and steps:
        steps[-1]['state'] = 'failed'
    version = run.result_version.number if run.result_version_id else None
    return {
        'id': f'studio-{run.pk}', 'kind': 'website', 'title': title, 'status': run.status,
        'progress': steps[-1]['text'] if steps and running else ('Waiting to start…' if run.status == StudioRun.QUEUED else ''),
        'summary': (run.reply or (f'Draft version {version} is ready' if version else 'Done'))[:300]
        if run.status == StudioRun.DONE else '',
        'error': run.error if run.status == StudioRun.FAILED else '',
        'url': reverse('studio:editor', args=[run.site.event_id]) if run.status == StudioRun.DONE else None,
        'event_id': run.site.event_id, 'finished_at': run.finished_at.isoformat() if run.finished_at else None,
        'steps': steps or ([{'text': 'Waiting to start…', 'state': 'running'}] if running else []),
        'result_label': 'See the website' if run.status == StudioRun.DONE else '',
        'retry_url': reverse('studio:run_retry', args=[run.site.event_id, run.pk]) if run.status == StudioRun.FAILED else '',
    }
