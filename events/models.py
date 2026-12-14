import secrets
import string
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper
from django.utils import timezone as dj_tz


def get_file_path(instance, filename):
    file, ext = filename.split('.')
    simple_uuid = str(uuid.uuid4())[:5]
    return f'{file}_{simple_uuid}.{ext}'


def normalize_coord(value):
    """Store coordinates at 7 decimal places (~1 cm) so float noise never looks like an edit."""
    if value is None or value == '':
        return None
    return Decimal(str(round(float(value), 7)))


class CoordinatesMixin:
    def save(self, *args, **kwargs):
        self.latitude = normalize_coord(self.latitude)
        self.longitude = normalize_coord(self.longitude)
        super().save(*args, **kwargs)


# Tags (API-010): short lowercase labels on locations and schedule items ("live music", "bbq", "kid-friendly").
MAX_TAGS = 8
MAX_TAG_LENGTH = 32


def normalize_tags(values):
    """Lower-case, trimmed, single-spaced, de-duplicated tags (order kept), at most MAX_TAGS of MAX_TAG_LENGTH.

    Accepts a list or a comma-separated string. Anything that isn't text is dropped, so a bad value never
    breaks a save or the bundle."""
    if isinstance(values, str):
        values = values.split(',')
    if not isinstance(values, (list, tuple)):
        return []
    out = []
    for value in values:
        if not isinstance(value, str):
            continue
        tag = ' '.join(value.replace('#', ' ').split()).lower().strip(' .,;:')[:MAX_TAG_LENGTH].strip()
        if tag and tag not in out:
            out.append(tag)
    return out[:MAX_TAGS]



# The JSON CHECK constraint is the kit's (attnd/db.py: diagnostics and the Platform admin use it too).
from attnd.db import json_is  # noqa: E402,F401


def generate_event_code(length: int = 8) -> str:
    """Return a random uppercase alphanumeric code that doesn't already exist."""
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(20):
        code = ''.join(secrets.choice(alphabet) for _ in range(length))
        if not Event.objects.filter(event_code=code).exists():
            return code
    raise RuntimeError('Could not generate a unique event code after 20 attempts.')


class EventQuerySet(models.QuerySet):
    def for_user(self, user, perm='events.change_event'):
        """The events this person has `perm` on (attnd.permissions: their event roles; superusers every event)."""
        from attnd.permissions import EVENT_ROLES
        if not user or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        roles = [r for r, perms in EVENT_ROLES.items() if perm in perms]
        parts = [models.Q(user=user)] if 'owner' in roles else []
        member_roles = [r for r in roles if r != 'owner']
        if member_roles:
            # A subquery instead of a join + DISTINCT: no duplicate rows, so annotations (counts) stay exact.
            parts.append(models.Q(id__in=EventMember.objects.filter(user=user, role__in=member_roles)
                                  .values('event_id')))
        if not parts:
            return self.none()
        q = parts[0]
        for part in parts[1:]:
            q |= part
        return self.filter(q)


class EventOwnedQuerySet(models.QuerySet):
    """Rows that belong to one event (locations, schedule items, notifications)."""

    def for_user(self, user, perm='events.change_event'):
        return self.filter(event__in=Event.objects.for_user(user, perm).values('id'))


class Event(CoordinatesMixin, models.Model):
    STATUS_DRAFT = 'draft'
    STATUS_PUBLISHED = 'published'
    STATUS_ARCHIVED = 'archived'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'),
        (STATUS_PUBLISHED, 'Published'),
        (STATUS_ARCHIVED, 'Archived'),
    ]

    REFRESH_OFF = 'off'
    REFRESH_WATCH = 'watch'
    REFRESH_CHOICES = [
        (REFRESH_OFF, 'Off: only when I ask'),
        (REFRESH_WATCH, 'Watch my website for changes'),
    ]

    UPDATE_REVIEW = 'review'
    UPDATE_MINOR = 'minor'
    UPDATE_AUTO = 'auto'
    UPDATE_MODE_CHOICES = [
        (UPDATE_REVIEW, 'Ask me to review every change'),
        (UPDATE_MINOR, 'Apply small fixes, ask about the rest'),
        (UPDATE_AUTO, 'Apply changes automatically'),
    ]

    name = models.CharField(max_length=256)
    event_code = models.CharField(max_length=16, unique=True)
    description = models.CharField(max_length=2048, blank=True)
    latitude = models.DecimalField(max_digits=24, decimal_places=20, null=True, blank=True)
    longitude = models.DecimalField(max_digits=24, decimal_places=20, null=True, blank=True)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField(null=True, blank=True)
    timezone = models.CharField(max_length=64, default='UTC',
                                help_text='IANA time zone, e.g. America/Chicago')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PUBLISHED)
    paid = models.BooleanField(default=False)
    # Tier (no checkout yet): standard = import/manage the event; studio = Attnd Studio (AI designs the site, flyer
    # and app look; Attnd hosts the site). See studio/ and docs/web/studio-spec.md.
    PLAN_STANDARD = 'standard'
    PLAN_STUDIO = 'studio'
    PLAN_CHOICES = [(PLAN_STANDARD, 'Standard'), (PLAN_STUDIO, 'Studio')]
    plan = models.CharField(max_length=16, choices=PLAN_CHOICES, default=PLAN_STANDARD)
    public = models.BooleanField(default=False, help_text='Listed in nearby search')
    # Staff test copies of prospects' events (prospects/): published (joinable by code / QR) but never listed in
    # nearby search, never website-watched, never brought into Studio automatically. Not part of the API.
    testing_only = models.BooleanField(default=False, help_text='Staff test copy: never listed or watched')
    # Hidden by its organizer or staff (owner, Dec 8, 2026): off Your events, the dashboard, the chat's and MCP's event
    # lists and the pickers until "Show hidden"; its Billing, invoices and receipts stay reachable. Hiding also ends a
    # published event (archived: attendees see it as ended). The way out for an event that can't be deleted because
    # its invoices are kept (platform_admin.models.protect_billing). Not part of the API.
    hidden_at = models.DateTimeField(null=True, blank=True, help_text='Hidden from the organizer\'s event lists')
    # An AI import found no date in its sources (Dec 1, 2026): start_time is only a placeholder (the import's day), so
    # the event stays off every "upcoming" surface (nearby search, the home page's "Happening near you") until someone
    # sets its dates (edit_event / the details form, align_test_event_dates clear it). Not part of the API.
    dates_unknown = models.BooleanField(default=False, help_text='Imported without a date: start is a placeholder')
    # Showcase events (manage.py load_showcase_events, dev only for now): the home page's "See it live" gallery. Kept
    # happening now like DEMO; exempt from the free limit (API-025), never in nearby search, no usage counts.
    showcase = models.BooleanField(default=False, help_text='Home page showcase event (gallery, kept happening now)')
    # A prospect test event staff chose for the home page's "Happening near …" (feature_on_home, owner Dec 1, 2026):
    # shown whatever its start date (the others only within 120 days) while it still qualifies. Not part of the API.
    home_featured = models.BooleanField(
        default=False, help_text='Staff only: a prospect test event shown on the attnd.app home page gallery '
                                 'whatever its start date (feature_on_home)')
    # The city its home page card shows when the address doesn't parse to one (set_home_card_cities, owner Dec 1,
    # 2026); blank = the prospect's city or the parsed address (prospects.gallery.card_city). Not part of the API.
    home_city = models.CharField(
        max_length=60, blank=True, help_text='Staff only: the city on its attnd.app home page card '
                                             '(set_home_card_cities); blank = from the address')
    # The home page gallery's card cover (events/covers.py), only for events with no flyer or place photo of their own:
    # a licensed Wikimedia Commons photo near the venue (credit shown on the card) or an AI-made picture. Never copied
    # from the organizer's website. Not part of the API.
    cover = models.FileField(upload_to=get_file_path, blank=True)
    cover_credit = models.CharField(max_length=300, blank=True)
    cover_source = models.CharField(max_length=16, blank=True)  # wikimedia / ai
    cover_checked_at = models.DateTimeField(null=True, blank=True)
    cover_cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    # API-021: "Plan your day" examples written for this event (events/plan_suggestions.py): {items: [{text, kind}],
    # version: the content_version they were made for, source: ai | fallback, at, cost_usd}. Kept up to date in the
    # background after content changes; the bundle falls back to the deterministic ones when empty or stale.
    plan_suggestions = models.JSONField(default=dict, blank=True)
    # API-035: the short summary of the About text for Home's collapsed About card (events/about_summary.py):
    # {text, hash: of the text it summarises, source: ai | fallback, at, cost_usd}. Made in the background after content
    # changes; the bundle falls back to the text's first sentences when it is empty or for another text.
    about_summary = models.JSONField(default=dict, blank=True)
    flyer = models.FileField(upload_to=get_file_path, blank=True)
    address = models.CharField(max_length=512, blank=True)
    created_at = models.DateTimeField(default=dj_tz.now, editable=False)
    # The owner. Null = unassigned (the owner's account was deleted); site admins can reassign it.
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    # Presentation — organizer overrides only; resolved by events.display
    display_config = models.JSONField(default=dict, blank=True)
    # API-024: the organizer's screen layouts (events/layout.py `clean_config`: {"screens": {screen: {sections,
    # overrides?}}}); screens not listed use the automatic layout.
    layout_config = models.JSONField(default=dict, blank=True)
    # The Live Activity's content choices (events/live_activity.py `clean`; {} = the defaults).
    live_activity = models.JSONField(default=dict, blank=True)
    accent_color = models.CharField(max_length=7, blank=True, help_text='#RRGGBB')
    logo_url = models.URLField(max_length=1024, blank=True)
    # Our own copy of an outside logo_url (attnd/images.py: self-hosted, re-encoded); logo_source_url = the logo_url it
    # was made from, so a changed logo_url is copied again. The API and pages show the copy (images.event_logo_url).
    logo_image = models.FileField(upload_to=get_file_path, blank=True)
    logo_source_url = models.URLField(max_length=1024, blank=True)
    # API-023: the event's colour theme (events/theme.py): {light: {primary, secondary, tertiary}, dark: {…}, source:
    # ai | site | manual | default, made_at, reason}. {} = Attnd's purple. Made by the AI import (events/theme_ai.py),
    # edited in the console (an edit locks it); theme_web / theme_apps switch it on for the website and the apps.
    theme = models.JSONField(default=dict, blank=True)
    theme_web = models.BooleanField(default=True, db_default=True, help_text='Use the custom theme on the website')
    theme_apps = models.BooleanField(default=True, db_default=True, help_text='Use the custom theme in the apps')

    # Sync — bumped on every content change so clients can cheaply detect updates
    content_version = models.PositiveIntegerField(default=1, db_default=1)
    content_updated_at = models.DateTimeField(default=dj_tz.now)

    # AI sources & refresh
    source_urls = models.JSONField(default=list, blank=True)
    source_text = models.TextField(blank=True)
    # New events stay in sync with their website by default (organizers can turn it off).
    refresh_schedule = models.CharField(max_length=16, choices=REFRESH_CHOICES, default=REFRESH_WATCH)
    update_mode = models.CharField(max_length=8, choices=UPDATE_MODE_CHOICES, default=UPDATE_AUTO)
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    sources_checked_at = models.DateTimeField(null=True, blank=True)  # last cheap website check
    locked_fields = models.JSONField(default=list, blank=True,
                                     help_text='Fields edited by a person; AI refreshes will not overwrite them')
    # API-018: details for the apps' on-device assistant (about, FAQ, amenities, policies…), events.context
    context = models.JSONField(default=dict, blank=True)

    objects = EventQuerySet.as_manager()

    # Fields the AI / diff engine manages
    CONTENT_FIELDS = ['name', 'description', 'address', 'latitude', 'longitude',
                      'start_time', 'end_time', 'timezone', 'context']

    def save(self, *args, **kwargs):
        from events.context import EVENT, normalize
        self.context = normalize(EVENT, self.context)
        super().save(*args, **kwargs)

    @property
    def is_live(self):
        return self.status != self.STATUS_DRAFT

    @property
    def indexable(self):
        """Search engines may list its join page: published, public, paid, not a test or showcase event (the sitemap,
        IndexNow and the join page's noindex)."""
        return (self.status == self.STATUS_PUBLISHED and self.public and self.paid and not self.testing_only
                and not self.showcase)

    @property
    def effective_end(self):
        return self.end_time or (self.start_time + timedelta(hours=12))

    @property
    def timing(self):
        """'upcoming', 'now' or 'ended', from the event's start and end."""
        now = dj_tz.now()
        if now < self.start_time:
            return 'upcoming'
        return 'now' if now <= self.effective_end else 'ended'

    def bump_version(self, save=True):
        from events.content import deferring
        if deferring(self.pk):
            return  # an AI import: one bump (and one push) when it's done (events.content.deferred_bumps)
        Event.objects.filter(pk=self.pk).update(
            content_version=models.F('content_version') + 1,
            content_updated_at=dj_tz.now(),
        )
        self.refresh_from_db(fields=['content_version', 'content_updated_at'])
        from events import push
        push.content_changed(self.pk)  # apps in the background update too (debounced silent push)

    @property
    def auto_accept_minor(self):
        return self.update_mode in (self.UPDATE_MINOR, self.UPDATE_AUTO)

    def index_changed(self, before=None):
        """After a save: queue the join page for IndexNow (attnd/indexnow.py) when it is (or was) meant to be found."""
        from django.conf import settings
        from django.urls import reverse

        from attnd import indexnow
        was = bool(before) and (before.get('status') == self.STATUS_PUBLISHED and before.get('public')
                                and before.get('paid') and not self.testing_only and not self.showcase)
        if self.indexable or was:
            indexnow.queue(settings.SITE_URL.rstrip('/') + reverse('join:join_event', args=[self.event_code]))

    def role_for(self, user):
        """'owner', 'admin', 'contributor' or None. Site admins act as owners of every event."""
        if not user or not user.is_authenticated:
            return None
        if user.is_superuser or (self.user_id is not None and self.user_id == user.id):
            return 'owner'
        member = self.members.filter(user=user).only('role').first()
        return member.role if member else None

    def can_edit(self, user):
        """Everyone on the team edits content (attnd.permissions: events.change_event on this event)."""
        return bool(user) and user.has_perm('events.change_event', self)

    def can_manage_team(self, user):
        """The owner and event admins add and remove people, and change event-wide settings (events.manage_event)."""
        return bool(user) and user.has_perm('events.manage_event', self)

    class Meta:
        # attnd/permissions.py: event roles answer the object ones, platform roles (Groups) the others.
        permissions = [
            ('manage_event', 'Manage an event: status, listing, sources, team, upgrade requests'),
            ('transfer_event', 'Transfer an event to another owner'),
            ('mark_event_paid', 'Mark events paid (going live)'),
            ('assign_event_owner', 'Give an unassigned event an owner'),
            ('view_all_usage', 'See usage across every event'),
            ('view_showcase', 'See the showcase and demo events'),
        ]
        indexes = [
            # events.apis.nearby_events: listed, published events in a start-time window (then a lat/lng box).
            models.Index(fields=['start_time', 'latitude', 'longitude'], name='event_nearby_idx',
                         condition=Q(public=True, status='published')),
            # `event_code__iexact` / `name__iexact` (lookup, /join/, /p/, the DEMO checks) compare UPPER(…).
            models.Index(Upper('event_code'), name='event_code_upper_idx'),
            models.Index(Upper('name'), name='event_name_upper_idx'),
        ]
        constraints = [
            *(json_is(f, 'object') for f in ('display_config', 'layout_config', 'live_activity', 'theme',
                                             'plan_suggestions', 'about_summary', 'context')),
            *(json_is(f, 'array') for f in ('source_urls', 'locked_fields')),
        ]

    def __str__(self):
        return self.name


def event_of(obj):
    """The event an object belongs to (an Event, or anything with .event / .site.event), else None: the object
    permissions of attnd.permissions ask it through their `event_of` provider (events/apps.py)."""
    if isinstance(obj, Event):
        return obj
    event = getattr(obj, 'event', None)
    if isinstance(event, Event):
        return event
    site = getattr(obj, 'site', None)
    if site is not None and isinstance(getattr(site, 'event', None), Event):
        return site.event
    return None


class Location(CoordinatesMixin, models.Model):
    objects = EventOwnedQuerySet.as_manager()
    name = models.CharField(max_length=256)
    snippet = models.CharField(max_length=200, blank=True)
    description = models.CharField(max_length=1024, blank=True)
    website = models.URLField(max_length=1024, null=True, blank=True)
    image = models.ImageField(upload_to=get_file_path, blank=True, null=True)
    image_url = models.URLField(max_length=1024, blank=True, null=True)
    # Place images found automatically (stage D, events/place_images.py): where it came from, the credit and licence
    # (Wikimedia), when. `image_auto` = the current image was found by Attnd (an organizer's image never is);
    # `image_never_refetch` = the organizer removed a found one (never look again).
    image_auto = models.BooleanField(default=False)
    image_source_url = models.URLField(max_length=1024, blank=True)
    # Google's place id for this location (attnd/google.py; their terms allow keeping place ids indefinitely), '' =
    # looked up and nothing found; google_place_key = the name + address it was looked up for (changed → look again).
    google_place_id = models.CharField(max_length=300, blank=True)
    google_place_key = models.CharField(max_length=32, blank=True)
    image_credit = models.CharField(max_length=300, blank=True)  # API-022: in the bundle
    image_license = models.CharField(max_length=120, blank=True)
    image_fetched_at = models.DateTimeField(null=True, blank=True)
    image_never_refetch = models.BooleanField(default=False)
    # Batch 7 (owner: OK): no free photo found → show the place's first Google Places photo, fetched live per view
    # through /img/places/<id>/ (never stored here; Google's terms). Only the flag and the place id are kept.
    google_photo = models.BooleanField(default=False)
    latitude = models.DecimalField(max_digits=24, decimal_places=20, null=True, blank=True)
    longitude = models.DecimalField(max_digits=24, decimal_places=20, null=True, blank=True)
    address = models.CharField(max_length=512, blank=True)
    category = models.CharField(max_length=64, blank=True,
                                help_text='e.g. Stage, Food, Vendor, Restroom')
    tags = models.JSONField(default=list, blank=True)  # API-010, normalize_tags
    context = models.JSONField(default=dict, blank=True)  # API-018, events.context
    sort_order = models.IntegerField(default=0)
    hidden = models.BooleanField(default=False)
    locked_fields = models.JSONField(default=list, blank=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)  # who created it
    event = models.ForeignKey(Event, on_delete=models.CASCADE, db_index=False)  # (event, sort_order) covers it

    CONTENT_FIELDS = ['name', 'snippet', 'description', 'website', 'image_url', 'google_photo',
                      'address', 'latitude', 'longitude', 'category', 'tags', 'context']

    class Meta:
        # Every list is one event's locations in the organizer's order.
        indexes = [models.Index(fields=['event', 'sort_order'], name='location_event_order')]
        constraints = [json_is('tags', 'array'), json_is('context', 'object'), json_is('locked_fields', 'array')]
        ordering = ['sort_order', 'name']

    def save(self, *args, **kwargs):
        from events.context import LOCATION, normalize
        self.tags = normalize_tags(self.tags)
        self.context = normalize(LOCATION, self.context)
        super().save(*args, **kwargs)

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None

    @property
    def resolved_image_url(self):
        if self.image:
            return self.image.url
        if self.image_url:
            return self.image_url
        if self.google_photo and self.google_place_id:
            from django.urls import reverse
            return reverse('place_photo', args=[self.pk])  # a live Google photo (events/views_photos.py)
        return None

    def __str__(self):
        return self.name


class ScheduledItem(models.Model):
    objects = EventOwnedQuerySet.as_manager()
    name = models.CharField(max_length=256)
    description = models.CharField(max_length=1024, blank=True)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField(null=True, blank=True)
    # (location, start_time) and (event, start_time) cover the plain FK indexes.
    location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, db_index=False)
    tags = models.JSONField(default=list, blank=True)
    context = models.JSONField(default=dict, blank=True)  # API-018, events.context
    # API-030: Apple Music links per performer, keyed by the normalised name (events/music.py; not content).
    music = models.JSONField(default=dict, blank=True)
    hidden = models.BooleanField(default=False)
    locked_fields = models.JSONField(default=list, blank=True)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, db_index=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)  # who created it

    CONTENT_FIELDS = ['name', 'description', 'start_time', 'end_time', 'location', 'tags', 'context']

    def save(self, *args, **kwargs):
        from events.context import ITEM, normalize
        self.tags = normalize_tags(self.tags)
        self.context = normalize(ITEM, self.context)
        super().save(*args, **kwargs)

    class Meta:
        indexes = [
            models.Index(fields=['event', 'start_time']),
            models.Index(fields=['location', 'start_time']),
        ]
        constraints = [json_is('tags', 'array'), json_is('context', 'object'), json_is('music', 'object'),
                       json_is('locked_fields', 'array')]
        ordering = ['start_time']

    def __str__(self):
        return f'{self.name} @ {self.location.name if self.location else "—"}'


# Scheduled notifications go out from `run_scheduled_tasks`, which Heroku Scheduler runs every
# 10 minutes, so scheduled send times must sit on a 10-minute mark (:00, :10, :20 …).
SEND_SLOT_MINUTES = 10


def next_send_slot(after=None):
    """The first 10-minute mark at or after `after` (default: now)."""
    after = after or dj_tz.now()
    slot = after.replace(second=0, microsecond=0)
    if after.second or after.microsecond or slot.minute % SEND_SLOT_MINUTES:
        slot += timedelta(minutes=SEND_SLOT_MINUTES - slot.minute % SEND_SLOT_MINUTES)
    return slot


def is_send_slot(value):
    local = dj_tz.localtime(value) if dj_tz.is_aware(value) else value
    return local.minute % SEND_SLOT_MINUTES == 0 and local.second == 0 and local.microsecond == 0


class Notification(models.Model):
    objects = EventOwnedQuerySet.as_manager()
    PRIORITY_NORMAL = 'normal'
    PRIORITY_URGENT = 'urgent'  # API-011: to every device in the event, right away, and on Live Activities
    PRIORITY_CHOICES = [(PRIORITY_NORMAL, 'Normal'), (PRIORITY_URGENT, 'Urgent')]

    title = models.CharField(max_length=60)
    body = models.CharField(max_length=256)
    send_time = models.DateTimeField()
    sent = models.BooleanField(default=False)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_count = models.PositiveIntegerField(default=0, db_default=0)
    failed_count = models.PositiveIntegerField(default=0, db_default=0)
    priority = models.CharField(max_length=8, choices=PRIORITY_CHOICES, default=PRIORITY_NORMAL)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)  # who created it
    event = models.ForeignKey(Event, on_delete=models.CASCADE, db_index=False)  # (event, send_time) covers it

    class Meta:
        indexes = [
            models.Index(fields=['event', 'send_time'], name='notification_event_time'),
            # run_scheduled_tasks: the scheduled ones that are due, across every event.
            models.Index(fields=['send_time'], name='notification_due', condition=Q(sent=False)),
        ]

    @property
    def is_urgent(self):
        return self.priority == self.PRIORITY_URGENT

    def clean(self):
        # "Send now" sends immediately and skips this; only scheduled sends are restricted.
        if not self.sent and self.send_time and not is_send_slot(self.send_time):
            from django.core.exceptions import ValidationError
            raise ValidationError({'send_time': f'Pick a time on a {SEND_SLOT_MINUTES}-minute mark '
                                                f'(e.g. 6:00, 6:10, 6:20) — that is when scheduled updates go out.'})

    def __str__(self):
        return self.title


# Devices whose id starts with this are automated tests (live integration suites, CI keys: API-008).
# They are left out of organizer audience counts, usage counters and pushes.
CI_DEVICE_PREFIX = 'ci-'


def is_ci_device(device_id):
    return str(device_id or '').startswith(CI_DEVICE_PREFIX)


class EventJoin(models.Model):
    """API-025: each device that ever joined an event, once (the free limit counts these; a device that left and
    comes back is still one of them, so a rejoin is always allowed)."""
    event = models.ForeignKey('Event', on_delete=models.CASCADE, related_name='joins', db_index=False)
    device_id = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['event', 'device_id'], name='event_join_once')]


class DeviceQuerySet(models.QuerySet):
    def real(self):
        """Devices of real people: without the automated test devices (``ci-…`` ids)."""
        return self.exclude(id__startswith=CI_DEVICE_PREFIX)

    def attendees(self):
        """Real devices of attendees: without CI devices and the organizers' preview phones (API-026)."""
        return self.real().filter(preview_by__isnull=True, preview_until__isnull=True)

    def previews(self, now=None):
        """Preview phones whose preview hasn't expired (API-026)."""
        from django.utils import timezone
        return self.filter(preview_until__gt=now or timezone.now())


class Device(models.Model):
    id = models.CharField(max_length=128, primary_key=True)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, null=True, blank=True)
    subscribed = models.BooleanField(default=True)
    platform = models.CharField(max_length=12)
    push_token = models.CharField(max_length=512, blank=True)
    # API-011: ActivityKit push token (hex) of the iOS Live Activity for the joined event. Cleared on leave, on
    # joining another event and when APNs reports it invalid.
    live_activity_token = models.CharField(max_length=512, blank=True)
    # API-019: the iOS App Clip (its own bundle id, so its pushes need the clip's APNs topic). Set from the
    # `app_clip` boolean in join/ and devices/ bodies; a body without it keeps the stored value.
    app_clip = models.BooleanField(default=False)
    app_version = models.CharField(max_length=32, blank=True)
    # The build number (iOS CFBundleVersion, read from the request's User-Agent: `Attnd/44 CFNetwork/…`; Android sends
    # none yet) and the layout catalogue version from X-Attnd-Sections (API-024). Written with last_seen, only when
    # they change (events/client_info.py, docs/web/platform-and-billing.md → App versions).
    build = models.CharField(max_length=32, blank=True)
    sections = models.PositiveSmallIntegerField(null=True, blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    # Newest API version this device has called (1 = legacy app builds). Used to decide when an old
    # API version can be retired: see API_CHANGES.md and `manage.py api_usage`.
    api_version = models.PositiveSmallIntegerField(null=True, blank=True)
    joined_at = models.DateTimeField(null=True, blank=True)
    # API-026: the organizer's preview phone (joined with a preview_token from the console). Not an attendee: not
    # counted, no free spot, no random wait; may hold the changes long-poll until preview_until.
    preview_until = models.DateTimeField(null=True, blank=True)
    preview_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # The content_version of the last bundle this device fetched ("Updated on 31 of 37 phones").
    last_version = models.PositiveIntegerField(null=True, blank=True)

    objects = DeviceQuerySet.as_manager()

    class Meta:
        # The FK's own index serves per-event counts; preview phones are a handful, so a partial index finds the
        # live ones (bundle/, changes/, the QR card) without reading every attendee row.
        indexes = [models.Index(fields=['event', 'preview_until'], name='device_preview',
                                condition=Q(preview_until__isnull=False)),
                   # active devices in a window (the usage page, the daily version snapshot, the deprecation check)
                   models.Index(fields=['last_seen'], name='device_last_seen')]

    def __str__(self):
        return f'{self.event} - {self.id} - {self.subscribed}'


class EventMember(models.Model):
    """People who help run an event. The owner (Event.user) is not a member.

    - admin: everything the owner can do except deleting the event or transferring it
    - contributor: edits content (details, locations, schedule, notifications, AI updates)
    """
    ROLE_ADMIN = 'admin'
    ROLE_CONTRIBUTOR = 'contributor'
    ROLE_EDITOR = ROLE_CONTRIBUTOR  # old name
    ROLE_CHOICES = [(ROLE_ADMIN, 'Admin'), (ROLE_CONTRIBUTOR, 'Contributor')]
    ROLE_CHOICES_DICT = dict(ROLE_CHOICES)

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='members', db_index=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='event_memberships')
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_CONTRIBUTOR)
    created_at = models.DateTimeField(default=dj_tz.now)

    class Meta:
        unique_together = [('event', 'user')]

    def __str__(self):
        return f'{self.user} → {self.event}'


class EventRevision(models.Model):
    """A full snapshot of an event's content, taken before every bulk change, for rollback."""
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='revisions')
    content_version = models.PositiveIntegerField()
    snapshot = models.JSONField()
    summary = models.CharField(max_length=256, blank=True)
    created_at = models.DateTimeField(default=dj_tz.now)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.event} v{self.content_version}: {self.summary}'


class PublishedBundle(models.Model):
    """What attendees see (batch 6 §4): the event's content as of its last Publish. The database rows are the draft
    the console edits (preview phones see it live); `events/drafts.py` publishes, diffs and discards."""
    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name='published')
    # The content_version attendees get (publish, and changes that bypass the draft: notifications, status).
    version = models.PositiveIntegerField()
    source = models.JSONField()  # content.snapshot + the app look, for the diff and Discard
    bundles = models.JSONField()  # {"<X-Attnd-Sections>": bundle} built at publish time
    published_at = models.DateTimeField(default=dj_tz.now)
    published_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return f'{self.event} published v{self.version}'


class EventInvite(models.Model):
    """A team invitation for an email with no account yet. It becomes an EventMember when someone
    signs up or signs in with that email (console.accounts.claim_invites)."""
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='invites', db_index=False)
    email = models.EmailField()
    ROLE_OWNER = 'owner'  # a prospect handover (prospects/handover.py): the event becomes theirs
    role = models.CharField(max_length=16, choices=EventMember.ROLE_CHOICES + [(ROLE_OWNER, 'Owner')],
                            default=EventMember.ROLE_CONTRIBUTOR)
    invited_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(default=dj_tz.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['event', 'email'], name='invite_unique_email')]

    def __str__(self):
        return f'{self.email} → {self.event}'


def events_for_user(user):
    """Events the user owns or is a member of. Superusers see everything. (= Event.objects.for_user(user))"""
    return Event.objects.for_user(user)


class UsageCount(models.Model):
    """Anonymous usage totals per 5 minutes (API-005).

    Apps report how often features were used. The server keeps only these counters: no device ID,
    IP address or anything that identifies a person is ever stored with them. `event` is null for
    app-wide counts that happen outside an event (new app installs).
    """
    event = models.ForeignKey(Event, on_delete=models.CASCADE, null=True, blank=True, related_name='usage',
                              db_index=False)  # usage_bucket_unique and (event, bucket) start with it
    bucket = models.DateTimeField()  # UTC, start of the 5-minute window
    metric = models.CharField(max_length=32)
    detail = models.CharField(max_length=32, blank=True)  # a tab name, or a location / schedule item / notification id
    platform = models.CharField(max_length=12, blank=True)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['event', 'bucket', 'metric', 'detail', 'platform'], name='usage_bucket_unique',
                                    nulls_distinct=False),
        ]
        indexes = [models.Index(fields=['event', 'bucket']), models.Index(fields=['bucket'])]

    def __str__(self):
        return f'{self.event_id} {self.bucket:%Y-%m-%d %H:%M} {self.metric}:{self.detail} {self.platform} = {self.count}'


class PlaceImageAttempt(models.Model):
    """One look for a place image (stage D, events/place_images.py): what was tried, what came of it, what it cost
    (the daily cap sums these)."""
    location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    source = models.CharField(max_length=24, blank=True)  # event_page / venue / wikimedia
    result = models.CharField(max_length=16)  # found / none / error / skipped
    cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    detail = models.CharField(max_length=500, blank=True)

    def __str__(self):
        return f'{self.location_id}: {self.result} ({self.source})'


class DeviceVersionDay(models.Model):
    """Active devices per UTC day, platform, App / App Clip and app version (the Platform usage page's version share
    chart). Written by the scheduler from Device.last_seen (events/versions.py `snapshot`), kept VERSION_DAYS_KEPT days.
    Counts only: no device id."""
    day = models.DateField()
    platform = models.CharField(max_length=12, blank=True)
    app_clip = models.BooleanField(default=False)
    app_version = models.CharField(max_length=32, blank=True)
    devices = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'platform', 'app_clip', 'app_version'],
                                               name='device_version_day_unique')]

    def __str__(self):
        return f'{self.day} {self.platform} {"clip " if self.app_clip else ""}{self.app_version} = {self.devices}'


class ApiRequestDay(models.Model):
    """Exact /api/v2/ request counts per UTC day, method, route (the URL pattern, ids as {id}), platform and app
    version: what the deprecation check reads. Counted in memory per process and added with one upsert a minute
    (events/request_counts.py), kept VERSION_DAYS_KEPT days. Counts only: no device id."""
    day = models.DateField()
    method = models.CharField(max_length=8)
    route = models.CharField(max_length=160)
    platform = models.CharField(max_length=12, blank=True)
    app_version = models.CharField(max_length=32, blank=True)
    count = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'method', 'route', 'platform', 'app_version'],
                                               name='api_request_day_unique')]
        indexes = [models.Index(fields=['route', 'day'], name='api_request_day_route')]

    def __str__(self):
        return f'{self.day} {self.method} {self.route} {self.platform} {self.app_version} = {self.count}'
