"""Plans (owner, Nov 21, 2026): **Free** (an unpaid demo: 20 phones), **Standard** (paid: no phone limit, nearby
listing), **Studio** (Standard + publishing the event's website). Prices live in `PlatformSettings` (the Platform
admin page); one event may have its own (`EventOverride.standard_price_usd` / `studio_price_usd`, Dec 10, 2026), so
every price shown or charged for an event is `prices(event)` / `price_label(kind, event)`. With Stripe set up an
upgrade is paid through Checkout (platform_admin/billing.py); without it, a request the owner approves."""
from decimal import Decimal

from django.utils import timezone

FREE, STANDARD, STUDIO = 'free', 'standard', 'studio'
LABELS = {FREE: 'Free', STANDARD: 'Standard', STUDIO: 'Studio'}
RANK = {FREE: 0, STANDARD: 1, STUDIO: 2}
# The lowest price an event may be given: Stripe's card minimum in USD (Checkout refuses less).
MIN_EVENT_PRICE = Decimal('0.50')


def prices(event=None):
    """{standard, studio} in USD: the platform's prices, or this event's own where it has one."""
    from platform_admin.models import EventOverride, PlatformSettings
    s = PlatformSettings.load()
    out = {STANDARD: s.standard_price_usd, STUDIO: s.studio_price_usd}
    row = EventOverride.of(event) if event is not None and getattr(event, 'pk', None) else None
    if row is not None:
        for kind in (STANDARD, STUDIO):
            own = getattr(row, f'{kind}_price_usd')
            if own is not None:
                out[kind] = own
    return out


def money(value):
    """$299, $12.50."""
    return f'${value:,.0f}' if value == int(value) else f'${value:,.2f}'


def price_label(kind, event=None):
    return money(prices(event)[kind])


def set_event_price(event, kind, price, user=None, via='platform'):
    """Give the event its own price for `kind` (None = back to the platform's): the override row, a History entry
    (when someone did it), its open invoices for that plan at another amount voided, logged. Returns
    (the price now, the voided invoice numbers). The caller checked the minimum (MIN_EVENT_PRICE)."""
    from credit import history
    from diagnostics import log
    from platform_admin import billing
    from platform_admin.models import EventOverride
    field = f'{kind}_price_usd'
    override = EventOverride.of(event) or EventOverride(event=event)
    created = not override.pk
    before = history.snapshot(override, [field]) if override.pk else {}
    setattr(override, field, price)
    override.updated_by = user
    override.save()
    event._override_cache = override
    if user is not None:
        history.log(user, override, before, history.snapshot(override, [field]),
                    flag=history.ADDITION if created else history.CHANGE)
    now = prices(event)[kind]
    voided = billing.void_open_at_other_price(event, kind, now)
    log.info('server.billing.price_set', f'Event {event.pk} {kind} price set', event_id=event.pk, plan=kind,
             price_usd=str(price) if price is not None else '', voided=len(voided), via=via)
    return now, voided


def plan_of(event):
    if event.plan == event.PLAN_STUDIO:
        return STUDIO
    return STANDARD if event.paid else FREE


PLAN_TONES = {FREE: 'muted', STANDARD: 'neutral', STUDIO: 'info'}
PLAN_TITLES = {FREE: 'Free: an unpaid demo, limited phones', STANDARD: 'Standard: paid, no phone limit, nearby listing',
               STUDIO: 'Studio: Standard + publishing the event website'}


def override_details(event):
    """What the Platform admin changed for this event (EventOverride) and for its owner's AI credit, as short lines;
    [] when nothing applies (a row with only notes or defaults doesn't count). One query."""
    from events.models import Event
    if not event.pk:
        return []
    row = getattr(event, '_override_row', None)
    if row is None:
        row = Event.objects.filter(pk=event.pk).values(
            'override__free_device_limit', 'override__no_free_limit', 'override__allow_publishing',
            'override__studio_daily_cap_usd', 'override__standard_price_usd', 'override__studio_price_usd',
            'user__ai_limit__unlimited', 'user__ai_limit__monthly_usd').first() or {}
        event._override_row = row
    out = []
    if row.get('override__no_free_limit'):
        out.append('No free phone limit')
    elif row.get('override__free_device_limit') is not None:
        out.append(f'Free phones: {row["override__free_device_limit"]}')
    if row.get('override__allow_publishing'):
        out.append('Website publishing allowed without Studio')
    for kind in (STANDARD, STUDIO):
        if row.get(f'override__{kind}_price_usd') is not None:
            out.append(f'{LABELS[kind]} price: {money(row[f"override__{kind}_price_usd"])}')
    if row.get('override__studio_daily_cap_usd') is not None:
        out.append(f'Studio AI per day: ${row["override__studio_daily_cap_usd"]:,.2f}')
    if row.get('user__ai_limit__unlimited'):
        out.append("Owner's AI credit: no limit")
    elif row.get('user__ai_limit__monthly_usd') is not None:
        out.append(f"Owner's AI credit: ${row['user__ai_limit__monthly_usd']:,.0f} a month")
    return out


def header_badges(event, user):
    """The event header's plan badge (Free / Standard / Studio) and, when an override applies, an "Override" badge:
    staff with the Platform page see what it changes (title + a link for platform admins), others only that one
    applies."""
    from django.urls import reverse
    plan = plan_of(event)
    out = [{'label': LABELS[plan], 'tone': PLAN_TONES[plan], 'title': PLAN_TITLES[plan], 'kind': 'plan'}]
    details = override_details(event)
    if details:
        staff = user.has_perm('platform_admin.view_platformsettings')
        out.append({'label': 'Override', 'tone': 'warning', 'kind': 'override',
                    'title': ' · '.join(details) if staff else 'Attnd changed a limit for this event',
                    'details': details if staff else [],
                    'url': reverse('platform:event', args=[event.pk])
                    if user.has_perm('platform_admin.change_platformsettings') else ''})
    return out


# May the event's Studio website be public? Studio's rule (studio/access.py), named here with the plans.
from studio.access import can_go_live  # noqa: E402,F401


def request_upgrade(event, user, kind, message=''):
    """An upgrade request (one pending per event and kind) + an email to the admins. Returns (request, created)."""
    from platform_admin.models import UpgradeRequest
    pending = UpgradeRequest.objects.filter(event=event, kind=kind, status=UpgradeRequest.PENDING).first()
    if pending is not None:
        return pending, False
    req = UpgradeRequest.objects.create(event=event, requested_by=user, kind=kind, price_usd=prices(event)[kind],
                                        message=(message or '')[:2000])
    alert(req)
    from platform_admin import journeys
    journeys.user_step(user.pk if user else None, 'upgrade_request', kind)
    return req, True


def alert(req):
    """The staff alert (kind `upgrade`): who asks for which plan on which event, with the link to decide."""
    from django.urls import reverse

    from attnd import staff_alerts
    event, user = req.event, req.requested_by
    if staff_alerts.is_ci_email(getattr(user, 'email', '')):
        return 0
    ref = staff_alerts.reference('upgrade', req.pk)
    what = {STANDARD: 'remove the free phone limit (Standard)', STUDIO: 'publish the website (Studio)'}.get(
        req.kind, LABELS.get(req.kind, req.kind))
    return staff_alerts.send(
        'upgrade', ref, f'Upgrade request: {event.name} → {LABELS[req.kind]}',
        [f'{getattr(user, "email", "Someone")} asks to {what} for {price_label(req.kind, event)} on “{event.name}” '
         f'({event.event_code}, id {event.pk}).', f'Their note: {req.message}' if req.message else '(no note)'],
        f'{reverse("platform:home")}?tab=requests&ref={ref}', link_label='Approve or decline in Platform',
        context=[('Request', f'#{req.pk}'), ('Event', f'{event.name} ({event.event_code}, id {event.pk})'),
                 ('Plan', LABELS[req.kind]), ('Price', f'${req.price_usd:,.2f}'),
                 ('Owner', getattr(event.user, 'email', ''))],
        after=['Duet: approve_upgrade_request or decline_upgrade_request with this request id.'])


def approve(req, user):
    """Sets the plan and paid, records the payment at the request's price (as a paid invoice, batch 7 billing)."""
    from platform_admin import billing
    from platform_admin.models import UpgradeRequest
    billing.record_manual(req.event, req.kind, req.price_usd, user, note=f'Approved upgrade request {req.pk}')
    req.status, req.decided_by, req.decided_at = UpgradeRequest.APPROVED, user, timezone.now()
    req.save(update_fields=['status', 'decided_by', 'decided_at'])
    return req


def decline(req, user):
    from platform_admin.models import UpgradeRequest
    req.status, req.decided_by, req.decided_at = UpgradeRequest.DECLINED, user, timezone.now()
    req.save(update_fields=['status', 'decided_by', 'decided_at'])
    return req
