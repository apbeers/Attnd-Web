"""The floating Ask Attnd panel remembers whether the person left it open or closed (Dec 10, 2026)."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("console", "0017_email_confirmation"),
    ]

    operations = [
        migrations.AddField(
            model_name="consolepreference",
            name="chat_panel_open",
            field=models.BooleanField(default=False),
        ),
    ]
