"""Error emails to ADMINS: none for a foreign host name, and a refused email never breaks the answer."""
import logging
from unittest import mock

from django.core import mail
from django.test import SimpleTestCase, override_settings

from attnd.log_email import AdminEmailHandler


def record():
    return logging.LogRecord('django.request', logging.ERROR, __file__, 1, 'boom', (), None)


@override_settings(ADMINS=['admin@example.com'])
class AdminEmailTests(SimpleTestCase):
    def test_an_error_is_emailed(self):
        AdminEmailHandler().emit(record())
        self.assertEqual(len(mail.outbox), 1)

    def test_a_refused_email_does_not_raise(self):
        with mock.patch('django.core.mail.mail_admins', side_effect=OSError('429')), \
                mock.patch.object(AdminEmailHandler, 'handleError') as handled:
            AdminEmailHandler().emit(record())
        handled.assert_called_once()

    def test_a_foreign_host_name_sends_no_email(self):
        logger = logging.getLogger('django.security.DisallowedHost')
        self.assertFalse(logger.propagate)
        self.assertNotIn(AdminEmailHandler, [type(h) for h in logger.handlers])
