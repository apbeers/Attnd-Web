"""Running the business from chat (owner, Nov 26, 2026): read-only MCP tools over the platform's own models. Every
change still goes through the registered console actions (and their confirmation link when Attnd always asks).

* `whats_new(since)`: new organizers, upgrade / remove-the-limit requests, joins, claims, failed AI jobs, prospect
  test events opened, handovers accepted and the follow-ups due (staff with Prospects).
* `sales_playbook()`: docs/ops/go-to-market.md as deployed (prospects/playbook.py), read first for sales.
* `prospect_follow_ups()` and `prospect_funnel()`: the sales follow-ups due today or overdue, and the funnel
  (prospects/followups.py, prospects/funnel.py).
* `list_organizers(q)`: accounts with their events, and the events without an owner (to reassign).
* `list_support_messages()`: "Talk to a person" messages.
* `list_ai_reviews()`: AI suggestions waiting for review, with the change ids apply_ai_changes takes.
* `list_do_not_contact(email?)`: the one do-not-contact list to check before any send.
* `find_prospect_duplicates(name?, website?, start_date?)`: existing prospects like this event, before
  `create_prospect` (prospects/manual.py).
* `task_status(task_id)`: a background task (AI import, Studio build) by the id an action returned.
* `deprecation_check(platform, min_version, route?, days?)`: before dropping old app behaviour, the active devices
  below a version, their events and the requests below it to a route (events/versions.py; site admins); with `node`
  (a graph id) "is it safe to remove this?" from the graph and the usage (platform_admin/graph_usage.py).
* `trace(node or search, depth?, kinds?, mode?, from?, to?)`: a node's upstream and downstream paths in the platform
  connection graph, with the screenshot boxes, or with `mode: diff` what changed between two deploys
  (platform_admin/graph.py, graph_history.py, docs/system/platform-graph.md; superusers).
* `jobs(job_id?, kind?, status?, event?)`: background jobs (Platform → Jobs, platform_admin/jobs.py; superusers):
  running and recent, totals per kind, scheduler health, this month's AI cost forecast and the database connections,
  or one job's timeline, changes, AI calls, log lines and error group; an AI import's `fetch`: every page it asked
  for (URL, HTTP status, ms, bytes, used or skipped and why) and why it fell back to the prospect's details.
* `event_data(event_id)`: one event's whole data in one call (dates, hours, address and pin; every place with its
  pin, address and distance from the event pin; every schedule item with its place and times): the events the
  person may view, like the other event reads (superusers every event).
* The logs (mcp_server/logs_tools.py): search_logs, get_request, list_error_groups, get_error_group, slow_endpoints,
  event_timeline, log_stats.
"""

from datetime import timedelta, timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

STAFF = 'platform_admin.view_platformsettings'
ADMIN = 'platform_admin.change_platformsettings'


def _since(value, default_hours=24):
    if isinstance(value, str) and value.strip():
        moment = parse_datetime(value.strip())
        if moment is None:
            day = parse_date(value.strip())
            if day is not None:
                moment = timezone.datetime.combine(day, timezone.datetime.min.time())
        if moment is not None:
            return moment if timezone.is_aware(moment) else timezone.make_aware(moment, dt_timezone.utc)
    return timezone.now() - timedelta(hours=default_hours)


def _iso(dt):
    return dt.isoformat(timespec='minutes') if dt else None


def whats_new(user, since=''):
    from django.contrib.auth import get_user_model
    from django.db.models import Count

    from events.models import Device
    from platform_admin.models import UpgradeRequest
    from prospects.models import ClaimRequest
    from scrape.models import IngestJob
    start = _since(since)
    users = get_user_model().objects.filter(date_joined__gte=start, is_staff=False).annotate(
        n_events=Count('event', distinct=True)).order_by('-date_joined')[:50]
    requests = UpgradeRequest.objects.filter(created_at__gte=start).select_related('event', 'requested_by')[:50]
    joins = (Device.objects.real().attendees().filter(joined_at__gte=start, event__isnull=False)
             .values('event_id', 'event__name').annotate(n=Count('id')).order_by('-n')[:30])
    claims = ClaimRequest.objects.filter(created_at__gte=start).select_related('event')[:50]
    failed = IngestJob.objects.filter(status=IngestJob.FAILED, finished_at__gte=start).select_related('event')[:30]
    return {
        'since': _iso(start),
        'new_organizers': [{'id': u.pk, 'email': u.email, 'joined': _iso(u.date_joined), 'events': u.n_events}
                           for u in users],
        'upgrade_requests': [{'id': r.pk, 'event_id': r.event_id, 'event': r.event.name, 'kind': r.kind,
                              'status': r.status, 'price_usd': str(r.price_usd), 'when': _iso(r.created_at),
                              'by': r.requested_by.email if r.requested_by_id else ''} for r in requests],
        'joins': [{'event_id': j['event_id'], 'event': j['event__name'], 'phones': j['n']} for j in joins],
        'claims': [{'id': c.pk, 'event_id': c.event_id, 'event': c.event.name, 'email': c.email,
                    'status': c.status, 'when': _iso(c.created_at)} for c in claims],
        'failed_ai_jobs': [{'id': str(j.pk), 'event': j.event.name if j.event_id else '', 'kind': j.kind,
                            'error': (j.error or '')[:200], 'when': _iso(j.finished_at)} for j in failed],
        **_prospects_news(user, start),
    }


def _prospects_news(user, start):
    """The sales side of the feed (staff with Prospects): test events opened, handovers accepted, follow-ups due."""
    if not user.has_perm('prospects.view_prospect'):
        return {}
    from prospects import followups
    from prospects.models import Prospect
    looked = Prospect.objects.filter(last_viewed_at__gte=start).select_related('event').order_by('-last_viewed_at')[:30]
    accepted = (Prospect.objects.filter(handover_accepted_at__gte=start).select_related('event')
                .order_by('-handover_accepted_at')[:30])
    due = followups.due(user, limit=30)
    return {
        'test_events_opened': [
            {'prospect': p.pk, 'name': p.name, 'event_code': p.event.event_code if p.event_id else None,
             'opens': p.view_count, 'first': _iso(p.first_viewed_at), 'last': _iso(p.last_viewed_at),
             'text': f'The organizer of {p.name} opened their test event'
                     + (f' ({p.view_count} opens so far)' if p.view_count > 1 else '') + '.'} for p in looked],
        'handovers_accepted': [{'prospect': p.pk, 'name': p.name, 'email': p.handover_email,
                                'when': _iso(p.handover_accepted_at)} for p in accepted],
        'follow_ups_due': due['due'],
    }


def list_organizers(user, q=''):
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    from events.models import Event
    users = get_user_model().objects.filter(event__isnull=False).distinct().order_by('email')
    if q:
        users = users.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    out = []
    for u in users[:100]:
        events = Event.objects.filter(user=u).order_by('-start_time')[:20]
        out.append({'id': u.pk, 'email': u.email, 'name': u.get_full_name(), 'staff': u.is_staff,
                    'last_login': _iso(u.last_login),
                    'events': [{'id': e.pk, 'name': e.name, 'code': e.event_code, 'status': e.status,
                                'plan': e.plan if hasattr(e, 'plan') else '', 'paid': e.paid} for e in events]})
    unassigned = Event.objects.filter(user__isnull=True).order_by('-start_time')[:50]
    return {'organizers': out,
            'unassigned_events': [{'id': e.pk, 'name': e.name, 'code': e.event_code, 'status': e.status,
                                   'showcase': e.showcase} for e in unassigned],
            'note': 'Reassign an event with assign_event_owner (it asks for confirmation).'}


def list_support_messages(user, include_handled=False):
    from agent.models import SupportMessage
    qs = SupportMessage.objects.all() if include_handled else SupportMessage.objects.filter(handled=False)
    return {'messages': [{'id': m.pk, 'from': m.email, 'when': _iso(m.created_at), 'page': m.page,
                          'message': m.message, 'run_id': m.run_id, 'handled': m.handled} for m in qs[:50]]}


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


def _obj(props=None, required=()):
    return {'type': 'object', 'additionalProperties': False, 'properties': props or {}, 'required': list(required)}


STR = {'type': 'string'}
TOOLS = [
    ('whats_new', STAFF, 'What changed since a time: new organizers, upgrade and remove-the-limit requests, phones '
     'joined per event, event claims and failed AI jobs (the daily feed); for staff with Prospects also the prospect '
     'test events opened ("the organizer looked"), handovers accepted and the follow-ups due.',
     _obj({'since': {'type': 'string', 'description': 'ISO date or date-time (default: the last 24 hours)'}}),
     lambda u, a: whats_new(u, a.get('since') or '')),
    ('list_organizers', ADMIN, 'Organizer accounts with their events (id, code, status, plan), and the events without '
     'an owner (showcase and others) to reassign with assign_event_owner.',
     _obj({'q': {'type': 'string', 'description': 'Search email or name'}}),
     lambda u, a: list_organizers(u, str(a.get('q') or '')[:100])),
    ('list_support_messages', ADMIN, '"Talk to a person" messages from organizers (newest first; unhandled only '
     'unless include_handled).', _obj({'include_handled': {'type': 'boolean'}}),
     lambda u, a: list_support_messages(u, bool(a.get('include_handled')))),
    ('list_ai_reviews', 'signed_in', 'AI suggestions waiting for review on your events: each change set with its '
     'changes (ids for apply_ai_changes).', _obj(), lambda u, a: list_ai_reviews(u)),
    ('list_do_not_contact', 'prospects.view_prospect', 'The do-not-contact list to check before any outreach email: '
     'every blocked address, or with `email` whether that one is blocked.',
     _obj({'email': {'type': 'string', 'description': 'Check this address'}}),
     lambda u, a: __import__('prospects.summary', fromlist=['x']).do_not_contact(u, str(a.get('email') or ''))),
    ('find_prospect_duplicates', 'prospects.view_prospect', 'Before create_prospect: existing prospects that look '
     'like this event, matched by website (normalized, as discovery does) or by name (+ start year). Each with its '
     'pk, status, dates, website and what matched.',
     _obj({'name': {'type': 'string', 'description': 'The event name'},
           'website': {'type': 'string', 'description': 'The official website'},
           'start_date': {'type': 'string', 'description': 'YYYY-MM-DD of the next occurrence (narrows the name '
                                                           'match to that year)'}}),
     lambda u, a: __import__('prospects.manual', fromlist=['x']).find(
         u, str(a.get('name') or ''), str(a.get('website') or ''), str(a.get('start_date') or ''))),
    ('sales_playbook', 'prospects.view_prospect', 'Read this first for prospecting and sales: the sales playbook '
     '(who we sell to, the offer and pricing, the daily and weekly loop, the email rules), as the deployed code has it.',
     _obj(), lambda u, a: __import__('prospects.playbook', fromlist=['x']).tool(u)),
    ('prospect_follow_ups', 'prospects.view_prospect', 'Sales follow-ups due today or overdue (oldest first): each '
     'prospect\'s pk, due date, note, last pitch, test event opens and whether anyone is still contactable. Check '
     'list_do_not_contact before writing; log what you send with log_pitch.', _obj(),
     lambda u, a: __import__('prospects.followups', fromlist=['x']).due(u)),
    ('prospect_funnel', 'prospects.view_prospect', 'The sales funnel: found → test event → pitched → replied → handed '
     'over → paid, counts and conversion for the last 30 days, 90 days and all time (prospects found in the window), '
     'and the pipeline statuses. As a card: show_component prospect_funnel.', _obj(),
     lambda u, a: __import__('prospects.funnel', fromlist=['x']).stats(u)),
    ('preview_home_page', 'prospects.view_prospect', 'The attnd.app home page gallery ("See it live") as a visitor '
     'sees it: the "Happening near" cards in page order (name, dates, city with city_source: override / locality '
     '(the prospect\'s city) / address, miles, featured) and the showcase cards. A wrong or missing city: '
     'set_home_card_cities. '
     'Give latitude/longitude for a visitor there (Fort Worth: 32.75, -97.33; the page rounds to 0.1°, and only '
     'events within 150 miles show); leave them out for a visitor whose location is unknown (no distance filter).',
     _obj({'latitude': {'type': 'number'}, 'longitude': {'type': 'number'}}), lambda u, a: _home_preview(a)),
    ('deprecation_check', 'events.view_all_usage', 'Before dropping old app behaviour or an API path: for a '
     'platform and a minimum app version (compared by number: 2.0.189 < 2.0.205 < 2.1.0), the active devices in the '
     'window below it (count, by version, App vs App Clip; devices that sent no version are counted apart), the '
     'events they are in, and with `route` (an /api/v2/ URL pattern like /api/v2/events/{id}/bundle/) the requests '
     'to it from versions below it, by version and day. Or give `node` (a platform graph id: api:field:…, '
     'api:endpoint:…, api:push:…; superusers) to ask "is it safe to remove this?": which app code reads it now, which '
     'app versions read it (from the stored releases), the devices and requests from those versions, and a verdict. '
     'Read-only; the Platform → App usage page and the Trace page show the same.',
     _obj({'node': {'type': 'string', 'description': 'A graph node id, e.g. api:field:locations[].context.hours'},
           'platform': {'type': 'string', 'enum': ['ios', 'android']},
           'min_version': {'type': 'string', 'description': 'e.g. 2.0.205'},
           'route': {'type': 'string', 'description': 'Optional /api/v2/ route, ids as {id}'},
           'days': {'type': 'integer', 'description': 'The window in days (default 30, up to 400)'}}),
     lambda u, a: __import__('platform_admin.graph_usage', fromlist=['x']).check(u, a)),
    ('trace', 'platform_admin.view_architecture', 'The platform connection graph (superusers): give `node` (an id '
     'such as api:field:locations[].context.hours, db:column:events_location.name, web:view:console:location_edit, '
     'ios:screen:…) or `search` (words) and get its upstream (where its data comes from) and downstream (where it '
     'goes) paths as levels of nodes with typed edges (reads, writes, maps_to, calls, renders, triggers, pushes_to, '
     'contains) and code links; nodes boxed on a captured screenshot carry their screen, element and box. Built in '
     'CI from the server traced on the DEMO event and the apps scanned. `mode: diff` = what changed between two '
     'deploys (stored releases; default the current graph against the previous production release): for `node` its '
     'edges added and removed and its red flags, without one the whole graph\'s changes and flags.',
     _obj({'node': {'type': 'string', 'description': 'A node id (exact)'},
           'search': {'type': 'string', 'description': 'Words to find nodes by id or label'},
           'depth': {'type': 'integer', 'description': 'Levels each way, 1-6 (default 3)'},
           'kinds': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Only these edge kinds'},
           'mode': {'type': 'string', 'enum': ['paths', 'diff'], 'description': 'paths (default) or diff'},
           'from': {'type': 'string', 'description': 'diff: a release id (from the answer\'s releases)'},
           'to': {'type': 'string', 'description': 'diff: a release id or current (default)'}}),
     lambda u, a: __import__('platform_admin.graph', fromlist=['x']).tool(a)),
    ('jobs', 'background.view_jobrun', 'Background jobs (superusers, read-only; Platform → Jobs): without '
     '`job_id`, the running and recent jobs (AI imports, Studio and Ask Attnd runs, scheduler steps, queued tasks, '
     'prospect discovery: who or what each ran for, start, duration, status, peak memory, AI cost and tokens, '
     'changes), totals per kind over 24 h and 7 days (failure rate, time, AI cost), scheduler health (last run, '
     'overdue and failed steps), this month\'s AI cost with a straight-line forecast against the platform alert, and '
     'the database connections vs the limit. With `job_id`, one job: its timeline, History changes, AI calls, log '
     'lines, error group and whether Stop / Retry apply (stop_job / retry_job always ask).',
     _obj({'job_id': {'type': 'integer', 'description': 'One job (its id from the list)'},
           'kind': {'type': 'string', 'description': 'A job name: ingest, studio:run, agent:run, '
                                                     'prospects:discover, scheduler:<step>, task:<function>'},
           'status': {'type': 'string', 'enum': ['running', 'ok', 'failed', 'skipped', 'lost']},
           'event': {'type': 'integer', 'description': 'Only jobs for this event id'},
           'include_scheduler': {'type': 'boolean', 'description': 'Also list scheduler steps that went fine'},
           'limit': {'type': 'integer', 'description': 'Recent jobs to list (default 30, up to 100)'}}),
     lambda u, a: __import__('platform_admin.jobs', fromlist=['x']).tool(u, a)),
    ('event_data', 'signed_in', "One event's whole data in one call, read-only (the events you may view; superusers "
     'every event): dates, daily hours, time zone, address and pin; every place with its pin, address, category and '
     'distance from the event pin (km_from_event, on_event_pin); every schedule item with its place, start and end in '
     'the event\'s time zone and whether its time is to be confirmed; the FAQ, getting there and policies; counts.',
     _obj({'event_id': {'type': 'integer', 'description': 'The event id'}}, ['event_id']),
     lambda u, a: event_data(u, a.get('event_id'))),
    ('task_status', 'signed_in', 'A background task (AI import, colours, details, Studio site build) by the id an '
     'action returned (Studio builds: "studio-<n>"): status, steps and the result link.',
     _obj({'task_id': STR}, ['task_id']), lambda u, a: task_status(u, a.get('task_id'))),
]


def _home_preview(args):
    from home import onboarding
    lat, lng = args.get('latitude'), args.get('longitude')
    near = None
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return {'error': 'latitude must be -90..90 and longitude -180..180'}
        near = (round(float(lat), 1), round(float(lng), 1))
    return onboarding.preview(near)


def _log_tools():
    from mcp_server.logs_tools import TOOLS as LOG_TOOLS  # the logs (docs/shared/logging.md §7), on diagnostics/query.py
    return LOG_TOOLS


TOOLS += _log_tools()


def allowed(user, perm):
    return user.is_authenticated and (perm == 'signed_in' or user.has_perm(perm))


def definitions(user):
    return [{'name': n, 'description': d, 'inputSchema': schema} for n, perm, d, schema, _ in TOOLS
            if allowed(user, perm)]


def run(user, name, args):
    """(data or None when it isn't one of these tools)."""
    for n, perm, _, _, fn in TOOLS:
        if n == name:
            if not allowed(user, perm):
                return {'error': 'Not available to you.'}
            return fn(user, args if isinstance(args, dict) else {})
    return None
