"""Attnd is a service of the LLC (settings.LEGAL_NAME, owner Nov 29, 2026): the name stays on every surface a
customer sees, so nothing reads as one person's service."""

from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

LLC = 'Attnd, LLC'


@override_settings(LEGAL_NAME=LLC, LEGAL_ADDRESS='PO Box 1, Fort Worth, TX')
class LegalNameTests(TestCase):
    def test_public_pages_name_the_llc(self):
        for name in ('home:home_page', 'home:privacy', 'console:signup', 'login'):
            body = self.client.get(reverse(name), secure=True, follow=True).content.decode()
            self.assertIn(LLC, body, name)
        self.assertIn('Attnd is a service of Attnd, LLC, PO Box 1', self.client.get(reverse('home:home_page'), secure=True).content.decode())

    def test_emails_and_invoices_name_the_llc(self):
        from django.contrib.auth.models import User

        from console import mail
        from events.models import Event
        from platform_admin import billing
        text, html = mail.render('receipt', 'Hi')
        self.assertIn(LLC, text)
        self.assertIn(LLC, html)
        owner = User.objects.create_user('o', 'o@example.com', 'pw')
        event = Event.objects.create(name='Fest', event_code='LLCF', user=owner, start_time=timezone.now())
        invoice = billing.issue(event, 'standard', owner)
        self.assertIn(b'Attnd, LLC', billing.pdf(invoice))
        self.assertIn(b'PO Box 1', billing.pdf(invoice))
        self.assertEqual(invoice.amount_usd > Decimal('0'), True)

    def test_hosted_sites_name_the_llc(self):
        from studio import hosting
        import inspect
        self.assertIn('LEGAL_NAME', inspect.getsource(hosting))
