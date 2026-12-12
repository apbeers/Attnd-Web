"""Billing per event (batch 7): invoices, receipts, PDF, CSV, and Stripe Checkout + Customer Portal + webhooks that
stay off until the STRIPE_* keys exist ("Payments aren't set up yet").

- `issue(event, kind, user)` makes an open invoice at today's price (Pay now, or Attnd sending a bill).
- `mark_paid(invoice, method, user)` = the one place a payment lands: a `PaymentRecord`, the plan applied (paid,
  Studio), the invoice paid. Used by the Platform's manual payments, approved upgrade requests and Stripe's webhook.
- `pdf(invoice)` is a small hand-written PDF (no dependency): Attnd's details, the bill, paid or due.
- Stripe (`stripe` SDK, the only third-party addition allowed for this): `stripe_enabled()` needs
  `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`; `checkout_url(invoice)` makes a Checkout Session for the invoice,
  `portal_url(invoice)` the Customer Portal of the customer Checkout created, `handle_webhook(payload, signature)`
  verifies the signature and marks the invoice paid when a Checkout Session completes (idempotent). It takes both
  payload styles of an event destination: a snapshot event (`checkout.session.completed` carrying the session) and a
  thin event notification (`v1.checkout.session.completed` naming it; the session is then retrieved).
  `checkout.session.async_payment_succeeded` (a delayed payment method's money arriving) pays the same way.
  `charge.refunded` / `v1.charge.refunded` records refunds made in Stripe (`sync_charge_refunds`).
- `refund(invoice, user, amount, note, back_to_free)` refunds a paid invoice (Stripe for card payments, recorded
  only for manual ones).
"""

import csv
from decimal import Decimal
import io
import json
import logging
import re

from diagnostics import log

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def delete_refusal(event):
    """Why the event can't be deleted ('' when it can): its paid or open invoices and its payments are kept
    (platform_admin.models.protect_billing). Void invoices don't stop a delete; they go with the event."""
    from django.contrib.postgres.aggregates import ArrayAgg
    from django.db.models import Exists, OuterRef, Q
    from events.models import Event
    from platform_admin.models import Invoice, PaymentRecord
    row = (Event.objects.filter(pk=event.pk)  # one query (the event page shows Delete or why not)
           .annotate(paid_numbers=ArrayAgg('invoices__number', filter=Q(invoices__status=Invoice.PAID),
                                   order_by='invoices__issued_at', default=[]),
                     due_numbers=ArrayAgg('invoices__number', filter=Q(invoices__status=Invoice.OPEN),
                                  order_by='invoices__issued_at', default=[]),
                     has_payment=Exists(PaymentRecord.objects.filter(event=OuterRef('pk'))))
           .values_list('paid_numbers', 'due_numbers', 'has_payment').first())
    paid, due, payment = row or ([], [], False)
    if paid or (not due and payment):
        what = f'a paid invoice ({", ".join(paid)})' if paid else 'a recorded payment'
        return (f'This event can’t be deleted: it has {what}, and invoices and payments are kept. Hide it instead: it '
                'leaves your event lists, and Billing keeps its invoices and receipts.')
    if due:
        return (f'This event can’t be deleted: its invoice {", ".join(due)} can still be paid. Hide it instead, or '
                'ask us to void the invoice first.')
    return ''


def stripe_enabled():
    return bool(getattr(settings, 'STRIPE_SECRET_KEY', '') and getattr(settings, 'STRIPE_WEBHOOK_SECRET', ''))


def _stripe():
    import stripe
    stripe.api_key = settings.STRIPE_SECRET_KEY
    return stripe


def delete_test_customer(customer_id):
    """Delete a Stripe customer, only with a test-mode key (the customer journey's cleanup on dev,
    docs/system/journey.md). True when deleted or already gone; False (logged) otherwise."""
    key = getattr(settings, 'STRIPE_SECRET_KEY', '') or ''
    if not key.startswith(('sk_test_', 'rk_test_')) or not str(customer_id or '').startswith('cus_'):
        return False
    stripe = _stripe()
    try:
        stripe.Customer.delete(customer_id)
    except stripe.InvalidRequestError as exc:
        if getattr(exc, 'code', '') == 'resource_missing':
            return True  # Not logged: already deleted (a cleanup run twice)
        log.warning('server.journey.stripe_cleanup_failed', 'Could not delete a Stripe test customer',
                    error=exc, type=type(exc).__name__)
        return False
    except Exception as exc:
        log.warning('server.journey.stripe_cleanup_failed', 'Could not delete a Stripe test customer',
                    error=exc, type=type(exc).__name__)
        return False
    return True


NUMBER = re.compile(r'ATT-(\d{4})-(\d{4,})')


def _highest_left(year):
    """The highest number of `year` still on an invoice: a floor for the counter (a row restored or added by hand)."""
    from platform_admin.models import Invoice
    numbers = Invoice.objects.filter(number__startswith=f'ATT-{year}-').values_list('number', flat=True)
    return max((int(m.group(2)) for m in map(NUMBER.fullmatch, numbers) if m), default=0)


def next_number(now=None):
    """The next invoice number of the year (ATT-2026-0001…), from `InvoiceCounter`: it only goes up, so a deleted
    invoice's number never comes back. The year's row stays locked until the caller's transaction ends, so two
    invoices at once wait for each other; a rolled-back invoice gives its number back (nobody saw it)."""
    from platform_admin.models import InvoiceCounter
    year = (now or timezone.now()).year
    with transaction.atomic():
        InvoiceCounter.objects.get_or_create(year=year)
        counter = InvoiceCounter.objects.select_for_update().get(year=year)
        counter.last = max(counter.last, _highest_left(year)) + 1
        counter.save(update_fields=['last'])
    return f'ATT-{year}-{counter.last:04d}'


def _create(**fields):
    from platform_admin.models import Invoice
    for _ in range(5):  # the counter is locked, so a clash only comes from a number added by hand: take the next one
        try:
            with transaction.atomic():
                return Invoice.objects.create(number=next_number(), **fields)
        except IntegrityError:  # Not logged: a number added by hand meanwhile; the next try takes the one after it
            continue
    raise RuntimeError('Could not number the invoice')


def description(kind, event):
    from platform_admin import plans
    return f'Attnd {plans.LABELS[kind]} for “{event.name}” ({event.event_code})'


def issue(event, kind, user=None, amount=None, note=''):
    """An open invoice for one plan at the event's current price (its own, else the platform's; or `amount`)."""
    from platform_admin import plans
    return _create(event=event, plan=kind, description=description(kind, event)[:200],
                   amount_usd=amount if amount is not None else plans.prices(event)[kind],
                   billed_to=(event.user.email if event.user_id and event.user else '')[:254], created_by=user,
                   note=(note or '')[:200])


def open_invoice(event, kind):
    from platform_admin.models import Invoice
    return Invoice.objects.filter(event=event, plan=kind, status=Invoice.OPEN).first()


def void_open_at_other_price(event, kind, amount):
    """The event's open invoices for `kind` at another amount become void (its price changed: the next Pay now or
    invoice is issued at the new price). Returns their numbers. A Checkout already started for one still records its
    payment if it completes (mark_paid)."""
    from platform_admin.models import Invoice
    stale = list(Invoice.objects.filter(event=event, plan=kind, status=Invoice.OPEN).exclude(amount_usd=amount))
    for invoice in stale:
        invoice.status = Invoice.VOID
        invoice.note = (f'Void: the price changed to ${amount:,.2f}. ' + invoice.note)[:200]
        invoice.save(update_fields=['status', 'note'])
    return [i.number for i in stale]


def mark_paid(invoice, method, user=None, note=''):
    """Record the payment, apply the plan, close the invoice. Safe to call twice (a webhook retried)."""
    return _pay(invoice, method, user, note)[0]


def _pay(invoice, method, user, note):
    """mark_paid, and whether this call was the one that paid it (the row is locked, so of two at once, one is)."""
    from events.models import Event
    from platform_admin.models import Invoice, PaymentRecord
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if invoice.status == Invoice.PAID:
            return invoice, False
        payment = PaymentRecord.objects.create(event=invoice.event, plan=invoice.plan, amount_usd=invoice.amount_usd,
                                               recorded_by=user, note=(note or f'Invoice {invoice.number}')[:200])
        invoice.status, invoice.method, invoice.paid_at, invoice.payment = Invoice.PAID, method, timezone.now(), payment
        invoice.save(update_fields=['status', 'method', 'paid_at', 'payment'])
        event = invoice.event
        event.paid = True
        if invoice.plan == 'studio':
            event.plan = Event.PLAN_STUDIO
        event.save(update_fields=['paid', 'plan'])
    from platform_admin import journeys
    journeys.user_step(event.user_id, 'paid', invoice.plan, once=False)  # the owner's journey (Platform → Journeys)
    return invoice, True


def paid_plan(event):
    """The highest plan the event's paid invoices still cover ('free' when none, or all refunded in full), and that
    invoice: the Platform's overrides can't set a lower plan (it would show Free next to a paid invoice and offer Pay
    now again); a refund with Back to Free can."""
    from platform_admin import plans
    from platform_admin.models import Invoice
    best = (plans.FREE, None)
    for invoice in Invoice.objects.filter(event=event, status=Invoice.PAID).order_by('paid_at', 'pk'):
        if invoice.refundable_usd > 0 and plans.RANK.get(invoice.plan, 0) > plans.RANK[best[0]]:
            best = (invoice.plan, invoice)
    return best


def record_manual(event, kind, amount, user, note=''):
    """The Platform's "Record a payment": the same invoice row as Stripe, already paid."""
    invoice = open_invoice(event, kind) or issue(event, kind, user, amount=amount, note=note)
    if invoice.amount_usd != amount:
        invoice.amount_usd = amount
        invoice.save(update_fields=['amount_usd'])
    return mark_paid(invoice, invoice.MANUAL, user, note=note)


# ---------------------------------------------------------------------------
# Refunds
# ---------------------------------------------------------------------------

class RefundRefused(ValueError):
    """A refund that can't be made (not paid, too much, Stripe said no): the message is shown as it is."""


def refundable_invoice(event, number=''):
    """The invoice to refund: `number` (the event's own), else its latest paid invoice with money left to refund."""
    from platform_admin.models import Invoice
    invoices = Invoice.objects.filter(event=event)
    if number:
        return invoices.filter(number=number).first()
    return next((i for i in invoices.filter(status=Invoice.PAID).order_by('-paid_at', '-pk') if i.refundable_usd > 0),
                None)


def refund(invoice, user=None, amount=None, note='', back_to_free=False):
    """Refund a paid invoice: `amount` USD, or (None) everything still refundable. A card payment is refunded through
    Stripe (a Refund on its PaymentIntent, with an idempotency key); a payment recorded by hand is only recorded
    (Attnd pays it back outside). "Everything" for a card payment is what Stripe charged: the price plus the sales
    tax Managed Payments added (`Invoice.charged_usd`), as Stripe refunds tax with the payment. `back_to_free` (only
    with a full refund) puts the event back on Free. The invoice stays Paid; its refund fields say how much went back.
    Returns (invoice, the amount refunded, whether the event went back to Free). Raises RefundRefused."""
    from credit import history
    from events.models import Event
    from platform_admin.models import Invoice
    with transaction.atomic():  # the row stays locked through the Stripe call: two refunds at once can't both pass
        invoice = Invoice.objects.select_for_update().select_related('event').get(pk=invoice.pk)
        if invoice.status != Invoice.PAID:
            raise RefundRefused(f'{invoice.number} isn’t paid ({invoice.get_status_display()}): only a paid invoice '
                                'can be refunded.')
        left = invoice.refundable_usd
        if left <= 0:
            raise RefundRefused(f'{invoice.number} is already refunded in full.')
        if amount is None:
            amount = left
        amount = Decimal(amount).quantize(Decimal('0.01'))
        if amount <= 0:
            raise RefundRefused('Refund more than $0.')
        if amount > left:
            raise RefundRefused(f'{invoice.number} has ${left:,.2f} left to refund (charged '
                                f'${invoice.charged_usd:,.2f}, refunded ${invoice.refunded_usd:,.2f}): refund at most '
                                'that.')
        full = amount == left
        if back_to_free and not full:
            raise RefundRefused('Back to Free goes with a full refund only: refund everything, or leave the plan.')
        stripe_refund, via = '', 'manual'
        if invoice.method == Invoice.STRIPE:
            amount, stripe_refund = _stripe_refund(invoice, amount, full, note)
            via = 'stripe'
        _record_refund(invoice, amount, user, stripe_refund, note or '', via=via)
        freed = False
        event = invoice.event
        if back_to_free and (event.paid or event.plan != Event.PLAN_STANDARD):
            before = history.snapshot(event, ['paid', 'plan'])
            event.paid, event.plan = False, Event.PLAN_STANDARD
            event.save(update_fields=['paid', 'plan'])
            if user is not None:
                history.log(user, event, before, history.snapshot(event, ['paid', 'plan']))
            freed = True
    log.info('server.billing.refunded', f'Invoice {invoice.number} refunded', event_id=invoice.event_id,
             invoice=invoice.number, amount_usd=str(amount), status=invoice.refund_status, via=via,
             back_to_free=freed)
    return invoice, amount, freed


def _stripe_refund(invoice, amount, full, note):
    """The Stripe side of a refund: (the amount refunded in USD, the refund id). A full refund leaves the amount to
    Stripe (whatever is left on the charge, tax included, in the charge's own currency); a partial one is in cents
    and needs a USD charge. The idempotency key names the invoice, what was refunded before and this amount, so a
    retried request (a double click, a timeout) is the same refund, and a later partial refund is a new one."""
    if not invoice.stripe_payment_intent:
        raise RefundRefused(f'{invoice.number} has no Stripe payment recorded: refund it in the Stripe dashboard.')
    if not stripe_enabled():
        raise RefundRefused('Stripe isn’t set up on this server.')
    stripe = _stripe()
    cents = int(round(amount * 100))
    params = {'payment_intent': invoice.stripe_payment_intent, 'reason': 'requested_by_customer',
              'metadata': {'invoice': invoice.number, 'event_id': str(invoice.event_id), 'server': _server(),
                           'note': (note or '')[:200]}}
    try:
        if not full:
            with log.span('stripe', 'payment_intent.retrieve', ref=invoice.stripe_payment_intent):
                intent = stripe.PaymentIntent.retrieve(invoice.stripe_payment_intent)
            intent = intent.to_dict() if hasattr(intent, 'to_dict') else intent
            currency = intent.get('currency') or ''
            if currency.lower() != 'usd':
                raise RefundRefused(f'{invoice.number} was charged in {currency.upper() or "another currency"}: '
                                    'refund it in full, or partly from the Stripe dashboard.')
            params['amount'] = cents
        key = (f'attnd-refund-{_server()}-{invoice.number}-{invoice.pk}-'
               f'{int(round(invoice.refunded_usd * 100))}-{"full" if full else cents}')
        with log.span('stripe', 'refund.create', ref=invoice.number) as span:
            made = stripe.Refund.create(idempotency_key=key, **params)
            made = made.to_dict() if hasattr(made, 'to_dict') else made
            span['ref'] = made.get('id', '')
    except RefundRefused:
        raise
    except stripe.StripeError as exc:
        log.caught(exc, 'ext', where='refund_invoice', level='warning', detail=getattr(exc, 'code', '') or 'stripe')
        message = getattr(exc, 'user_message', None) or str(getattr(exc, '_message', '') or exc)
        raise RefundRefused(f'Stripe refused the refund: {message}') from exc
    if made.get('status') in ('failed', 'canceled'):
        raise RefundRefused(f'Stripe’s refund {made.get("id", "")} {made.get("status")}: nothing was refunded.')
    if (made.get('currency') or '').lower() == 'usd' and made.get('amount') is not None:
        amount = _cents(made['amount'])
    return amount, made.get('id') or ''


def _record_refund(invoice, amount, user, stripe_refund, note, via):
    """Add one refund to a locked invoice (once per Stripe refund id) and save its refund fields."""
    if stripe_refund and any(r.get('stripe_refund') == stripe_refund for r in invoice.refunds):
        return False
    now = timezone.now()
    invoice.refunds = [*invoice.refunds, {
        'amount_usd': f'{amount:.2f}', 'at': now.isoformat(), 'by': getattr(user, 'email', '') or '',
        'stripe_refund': stripe_refund, 'note': (note or '')[:200], 'via': via}]
    invoice.refunded_usd += amount
    invoice.refund_status = invoice.REFUNDED if invoice.refunded_usd >= invoice.charged_usd else invoice.PARTLY_REFUNDED
    invoice.refunded_at, invoice.refunded_by = now, user
    invoice.stripe_refund = stripe_refund or invoice.stripe_refund
    invoice.save(update_fields=['refunds', 'refunded_usd', 'refund_status', 'refunded_at', 'refunded_by',
                                'stripe_refund'])
    _refund_alert(invoice, amount, user, stripe_refund, note, via)
    return True


def sync_charge_refunds(charge_id):
    """A charge refunded in Stripe (its dashboard, or Stripe's own support): the refunds Attnd hasn't recorded yet are
    added to the invoice paid by that charge (the webhook's `charge.refunded` / `v1.charge.refunded`). A refund made
    here is already recorded by its id, so it's skipped. Needs Charges: Read only."""
    from django.db.models import Q
    from platform_admin.models import Invoice
    stripe = _stripe()
    with log.span('stripe', 'charge.retrieve', ref=charge_id):
        charge = stripe.Charge.retrieve(charge_id, expand=['refunds'])
    charge = charge.to_dict() if hasattr(charge, 'to_dict') else charge
    pi = charge.get('payment_intent')
    pi = (pi.get('id') if isinstance(pi, dict) else pi) or ''
    match = Q(stripe_charge=charge_id) | (Q(stripe_payment_intent=pi) if pi else Q(pk__in=[]))
    invoice = Invoice.objects.filter(match, method=Invoice.STRIPE).first()
    if invoice is None:
        logger.info('Stripe refund on charge %s for no invoice of this server', charge_id)
        return True
    found = [r for r in ((charge.get('refunds') or {}).get('data') or [])
             if r.get('status') in ('succeeded', 'pending', 'requires_action')]
    added = []
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        for r in sorted(found, key=lambda r: r.get('created') or 0):
            if (r.get('currency') or '').lower() == 'usd' or not charge.get('amount'):
                usd = _cents(r.get('amount') or 0)
            else:  # charged in another currency (Adaptive Pricing): the same share of what was charged in USD
                usd = (invoice.charged_usd * Decimal(r.get('amount') or 0) / Decimal(charge['amount'])).quantize(Decimal('0.01'))
            if _record_refund(invoice, usd, None, r.get('id') or '', 'Refunded in Stripe', via='stripe_dashboard'):
                added.append(usd)
    for usd in added:
        log.info('server.billing.refunded', f'Invoice {invoice.number} refunded in Stripe', event_id=invoice.event_id,
                 invoice=invoice.number, amount_usd=str(usd), status=invoice.refund_status, via='stripe_dashboard',
                 back_to_free=False)
    return True


# ---------------------------------------------------------------------------
# Stripe (off until the keys exist)
# ---------------------------------------------------------------------------

def _server():
    """This server's host (dev.attnd.app / attnd.app): sessions carry it, since dev and production may share a Stripe
    account and both number invoices ATT-2026-0001…."""
    from urllib.parse import urlparse
    return urlparse(settings.SITE_URL).netloc


def reconcile(event):
    """Back from Checkout (?paid=1): ask Stripe about the event's open invoices, so a late or failed webhook never
    leaves a paid invoice on Due. Errors are logged, never shown."""
    from platform_admin.models import Invoice
    if not stripe_enabled():
        return
    stripe = _stripe()
    for invoice in Invoice.objects.filter(event=event, status=Invoice.OPEN).exclude(stripe_session=''):
        try:
            # Every checkout made for this invoice (a newer Pay now replaces stripe_session), newest first.
            with log.span('stripe', 'checkout.session.list'):
                found = stripe.checkout.Session.list(limit=20, status='complete')
            found = found.to_dict() if hasattr(found, 'to_dict') else found
            sessions = [s for s in found.get('data', [])
                        if (s.get('metadata') or {}).get('invoice') == invoice.number
                        and ((s.get('metadata') or {}).get('server') == _server() or s.get('id') == invoice.stripe_session)]
            if not sessions:
                sessions = [retrieve_session(invoice.stripe_session)]
            for session in sessions:
                complete_session(session)
                invoice.refresh_from_db()
                if invoice.status == Invoice.PAID:
                    break
        except Exception:
            logger.exception('Stripe reconcile failed for %s', invoice.number)


def retrieve_session(session_id):
    """One Checkout Session from Stripe, as plain data (the return path and a thin webhook both read it this way;
    _record_stripe_details fetches the PaymentIntent's charge itself)."""
    stripe = _stripe()
    with log.span('stripe', 'checkout.session.retrieve', ref=session_id):
        one = stripe.checkout.Session.retrieve(session_id)
    return one.to_dict() if hasattr(one, 'to_dict') else one


def checkout_url(invoice, success_url, cancel_url):
    stripe = _stripe()
    with log.span('stripe', 'checkout.session.create') as span:
        session = _create_session(stripe, invoice, success_url, cancel_url)
        span['ref'] = str(getattr(session, 'id', '') or '')
    invoice.stripe_session = session.id
    invoice.save(update_fields=['stripe_session'])
    from platform_admin import journeys
    journeys.user_step(invoice.event.user_id, 'checkout', invoice.plan)
    return session.url


def _create_session(stripe, invoice, success_url, cancel_url):
    return stripe.checkout.Session.create(
        mode='payment', client_reference_id=invoice.number, customer_creation='always',
        customer_email=invoice.billed_to or None, success_url=success_url, cancel_url=cancel_url,
        metadata={'invoice': invoice.number, 'event_id': str(invoice.event_id), 'server': _server()},
        # Stripe Managed Payments (merchant of record: Stripe works out, collects and files the sales tax), asked for
        # on every session; it needs a product tax code on each line item: Attnd is business-use SaaS.
        managed_payments={'enabled': True},
        line_items=[{'quantity': 1, 'price_data': {
            'currency': 'usd', 'unit_amount': int(round(invoice.amount_usd * 100)),
            'product_data': {'name': invoice.description[:250], 'tax_code': settings.STRIPE_TAX_CODE}}}])


def portal_url(invoice, return_url):
    if not invoice.stripe_customer:
        return ''
    stripe = _stripe()
    with log.span('stripe', 'billing_portal.session.create'):
        return stripe.billing_portal.Session.create(customer=invoice.stripe_customer, return_url=return_url).url


class WebhookRejected(ValueError):
    """A webhook answered 400: `BadSignature` or `MalformedPayload`. `detail` is safe to log (never the secret or
    the payload)."""

    def __init__(self, message, detail=''):
        super().__init__(message)
        self.detail = detail


class BadSignature(WebhookRejected):
    pass


class MalformedPayload(WebhookRejected):
    pass


def _signature_detail(exc):
    """Why Stripe's check failed, in a word (its message can name the secret's length and last characters)."""
    text = str(exc).lower()
    for needle, detail in (('no stripe-signature header', 'no_header'), ('unable to extract timestamp', 'bad_header'),
                           ('outside the tolerance', 'too_old'), ('signing secret you provided', 'wrong_secret'),
                           ('request body you passed', 'body_changed')):
        if needle in text:
            return detail
    return 'no_match'


def is_thin(body):
    """A thin event notification (an event destination with payload "thin"): `v2.core.event`, a related object and
    no data; a snapshot event is `object: event` with `data.object`."""
    return body.get('object') == 'v2.core.event' or ('related_object' in body and 'data' not in body)


def handle_webhook(payload, signature):
    """True when handled (or ignored). Raises BadSignature or MalformedPayload (answered 400); anything else is
    unexpected and propagates (the view logs it and answers 500, so Stripe retries)."""
    import stripe
    secret = settings.STRIPE_WEBHOOK_SECRET
    if not (signature or '').strip():
        # Stripe always signs its deliveries: no header at all is a probe or a scanner, never Stripe failing.
        raise BadSignature('no signature header', 'no_header')
    try:
        stripe.WebhookSignature.verify_header(payload, signature, secret)
    except stripe.SignatureVerificationError as exc:
        raise BadSignature('bad signature', _signature_detail(exc)) from exc
    except UnicodeDecodeError as exc:
        raise MalformedPayload('malformed payload', 'not_utf8') from exc
    # Signed by Stripe from here on: which of the two styles it is decides how it's read.
    try:
        body = json.loads(payload)
    except ValueError as exc:
        raise MalformedPayload('malformed payload', 'not_json') from exc
    if not isinstance(body, dict):
        raise MalformedPayload('malformed payload', 'not_an_object')
    if is_thin(body):
        return _handle_thin(payload, signature, secret)
    if body.get('type') == 'charge.refunded':
        charge = (body.get('data') or {}).get('object')
        if not isinstance(charge, dict) or not str(charge.get('id') or '').startswith('ch_'):
            raise MalformedPayload('malformed payload', 'snapshot_without_object')
        return sync_charge_refunds(charge['id'])
    if body.get('type') in FAILED_TYPES or body.get('type') == 'charge.dispute.created':
        obj = (body.get('data') or {}).get('object')
        if not isinstance(obj, dict) or not obj.get('id'):
            raise MalformedPayload('malformed payload', 'snapshot_without_object')
        if body['type'] == 'charge.dispute.created':
            return dispute_opened(obj)
        return payment_failed(body['type'], obj)
    if body.get('type') not in COMPLETED_TYPES:
        return True
    session = (body.get('data') or {}).get('object')
    if not isinstance(session, dict):
        raise MalformedPayload('malformed payload', 'snapshot_without_object')
    return complete_session(session)


def _handle_thin(payload, signature, secret):
    """A thin event notification names the session; Stripe is asked for it, as on the way back from Checkout."""
    import stripe
    client = stripe.StripeClient(settings.STRIPE_SECRET_KEY)
    try:
        notification = client.parse_event_notification(payload, signature, secret)
    except stripe.SignatureVerificationError as exc:
        raise BadSignature('bad signature', _signature_detail(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise MalformedPayload('malformed payload', 'thin_unreadable') from exc
    related = getattr(notification, 'related_object', None)
    if notification.type == 'v1.charge.refunded':  # refunded in Stripe: the invoice shows it too
        charge_id = getattr(related, 'id', '') or ''
        if not charge_id.startswith('ch_'):
            raise MalformedPayload('malformed payload', 'thin_without_charge')
        return sync_charge_refunds(charge_id)
    if notification.type == 'v1.charge.dispute.created':  # a chargeback: the dispute is retrieved
        return dispute_opened(_retrieve('Dispute', getattr(related, 'id', '') or ''))
    if notification.type.removeprefix('v1.') in FAILED_TYPES:
        kind = notification.type.removeprefix('v1.')
        object_id = getattr(related, 'id', '') or ''
        found = (retrieve_session(object_id) if object_id.startswith('cs_')
                 else _retrieve('PaymentIntent', object_id) if object_id.startswith('pi_') else None)
        if found is None:
            raise MalformedPayload('malformed payload', 'thin_without_object')
        return payment_failed(kind, found)
    if notification.type.removeprefix('v1.') not in COMPLETED_TYPES:
        return True
    session_id = getattr(related, 'id', '') or ''
    if not session_id.startswith('cs_'):
        raise MalformedPayload('malformed payload', 'thin_without_session')
    return complete_session(retrieve_session(session_id))


# Stripe events that say a Checkout Session's money arrived: at once (`completed` with payment_status paid), or later
# for a delayed method (`completed` with unpaid, then `async_payment_succeeded`). Both pay through complete_session,
# which pays once under the invoice's row lock, so a retry or both arriving changes nothing.
COMPLETED_TYPES = ('checkout.session.completed', 'checkout.session.async_payment_succeeded')


def invoice_of(session):
    """The invoice a Checkout Session pays, when this server started it (else None: another server's, or an earlier
    invoice with the same number)."""
    from platform_admin.models import Invoice
    number = (session.get('metadata') or {}).get('invoice') or session.get('client_reference_id')
    meta = session.get('metadata') or {}
    invoice = Invoice.objects.select_related('event', 'event__user').filter(number=number).first() if number else None
    if invoice is not None and invoice.stripe_session != session.get('id') and (
            meta.get('server') != _server() or str(meta.get('event_id') or invoice.event_id) != str(invoice.event_id)):
        return None
    return invoice


def complete_session(session):
    """A finished Checkout Session (the webhook, or Billing checking Stripe on the way back): mark its invoice paid."""
    from platform_admin.models import Invoice
    number = (session.get('metadata') or {}).get('invoice') or session.get('client_reference_id')
    # The session id must be the one this server made: dev and production may share a Stripe account (the sandbox)
    # and both number invoices ATT-2026-0001…, so the number alone could pay the other server's invoice.
    # Before InvoiceCounter (Dec 8, 2026) a number came back on this server once its invoice was deleted (the customer
    # journey's cleanup on dev), and sessions for those older invoices still exist: a session that isn't the
    # invoice's own must name the invoice's event too, so an older, paid session never pays a new invoice.
    invoice = invoice_of(session)
    if invoice is None:
        logger.info('Stripe checkout %s for an invoice this server did not start (%s)', session.get('id'), number)
        return True
    if session.get('payment_status') not in ('paid', 'no_payment_required'):
        return True
    _record_stripe_details(invoice, session)
    # The webhook (both payload styles, and its retries) and the return path can all complete one session: only the
    # call that pays the invoice (under the row lock) sends the confirmation.
    invoice, paid_now = _pay(invoice, Invoice.STRIPE, None, f'Stripe {session.get("id", "")}'[:200])
    if paid_now:
        try:
            send_payment_confirmation(invoice)
        except Exception:
            logger.exception('Payment confirmation email failed for %s', invoice.number)
        _payment_alert(invoice)
    return True


# ---------------------------------------------------------------------------
# Staff alerts (attnd/staff_alerts.py): payments, failures, refunds and disputes
# ---------------------------------------------------------------------------

# Stripe events that say a payment didn't happen (snapshot types; thin ones are the same with `v1.`). The event
# destination lists the ones it should send (SETUP.md); any other type is answered 200 and ignored.
FAILED_TYPES = ('checkout.session.expired', 'checkout.session.async_payment_failed', 'payment_intent.payment_failed')


def _retrieve(kind, object_id):
    """One Stripe object as plain data (Dispute, PaymentIntent), or {'id': …} when Stripe won't say (a key without
    that read): the alert still goes, with the id."""
    try:
        with log.span('stripe', f'{kind.lower()}.retrieve', ref=object_id):
            found = getattr(_stripe(), kind).retrieve(object_id)
        return found.to_dict() if hasattr(found, 'to_dict') else dict(found)
    except Exception as exc:
        log.caught(exc, 'ext', where=f'stripe_{kind.lower()}', level='warning', detail='retrieve')
        return {'id': object_id}


def _invoice_link(invoice, ref):
    from django.urls import reverse
    from urllib.parse import quote
    return f"{reverse('platform:event', args=[invoice.event_id])}?ref={quote(ref)}#invoices"


def _owner_email(invoice):
    return getattr(invoice.event.user, 'email', '') or invoice.billed_to


def _is_test(invoice):
    from attnd import staff_alerts
    return staff_alerts.is_test_email(_owner_email(invoice)) and staff_alerts.is_test_email(invoice.billed_to)


def _payment_alert(invoice):
    """Kind `payment`: a Stripe payment landed (once: only the call that paid the invoice sends it)."""
    from attnd import staff_alerts
    if _is_test(invoice):
        return
    event = invoice.event
    ref = staff_alerts.reference('payment', invoice.pk)
    staff_alerts.send_on_commit(
        'payment', ref, f'Payment received: ${(invoice.total_paid_usd or invoice.amount_usd):,.2f} for {event.name}',
        [f'{_owner_email(invoice) or "The organizer"} paid {invoice.number} ({invoice.get_plan_display()}) for '
         f'“{event.name}” by Stripe{f" ({invoice.paid_method})" if invoice.paid_method else ""}. The plan is on.'],
        _invoice_link(invoice, ref), link_label='Open the event in Platform',
        context=[('Invoice', invoice.number), ('Event', f'{event.name} ({event.event_code}, id {event.pk})'),
                 ('Plan', invoice.get_plan_display()), ('Price', f'${invoice.amount_usd:,.2f}'),
                 ('Sales tax', f'${invoice.tax_usd:,.2f}' if invoice.tax_usd is not None else ''),
                 ('Charged', f'${invoice.total_paid_usd:,.2f}' if invoice.total_paid_usd is not None else ''),
                 ('Payment ID', invoice.stripe_payment_intent), ('Charge', invoice.stripe_charge)])


def payment_failed(kind, obj):
    """Kind `payment_failed`: a Checkout Session expired or its delayed payment failed, or a payment attempt was
    declined (a PaymentIntent: its session is looked up). Only for this server's open invoices; once per Stripe object
    and event type. Always True (answered 200)."""
    from attnd import staff_alerts
    from platform_admin.models import Invoice
    session = obj
    if str(obj.get('id', '')).startswith('pi_'):
        try:
            with log.span('stripe', 'checkout.session.list', ref=obj['id']):
                found = _stripe().checkout.Session.list(payment_intent=obj['id'], limit=1)
            data = found.to_dict() if hasattr(found, 'to_dict') else found
            session = ((data or {}).get('data') or [None])[0] or {}
        except Exception as exc:
            log.caught(exc, 'ext', where='stripe_payment_failed', level='warning', detail='session_lookup')
            session = {}
    invoice = invoice_of(session) if session else None
    if invoice is None or invoice.status != Invoice.OPEN or _is_test(invoice):
        return True
    event = invoice.event
    error = (obj.get('last_payment_error') or {}) if isinstance(obj.get('last_payment_error'), dict) else {}
    what = {'checkout.session.expired': 'Checkout expired before they paid',
            'checkout.session.async_payment_failed': 'their delayed payment failed',
            'payment_intent.payment_failed': 'a payment attempt was declined'}.get(kind, kind)
    ref = staff_alerts.reference('payment_failed', invoice.pk)
    staff_alerts.send_on_commit(
        'payment_failed', ref, f'Payment failed: {event.name} ({invoice.number})',
        [f'{_owner_email(invoice) or "The organizer"} started paying {invoice.number} (${invoice.amount_usd:,.2f}, '
         f'{invoice.get_plan_display()}) for “{event.name}”, but {what}. The invoice is still open.',
         *([f'Stripe said: {error.get("message") or error.get("code")}'] if error else [])],
        _invoice_link(invoice, ref), link_label='Open the event in Platform',
        context=[('Invoice', invoice.number), ('Event', f'{event.name} ({event.event_code}, id {event.pk})'),
                 ('Stripe event', kind), ('Stripe object', obj.get('id', '')), ('Checkout session', session.get('id', '')),
                 ('Decline code', error.get('decline_code') or error.get('code') or '')],
        after=['They can pay again from Billing (Pay now); Duet: send_invoice sends them the invoice.'],
        key=f'payment_failed:{obj.get("id", "")}:{kind}')
    return True


def _refund_alert(invoice, amount, user, stripe_refund, note, via):
    """Kind `refund`: once per refund (its Stripe id, else the invoice's refund count), from Attnd or Stripe."""
    from attnd import staff_alerts
    if _is_test(invoice):
        return
    event = invoice.event
    ref = staff_alerts.reference('refund', invoice.pk, len(invoice.refunds))
    where = {'manual': 'recorded in Attnd (paid back outside Stripe)', 'stripe': 'refunded through Stripe from Attnd',
             'stripe_dashboard': 'refunded in the Stripe dashboard (or by Stripe)'}.get(via, via)
    staff_alerts.send_on_commit(
        'refund', ref, f'Refund: ${amount:,.2f} on {invoice.number} ({event.name})',
        [f'${amount:,.2f} of {invoice.number} for “{event.name}” was {where}'
         + (f' by {user.email}' if getattr(user, 'email', '') else '') + '.',
         f'The invoice is now {invoice.get_refund_status_display().lower()}: ${invoice.refunded_usd:,.2f} of '
         f'${invoice.charged_usd:,.2f} back.'],
        _invoice_link(invoice, ref), link_label='Open the event in Platform',
        context=[('Invoice', invoice.number), ('Event', f'{event.name} ({event.event_code}, id {event.pk})'),
                 ('Owner', _owner_email(invoice)), ('Stripe refund', stripe_refund), ('Note', note)],
        key=f'refund:{stripe_refund}' if stripe_refund else ref)


def dispute_opened(dispute):
    """Kind `dispute`: a chargeback opened on a charge (the invoice it paid, when this server has it). Always True."""
    from django.db.models import Q
    from django.urls import reverse

    from attnd import staff_alerts
    from platform_admin.models import Invoice
    charge = dispute.get('charge') or ''
    charge = charge.get('id', '') if isinstance(charge, dict) else charge
    pi = dispute.get('payment_intent') or ''
    pi = pi.get('id', '') if isinstance(pi, dict) else pi
    match = Q(pk__in=[])
    if charge:
        match |= Q(stripe_charge=charge)
    if pi:
        match |= Q(stripe_payment_intent=pi)
    invoice = Invoice.objects.select_related('event', 'event__user').filter(match).first()
    amount = _cents(dispute.get('amount'))
    reason = str(dispute.get('reason') or '').replace('_', ' ')
    ref = staff_alerts.reference('dispute', invoice.pk if invoice else 0)
    event = invoice.event if invoice else None
    staff_alerts.send_on_commit(
        'dispute', ref, f'Dispute opened: {f"${amount:,.2f} " if amount is not None else ""}'
                        f'{f"on {invoice.number} ({event.name})" if invoice else "on a Stripe charge"}',
        [f'A chargeback was opened{f" on {invoice.number} for “{event.name}”" if invoice else ""}'
         f'{f" (reason: {reason})" if reason else ""}.',
         'Answer it in the Stripe dashboard (Payments → Disputes) before its due date, with the invoice, the receipt '
         'and what the event used.'],
        _invoice_link(invoice, ref) if invoice else f'{reverse("platform:staff_alerts")}?ref={ref}',
        link_label='Open the event in Platform' if invoice else 'Open it in Platform',
        context=[('Dispute', dispute.get('id', '')), ('Charge', charge), ('Payment ID', pi),
                 ('Invoice', invoice.number if invoice else 'none on this server'),
                 ('Event', f'{event.name} ({event.event_code}, id {event.pk})' if event else ''),
                 ('Owner', _owner_email(invoice) if invoice else ''), ('Status', dispute.get('status', '')),
                 ('Due by', _due(dispute))],
        key=f'dispute:{dispute.get("id", "")}')
    return True


def _due(dispute):
    due = (dispute.get('evidence_details') or {}).get('due_by') if isinstance(dispute.get('evidence_details'), dict) else None
    if not due:
        return ''
    from datetime import datetime, timezone as dt_timezone
    return datetime.fromtimestamp(int(due), dt_timezone.utc).strftime('%b %-d, %Y %H:%M UTC')


def _cents(value):
    return (Decimal(value) / 100).quantize(Decimal('0.01')) if value is not None else None


def _record_stripe_details(invoice, session):
    """The amounts and references of the payment, from the session and (best effort) its PaymentIntent's charge."""
    invoice.stripe_session = session.get('id') or invoice.stripe_session
    invoice.stripe_customer = invoice.stripe_customer or session.get('customer') or ''
    invoice.total_paid_usd = _cents(session.get('amount_total'))
    invoice.tax_usd = _cents((session.get('total_details') or {}).get('amount_tax'))
    pi = session.get('payment_intent')
    invoice.stripe_payment_intent = (pi.get('id') if isinstance(pi, dict) else pi) or ''
    if invoice.stripe_payment_intent:
        try:
            intent = _stripe().PaymentIntent.retrieve(invoice.stripe_payment_intent, expand=['latest_charge'])
            intent = intent.to_dict() if hasattr(intent, 'to_dict') else intent
            charge = intent.get('latest_charge') or {}
            if isinstance(charge, dict):
                invoice.stripe_charge = charge.get('id') or ''
                details = charge.get('payment_method_details') or {}
                kind = details.get('type') or ''
                card = details.get('card') or {}
                if kind == 'card' and card:
                    wallet = (card.get('wallet') or {}).get('type')
                    label = f'{(card.get("brand") or "card").title()} •••• {card.get("last4", "")}'
                    invoice.paid_method = f'{label} ({wallet.replace("_", " ").title()})' if wallet else label
                else:
                    invoice.paid_method = {'cashapp': 'Cash App Pay', 'link': 'Link'}.get(kind, kind.replace('_', ' ').title())
        except Exception:
            logger.exception('Stripe charge details unavailable for %s', invoice.number)
    invoice.save(update_fields=['stripe_session', 'stripe_customer', 'total_paid_usd', 'tax_usd',
                                'stripe_payment_intent', 'stripe_charge', 'paid_method'])


def send_payment_confirmation(invoice):
    """After a Stripe payment: the owner (and whoever it was billed to) gets the receipt with every reference."""
    from console import mail
    event = invoice.event
    to = {e.lower(): e for e in (getattr(event.user, 'email', ''), invoice.billed_to) if e}
    if not to:
        return
    paid = timezone.localtime(invoice.paid_at).strftime('%B %-d, %Y at %-I:%M %p %Z') if invoice.paid_at else ''
    details = [('Invoice', invoice.number), ('Event', f'{event.name} ({event.event_code})'),
               ('Plan', invoice.get_plan_display()), ('Subtotal', f'${invoice.amount_usd:,.2f} USD')]
    if invoice.tax_usd is not None:
        details.append(('Sales tax', f'${invoice.tax_usd:,.2f} USD'))
    details += [('Total charged', f'${(invoice.total_paid_usd or invoice.amount_usd):,.2f} USD'), ('Paid', paid)]
    if invoice.paid_method:
        details.append(('Payment method', invoice.paid_method))
    for label, value in (('Payment ID', invoice.stripe_payment_intent), ('Charge ID', invoice.stripe_charge),
                         ('Checkout session', invoice.stripe_session)):
        if value:
            details.append((label, value))
    mail.send('receipt', list(to.values()), f'Payment received · {invoice.number} · {event.name}',
              heading=f'Payment received, thank you',
              paragraphs=[f'{settings.LEGAL_NAME} received your payment for {invoice.description}.'],
              details=details,
              after=['The receipt PDF is attached. Keep the payment ID for your records; quote it if you contact us.'],
              attachments=[(f'{invoice.number}.pdf', pdf(invoice), 'application/pdf')])


# ---------------------------------------------------------------------------
# PDF, receipt, CSV
# ---------------------------------------------------------------------------

def _pdf_text(value):
    text = str(value).replace('“', '"').replace('”', '"').replace('’', "'").replace('·', '-').replace('–', '-')
    text = text.encode('latin-1', 'replace').decode('latin-1')
    return text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def pdf(invoice):
    """A one-page A4 PDF (Helvetica, text only)."""
    paid = invoice.status == invoice.PAID
    when = timezone.localtime(invoice.issued_at).strftime('%B %-d, %Y')
    lines = [
        # The seller is the LLC (settings.LEGAL_NAME), never a person.
        (20, settings.LEGAL_NAME, True), (11, settings.LEGAL_ADDRESS, False),
        (11, f'Attnd · attnd.app · {settings.LEGAL_EMAIL}', False), (11, '', False),
        (16, ('Receipt' if paid else 'Invoice') + f' {invoice.number}', True),
        (11, f'Issued {when}', False),
        (11, f'Billed to: {invoice.billed_to or "the event owner"}', False), (11, '', False),
        (12, invoice.description, False),
        (12, f'Amount: ${invoice.amount_usd:,.2f} USD', True),
        *([(11, f'Sales tax: ${invoice.tax_usd:,.2f} USD', False)] if invoice.tax_usd is not None else []),
        *([(12, f'Total charged: ${invoice.total_paid_usd:,.2f} USD', True)] if invoice.total_paid_usd is not None else []),
        *([(10, f'Payment method: {invoice.paid_method}', False)] if invoice.paid_method else []),
        *([(10, f'Payment ID: {invoice.stripe_payment_intent}', False)] if invoice.stripe_payment_intent else []),
        *([(10, f'Charge ID: {invoice.stripe_charge}', False)] if invoice.stripe_charge else []),
        (11, '', False),
        (12, (f'Paid {timezone.localtime(invoice.paid_at).strftime("%B %-d, %Y")} - {invoice.get_method_display()}'
              if paid else ('Void' if invoice.status == invoice.VOID else 'Due on receipt')), False),
    ]
    if invoice.refund_status:
        lines.append((12, f'{invoice.get_refund_status_display()}: ${invoice.refunded_usd:,.2f} USD'
                          + (f' on {timezone.localtime(invoice.refunded_at).strftime("%B %-d, %Y")}'
                             if invoice.refunded_at else ''), True))
        if invoice.stripe_refund:
            lines.append((10, f'Refund ID: {invoice.stripe_refund}', False))
    if invoice.note:
        lines.append((10, f'Note: {invoice.note}', False))
    ops, y = [], 790
    for size, text, bold in lines:
        if text:
            ops.append(f'BT /{"F2" if bold else "F1"} {size} Tf 56 {y} Td ({_pdf_text(text)}) Tj ET')
        y -= size + 10
    stream = '\n'.join(ops).encode('latin-1')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> '
        b'/Contents 6 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
        b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
    ]
    out = io.BytesIO()
    out.write(b'%PDF-1.4\n')
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f'{i} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = out.tell()
    out.write(f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode())
    for off in offsets:
        out.write(f'{off:010d} 00000 n \n'.encode())
    out.write(f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return out.getvalue()


def send_receipt(invoice, to):
    """Email the receipt (or invoice) with its PDF to someone."""
    from console import mail
    kind = 'Receipt' if invoice.status == invoice.PAID else 'Invoice'
    mail.send('receipt', [to], f'{kind} {invoice.number} · {invoice.event.name}', heading=f'{kind} {invoice.number} from {settings.LEGAL_NAME}',
              paragraphs=[invoice.description],
              details=[('Amount', f'${invoice.amount_usd:,.2f} USD'), ('Event', invoice.event.name),
                       ('Status', 'Paid, thank you.' if invoice.status == invoice.PAID else 'Due on receipt.')],
              after=['The PDF is attached.'],
              attachments=[(f'{invoice.number}.pdf', pdf(invoice), 'application/pdf')], fail_silently=False)


def csv_export(invoices):
    from attnd.csv_export import csv_safe
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['number', 'issued', 'description', 'amount_usd', 'tax_usd', 'total_paid_usd', 'status', 'paid_at',
                     'method', 'payment_method', 'stripe_payment_id', 'stripe_charge_id', 'billed_to', 'refund_status',
                     'refunded_usd', 'refunded_at', 'stripe_refund_id'])
    for inv in invoices:
        writer.writerow([csv_safe(v) for v in (inv.number, inv.issued_at.date().isoformat(), inv.description,
                                               f'{inv.amount_usd:.2f}', f'{inv.tax_usd:.2f}' if inv.tax_usd is not None else '',
                                               f'{inv.total_paid_usd:.2f}' if inv.total_paid_usd is not None else '',
                                               inv.get_status_display(),
                                               inv.paid_at.date().isoformat() if inv.paid_at else '',
                                               inv.get_method_display() if inv.paid_at else '', inv.paid_method,
                                               inv.stripe_payment_intent, inv.stripe_charge, inv.billed_to,
                                               inv.get_refund_status_display() if inv.refund_status else '',
                                               f'{inv.refunded_usd:.2f}' if inv.refund_status else '',
                                               inv.refunded_at.date().isoformat() if inv.refunded_at else '',
                                               inv.stripe_refund)])
    return out.getvalue()


__all__ = ['issue', 'mark_paid', 'record_manual', 'pdf', 'send_receipt', 'csv_export', 'stripe_enabled',
           "checkout_url", "portal_url", "handle_webhook", "refund", "sync_charge_refunds"]
