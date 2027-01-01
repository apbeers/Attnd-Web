"""Emails under Azure's shared limit (docs/web/emails.md → Sending limits): a refused one is tried again, staff alerts
are combined and leave room, and dev sends only what somebody asked for."""
import base64
import json
from datetime import timedelta
from unittest import mock

import httpx
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from attnd import azure, staff_alerts
from console import mail as console_mail
from platform_admin import alerts, outbox
from platform_admin.models import EmailLog, StaffAlert, WaitingEmail


class AzureCase(TestCase):
    """Azure as a list of answers: each request takes the next one, then 202."""
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.answers, self.requests = [], []

        def answer(request):
            self.requests.append(json.loads(request.content) | {'id': request.headers.get('Operation-Id')})
            return self.answers.pop(0) if self.answers else httpx.Response(202)
        transport = httpx.MockTransport(answer)
        for change in (mock.patch.object(azure, 'client', lambda: httpx.Client(transport=transport)),
                       override_settings(
                           ACS_CONNECTION_STRING='endpoint=https://mail.example/;accesskey='
                                                 + base64.b64encode(b'key').decode(),
                           EMAIL_ENABLED=True, MAILERS={'default': {'BACKEND': 'console.mail.AzureEmailBackend'}})):
            change.enable() if hasattr(change, 'enable') else change.start()
            self.addCleanup(change.disable if hasattr(change, 'disable') else change.stop)

    def refuse(self, times=1, status=429, **headers):
        self.answers += [httpx.Response(status, headers=headers) for _ in range(times)]

    def later(self, **delta):
        return mock.patch.object(outbox.timezone, 'now', return_value=timezone.now() + timedelta(**delta))

    def statuses(self):
        return list(EmailLog.objects.order_by('pk').values_list('kind', 'status'))


class RetryTests(AzureCase):
    def test_a_refused_receipt_is_sent_later_as_it_was(self):
        self.refuse()
        sent = console_mail.send('receipt', ['ann@example.com'], 'Receipt', paragraphs=['Thanks'],
                                 attachments=[('r.pdf', b'%PDF', 'application/pdf')], fail_silently=False)
        self.assertEqual((sent, self.statuses()), (1, [('receipt', 'waiting')]))
        self.assertNotIn('Thanks', WaitingEmail.objects.get().sealed)
        self.assertEqual(outbox.flush(), 0)  # not due yet
        with self.later(minutes=2):
            self.assertEqual(outbox.flush(), 1)
        self.assertEqual(self.requests[0], self.requests[1])  # the same email under the same id: never two of them
        self.assertEqual((self.statuses(), WaitingEmail.objects.count()), ([('receipt', 'sent')], 0))

    def test_the_pause_azure_asks_for(self):
        self.refuse(**{'Retry-After': '900'})
        console_mail.send('receipt', ['ann@example.com'], 'Receipt')
        with self.later(minutes=10):
            self.assertEqual(outbox.flush(), 0)
        with self.later(minutes=16):
            self.assertEqual(outbox.flush(), 1)

    def test_a_second_refusal_stops_the_round_and_moves_the_rest(self):
        self.refuse(3)
        for n in range(3):
            console_mail.send('receipt', [f'p{n}@example.com'], 'Receipt')
        self.refuse()
        with self.later(minutes=5):
            outbox.flush()
            outbox.flush()
        self.assertEqual(len(self.requests), 4)
        with self.later(minutes=10):
            self.assertEqual(outbox.flush(), 3)

    def test_a_code_that_would_come_too_late_fails_at_once(self):
        self.refuse(**{'Retry-After': '3600'})
        with self.assertRaises(httpx.HTTPStatusError):
            console_mail.send('sign_in_code', ['ann@example.com'], 'Code 123456', fail_silently=False)
        self.assertEqual(self.statuses(), [('sign_in_code', 'failed')])

    def test_only_the_newest_code_waits_and_an_old_one_is_dropped(self):
        self.refuse(2)
        for _ in range(2):
            console_mail.send('sign_in_code', ['ann@example.com'], 'Code')
        self.assertEqual(self.statuses(), [('sign_in_code', 'failed'), ('sign_in_code', 'waiting')])
        with self.later(minutes=11):
            self.assertEqual(outbox.flush(), 0)
        self.assertEqual((len(self.requests), WaitingEmail.objects.count()), (2, 0))

    def test_a_final_error_is_not_tried_again(self):
        self.refuse(status=400)
        self.assertEqual(console_mail.send('receipt', ['ann@example.com'], 'Receipt'), 0)
        self.assertFalse(WaitingEmail.objects.exists())

    def test_optional_emails_stay_out_of_the_way(self):
        self.refuse()
        console_mail.send('receipt', ['ann@example.com'], 'Receipt')
        console_mail.send('import_done', ['ann@example.com'], 'Done')
        self.assertEqual(len(self.requests), 1)
        console_mail.send('password_reset', ['bob@example.com'], 'Reset')  # somebody waits for it: asked at once
        self.assertEqual(len(self.requests), 2)
        with self.later(minutes=15):
            self.assertEqual(outbox.flush(), 2)
        self.assertEqual([r['content']['subject'] for r in self.requests[2:]], ['Receipt', 'Done'])


@override_settings(STAFF_ALERTS_COMBINE=True, STAFF_ALERT_EMAILS=['boss@attnd.app'], ADMINS=[])
class CombinedAlertTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def fire(self, kind, number=1):
        return staff_alerts.send(kind, staff_alerts.reference(kind, number), f'{kind} {number}', ['What happened.'],
                                 '/console/', key=None)

    def after(self, **delta):
        return alerts.send_waiting(timezone.now() + timedelta(**delta))

    def test_a_burst_of_errors_is_one_email(self):
        for n in range(40):
            self.fire('error', n + 1)
        self.assertEqual((len(mail.outbox), self.after(minutes=5)), (0, 0))
        self.assertEqual(self.after(minutes=11), 40)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('40 alerts', mail.outbox[0].subject)
        self.assertIn(staff_alerts.reference('error', 1), mail.outbox[0].body)
        self.assertIn('15 more', mail.outbox[0].body)
        self.assertFalse(StaffAlert.objects.filter(due_at__isnull=False).exists())
        self.fire('error', 99)
        self.assertEqual(self.after(minutes=30), 0)  # one an hour
        cache.delete(alerts.LAST_SUMMARY)
        self.assertEqual(self.after(minutes=30), 1)
        self.assertEqual(mail.outbox[1].subject, f'error 99 [{staff_alerts.reference("error", 99)}]')

    def test_a_customer_who_waits_comes_through_at_once_up_to_the_cap(self):
        for n in range(6):
            self.fire('support', n + 1)
        self.assertEqual(len(mail.outbox), alerts.ALERTS_PER_HOUR)
        self.assertEqual(self.after(minutes=11), 6 - alerts.ALERTS_PER_HOUR)

    def test_things_to_know_wait_for_the_morning(self):
        self.fire('refund')
        due = StaffAlert.objects.get().due_at.astimezone(staff_alerts.time_zone())
        self.assertEqual((due.hour, due > timezone.now()), (alerts.DIGEST_HOUR, True))

    def test_alerts_wait_while_azure_refuses(self):
        cache.set(outbox.REFUSED, 'x', 60)
        self.assertEqual((self.fire('support'), self.after(minutes=11), len(mail.outbox)), (0, 0, 0))
        cache.delete(outbox.REFUSED)
        self.assertEqual(self.after(minutes=11), 1)

    def test_a_kind_switched_off_meanwhile_is_dropped(self):
        self.fire('error')
        with override_settings(STAFF_ALERTS_OFF=['error']):
            self.assertEqual(self.after(minutes=11), 0)
        self.assertIsNone(StaffAlert.objects.get().due_at)


@override_settings(EMAIL_QUIET=True, STAFF_ALERTS_COMBINE=True, STAFF_ALERT_EMAILS=['boss@attnd.app'])
class QuietTests(TestCase):
    def test_dev_sends_only_what_somebody_asked_for(self):
        User.objects.create_user('ann', 'ann@example.com')
        for kind in ('import_done', 'site_form_entry', 'new_sign_in', 'platform_alert'):
            self.assertEqual(console_mail.send(kind, ['ann@example.com'], 'x'), 0, kind)
        staff_alerts.send('support', staff_alerts.reference('support', 1), 'Help', 'x', '/console/')
        self.assertEqual(mail.outbox, [])
        self.assertEqual(StaffAlert.objects.get().summary, ['x'])
        for kind in ('sign_in_code', 'password_reset', 'email_confirm', 'invite', 'receipt'):
            self.assertEqual(console_mail.send(kind, ['ann@example.com'], 'x'), 1, kind)

    @override_settings(EMAIL_QUIET=None)
    def test_by_default_that_is_dev_alone(self):
        for name, quiet in (('dev', True), ('production', False)):
            with override_settings(ENVIRONMENT=name):
                self.assertEqual(console_mail.quiet(), quiet)
