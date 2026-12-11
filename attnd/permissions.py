"""One permission policy for the whole site (owner, Nov 22, 2026: deny by default, Django's permission model).

Everything that decides "may this person do this" asks `user.has_perm(...)`:

* **Platform roles** are Django Groups with named permissions (`ROLES` below; synced into the database after every
  migrate by `sync_roles`). `is_staff` accounts get the Staff role without being in the group; superusers get every
  permission (Django's rule). Putting someone in the "Staff" group in the admin gives them the same.
* **Event roles** (owner / admin / contributor, `Event.role_for`) are object permissions answered by
  `PermissionMixin` (on the site's one auth backend): `user.has_perm('events.change_location', event)` or with the location itself.
* **Views declare their permission** (`declare`, `requires`, `signed_in`, `console.views_events.event_view(perm)`).
  `DeclaredPermissionMiddleware` refuses every view that doesn't (404 when the URL names an object, 403 otherwise) and
  the architecture check (scripts/arch/check.py, views-declare-permission and friends in docs/arch.toml) reports a new
  undeclared one. Public pages stay `attnd.public.public()`.

See CLAUDE.md → "Declaring permissions for new views" and docs/archive/permissions-review.md.
"""

import logging
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseForbidden, HttpResponseNotFound

from attnd.hooks import Provider

logger = logging.getLogger('attnd.permissions')

# --- what a view can declare -------------------------------------------------------------------------------------

PUBLIC = 'public'  # anyone (attnd.public.public marks these; the middleware never asks)
SIGNED_IN = 'signed_in'  # any signed-in person; the view only ever reads or writes that person's own rows

ATTR = 'attnd_permission'  # the attribute a declaration sets on the view function
SCOPE_ATTR = 'attnd_permission_scope'  # 'event' when the permission is checked against the URL's event

# --- event roles (object permissions) ----------------------------------------------------------------------------

CONTRIBUTOR = frozenset({
    'events.view_event', 'events.change_event',
    'events.add_location', 'events.change_location', 'events.delete_location', 'events.view_location',
    'events.add_scheduleditem', 'events.change_scheduleditem', 'events.delete_scheduleditem',
    'events.view_scheduleditem',
    'events.add_notification', 'events.change_notification', 'events.delete_notification',
    'events.view_notification',
    'studio.view_site', 'studio.change_site',  # design, edit and preview the website (publishing: publish_site)
})
EVENT_ADMIN = CONTRIBUTOR | {
    'events.manage_event',  # status, listing, sources, team, upgrade / limit requests, discard, publish changes…
    'studio.publish_site',  # still needs the event's plan (studio.access.can_publish)
}
OWNER = EVENT_ADMIN | {'events.delete_event', 'events.transfer_event'}
EVENT_ROLES = {'contributor': CONTRIBUTOR, 'admin': EVENT_ADMIN, 'owner': OWNER}
EVENT_PERMS = OWNER  # every permission that is answered per event

# --- platform roles (Django Groups) ------------------------------------------------------------------------------

STAFF_GROUP = 'Staff'
PLATFORM_ADMIN_GROUP = 'Platform admins'
STAFF = frozenset({
    'prospects.view_prospect', 'prospects.change_prospect',  # the sales pipeline, claims, test events
    'diagnostics.view_diagnosticsession', 'diagnostics.delete_diagnosticsession',  # app logs, reports, symbols
    'diagnostics.change_errorgroup',  # Platform → Logs: mark an error group known / fixed
    'credit.view_aispend', 'credit.change_ailimits',  # AI spend, limits, per-person overrides
    'studio.view_sitereport', 'studio.change_sitereport',  # Studio abuse reports, take down / restore
    'studio.review_site',  # approve / reject sites the pre-publish content scan held
    'events.mark_event_paid',  # going live (no checkout yet)
    'events.view_showcase',  # the "Showcase & demo" section of Your events
    'platform_admin.view_platformsettings',  # the Platform page (its sub-tabs ask their own permissions)
    'platform_admin.view_emaillog',  # the Emails log (who got which email, its status; never the body)
    'mcp_server.use_mcp',  # connect Claude or another assistant through MCP (docs/web/mcp-design.md)
})
PLATFORM_ADMIN = STAFF | {
    'platform_admin.change_platformsettings',  # the Platform admin: prices, customers, upgrades, overrides
    'platform_admin.manage_books',  # Platform → Books: the business's bookkeeping for Schedule C
    'events.assign_event_owner',  # hand an unassigned event to someone
    'events.view_all_usage',  # usage across every event
    'mcp_server.manage_mcp',  # everyone's MCP connections: see and revoke
    # Internal emails go to a role, never fixed addresses (attnd.recipients.with_perm; docs/shared/logging.md §6).
    'diagnostics.receive_alerts',  # new / reopened / spiking errors
    'platform_admin.receive_upgrade_requests',  # Remove the limit / Upgrade to publish requests
    'prospects.receive_claims',  # "Is this your event? Claim it"
    'agent.receive_support_messages',  # "Talk to a person"
    'credit.receive_spend_alerts',  # all AI spend passed the monthly alert (and the day's: staff alerts)
    'platform_admin.receive_staff_alerts',  # the other staff alerts (attnd/staff_alerts.py): sign-ups, money, visitors…
}
ROLES = {STAFF_GROUP: STAFF, PLATFORM_ADMIN_GROUP: PLATFORM_ADMIN}
PLATFORM_PERMS = PLATFORM_ADMIN


# The event an object belongs to (an Event, or anything with .event / .site.event), else None. Events live above the
# kit, so the core provides it from its AppConfig.ready (events.models.event_of; attnd/hooks.py).
event_of = Provider('attnd.permissions.event_of')


def role_grants(user_obj, perm, obj=None):
    """The event roles (object permissions) and the Staff role of `is_staff` accounts."""
    if not user_obj or not user_obj.is_active or not user_obj.is_authenticated:
        return False
    if obj is None:
        return perm in STAFF and bool(user_obj.is_staff)
    event = event_of(obj)
    if event is None or perm not in EVENT_PERMS:
        return False
    return perm in EVENT_ROLES.get(event.role_for(user_obj), ())


class PermissionMixin:
    """For the site's authentication backend (console.auth_backends.EmailOrUsernameBackend, a ModelBackend): role
    grants first, then the group and per-user permissions in the database. One backend, so login() needs no
    `backend=` argument."""

    def has_perm(self, user_obj, perm, obj=None):
        return role_grants(user_obj, perm, obj) or super().has_perm(user_obj, perm, obj)


def sync_roles(**kwargs):
    """post_migrate: make sure every permission exists, then give each role group exactly its permissions."""
    from django.apps import apps
    from django.contrib.auth.management import create_permissions
    from django.contrib.auth.models import Group, Permission
    config = kwargs.get('app_config')
    if config is not None and config.label != 'console':
        return  # once per migrate (post_migrate is sent for every app)
    for config in apps.get_app_configs():
        create_permissions(config, verbosity=0)
    for name, perms in ROLES.items():
        group, _ = Group.objects.get_or_create(name=name)
        wanted = []
        for perm in sorted(perms):
            app_label, codename = perm.split('.', 1)
            found = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
            if found is None:
                logger.warning('permission %s does not exist', perm)
                continue
            wanted.append(found)
        group.permissions.set(wanted)


# --- declarations ------------------------------------------------------------------------------------------------

def declare(permission, scope=None):
    """Mark a view with the permission it needs (the check itself is the view's or its decorator's)."""
    def decorator(view):
        setattr(view, ATTR, permission)
        if scope:
            setattr(view, SCOPE_ATTR, scope)
        return view
    return decorator


def declared(view):
    """The permission a view declared (function views, class views through as_view), or None."""
    for candidate in (view, getattr(view, 'view_class', None), getattr(view, 'cls', None)):
        if candidate is not None and getattr(candidate, ATTR, None):
            return getattr(candidate, ATTR)
    if getattr(view, 'login_required', True) is False:
        return PUBLIC
    return None


def signed_in(view):
    """Any signed-in person; the view keeps to that person's own rows."""
    return declare(SIGNED_IN)(login_required(view))


def requires(permission, deny=404):
    """A platform permission (staff / platform admin areas). Denied → 404 (no entry point), or 403 with deny=403."""
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.has_perm(permission):
                if deny == 403:
                    raise PermissionDenied
                raise Http404
            return view(request, *args, **kwargs)
        return declare(permission)(wrapper)
    return decorator


def is_platform(permission):
    return permission in PLATFORM_PERMS


def listable(user, permission):
    """May this person see a capability with this permission at all (a tool, a page, a component, an MCP read)? The
    one listing rule for every surface (agent/capabilities.py): signed in, never undeclared or public, any signed-in
    person for their own things and per-event permissions (the view checks the event), else the permission itself.
    Listing never authorises: the view's own declaration and `for_user` still decide."""
    if not getattr(user, 'is_authenticated', False) or not permission or permission == PUBLIC:
        return False
    if permission == SIGNED_IN or permission in EVENT_PERMS:
        return True
    return user.has_perm(permission)


# --- refusing undeclared views ------------------------------------------------------------------------------------

UNCHECKED_NAMESPACES = {'admin'}  # Django's admin checks its own model permissions


class DeclaredPermissionMiddleware:
    """Refuse any view that didn't declare a permission (deny by default)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = getattr(request, 'resolver_match', None)
        if match is not None and UNCHECKED_NAMESPACES & set(match.namespaces):
            return None
        if declared(view_func) is not None:
            return None
        name = match.view_name if match is not None else getattr(view_func, '__name__', '?')
        logger.error('view %s declares no permission: refused', name)
        if any(k.endswith('_id') or k in ('pk', 'code') for k in view_kwargs):
            return HttpResponseNotFound('Not found')
        return HttpResponseForbidden('Forbidden')
