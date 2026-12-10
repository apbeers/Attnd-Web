"""Batch 7 billing: invoices, manual payments, approved upgrades, PDF, receipts, CSV, Stripe off / on (mocked)."""
from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
import json
import time
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from console.testing import TwoFactorClient
from events.models import Event, EventMember
from platform_admin import billing, plans
from platform_admin.models import EmailLog, Invoice, InvoiceCounter, PaymentRecord, UpgradeRequest


def signed(body, secret='whsec_x'):
    """A body and its Stripe-Signature header, made the way Stripe makes them (t=…,v1=HMAC-SHA256 of "t.body")."""
    payload = json.dumps(body)
    t = int(time.time())
    v1 = hmac.new(secret.encode(), f'{t}.{payload}'.encode(), hashlib.sha256).hexdigest()
    return payload, f't={t},v1={v1}'


def thin(event_type, related_id='cs_1'):
    """A thin event notification, as an event destination with payload "thin" sends it."""
    return {'id': 'evt_test_1', 'object': 'v2.core.event', 'type': event_type, 'created': '2026-12-10T12:00:00.000Z',
            'livemode': False, 'related_object': {'id': related_id, 'type': 'checkout_session',
                                                  'url': f'/v1/checkout/sessions/{related_id}'}}


class BillingTests(TestCase):
    def post_webhook(self, body, secret='whsec_x'):
        payload, header = signed(body, secret)
        return self.client.post(reverse('console:stripe_webhook'), data=payload, content_type='application/json',
                                HTTP_STRIPE_SIGNATURE=header, secure=True)

    def setUp(self):
        self.owner = User.objects.create_user('own', 'own@example.com', 'pw')
        start = timezone.now() + timedelta(days=5)
        self.event = Event.objects.create(name='Bill Fest', event_code='BILLF', user=self.owner, start_time=start,
                                          timezone='America/Chicago')
        self.client.force_login(self.owner)

    def test_numbers_are_sequential(self):
        a = billing.issue(self.event, 'standard')
        b = billing.issue(self.event, 'studio')
        year = timezone.now().year
        self.assertEqual((a.number, b.number), (f'ATT-{year}-0001', f'ATT-{year}-0002'))
        self.assertEqual(a.amount_usd, plans.prices()['standard'])
        self.assertEqual(a.billed_to, 'own@example.com')

    def test_a_deleted_invoices_number_never_comes_back(self):
        # The customer journey's cleanup (and deleting an event) deletes invoices: the counter keeps going.
        year = timezone.now().year
        a = billing.issue(self.event, 'standard')
        b = billing.issue(self.event, 'studio')
        b.delete()
        self.assertEqual(billing.issue(self.event, 'studio').number, f'ATT-{year}-0003')
        Invoice.objects.all().delete()
        self.event.delete()
        self.assertEqual(billing.next_number(), f'ATT-{year}-0004')
        self.assertNotEqual(a.number, f'ATT-{year}-0004')

    def test_each_year_counts_on_its_own_and_never_below_an_invoice_left(self):
        when = timezone.now().replace(year=2031)
        self.assertEqual(billing.next_number(when), 'ATT-2031-0001')
        self.assertEqual(billing.next_number(when.replace(year=2032)), 'ATT-2032-0001')
        Invoice.objects.create(number='ATT-2031-0040', event=self.event, plan='standard', description='by hand',
                               amount_usd=Decimal('1'))  # a row restored or added by hand: the counter skips it
        self.assertEqual(billing.next_number(when), 'ATT-2031-0041')
        self.assertEqual(InvoiceCounter.objects.get(year=2031).last, 41)

    def test_the_migration_starts_at_the_highest_number_ever_handed_out(self):
        from importlib import import_module
        from django.apps import apps
        migration = import_module('platform_admin.migrations.0008_invoice_counter')
        Invoice.objects.create(number='ATT-2030-0001', event=self.event, plan='standard', description='left',
                               amount_usd=Decimal('1'))
        Invoice.objects.create(number='ATT-2029-0007', event=self.event, plan='standard', description='left',
                               amount_usd=Decimal('1'))
        # ATT-2030-0003's invoice is gone (deleted), but its receipt email is still in the log.
        EmailLog.objects.create(kind='receipt', to='a@example.com', subject='Payment received · ATT-2030-0003 · Fest',
                                status=EmailLog.SENT)
        EmailLog.objects.create(kind='receipt', to='a@example.com', subject='Receipt ATT-2030-0002 · Fest',
                                status=EmailLog.SENT)
        migration.seed(apps, None)
        self.assertEqual(dict(InvoiceCounter.objects.values_list('year', 'last')), {2029: 7, 2030: 3})
        self.assertEqual(billing.next_number(timezone.now().replace(year=2030)), 'ATT-2030-0004')

    def test_manual_payment_applies_the_plan_once(self):
        invoice = billing.record_manual(self.event, 'studio', Decimal('450'), None, note='cheque')
        self.event.refresh_from_db()
        self.assertTrue(self.event.paid)
        self.assertEqual(self.event.plan, Event.PLAN_STUDIO)
        self.assertEqual(invoice.status, Invoice.PAID)
        self.assertEqual(PaymentRecord.objects.get().amount_usd, Decimal('450'))
        billing.mark_paid(invoice, Invoice.MANUAL)  # twice (a retried webhook): nothing doubles
        self.assertEqual(PaymentRecord.objects.count(), 1)

    def test_approved_upgrade_makes_a_paid_invoice(self):
        req = UpgradeRequest.objects.create(event=self.event, requested_by=self.owner, kind='standard',
                                            price_usd=Decimal('299'))
        plans.approve(req, None)
        self.assertEqual(Invoice.objects.get().status, Invoice.PAID)
        self.assertEqual(PaymentRecord.objects.count(), 1)

    def test_pdf_csv_and_page(self):
        invoice = billing.record_manual(self.event, 'standard', Decimal('299'), None)
        data = billing.pdf(invoice)
        self.assertTrue(data.startswith(b'%PDF-1.4') and data.rstrip().endswith(b'%%EOF'))
        self.assertIn(invoice.number.encode(), data)
        page = self.client.get(reverse('console:event_billing', args=[self.event.pk]), secure=True)
        self.assertContains(page, invoice.number)
        self.assertContains(page, "Payments aren't set up yet")
        pdf = self.client.get(reverse('console:event_invoice_pdf', args=[self.event.pk, invoice.number]), secure=True)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        csv = self.client.get(reverse('console:event_invoices_csv', args=[self.event.pk]), secure=True)
        self.assertIn(invoice.number, csv.content.decode())

    def test_send_receipt(self):
        invoice = billing.record_manual(self.event, 'standard', Decimal('299'), None)
        self.client.post(reverse('console:event_send_receipt', args=[self.event.pk]),
                         {'invoice': invoice.number, 'email': 'books@example.com'}, secure=True)
        message = [m for m in mail.outbox if invoice.number in m.subject][0]
        self.assertEqual(message.to, ['books@example.com'])
        self.assertEqual(message.attachments[0][2], 'application/pdf')

    def test_contributors_and_strangers_cannot_see_billing(self):
        helper = User.objects.create_user('c', 'c@example.com', 'pw')
        EventMember.objects.create(event=self.event, user=helper, role=EventMember.ROLE_CONTRIBUTOR)
        other = TwoFactorClient()
        other.force_login(helper)
        self.assertEqual(other.get(reverse('console:event_billing', args=[self.event.pk]), secure=True).status_code, 404)

    def test_pay_now_without_stripe_says_so(self):
        response = self.client.post(reverse('console:event_pay', args=[self.event.pk]), {'plan': 'standard'},
                                    secure=True, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.post(reverse('console:stripe_webhook'), secure=True).status_code, 404)

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
    def test_stripe_checkout_and_webhook(self):
        session = mock.Mock(id='cs_1', url='https://checkout.stripe.com/c/cs_1')
        with mock.patch('stripe.checkout.Session.create', return_value=session) as create:
            response = self.client.post(reverse('console:event_pay', args=[self.event.pk]), {'plan': 'standard'},
                                        secure=True, HTTP_ACCEPT='application/json')
        self.assertEqual(response.json()['url'], session.url)
        invoice = Invoice.objects.get()
        self.assertEqual(create.call_args.kwargs['line_items'][0]['price_data']['unit_amount'], 29900)
        self.assertEqual(create.call_args.kwargs['line_items'][0]['price_data']['product_data']['tax_code'], 'txcd_10103001')
        self.assertEqual(create.call_args.kwargs['managed_payments'], {'enabled': True})
        self.assertEqual(create.call_args.kwargs['mode'], 'payment')
        # A snapshot event (an event destination with payload "snapshot", or a classic webhook endpoint).
        event = {'id': 'evt_1', 'object': 'event', 'type': 'checkout.session.completed', 'data': {'object': {
            'id': 'cs_1', 'client_reference_id': invoice.number, 'metadata': {'invoice': invoice.number},
            'payment_status': 'paid', 'customer': 'cus_1'}}}
        ok = self.post_webhook(event)
        self.assertEqual(ok.status_code, 200)
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.method, invoice.stripe_customer), ('paid', 'stripe', 'cus_1'))
        # Paid by card: Billing offers Stripe's customer portal, which opens for that customer.
        page = self.client.get(reverse('console:event_billing', args=[self.event.pk]), secure=True)
        self.assertContains(page, reverse('console:event_billing_portal', args=[self.event.pk]))
        portal = mock.Mock(url='https://billing.stripe.com/p/session/x')
        with mock.patch('stripe.billing_portal.Session.create', return_value=portal) as create:
            opened = self.client.post(reverse('console:event_billing_portal', args=[self.event.pk]),
                                      {'invoice': invoice.number}, secure=True)
        self.assertRedirects(opened, portal.url, fetch_redirect_response=False)
        self.assertEqual(create.call_args.kwargs['customer'], 'cus_1')
        bad = self.post_webhook(event, secret='whsec_other')
        self.assertEqual(bad.status_code, 400)

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
    def test_a_thin_event_notification_retrieves_the_session_and_pays_once(self):
        # Production's event destination sends thin payloads: no data.object, only the session's id.
        invoice = billing.issue(self.event, 'standard', self.owner)
        invoice.stripe_session = 'cs_1'
        invoice.save()
        session = mock.Mock()  # a stripe object (not a dict)
        session.to_dict.return_value = {'id': 'cs_1', 'metadata': {'invoice': invoice.number},
                                        'payment_status': 'paid', 'customer': 'cus_1'}
        with mock.patch('stripe.checkout.Session.retrieve', return_value=session) as retrieve:
            first = self.post_webhook(thin('v1.checkout.session.completed'))
            again = self.post_webhook(thin('v1.checkout.session.completed'))  # Stripe delivers it twice
        self.assertEqual((first.status_code, again.status_code), (200, 200))
        self.assertEqual(retrieve.call_args.args, ('cs_1',))
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.method, invoice.stripe_customer), ('paid', 'stripe', 'cus_1'))
        self.assertEqual(PaymentRecord.objects.filter(event=self.event).count(), 1)
        self.assertEqual(len([m for m in mail.outbox if 'Payment received' in m.subject]), 1)
        # The return path completing the same session afterwards changes nothing either.
        billing.complete_session(session.to_dict())
        self.assertEqual(PaymentRecord.objects.filter(event=self.event).count(), 1)
        self.assertEqual(len([m for m in mail.outbox if 'Payment received' in m.subject]), 1)

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
    def test_webhook_failures_are_told_apart(self):
        invoice = billing.issue(self.event, 'standard', self.owner)
        with mock.patch('stripe.checkout.Session.retrieve') as retrieve:
            # Another thin type is acknowledged and ignored.
            self.assertEqual(self.post_webhook(thin('v1.charge.succeeded', 'ch_1')).status_code, 200)
            retrieve.assert_not_called()
            # A thin notification signed with another secret: 400, a bad signature.
            with mock.patch('diagnostics.log.caught') as caught:
                bad = self.post_webhook(thin('v1.checkout.session.completed'), secret='whsec_other')
            self.assertEqual(bad.status_code, 400)
            self.assertIsInstance(caught.call_args.args[0], billing.BadSignature)
            self.assertEqual(caught.call_args.kwargs['level'], 'warning')
            retrieve.assert_not_called()
            # Signed, but not JSON: a malformed payload, not a signature failure.
            body = 'not json'
            t = int(time.time())
            header = f"t={t},v1={hmac.new(b'whsec_x', f'{t}.{body}'.encode(), hashlib.sha256).hexdigest()}"
            with mock.patch('diagnostics.log.caught') as caught:
                malformed = self.client.post(reverse('console:stripe_webhook'), data=body,
                                             content_type='application/json', HTTP_STRIPE_SIGNATURE=header, secure=True)
            self.assertEqual(malformed.status_code, 400)
            self.assertIsInstance(caught.call_args.args[0], billing.MalformedPayload)
            self.assertEqual(caught.call_args.kwargs['detail'], 'not_json')
            # Stripe failing while the session is read: an error with its own type, 500 so Stripe retries.
            retrieve.side_effect = RuntimeError('stripe down')
            with mock.patch('diagnostics.log.caught') as caught:
                failed = self.post_webhook(thin('v1.checkout.session.completed'))
            self.assertEqual(failed.status_code, 500)
            self.assertIsInstance(caught.call_args.args[0], RuntimeError)
            self.assertNotIn('level', caught.call_args.kwargs)  # error level
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'open')

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
    def test_with_stripe_every_upgrade_is_paid_not_requested(self):
        from console.components import catalog_billing, catalog_more, catalog_website
        names = [(a['name'], a['fields'].get('plan')) for a in catalog_billing.event_billing(self.owner, event=self.event)['actions']]
        self.assertEqual(names, [('pay_invoice', 'standard'), ('pay_invoice', 'studio')])
        lifecycle = catalog_more.event_lifecycle(self.owner, event=self.event)
        if lifecycle['limit'].get('limited'):
            self.assertIsNone(lifecycle['limit_form'])
            self.assertIn('pay_invoice', [a['name'] for a in lifecycle['actions']])
        # A chat card's Pay now gets JSON with the checkout page to open (a redirect can't be followed by fetch).
        session = mock.Mock(id='cs_2', url='https://checkout.stripe.com/c/cs_2')
        with mock.patch('stripe.checkout.Session.create', return_value=session):
            response = self.client.post(reverse('console:event_pay', args=[self.event.pk]), {'plan': 'studio'},
                                        secure=True, HTTP_X_ATTND_COMPONENT='event_billing')
        self.assertEqual(response.json()['open'], session.url)

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
    def test_webhook_needs_this_servers_session_and_reads_stripe_objects(self):
        invoice = billing.issue(self.event, 'standard', self.owner)
        invoice.stripe_session = 'cs_mine'
        invoice.save()
        # Another server's session with the same number.
        self.post_webhook({'id': 'evt_2', 'object': 'event', 'type': 'checkout.session.completed', 'data': {'object': {
            'id': 'cs_other', 'metadata': {'invoice': invoice.number}, 'payment_status': 'paid'}}})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'open')
        # Back from Checkout (?paid=1) Billing asks Stripe itself.
        session = mock.Mock()
        session.to_dict.return_value = {'id': 'cs_mine', 'metadata': {'invoice': invoice.number}, 'payment_status': 'paid'}
        listed = mock.Mock()
        listed.to_dict.return_value = {'data': []}
        with mock.patch('stripe.checkout.Session.retrieve', return_value=session), \
                mock.patch('stripe.checkout.Session.list', return_value=listed):
            self.client.get(reverse('console:event_billing', args=[self.event.pk]) + '?paid=1', secure=True)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'paid')

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x', SITE_URL='https://dev.attnd.app')
    def test_a_paid_earlier_checkout_is_found_and_pay_now_never_charges_twice(self):
        invoice = billing.issue(self.event, 'standard', self.owner)
        invoice.stripe_session = 'cs_newer'  # a second Pay now replaced the first, paid session
        invoice.save()
        listed = mock.Mock()
        listed.to_dict.return_value = {'data': [{'id': 'cs_first', 'payment_status': 'paid',
                                                 'metadata': {'invoice': invoice.number, 'server': 'dev.attnd.app'}}]}
        with mock.patch('stripe.checkout.Session.list', return_value=listed), \
                mock.patch('stripe.checkout.Session.create') as create:
            response = self.client.post(reverse('console:event_pay', args=[self.event.pk]), {'plan': 'standard'},
                                        secure=True, HTTP_ACCEPT='application/json')
        create.assert_not_called()
        self.assertEqual(response.status_code, 409)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'paid')

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x', SITE_URL='https://dev.attnd.app')
    def test_a_reused_number_is_not_paid_by_an_older_events_session(self):
        # Before InvoiceCounter a deleted invoice's number came back (the customer journey's cleanup), and those older,
        # paid sessions still exist. One naming another event never pays this invoice: Pay now opens a new checkout.
        invoice = billing.issue(self.event, 'standard', self.owner)
        invoice.stripe_session = 'cs_x'  # a first checkout, declined
        invoice.save()
        listed = mock.Mock()
        listed.to_dict.return_value = {'data': [{'id': 'cs_old', 'payment_status': 'paid', 'metadata': {
            'invoice': invoice.number, 'server': 'dev.attnd.app', 'event_id': str(self.event.pk + 1000)}}]}
        retrieved = mock.Mock()
        retrieved.to_dict.return_value = {'id': 'cs_x', 'payment_status': 'unpaid', 'metadata': {}}
        session = mock.Mock(id='cs_new', url='https://checkout.stripe.com/c/cs_new')
        with mock.patch('stripe.checkout.Session.list', return_value=listed), \
                mock.patch('stripe.checkout.Session.retrieve', return_value=retrieved), \
                mock.patch('stripe.checkout.Session.create', return_value=session) as create:
            response = self.client.post(reverse('console:event_pay', args=[self.event.pk]), {'plan': 'standard'},
                                        secure=True, HTTP_ACCEPT='application/json')
        create.assert_called_once()
        self.assertEqual(response.json()['url'], session.url)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'open')

    @override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x', SITE_URL='https://dev.attnd.app')
    def test_a_stripe_payment_emails_the_owner_every_reference(self):
        invoice = billing.issue(self.event, 'standard', self.owner)
        intent = mock.Mock()
        intent.to_dict.return_value = {'id': 'pi_123', 'latest_charge': {
            'id': 'ch_456', 'payment_method_details': {'type': 'card', 'card': {'brand': 'visa', 'last4': '4242'}}}}
        session = {'id': 'cs_9', 'payment_status': 'paid', 'amount_total': 31395, 'payment_intent': 'pi_123',
                   'total_details': {'amount_tax': 1495}, 'metadata': {'invoice': invoice.number, 'server': 'dev.attnd.app'}}
        with mock.patch('stripe.PaymentIntent.retrieve', return_value=intent):
            billing.complete_session(session)
            billing.complete_session(session)  # a retried webhook: one email only
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, str(invoice.total_paid_usd), str(invoice.tax_usd), invoice.paid_method),
                         ('paid', '313.95', '14.95', 'Visa •••• 4242'))
        sent = [m for m in mail.outbox if 'Payment received' in m.subject]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0].to, ['own@example.com'])
        for text in ('pi_123', 'ch_456', 'cs_9', '313.95', '14.95', invoice.number, 'Visa'):
            self.assertIn(text, sent[0].body)
        self.assertEqual(sent[0].attachments[0][2], 'application/pdf')


class InvoiceNumberConcurrencyTests(TransactionTestCase):
    """Real transactions on separate connections: invoices made at the same moment never share a number."""

    def test_invoices_made_at_once_get_distinct_consecutive_numbers(self):
        import threading
        owner = User.objects.create_user('own', 'own@example.com', 'pw')
        event = Event.objects.create(name='Bill Fest', event_code='BILLC', user=owner,
                                     start_time=timezone.now() + timedelta(days=5), timezone='America/Chicago')
        start, numbers, errors = threading.Barrier(8), [], []

        def make():
            try:
                start.wait()
                numbers.append(billing.issue(event, 'standard').number)
            except Exception as exc:  # Not logged: collected and asserted below
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=make) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        year = timezone.now().year
        self.assertEqual(errors, [])
        self.assertEqual(sorted(numbers), [f'ATT-{year}-{n:04d}' for n in range(1, 9)])
        self.assertEqual(InvoiceCounter.objects.get(year=year).last, 8)


class KeptBillingTests(TestCase):
    """Owner, Dec 8, 2026: an event with a paid or open invoice (or a payment) can't be deleted anywhere; Hide instead.
    Void invoices go with their event; dev's test cleanups delete their own inside deleting_test_billing()."""

    def setUp(self):
        self.owner = User.objects.create_user('own', 'own@example.com', 'pw')
        self.event = Event.objects.create(name='Kept Fest', event_code='KEPTF', user=self.owner,
                                          start_time=timezone.now() - timedelta(days=3), timezone='America/Chicago')
        self.client = TwoFactorClient()
        self.client.force_login(self.owner)

    def paid(self):
        invoice = billing.issue(self.event, 'standard')
        billing.mark_paid(invoice, Invoice.MANUAL)
        return invoice

    def delete(self):
        return self.client.post(reverse('console:event_delete', args=[self.event.pk]),
                                {'confirm_code': self.event.event_code}, secure=True, follow=True)

    def test_paid_invoice_refuses_the_delete_and_offers_hide(self):
        invoice = self.paid()
        response = self.delete()
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertContains(response, 'can’t be deleted')
        self.assertContains(response, invoice.number)
        self.assertContains(response, 'Hide it instead')
        page = self.client.get(reverse('console:event_edit', args=[self.event.pk]), secure=True)
        self.assertNotContains(page, 'Delete permanently')
        self.assertContains(page, 'Hide from my lists')

    def test_the_model_protects_paid_invoices_and_payments_whatever_deletes(self):
        from django.db.models import ProtectedError
        invoice = self.paid()
        with self.assertRaises(ProtectedError):
            self.event.delete()
        with self.assertRaises(ProtectedError):
            Event.objects.filter(pk=self.event.pk).delete()  # a queryset delete (commands, the admin) too
        Invoice.objects.filter(pk=invoice.pk).update(status=Invoice.VOID)  # a payment alone is kept too
        with self.assertRaises(ProtectedError):
            Event.objects.filter(pk=self.event.pk).delete()
        self.assertTrue(Invoice.objects.filter(pk=invoice.pk).exists())

    def test_open_invoice_refuses_void_ones_go_with_the_event(self):
        invoice = billing.issue(self.event, 'standard')
        self.delete()
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertIn('can still be paid', billing.delete_refusal(self.event))
        Invoice.objects.filter(pk=invoice.pk).update(status=Invoice.VOID)
        self.assertEqual(billing.delete_refusal(self.event), '')
        self.delete()
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())
        self.assertFalse(Invoice.objects.filter(pk=invoice.pk).exists())
        self.assertEqual(billing.next_number(), f'ATT-{timezone.now().year}-0002')  # its number never comes back

    def test_ask_attnd_says_so_before_asking(self):
        from agent import summaries
        from agent.registry import registry
        from types import SimpleNamespace
        self.paid()
        text = summaries.delete_event(SimpleNamespace(event=self.event, args={}, action=registry()['writes']['delete_event']))
        self.assertIn('can’t be deleted', text)

    def test_test_cleanups_delete_their_own_billing_on_dev_only(self):
        from platform_admin.models import deleting_test_billing
        self.paid()
        with override_settings(SITE_URL='https://attnd.app'), self.assertRaises(RuntimeError):
            with deleting_test_billing():
                pass
        with override_settings(SITE_URL='https://dev.attnd.app'), deleting_test_billing():
            self.event.delete()
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(PaymentRecord.objects.exists())

    def test_trial_expiry_skips_events_with_kept_billing(self):
        from django.core.management import call_command
        import io
        trial = User.objects.create_user('trialuser', 'trial@example.com', 'pw')
        Event.objects.filter(pk=self.event.pk).update(user=trial, created_at=timezone.now() - timedelta(days=30))
        other = Event.objects.create(name='Old trial', event_code='OLDTR', user=trial, start_time=timezone.now())
        Event.objects.filter(pk=other.pk).update(created_at=timezone.now() - timedelta(days=30))
        self.paid()
        call_command('expire_trial_events', stdout=io.StringIO())
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertFalse(Event.objects.filter(pk=other.pk).exists())


class HideEventTests(TestCase):
    """Hide (owner, Dec 8, 2026): off the organizer's lists (Show hidden), billing reachable, a live event ends."""

    def setUp(self):
        self.owner = User.objects.create_user('own', 'own@example.com', 'pw')
        self.event = Event.objects.create(name='Hidden Fest', event_code='HIDEF', user=self.owner,
                                          start_time=timezone.now() + timedelta(days=3), timezone='America/Chicago',
                                          status=Event.STATUS_PUBLISHED)
        self.other = Event.objects.create(name='Shown Fest', event_code='SHOWF', user=self.owner,
                                          start_time=timezone.now() + timedelta(days=4), timezone='America/Chicago')
        self.client = TwoFactorClient()
        self.client.force_login(self.owner)
        self.invoice = billing.issue(self.event, 'standard')
        billing.mark_paid(self.invoice, Invoice.MANUAL)

    def status(self, action):
        return self.client.post(reverse('console:event_status', args=[self.event.pk]), {'action': action},
                                secure=True, follow=True)

    def test_hide_ends_a_live_event_and_leaves_the_lists(self):
        self.status('hide')
        self.event.refresh_from_db()
        self.assertIsNotNone(self.event.hidden_at)
        self.assertEqual(self.event.status, Event.STATUS_ARCHIVED)  # attendees see it as ended
        page = self.client.get(reverse('console:dashboard') + '?page=1', secure=True)
        self.assertNotContains(page, 'Hidden Fest')
        self.assertContains(page, 'Shown Fest')
        self.assertContains(page, 'Show hidden events (1)')
        shown = self.client.get(reverse('console:dashboard') + '?hidden=1&page=1', secure=True)
        self.assertContains(shown, 'Hidden Fest')
        # Billing, the invoice PDF and the event's own pages stay reachable.
        self.assertEqual(self.client.get(reverse('console:event_billing', args=[self.event.pk]), secure=True)
                         .status_code, 200)
        self.assertEqual(self.client.get(reverse('console:event', args=[self.event.pk]), secure=True).status_code, 200)
        pdf = self.client.get(reverse('console:event_invoice_pdf', args=[self.event.pk, self.invoice.number]), secure=True)
        self.assertEqual(pdf.status_code, 200)

    def test_chat_lists_leave_it_out_and_search_finds_it(self):
        from agent.components import events_json
        self.status('hide')
        self.assertNotIn('Hidden Fest', events_json(self.owner))
        found = events_json(self.owner, 'Hidden')
        self.assertIn('Hidden Fest', found)
        self.assertIn('Hidden', found)

    def test_show_again_keeps_the_status(self):
        self.status('hide')
        self.status('unhide')
        self.event.refresh_from_db()
        self.assertIsNone(self.event.hidden_at)
        self.assertEqual(self.event.status, Event.STATUS_ARCHIVED)  # "Make live again" is Publish

    def test_a_draft_stays_a_draft_and_contributors_cannot_hide(self):
        Event.objects.filter(pk=self.event.pk).update(status=Event.STATUS_DRAFT)
        helper = User.objects.create_user('help', 'help@example.com', 'pw')
        EventMember.objects.create(event=self.event, user=helper, role='contributor')
        self.client.force_login(helper)
        self.status('hide')
        self.event.refresh_from_db()
        self.assertIsNone(self.event.hidden_at)
        self.client.force_login(self.owner)
        self.status('hide')
        self.event.refresh_from_db()
        self.assertIsNotNone(self.event.hidden_at)
        self.assertEqual(self.event.status, Event.STATUS_DRAFT)
