"""Background AI tasks (`IngestJob`: imports, checks for updates, colours, details) as the console's task tray, Ask
Attnd's live task cards and the MCP `task_status` tool show them: `task_json(job)`. A service, so the console views
and the MCP server share it without importing each other (Studio runs: studio/tasks.py)."""

from django.urls import reverse

from scrape.models import IngestJob


def task_json(job):
    """One background task as the console's task tray shows it."""
    event_name = job.event.name if job.event_id else (job.result or {}).get('event_name') or 'your event'
    if job.kind == IngestJob.KIND_CREATE:
        title = f'Importing {event_name}' if job.status != IngestJob.DONE else f'Imported {event_name}'
    elif job.trigger == IngestJob.TRIGGER_WATCH:
        title = f'Website changed: updating {event_name}'
    elif job.kind == IngestJob.KIND_THEME:
        title = f'Picking colours for {event_name}' if job.status != IngestJob.DONE else f'Picked colours for {event_name}'
    elif job.kind == IngestJob.KIND_DETAILS:
        title = (f'Filling in details for {event_name}' if job.status != IngestJob.DONE
                 else f'Filled in details for {event_name}')
    elif job.trigger == IngestJob.TRIGGER_PASTE:
        title = f'Reading {job.upload_name or "what you pasted"} into {event_name}'
    else:
        title = f'Checking {event_name} for updates'
    result, url = (job.result or {}), None
    summary = ''
    if job.status == IngestJob.DONE:
        if job.kind == IngestJob.KIND_THEME:
            summary = {'site': 'From your website’s colours', 'default': 'Kept Attnd’s colours'}.get(
                result.get('theme_source'), 'New colours are on')
            url = reverse('console:event', args=[job.event_id]) + '#theme'
        elif job.kind == IngestJob.KIND_DETAILS:
            from scrape.detail_fill import done_text
            summary = done_text({'items': result.get('details_items', 0), 'places': result.get('details_places', 0)})
            url = reverse('console:schedule', args=[job.event_id])
        elif job.kind == IngestJob.KIND_REFRESH:
            pending, applied = result.get('pending', 0), result.get('auto_applied', 0)
            summary = ', '.join(filter(None, [
                f'{applied} change{"s" if applied != 1 else ""} applied' if applied else '',
                f'{pending} to review' if pending else ''])) or 'Everything is up to date'
            url = (reverse('console:changeset', args=[result['changeset_id']]) if pending and result.get('changeset_id')
                   else reverse('console:event', args=[job.event_id]))
        else:
            summary = f"{result.get('location_count', 0)} locations, {result.get('item_count', 0)} schedule items"
            if result.get('unread'):  # the event's own site couldn't be read: said first (event-creator round 3)
                summary = f"{result['unread']} {summary}"
            if result.get('dates_note'):  # a prospect's import: dates moved, past or unknown (prospects.testing)
                summary += f". {result['dates_note']}"
            url = reverse('console:event', args=[job.event_id]) if job.event_id else None
    return {
        'id': str(job.pk), 'kind': job.kind, 'title': title, 'status': job.status,
        'progress': job.progress or ('Waiting to start…' if job.status == IngestJob.QUEUED else ''),
        'summary': summary, 'error': job.error if job.status == IngestJob.FAILED else '',
        'url': url, 'event_id': job.event_id,
        'finished_at': job.finished_at.isoformat() if job.finished_at else None,
        # Friendly steps (scrape.jobs.Steps) the tray shows when a task is opened; a queued job has one.
        'steps': [{'text': st.get('text', ''), 'state': st.get('state', 'done')} for st in (job.steps or [])]
                 or ([{'text': 'Waiting to start…', 'state': 'running'}] if job.status == IngestJob.QUEUED else []),
        'result_label': ('See the colours' if job.kind == IngestJob.KIND_THEME
                         else 'See the schedule' if job.kind == IngestJob.KIND_DETAILS
                         else f"Review {_plural_changes(result.get('pending', 0))}" if url and '/changes/' in url
                         else 'Open the event') if url else '',
        # A failed task can run again (its sources are kept; a file that was attached has to be attached again).
        'retry_url': (reverse('console:task_retry', args=[job.pk])
                      if job.status == IngestJob.FAILED and retryable(job) else ''),
    }


def _plural_changes(n):
    return f'{n} change' + ('' if n == 1 else 's')


def retryable(job):
    """A failed task that can run again (its sources are kept)."""
    return job.kind in (IngestJob.KIND_CREATE, IngestJob.KIND_REFRESH, IngestJob.KIND_THEME,
                        IngestJob.KIND_DETAILS) and (
        job.urls or job.text or job.kind == IngestJob.KIND_THEME or (job.event_id and job.event.source_urls))
