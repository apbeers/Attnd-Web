"""Copies of outside images in our own storage for the event's own rows (owner, Nov 21, 2026): a location's outside
``image_url`` becomes ``Location.image`` and an outside ``Event.logo_url`` becomes ``Event.logo_image``, through
``attnd.images.self_host`` (the SSRF-guarded fetch, Pillow re-encode). Google Places photo links are never copied
(their terms): they are dropped and the place-image finder (events/place_images.py) looks for another. Run after a save
(events/signals.py, ``IMAGE_SELF_HOST_ON_SAVE``) and by ``manage.py self_host_images``.
"""

import hashlib
import logging

from django.conf import settings

from attnd.images import is_google_places_photo, is_ours, self_host

logger = logging.getLogger(__name__)


def host_location(location):
    """Copy a location's outside ``image_url`` into ``Location.image``; drop Google Places photo links. Returns
    'hosted', 'dropped', 'failed' or 'skipped'."""
    from django.core.files.base import ContentFile
    url = location.image_url or ''
    if not url or location.image or is_ours(url):
        return 'skipped'
    if is_google_places_photo(url):
        location.image_url = None
        location.save(update_fields=['image_url'])
        from events import place_images
        if place_images.enabled():
            place_images.schedule(location.pk)
        return 'dropped'
    jpeg = self_host(url)
    if jpeg is None:
        return 'failed'
    digest = hashlib.sha256(jpeg).hexdigest()[:12]
    location.image.save(f'place-{location.pk}-{digest}.jpg', ContentFile(jpeg), save=False)
    location.image_source_url = location.image_source_url or url[:1024]
    location.image_url = None
    location.save(update_fields=['image', 'image_source_url', 'image_url'])
    return 'hosted'


def host_event_logo(event):
    """Copy an outside ``Event.logo_url`` into ``Event.logo_image`` (``logo_url`` keeps the source)."""
    from django.core.files.base import ContentFile
    url = event.logo_url or ''
    if not url or is_ours(url) or is_google_places_photo(url):
        return 'skipped'
    if event.logo_image and event.logo_source_url == url:
        return 'skipped'
    jpeg = self_host(url, max_side=1024)
    if jpeg is None:
        return 'failed'
    digest = hashlib.sha256(jpeg).hexdigest()[:12]
    event.logo_image.save(f'logo-{event.pk}-{digest}.jpg', ContentFile(jpeg), save=False)
    event.logo_source_url = url[:1024]
    event.save(update_fields=['logo_image', 'logo_source_url'])
    return 'hosted'


def schedule_location(location_id):
    _later(lambda: _run_location(location_id))


def schedule_event_logo(event_id):
    _later(lambda: _run_logo(event_id))


def _run_location(location_id):
    from events.models import Location
    loc = Location.objects.filter(pk=location_id).first()
    if loc is not None:
        host_location(loc)


def _run_logo(event_id):
    from events.models import Event
    event = Event.objects.filter(pk=event_id).first()
    if event is not None:
        host_event_logo(event)


def _later(fn):
    if not getattr(settings, 'IMAGE_SELF_HOST_ON_SAVE', False):
        return
    import threading

    from django.db import connection, transaction

    def run():
        try:
            fn()
        except Exception:
            logger.exception('Self-hosting an image failed')
        finally:
            connection.close()  # back to the pool: a thread that ends holding it never returns it
    transaction.on_commit(lambda: threading.Thread(target=run, daemon=True, name='self-host-image').start())
