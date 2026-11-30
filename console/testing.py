"""Test helpers."""
from django.test import Client

import time

from console import recent_auth, twofactor


class TwoFactorClient(Client):
    """A test client whose login()/force_login() also complete the two-factor step, for tests about
    something else that sign in as staff or superusers (console/twofactor.py)."""

    def _login(self, user, backend=None):
        super()._login(user, backend)
        session = self.session
        session[twofactor.SESSION_KEY] = str(user.pk)
        session[recent_auth.KEY] = time.time()  # a fresh full sign-in (recent-sign-in checks pass)
        session.save()


def emailed_code(to=None) -> str:
    """The 6-digit code in the latest email (to `to`, when given) in the test outbox."""
    import re

    from django.core import mail
    messages = [m for m in mail.outbox if to is None or to in m.to]
    return re.search(r'\b(\d{6})\b', messages[-1].subject).group(1)


def confirm_email(client, to=None, **extra):
    """Enter the emailed confirmation code on Check your email (console/email_confirm.py), like the person would."""
    from django.urls import reverse
    return client.post(reverse('confirm_email'), {'code': emailed_code(to)}, **extra)
