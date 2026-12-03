"""Pitch pages (owner, Dec 3, 2026): one public page per prospect with a test event, attnd.app/for/<token>/, that the
owner links from his own pitch email. The page itself is `home/views_pitch.py`; this module owns the link and its
counts. docs/web/prospects.md → Pitch pages.

- **The token** is `secrets.token_urlsafe(18)` (144 random bits, 24 characters): never the event code, the prospect
  id or anything derived from them, so a link can't be guessed or walked. One live link per prospect: `create` returns
  the live one when there is one.
- **Revoke** (`revoke`) sets `revoked_at`; a revoked link stays revoked (a new `create` makes a new token).
- **Expiry**: a link stops working (a friendly 404) when its prospect is dismissed, when every contact with an email
  is marked do not contact (the same rule that refuses a pitch draft), or when the prospect no longer has a test
  event. Nothing is deleted: making the prospect contactable again brings the link back unless it was revoked.
- **Counts** (anonymous, per page): views (the page opened; not bots, not signed-in staff), prototype taps, QR shown,
  CTA clicked. One indexed update each; no visitor identifier, IP or text is stored.

Attnd never emails anyone from here: the owner copies the link into his own email.
"""

import re
import secrets

from django.db.models import F
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

TOKEN_BYTES = 18
TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{20,64}$')
COUNTERS = {'view': 'views', 'tap': 'prototype_taps', 'qr': 'qr_shown', 'cta': 'cta_clicks'}


class CannotLink(Exception):
    pass


def new_token():
    return secrets.token_urlsafe(TOKEN_BYTES)


def url(page):
    from django.conf import settings
    return f'{getattr(settings, "SITE_URL", "https://attnd.app").rstrip("/")}{reverse("home:pitch_page", args=[page.token])}'


def why_expired(prospect):
    """'' when the prospect's page may show, else why not (said on the prospect's card)."""
    if prospect.status == 'dismissed':
        return 'the prospect is dismissed'
    if not prospect.event_id:
        return 'the prospect has no test event'
    contacts = [c for c in prospect.contacts.all() if c.email]
    if contacts and all(c.do_not_contact for c in contacts):
        return 'every contact with an email is do not contact'
    return ''


def live_page(prospect):
    """The prospect's live (not revoked) link, or None. It may still be expired (why_expired)."""
    return prospect.pitch_pages.filter(revoked_at__isnull=True).order_by('-created_at').first()


def find(token):
    """The page and its prospect for a public request, or None when the link is unknown, revoked or expired."""
    from prospects.models import PitchPage
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        return None
    page = (PitchPage.objects.select_related('prospect', 'prospect__event')
            .filter(token=token, revoked_at__isnull=True).first())
    if page is None or why_expired(page.prospect):
        return None
    event = page.prospect.event
    if event is None or event.status != event.STATUS_PUBLISHED:
        return None
    return page


def _log(event, msg, **fields):
    from diagnostics import log
    log.emit('info', event, msg, **fields)


def create(prospect, user):
    """The prospect's live link (made now when there is none). Raises CannotLink with the reason."""
    from prospects.models import PitchPage, ProspectActivity
    why = why_expired(prospect)
    if why:
        raise CannotLink(f'No pitch page: {why}.')
    page = live_page(prospect)
    if page is not None:
        return page, False
    page = PitchPage.objects.create(prospect=prospect, token=new_token(), created_by=user)
    ProspectActivity.objects.create(prospect=prospect, user=user, text='Pitch page link made')
    _log('server.pitch_page.created', f'Pitch page made for prospect {prospect.pk}', prospect_id=prospect.pk,
         page_id=page.pk)
    return page, True


def revoke(prospect, user):
    """Revoke the prospect's live link; returns how many were revoked (0 when there was none)."""
    from prospects.models import ProspectActivity
    pages = list(prospect.pitch_pages.filter(revoked_at__isnull=True))
    if not pages:
        return 0
    now = timezone.now()
    prospect.pitch_pages.filter(pk__in=[p.pk for p in pages]).update(revoked_at=now)
    ProspectActivity.objects.create(prospect=prospect, user=user, text='Pitch page link revoked')
    _log('server.pitch_page.revoked', f'Pitch page revoked for prospect {prospect.pk}', prospect_id=prospect.pk,
         pages=len(pages), views=sum(p.views for p in pages))
    return len(pages)


def count(page, what):
    """Add one to a page's anonymous counter ('view', 'tap', 'qr', 'cta'). Never raises into the request."""
    from prospects.models import PitchPage
    field = COUNTERS.get(what)
    if field is None or page is None:
        return False
    updates = {field: F(field) + 1}
    if what == 'view':
        now = timezone.now()
        updates.update(last_viewed_at=now, first_viewed_at=Coalesce('first_viewed_at', now))
    try:
        PitchPage.objects.filter(pk=page.pk).update(**updates)
    except Exception as exc:
        from diagnostics import log
        log.caught(exc, 'server', where='prospects.pitch_page.count', level='warning')
        return False
    return True


def _ago(when, now=None):
    if when is None:
        return ''
    seconds = max(0, int(((now or timezone.now()) - when).total_seconds()))
    if seconds < 3600:
        minutes = max(1, seconds // 60)
        return f'{minutes} minute{"s" if minutes != 1 else ""} ago'
    if seconds < 86400:
        hours = seconds // 3600
        return f'{hours} hour{"s" if hours != 1 else ""} ago'
    days = seconds // 86400
    return 'yesterday' if days == 1 else f'{days} days ago'


def views_line(page, now=None):
    """'Viewed 3 times, last 2 days ago' / 'Not viewed yet'."""
    if page is None or not page.views:
        return 'Not viewed yet'
    times = 'once' if page.views == 1 else f'{page.views} times'
    return f'Viewed {times}, last {_ago(page.last_viewed_at, now)}'


def summary(prospect):
    """What the console, Ask Attnd and MCP show about the prospect's link (None when it has no test event and never
    had a link)."""
    page = live_page(prospect)
    why = why_expired(prospect)
    if page is None and not prospect.event_id:
        return None
    if page is None:
        return {'live': False, 'url': '', 'why_not': why, 'can_create': not why}
    return {'live': not why, 'url': url(page), 'why_not': why, 'can_create': False,
            'created': page.created_at.isoformat(timespec='minutes'), 'views': page.views,
            'prototype_taps': page.prototype_taps, 'qr_shown': page.qr_shown, 'cta_clicks': page.cta_clicks,
            'first_viewed': page.first_viewed_at.isoformat(timespec='minutes') if page.first_viewed_at else None,
            'last_viewed': page.last_viewed_at.isoformat(timespec='minutes') if page.last_viewed_at else None,
            'views_line': views_line(page)}
