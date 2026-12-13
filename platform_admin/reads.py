"""Running the business from chat (owner, Nov 26, 2026): the platform's read-only feeds as reads (``@capability``,
docs/web/capabilities.md), run as the person by the chat, MCP and the gateway. Every change still goes through the
registered console actions (and their confirmation when Attnd always asks).

* `whats_new(since)`: new organizers, upgrade / remove-the-limit requests, joins, claims, failed AI jobs, prospect
  test events opened, handovers accepted and the follow-ups due (staff with Prospects).
* `list_organizers(q)`: accounts with their events, and the events without an owner (to reassign).
* `list_support_messages()`: "Talk to a person" messages.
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

The event reads (list_ai_reviews, task_status, event_data, the named cards) are agent/reads.py; the prospects
pipeline prospects/reads.py; the logs diagnostics/reads.py; the home page home/reads.py.

* `books_report(period?, …)`: the business books (Platform → Books, platform_admin/books.py): the Schedule C lines,
  net profit, owner draws and contributions, the sales tax kept apart, for the year to date or any range.
* `staff_alerts(ref?, kind?)`: the staff alert emails (platform_admin/alerts.py): one alert by its ATTND-… reference
  with its context and the link to its record, or every kind with its switch and the latest alerts.
* `visitors(day?)`: one day's real visitor sessions (platform_admin/visits.py).
* `gateway_usage(month?)`: the MCP gateway's most-run capabilities in a month (agent/mcp_history.py), which decides
  what becomes a tool of its own (docs/web/capabilities.md → Promotion; also `manage.py gateway_report`).
"""

from datetime import timedelta, timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from agent.registry import capability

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


def _obj(props=None, required=()):
    return {'type': 'object', 'additionalProperties': False, 'properties': props or {}, 'required': list(required)}




STR = {'type': 'string'}
PLATFORM = 'platform'


@capability('whats_new', 'What changed since a time: new organizers, upgrade requests, joins, claims and failed AI '
                         'jobs (the daily feed).', STAFF,
            _obj({'since': {'type': 'string', 'description': 'ISO date or date-time (default: the last 24 hours)'}}),
            help='Upgrade and remove-the-limit requests, phones joined per event, event claims and failed AI jobs; for '
                 'staff with Prospects also the prospect test events opened ("the organizer looked"), handovers '
                 'accepted and the follow-ups due.', area=PLATFORM, exposure='core')
def _whats_new(user, a):
    return whats_new(user, a.get('since') or '')


@capability('list_organizers', 'Organizer accounts with their events (id, code, status, plan), and the events without '
                               'an owner.', ADMIN, _obj({'q': {'type': 'string', 'description': 'Search email or name'}}),
            help='The events without an owner (showcase and others) to reassign with assign_event_owner.',
            area=PLATFORM, exposure='core')
def _list_organizers(user, a):
    return list_organizers(user, str(a.get('q') or '')[:100])


@capability('list_support_messages', '"Talk to a person" messages from organizers (newest first; unhandled only unless '
                                     'include_handled).', ADMIN, _obj({'include_handled': {'type': 'boolean'}}),
            area=PLATFORM)
def _list_support_messages(user, a):
    return list_support_messages(user, bool(a.get('include_handled')))


@capability(
    'deprecation_check', 'Before dropping old app behaviour or an API path: the active devices below an app version, '
                         'or "is it safe to remove this node?".', 'events.view_all_usage',
    _obj({'node': {'type': 'string', 'description': 'A graph node id, e.g. api:field:locations[].context.hours'},
          'platform': {'type': 'string', 'enum': ['ios', 'android']},
          'min_version': {'type': 'string', 'description': 'e.g. 2.0.205'},
          'route': {'type': 'string', 'description': 'Optional /api/v2/ route, ids as {id}'},
          'days': {'type': 'integer', 'description': 'The window in days (default 30, up to 400)'}}),
    area=PLATFORM,
    help='For a platform and a minimum app version (compared by number: 2.0.189 < 2.0.205 < 2.1.0), the active devices '
         'in the window below it (count, by version, App vs App Clip; devices that sent no version are counted apart), '
         'the events they are in, and with `route` (an /api/v2/ URL pattern like /api/v2/events/{id}/bundle/) the '
         'requests to it from versions below it, by version and day. Or give `node` (a platform graph id: '
         'api:field:…, api:endpoint:…, api:push:…; superusers) to ask "is it safe to remove this?": which app code '
         'reads it now, which app versions read it (from the stored releases), the devices and requests from those '
         'versions, and a verdict. Read-only; the Platform → App usage page and the Trace page show the same.')
def deprecation_check(user, a):
    from platform_admin import graph_usage
    return graph_usage.check(user, a)


@capability(
    'trace', "The platform connection graph (superusers): a node's upstream and downstream paths, or what changed "
             'between two deploys.', 'platform_admin.view_architecture',
    _obj({'node': {'type': 'string', 'description': 'A node id (exact)'},
          'search': {'type': 'string', 'description': 'Words to find nodes by id or label'},
          'depth': {'type': 'integer', 'description': 'Levels each way, 1-6 (default 3)'},
          'kinds': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Only these edge kinds'},
          'mode': {'type': 'string', 'enum': ['paths', 'diff'], 'description': 'paths (default) or diff'},
          'from': {'type': 'string', 'description': "diff: a release id (from the answer's releases)"},
          'to': {'type': 'string', 'description': 'diff: a release id or current (default)'}}),
    area=PLATFORM,
    help='Give `node` (an id such as api:field:locations[].context.hours, db:column:events_location.name, '
         'web:view:console:location_edit, ios:screen:…) or `search` (words) and get its upstream (where its data comes '
         'from) and downstream (where it goes) paths as levels of nodes with typed edges (reads, writes, maps_to, '
         'calls, renders, triggers, pushes_to, contains) and code links; nodes boxed on a captured screenshot carry '
         'their screen, element and box. Built in CI from the server traced on the DEMO event and the apps scanned. '
         '`mode: diff` = what changed between two deploys (stored releases; default the current graph against the '
         "previous production release): for `node` its edges added and removed and its red flags, without one the "
         "whole graph's changes and flags.")
def trace(user, a):
    from platform_admin import graph
    return graph.tool(a)


@capability(
    'jobs', 'Background jobs (superusers; Platform → Jobs): running and recent jobs with totals, or one job in detail.',
    'background.view_jobrun',
    _obj({'job_id': {'type': 'integer', 'description': 'One job (its id from the list)'},
          'kind': {'type': 'string', 'description': 'A job name: ingest, studio:run, agent:run, prospects:discover, '
                                                    'scheduler:<step>, task:<function>'},
          'status': {'type': 'string', 'enum': ['running', 'ok', 'failed', 'skipped', 'lost']},
          'event': {'type': 'integer', 'description': 'Only jobs for this event id'},
          'include_scheduler': {'type': 'boolean', 'description': 'Also list scheduler steps that went fine'},
          'limit': {'type': 'integer', 'description': 'Recent jobs to list (default 30, up to 100)'}}),
    area=PLATFORM,
    help='Without `job_id`, the running and recent jobs (AI imports, Studio and Ask Attnd runs, scheduler steps, queued '
         'tasks, prospect discovery: who or what each ran for, start, duration, status, peak memory, AI cost and '
         'tokens, changes), totals per kind over 24 h and 7 days (failure rate, time, AI cost), scheduler health (last '
         "run, overdue and failed steps), this month's AI cost with a straight-line forecast against the platform "
         'alert, and the database connections vs the limit. With `job_id`, one job: its timeline, History changes, AI '
         'calls, log lines, error group and whether Stop / Retry apply (stop_job / retry_job always ask).')
def jobs(user, a):
    from platform_admin import jobs as job_list
    return job_list.tool(user, a)



@capability('gateway_usage', "The MCP gateway's most-run capabilities in a month (what to promote to a tool of its "
                             'own).', STAFF,
            _obj({'month': {'type': 'string', 'description': 'YYYY-MM (default: the last full month)'},
                  'limit': {'type': 'integer', 'description': 'At most this many (default 25, up to 100)'}}),
            help='From the MCP calls Attnd records (McpCall): per capability run through run_read / run_action, the '
                 'calls, the people and the errors, plus describe_action and find_actions counts. Promotion to core '
                 'is decided from this (docs/web/capabilities.md).', area=PLATFORM)
def gateway_usage(user, a):
    from agent import mcp_history
    limit = a.get('limit') if isinstance(a.get('limit'), int) and not isinstance(a.get('limit'), bool) else 25
    return mcp_history.gateway_usage(str(a.get('month') or ''), max(1, min(100, limit)))


@capability('books_report', "The business's Schedule C for a date range: income, expenses by line, net profit, owner "
                            'entries and sales tax.', 'platform_admin.manage_books',
            _obj({'period': {'type': 'string', 'enum': ['ytd', 'month', 'quarter', 'year', 'custom'],
                             'description': 'Default ytd (the year to date)'},
                  'year': {'type': 'integer'}, 'quarter': {'type': 'integer', 'description': '1-4'},
                  'month': {'type': 'string', 'description': 'YYYY-MM'},
                  'start': {'type': 'string', 'description': 'custom: YYYY-MM-DD'},
                  'end': {'type': 'string', 'description': 'custom: YYYY-MM-DD'}}),
            help="Platform → Books as data (platform admins): line 1 gross receipts (Stripe charges less the sales tax "
                 'Managed Payments collected), line 2 refunds and disputes, every expense line (meals at 50%, Stripe '
                 'fees on line 10), Part V, lines 28-31 (net profit), owner draws and contributions and the sales tax '
                 'collected kept apart, Stripe payouts, what still waits to be categorised, and a rough '
                 'self-employment tax estimate. A bookkeeping aid, not tax advice. Changes: add_expense, '
                 'add_owner_entry, sync_stripe_books.', area='books', example={'period': 'ytd'})
def books_report(user, a):
    from platform_admin import books
    start, end, label, _ = books.period({k: a.get(k) for k in ('period', 'year', 'quarter', 'month', 'start', 'end')
                                         if a.get(k) not in (None, '')})
    return books.as_data(books.report(start, end, user, label))


@capability('staff_alerts', 'Staff alert emails (platform admins): one alert by its reference (ATTND-…), or every kind '
                            'and the alerts sent.', ADMIN,
            _obj({'ref': {'type': 'string', 'description': 'A reference from an alert email, e.g. ATTND-CLM-DEV-42'},
                  'kind': {'type': 'string', 'description': 'Only this kind (e.g. claim, payment, job_failed)'},
                  'limit': {'type': 'integer', 'description': 'Alerts to list (default 30, up to 100)'}}),
            help='With `ref`, that alert: subject, summary, context and the staff link to its record (what to act on). '
                 'Without, each kind (group, reference prefix, permission, on / off and why, last sent) and the '
                 'latest alerts. save_staff_alerts switches kinds on or off.',
            area=PLATFORM, example={'ref': 'ATTND-CLM-DEV-42'})
def staff_alerts(user, a):
    from platform_admin import alerts
    return alerts.tool(a)


@capability('visitors', "Real visitors (platform admins): one day's sessions on attnd.app, Studio sites and the "
                        'apps.', ADMIN,
            _obj({'day': {'type': 'string', 'description': "YYYY-MM-DD in the owner's time zone (default today)"}}),
            help='Pages, coarse city, referring host and device. Not bots and not signed-in staff; never IP addresses. The same as Platform → Visitors and the daily '
                 'visitor digest email.', area=PLATFORM, example={'day': '2026-12-10'})
def visitors(user, a):
    from platform_admin import alerts
    return alerts.visitors_tool(a)


# Visitor journeys (platform_admin/journeys.py, journey_stats.py): from attnd.app into the console, for improving
# the platform and onboarding. Every read takes the same filters.
JOURNEY_FILTERS = {
    'who': {'type': 'string', 'enum': ['humans', 'bots', 'all'],
            'description': 'humans (default: bot score under 50), bots (likely bots only) or all'},
    'days': {'type': 'integer', 'description': 'Journeys started in the last N days (default 30, at most 90)'},
    'start': {'type': 'string', 'description': "YYYY-MM-DD, the owner's time zone (with end: a range)"},
    'end': {'type': 'string', 'description': 'YYYY-MM-DD, inclusive'},
    'source': {'type': 'string', 'description': "utm_source or referring host; 'direct' for none"},
    'device': {'type': 'string', 'description': 'ios, android or desktop'},
    'country': {'type': 'string', 'description': 'ISO country code from the rough place, e.g. US'},
}
JOURNEY_HELP = ('attnd.app visitors (never self-declared bots, staff, our CI or browsers sending DNT / GPC), joined '
                'to their account at sign-up. Each journey has a bot score (0-100) with its reasons; likely humans '
                '(under 50) only unless who says bots or all. Rough place and network owner from DB-IP; never IP '
                'addresses or form contents. ')


def _journey_filters(a):
    from platform_admin import journey_stats
    return journey_stats.filters_of(a)


@capability('journey_insights', 'Where attnd.app visitors drop off, in a few sentences: the biggest loss, exit pages, '
                                'what converts. Start here.', ADMIN, _obj(JOURNEY_FILTERS),
            help=JOURNEY_HELP + 'Use it to decide what to improve on the home page and in onboarding; follow up with '
                 'journey_dropoffs and journey_sessions.', area=PLATFORM, example={'days': 30})
def journey_insights(user, a):
    from platform_admin import journey_stats
    return journey_stats.insights(_journey_filters(a))


@capability('journey_funnel', 'The visitor funnel: visit, explore, sign-up start, account, verified, event, '
                              'published, paid, with conversion.', ADMIN, _obj(JOURNEY_FILTERS),
            help=JOURNEY_HELP + 'Each stage counts journeys that reached it or later, the share of all, from the stage '
                 'before, how many were lost and how many stopped there.', area=PLATFORM, example={'days': 30})
def journey_funnel(user, a):
    from platform_admin import journey_stats
    return journey_stats.funnel(_journey_filters(a))


@capability('journey_dropoffs', 'Where visitors stop: top last pages and steps overall and per funnel stage.', ADMIN,
            _obj(JOURNEY_FILTERS),
            help=JOURNEY_HELP + "Journeys that stopped before paying and haven't been seen for 30 minutes.",
            area=PLATFORM, example={'days': 30})
def journey_dropoffs(user, a):
    from platform_admin import journey_stats
    return journey_stats.dropoffs(_journey_filters(a))


@capability('journey_sessions', 'Visitor sessions, latest first: source, device, place, how far they got, where they '
                                'stopped, account.', ADMIN,
            _obj({**JOURNEY_FILTERS,
                  'stage': {'type': 'string', 'description': 'Only journeys that stopped at this stage (visit, '
                                                             'explore, start, account, verified, event, published, '
                                                             'paid)'},
                  'flow': {'type': 'string', 'description': 'Only journeys behind a page, link or drop-off of '
                                                            'journey_flow_all (its `flow` token, e.g. 2:pricing, '
                                                            '2:home>pricing, 2:pricing| for those who left there)'},
                  'limit': {'type': 'integer', 'description': 'At most 100 (default 25)'},
                  'offset': {'type': 'integer'}}),
            help=JOURNEY_HELP + 'Each row has an id for journey_session, its bot_score, likely_bot and bot_reasons.',
            area=PLATFORM,
            example={'days': 7, 'stage': 'start'})
def journey_sessions(user, a):
    from platform_admin import journey_stats
    limit = max(1, min(int(a.get('limit') or 25), 100))
    return journey_stats.sessions(_journey_filters(a), limit=limit, offset=max(0, int(a.get('offset') or 0)))


@capability('journey_session', "One visitor's journey step by step: pages and key moments with times, time spent, "
                               'where they stopped.', ADMIN,
            _obj({'journey_id': {'type': 'integer'}}, required=('journey_id',)),
            help=JOURNEY_HELP + 'Split into visits at a 30-minute pause; with the account once they signed up, and the '
                 'bot score, its reasons and the network owner. `flow` is the same journey as a flow chart: nodes '
                 '{step, path, seconds, count, stage, visit} in order (a page repeated right after itself is one node, '
                 'count ×N; stage marks the account / event / published / paid milestone first reached there; marks '
                 'and moments are what happened on it), then end (left / converted / active) and left_at.',
            area=PLATFORM, example={'journey_id': 1})
def journey_session(user, a):
    from platform_admin import journey_stats
    from platform_admin.models import Journey
    journey = Journey.objects.select_related('user').filter(pk=a.get('journey_id')).first()
    if journey is None:
        return {'error': 'No journey with that id (kept 90 days).'}
    from platform_admin import journey_flow
    line = journey_stats.timeline(journey)
    return {**line, 'flow': journey_flow.compact(line['flow'])}


@capability('journey_flows', 'The most common paths visitors take through their first pages (repeats collapsed), '
                             'with counts and where they ended.', ADMIN,
            _obj({**JOURNEY_FILTERS, 'top': {'type': 'integer', 'description': 'How many paths (default 10, at most 30)'},
                  'pages': {'type': 'integer', 'description': 'How many first pages make a path (default 6, 2-10)'}}),
            help=JOURNEY_HELP + 'Each path: its pages in order, how many journeys took it and their share, how many '
                 'paid, the furthest funnel stage, stages reached and the top last pages they left from. Reads the '
                 'latest 3,000 journeys of the window. For one journey as a flow: journey_session (its flow); every '
                 'journey as one flow by step: journey_flow_all.',
            area=PLATFORM, example={'days': 30})
def journey_flows(user, a):
    from platform_admin import journey_flow

    def number(key, default, low, high):
        try:
            return max(low, min(int(a.get(key) or default), high))
        except (TypeError, ValueError):  # Not logged: a bad number is the default
            return default
    return journey_flow.common(_journey_filters(a), top=number('top', 10, 1, 30), pages=number('pages', 6, 2, 10))


@capability('journey_flow_all', 'Every visitor as one flow: the top pages at step 1, 2, 3…, how many went from each to '
                                'the next and how many left at each.', ADMIN,
            _obj({**JOURNEY_FILTERS, 'steps': {'type': 'integer', 'description': 'How many steps (default 6, 2-8)'},
                  'top': {'type': 'integer', 'description': 'Pages shown per step, the rest Other (default 5, 2-10)'}}),
            help=JOURNEY_HELP + 'The Visitor flow card on Platform → Journeys. Steps are the first pages of each '
                 'journey (a page repeated right after itself once; plain pages by path, named steps by name). Per '
                 'step: visitors, left and left_pct; its nodes with count, left (no page after it), left_pct of '
                 'those who reached it, went_on (past the last step) and the milestones first reached there; links '
                 '{step, from, to, count} into the next step. A node\'s `flow` filters journey_sessions to its '
                 'visitors. Reads the latest 3,000 journeys of the window.',
            area=PLATFORM, example={'days': 30})
def journey_flow_all(user, a):
    from platform_admin import journey_flow

    def number(key, default, low, high):
        try:
            return max(low, min(int(a.get(key) or default), high))
        except (TypeError, ValueError):  # Not logged: a bad number is the default
            return default
    flow = journey_flow.aggregate(_journey_filters(a), steps=number('steps', 6, 2, 8), top=number('top', 5, 2, 10))
    return journey_flow.compact_all(flow)


@capability('geo_block', 'Geo-block monitor: requests from outside the US that blocking would refuse, by country '
                         'and route. Nothing is blocked.', ADMIN,
            _obj({'days': {'type': 'integer', 'description': '1–90 (default 7)'},
                  'country': {'type': 'string', 'description': 'ISO code, e.g. DE'}}),
            help='Counts per day, country and route with first and last seen; the mode (GEO_BLOCK_MODE) and the DB-IP '
                 'database in use. Never IP addresses. Webhooks, MCP / OAuth, /.well-known/, health checks and '
                 'search crawlers are never counted.', area=PLATFORM, example={'days': 7})
def geo_block(user, a):
    from platform_admin import geo_block as gb
    return gb.report(a.get('days') or 7, a.get('country') or '')
