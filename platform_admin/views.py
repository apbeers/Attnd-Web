"""The Platform admin (D2, superusers only; `/console/platform/`): pricing, customers, upgrade requests, event
overrides, AI spend and a health glance. Every change always asks (page `data-confirm`, Ask Attnd confirm=True) and
is a History LogEntry (credit.history)."""
import csv
from functools import wraps

from attnd.permissions import requires
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from agent import summaries as S
from agent.registry import agent_action, param as P
from credit import history
from platform_admin import data, plans
from platform_admin.forms import EventPriceForm, OverrideForm, PricingForm, StaffEventForm
from platform_admin.models import EventOverride, PaymentRecord, PlatformSettings, UpgradeRequest

TABS = [('overview', 'Health'), ('pricing', 'Pricing'), ('customers', 'Customers'), ('requests', 'Upgrade requests'),
        ('events', 'Event overrides'), ('ai', 'AI spend')]
PRICING_FIELDS = ['standard_price_usd', 'studio_price_usd', 'free_device_limit']


# The Platform admin: the "Platform admins" role (attnd.permissions) and superusers; 404 for everyone else.
superuser_required = requires('platform_admin.change_platformsettings')


def _back(tab, **extra):
    from urllib.parse import urlencode
    return redirect(reverse('platform:home') + '?' + urlencode({'tab': tab, **extra}))


def _as_component(form, action, confirm, confirm_action):
    """A platform form drawn by the generic form component (_form.html): Save asks with the page's confirm dialog,
    as the action always asks (confirm=True)."""
    from console.components import form_json
    return form_json(form, [bf.name for bf in form], action=action, confirm_action=confirm_action,
                     submit=[{'label': 'Save', 'style': 'primary', 'confirm': confirm}])


def _pricing_component(form):
    return _as_component(form, reverse('platform:pricing'), 'Change the prices and limits for everyone?',
                         'save_platform_pricing')


def _pricing_form(post=None):
    from credit.ledger import limits
    conf = PlatformSettings.load()
    return PricingForm(post, instance=conf, initial={'new_account_daily_imports': limits().new_account_daily_imports})


@agent_action('platform_admin', 'The platform admin (superusers): prices, customers, upgrade requests, event '
              'overrides, AI spend and the health glance.',
              help='?tab=overview|pricing|customers|requests|events|ai, ?q= searches customers or events.',
              kind='read')
@requires('platform_admin.view_platformsettings')
def home(request):
    """The Platform page: its own tabs for platform admins, AI spend for staff; every other area is its own page
    under the same sub-tab nav (platform_admin/areas.py)."""
    from events.models import Event
    from platform_admin import areas
    tab = request.GET.get('tab') if request.GET.get('tab') in dict(TABS) else 'overview'
    if not areas.allowed(request.user, areas.HOME_TABS[tab]):
        first = areas.first_url(request.user)
        if not first:
            raise Http404
        return redirect(first)  # e.g. staff opening /console/platform/ land on their first area
    q = (request.GET.get('q') or '').strip()
    ctx = {'tabs': TABS, 'tab': tab, 'q': q, 'area': areas.HOME_TABS[tab]}
    if tab == 'pricing':
        ctx['form'] = _pricing_form()
        ctx['pricing'] = _pricing_component(ctx['form'])
    elif tab == 'customers':
        ctx['rows'] = data.customer_rows(data.customers(q, request.GET.get('sort') or '-date_joined', 300))
        ctx['sort'] = request.GET.get('sort') or '-date_joined'
    elif tab == 'requests':
        rows = UpgradeRequest.objects.all()
        from attnd import staff_alerts
        found = staff_alerts.parse(request.GET.get('ref'), 'upgrade')  # a staff alert's link: just that request
        if found:
            rows = rows.filter(pk=found['ids'][0])
        ctx['pending'] = rows.filter(status=UpgradeRequest.PENDING).select_related('event', 'requested_by')
        ctx['decided'] = (rows.exclude(status=UpgradeRequest.PENDING)
                          .select_related('event', 'requested_by', 'decided_by')[:30])
    elif tab == 'events':
        events = Event.objects.select_related('user').order_by('-created_at')
        if q:
            events = events.filter(name__icontains=q) | events.filter(event_code__iexact=q)
        ctx['events'] = [{'event': e, 'plan': plans.LABELS[plans.plan_of(e)], 'override': EventOverride.of(e)}
                         for e in events[:40]]
    return render(request, 'platform_admin/home.html', ctx)


@agent_action('save_platform_pricing', 'Change the plan prices (Standard, Studio), the free phone limit and AI imports '
              'a day for new accounts (superusers).', confirm=True, form=PricingForm, prefill=True,
              title='Changed the platform prices',
              example={'standard_price_usd': 299, 'studio_price_usd': 599, 'free_device_limit': 100,
                       'new_account_daily_imports': 3})
@superuser_required
def save_pricing(request):
    from credit.models import AiLimits
    if request.method != 'POST':  # the form on its own (Ask Attnd's prefill reads it here)
        form = _pricing_form()
        return render(request, 'platform_admin/home.html', {'tabs': TABS, 'tab': 'pricing', 'area': 'pricing',
                                                            'form': form, 'pricing': _pricing_component(form)})
    conf = PlatformSettings.load()
    if conf._state.adding:
        conf.save()
    before = history.snapshot(conf, PRICING_FIELDS)
    form = _pricing_form(request.POST)
    if not form.is_valid():
        messages.error(request, 'Check the prices: ' + '; '.join(f'{k}: {v[0]}' for k, v in form.errors.items()))
        return _back('pricing')
    conf = form.save(commit=False)
    conf.updated_by = request.user
    conf.save()
    history.log(request.user, conf, before, history.snapshot(conf, PRICING_FIELDS))
    limits = AiLimits.load()
    if limits._state.adding:
        limits.save()
    if limits.new_account_daily_imports != form.cleaned_data['new_account_daily_imports']:
        old = history.snapshot(limits, ['new_account_daily_imports'])
        limits.new_account_daily_imports = form.cleaned_data['new_account_daily_imports']
        limits.updated_by = request.user
        limits.save()
        history.log(request.user, limits, old, history.snapshot(limits, ['new_account_daily_imports']))
    messages.success(request, 'Saved the prices and limits.')
    return _back('pricing')


@agent_action('approve_upgrade_request', 'Approve an upgrade request (superusers): sets the plan and paid, records the '
              'payment at its price.', confirm=True, params={'request_id': P('integer', 'The upgrade request id')},
              title='Approved an upgrade', mcp=True,
              example={'request_id': '$upgrade'})
@superuser_required
@require_POST
def approve_request(request):
    req = get_object_or_404(UpgradeRequest, pk=request.POST.get('request_id'), status=UpgradeRequest.PENDING)
    event = req.event
    before = history.snapshot(event, ['paid', 'plan'])
    plans.approve(req, request.user)
    history.log(request.user, event, before, history.snapshot(event, ['paid', 'plan']))
    messages.success(request, f'{event.name} is now {plans.LABELS[req.kind]}.')
    return _back('requests')


@agent_action('decline_upgrade_request', 'Decline an upgrade request (superusers).', confirm=True,
              params={'request_id': P('integer', 'The upgrade request id')}, title='Declined an upgrade', mcp=True,
              example={'request_id': '$upgrade'})
@superuser_required
@require_POST
def decline_request(request):
    req = get_object_or_404(UpgradeRequest, pk=request.POST.get('request_id'), status=UpgradeRequest.PENDING)
    plans.decline(req, request.user)
    history.log(request.user, req, {'status': 'pending'}, {'status': 'declined'})
    messages.success(request, f'Declined the request for {req.event.name}.')
    return _back('requests')


@agent_action('event_admin_overrides', "One event's plan and overrides (superusers).", kind='read')
@superuser_required
def event_detail(request, event_id):
    from events.models import Event
    event = get_object_or_404(Event.objects.select_related('user'), pk=event_id)
    override = EventOverride.of(event) or EventOverride(event=event)
    form = _override_form(event, override)
    return render(request, 'platform_admin/event.html', {
        'tabs': TABS, 'tab': 'events', 'event': event, 'form': form,
        'overrides': _as_component(form, reverse('platform:event_save', args=[event.pk]),
                                   "Change this event's plan and overrides?", 'save_event_overrides'),
        'plan': plans.LABELS[plans.plan_of(event)], 'prices': _price_rows(event),
        'payments': PaymentRecord.objects.filter(event=event), 'requests': event.upgrade_requests.all(),
        'invoices': event.invoices.select_related('refunded_by')})


def _price_rows(event):
    """What this event costs per plan, and whether that is its own price or the platform's."""
    own, platform = plans.prices(event), plans.prices()
    row = EventOverride.of(event)
    return [{'plan': kind, 'label': plans.LABELS[kind], 'price': plans.money(own[kind]),
             'own': row is not None and getattr(row, f'{kind}_price_usd') is not None,
             'platform': plans.money(platform[kind])} for kind in (plans.STANDARD, plans.STUDIO)]


def _override_form(event, override, post=None):
    from credit.models import AiLimitOverride
    owner = AiLimitOverride.objects.filter(user=event.user).first() if event.user_id else None
    return OverrideForm(post, instance=override, initial={
        'plan': plans.plan_of(event), 'listed': event.public, 'watching': event.refresh_schedule == 'watch',
        'owner_ai_monthly_usd': owner.monthly_usd if owner else None, 'owner_ai_unlimited': bool(owner and owner.unlimited)})


@agent_action('save_event_overrides', "Set one event's plan (free / standard / studio), free phone limit, website "
              'publishing, Studio AI cap, nearby listing.',
              help="Website watching, its owner's AI credit and notes (superusers).",
              confirm=True, form=OverrideForm, prefill='platform:event', title='Changed an event\'s overrides',
              example={'event_id': '$event', 'plan': 'standard', 'free_device_limit': 500, 'notes': 'Pilot customer'})
@superuser_required
@require_POST
def save_event(request, event_id):
    from credit.models import AiLimitOverride
    from events.models import Event
    event = get_object_or_404(Event, pk=event_id)
    override = EventOverride.of(event) or EventOverride(event=event)
    before = history.snapshot(override, ['free_device_limit', 'no_free_limit', 'allow_publishing',
                                         'studio_daily_cap_usd', 'notes']) if override.pk else {}
    form = _override_form(event, override, request.POST)
    if not form.is_valid():
        messages.error(request, 'Check the form: ' + '; '.join(f'{k}: {v[0]}' for k, v in form.errors.items()))
        return redirect('platform:event', event_id=event.pk)
    created = not override.pk
    override = form.save(commit=False)
    override.event, override.updated_by = event, request.user
    override.save()
    history.log(request.user, override, before, history.snapshot(override, list(before) or ['notes']),
                flag=history.ADDITION if created else history.CHANGE)
    d = form.cleaned_data
    old = history.snapshot(event, ['plan', 'paid', 'public', 'refresh_schedule'])
    event.paid = d['plan'] != 'free'
    event.plan = Event.PLAN_STUDIO if d['plan'] == 'studio' else Event.PLAN_STANDARD
    event.public = bool(d['listed'])
    event.refresh_schedule = 'watch' if d['watching'] else 'off'
    event.save(update_fields=['plan', 'paid', 'public', 'refresh_schedule'])
    history.log(request.user, event, old, history.snapshot(event, list(old)))
    if event.user_id:
        if d['owner_ai_unlimited'] or d['owner_ai_monthly_usd'] is not None:
            AiLimitOverride.objects.update_or_create(user=event.user, defaults={
                'unlimited': d['owner_ai_unlimited'], 'updated_by': request.user,
                'monthly_usd': None if d['owner_ai_unlimited'] else d['owner_ai_monthly_usd']})
        else:
            AiLimitOverride.objects.filter(user=event.user).delete()
    messages.success(request, f'Saved {event.name}.')
    return redirect('platform:event', event_id=event.pk)


@agent_action('platform_customer', 'One customer (superusers): their events with plans and payments, AI spend and what '
              'they used.', kind='read')
@superuser_required
def customer(request, user_id):
    from events.models import Event
    user = get_object_or_404(get_user_model(), pk=user_id)
    rows = data.customer_rows([u for u in data.customers(user.email) if u.pk == user.pk])
    events = [{'event': e, 'plan': plans.LABELS[plans.plan_of(e)]} for e in Event.objects.filter(user=user)]
    return render(request, 'platform_admin/customer.html', {
        'tabs': TABS, 'tab': 'customers', 'customer': user, 'row': rows[0] if rows else None, 'events': events,
        'payments': PaymentRecord.objects.filter(event__user=user).select_related('event')})


@agent_action('customers_export', 'The customers list as rows (the CSV export; superusers).', kind='read', data='csv',
              help='Query: q (search).')
@superuser_required
def customers_csv(request):
    rows = data.customer_rows(data.customers(request.GET.get('q', ''), limit=100000))
    from attnd.csv_export import csv_safe
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="attnd-customers.csv"'
    w = csv.writer(response)
    features = list(rows[0]['features']) if rows else []
    w.writerow(['email', 'joined', 'last_active', 'events', 'plans', 'paid_usd', 'ai_month_usd', 'ai_total_usd',
                'ai_limit', *features])
    for r in rows:
        w.writerow([csv_safe(r['email']), r['joined'].date().isoformat(),
                    r['last_active'].date().isoformat() if r['last_active'] else '', r['events'], r['plans'],
                    r['paid_usd'], f'{r["ai_month"]:.2f}', f'{r["ai_total"]:.2f}', r['ai_limit'],
                    *[r['features'][f] for f in features]])
    return response


@agent_action('send_invoice', "Email an invoice for an event's plan (superusers).",
              help="The event's open invoice for that plan, or a new one at the current price (or `amount`), with "
                   'its PDF. Always asks first.',
              confirm=True,
              title='Sent an invoice', mcp=True,
              params={'plan': P('string', 'standard or studio'), 'to': P('string', 'the email address to send it to'),
                      'amount': P('number', 'USD (default: the plan\'s price)', nullable=True)},
              example={'event_id': '$event', 'plan': 'standard', 'to': 'treasurer@example.org'})
@superuser_required
@require_POST
def send_invoice(request, event_id):
    from decimal import Decimal, InvalidOperation

    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError

    from events.models import Event
    from platform_admin import billing
    event = get_object_or_404(Event, pk=event_id)
    kind, to = request.POST.get('plan'), (request.POST.get('to') or '').strip()
    amount = None
    if request.POST.get('amount'):
        try:
            amount = Decimal(request.POST['amount'])
        except InvalidOperation:  # Not logged: a bad amount is refused below as -1
            amount = Decimal('-1')
    try:
        validate_email(to)
    except ValidationError:  # Not logged: a bad address is refused below as empty
        to = ''
    if kind not in (plans.STANDARD, plans.STUDIO) or not to or (amount is not None and amount < 0):
        messages.error(request, 'Pick a plan, an email address and (optionally) an amount.')
    else:
        invoice = billing.open_invoice(event, kind)
        if invoice is None or (amount is not None and invoice.amount_usd != amount):
            invoice = billing.issue(event, kind, request.user, amount=amount)
        billing.send_receipt(invoice, to)
        messages.success(request, f'Sent invoice {invoice.number} (${invoice.amount_usd:,.2f}) to {to}.')
    return redirect('platform:event', event_id=event.pk)


@agent_action('record_payment', "Record a payment for an event by hand (cheque, bank transfer): a paid invoice, the plan "
              'applied (superusers).', confirm=True, title='Recorded a payment',
              params={'plan': P('string', 'standard or studio'), 'amount': P('number', 'USD'),
                      'note': P('string', 'how it was paid', nullable=True)}, mcp=True,
              example={'event_id': '$event', 'plan': 'standard', 'amount': 299, 'note': 'Check #1042'})
@superuser_required
@require_POST
def record_payment(request, event_id):
    from decimal import Decimal, InvalidOperation

    from events.models import Event
    from platform_admin import billing
    event = get_object_or_404(Event, pk=event_id)
    kind = request.POST.get('plan')
    try:
        amount = Decimal(request.POST.get('amount') or '')
    except InvalidOperation:  # Not logged: a bad amount is refused below
        amount = None
    if kind not in (plans.STANDARD, plans.STUDIO) or amount is None or amount < 0:
        messages.error(request, 'Pick a plan and an amount.')
    else:
        invoice = billing.record_manual(event, kind, amount, request.user, note=request.POST.get('note', ''))
        messages.success(request, f'Recorded {invoice.number}: ${amount:,.2f} for {plans.LABELS[kind]}.')
    return redirect('platform:event', event_id=event.pk)


@agent_action('refund_invoice', "Refund an event's paid invoice (superusers).",
              help='A card payment is refunded through Stripe (a Refund on its PaymentIntent: the money goes back to '
                   'the card); a payment recorded by hand is only marked refunded (pay it back yourself). Default: '
                   'everything still refundable, which for a card payment is what Stripe charged (the price plus the '
                   'sales tax Managed Payments added); `amount` for a partial refund. The invoice stays Paid and '
                   'shows Refunded / Partly refunded. `back_to_free` (default false) also puts the event back on '
                   'Free, with a full refund only. Always asks first.',
              confirm=True,
              summary=S.refund_invoice, title='Refunded an invoice', mcp=True,
              params={'invoice': P('string', "the invoice number, e.g. ATT-2026-0001 (default: the event's latest "
                                             'paid invoice with money left to refund)', nullable=True),
                      'amount': P('number', 'USD to refund (default: everything still refundable)', nullable=True),
                      'note': P('string', 'why (kept on the invoice)', nullable=True),
                      'back_to_free': P('boolean', 'true = also put the event back on Free (full refunds only; '
                                                   'default false)', nullable=True)},
              example={'event_id': '$event', 'invoice': '$invoice', 'amount': 50, 'note': 'Goodwill credit'})
@superuser_required
@require_POST
def refund_invoice(request, event_id):
    from decimal import Decimal, InvalidOperation

    from events.models import Event
    from platform_admin import billing
    event = get_object_or_404(Event, pk=event_id)
    back = redirect('platform:event', event_id=event.pk)
    invoice = billing.refundable_invoice(event, (request.POST.get('invoice') or '').strip())
    if invoice is None:
        messages.error(request, 'No such invoice on this event, or nothing left to refund.')
        return back
    amount = None
    if str(request.POST.get('amount') or '').strip():
        try:
            amount = Decimal(str(request.POST['amount']).strip())
        except InvalidOperation:  # Not logged: a bad amount is refused here
            messages.error(request, 'Enter the amount as a number of dollars, or leave it empty for a full refund.')
            return back
    to_free = str(request.POST.get('back_to_free', '')).lower() in ('1', 'true', 'on', 'yes')
    before = history.snapshot(invoice, ['refund_status', 'refunded_usd'])
    try:
        invoice, refunded, freed = billing.refund(invoice, request.user, amount=amount,
                                                  note=request.POST.get('note', ''), back_to_free=to_free)
    except billing.RefundRefused as exc:  # Not logged: billing logs Stripe's refusals; the rest are input checks
        messages.error(request, str(exc))
        return back
    history.log(request.user, invoice, before, history.snapshot(invoice, ['refund_status', 'refunded_usd']))
    how = 'through Stripe' if invoice.method == invoice.STRIPE else 'recorded (a payment made by hand: pay it back yourself)'
    messages.success(request, f'Refunded ${refunded:,.2f} of {invoice.number} {how}: '
                              f'{invoice.get_refund_status_display().lower()}.'
                     + (' The event is back on Free.' if freed else ''))
    return back


@agent_action('set_event_price', "Set one event's own price for a plan (superusers).",
              help='Every price its organizer sees or pays for that plan (upgrade request, invoices, Pay now / '
                   "Stripe Checkout, the labels) uses it instead of the platform price. At least 0.50 (Stripe's card "
                   "minimum); no price = back to the platform price. The event's open invoices for that plan at "
                   'another amount become void (the next Pay now is issued at the new price).',
              confirm=True, form=EventPriceForm, summary=S.set_event_price,
              title="Set an event's price", mcp=True,
              example={'event_id': '$event', 'plan': 'standard', 'price': 249})
@superuser_required
@require_POST
def set_event_price(request, event_id):
    from events.models import Event
    event = get_object_or_404(Event, pk=event_id)
    form = EventPriceForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Check the price: ' + '; '.join(f'{k}: {v[0]}' for k, v in form.errors.items()))
        return redirect('platform:event', event_id=event.pk)
    kind, price = form.cleaned_data['plan'], form.cleaned_data['price']
    now, voided = plans.set_event_price(event, kind, price, request.user)
    text = (f'{event.name}: {plans.LABELS[kind]} now costs {plans.money(now)}'
            + (' (its own price).' if price is not None else ' (the platform price).'))
    if voided:
        text += f' Voided the open invoice{"s" if len(voided) > 1 else ""} {", ".join(voided)} at the old price.'
    messages.success(request, text)
    return redirect('platform:event', event_id=event.pk)


@agent_action('create_event', 'Create a regular draft event (not a testing-only one) that you own (superusers).',
              help='Name, start, optional end, time zone, optional address. It shows on your Your events like one '
                   'you made; set_event_price can then give it its own price, and its Billing page takes payment. To '
                   'make it for someone else use create_event_for_owner.',
              form=StaffEventForm, exclude_fields=('owner_email',),
              fixed={'for': 'self'}, title='Created an event', mcp=True,
              example={'name': 'Spring Art Walk', 'start': '2027-04-10', 'timezone': 'America/Chicago',
                       'address': 'Near Southside, Fort Worth, TX'})
@agent_action('create_event_for_owner', 'Create a regular draft event owned by someone else (superusers).',
              help="Like create_event, plus the owner's account email (they must have signed up and confirmed it). "
                   'They see it on Your events and can edit, publish and pay for it.',
              confirm=True, form=StaffEventForm,
              fixed={'for': 'owner'}, summary=S.create_event_for_owner, title='Created an event for an organizer',
              example={'name': 'Spring Art Walk', 'start': '2027-04-10', 'timezone': 'America/Chicago',
                       'owner_email': '$email:admin'})
@superuser_required
@require_POST
def create_event(request):
    """A normal event made from the Platform (and over MCP): a draft like the console's blank event, owned by the
    person who asks or, given owner_email, by that organizer."""
    from django.utils import timezone as dj_timezone

    from attnd.zones import tz_or_utc
    from console.accounts import normalize_email
    from console.email_confirm import is_confirmed
    from diagnostics import log
    from events.models import Event, generate_event_code
    back = _back('events')
    with dj_timezone.override(tz_or_utc(request.POST.get('timezone'))):
        form = StaffEventForm(request.POST)
        valid = form.is_valid()
    if not valid:
        messages.error(request, 'Check the event: ' + '; '.join(f'{k}: {v[0]}' for k, v in form.errors.items()))
        return back
    d = form.cleaned_data
    owner = request.user
    email = normalize_email(d.get('owner_email') or '') if request.POST.get('for') != 'self' else ''
    if email:
        owner = get_user_model().objects.filter(email__iexact=email).first()
        if owner is None:
            messages.error(request, f'No account uses {email}. They need to sign up first.')
            return back
        if not is_confirmed(owner):
            messages.error(request, f'{email} hasn’t confirmed their email yet. Try again once they have.')
            return back
    event = Event.objects.create(name=d['name'], start_time=d['start'], end_time=d.get('end'),
                                 timezone=d['timezone'], address=d.get('address') or '', user=owner,
                                 event_code=generate_event_code(), status=Event.STATUS_DRAFT)
    history.log(request.user, event, flag=history.ADDITION)
    log.info('server.event.created_by_staff', f'Event {event.pk} created from the Platform', event_id=event.pk,
             for_someone_else=owner.pk != request.user.pk)
    who = 'you own it' if owner.pk == request.user.pk else f'{owner.email} owns it'
    messages.success(request, f'Created “{event.name}” (event id {event.pk}, code {event.event_code}, draft): {who}. '
                              'Set its price here; its Billing page takes payment.')
    return redirect('platform:event', event_id=event.pk)
