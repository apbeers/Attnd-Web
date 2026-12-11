"""MCP grants: who an access token acts for, and when that ends (docs/web/mcp-design.md).

The token is django-oauth-toolkit's (hashed at rest, an hour long, its refresh token rotated on every use with reuse
detection). On top of it a grant gives the connection a person, its own signed-in session and limits:

* **Its own session.** Made when the client first exchanges its code, signed in as the person with the two-factor
  step done (they just signed in to approve it). The runner uses it like the chat uses the browser's session, so
  every console check applies unchanged. It doesn't carry a recent sign-in: actions that need one (delete an
  event, transfer it, remove a member) only run when the person confirms them in the browser.
* **Checked on every call.** The person must still be active and have `mcp_server.use_mcp` (staff), the session must
  still be theirs (a password change or sign-out everywhere ends it), and the grant must be younger than
  ``MCP_GRANT_MAX_DAYS``. Any failure revokes the grant: the client has to connect again.
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import timedelta
from importlib import import_module
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.utils import timezone

from mcp_server.models import McpGrant

logger = logging.getLogger('attnd.mcp')

PERMISSION = 'mcp_server.use_mcp'  # platform_admin.hooks.MCP_PERMISSION names it too (the Connected apps page)
TOUCH_EVERY = timedelta(minutes=1)  # last_used_at is written at most this often
CONSENT_TTL = 300  # seconds the consent's second-step mark waits for the code exchange (codes live 60 s)


@dataclass
class Principal:
    user: object
    grant: McpGrant


def _engine():
    return import_module(settings.SESSION_ENGINE)


def max_age():
    return timedelta(days=settings.MCP_GRANT_MAX_DAYS)


def _consent_key(user):
    return f'mcp:consent-2fa:{user.pk}'


def note_consent(request):
    """The consent page (views.Authorize) remembers, for the code exchange that follows within a minute, whether the
    person passed the second step in that browser (the shared cache: the exchange may reach another process)."""
    from django.core.cache import cache

    from console import twofactor
    if twofactor.is_verified(request):
        cache.set(_consent_key(request.user), True, CONSENT_TTL)
    else:
        cache.delete(_consent_key(request.user))


def second_step_ok(user):
    """May a code exchange for `user` start a grant? Yes when the consent came from a session past the second step, or
    when the account has no second step at all (an organizer without one; staff always need it)."""
    from django.core.cache import cache

    from console import twofactor
    if cache.get(_consent_key(user)):
        return True
    return not twofactor.is_required(user) and not twofactor.has_second_factor(user)


def new_session(user, verified=False):
    """A session signed in as `user`, lasting as long as a grant may; marked past the second step only when the
    consent was (`verified`), never because a grant was made."""
    from console import twofactor
    session = _engine().SessionStore()
    session[SESSION_KEY] = str(user.pk)
    session[BACKEND_SESSION_KEY] = settings.AUTHENTICATION_BACKENDS[0]
    session[HASH_SESSION_KEY] = user.get_session_auth_hash()
    if verified:
        session[twofactor.SESSION_KEY] = str(user.pk)
    session['_attnd_mcp'] = True
    session.set_expiry(int(max_age().total_seconds()))
    session.create()
    return session.session_key


def start(user, application, token_family, redirect_uri=''):
    """The client exchanged its code: a new grant with its own session (past the second step when the consent was;
    the consent's mark is used up)."""
    from django.core.cache import cache
    verified = bool(cache.get(_consent_key(user)))
    cache.delete(_consent_key(user))
    grant = McpGrant.objects.create(
        user=user, application=application, token_family=token_family,
        session_key=new_session(user, verified=verified),
        client_name=(application.name or urlsplit(application.client_id).hostname or 'MCP client')[:120],
        redirect_host=(urlsplit(redirect_uri).hostname or '')[:255])
    _alert(grant)
    return grant


def _alert(grant):
    """Kind `mcp_connect` (attnd/staff_alerts.py): an assistant was just connected to Attnd through MCP (once per
    grant). It acts as that person, with their permissions, until revoked or it expires."""
    from django.urls import reverse

    from attnd import staff_alerts
    user = grant.user
    ref = staff_alerts.reference('mcp_connect', grant.pk)
    return staff_alerts.send_on_commit(
        'mcp_connect', ref, f'New MCP connection: {grant.client_name} for {user.email}',
        [f'{grant.client_name} was connected to Attnd through MCP and acts as {user.email} '
         f'({"a superuser" if user.is_superuser else "staff" if user.is_staff else "an organizer"}) until it is '
         f'revoked or expires ({settings.MCP_GRANT_MAX_DAYS} days at most).',
         'If nobody meant to connect it, revoke it on Platform → Connected apps.'],
        f"{reverse('platform:connected_apps')}?ref={ref}", link_label='Open Connected apps',
        context=[('Connection', f'#{grant.pk}'), ('Client', grant.client_name), ('Redirects to', grant.redirect_host),
                 ('Account', f'#{user.pk} {user.email}')],
        after=['Duet: revoke_connected_app with this connection id revokes it (always asks).'])


def revoke(grant, reason='revoked'):
    """End a grant: its tokens and its session go."""
    from oauth2_provider.models import get_access_token_model, get_refresh_token_model
    if grant.revoked_at is None:
        grant.revoked_at = timezone.now()
        grant.revoked_reason = reason[:120]
        grant.save(update_fields=['revoked_at', 'revoked_reason'])
    RefreshToken, AccessToken = get_refresh_token_model(), get_access_token_model()
    RefreshToken.revoke_family(grant.token_family)
    tokens = RefreshToken.objects.filter(token_family=grant.token_family)
    AccessToken.objects.filter(refresh_token__in=tokens).delete()
    AccessToken.objects.filter(source_refresh_token__in=tokens).delete()
    _engine().SessionStore(session_key=grant.session_key).delete()
    logger.info('mcp grant %s revoked (%s)', grant.pk, reason)


def problem(grant):
    """Why this grant can't be used any more, or ''."""
    if grant.revoked_at is not None:
        return grant.revoked_reason or 'revoked'
    user = grant.user
    if not user.is_active:
        return 'account inactive'
    if not user.has_perm(PERMISSION):
        return 'no MCP permission'
    if grant.created_at < timezone.now() - max_age():
        return 'reached its maximum age'
    session = _engine().SessionStore(session_key=grant.session_key)
    data = session.load() if session.exists(grant.session_key) else {}
    if data.get(SESSION_KEY) != str(user.pk) or data.get(HASH_SESSION_KEY) != user.get_session_auth_hash():
        return 'signed out (password changed or signed out everywhere)'
    return ''


def usable(grant):
    """True when the grant can be used; revokes it (and says why in the log) when it can't."""
    reason = problem(grant)
    if reason and grant.revoked_at is None:
        revoke(grant, reason)
    return not reason


def for_family(token_family):
    return McpGrant.objects.select_related('user', 'application').filter(token_family=token_family).first()


def _family(access_token):
    for name in ('refresh_token', 'source_refresh_token'):
        try:
            refresh = getattr(access_token, name)
        except Exception:  # Not logged: RelatedObjectDoesNotExist: the token has no refresh token
            refresh = None
        if refresh is not None and refresh.token_family:
            return refresh.token_family
    return None


def _resource_ok(access_token):
    """RFC 8707: a token bound to a resource must be bound to this server's MCP URL."""
    wanted = settings.MCP_RESOURCE_URL.rstrip('/')
    resources = access_token.resource or []
    return not resources or any(str(r).rstrip('/') == wanted for r in resources)


def principal(raw_token):
    """The person and grant behind a bearer token, or None (unknown, expired, revoked, wrong server)."""
    from oauth2_provider.models import get_access_token_model
    if not raw_token or len(raw_token) > 512:
        return None
    checksum = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
    token = (get_access_token_model().objects.select_related('user', 'application')
             .filter(token_checksum=checksum).first())
    if token is None or token.is_expired() or token.user_id is None or not _resource_ok(token):
        return None
    if 'mcp' not in (token.scope or '').split():
        return None
    family = _family(token)
    grant = for_family(family) if family else None
    if grant is None or grant.user_id != token.user_id or not usable(grant):
        return None
    now = timezone.now()
    if grant.last_used_at is None or now - grant.last_used_at > TOUCH_EVERY:
        McpGrant.objects.filter(pk=grant.pk).update(last_used_at=now)
    return Principal(user=grant.user, grant=grant)
