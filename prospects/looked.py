""""The organizer looked" (owner, Nov 30, 2026): when a prospect's testing-only event is opened, the prospect
records first / last viewed and a count, so the sales agent sees who tried the test event after a pitch.

What counts is what the server already records per event: a join link / QR / App Clip page open (`join/views.py`,
UsageCount link_open: not bots or the `attnd-ci` tests) and an app join (`events/apis.register_device`, UsageCount
join: not CI devices). Left out where we can tell: signed-in staff opening the join page, and preview phones
(the organizer's own "live on your phone" devices). Only testing-only events are looked up (one attribute check;
an indexed update when it is one), so other events pay nothing.
"""

import logging

from django.db.models import F
from django.db.models.functions import Coalesce
from django.utils import timezone

logger = logging.getLogger(__name__)


def on_event_opened(sender, event, request=None, device=None, **kwargs):
    """events.hooks.event_opened: the join page (join/views.py) or an app join (events.apis.register_device)."""
    note_open(event, request=request, device=device)


def note_open(event, request=None, device=None):
    """Count one open of a prospect test event. Never raises into the request that opened it."""
    if event is None or not getattr(event, 'testing_only', False):
        return 0
    user = getattr(request, 'user', None) if request is not None else None
    if user is not None and getattr(user, 'is_authenticated', False) and (
            user.is_staff or user.has_perm('prospects.view_prospect')):
        return 0
    if device is not None and (device.preview_by_id or device.preview_until):
        return 0
    from prospects.models import Prospect
    now = timezone.now()
    try:
        counted = Prospect.objects.filter(event_id=event.pk).update(
            view_count=F('view_count') + 1, last_viewed_at=now, first_viewed_at=Coalesce('first_viewed_at', now))
    except Exception:
        logger.exception('Could not count a test event open')
        return 0
    if counted:  # the staff alert (kind `pitch`): once a day per prospect
        from prospects import pitch_page
        for prospect in Prospect.objects.filter(event_id=event.pk).select_related('event')[:3]:
            pitch_page.alert_opened(prospect, 'test_event', device=device)
    return counted
