"""The Stripe side of the books (docs/web/bookkeeping.md): every balance transaction (charges, refunds, disputes and
adjustments, Stripe's fees, payouts), stored once by its id, read-only on Stripe's side.

`sync(via, user)` lists `/v1/balance_transactions` from a day before the newest one stored (everything the first
time), with the key `platform_admin.billing` uses, and saves each with `update_or_create` (so a run twice, or two runs
at once, never doubles a row). It runs from the scheduler (`scheduled`, every 6 hours), the **Sync now** button
(`sync_stripe_books`) and `manage.py sync_stripe_books`.

Sales tax: Managed Payments is the merchant of record and withholds the sales tax it collected from the charge. Stripe
reports that tax inside the transaction's fee (`fee_details` of a tax type); it is taken out of the fee and kept as
`tax_usd` (not income, not a fee). When Stripe gives no tax line, the tax our own invoice recorded for that charge
(`Invoice.tax_usd`, from the Checkout session's `total_details`) is used.

A restricted key without the Balance permission is caught (`NO_PERMISSION`): the run says which permission to add
(PERMISSIONS) and is logged `server.books.stripe_permission`.
"""

import time as clock
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from diagnostics import log

SCHEDULE_HOURS = 6
MAX_ROWS = 5000  # one run; the next one carries on from the newest row
# What the "Attnd production" restricted key needs (Developers → API keys → Edit key). The sync only calls
# GET /v1/balance_transactions (Balance); the others let the Dashboard links and a later expand work.
PERMISSIONS = ['Balance: Read (required: lists /v1/balance_transactions)',
               'Payouts: Read', 'Disputes: Read', 'Charges and Refunds: Read']
PERMISSION_TEXT = ('The Stripe key can’t read balance transactions. In Stripe → Developers → API keys, edit the '
                   'restricted key and set ' + '; '.join(PERMISSIONS) + '.')

KIND_BY_CATEGORY = {
    'charge': 'charge', 'refund': 'refund', 'refund_failure': 'refund', 'dispute': 'dispute',
    'dispute_reversal': 'dispute', 'partial_capture_reversal': 'dispute', 'charge_failure': 'dispute',
    'fee': 'fee', 'payout': 'payout', 'payout_reversal': 'payout',
}
KIND_BY_TYPE = {
    'charge': 'charge', 'payment': 'charge', 'refund': 'refund', 'payment_refund': 'refund',
    'refund_failure': 'refund', 'payment_failure_refund': 'refund', 'payment_reversal': 'refund',
    'adjustment': 'dispute', 'stripe_fee': 'fee', 'tax_fee': 'fee', 'application_fee': 'fee',
    'payout': 'payout', 'payout_cancel': 'payout', 'payout_failure': 'payout',
}


def key_mode():
    """'test' / 'live' from the key's shape (never its value), '' without one."""
    key = getattr(settings, 'STRIPE_SECRET_KEY', '') or ''
    if key.startswith(('sk_test_', 'rk_test_')):
        return 'test'
    if key.startswith(('sk_live_', 'rk_live_')):
        return 'live'
    return 'other' if key else ''


def configured():
    return bool(getattr(settings, 'STRIPE_SECRET_KEY', ''))


def cents(value):
    return (Decimal(int(value or 0)) / 100).quantize(Decimal('0.01'))


def classify(bt):
    """Our kind for one balance transaction: its reporting category first, then its type; anything else is 'other'
    (stored, shown, not counted until we know what it is)."""
    return KIND_BY_CATEGORY.get(bt.get('reporting_category') or '') or KIND_BY_TYPE.get(bt.get('type') or '', 'other')


def split_fee(bt):
    """(Stripe's fees, the sales tax withheld inside the fee) in dollars, from `fee_details`."""
    details = bt.get('fee_details') or []
    tax = sum(int(d.get('amount') or 0) for d in details if 'tax' in str(d.get('type') or ''))
    return cents(int(bt.get('fee') or 0) - tax), cents(tax)


def _invoice_tax(source, amount):
    """The tax our own invoice recorded for this charge (Checkout's total_details), signed like the amount."""
    from platform_admin.models import Invoice
    if not source:
        return Decimal('0.00')
    invoice = Invoice.objects.filter(stripe_charge=source).exclude(tax_usd=None).first()
    if invoice is None or not invoice.tax_usd:
        return Decimal('0.00')
    return invoice.tax_usd if amount >= 0 else -invoice.tax_usd


def fields_of(bt, livemode=False):
    """The StripeTransaction fields for one balance transaction (a dict as Stripe sends it)."""
    kind = classify(bt)
    amount = cents(bt.get('amount'))
    fee, tax = split_fee(bt)
    source = bt.get('source')
    source = (source.get('id') if isinstance(source, dict) else source) or ''
    if not tax and kind == 'charge':
        tax = _invoice_tax(source, amount)
    keep = ('id', 'type', 'amount', 'fee', 'fee_details', 'net', 'currency', 'source', 'reporting_category',
            'description', 'created', 'available_on', 'status')
    return {
        'type': str(bt.get('type') or '')[:48], 'kind': kind,
        'created': datetime.fromtimestamp(int(bt.get('created') or 0), tz=dt_timezone.utc),
        'amount_usd': amount, 'fee_usd': fee, 'tax_usd': tax, 'net_usd': cents(bt.get('net')),
        'currency': str(bt.get('currency') or 'usd')[:3], 'description': str(bt.get('description') or '')[:300],
        'source': str(source)[:64], 'reporting_category': str(bt.get('reporting_category') or '')[:48],
        'livemode': livemode, 'raw': {k: bt.get(k) for k in keep if k in bt and k != 'source'} | {'source': source},
    }


def _as_dict(obj):
    return obj.to_dict() if hasattr(obj, 'to_dict') else dict(obj)


def store(rows, livemode=False):
    """Save balance transactions by id: (created, updated, unchanged). Idempotent."""
    from platform_admin.models import StripeTransaction
    created = updated = unchanged = 0
    for bt in rows:
        stripe_id = str(bt.get('id') or '')
        if not stripe_id:
            continue
        fields = fields_of(bt, livemode)
        with transaction.atomic():
            row, made = StripeTransaction.objects.select_for_update().get_or_create(stripe_id=stripe_id,
                                                                                     defaults=fields)
            if made:
                created += 1
                continue
            changed = [k for k, v in fields.items() if getattr(row, k) != v]
            if changed:
                for k in changed:
                    setattr(row, k, fields[k])
                row.save(update_fields=changed + ['synced_at'])
                updated += 1
            else:
                unchanged += 1
    return created, updated, unchanged


def _since():
    from platform_admin.models import StripeTransaction
    newest = StripeTransaction.objects.order_by('-created').values_list('created', flat=True).first()
    return int((newest - timedelta(days=1)).timestamp()) if newest else None


def fetch(since=None, limit=MAX_ROWS):
    """Balance transactions created since `since` (a Unix time; None = all), newest first as Stripe lists them."""
    from platform_admin.billing import _stripe
    stripe = _stripe()
    params = {'limit': 100}
    if since:
        params['created'] = {'gte': since}
    rows = []
    with log.span('stripe', 'balance_transactions.list') as span:
        for bt in stripe.BalanceTransaction.list(**params).auto_paging_iter():
            rows.append(_as_dict(bt))
            if len(rows) >= limit:
                break
        span['ref'] = str(len(rows))
    return rows


def is_permission_error(exc):
    import stripe
    if isinstance(exc, (stripe.PermissionError, stripe.AuthenticationError)):
        return True
    return getattr(exc, 'http_status', None) == 403


def sync(via='button', user=None, from_start=False):
    """One sync run (a StripeSync row): fetch and store. Never raises for Stripe errors: the row says what happened.
    Reads from a day before the newest stored transaction, or everything with `from_start` (after a key gains a
    permission, or to refresh old rows)."""
    import stripe

    from platform_admin.models import StripeSync
    run = StripeSync.objects.create(via=via, user=user if getattr(user, 'is_authenticated', False) else None)
    started = clock.monotonic()
    if not configured():
        run.status, run.message = StripeSync.FAILED, 'Stripe isn’t set up on this server (no STRIPE_SECRET_KEY).'
        run.finished_at = timezone.now()
        run.save()
        return run
    mode = key_mode()
    try:
        rows = fetch(None if from_start else _since())
        run.fetched = len(rows)
        run.created, run.updated, _ = store(rows, livemode=mode == 'live')
        run.status = StripeSync.OK
        run.message = (f'{run.fetched} transactions read from Stripe ({mode} mode): {run.created} new, '
                       f'{run.updated} updated.')
    except stripe.StripeError as exc:
        if is_permission_error(exc):
            run.status, run.message = StripeSync.NO_PERMISSION, PERMISSION_TEXT
            log.warning('server.books.stripe_permission', 'The Stripe key cannot read balance transactions',
                        type=type(exc).__name__, mode=mode, via=via)
        else:
            run.status = StripeSync.FAILED
            run.message = f'Stripe answered with an error ({type(exc).__name__}); the next sync tries again.'
            log.caught(exc, 'stripe', where='books.sync')
    run.finished_at = timezone.now()
    run.save()
    log.info('server.books.stripe_sync', run.message[:200], status=run.status, fetched=run.fetched,
             created=run.created, updated=run.updated, via=via, mode=mode,
             ms=round((clock.monotonic() - started) * 1000))
    return run


def scheduled():
    """The scheduler step: a sync when Stripe is set up and the last one started more than SCHEDULE_HOURS ago."""
    from platform_admin.models import StripeSync
    if not configured():
        return ''
    last = StripeSync.objects.order_by('-started_at').values_list('started_at', flat=True).first()
    if last and last > timezone.now() - timedelta(hours=SCHEDULE_HOURS):
        return ''
    run = sync(via='scheduler')
    return f'books: {run.status}, {run.created} new'
