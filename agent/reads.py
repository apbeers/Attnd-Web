"""Ask Attnd's own reads over an organizer's events, and the named card sets (``@capability`` / ``cards``,
docs/web/capabilities.md): the chat, MCP and the gateway run them as the person; the data functions check the
event like the views do.

* `list_ai_reviews()`: AI suggestions waiting for review, with the change ids apply_ai_changes takes.
* `task_status(task_id)`: a background task (AI import, Studio build) by the id an action returned.
* `event_data(event_id)`: one event's whole data in one call (dates, hours, address and pin; every place with its
  pin, address and distance from the event pin; every schedule item with its place and times): the events the
  person may view, like the other event reads (superusers every event).
* Named card sets (owner, Nov 26, 2026): what people ask for often, each a fixed set of console components:
  show_event_overview, show_event_usage, show_event_billing, show_billing_queue. MCP draws them in its card app
  (mcp_server/service.py), the chat with ``show``.
"""

from agent.registry import capability, cards

EVENT_ID = {'type': 'object', 'additionalProperties': False, 'required': ['event_id'],
            'properties': {'event_id': {'type': 'integer', 'description': 'The event id'}}}
NO_ARGS = {'type': 'object', 'additionalProperties': False, 'properties': {}}


def _iso(dt):
    return dt.isoformat(timespec='minutes') if dt else None


@capability('list_ai_reviews', 'AI suggestions waiting for review on your events: each change set with its changes (ids '
                                 'for apply_ai_changes).', 'signed_in', NO_ARGS, area='console', exposure='core')
def _list_ai_reviews(user, a):
    return list_ai_reviews(user)


def list_ai_reviews(user):
    from events.models import Event
    from scrape.models import ChangeSet
    events = Event.objects.for_user(user, 'events.change_event')
    sets = (ChangeSet.objects.filter(status=ChangeSet.PENDING, event__in=events).select_related('event')
            .prefetch_related('changes').order_by('-created_at')[:20])
    out = []
    for cs in sets:
        changes = [{'id': c.pk, 'entity': c.entity, 'op': c.op, 'label': c.label, 'reason': (c.reason or '')[:200],
                    'conflicts': c.conflict_fields} for c in cs.changes.all()[:80]]
        out.append({'changeset_id': cs.pk, 'event_id': cs.event_id, 'event': cs.event.name,
                    'created': _iso(cs.created_at), 'summary': cs.summary[:500], 'changes': changes})
    return {'reviews': out, 'note': 'Apply with apply_ai_changes (the change ids to accept) or reject with '
                                    'discard_ai_changes; both ask for confirmation.'}


@capability('task_status', 'A background task (AI import, colours, details, Studio site build) by the id an action '
                             'returned.', 'signed_in',
            {'type': 'object', 'additionalProperties': False, 'required': ['task_id'],
             'properties': {'task_id': {'type': 'string'}}},
            help='Studio builds: "studio-<n>". Status, steps and the result link.', area='console', exposure='core')
def _task_status(user, a):
    return task_status(user, a.get('task_id'))


def task_status(user, task_id):
    import uuid

    from scrape.tasks import task_json
    from events.models import Event
    from scrape.models import IngestJob
    task_id = str(task_id or '').strip()
    if task_id.startswith('studio-') and task_id[7:].isdigit():
        from studio.access import has_studio_access
        from studio.models import StudioRun
        from studio.tasks import run_task
        run = StudioRun.objects.filter(pk=int(task_id[7:])).select_related('site__event').first()
        if run is None or not has_studio_access(user) or not run.site.event.can_edit(user):
            return {'error': 'No such task.'}
        return {'task': run_task(run)}
    try:
        job = IngestJob.objects.select_related('event').get(pk=uuid.UUID(task_id))
    except (ValueError, IngestJob.DoesNotExist):  # Not logged: a malformed or unknown task id; the tool says so
        return {'error': 'No such task.'}
    if job.created_by_id != user.pk and not (job.event_id and Event.objects.for_user(user, 'events.change_event')
                                             .filter(pk=job.event_id).exists()) \
            and not (job.trigger == IngestJob.TRIGGER_PROSPECT and user.has_perm('prospects.view_prospect')):
        return {'error': 'No such task.'}
    from scrape import jobs
    return {'task': task_json(jobs.check(job))}  # a job whose worker is gone is recovered on sight


@capability('event_data', "One event's whole data in one call, read-only: dates, hours, address, every place and "
                            'schedule item.', 'signed_in', EVENT_ID, area='console', exposure='core',
            help='The events you may view; superusers every event. Dates, daily hours, time zone, address and pin; '
                 'every place with its pin, address, category and distance from the event pin (km_from_event, '
                 "on_event_pin); every schedule item with its place, start and end in the event's time zone and "
                 'whether its time is to be confirmed; the FAQ, getting there and policies; counts.')
def _event_data(user, a):
    return event_data(user, a.get('event_id'))


def event_data(user, event_id):
    """One event's whole data for checking an import (event-creator round 1: 21 imports took ~180 page reads)."""
    from attnd.zones import tz_or_utc
    from events.models import Event
    from scrape.service import _km
    try:
        event = Event.objects.for_user(user, 'events.view_event').filter(pk=int(event_id)).first()
    except (TypeError, ValueError):  # Not logged: answered as unknown
        event = None
    if event is None:
        return {'error': 'No such event (or not one of yours).'}
    tz = tz_or_utc(event.timezone)

    def local(dt):
        return dt.astimezone(tz).strftime('%Y-%m-%d %a %H:%M') if dt else None

    def pin(obj):
        return [float(obj.latitude), float(obj.longitude)] if obj.latitude is not None and obj.longitude is not None \
            and (obj.latitude or obj.longitude) else None
    event_pin = pin(event)

    def away(p):
        return round(_km(*event_pin, *p), 2) if p and event_pin else None
    places = []
    for loc in event.location_set.order_by('sort_order', 'id'):
        p = pin(loc)
        places.append({'id': loc.pk, 'name': loc.name, 'category': loc.category, 'address': loc.address, 'pin': p,
                       'km_from_event': away(p), 'on_event_pin': bool(p and away(p) is not None and away(p) < 0.01),
                       'hidden': loc.hidden, 'hours': (loc.context or {}).get('hours') or ''})
    items = []
    for item in event.scheduleditem_set.select_related('location').order_by('start_time', 'id'):
        items.append({'id': item.pk, 'name': item.name, 'start': local(item.start_time), 'end': local(item.end_time),
                      'place': item.location.name if item.location_id else None, 'place_id': item.location_id,
                      'time_tbc': 'Time to be confirmed' in (item.description or ''),
                      'description': (item.description or '')[:200], 'hidden': item.hidden})
    faq = (event.context or {}).get('faq') or []
    hours = next((q.get('a') for q in faq if isinstance(q, dict) and 'hour' in str(q.get('q', '')).lower()), '')
    pinned = [p for p in places if p['pin']]
    return {
        'event': {'id': event.pk, 'code': event.event_code, 'name': event.name, 'status': event.status,
                  'testing_only': event.testing_only, 'timezone': event.timezone, 'start': local(event.start_time),
                  'end': local(event.end_time), 'dates_unknown': event.dates_unknown, 'hours': hours,
                  'address': event.address, 'pin': event_pin, 'description': event.description[:600],
                  'source_urls': event.source_urls},
        'counts': {'places': len(places), 'pinned': len(pinned), 'on_event_pin': sum(p['on_event_pin'] for p in places),
                   'over_3_km': sum(1 for p in pinned if (p['km_from_event'] or 0) > 3), 'items': len(items),
                   'items_without_place': sum(1 for i in items if not i['place_id']),
                   'items_time_tbc': sum(1 for i in items if i['time_tbc'])},
        'places': places, 'items': items,
        'context': {k: v for k, v in (event.context or {}).items() if k in ('faq', 'getting_there', 'policies',
                                                                          'amenities', 'links')},
    }


# ---------------------------------------------------------------------------
# Named card sets
# ---------------------------------------------------------------------------

cards('show_event_overview', "An event's overview card: status, timing, phones, numbers, readiness and what needs "
                             'attention.', 'event_overview',
      lambda a: [('event_overview', [{'event_id': a['event_id']}])], EVENT_ID, title='Event overview',
      help='Shows as an interactive card where the client supports MCP Apps.', area='cards',
      exposure={'mcp': 'core', 'chat': 'catalog'})
cards('show_event_usage', "An event's numbers from the apps (anonymous counts): phones, opt-ins, most liked, by hour.",
      'event_metrics', lambda a: [('event_metrics', [{'event_id': a['event_id']}]),
                                  ('usage_answer', [{'event_id': a['event_id']}])], EVENT_ID, title='Event usage',
      help='Phones joined, active phones, iPhone / Android, notification opt-ins and reach, most liked and most viewed '
           'places and items, interactions by hour. As cards, with the data as text.', area='cards',
      exposure={'mcp': 'core', 'chat': 'catalog'})
cards('show_event_billing', "An event's plan (Free / Standard / Studio), payments and invoices.", 'event_billing',
      lambda a: [('event_billing', [{'event_id': a['event_id']}])], EVENT_ID, title='Event billing',
      help='Read only: no charges or Stripe changes from here.', area='cards',
      exposure={'mcp': 'core', 'chat': 'catalog'})
cards('show_billing_queue', 'Platform admins: pending upgrade and "remove the limit" requests and the latest payments.',
      'billing_queue', lambda a: [('billing_queue', [{}])], NO_ARGS, title='Upgrade requests and payments',
      help='Payments recorded by hand in Platform, or through Stripe. Read only.', area='cards',
      exposure={'mcp': 'core', 'chat': 'catalog'})
