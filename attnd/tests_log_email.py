"""The email to ADMINS: only for a database that is down, once an hour, and a refused one never breaks the answer."""
import logging
import tempfile
from pathlib import Path
from unittest import mock

from django.core import mail
from django.db import OperationalError
from django.test import SimpleTestCase, override_settings

from attnd import log_email


def record(error=None):
    error = error or OperationalError('down')
    return logging.LogRecord('django.request', logging.ERROR, __file__, 1, 'boom', (), (type(error), error, None))


@override_settings(ADMINS=['admin@example.com'])
class AdminEmailTests(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(log_email, 'marker', lambda: Path(folder.name) / 'sent')
        patch.start()
        self.addCleanup(patch.stop)
        self.handler = log_email.AdminEmailHandler()

    def test_a_burst_is_one_email(self):
        for _ in range(50):
            self.handler.emit(record())
        self.assertEqual(len(mail.outbox), 1)

    def test_other_errors_are_staff_alerts_not_emails(self):
        self.handler.emit(record(ValueError('x')))
        with override_settings(EMAIL_QUIET=True):
            self.handler.emit(record())
        self.assertEqual(mail.outbox, [])

    def test_a_refused_email_does_not_raise(self):
        with mock.patch('django.core.mail.mail_admins', side_effect=OSError('429')), \
                mock.patch.object(self.handler, 'handleError') as handled:
            self.handler.emit(record())
        handled.assert_called_once()

    def test_a_foreign_host_name_sends_no_email(self):
        logger = logging.getLogger('django.security.DisallowedHost')
        self.assertFalse(logger.propagate)
        self.assertNotIn(log_email.AdminEmailHandler, [type(h) for h in logger.handlers])
