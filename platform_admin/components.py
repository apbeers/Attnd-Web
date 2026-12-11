"""The Platform admin's health glance as a component (superusers only): the page's Overview tab and the canvas's
Platform tab."""
from django.http import Http404
from django.urls import reverse

from console.components import component


@component('platform_health', 'Platform health', 'Superusers only: AI spend this month against the alert, events '
           'live now, sign-ups this week.',
           help='Failed AI jobs and push failures in the last day, Google API calls today.',
           ids=(),
           audience='superuser', permission='platform_admin.change_platformsettings', page=lambda ids: reverse('platform:home'))
def platform_health(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm('platform_admin.change_platformsettings')):
        raise Http404
    from platform_admin import data
    h = data.health()
    return {'name': 'Platform health', 'ai_month': f"{h['ai_month']:,.2f}", 'ai_alert': f"{h['ai_alert']:,.0f}",
            'ai_percent': h['ai_percent'], 'events_live': h['events_live'], 'signups_week': h['signups_week'],
            'failed_jobs': h['failed_jobs'], 'push_failures': h['push_failures'],
            'google': [{'api': k, 'counts': str(v)} for k, v in (h['google'] or {}).items()],
            'url': reverse('platform:home')}


# ---------------------------------------------------------------------------
# Billing (platform admins): prices, upgrade requests, one event's payments / invoices / refunds, customers. Pages
# draw them (Platform → Pricing, Upgrade requests, Event overrides, a customer) and so do the chat and MCP cards, whose
# buttons and forms run the same always-ask writes (agent/card_actions.py).
# ---------------------------------------------------------------------------

ADMIN = 'platform_admin.change_platformsettings'


def _admin(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(ADMIN)):
        raise Http404


def _money(value):
    from platform_admin import plans
    return plans.money(value)


def _pricing_bind(user, ids, post):
    from platform_admin.views import _pricing_form
    _admin(user)
    form = _pricing_form(post)
    form.is_valid()
    return form


@component('platform_pricing', 'Prices and limits', 'Platform admins: the plan prices, the free phone limit and AI '
           'imports a day for new accounts.',
           help='Used everywhere a price shows (Remove the limit, Upgrade to publish, invoices, Checkout); an event '
                'with its own price keeps it. Saving always asks.',
           ids=(), audience='superuser', permission=ADMIN, form=_pricing_bind,
           renders=('save_platform_pricing',), page=lambda ids: reverse('platform:home') + '?tab=pricing')
def platform_pricing(user, form=None):
    from console.components import form_json
    from platform_admin.views import _pricing_form
    _admin(user)
    form = form or _pricing_form()
    data = form_json(form, [('grid', 'standard_price_usd', 'studio_price_usd'),
                            ('grid', 'free_device_limit', 'new_account_daily_imports')],
                     action=reverse('platform:pricing'), confirm_action='save_platform_pricing',
                     submit=[{'label': 'Save', 'style': 'primary',
                              'confirm': 'Change the prices and limits for everyone?'}])
    data['no_ai'] = True  # numbers a person decides
    return {'name': 'Prices and limits', 'form': data}


def _requests(user):
    from platform_admin.models import UpgradeRequest
    _admin(user)
    return [{'upgrade_request_id': r.pk, 'upgrade_request': r} for r in
            UpgradeRequest.objects.filter(status=UpgradeRequest.PENDING).select_related('event', 'requested_by')[:50]]


@component('upgrade_request_row', 'Upgrade request', 'Platform admins: one pending upgrade or "remove the limit" '
           'request with Approve / Decline.',
           help='The event, the plan and its price, who asked and when, their message. Approve sets the plan and '
                'records the payment at that price; both always ask. With no ids: every pending request.',
           ids=('upgrade_request_id',), expand=_requests, audience='superuser', permission=ADMIN,
           actions=(('approve_upgrade_request', 'Approve'), ('decline_upgrade_request', 'Decline')),
           page=lambda ids: reverse('platform:home') + '?tab=requests')
def upgrade_request_row(user, upgrade_request_id=None, upgrade_request=None):
    from django.utils.timesince import timesince

    from platform_admin.models import UpgradeRequest
    _admin(user)
    r = upgrade_request or UpgradeRequest.objects.select_related('event', 'requested_by').filter(pk=upgrade_request_id).first()
    if r is None:
        raise Http404
    pending = r.status == UpgradeRequest.PENDING
    price = _money(r.price_usd)
    actions = [{'name': 'approve_upgrade_request', 'style': 'primary', 'fields': {'request_id': r.pk},
                'confirm_text': f'Approve {r.get_kind_display()} for {r.event.name} ({price})? It sets the plan and '
                                'records the payment.'},
               {'name': 'decline_upgrade_request', 'style': 'ghost', 'fields': {'request_id': r.pk},
                'confirm_text': 'Decline this request?'}] if pending else []
    return {'id': r.pk, 'event_id': r.event_id, 'event': r.event.name, 'code': r.event.event_code,
            'kind': r.get_kind_display(), 'price': price, 'status': r.get_status_display(), 'pending': pending,
            'by': r.requested_by.email if r.requested_by_id else '', 'ago': timesince(r.created_at),
            'message': r.message[:300], 'url': reverse('platform:event', args=[r.event_id]), 'actions': actions}


def _event(user, event_id, event):
    from events.models import Event
    _admin(user)
    if event is None:
        event = Event.objects.select_related('user').filter(pk=event_id).first()
        if event is None:
            raise Http404
    return event


def _overrides_bind(user, ids, post):
    from platform_admin.models import EventOverride
    from platform_admin.views import _override_form
    event = _event(user, ids.get('event_id'), None)
    form = _override_form(event, EventOverride.of(event) or EventOverride(event=event), post)
    form.is_valid()
    return form


@component('platform_event_overrides', 'Plan and overrides', "Platform admins: one event's plan, phone limit, "
           'publishing, AI caps, nearby listing, website watching and notes.',
           help='Saving always asks.',
           ids=('event_id',), audience='superuser', permission=ADMIN, form=_overrides_bind,
           renders=('save_event_overrides',), page=lambda ids: reverse('platform:event', args=[ids['event_id']]))
def platform_event_overrides(user, event_id=None, event=None, form=None):
    from console.components import form_json
    from platform_admin import plans
    from platform_admin.models import EventOverride
    from platform_admin.views import _override_form
    event = _event(user, event_id, event)
    form = form or _override_form(event, EventOverride.of(event) or EventOverride(event=event))
    data = form_json(form, [bf.name for bf in form], action=reverse('platform:event_save', args=[event.pk]),
                     confirm_action='save_event_overrides',
                     submit=[{'label': 'Save', 'style': 'primary', 'confirm': "Change this event's plan and overrides?"}])
    data['no_ai'] = True
    return {'event_id': event.pk, 'name': event.name, 'code': event.event_code, 'plan': plans.LABELS[plans.plan_of(event)],
            'owner': event.user.email if event.user_id else '', 'owner_id': event.user_id or '',
            'owner_url': reverse('platform:customer', args=[event.user_id]) if event.user_id else '',
            'console_url': reverse('console:event', args=[event.pk]), 'form': data}


def _invoices(event):
    from django.utils import timezone

    from console.components.catalog import _tz, fmt
    out = []
    with timezone.override(_tz(event)):
        for i in event.invoices.select_related('refunded_by')[:50]:
            out.append({'number': i.number, 'plan': i.get_plan_display(), 'charged': f'{i.charged_usd:,.2f}',
                        'status': i.get_status_display(), 'paid': i.status == i.PAID, 'method': i.get_method_display(),
                        'refund': i.refund_status, 'refund_label': i.get_refund_status_display() if i.refund_status else '',
                        'refunded': f'{i.refunded_usd:,.2f}', 'refunded_at': fmt(i.refunded_at, 'M j, Y'),
                        'refunded_by': i.refunded_by.email if i.refunded_by_id else '', 'stripe_refund': i.stripe_refund,
                        'date': fmt(i.issued_at, 'M j, Y'),
                        'pdf': reverse('console:event_invoice_pdf', args=[event.pk, i.number])})
    return out


@component('platform_event_billing', 'Prices, payments and invoices', "Platform admins: one event's prices, "
           'payments, invoices and refunds, with the forms to change them.',
           help="Every form always asks. A card payment's refund goes back through Stripe (everything left = what "
                'Stripe charged, tax included); one made by hand is only marked refunded.',
           ids=('event_id',), audience='superuser', permission=ADMIN,
           renders=('set_event_price', 'record_payment', 'refund_invoice', 'send_invoice'),
           page=lambda ids: reverse('platform:event', args=[ids['event_id']]))
def platform_event_billing(user, event_id=None, event=None):
    from console.components import form_json
    from platform_admin import billing
    from platform_admin.forms import EventPriceForm, RecordPaymentForm, RefundForm, SendInvoiceForm
    from platform_admin.models import Invoice, PaymentRecord
    from platform_admin.views import _price_rows
    event = _event(user, event_id, event)

    def form(f, layout, url, action, label, confirm):
        data = form_json(f, layout, action=reverse(url, args=[event.pk]), confirm_action=action,
                         submit=[{'label': label, 'style': 'secondary', 'confirm': confirm}])
        data['no_ai'] = True
        return data
    refundable = [i for i in event.invoices.filter(status=Invoice.PAID) if i.refundable_usd > 0]
    owner = event.user.email if event.user_id else ''
    return {
        'event_id': event.pk, 'name': f'Billing · {event.name}', 'prices': _price_rows(event),
        'price_form': form(EventPriceForm(), [('grid', 'plan', 'price')], 'platform:event_price', 'set_event_price',
                           'Set the price', "Change what this event's organizer pays? Open invoices at another "
                                            'amount become void.'),
        'payments': [{'date': f'{p.paid_at:%b %-d, %Y}', 'plan': p.get_plan_display(), 'amount': f'{p.amount_usd:,.2f}',
                      'note': p.note} for p in PaymentRecord.objects.filter(event=event)[:50]],
        'payment_form': form(RecordPaymentForm(), [('grid', 'plan', 'amount'), 'note'], 'platform:record_payment',
                             'record_payment', 'Record a payment',
                             'Record this payment? The plan applies and a paid invoice is made.'),
        'invoices': _invoices(event),
        'refund_form': form(RefundForm(invoices=refundable), ['invoice', ('grid', 'amount', 'note'), 'back_to_free'],
                            'platform:refund_invoice', 'refund_invoice', 'Refund',
                            'Refund this invoice? A card payment goes back to the card through Stripe; a payment '
                            'made by hand is only marked refunded.') if refundable else None,
        'invoice_form': form(SendInvoiceForm(initial={'to': owner}), [('grid', 'plan', 'to'), 'amount'],
                             'platform:send_invoice', 'send_invoice', 'Send the invoice',
                             'Email this invoice (with its PDF)?'),
        'stripe': billing.stripe_enabled(),
        'requests': [{'date': f'{r.created_at:%b %-d}', 'kind': r.get_kind_display(), 'status': r.get_status_display()}
                     for r in event.upgrade_requests.all()[:20]],
    }


@component('platform_event', 'Event on the Platform', "Platform admins: one event's plan and overrides, prices, "
           'payments, invoices and refunds.',
           ids=('event_id',), audience='superuser', permission=ADMIN,
           parts=('platform_event_overrides', 'platform_event_billing'),
           page=lambda ids: reverse('platform:event', args=[ids['event_id']]),
           chat_only='A composite of the Platform event page\'s two parts (overrides, billing).')
def platform_event(user, event_id=None, event=None):
    from console.components import get
    event = _event(user, event_id, event)
    parts = [{**get(name).data(user, event=event), 'component': name, 'ids': {'event_id': event.pk}}
             for name in ('platform_event_overrides', 'platform_event_billing')]
    return {'id': event.pk, 'name': event.name, 'parts': parts}


def _new_event_bind(user, ids, post):
    from platform_admin.forms import StaffEventForm
    _admin(user)
    form = StaffEventForm(post)
    form.is_valid()
    return form


@component('platform_new_event', 'New event', 'Platform admins: create a regular draft event, owned by you or by an '
           "organizer's confirmed account.",
           help='Not testing-only: it shows on the owner\'s Your events and its Billing page takes payment. Always asks.',
           ids=(), audience='superuser', permission=ADMIN, form=_new_event_bind,
           renders=('create_event', 'create_event_for_owner'), page=lambda ids: reverse('platform:home') + '?tab=events')
def platform_new_event(user, form=None):
    from console.components import form_json
    from platform_admin.forms import StaffEventForm
    _admin(user)
    data = form_json(form or StaffEventForm(), [('grid', 'name', 'timezone'), ('grid', 'start', 'end'), 'address',
                                                 'owner_email'],
                     action=reverse('platform:event_create'), confirm_action='create_event_for_owner',
                     submit=[{'label': 'Create the event', 'style': 'secondary',
                              'confirm': 'Create this event? With an owner email, that person owns it.'}])
    data['hidden'] = {'for': 'owner'}
    data['no_ai'] = True
    return {'name': 'New event', 'form': data}


def _customers(user):
    from platform_admin import data
    _admin(user)
    return [{'customer_id': u.pk} for u in data.customers('', '-date_joined', 30)]


def _customer(user, customer_id):
    from django.contrib.auth import get_user_model
    _admin(user)
    person = get_user_model().objects.filter(pk=customer_id).first()
    if person is None:
        raise Http404
    return person


@component('customer_row', 'Customer', 'Platform admins: one customer (an account with events): events, plans, paid, '
           'AI this month.',
           help='With no ids: the newest 30. The Customers tab searches and sorts them all, with the CSV.',
           ids=('customer_id',), expand=_customers, detail='customer_detail', audience='superuser', permission=ADMIN,
           page=lambda ids: reverse('platform:customer', args=[ids['customer_id']]),
           chat_only="The Customers tab is a sortable table with the CSV; the chat and the customer's page show rows.")
def customer_row(user, customer_id=None):
    from platform_admin import data
    person = _customer(user, customer_id)
    rows = data.customer_rows([u for u in data.customers(person.email) if u.pk == person.pk])
    r = rows[0] if rows else {}
    return {'id': person.pk, 'email': person.email, 'joined': f'{person.date_joined:%b %-d, %Y}',
            'events': r.get('events', 0), 'plans': r.get('plans', ''), 'paid': f"{r.get('paid_usd') or 0:,.0f}",
            'ai_month': f"{r.get('ai_month') or 0:,.2f}", 'url': reverse('platform:customer', args=[person.pk])}


@component('customer_detail', 'Customer detail', 'Platform admins: one customer: AI spend and limit, what they used, '
           'their events with plans and their payments.',
           ids=('customer_id',), audience='superuser', permission=ADMIN,
           page=lambda ids: reverse('platform:customer', args=[ids['customer_id']]))
def customer_detail(user, customer_id=None, customer=None):
    from django.utils.timesince import timesince

    from events.models import Event
    from platform_admin import data, plans
    from platform_admin.models import PaymentRecord
    person = customer or _customer(user, customer_id)
    _admin(user)
    rows = data.customer_rows([u for u in data.customers(person.email) if u.pk == person.pk])
    r = rows[0] if rows else None
    return {'id': person.pk, 'name': person.email, 'joined': f'{person.date_joined:%b %-d, %Y}',
            'last_active': f'{timesince(person.last_login)} ago' if person.last_login else 'never',
            'ai_month': f"{r['ai_month']:,.2f}" if r else '', 'ai_total': f"{r['ai_total']:,.2f}" if r else '',
            'ai_limit': r['ai_limit'] if r else '', 'paid': f"{r['paid_usd']:,.0f}" if r else '',
            'features': [{'label': k, 'value': v} for k, v in (r['features'] if r else {}).items()],
            'events': [{'id': e.pk, 'name': e.name, 'plan': plans.LABELS[plans.plan_of(e)],
                        'status': e.get_status_display(), 'url': reverse('platform:event', args=[e.pk])}
                       for e in Event.objects.filter(user=person)],
            'payments': [{'date': f'{p.paid_at:%b %-d, %Y}', 'event': p.event.name, 'plan': p.get_plan_display(),
                          'amount': f'{p.amount_usd:,.0f}'}
                         for p in PaymentRecord.objects.filter(event__user=person).select_related('event')]}


# ---------------------------------------------------------------------------
# Jobs (superusers: background.view_jobrun): the overview, one job's row and its detail with Stop / Retry. Platform
# → Jobs and a job's page draw them; so do the chat and MCP cards (Stop and Retry always ask).
# ---------------------------------------------------------------------------

JOBS_VIEW, JOBS_CHANGE = 'background.view_jobrun', 'background.change_jobrun'


def _jobs_viewer(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(JOBS_VIEW)):
        raise Http404


def _job_json(r):
    """A jobs.row() as plain JSON (cards are stored): who it ran for, when, how long, its status and AI cost."""
    return {'id': r['id'], 'kind': r['kind'], 'status': r['status'], 'status_label': r['status_label'],
            'running': r['running'], 'stuck': r['stuck'], 'failed': r['failed'], 'detail': r['detail'][:300],
            'started': f"{r['started_at']:%b %-d, %H:%M:%S}", 'started_iso': r['started_at'].isoformat(),
            'duration': r['duration'], 'cpu': r['cpu'], 'memory': r['memory'], 'memory_growth': r['memory_growth'],
            'ai_calls': r['ai_calls'], 'ai_cost': f"{r['ai_cost']:.4f}", 'tokens': r['tokens'],
            'input_tokens': r['input_tokens'], 'output_tokens': r['output_tokens'], 'changes': r['changes'],
            'key': r['key'], 'trigger': r['trigger'], 'dyno': r['dyno'],
            'user': r['user'], 'user_id': r['user_id'], 'event': r['event'], 'event_id': r['event_id'],
            'owner': r['owner'], 'system': r.get('system', ''), 'url': reverse('platform:job', args=[r['id']])}


def _jobs(user):
    from platform_admin import jobs
    _jobs_viewer(user)
    data = jobs.recent({}, limit=20)
    seen, out = set(), []
    for r in data['running'] + data['rows']:
        if r['id'] not in seen:
            seen.add(r['id'])
            out.append({'job_id': r['id'], 'job_row': r})
    return out


@component('job_row', 'Background job', 'Superusers: one background job: kind, who it ran for, status, duration, AI '
           'cost.',
           help='With no ids: the running ones and the 20 most recent. Platform → Jobs filters them all.',
           ids=('job_id',), expand=_jobs, detail='job_detail', audience='superuser', permission=JOBS_VIEW,
           page=lambda ids: reverse('platform:job', args=[ids['job_id']]),
           chat_only='Platform → Jobs is a filterable table; the chat and MCP cards show rows.')
def job_row(user, job_id=None, job_row=None):
    from background.models import JobRun
    from platform_admin import jobs
    _jobs_viewer(user)
    if job_row is None:
        run = JobRun.objects.filter(pk=job_id).first()
        if run is None:
            raise Http404
        users, events = jobs._names([run])
        job_row = jobs.row(run, users, events)
    return {**_job_json(job_row), 'name': job_row['kind']}


@component('job_detail', 'Background job detail', 'Superusers: one background job: what it ran for, its result, '
           'AI cost, memory, with Stop / Retry.',
           help="Stop (a running AI import or Ask Attnd run) and Retry (a failed one, same inputs) always ask. The "
                "job's page adds its timeline, History with Undo, AI calls and log lines.",
           ids=('job_id',), audience='superuser', permission=JOBS_VIEW,
           actions=(('stop_job', 'Stop'), ('retry_job', 'Retry')),
           page=lambda ids: reverse('platform:job', args=[ids['job_id']]))
def job_detail(user, job_id=None, detail=None):
    from background.models import JobRun
    from platform_admin import jobs
    _jobs_viewer(user)
    if detail is None:
        run = JobRun.objects.filter(pk=job_id).first()
        if run is None:
            raise Http404
        detail = jobs.detail(run, user)
    r, src, group = detail['row'], detail['source'], detail['group']
    can_change = user.has_perm(JOBS_CHANGE)
    actions = []
    if can_change and detail['can_stop']:
        actions.append({'name': 'stop_job', 'style': 'danger',
                        'confirm_text': f"Stop this {r['kind']}? Its run is abandoned and saves nothing more."})
    if can_change and detail['can_retry']:
        actions.append({'name': 'retry_job', 'style': 'secondary',
                        'confirm_text': f"Run this {r['kind']} again with the same inputs? It may spend AI credit."})
    return {**_job_json(r), 'name': src.get('title') or r['kind'], 'summary': src.get('summary') or '',
            'error': (src.get('error') or '')[:1500], 'unread': src.get('unread') or '',
            'dates_estimated': src.get('dates_estimated') or '',
            'links': [{'label': link['label'], 'url': link['url']} for link in src.get('links') or []],
            'group': ({'id': group.pk, 'title': group.title[:120], 'count': group.count,
                       'status': group.get_status_display(), 'url': reverse('diagnostics:log_error', args=[group.pk])}
                      if group else None),
            'stuck_after': detail['stuck_after'], 'can_stop': detail['can_stop'], 'logs_url': detail['logs_url'],
            'actions': actions}


@component('jobs_overview', 'Background jobs', 'Superusers: jobs running now, failures and AI cost in 24 h, the '
           "scheduler's health and the month's AI forecast.",
           help='Warnings when the scheduler is overdue, the AI forecast passes the alert or the database runs out '
                'of connections. Platform → Jobs adds the filters, totals per kind and recent jobs.',
           ids=(), audience='superuser', permission=JOBS_VIEW, page=lambda ids: reverse('platform:jobs'))
def jobs_overview(user):
    from django.utils.timesince import timesince

    from platform_admin import jobs
    _jobs_viewer(user)
    t = jobs.totals()[0]
    health, cost, db = jobs.scheduler_health(), jobs.cost(), jobs.db_connections()
    running = jobs.recent({}, limit=1)['running']
    last = health['last_run']
    return {'name': 'Background jobs', 'running': [_job_json(r) for r in running],
            'runs_24h': t['runs'], 'failed_24h': t['failed'], 'failure_rate': t['failure_rate'],
            'cost_24h': f"{t['cost']:.2f}", 'work_24h': t['duration'] or '0 ms',
            'spent': f"{cost['spent']:.2f}", 'projected': f"{cost['projected']:.2f}",
            'alert': f"{cost['alert']:.0f}" if cost['alert'] else '', 'cost_warning': cost['warning'],
            'cost_passed': cost['passed'], 'scheduler_overdue': health['scheduler_overdue'],
            'last_run': last.isoformat() if last else '', 'last_run_ago': f'{timesince(last)} ago' if last else '',
            'overdue_steps': list(health['overdue']),
            'db_warning': bool(db and db.get('warning')), 'db_total': (db or {}).get('total'),
            'db_limit': (db or {}).get('limit'), 'url': reverse('platform:jobs')}


# ---------------------------------------------------------------------------
# Connected apps (staff: mcp_server.use_mcp): MCP connections with Revoke (always asks). Staff see their own,
# mcp_server.manage_mcp everyone's (platform_admin/views_mcp.py _visible).
# ---------------------------------------------------------------------------

def _grants(user):
    from platform_admin import hooks
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(hooks.MCP_PERMISSION)):
        raise Http404
    from platform_admin.views_mcp import _visible
    return _visible(user)


def _active_grants(user):
    return [{'grant_id': g.pk, 'grant': g} for g in _grants(user).filter(revoked_at__isnull=True)[:100]]


@component('connected_app_row', 'Connected app', "One MCP connection (Claude or another assistant): who it acts "
           'for, when it connected and was last used, with Revoke.',
           help='Revoke always asks; its tokens stop working at once. Staff see their own connections, MCP admins '
                "everyone's. With no ids: every active connection.",
           ids=('grant_id',), expand=_active_grants, audience='staff', permission='mcp_server.use_mcp',
           actions=(('revoke_connected_app', 'Revoke'),), page=lambda ids: reverse('platform:connected_apps'))
def connected_app_row(user, grant_id=None, grant=None):
    from django.utils.timesince import timesince
    grant = grant or _grants(user).select_related('user').filter(pk=grant_id).first()
    if grant is None:
        raise Http404
    name = grant.client_name or 'MCP client'
    active = grant.revoked_at is None
    return {'id': grant.pk, 'name': name, 'person': grant.user.email,
            'show_person': user.has_perm('mcp_server.manage_mcp'),
            'connected': f'{grant.created_at:%b %-d, %H:%M}', 'connected_iso': grant.created_at.isoformat(),
            'last_used': f'{timesince(grant.last_used_at)} ago' if grant.last_used_at else '',
            'returns_to': grant.redirect_host, 'active': active,
            'ended': f'{grant.revoked_at:%b %-d, %H:%M} · {grant.revoked_reason}' if not active else '',
            'actions': [{'name': 'revoke_connected_app', 'style': 'danger', 'fields': {'grant_id': grant.pk},
                         'confirm_text': f'Revoke {name}’s connection for {grant.user.email}? It has to connect '
                                         'again.'}] if active else []}


@component('connected_apps', 'Connected apps', 'Every MCP connection this person may see (Claude and other '
           'assistants), each with Revoke, and the recently ended ones.',
           help="Staff see their own, MCP admins everyone's. Revoke always asks.",
           ids=(), audience='staff', permission='mcp_server.use_mcp', parts=('connected_app_row',),
           page=lambda ids: reverse('platform:connected_apps'))
def connected_apps(user):
    from console.components import get
    rows = _grants(user).select_related('user', 'application')
    parts = [{**get('connected_app_row').data(user, grant=g), 'component': 'connected_app_row',
              'ids': {'grant_id': g.pk}} for g in rows.filter(revoked_at__isnull=True)[:100]]
    ended = [{'name': g.client_name or 'MCP client', 'person': g.user.email,
              'ended': f'{g.revoked_at:%b %-d, %H:%M}', 'reason': g.revoked_reason}
             for g in rows.filter(revoked_at__isnull=False).order_by('-revoked_at')[:20]]
    return {'name': 'Connected apps', 'parts': parts, 'ended': ended,
            'everyone': user.has_perm('mcp_server.manage_mcp'), 'url': reverse('platform:connected_apps')}


# ---------------------------------------------------------------------------
# Diagnostics error groups (staff: diagnostics.view_diagnosticsession): one group's status, counts and where, with
# Mark new / known / fixed (diagnostics.change_errorgroup; never asks: History takes it back). The error group page
# draws it above its occurrences; the chat and MCP cards show it with the same buttons.
# ---------------------------------------------------------------------------

LOGS_VIEW = 'diagnostics.view_diagnosticsession'


def _group(user, error_group_id):
    from diagnostics.models import ErrorGroup
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(LOGS_VIEW)):
        raise Http404
    group = ErrorGroup.objects.filter(pk=error_group_id).first()
    if group is None:
        raise Http404
    return group


def _open_groups(user):
    from diagnostics.models import ErrorGroup
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(LOGS_VIEW)):
        raise Http404
    return [{'error_group_id': g.pk, 'error_group': g}
            for g in ErrorGroup.objects.exclude(status=ErrorGroup.FIXED).order_by('-last_seen')[:20]]


@component('error_group', 'Error group', 'Staff: one error group (the same error, grouped): status, counts, where, '
           'first and last seen, with Mark new / known / fixed.',
           help='Fixed remembers the release, so the error reopens when it comes back on a newer one. The page adds '
                "the latest occurrences with the lines before each. With no ids: the 20 newest that aren't fixed.",
           ids=('error_group_id',), expand=_open_groups, audience='staff', permission=LOGS_VIEW,
           kwarg_map={'group_id': 'error_group_id'},
           actions=(('set_error_group_status', 'Mark'),),
           page=lambda ids: reverse('diagnostics:log_error', args=[ids['error_group_id']]))
def error_group(user, error_group_id=None, error_group=None):
    from django.utils.timesince import timesince

    from diagnostics.models import ErrorGroup
    g = error_group or _group(user, error_group_id)
    actions = [{'name': 'set_error_group_status', 'label': f'Mark {label.lower()}', 'fields': {'status': value},
                'style': 'primary' if value == ErrorGroup.FIXED else 'secondary'}
               for value, label in ErrorGroup.STATUSES
               if value != g.status and user.has_perm('diagnostics.change_errorgroup')]
    return {'id': g.pk, 'name': g.title or g.event, 'status': g.status,
            'status_label': g.get_status_display(), 'fixed_release': g.fixed_release, 'count': g.count,
            'hour_count': g.hour_count, 'source': g.source, 'env': g.env, 'event': g.event, 'where': g.where,
            'first_seen': f'{timesince(g.first_seen)} ago' if g.first_seen else '',
            'last_seen': f'{timesince(g.last_seen)} ago' if g.last_seen else '',
            'first_release': g.first_release, 'last_release': g.last_release, 'fingerprint': g.fingerprint[:16],
            'url': reverse('diagnostics:log_error', args=[g.pk]), 'actions': actions}
