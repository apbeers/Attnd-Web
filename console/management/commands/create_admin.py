"""Create a site admin who signs in with their email:

    heroku run -a attnd-dev python manage.py create_admin you@example.com

    python manage.py create_admin you@example.com --link        (no prompt: for RUN_ONCE, docs/ops/azure.md)

Prompts for the password, or with --link emails a link to choose one. Without an email: the first of ADMIN_EMAILS. The internal username is generated (people only ever see their email).
"""
import getpass
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from console.accounts import create_account, email_in_use, normalize_email


class Command(BaseCommand):
    help = 'Create a site admin account (sign in with the email).'

    def add_arguments(self, parser):
        parser.add_argument('email', nargs='?', default='')
        parser.add_argument('--link', action='store_true', help='email a link to choose the password')

    def handle(self, *args, email, link=False, **options):
        email = normalize_email(email or next((to for _, to in settings.ADMINS), ''))
        if '@' not in email:
            raise CommandError('That is not an email address.')
        if email_in_use(email):
            raise CommandError(f'An account already uses {email}. To make it an admin, use the Django admin '
                               'or: python manage.py shell -c "from django.contrib.auth.models import User; '
                               f"User.objects.filter(email__iexact='{email}').update(is_superuser=True, is_staff=True)\"")
        if link:
            return self.by_link(email)
        password = getpass.getpass('Password: ')
        if len(password) < 8 or password != getpass.getpass('Password (again): '):
            raise CommandError('Passwords must match and be at least 8 characters.')
        create_account(email, password, confirmed=True, is_superuser=True, is_staff=True)
        self.stdout.write(self.style.SUCCESS(f'Admin {email} created. Sign in at /console/ with that email.'))

    def by_link(self, email):
        """An account with a password nobody knows, and the usual "choose a new password" email."""
        from console.views_auth import BrandedPasswordResetForm
        create_account(email, secrets.token_urlsafe(32), confirmed=True, is_superuser=True, is_staff=True)
        form = BrandedPasswordResetForm({'email': email})
        form.is_valid()
        site = urlsplit(settings.SITE_URL)
        form.save(domain_override=site.netloc, use_https=site.scheme == 'https',
                  subject_template_name='console/password_reset_subject.txt',
                  email_template_name='console/password_reset_email.html')
        self.stdout.write(self.style.SUCCESS(f'Admin {email} created and the link sent.'))
