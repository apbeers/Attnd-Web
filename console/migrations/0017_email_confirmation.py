"""Email confirmation (Nov 30, 2026, console/email_confirm.py): new accounts confirm their email with an emailed code
before invites, handovers, claims or a pending import attach to it. Every existing account (the owner and testers)
counts as confirmed: its sign-in settings row is made where missing and stamped `email_confirmed_at`."""
import base64
import secrets

from django.db import migrations, models
from django.utils import timezone


def confirm_existing(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    Security = apps.get_model('console', 'SignInSecurity')
    now = timezone.now()
    have = set(Security.objects.values_list('user_id', flat=True))
    rows = []
    for user_id in User.objects.exclude(email='').exclude(pk__in=have).values_list('pk', flat=True):
        handle = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode('ascii')
        rows.append(Security(user_id=user_id, user_handle=handle))
    Security.objects.bulk_create(rows, batch_size=500)
    Security.objects.update(email_unconfirmed=False, email_confirmed_at=now)


class Migration(migrations.Migration):

    dependencies = [
        ("console", "0016_one_chat_setting"),
    ]

    operations = [
        migrations.AddField(
            model_name="signinsecurity",
            name="confirm_code_expires_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="signinsecurity",
            name="confirm_code_hash",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="signinsecurity",
            name="email_confirmed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="signinsecurity",
            name="email_unconfirmed",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="signinsecurity",
            name="pending_email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.RunPython(confirm_existing, migrations.RunPython.noop),
    ]
