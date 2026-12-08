"""Create or update the customer journey's CI staff account on dev (docs/system/journey.md → The CI staff account):

    heroku run -a attnd-dev python manage.py journey_staff_account

It reads JOURNEY_STAFF_EMAIL, JOURNEY_STAFF_PASSWORD and JOURNEY_STAFF_TOTP (a base32 secret) from the environment,
so nothing secret is typed, printed or logged. Least permissions: in the Staff group only (prospects, claims, the
Emails log), not `is_staff` (no Django admin) and no platform-admin role, with a confirmed authenticator app as its
second factor. Refuses on production and where JOURNEY_CI_KEY isn't set.
"""
import base64
import binascii
import os

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from attnd.permissions import STAFF_GROUP
from console.accounts import create_account, email_in_use, normalize_email
from journey import runs


class Command(BaseCommand):
    help = "Create or update the customer journey's CI staff account (dev only; reads JOURNEY_STAFF_* env vars)."

    def handle(self, *args, **options):
        from django.contrib.auth.models import User

        from console.models import TwoFactorDevice
        if not runs.enabled():
            raise CommandError('Refused: the customer journey is off here (no JOURNEY_CI_KEY, or production).')
        email = normalize_email(os.getenv('JOURNEY_STAFF_EMAIL', ''))
        password = os.getenv('JOURNEY_STAFF_PASSWORD', '')
        secret = os.getenv('JOURNEY_STAFF_TOTP', '').replace(' ', '').upper()
        if '@' not in email or len(password) < 16:
            raise CommandError('Set JOURNEY_STAFF_EMAIL and JOURNEY_STAFF_PASSWORD (16+ characters) first.')
        try:
            if len(base64.b32decode(secret + '=' * (-len(secret) % 8))) < 16:
                raise ValueError
        except (binascii.Error, ValueError):  # Not logged: the reason is the command's error
            raise CommandError('JOURNEY_STAFF_TOTP must be a base32 secret of 128 bits or more.')
        with transaction.atomic():
            if email_in_use(email):
                user = User.objects.get(email__iexact=email)
                if user.is_superuser:
                    raise CommandError('Refused: that email belongs to a superuser.')
                user.set_password(password)
                user.is_staff = False
                user.save(update_fields=['password', 'is_staff'])
                made = False
            else:
                user = create_account(email, password, confirmed=True)
                made = True
            user.groups.set([Group.objects.get_or_create(name=STAFF_GROUP)[0]])
            TwoFactorDevice.objects.update_or_create(user=user, defaults={
                'secret': secret, 'confirmed': True, 'confirmed_at': timezone.now(), 'last_used_step': None})
        self.stdout.write(self.style.SUCCESS(
            f'{"Created" if made else "Updated"} the CI staff account (id {user.pk}): Staff group, authenticator app.'))
