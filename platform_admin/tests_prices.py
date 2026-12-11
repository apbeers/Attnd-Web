"""Per-event prices (set_event_price) and staff-made events (create_event / create_event_for_owner), Dec 10, 2026:
the price reaches every place an organizer sees or pays it, and the owner pays the event through Checkout."""
from decimal import Decimal
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from console.testing import TwoFactorClient
from events.models import Event
from platform_admin import billing, plans
from platform_admin.models import EventOverride, Invoice, PlatformSettings, UpgradeRequest
from platform_admin.tests_billing import signed

STRIPE = {'STRIPE_SECRET_KEY': 'sk_test_x', 'STRIPE_WEBHOOK_SECRET': 'whsec_x'}


@override_settings(ADMINS=[])
class EventPriceTests(TestCase):
    def setUp(self):
        self.su = User.objects.create_user('su', 'su@example.com', 'pw', is_superuser=True, is_staff=True)
        self.owner = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Half Fest', event_code='HALF1', user=self.owner,
                                          start_time=timezone.now(), timezone='America/Chicago')
        self.client = TwoFactorClient()
        self.client.force_login(self.su)

    def set_price(self, plan, price):
        return self.client.post(reverse('platform:event_price', args=[self.event.pk]), {'plan': plan, 'price': price})

    def fresh(self):
        return Event.objects.get(pk=self.event.pk)

    def test_falls_back_to_the_platform_price(self):
        self.assertEqual(plans.prices(self.event), {'standard': Decimal('299'), 'studio': Decimal('499')})
        EventOverride.objects.create(event=self.event, standard_price_usd=Decimal('0.50'))
        event = self.fresh()
        self.assertEqual(plans.prices(event), {'standard': Decimal('0.50'), 'studio': Decimal('499')})
        self.assertEqual((plans.price_label('standard', event), plans.price_label('standard')), ('$0.50', '$299'))
        self.assertIn('Standard price: $0.50', plans.override_details(event))

    def test_set_price_is_validated_logged_and_voids_open_invoices(self):
        old = billing.issue(self.event, 'standard')  # an open invoice at $299
        self.assertRedirects(self.set_price('standard', '0.49'), reverse('platform:event', args=[self.event.pk]),
                             fetch_redirect_response=False)
        self.assertFalse(EventOverride.objects.filter(event=self.event).exists())  # below Stripe's minimum
        self.set_price('standard', '0')  # free is a plan, not a $0 price
        self.assertFalse(EventOverride.objects.filter(event=self.event).exists())
        self.set_price('standard', '0.50')
        row = EventOverride.objects.get(event=self.event)
        self.assertEqual(row.standard_price_usd, Decimal('0.50'))
        self.assertTrue(LogEntry.objects.filter(user=self.su, object_id=str(row.pk)).exists())
        old.refresh_from_db()
        self.assertEqual(old.status, Invoice.VOID)
        new = billing.issue(self.fresh(), 'standard')
        self.assertEqual(new.amount_usd, Decimal('0.50'))
        # Back to the platform price: the $0.50 invoice is void now, the next one costs $299 again.
        self.set_price('standard', '')
        row.refresh_from_db()
        self.assertIsNone(row.standard_price_usd)
        new.refresh_from_db()
        self.assertEqual(new.status, Invoice.VOID)
        self.assertEqual(plans.prices(self.fresh())['standard'], Decimal('299'))

    def test_platform_admins_only(self):
        staff = User.objects.create_user('st', 'st@example.com', 'pw', is_staff=True)
        other = TwoFactorClient()
        other.force_login(staff)
        response = other.post(reverse('platform:event_price', args=[self.event.pk]), {'plan': 'standard', 'price': '1'})
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.owner)  # the organizer can't set their own price either
        self.assertEqual(self.set_price('standard', '1').status_code, 404)
        self.assertFalse(EventOverride.objects.filter(event=self.event).exists())

    def test_platform_page_shows_the_price_panel(self):
        self.set_price('studio', '12.50')
        page = self.client.get(reverse('platform:event', args=[self.event.pk]))
        self.assertContains(page, 'Price for this event')
        self.assertContains(page, '$12.50')
        self.assertContains(page, 'platform: $499')

    def test_request_and_labels_use_the_event_price(self):
        EventOverride.objects.create(event=self.event, standard_price_usd=Decimal('0.50'),
                                     studio_price_usd=Decimal('5'))
        event = self.fresh()
        req, _ = plans.request_upgrade(event, self.owner, 'standard')
        self.assertEqual(req.price_usd, Decimal('0.50'))
        from console.components.catalog_billing import event_billing
        card = event_billing(self.owner, event=event)
        # Without Stripe: an upgrade request, at this event's Studio price.
        self.assertEqual([a['label'] for a in card['actions']], ['Upgrade to Studio · $5'])

    @override_settings(**STRIPE)
    def test_owner_pays_the_event_price_through_checkout(self):
        self.set_price('standard', '0.50')
        owner = TwoFactorClient()
        owner.force_login(self.owner)
        from console.components.catalog_billing import event_billing
        labels = [a['label'] for a in event_billing(self.owner, event=self.fresh())['actions']]
        self.assertIn('Pay now · Standard $0.50', labels)
        session = mock.Mock(id='cs_half', url='https://checkout.stripe.com/c/cs_half')
        with mock.patch('stripe.checkout.Session.create', return_value=session) as create:
            response = owner.post(reverse('console:event_pay', args=[self.event.pk]), {'plan': 'standard'},
                                  HTTP_ACCEPT='application/json')
        self.assertEqual(response.json()['url'], session.url)
        self.assertEqual(create.call_args.kwargs['line_items'][0]['price_data']['unit_amount'], 50)
        invoice = Invoice.objects.get(status=Invoice.OPEN)
        self.assertEqual(invoice.amount_usd, Decimal('0.50'))
        event = {'type': 'checkout.session.completed', 'data': {'object': {
            'id': 'cs_half', 'metadata': {'invoice': invoice.number}, 'payment_status': 'paid', 'customer': 'cus_h',
            'amount_total': 50}}}
        payload, header = signed(event, STRIPE['STRIPE_WEBHOOK_SECRET'])
        owner.post(reverse('console:stripe_webhook'), data=payload, content_type='application/json',
                   HTTP_STRIPE_SIGNATURE=header)
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.total_paid_usd), (Invoice.PAID, Decimal('0.50')))
        self.assertTrue(self.fresh().paid)
        self.assertFalse(UpgradeRequest.objects.exists())  # self-serve: no request to approve

    def test_global_price_change_still_reaches_events_without_their_own(self):
        PlatformSettings.objects.create(pk=1, standard_price_usd=Decimal('349'))
        EventOverride.objects.create(event=self.event, studio_price_usd=Decimal('1'))
        event = self.fresh()
        self.assertEqual(plans.prices(event), {'standard': Decimal('349'), 'studio': Decimal('1')})


@override_settings(ADMINS=[])
class StaffEventTests(TestCase):
    def setUp(self):
        self.su = User.objects.create_user('su', 'su@example.com', 'pw', is_superuser=True, is_staff=True)
        self.client = TwoFactorClient()
        self.client.force_login(self.su)

    def create(self, **extra):
        data = {'for': 'self', 'name': 'Andrew Test', 'start': '2027-03-01', 'end': '2027-03-02',
                'timezone': 'America/Chicago', **extra}
        return self.client.post(reverse('platform:event_create'), data)

    def test_creates_a_regular_draft_event_you_own(self):
        response = self.create()
        event = Event.objects.get(name='Andrew Test')
        self.assertRedirects(response, reverse('platform:event', args=[event.pk]), fetch_redirect_response=False)
        self.assertEqual((event.user, event.status, event.testing_only, event.paid, event.timezone),
                         (self.su, Event.STATUS_DRAFT, False, False, 'America/Chicago'))
        start = timezone.localtime(event.start_time, timezone=__import__('zoneinfo').ZoneInfo('America/Chicago'))
        end = timezone.localtime(event.end_time, timezone=__import__('zoneinfo').ZoneInfo('America/Chicago'))
        self.assertEqual((start.hour, start.day, end.day, end.hour, end.minute), (0, 1, 2, 23, 59))
        self.assertEqual(plans.plan_of(event), plans.FREE)
        # The staff member is the owner: it is on their Your events and its Billing page opens.
        self.assertTrue(Event.objects.for_user(self.su, 'events.manage_event').filter(pk=event.pk).exists())
        self.assertEqual(self.client.get(reverse('console:event_billing', args=[event.pk])).status_code, 200)

    def test_owner_email_must_be_a_confirmed_account(self):
        self.create(**{'for': 'owner', 'owner_email': 'nobody@example.com'})
        self.assertFalse(Event.objects.filter(name='Andrew Test').exists())
        org = User.objects.create_user('org', 'org@example.com', 'pw')
        self.create(**{'for': 'owner', 'owner_email': 'ORG@example.com'})
        self.assertEqual(Event.objects.get(name='Andrew Test').user, org)

    def test_self_ignores_an_owner_email(self):
        User.objects.create_user('org', 'org@example.com', 'pw')
        self.create(owner_email='org@example.com')  # create_event (for=self) never hands the event to someone else
        self.assertEqual(Event.objects.get(name='Andrew Test').user, self.su)

    def test_bad_input_and_permissions(self):
        self.create(timezone='Mars/Base')
        self.create(start='2027-03-05', end='2027-03-01')
        self.assertFalse(Event.objects.exists())
        org = User.objects.create_user('org', 'org@example.com', 'pw')
        other = TwoFactorClient()
        other.force_login(org)
        response = other.post(reverse('platform:event_create'), {'for': 'self', 'name': 'X', 'start': '2027-03-01',
                                                                 'timezone': 'UTC'})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Event.objects.exists())


class RegistryTests(TestCase):
    def test_actions_are_registered_for_mcp_with_the_right_confirm(self):
        from agent.registry import registry
        writes = registry()['writes']
        self.assertTrue(writes['set_event_price'].confirm and writes['set_event_price'].mcp)
        self.assertTrue(writes['create_event_for_owner'].confirm)  # (through the gateway's run_action)
        self.assertEqual(writes['create_event_for_owner'].exposure['mcp'], 'catalog')
        self.assertFalse(writes['create_event'].confirm)
        self.assertTrue(writes['create_event'].mcp)
