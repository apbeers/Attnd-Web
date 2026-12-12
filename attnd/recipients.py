"""Who gets an internal email (docs/shared/logging.md §6): everyone with a permission, never fixed addresses.

    with_perm('diagnostics.receive_alerts')  →  ['ana@…', …]

The permissions are part of the Platform admins role (attnd.permissions.ROLES). Only people given the permission
(through a role or directly) get the email: a superuser's implied "every permission" is access, not a mailbox
(owner, Dec 12, 2026: alerts go to the business mailbox, never a personal one). When nobody has it (a fresh install),
ADMIN_EMAILS (settings.ADMINS) is the fallback, so nothing is lost.
"""
from django.conf import settings


def admin_emails():
    return [a[1] if isinstance(a, (list, tuple)) else a for a in getattr(settings, 'ADMINS', [])]


def with_perm(perm):
    """Email addresses of active accounts given `perm` ('app_label.codename'; superusers only when given it too),
    else ADMIN_EMAILS."""
    from django.contrib.auth.models import User
    users = User.objects.with_perm(perm, is_active=True, include_superusers=False).exclude(email='')
    emails = sorted({e.strip() for e in users.values_list('email', flat=True) if e and e.strip()})
    return emails or admin_emails()
