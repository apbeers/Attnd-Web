"""The owner's platform settings (D2, owner Nov 21, 2026): prices, the free phone limit, upgrade requests, manual
payment records and per-event overrides. Every change through the Platform admin page always asks and is logged in
History (credit.history)."""
import contextvars
from contextlib import contextmanager
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.db.models.deletion import CASCADE, ProtectedError
from django.utils import timezone

from attnd.db import json_is


class PlatformSettings(models.Model):
    """Singleton (pk 1): used everywhere a price or the free limit shows."""
    standard_price_usd = models.DecimalField('Standard plan price (USD)', max_digits=8, decimal_places=2, default=299)
    studio_price_usd = models.DecimalField('Studio plan price (USD)', max_digits=8, decimal_places=2, default=499)
    free_device_limit = models.PositiveIntegerField('Free phones per unpaid event', default=20)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        verbose_name = verbose_name_plural = 'Platform settings'
        # In no role (attnd.permissions): superusers only (batch 7 Track E).
        permissions = [('view_architecture', 'See the architecture diagram, its live status and the app options')]

    def __str__(self):
        return 'Platform settings'

    @classmethod
    def load(cls):
        from django.core.cache import caches
        defaults = {'free_device_limit': int(getattr(settings, 'FREE_DEVICE_LIMIT', 20))}
        if getattr(settings, 'TESTING', False):
            return cls.objects.filter(pk=1).first() or cls(pk=1, **defaults)
        cache = caches['local']
        found = cache.get('platform_settings')
        if found is None:
            found, _ = cls.objects.get_or_create(pk=1, defaults=defaults)
            cache.set('platform_settings', found, 30)
        return found

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from django.core.cache import caches
        caches['local'].delete('platform_settings')


class UpgradeRequest(models.Model):
    """"Remove the limit" (Standard) or "Upgrade to publish" (Studio) without Stripe: the owner approves it."""
    STANDARD, STUDIO = 'standard', 'studio'
    KINDS = [(STANDARD, 'Standard (remove the limit)'), (STUDIO, 'Studio (publish the website)')]
    PENDING, APPROVED, DECLINED = 'pending', 'approved', 'declined'
    STATUSES = [(PENDING, 'Pending'), (APPROVED, 'Approved'), (DECLINED, 'Declined')]
    event = models.ForeignKey('events.Event', on_delete=models.CASCADE, related_name='upgrade_requests')
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    kind = models.CharField(max_length=10, choices=KINDS)
    price_usd = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('0'))
    message = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        permissions = [('receive_upgrade_requests', 'Get the emails about upgrade and remove-the-limit requests')]

    def __str__(self):
        return f'{self.get_kind_display()} for {self.event} ({self.status})'


# Billing records outlive their event (owner, Dec 8, 2026): an event with a paid or still payable (open) invoice, or a
# recorded payment, can't be deleted; the organizer hides it instead (console event_status → hide). Void invoices go
# with their event (numbers never repeat: InvoiceCounter). Enforced here, on the foreign keys, so no path (the console,
# Ask Attnd, the admin, a queryset delete in a command) can cascade them away. The customer journey's cleanup on dev
# deletes its own test events and invoices inside `deleting_test_billing()`, which production refuses.
_test_billing_delete = contextvars.ContextVar('test_billing_delete', default=False)


def _production():
    return (urlsplit(getattr(settings, 'SITE_URL', '') or '').hostname or '').lower() in ('attnd.app', 'www.attnd.app')


@contextmanager
def deleting_test_billing():
    """Let deletes inside this block take invoices and payments with their events: dev's test cleanups only."""
    if _production():
        raise RuntimeError('Billing records are never deleted on production.')
    token = _test_billing_delete.set(True)
    try:
        yield
    finally:
        _test_billing_delete.reset(token)


def kept_billing(sub_objs):
    """The rows of a deleted event's invoices / payments that must be kept (paid and open invoices, every payment)."""
    if sub_objs.model.__name__ == 'Invoice':
        return list(sub_objs.filter(status__in=('open', 'paid')))
    return list(sub_objs)


def protect_billing(collector, field, sub_objs, using):
    """on_delete for Invoice.event and PaymentRecord.event: refuse (ProtectedError) when a kept row would go."""
    kept = [] if _test_billing_delete.get() and not _production() else kept_billing(sub_objs)
    if kept:
        raise ProtectedError(
            f'Can’t delete the event: it has {kept[0]._meta.verbose_name_plural} that are kept for billing '
            '(hide the event instead).', set(kept))
    CASCADE(collector, field, sub_objs, using)


class PaymentRecord(models.Model):
    """A payment (billing.mark_paid): by hand, an approved request or Stripe."""
    event = models.ForeignKey('events.Event', on_delete=protect_billing, related_name='payments')
    plan = models.CharField(max_length=10, choices=UpgradeRequest.KINDS)
    amount_usd = models.DecimalField(max_digits=8, decimal_places=2)
    paid_at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['-paid_at']

    def __str__(self):
        return f'{self.event} {self.plan} ${self.amount_usd}'


class EventOverride(models.Model):
    """What the owner set for one event: limits, publishing, caps and prices (plans.prices)."""
    event = models.OneToOneField('events.Event', on_delete=models.CASCADE, related_name='override')
    free_device_limit = models.PositiveIntegerField('Free phones (empty = the platform default)', null=True, blank=True)
    no_free_limit = models.BooleanField('No free limit', default=False)
    allow_publishing = models.BooleanField('Allow publishing the website without the Studio plan', default=False)
    studio_daily_cap_usd = models.DecimalField('Studio AI per day (USD, empty = default)', max_digits=8,
                                               decimal_places=2, null=True, blank=True)
    # This event's own plan prices (owner, Dec 10, 2026): every price the organizer sees or pays for this event
    # (upgrade requests, invoices, Checkout, the labels) uses them instead of PlatformSettings' (plans.prices(event)).
    standard_price_usd = models.DecimalField('Standard price for this event (USD, empty = the platform price)',
                                             max_digits=8, decimal_places=2, null=True, blank=True)
    studio_price_usd = models.DecimalField('Studio price for this event (USD, empty = the platform price)',
                                           max_digits=8, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return f'Overrides for {self.event}'

    @classmethod
    def of(cls, event):
        """The event's override or None (one query; cached on the event)."""
        if not hasattr(event, '_override_cache'):
            event._override_cache = cls.objects.filter(event_id=event.pk).first() if event.pk else None
        return event._override_cache


class InvoiceCounter(models.Model):
    """The last invoice number of a year (billing.next_number, locked while one is taken): only goes up."""
    year = models.PositiveSmallIntegerField(primary_key=True)
    last = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'ATT-{self.year}-{self.last:04d}'


class Invoice(models.Model):
    """One bill for an event: made when an upgrade is approved, a payment is recorded by hand, or Pay now starts a
    Stripe Checkout. Numbers are sequential per year (ATT-2026-0001) and never reused."""
    OPEN, PAID, VOID = 'open', 'paid', 'void'
    STATUSES = [(OPEN, 'Open'), (PAID, 'Paid'), (VOID, 'Void')]
    MANUAL, STRIPE = 'manual', 'stripe'
    METHODS = [(MANUAL, 'Recorded by Attnd'), (STRIPE, 'Card (Stripe)')]
    number = models.CharField(max_length=20, unique=True)
    event = models.ForeignKey('events.Event', on_delete=protect_billing, related_name='invoices')
    plan = models.CharField(max_length=10, choices=UpgradeRequest.KINDS)
    description = models.CharField(max_length=200)
    amount_usd = models.DecimalField(max_digits=8, decimal_places=2)
    status = models.CharField(max_length=6, choices=STATUSES, default=OPEN)
    method = models.CharField(max_length=6, choices=METHODS, default=MANUAL)
    billed_to = models.CharField(max_length=254, blank=True)  # the owner's email when issued
    issued_at = models.DateTimeField(default=timezone.now)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment = models.OneToOneField(PaymentRecord, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoice')
    stripe_session = models.CharField(max_length=255, blank=True)
    stripe_customer = models.CharField(max_length=255, blank=True)
    # What Stripe actually charged (Managed Payments adds sales tax on top of the plan price) and its references.
    stripe_payment_intent = models.CharField(max_length=255, blank=True)
    stripe_charge = models.CharField(max_length=255, blank=True)
    paid_method = models.CharField(max_length=40, blank=True)  # "Visa •••• 4242", "Cash App Pay"
    tax_usd = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    total_paid_usd = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # Refunds (billing.refund; Stripe dashboard refunds through the webhook): the invoice stays Paid, these say how
    # much went back. `refunds` lists each one: {amount_usd, at, by, stripe_refund, note, via}.
    PARTLY_REFUNDED, REFUNDED = 'partial', 'full'
    REFUND_STATUSES = [('', 'Not refunded'), (PARTLY_REFUNDED, 'Partly refunded'), (REFUNDED, 'Refunded')]
    refund_status = models.CharField(max_length=7, choices=REFUND_STATUSES, blank=True, default='')
    refunded_usd = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('0'))
    refunded_at = models.DateTimeField(null=True, blank=True)  # the latest refund
    refunded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    stripe_refund = models.CharField(max_length=255, blank=True)  # the latest Stripe refund (re_…)
    refunds = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['-issued_at', '-pk']
        constraints = [json_is('refunds', 'array')]

    def __str__(self):
        return f'{self.number} · {self.event} · ${self.amount_usd}'

    @property
    def charged_usd(self):
        """What the customer paid: Stripe's total (the price plus the sales tax Managed Payments added), else the
        invoice amount (a payment recorded by hand)."""
        return self.total_paid_usd if self.total_paid_usd is not None else self.amount_usd

    @property
    def refundable_usd(self):
        return max(self.charged_usd - self.refunded_usd, Decimal('0'))


class EmailLog(models.Model):
    """One row per recipient of every email sent (console.mail.send): who, the kind, the subject (6-digit codes
    masked), the status and Mailgun's later events. Never the body (it may hold sign-in codes or links). Kept EMAIL_LOG_DAYS (90) days (run_scheduled_tasks → purge)."""
    SENT, LOGGED, BLOCKED, SKIPPED, FAILED = 'sent', 'logged', 'blocked', 'skipped', 'failed'
    DELIVERED, DEFERRED, BOUNCED, COMPLAINED, UNSUBSCRIBED = 'delivered', 'deferred', 'bounced', 'complained', 'unsubscribed'
    STATUSES = [(SENT, 'Sent'), (LOGGED, 'Logged only (email off)'), (BLOCKED, 'Not on the allow list'),
                (SKIPPED, 'Turned off by the person'), (FAILED, 'Failed'), (DELIVERED, 'Delivered'),
                (DEFERRED, 'Delayed'), (BOUNCED, 'Bounced'), (COMPLAINED, 'Marked as spam'),
                (UNSUBSCRIBED, 'Unsubscribed')]
    created_at = models.DateTimeField(default=timezone.now)
    kind = models.CharField(max_length=40)
    to = models.CharField(max_length=254)
    subject = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=STATUSES)
    message_id = models.CharField(max_length=250, blank=True)
    error = models.CharField(max_length=300, blank=True)
    events = models.JSONField(default=list, blank=True)  # Mailgun webhook events [{event, at, reason}], ≤ 10
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['-created_at'], name='emaillog_recent'),
                   models.Index(fields=['message_id'], name='emaillog_message'),
                   models.Index(fields=['kind', '-created_at'], name='emaillog_kind')]
        constraints = [json_is('events', 'array')]

    def __str__(self):
        return f'{self.kind} → {self.to} ({self.status})'

    @classmethod
    def purge(cls, days=None):
        days = days or int(getattr(settings, 'EMAIL_LOG_DAYS', 90))
        return cls.objects.filter(created_at__lt=timezone.now() - __import__('datetime').timedelta(days=days)).delete()[0]


class GraphSnapshot(models.Model):
    """Each deploy's platform graph, the last KEEP per server (docs/system/platform-graph.md → Releases)."""
    # Stored by the release phase (`manage.py store_graph`), one row per web + app commits on this server. `data` is
    # the nodes and edges as gzipped JSON (graph_history.py); `reads` the API ids each app's code reads and `versions`
    # the app versions scanned, so the deprecation link needs no unpacking.
    KEEP = 30
    site = models.CharField(max_length=120)
    web_sha = models.CharField(max_length=40)
    ios_sha = models.CharField(max_length=40, blank=True)
    android_sha = models.CharField(max_length=40, blank=True)
    generated = models.CharField(max_length=40, blank=True)
    production = models.BooleanField(default=False)  # the web commit was on main when the graph was built
    deployed_at = models.DateTimeField(default=timezone.now)
    counts = models.JSONField(default=dict, blank=True)
    versions = models.JSONField(default=dict, blank=True)
    reads = models.JSONField(default=dict, blank=True)
    data = models.BinaryField()

    class Meta:
        ordering = ['-deployed_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['site', 'web_sha', 'ios_sha', 'android_sha'], name='graph_snapshot_unique'),
            json_is('counts', 'object'), json_is('versions', 'object'), json_is('reads', 'object')]

    def __str__(self):
        return f'{self.site} {self.web_sha[:10]} ({self.deployed_at:%Y-%m-%d %H:%M})'
