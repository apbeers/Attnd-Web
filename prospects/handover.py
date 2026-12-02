"""Hand a prospect's testing-only event to its organizer in one action (owner, Nov 30, 2026; always asks).

The same outcome as an approved claim (prospects/claims.py), started by staff instead of the organizer:
* the email is invited as the event's **owner** (`EventInvite` with role owner): the event moves to them when they
  sign up and confirm that email, or sign in with it (`console.accounts.claim_invites`, console/email_confirm.py);
  an existing account with that email confirmed gets it at once (an unconfirmed one only once it confirms);
* the event stops being a staff test copy (`testing_only` cleared) and stays unpaid, so the free phone limit applies
  until Andrew lifts it (save_event_overrides / mark_event_paid);
* the prospect → Claimed (`handed_over_at`, `handover_email`), its follow-up cleared, an activity line.
Run through the console view, so History records the event change and the invitation. Attnd emails nobody: the
result carries the sign-up link for the person's own email.
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse
from django.utils import timezone


class CannotHandOver(Exception):
    pass


def check(prospect, email):
    """The cleaned email, or CannotHandOver with the reason."""
    from prospects.models import Prospect, ProspectContact
    email = (email or '').strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise CannotHandOver('Give the organizer’s email address.') from None
    event = prospect.event
    if event is None:
        raise CannotHandOver('This prospect has no test event to hand over.')
    if not event.testing_only:
        raise CannotHandOver(f'“{event.name}” was already handed over.')
    if prospect.status in (Prospect.LOST, Prospect.DISMISSED):
        raise CannotHandOver(f'This prospect is “{prospect.get_status_display()}”. Change its status first.')
    if ProspectContact.objects.filter(email__iexact=email, do_not_contact=True).exists():
        raise CannotHandOver(f'{email} is on the do-not-contact list.')
    return email


def links():
    return {'sign_up': f'{settings.SITE_URL}{reverse("console:signup")}',
            'sign_in': f'{settings.SITE_URL}{reverse("login")}'}


@transaction.atomic
def hand_over(prospect, email, staff):
    """Returns (moved_now, text). Raises CannotHandOver."""
    from events.models import EventInvite, EventMember
    from prospects import followups
    from prospects.models import ClaimRequest, Prospect, ProspectActivity
    email = check(prospect, email)
    event = prospect.event
    owner = User.objects.filter(email__iexact=email, is_active=True).first()
    from events import hooks
    if owner is not None and not hooks.email_confirmed(owner):  # console.email_confirm.is_confirmed
        owner = None  # signed up with this email but never confirmed it: it stays an invitation until they do
    event.testing_only = False
    if owner is not None:
        event.user = owner
        EventMember.objects.filter(event=event, user=owner).delete()
        EventInvite.objects.filter(event=event, email__iexact=email).delete()
    else:
        EventInvite.objects.update_or_create(event=event, email=email,
                                             defaults={'role': EventInvite.ROLE_OWNER, 'invited_by': staff})
    event.save()  # (save, not update: History and Undo see the change)
    ClaimRequest.objects.filter(event=event, status=ClaimRequest.PENDING).update(
        status=ClaimRequest.DECLINED, decided_by=staff, decided_at=timezone.now())
    now = timezone.now()
    prospect.status, prospect.handed_over_at, prospect.handover_email = Prospect.CLAIMED, now, email
    prospect.handover_accepted_at = now if owner is not None else None
    prospect.save(update_fields=['status', 'handed_over_at', 'handover_email', 'handover_accepted_at', 'updated_at'])
    followups.set_follow_up(prospect, None, activity=False)
    url = links()
    if owner is not None:
        text = f'{event.name} now belongs to {email} (their account already existed). The free phone limit stays.'
    else:
        text = (f'{event.name} is offered to {email} as its owner: it becomes theirs when they sign up and confirm '
                f'that email, or sign in with it ({url["sign_up"]}). The free phone limit stays.')
    ProspectActivity.objects.create(prospect=prospect, user=staff, text=f'Handed over to {email}'[:512])
    return owner is not None, text


def accepted(event, user):
    """console.accounts.claim_invites: an owner invitation became theirs."""
    from prospects.models import ProspectActivity
    for prospect in event.prospects.filter(handed_over_at__isnull=False, handover_accepted_at__isnull=True):
        prospect.handover_accepted_at = timezone.now()
        prospect.save(update_fields=['handover_accepted_at', 'updated_at'])
        ProspectActivity.objects.create(prospect=prospect, user=user,
                                        text=f'{user.email} signed in: {event.name} is theirs now'[:512])
