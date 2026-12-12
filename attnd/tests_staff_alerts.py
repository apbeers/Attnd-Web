"""Staff alerts (attnd/staff_alerts.py): references, the on / off switch, recipients and the email."""
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase, override_settings

from attnd import staff_alerts


# SITE_URL stays as it is: the logs' process facts (diagnostics.context.process) are cached per process.
@override_settings(ADMINS=[('A', 'fallback@example.com')])
class StaffAlertTests(TestCase):
    def test_references(self):
        env = staff_alerts.env().upper()
        self.assertEqual(staff_alerts.reference('error', 42, 918273), f'ATTND-ERR-{env}-42-918273')
        self.assertEqual(staff_alerts.reference('error', 42, 918273, env_name='dev'), 'ATTND-ERR-DEV-42-918273')
        self.assertEqual(staff_alerts.reference('error', 42, None, env_name='prod'), 'ATTND-ERR-PROD-42')
        found = staff_alerts.parse('Fwd: [Attnd dev] x [attnd-err-dev-42-918273]')
        self.assertEqual(found, {'kind': 'error', 'env': 'dev', 'ids': [42, 918273], 'ref': 'ATTND-ERR-DEV-42-918273'})
        self.assertEqual(staff_alerts.parse('ATTND-ERR-7')['ids'], [7])
        self.assertIsNone(staff_alerts.parse('ATTND-NOPE-DEV-1'))  # an unknown prefix
        self.assertIsNone(staff_alerts.parse('ATTND-ERR-DEV-1', kind='other'))
        prefixes = [k.prefix for k in staff_alerts.KINDS.values()]
        self.assertEqual(len(prefixes), len(set(prefixes)))

    def test_recipients_and_switch(self):
        with override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app']):
            self.assertEqual(staff_alerts.recipients('error'), ['fallback@example.com', 'andrew@attnd.app'])
            user = User.objects.create_user('a', 'Andrew@attnd.app')
            user.groups.add(Group.objects.get(name='Platform admins'))
            self.assertEqual(staff_alerts.recipients('error'), ['Andrew@attnd.app'])  # each address once
            with override_settings(STAFF_ALERTS_OFF=['error']):
                self.assertFalse(staff_alerts.enabled('error'))
                self.assertEqual(staff_alerts.send('error', 'ATTND-ERR-DEV-1', 'S', 'x', '/console/'), 0)
        self.assertEqual(mail.outbox, [])

    def test_a_superuser_without_the_role_gets_no_alerts(self):
        """Owner, Dec 12, 2026: alerts go to the role and STAFF_ALERT_EMAILS only, never to a superuser's personal
        address just because a superuser has every permission."""
        User.objects.create_user('su', 'personal@example.org', is_superuser=True, is_staff=True)
        User.objects.create_user('st', 'staffer@example.org', is_staff=True)
        with override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app'], ADMINS=[('A', 'andrew@attnd.app')]):
            for kind in staff_alerts.KINDS:
                self.assertEqual(staff_alerts.recipients(kind), ['andrew@attnd.app'], kind)
            from studio import safety
            safety._mail_staff('Reports', 'x')  # Studio's report alert: the reviewers, not every staff account
            self.assertEqual(staff_alerts.send('signup', 'ATTND-SGN-DEV-1', 'S', 'x', '/console/'), 1)
        self.assertEqual([m.to for m in mail.outbox], [['andrew@attnd.app'], ['andrew@attnd.app']])
        su = User.objects.get(username='su')
        su.groups.add(Group.objects.get(name='Platform admins'))  # given the role: then it does get them
        with override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app']):
            self.assertEqual(staff_alerts.recipients('error'), ['personal@example.org', 'andrew@attnd.app'])

    def test_the_email(self):
        sent = staff_alerts.send('error', 'ATTND-ERR-DEV-1-2', 'Something', ['First.', 'Second.'], '/console/x/?ref=1',
                                 context=[('Request', 'req-1'), ('Task', '')], link_label='Open')
        self.assertEqual(sent, 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, 'Something [ATTND-ERR-DEV-1-2]')
        self.assertIn('Reference: ATTND-ERR-DEV-1-2\nRequest: req-1\n', message.body)
        self.assertNotIn('Task:', message.body)
        self.assertIn(f'{settings.SITE_URL}/console/x/?ref=1', message.body)
        self.assertIn(f'Heroku app {staff_alerts.HEROKU_APPS[staff_alerts.env()]}', message.body)
        from platform_admin.models import EmailLog
        self.assertEqual(EmailLog.objects.get().subject, 'Something [ATTND-ERR-DEV-1-2]')

    def test_the_emails_log_keeps_long_reference_ids(self):
        with override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app']):
            self.assertEqual(staff_alerts.send('error', 'ATTND-ERR-DEV-12-918273', 'S', 'x', '/console/'), 2)
        from platform_admin.models import EmailLog
        self.assertEqual(set(EmailLog.objects.values_list('subject', flat=True)), {'S [ATTND-ERR-DEV-12-918273]'})
