"""Confirming an account's email address (owner, Nov 30, 2026).

**Optional for now** (`settings.EMAIL_CONFIRM_REQUIRED` False, owner, Nov 30, 2026): sign-up makes a usable account at
once, an Account page email change applies at once (and clears "Verified"), every account counts as confirmed for
the gates below, and **Verify** on the Account page (`start_verify`) sends a code to the current address; entering it
stamps `email_confirmed_at` ("Verified"). With the setting True, everything below applies:

Invitations, prospect handovers, event claims and the home page's pending import all go to whoever holds an email
address, so an address counts only once its owner has proved they read it:

- **Sign-up** makes the account with `SignInSecurity.email_unconfirmed` set and emails a 6-digit code. Until the code
  is entered on **Check your email** (`/accounts/confirm-email/`, `views_auth.confirm_email`) the account gets nothing:
  `claim_invites`, `prospects.handover`, `prospects.claims`, the team page's direct add and `home.onboarding.consume`
  all check `is_confirmed`, and `TwoFactorMiddleware` sends the account from the console, the admin, the claim page
  and OAuth to that page. It can resend the code, switch to another address or sign out. Confirming claims its
  pending invitations at once.
- **Changing the email** (Account page) keeps the old address until the new one is confirmed the same way
  (`pending_email`); confirming switches the account to it and claims invitations for it.
- Accounts made any other way (`create_admin`, `create_review_account`, the Django admin, tests' `create_user`) are
  confirmed: the flag is only ever set by sign-up. Passkey or staff second-factor sign-ins don't confirm anything.

Codes work like the emailed sign-in code (console/twofactor.py): 6 digits, CODE_MINUTES, single use, only an HMAC
(keyed with SECRET_KEY, bound to the address) is stored; sends are limited per account (`email_confirm_user`),
wrong codes like the second step (`otp_user`).
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.db import transaction
from django.utils import timezone

from console.accounts import normalize_email
from console.models import SignInSecurity

CODE_MINUTES = 10
_CACHE = '_email_confirmed'


def is_confirmed(user) -> bool:
    """False only for an account made by sign-up whose email hasn't been confirmed yet."""
    if user is None or not getattr(user, 'is_authenticated', False) or not user.pk:
        return False
    if not settings.EMAIL_CONFIRM_REQUIRED:
        return True
    cached = getattr(user, _CACHE, None)
    if cached is None:
        cached = not SignInSecurity.objects.filter(user=user, email_unconfirmed=True).exists()
        setattr(user, _CACHE, cached)
    return cached


SESSION_KEY = '_email_confirmed'


def session_confirmed(request) -> bool:
    """is_confirmed for the signed-in account, remembered in the session once true (confirming is one-way: only
    sign-up sets the flag), so console pages don't pay a query each."""
    user = request.user
    if request.session.get(SESSION_KEY) == str(user.pk):
        return True
    if not is_confirmed(user):
        return False
    request.session[SESSION_KEY] = str(user.pk)
    return True


@receiver(user_logged_in)
def _remember_on_login(sender, request, user, **kwargs):
    """Every sign-in notes a confirmed account in its (new) session, so pages never query for it."""
    if request is not None and hasattr(request, 'session'):
        request.session.pop(SESSION_KEY, None)
        if is_confirmed(user):
            request.session[SESSION_KEY] = str(user.pk)


def require_confirmation(user) -> None:
    """A new account from sign-up: nothing is attached to its email until it is confirmed."""
    from console import twofactor
    row = twofactor.security(user)
    row.email_unconfirmed = True
    row.email_confirmed_at = None
    row.save(update_fields=['email_unconfirmed', 'email_confirmed_at'])
    setattr(user, _CACHE, False)


def is_verified(user) -> bool:
    """The Account page's "Verified": the current address was confirmed with a code (or the account predates
    confirmation, migration 0017)."""
    return SignInSecurity.objects.filter(user=user, email_unconfirmed=False, email_confirmed_at__isnull=False).exists()


def verifying_current(user) -> bool:
    """The code being waited for verifies the current address (Account page → Verify), not a new one."""
    pending = pending_email(user)
    return bool(pending) and normalize_email(pending) == normalize_email(user.email)


def start_verify(user) -> str:
    """Account page → Verify: email a code to the current address. Returns the address."""
    return start_change(user, user.email)


def pending_email(user) -> str:
    return SignInSecurity.objects.filter(user=user).values_list('pending_email', flat=True).first() or ''


def address_to_confirm(user) -> str:
    """The address a code goes to: the new account's own email, or a requested new email; '' when there's none."""
    if not is_confirmed(user):
        return user.email
    return pending_email(user)


def _hash(user, address: str, code: str) -> str:
    message = f'email-confirm:{user.pk}:{normalize_email(address)}:{code}'.encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def send_code(user) -> str:
    """Email a new code to the address being confirmed (replaces any earlier code). Returns the address."""
    from console import mail, twofactor
    address = address_to_confirm(user)
    if not address:
        return ''
    code = f'{secrets.randbelow(10 ** 6):06d}'
    row = twofactor.security(user)
    row.confirm_code_hash = _hash(user, address, code)
    row.confirm_code_expires_at = timezone.now() + timedelta(minutes=CODE_MINUTES)
    row.save(update_fields=['confirm_code_hash', 'confirm_code_expires_at'])
    new_account = not is_confirmed(user)
    mail.send('email_confirm', [address], f'Your Attnd confirmation code: {code}', heading='Confirm your email',
              paragraphs=['Enter this code in Attnd to confirm this is your email address:'
                          if new_account or verifying_current(user) else
                          'Enter this code in Attnd to start signing in with this email address:'],
              code=code,
              after=[f'It works once, for {CODE_MINUTES} minutes. If you didn’t ask for it, ignore this email: '
                     'nothing changes until the code is entered.'],
              from_email=settings.DEFAULT_FROM_EMAIL, fail_silently=False)
    return address


def check_code(user, code: str) -> str:
    """The confirmed address when `code` is the current one for it (and uses it up), else ''."""
    code = ''.join(ch for ch in str(code or '') if not ch.isspace())
    address = address_to_confirm(user)
    if not address or len(code) != 6 or not code.isdigit():
        return ''
    with transaction.atomic():
        row = SignInSecurity.objects.select_for_update().filter(user=user).first()
        if (row is None or not row.confirm_code_hash or row.confirm_code_expires_at is None
                or row.confirm_code_expires_at < timezone.now()
                or not hmac.compare_digest(row.confirm_code_hash, _hash(user, address, code))):
            return ''
        row.confirm_code_hash, row.confirm_code_expires_at = '', None
        row.save(update_fields=['confirm_code_hash', 'confirm_code_expires_at'])
    return address


class AddressTaken(Exception):
    pass


@transaction.atomic
def complete(user, address: str):
    """The code for `address` was right: confirm the new account, or switch to the new email. Then claim the
    invitations for it. Returns the events joined. Raises AddressTaken when another account took the new address in
    the meantime."""
    from console.accounts import claim_invites, email_in_use
    from console import twofactor
    row = twofactor.security(user)
    now = timezone.now()
    if row.email_unconfirmed and normalize_email(address) == normalize_email(user.email):
        row.email_unconfirmed, row.email_confirmed_at = False, now
        row.save(update_fields=['email_unconfirmed', 'email_confirmed_at'])
    elif row.pending_email and normalize_email(address) == normalize_email(row.pending_email):
        if email_in_use(address, exclude=user):
            row.pending_email = ''
            row.save(update_fields=['pending_email'])
            raise AddressTaken(address)
        user.email = normalize_email(address)
        user.save(update_fields=['email'])
        row.pending_email, row.email_confirmed_at = '', now
        row.save(update_fields=['pending_email', 'email_confirmed_at'])
    else:
        return []
    setattr(user, _CACHE, True)
    return claim_invites(user)


def start_change(user, new_email: str) -> str:
    """Account page: ask to sign in with `new_email` (already checked as free). Nothing changes until its code is
    entered. Returns the address the code went to."""
    from console import twofactor
    row = twofactor.security(user)
    row.pending_email = normalize_email(new_email)
    row.confirm_code_hash, row.confirm_code_expires_at = '', None
    row.save(update_fields=['pending_email', 'confirm_code_hash', 'confirm_code_expires_at'])
    return send_code(user)


def cancel_change(user) -> None:
    SignInSecurity.objects.filter(user=user).update(pending_email='', confirm_code_hash='',
                                                    confirm_code_expires_at=None)


def change_unconfirmed_email(user, new_email: str) -> str:
    """A new account typed the wrong address: use another one (still unconfirmed) and send it a code."""
    user.email = normalize_email(new_email)
    user.save(update_fields=['email'])
    SignInSecurity.objects.filter(user=user).update(confirm_code_hash='', confirm_code_expires_at=None)
    return send_code(user)
