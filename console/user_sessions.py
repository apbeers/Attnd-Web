"""Where an account is signed in, and "New sign-in to Attnd" emails (owner, Nov 21, 2026).

- Every sign-in (`user_logged_in`) makes a `UserSession` row: the session key, the browser (User-Agent) and a hash of
  the browser's long-lived `attnd_device` cookie (random, two years, HttpOnly; set here when missing). No place is
  stored. `SessionTrackingMiddleware` keeps the row's key in step with the session (the second step gives the session
  a new key) and its last-active time, written at most every 10 minutes.
- Account → **Signed in on other devices** lists the account's live sessions (browser and system from the
  User-Agent, last active, "This device"), signs one out, or **Sign out everywhere else** (the Django sessions are
  deleted, so those browsers are signed out on their next request).
- A sign-in from a browser this account hasn't used before (its device hash not in `SignInSecurity.known_devices`)
  emails "New sign-in to Attnd" with the time, the browser and a link to the Account page, once the account has an
  earlier device (not for a brand-new account) and only for real browsers (a User-Agent; test and CI clients have
  none or say attnd-ci). Mail goes through the normal backend, so EMAIL_ALLOWED_RECIPIENTS applies.
- `purge()` (run_scheduled_tasks) deletes rows whose session has ended.
"""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.contrib.sessions.models import Session
from django.dispatch import receiver
from django.utils import timezone

logger = logging.getLogger(__name__)

COOKIE = 'attnd_device'
COOKIE_AGE = 2 * 365 * 24 * 3600
ROW_KEY = '_user_session'
TOUCH_EVERY = timedelta(minutes=10)
MAX_KNOWN = 30


def device_hash(token):
    return hashlib.sha256(token.encode()).hexdigest() if token else ''


def _token(request):
    token = request.COOKIES.get(COOKIE, '')
    if not (16 <= len(token) <= 64 and token.replace('-', '').replace('_', '').isalnum()):
        token = secrets.token_urlsafe(24)
        request._attnd_device_token = token  # set on the response (SessionTrackingMiddleware)
    return token


# The browser and system of a user agent are the kit's (attnd/user_agents.py: the console's script-error log uses it too).
from attnd.user_agents import describe  # noqa: E402,F401


def _real_browser(user_agent):
    ua = (user_agent or '').lower()
    return bool(ua) and 'attnd-ci' not in ua and 'python-requests' not in ua


@receiver(user_logged_in)
def _on_sign_in(sender, request, user, **kwargs):
    if request is None or not hasattr(request, 'session') or getattr(request, 'agent_session', None) is not None:
        return
    from console.models import UserSession
    from console.twofactor import security
    if request.session.session_key is None:
        request.session.save()
    ua = request.META.get('HTTP_USER_AGENT', '')[:300]
    token = _token(request)
    hashed = device_hash(token)
    row = UserSession.objects.create(user=user, session_key=request.session.session_key, device=hashed,
                                     user_agent=ua)
    request.session[ROW_KEY] = row.pk
    sec = security(user)
    known = list(sec.known_devices or [])
    if hashed in known:
        known.remove(hashed)
    elif _real_browser(ua):
        if known:
            _email_new_sign_in(user, ua)
        _staff_sign_in_alert(user, row, ua, first=not known)
    sec.known_devices = (known + [hashed])[-MAX_KNOWN:]
    sec.save(update_fields=['known_devices'])


def _email_new_sign_in(user, user_agent):
    if not user.email:
        return
    from django.urls import reverse

    from console import mail
    from console.mail import site_url
    when = timezone.now().strftime('%b %-d, %Y at %H:%M UTC')
    try:
        mail.send('new_sign_in', [user.email], 'New sign-in to Attnd',
                  paragraphs=[f'Your Attnd account ({user.email}) was just signed in on a new device:'],
                  details=[('Device', describe(user_agent)), ('When', when)],
                  after=['If this was you, there is nothing to do.',
                         'If it wasn’t, sign that device out and change your password on your Account page.'],
                  button={'label': 'Review where you’re signed in',
                          'url': f'{site_url(reverse("console:account"))}#sessions'},
                  from_email=settings.DEFAULT_FROM_EMAIL, fail_silently=False)
    except Exception:  # a sign-in never fails because of the email
        logger.exception('Could not send the new sign-in email')


def _staff_sign_in_alert(user, row, user_agent, first):
    """Kind `staff_sign_in` (attnd/staff_alerts.py): a staff account signed in on a device it hasn't used before
    (once per sign-in row)."""
    from django.urls import reverse

    from attnd import staff_alerts
    if not staff_alerts.is_staff(user) or staff_alerts.is_ci_email(user.email):
        return 0
    ref = staff_alerts.reference('staff_sign_in', user.pk, row.pk)
    when = timezone.now().strftime('%b %-d, %Y at %H:%M UTC')
    return staff_alerts.send(
        'staff_sign_in', ref, f'Staff sign-in on a new device: {user.email}',
        [f'The staff account {user.email} was just signed in on '
         f'{"its first device" if first else "a device it hasn’t used before"}: {describe(user_agent)}, {when}.',
         'If it wasn’t them, sign that session out (Platform → Customers → the account, or their Account page) and '
         'change the password.'],
        f'{reverse("platform:customer", args=[user.pk])}?ref={ref}', link_label='Open the account in Platform',
        context=[('Account', f'#{user.pk}'), ('Session', f'#{row.pk}'), ('Device', describe(user_agent)),
                 ('Superuser', 'yes' if user.is_superuser else '')])


class SessionTrackingMiddleware:
    """Keeps the account's UserSession row in step: its session key (after the second step's new key) and its
    last-active time (at most every 10 minutes); sets the device cookie when a sign-in made one. Skips Ask Attnd's
    internal requests."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        token = getattr(request, '_attnd_device_token', None)
        if token:
            response.set_cookie(COOKIE, token, max_age=COOKIE_AGE, httponly=True, samesite='Lax',
                                secure=settings.SESSION_COOKIE_SECURE)
        user = getattr(request, 'user', None)
        if (user is None or not user.is_authenticated or getattr(request, 'agent_session', None) is not None
                or not hasattr(request, 'session')):
            return response
        try:
            self._touch(request, user)
        except Exception:
            logger.exception('Could not update the signed-in session')
        return response

    def _touch(self, request, user):
        from console.models import UserSession
        key = request.session.session_key
        if not key:
            return
        row_id = request.session.get(ROW_KEY)
        row = UserSession.objects.filter(pk=row_id, user=user).first() if row_id else None
        now = timezone.now()
        if row is None:  # a session from before this was tracked
            row = UserSession.objects.create(user=user, session_key=key,
                                             device=device_hash(request.COOKIES.get(COOKIE, '')),
                                             user_agent=request.META.get('HTTP_USER_AGENT', '')[:300])
            request.session[ROW_KEY] = row.pk
            return
        changes = {}
        if row.session_key != key:
            changes['session_key'] = key
        if now - row.last_active >= TOUCH_EVERY:
            changes['last_active'] = now
        if changes:
            UserSession.objects.filter(pk=row.pk).update(**changes)


def live_sessions(user):
    """This account's sessions that are still signed in, newest activity first."""
    from console.models import UserSession
    rows = list(UserSession.objects.filter(user=user))
    alive = set(Session.objects.filter(session_key__in=[r.session_key for r in rows], expire_date__gt=timezone.now())
                .values_list('session_key', flat=True))
    return [r for r in rows if r.session_key in alive]


def sign_out(user, rows):
    """Sign these sessions out (their browsers see the sign-in page on the next request)."""
    from console.models import UserSession
    keys = [r.session_key for r in rows]
    Session.objects.filter(session_key__in=keys).delete()
    UserSession.objects.filter(user=user, pk__in=[r.pk for r in rows]).delete()
    return len(keys)


def purge():
    """Rows of sessions that have ended (signed out, expired, deleted)."""
    from console.models import UserSession
    alive = Session.objects.filter(expire_date__gt=timezone.now()).values('session_key')
    deleted, _ = UserSession.objects.exclude(session_key__in=alive).delete()
    return deleted
