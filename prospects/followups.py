"""Follow-ups (owner, Nov 30, 2026): one next follow-up date (and a short note) per prospect, so the sales agent
(Claude over MCP, drafting from Gmail) knows whom to chase today.

* `log_pitch` with status sent sets it: the pitch's day + 4 days after the first sent pitch, + 10 days after the
  second, none after a third.
* Replied, declined or bounced clears it; so does a prospect with no contactable email left (do not contact).
* Staff set or clear it by hand (`set_prospect_follow_up`).
* `due(user)` lists the prospects due today or overdue (today in the Prospects region's time zone).
"""

import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

FIRST_DAYS, SECOND_DAYS = 4, 10
logger = logging.getLogger(__name__)


def today():
    from prospects.models import ProspectSettings
    try:
        zone = ZoneInfo(ProspectSettings.load().timezone)
    except Exception:
        logger.warning('Prospect settings have a bad time zone; using the server\'s')
        zone = timezone.get_current_timezone()
    return timezone.now().astimezone(zone).date()


def contactable(prospect):
    return any(c.email and not c.do_not_contact for c in prospect.contacts.all())


def set_follow_up(prospect, day, note='', user=None, activity=True):
    """Set (day) or clear (None) the prospect's next follow-up; an activity line when it changes."""
    from prospects.models import ProspectActivity
    note = (note or '')[:200] if day else ''
    if (prospect.next_follow_up, prospect.follow_up_note) == (day, note):
        return False
    prospect.next_follow_up, prospect.follow_up_note = day, note
    prospect.save(update_fields=['next_follow_up', 'follow_up_note', 'updated_at'])
    if activity:
        text = f'Follow up on {day:%b %-d}' + (f': {note}' if note else '') if day else 'Follow-up cleared'
        ProspectActivity.objects.create(prospect=prospect, user=user, text=text[:512])
    return True


def after_pitch(draft, user=None):
    """log_pitch's rule: what a pitch's new status means for its prospect's next follow-up."""
    from prospects.models import PitchDraft
    prospect = draft.prospect
    if draft.status in (PitchDraft.REPLIED, PitchDraft.DECLINED, PitchDraft.BOUNCED) or not contactable(prospect):
        return set_follow_up(prospect, None, user=user)
    if draft.status != PitchDraft.SENT:
        return False
    sent = prospect.pitch_drafts.filter(status=PitchDraft.SENT).count()
    base = timezone.localtime(draft.status_at).date() if draft.status_at else today()
    if sent == 1:
        return set_follow_up(prospect, base + timedelta(days=FIRST_DAYS), f'No reply to the pitch to {draft.to}', user)
    if sent == 2:
        return set_follow_up(prospect, base + timedelta(days=SECOND_DAYS),
                             f'Second pitch to {draft.to}: last follow-up', user)
    return set_follow_up(prospect, None, user=user)


def after_do_not_contact(prospect, user=None):
    """No one left to write to: nothing to follow up."""
    if prospect.next_follow_up and not contactable(prospect):
        set_follow_up(prospect, None, user=user)


def due(user, limit=100):
    """Prospects whose follow-up is due today or overdue (staff only), oldest first."""
    from prospects.models import Prospect
    if not user.has_perm('prospects.view_prospect'):
        raise PermissionError('Prospects are for staff only.')
    day = today()
    qs = (Prospect.objects.filter(next_follow_up__lte=day).exclude(status__in=['lost', 'dismissed'])
          .select_related('event').prefetch_related('contacts', 'pitch_drafts').order_by('next_follow_up', 'name'))
    out = []
    for p in qs[:max(1, min(limit, 200))]:
        last = next((d for d in p.pitch_drafts.all() if d.status != 'draft'), None)
        out.append({'pk': p.pk, 'name': p.name, 'organizer': p.organizer, 'organization': p.organization,
                    'status': p.status, 'due': p.next_follow_up.isoformat(), 'days_overdue': (day - p.next_follow_up).days,
                    'note': p.follow_up_note, 'test_event': p.event.event_code if p.event_id else None,
                    'viewed': p.view_count, 'last_viewed': _iso(p.last_viewed_at),
                    'last_pitch': {'id': last.pk, 'to': last.to, 'status': last.status,
                                   'date': (last.status_at or last.created_at).date().isoformat()} if last else None,
                    'can_contact': contactable(p)})
    return {'today': day.isoformat(), 'count': len(out), 'due': out,
            'note': 'Check list_do_not_contact before writing; log what you send with log_pitch.'}


def _iso(dt):
    return dt.isoformat(timespec='minutes') if dt else None
