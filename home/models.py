"""The public home page's own records (Nov 21, 2026 onboarding):

- ``PendingImport``: what a visitor typed or attached in the home page's composer before they had an account. Kept in
  the database (bytes like ``IngestJob.upload_data``), referenced from their session; after sign-up / sign-in
  ``home.onboarding.consume`` turns it into their AI import (a demo event they own). Unused ones are purged after a day.
- ``StorySet``: the published "See it work" capture sets (story.json manifests), one current.
- ``HomeMetric``: anonymous counts of the page's own interactions (chip taps, QR views, composer submits) per day; no
  identifier, no text, no IP. "See it work" (/see-it-work/) and the embed widget count here too.
- ``Sandbox``: "See it work"'s remote-control demo (Dec 2, 2026): one visitor's throwaway copy of DEMO for an hour
  (home/sandbox.py), found from a signed cookie; no account, no text from the visitor.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone as dj_tz


class PendingImport(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    text = models.TextField(blank=True)
    urls = models.JSONField(default=list, blank=True)
    upload_name = models.CharField(max_length=256, blank=True)
    upload_type = models.CharField(max_length=128, blank=True)
    upload_data = models.BinaryField(null=True, blank=True)
    time_zone = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(default=dj_tz.now, db_index=True)
    used_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    used_at = models.DateTimeField(null=True, blank=True)
    job_id = models.UUIDField(null=True, blank=True)

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.upload_name or self.text[:40]}'


class HomeMetric(models.Model):
    NAMES = {
        'chip': 'Composer chip tapped',
        'submit': 'Composer submitted',
        'qr_view': 'Gallery QR shown',
        'open_app': 'Gallery Open in Attnd tapped',
        'claim': 'Claim it tapped',
        'gallery_filter': 'Gallery category chosen',
        # See it work (/see-it-work/) and the embed widget (Dec 2, 2026)
        'story_view': 'See it work opened',
        'story_track': 'See it work track chosen',
        'story_step': 'See it work step reached',
        'story_qr': 'See it work QR shown',
        'story_open': 'See it work Open in Attnd tapped',
        'sandbox_created': 'Remote-control demo made',
        'sandbox_action': 'Remote-control button pressed',
        'embed_view': 'Embed widget shown',
        # The clickable prototype on its own page, /see-it-work/try/ (Dec 3, 2026); pitch pages count per page
        # (prospects.PitchPage)
        'try_view': 'Prototype opened',
        'try_tap': 'Prototype tapped',
    }
    day = models.DateField()
    name = models.CharField(max_length=32)
    detail = models.CharField(max_length=64, blank=True)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'name', 'detail'], name='home_metric_once')]

    def __str__(self):
        return f'{self.day} {self.name} {self.detail}: {self.count}'

    @classmethod
    def add(cls, name, detail=''):
        from django.db.models import F
        if name not in cls.NAMES:
            return False
        detail = ''.join(ch for ch in str(detail or '').lower() if ch.isalnum() or ch in '-_')[:64]
        day = dj_tz.now().date()
        row, created = cls.objects.get_or_create(day=day, name=name, detail=detail, defaults={'count': 1})
        if not created:
            cls.objects.filter(pk=row.pk).update(count=F('count') + 1)
        return True


class StorySet(models.Model):
    """One published "See it work" capture set (``manage.py publish_story``, docs/web/see-it-work-story.md): its
    ``story.json`` manifest with the storage URLs. The ``current`` one is what the /see-it-work/ page shows
    (``home.story_manifest.current()``); older rows are the last good sets."""
    name = models.CharField(max_length=64, unique=True)
    manifest = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=dj_tz.now, db_index=True)
    current = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['current'], condition=models.Q(current=True),
                                               name='home_story_set_one_current')]

    def __str__(self):
        return f'{self.name}{" (current)" if self.current else ""}'

class Sandbox(models.Model):
    """One visitor's copy of DEMO for See it work's remote control (home/sandbox.py): a testing-only event owned by
    the sandbox account, joined by their phone as a preview phone (API-026), deleted after an hour."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.OneToOneField('events.Event', on_delete=models.CASCADE, related_name='sandbox')
    created_at = models.DateTimeField(default=dj_tz.now)
    expires_at = models.DateTimeField(db_index=True)
    # Which buttons are on ({"food_truck": true, …}), the moved set's original times, urgent updates sent.
    state = models.JSONField(default=dict, blank=True)
    actions = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'Sandbox {str(self.pk)[:8]} until {self.expires_at:%H:%M}'
