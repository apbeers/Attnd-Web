"""Post-event recap drafts (owner, Nov 30, 2026): after an event ends, an email to its owner / organizer with the
real numbers from the usage data (events/usage_summary.py: anonymous counts only), a next-year line (copy or roll over the
event) and the Attnd Studio offer. Stored as a `RecapDraft` and returned as text for the person (or Claude in their
Gmail) to send; Attnd never sends it.

Who it goes to: the event's owner, unless the owner is staff (a test event still with us), then the first
contactable prospect contact. Refused while the event hasn't ended and for any address on the do-not-contact list.
It carries the same promotional marking and opt-out as a pitch (prospects/pitch.py), the mailing address only when
settings.LEGAL_ADDRESS is set.
"""

import logging
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone


logger = logging.getLogger(__name__)


class CannotDraft(Exception):
    pass


def _plural(n, word):
    return f'{n:,} {word}{"" if n == 1 else "s"}'


def numbers(event):
    """The recap's numbers, from what the server already counts."""
    from events.usage_summary import event_usage
    from events.models import Device, Notification
    try:
        tz = ZoneInfo(event.timezone or 'UTC')
    except Exception:
        logger.warning('Event %s has an unknown time zone; the recap uses UTC', event.pk)
        tz = ZoneInfo('UTC')
    u = event_usage(event, tz)
    sent = Notification.objects.filter(event=event, sent=True)
    notes = sent.aggregate(n=Count('id'), urgent=Count('id', filter=Q(priority=Notification.PRIORITY_URGENT)),
                           delivered=Sum('delivered_count'))
    devices = Device.objects.attendees().filter(event=event)
    return {
        'phones_joined': u['joins'],
        'link_opens': u['link_opens']['total'],
        'app_opens': u['opens'],
        'interactions': u['interactions'],
        'searches': u['searches'],
        'likes': u['net_hearts'],
        'notifications_sent': notes['n'] or 0,
        'urgent_sent': notes['urgent'] or 0,
        'notifications_delivered': notes['delivered'] or 0,
        'notification_opens': u['notification_opens'],
        'push_reach_now': devices.filter(subscribed=True).exclude(push_token='').count(),
        'most_liked': [r['name'] for r in (u['hearted_locations'] + u['hearted_items'])
                       if r['count'] > 0][:3],
        'most_viewed': [r['name'] for r in (u['top_locations'][:2] + u['top_items'][:2])][:3],
        'busiest': f'{u["busiest"]["hour"]:%A %-I %p}' if u['busiest'] else '',
    }


def recipient(event, to=''):
    """(email, first name) to write to."""
    from prospects.models import ProspectContact
    if to:
        return to.strip().lower(), ''
    owner = event.user
    if owner is not None and not owner.is_staff and not owner.is_superuser and owner.email:
        return owner.email.lower(), (owner.first_name or '').strip()
    for prospect in event.prospects.all():
        for c in prospect.contacts.order_by('id'):
            if c.email and not c.do_not_contact and not ProspectContact.objects.filter(
                    email__iexact=c.email, do_not_contact=True).exists():
                return c.email.lower(), (c.name or '').split(' ')[0]
    return '', ''


def _list(names):
    names = [f'“{n}”' for n in names]
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


def draft(event, user, to='', sender_name=''):
    """Make and store a RecapDraft. Raises CannotDraft with the reason."""
    from prospects.models import ProspectContact, RecapDraft
    from prospects.pitch import address_lines, footer
    if timezone.now() < event.effective_end:
        raise CannotDraft(f'“{event.name}” hasn’t ended yet. Draft the recap after it ends.')
    email, first = recipient(event, to)
    if email and ProspectContact.objects.filter(email__iexact=email, do_not_contact=True).exists():
        raise CannotDraft(f'{email} is on the do-not-contact list. No draft was made.')
    n = numbers(event)
    sender = (sender_name or user.get_full_name() or 'The Attnd team').strip()[:80]
    lines = []
    if n['phones_joined']:
        lines.append(f'• {_plural(n["phones_joined"], "phone")} joined {event.name} in the app'
                     + (f' ({_plural(n["link_opens"], "QR code / link open")})' if n['link_opens'] else '') + '.')
    elif n['link_opens']:
        lines.append(f'• The QR code / join link was opened {_plural(n["link_opens"], "time")}.')
    if n['interactions']:
        lines.append(f'• Attendees used the app {n["interactions"]:,} times (map, schedule, searches, likes)'
                     + (f', busiest on {n["busiest"]}' if n['busiest'] else '') + '.')
    if n['most_liked']:
        lines.append(f'• Most liked: {_list(n["most_liked"])}.')
    elif n['most_viewed']:
        lines.append(f'• Most viewed: {_list(n["most_viewed"])}.')
    if n['notifications_sent']:
        text = f'• You sent {_plural(n["notifications_sent"], "notification")}'
        if n['urgent_sent']:
            text += f' ({n["urgent_sent"]} urgent)'
        if n['notifications_delivered']:
            text += f', delivered {n["notifications_delivered"]:,} times'
        if n['notification_opens']:
            text += f' and opened {n["notification_opens"]:,} times'
        lines.append(text + '.')
    if not lines:
        lines.append('• The app was ready for your attendees; next time, share the QR code early (signs, posts, '
                     'the website) so more people join.')
    subject = f'{event.name}: how your attendees used the app'[:200]
    body = '\n'.join([
        f'Hi {first or "there"},',
        '',
        f'Thanks for running {event.name} with Attnd. Here’s how it went in the app:',
        '',
        *lines,
        '',
        'Doing it again next year? I can copy this year’s event to next year’s dates in a minute (places, schedule '
        'and details carried over), so you only change what’s new.',
        '',
        'And if you’d like a website to go with it, Attnd Studio designs one from the same details and keeps it in '
        'step with the app. Happy to show you.',
        '',
        sender,
        f'Attnd · {settings.SITE_URL}',
        *address_lines(),
        '',
        *footer('', why='You’re getting this because you ran an event with Attnd.'),
    ])
    recap = RecapDraft.objects.create(event=event, to=email, subject=subject, body=body, numbers=n, created_by=user)
    return recap, {'event_url': f'{settings.SITE_URL}{reverse("console:event", args=[event.pk])}'}
