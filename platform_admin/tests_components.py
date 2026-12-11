"""Platform billing as components (capabilities phase 6, Dec 11, 2026): the Platform's pricing, upgrade requests,
event billing, new event and customer pages draw components, so the chat and MCP cards show the same thing with
working buttons, and only platform admins see them."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.http import Http404
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from console import components as C
from console.testing import TwoFactorClient
from events.models import Event
from platform_admin import billing
from platform_admin.models import Invoice, PaymentRecord, UpgradeRequest

NAMES = ('platform_pricing', 'upgrade_request_row', 'platform_event_overrides', 'platform_event_billing',
         'platform_event', 'platform_new_event', 'customer_row', 'customer_detail')


@override_settings(ADMINS=[])
class PlatformComponentTests(TestCase):
    def setUp(self):
        self.su = User.objects.create_user('su', 'su@example.com', 'pw', is_superuser=True, is_staff=True)
        self.staff = User.objects.create_user('st', 'st@example.com', 'pw', is_staff=True)
        self.owner = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Half Fest', event_code='HALF1', user=self.owner,
                                          start_time=timezone.now(), timezone='America/Chicago')
        self.request_row = UpgradeRequest.objects.create(event=self.event, requested_by=self.owner, kind='standard',
                                                         price_usd=Decimal('299'))
        payment = PaymentRecord.objects.create(event=self.event, plan='standard', amount_usd=Decimal('299'),
                                               recorded_by=self.su)
        invoice = billing.issue(self.event, 'standard')
        Invoice.objects.filter(pk=invoice.pk).update(status=Invoice.PAID, paid_at=timezone.now(), payment=payment)
        self.client = TwoFactorClient()
        self.client.force_login(self.su)

    def ids(self, name):
        comp = C.get(name)
        values = {'event_id': self.event.pk, 'upgrade_request_id': self.request_row.pk, 'customer_id': self.owner.pk}
        return {k: values[k] for k in comp.ids}

    def test_each_draws_on_a_page_and_in_the_chat(self):
        request = RequestFactory().get('/')
        request.user = self.su
        for name in NAMES:
            with self.subTest(name):
                data = C.load(self.su, name, self.ids(name))
                for surface in ('page', 'chat'):
                    self.assertTrue(C.render(name, data, request, surface=surface).strip())

    def test_only_platform_admins(self):
        for name in NAMES:
            with self.subTest(name), self.assertRaises(Http404):
                C.load(self.staff, name, self.ids(name))

    def test_billing_offers_the_refund_and_its_forms_post_to_their_capabilities(self):
        data = C.load(self.su, 'platform_event_billing', {'event_id': self.event.pk})
        self.assertIsNotNone(data['refund_form'])
        self.assertEqual({data[k]['confirm_action'] for k in ('price_form', 'payment_form', 'refund_form', 'invoice_form')},
                         {'set_event_price', 'record_payment', 'refund_invoice', 'send_invoice'})
        self.assertEqual(data['payment_form']['action'], reverse('platform:record_payment', args=[self.event.pk]))

    def test_request_row_buttons_resolve(self):
        data = C.load(self.su, 'upgrade_request_row', {'upgrade_request_id': self.request_row.pk})
        self.assertEqual({a['name'] for a in data['actions']}, {'approve_upgrade_request', 'decline_upgrade_request'})
        self.assertTrue(all(a['confirm'] and a['url'] for a in data['actions']))

    def test_the_pages_draw_them(self):
        for url, marker in ((reverse('platform:event', args=[self.event.pk]), 'component--platform_event_billing'),
                            (reverse('platform:event', args=[self.event.pk]), 'component--platform_event_overrides'),
                            (reverse('platform:customer', args=[self.owner.pk]), 'component--customer_detail'),
                            (reverse('platform:home') + '?tab=pricing', 'component--platform_pricing'),
                            (reverse('platform:home') + '?tab=requests', 'component--upgrade_request_row'),
                            (reverse('platform:home') + '?tab=events', 'component--platform_new_event')):
            with self.subTest(url, marker=marker):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, marker)
