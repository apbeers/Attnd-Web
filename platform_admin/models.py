"""The owner's platform settings (D2, owner Nov 21, 2026): prices, the free phone limit, upgrade requests, manual
payment records and per-event overrides. Every change through the Platform admin page always asks and is logged in
History (credit.history)."""
import contextvars
from contextlib import contextmanager
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.db.models.deletion import CASCADE, ProtectedError
from django.utils import timezone

from attnd import environment
from attnd.db import json_is


class PlatformSettings(models.Model):
    """Singleton (pk 1): used everywhere a price or the free limit shows."""
    standard_price_usd = models.DecimalField('Standard plan price (USD)', max_digits=8, decimal_places=2, default=299)
    studio_price_usd = models.DecimalField('Studio plan price (USD)', max_digits=8, decimal_places=2, default=499)
    free_device_limit = models.PositiveIntegerField('Free phones per unpaid event', default=20)
    # Staff alert kinds switched off on Platform → Staff alerts (attnd/staff_alerts.py; STAFF_ALERTS_OFF overrides)
    staff_alerts_off = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        verbose_name = verbose_name_plural = 'Platform settings'
        # In no role (attnd.permissions): superusers only (batch 7 Track E).
        permissions = [('view_architecture', 'See the architecture diagram, its live status and the app options')]
        constraints = [json_is('staff_alerts_off', 'array')]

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


@contextmanager
def deleting_test_billing():
    """Let deletes inside this block take invoices and payments with their events: dev's test cleanups only."""
    if environment.is_production():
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
    kept = [] if _test_billing_delete.get() and not environment.is_production() else kept_billing(sub_objs)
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
    """A year's last invoice number (billing.next_number, locked): only goes up."""
    year = models.PositiveSmallIntegerField(primary_key=True)
    last = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'ATT-{self.year}-{self.last:04d}'


class Invoice(models.Model):
    """One bill for an event (approved upgrade, manual payment, Checkout); ATT-2026-0001…, never reused. A refund
    keeps it Paid."""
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
    """One row per recipient of every email (console.mail.send): who, kind, subject (codes masked), status,
    Mailgun's events; never the body. Kept EMAIL_LOG_DAYS (90) days."""
    SENT, LOGGED, BLOCKED, SKIPPED, FAILED = 'sent', 'logged', 'blocked', 'skipped', 'failed'
    WAITING = 'waiting'
    DELIVERED, DEFERRED, BOUNCED, COMPLAINED, UNSUBSCRIBED = 'delivered', 'deferred', 'bounced', 'complained', 'unsubscribed'
    STATUSES = [(SENT, 'Sent'), (LOGGED, 'Logged only (email off)'), (BLOCKED, 'Not on the allow list'),
                (SKIPPED, 'Turned off'), (FAILED, 'Failed'), (WAITING, 'Waiting for another try'), (DELIVERED, 'Delivered'),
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


class WaitingEmail(models.Model):
    """An email the mail service refused for now, tried again until it is sent or too old (platform_admin/outbox.py).
    Its EmailLog rows (same message_id) say `waiting`. The content is encrypted; the row goes once it is settled."""
    kind = models.CharField(max_length=40)
    to = models.CharField(max_length=1000)
    priority = models.PositiveSmallIntegerField()  # security first, then transactional, optional, internal
    message_id = models.CharField(max_length=250)
    sealed = models.TextField()
    attempts = models.PositiveSmallIntegerField(default=0)
    next_try = models.DateTimeField(db_index=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f'{self.kind}, next try {self.next_try:%Y-%m-%d %H:%M}'


class StaffAlert(models.Model):
    """One staff alert (attnd/staff_alerts.py; docs/web/emails.md → Staff alerts): what was emailed and its reference.
    `key` (unique) is the alert's dedupe key, claimed before anything is sent, so one happening is one email; error
    alerts throttle themselves and have none. Kept STAFF_ALERT_DAYS (90) days; Platform → Staff alerts lists them."""
    kind = models.CharField(max_length=24)
    ref = models.CharField(max_length=80, db_index=True)
    key = models.CharField(max_length=200, unique=True, null=True, blank=True)
    subject = models.CharField(max_length=200)
    summary = models.JSONField(default=list, blank=True)  # the email's paragraphs
    context = models.JSONField(default=list, blank=True)  # [[label, value], …] under the reference
    link = models.CharField(max_length=500, blank=True)
    sent = models.PositiveSmallIntegerField(default=0)  # recipients emailed
    due_at = models.DateTimeField(null=True, blank=True)  # waits for the next combined email, from this time on
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['kind', '-created_at'], name='staffalert_kind'),
                   models.Index(fields=['due_at'], name='staffalert_due', condition=models.Q(due_at__isnull=False))]
        constraints = [json_is('summary', 'array'), json_is('context', 'array')]
        # In the Platform admins role (attnd.permissions): the staff alerts that have no permission of their own.
        permissions = [('receive_staff_alerts', 'Get the staff alert emails (sign-ups, payments, visitors, system)')]

    def __str__(self):
        return f'{self.ref} {self.subject[:60]}'

    @classmethod
    def purge(cls, days=None):
        from datetime import timedelta
        days = days or int(getattr(settings, 'STAFF_ALERT_DAYS', 90))
        return cls.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()[0]


class VisitSession(models.Model):
    """One real visitor's visits to one site on one day (the owner's, STAFF_ALERT_TIME_ZONE; platform_admin/visits.py; the staff alerts' visitor
    digest and first-visit alert). No IP address is stored: `visitor` is an id in a first-party cookie (app joins,
    App Clip or app: a hash of the device id), `referrer` the referring host only, `city` coarse (the home
    page's "Happening near" city, else blank). Not bots and not signed-in staff. Kept VISIT_DAYS (90) days."""
    ATTND, STUDIO, APP_CLIP, APP = 'attnd', 'studio', 'app_clip', 'app'
    SITES = [(ATTND, 'attnd.app'), (STUDIO, 'Studio site'), (APP_CLIP, 'App Clip'), (APP, 'App')]
    visitor = models.CharField(max_length=32)
    day = models.DateField()
    site = models.CharField(max_length=12, choices=SITES)
    label = models.CharField(max_length=120, blank=True)  # the host, a Studio site's address or the event's name
    first_visit = models.BooleanField(default=False)  # the visitor's first visit anywhere (no cookie yet)
    pages = models.JSONField(default=list, blank=True)  # paths, in order, ≤ 30 (no query strings)
    views = models.PositiveIntegerField(default=0)
    referrer = models.CharField(max_length=120, blank=True)  # the referring host (not the full URL)
    city = models.CharField(max_length=80, blank=True)
    client = models.CharField(max_length=12, blank=True)  # ios / android / desktop
    event_id = models.IntegerField(null=True, blank=True)  # a Studio site's or an App Clip open's event
    started_at = models.DateTimeField(default=timezone.now)
    last_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-started_at', '-id']
        indexes = [models.Index(fields=['day', 'site'], name='visit_day_site')]
        constraints = [models.UniqueConstraint(fields=['visitor', 'day', 'site', 'label'], name='visit_session_unique'),
                       json_is('pages', 'array')]

    def __str__(self):
        return f'{self.day} {self.site} {self.label} {self.visitor[:6]} ({self.views})'

    @classmethod
    def purge(cls, days=None):
        from datetime import timedelta
        days = days or int(getattr(settings, 'VISIT_DAYS', 90))
        return cls.objects.filter(day__lt=(timezone.now() - timedelta(days=days)).date()).delete()[0]


class Journey(models.Model):
    """One visitor's way through attnd.app and, once they sign up, the console (platform_admin/journeys.py;
    docs/web/platform-and-billing.md → Journeys): keyed by the same first-party `attnd_v` cookie as VisitSession.
    Never an IP address (the place is what DB-IP answered for it: city, region, country), never what anyone typed,
    no query string but the three utm_ tags of the landing page. `reached` is the furthest funnel stage (an index of
    journeys.STAGES), kept on every step so the funnel is one aggregate. Not self-declared bots, staff, our CI or
    browsers asking not to be tracked (DNT / GPC). `bot_score` (0–100) and its `bot_reasons` say how likely the rest is
    a bot (platform_admin/bot_score.py), recomputed on every step from `pages`, `beacons`, the network (`asn`,
    `network`: the owner DB-IP names, never the IP) and the request flags in `signals`; `likely_bot` = the score at
    or over bot_score.THRESHOLD. Kept VISIT_DAYS (90) days after its last step."""
    visitor = models.CharField(max_length=32, unique=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='journeys')
    started_at = models.DateTimeField(default=timezone.now)
    last_at = models.DateTimeField(default=timezone.now)
    landing = models.CharField(max_length=200, blank=True)  # the first page's path
    referrer = models.CharField(max_length=120, blank=True)  # the referring host
    source = models.CharField(max_length=60, blank=True)  # utm_source, else the referring host, else '' (direct)
    medium = models.CharField(max_length=60, blank=True)  # utm_medium
    campaign = models.CharField(max_length=60, blank=True)  # utm_campaign
    client = models.CharField(max_length=12, blank=True)  # ios / android / desktop
    city = models.CharField(max_length=80, blank=True)
    region = models.CharField(max_length=80, blank=True)
    country = models.CharField(max_length=2, blank=True)  # ISO code
    steps = models.PositiveIntegerField(default=0)
    reached = models.PositiveSmallIntegerField(default=0)
    last_step = models.CharField(max_length=24, blank=True)
    last_path = models.CharField(max_length=200, blank=True)
    asn = models.PositiveIntegerField(null=True, blank=True)  # the network's autonomous system (DB-IP ASN Lite)
    network = models.CharField(max_length=120, blank=True)  # its owner's name, e.g. "Amazon.com, Inc."
    pages = models.PositiveIntegerField(default=0)  # page views (steps that are pages, not beacons or key moments)
    beacons = models.PositiveIntegerField(default=0)  # sections and taps journey.js reported
    signals = models.JSONField(default=dict, blank=True)  # bot_score flags and counts (headless, probes, js_pages…)
    bot_score = models.PositiveSmallIntegerField(default=0)
    bot_reasons = models.JSONField(default=list, blank=True)  # [{'signal', 'points', 'why'}], largest first
    likely_bot = models.BooleanField(default=False)

    class Meta:
        ordering = ['-last_at', '-id']
        indexes = [models.Index(fields=['started_at'], name='journey_started'),
                   models.Index(fields=['-last_at'], name='journey_recent')]
        constraints = [json_is('signals', 'object'), json_is('bot_reasons', 'array')]

    def __str__(self):
        return f'{self.visitor[:8]} {self.started_at:%Y-%m-%d} ({self.steps})'

    @classmethod
    def purge(cls, days=None):
        from datetime import timedelta
        days = days or int(getattr(settings, 'VISIT_DAYS', 90))
        cutoff = timezone.now() - timedelta(days=days)
        old_steps = JourneyStep.objects.filter(at__lt=cutoff).delete()[0]
        return cls.objects.filter(last_at__lt=cutoff).delete()[0] + old_steps


class JourneyStep(models.Model):
    """One step of a Journey: a page (its path, no query string) or a key moment (journeys.STEPS: signed up, first
    event, AI import finished, published, paid…), with a short detail from a fixed vocabulary (a section id, a plan,
    an event id), never free text."""
    journey = models.ForeignKey(Journey, on_delete=CASCADE, related_name='journey_steps', db_index=False)
    at = models.DateTimeField(default=timezone.now)
    step = models.CharField(max_length=24)
    path = models.CharField(max_length=200, blank=True)
    detail = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ['at', 'id']
        indexes = [models.Index(fields=['journey', 'at'], name='journey_step_order'),
                   models.Index(fields=['at'], name='journey_step_at')]

    def __str__(self):
        return f'{self.at:%Y-%m-%d %H:%M} {self.step} {self.path}'


class GeoBlockDay(models.Model):
    """Requests from outside the allowed countries that geo-blocking *would* have refused (platform_admin/geo_block.py,
    GEO_BLOCK_MODE=monitor: nothing is blocked), counted per UTC day, country and route (the URL pattern, ids as
    {id}). Never an IP address. Kept VISIT_DAYS (90) days."""
    day = models.DateField()
    country = models.CharField(max_length=2)
    path = models.CharField(max_length=160)
    count = models.PositiveIntegerField(default=0)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-day', '-count']
        constraints = [models.UniqueConstraint(fields=['day', 'country', 'path'], name='geo_block_day_unique')]

    def __str__(self):
        return f'{self.day} {self.country} {self.path} ×{self.count}'

    @classmethod
    def purge(cls, days=None):
        from datetime import timedelta
        days = days or int(getattr(settings, 'VISIT_DAYS', 90))
        return cls.objects.filter(day__lt=(timezone.now() - timedelta(days=days)).date()).delete()[0]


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


# ---------------------------------------------------------------------------------------------------------------------
# Bookkeeping for Schedule C (Platform → Books; docs/web/bookkeeping.md). Attnd, LLC is a single-member LLC: its profit
# goes on the owner's Schedule C. Every row is reached through `for_user` (only `platform_admin.manage_books`).
# ---------------------------------------------------------------------------------------------------------------------

BOOKS_PERMISSION = 'platform_admin.manage_books'


class BooksQuerySet(models.QuerySet):
    def for_user(self, user):
        """Every row for someone who keeps the books (platform admins and superusers), nothing for anyone else."""
        if user is None or not getattr(user, 'is_authenticated', False) or not user.is_active:
            return self.none()
        return self.all() if user.has_perm(BOOKS_PERMISSION) else self.none()


class StripeTransaction(models.Model):
    """One Stripe balance transaction (books_stripe.sync), stored once by its id (txn_…). `tax_usd` is the sales tax
    Managed Payments collected inside `amount_usd` (not income), `fee_usd` Stripe's own fees (its fee column less that
    withheld tax). A payout is a transfer to the bank: kept for reconciliation, never income."""
    CHARGE, REFUND, DISPUTE, FEE, PAYOUT, OTHER = 'charge', 'refund', 'dispute', 'fee', 'payout', 'other'
    KINDS = [(CHARGE, 'Charge'), (REFUND, 'Refund'), (DISPUTE, 'Dispute or adjustment'), (FEE, 'Stripe fee'),
             (PAYOUT, 'Payout'), (OTHER, 'Other (not counted)')]

    stripe_id = models.CharField(max_length=64, unique=True)
    type = models.CharField(max_length=48)  # Stripe's own type (charge, payment, refund, adjustment, payout…)
    kind = models.CharField(max_length=10, choices=KINDS)
    created = models.DateTimeField(db_index=True)
    amount_usd = models.DecimalField(max_digits=12, decimal_places=2)
    fee_usd = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_usd = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_usd = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='usd')
    description = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=64, blank=True)  # ch_ / re_ / dp_ / po_ …
    reporting_category = models.CharField(max_length=48, blank=True)
    livemode = models.BooleanField(default=False)
    raw = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['-created', '-id']
        verbose_name = 'Stripe transaction'
        # In the Platform admins role (attnd.permissions): the business's books.
        permissions = [('manage_books', 'Keep the business books (Schedule C)')]
        constraints = [json_is('raw', 'object')]

    def __str__(self):
        return f'{self.get_kind_display()} {self.stripe_id} ${self.amount_usd}'


class StripeSync(models.Model):
    """One run of the Stripe sync (the scheduler, Sync now, the management command)."""
    RUNNING, OK, FAILED, NO_PERMISSION = 'running', 'ok', 'failed', 'permission'
    STATUSES = [(RUNNING, 'Running'), (OK, 'OK'), (FAILED, 'Failed'), (NO_PERMISSION, 'Missing permission')]

    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default=RUNNING)
    via = models.CharField(max_length=12, blank=True)  # scheduler / button / command
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    fetched = models.PositiveIntegerField(default=0)
    created = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    message = models.CharField(max_length=500, blank=True)

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['-started_at', '-id']

    def __str__(self):
        return f'Stripe sync {self.started_at:%Y-%m-%d %H:%M} ({self.status})'


class Receipt(models.Model):
    """An expense's receipt (an image or PDF), kept in the database so it is never at a public address; served only
    to people who keep the books. Not deleted with its expense, so Undo can bring the expense back with it."""
    name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    data = models.BinaryField()
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    objects = BooksQuerySet.as_manager()

    def __str__(self):
        return self.name


class Expense(models.Model):
    """A business expense on its Schedule C line (books.CATEGORIES). No category = a draft to categorise (a bank
    statement line nothing matched); drafts are left out of the report's totals."""
    BUSINESS, PERSONAL = 'business', 'personal'
    PAID_FROM = [(BUSINESS, 'Business account'), (PERSONAL, "Owner's personal card (an owner contribution)")]

    date = models.DateField()
    payee = models.CharField(max_length=200)
    amount_usd = models.DecimalField('Amount (USD)', max_digits=10, decimal_places=2)
    category = models.CharField('Schedule C category', max_length=24, blank=True)
    description = models.CharField(max_length=200, blank=True)  # what it was (required for Part V other expenses)
    note = models.TextField(blank=True)
    receipt = models.ForeignKey(Receipt, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    paid_from = models.CharField(max_length=10, choices=PAID_FROM, default=BUSINESS)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f'{self.payee} ${self.amount_usd} ({self.date:%b %d, %Y})'

    @property
    def draft(self):
        return not self.category


class OwnerEntry(models.Model):
    """Money between the owner and the business: a draw (out to the owner) or a contribution (in from the owner).
    Never on the Schedule C totals. `draft`: made from a bank statement line, waiting for the owner to check it."""
    DRAW, CONTRIBUTION = 'draw', 'contribution'
    KINDS = [(DRAW, 'Draw (to the owner)'), (CONTRIBUTION, 'Contribution (from the owner)')]

    date = models.DateField()
    kind = models.CharField(max_length=12, choices=KINDS)
    amount_usd = models.DecimalField('Amount (USD)', max_digits=10, decimal_places=2)
    note = models.CharField(max_length=300, blank=True)
    draft = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['-date', '-id']
        verbose_name = 'owner entry'
        verbose_name_plural = 'owner entries'

    def __str__(self):
        return f'{self.get_kind_display().split(" (")[0]} ${self.amount_usd} ({self.date:%b %d, %Y})'


class BankMapping(models.Model):
    """How one bank's statement CSV reads (books_statements): its column names, saved at the first upload."""
    bank = models.CharField(max_length=80, unique=True)
    date_column = models.CharField(max_length=80)
    description_column = models.CharField(max_length=80)
    amount_column = models.CharField(max_length=80, blank=True)  # one signed column (+ in, − out) …
    debit_column = models.CharField(max_length=80, blank=True)  # … or money out and money in apart
    credit_column = models.CharField(max_length=80, blank=True)
    negate = models.BooleanField(default=False)  # the bank writes money out as positive amounts
    updated_at = models.DateTimeField(auto_now=True)

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['bank']

    def __str__(self):
        return self.bank


class BankStatement(models.Model):
    """One uploaded statement CSV and what its import did."""
    bank = models.CharField(max_length=80)
    filename = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(default=timezone.now)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    counts = models.JSONField(default=dict, blank=True)  # lines, new, duplicates, payouts, matched, suggested, drafts

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['-uploaded_at', '-id']
        constraints = [json_is('counts', 'object')]

    def __str__(self):
        return f'{self.bank} statement {self.uploaded_at:%Y-%m-%d}'


class StatementLine(models.Model):
    """One bank statement line (+ money in, − money out), imported once (`fingerprint`). It ends as a Stripe payout
    (never counted again), linked to an expense or owner entry (matched or a draft made from it), suggested (a
    possible match the owner decides on) or ignored."""
    SUGGESTED, MATCHED, PAYOUT, DRAFT, IGNORED = 'suggested', 'matched', 'payout', 'draft', 'ignored'
    STATUSES = [(SUGGESTED, 'Possible match'), (MATCHED, 'Matched'), (PAYOUT, 'Stripe payout'),
                (DRAFT, 'Draft to categorise'), (IGNORED, 'Ignored')]

    statement = models.ForeignKey(BankStatement, on_delete=models.CASCADE, related_name='lines')
    bank = models.CharField(max_length=80)
    date = models.DateField()
    description = models.CharField(max_length=300, blank=True)
    amount_usd = models.DecimalField(max_digits=12, decimal_places=2)
    fingerprint = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=10, choices=STATUSES)
    expense = models.ForeignKey(Expense, on_delete=models.SET_NULL, null=True, blank=True, related_name='lines')
    owner_entry = models.ForeignKey(OwnerEntry, on_delete=models.SET_NULL, null=True, blank=True, related_name='lines')
    payout = models.ForeignKey(StripeTransaction, on_delete=models.SET_NULL, null=True, blank=True, related_name='lines')

    objects = BooksQuerySet.as_manager()

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f'{self.date} {self.description[:60]} {self.amount_usd}'

    @property
    def open(self):
        """Still waiting for the owner: a possible match, or its draft / match was deleted since."""
        if self.status == self.SUGGESTED:
            return True
        return self.status in (self.MATCHED, self.DRAFT) and not self.expense_id and not self.owner_entry_id
