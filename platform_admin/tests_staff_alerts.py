"""Staff alerts, every kind (attnd/staff_alerts.py; docs/web/emails.md → Staff alerts): each fires where its thing
happens, its reference parses back to its kind, its link opens for staff only, it is sent once (dedupe / throttle),
and the Platform switch and STAFF_ALERTS_OFF turn it off."""
import hashlib
import hmac
import json
import time
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from attnd import staff_alerts
from console.testing import TwoFactorClient
from events.models import Device, Event
from platform_admin import alerts, billing, visits
from platform_admin.models import EmailLog, Invoice, PlatformSettings, StaffAlert, VisitSession

UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 '
      'Mobile/15E148 Safari/604.1')


@override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app'], STAFF_ALERTS_OFF=[], SITE_URL='https://dev.attnd.app',
                   ALLOWED_HOSTS=['*'])
class AlertCase(TestCase):
    def setUp(self):
        self.su = User.objects.create_user('su', 'boss@attnd.app', 'pw', is_superuser=True, is_staff=True)
        self.owner = User.objects.create_user('maria', 'maria@riverfest.org', 'pw')
        self.event = Event.objects.create(name='River Fest', event_code='RIVRF', user=self.owner,
                                          start_time=timezone.now() + timedelta(days=5), timezone='America/Chicago')
        mail.outbox.clear()
        StaffAlert.objects.all().delete()

    def sent(self, kind, count=1):
        """The kind's one alert: logged, emailed to the owner's mailbox with its reference, the reference parses."""
        rows = list(StaffAlert.objects.filter(kind=kind))
        self.assertEqual(len(rows), count, [r.subject for r in StaffAlert.objects.all()])
        row = rows[0]
        found = staff_alerts.parse(row.ref)
        self.assertEqual(found['kind'], kind)
        self.assertEqual(found['ref'], row.ref)
        emails = [m for m in mail.outbox if row.ref in m.subject]
        self.assertTrue(emails, f'no email for {row.ref}')
        self.assertIn('andrew@attnd.app', [to for m in emails for to in m.to])
        self.assertIn(f'Reference: {row.ref}', emails[0].body)
        self.assertEqual(EmailLog.objects.filter(subject__contains=row.ref).values('kind').first()['kind'],
                         staff_alerts.KINDS[kind].mail_kind)
        return row

    def staff_only(self, row):
        """The alert's link opens for a superuser (2FA) and not for an organizer."""
        link = row.link.removeprefix('https://dev.attnd.app')
        self.assertTrue(link.startswith('/console/'), row.link)
        staff = TwoFactorClient()
        staff.force_login(self.su)
        self.assertEqual(staff.get(link, secure=True).status_code, 200, link)
        organizer = TwoFactorClient()
        organizer.force_login(self.owner)
        self.assertIn(organizer.get(link, secure=True).status_code, (302, 403, 404), link)

    def off(self, kind, fire):
        """Off on Platform → Staff alerts, then off by STAFF_ALERTS_OFF: nothing is sent or logged."""
        StaffAlert.objects.all().delete()
        settings_row = PlatformSettings.load()
        settings_row.staff_alerts_off = [kind]
        settings_row.save()
        fire()
        self.assertFalse(StaffAlert.objects.filter(kind=kind).exists())
        settings_row.staff_alerts_off = []
        settings_row.save()
        with override_settings(STAFF_ALERTS_OFF=[kind]):
            fire()
        self.assertFalse(StaffAlert.objects.filter(kind=kind).exists())
        with override_settings(STAFF_ALERTS_OFF=['all']):
            self.assertFalse(staff_alerts.enabled(kind))


class SenderTests(AlertCase):
    def test_every_kind_has_a_mail_kind_a_unique_prefix_and_a_group(self):
        from console import mail as console_mail
        prefixes = [k.prefix for k in staff_alerts.KINDS.values()]
        self.assertEqual(len(prefixes), len(set(prefixes)))
        for name, k in staff_alerts.KINDS.items():
            self.assertIn(k.mail_kind, console_mail.KINDS, name)
            self.assertIn(k.group, staff_alerts.GROUPS, name)
            self.assertEqual(staff_alerts.parse(staff_alerts.reference(name, 7, 8))['kind'], name)

    def test_one_key_is_one_email(self):
        first = staff_alerts.send('signup', 'ATTND-SGN-DEV-1', 'Hello', 'x', '/console/', key='once')
        self.assertGreaterEqual(first, 1)
        for _ in range(2):
            self.assertEqual(staff_alerts.send('signup', 'ATTND-SGN-DEV-1', 'Hello', 'x', '/console/', key='once'), 0)
        self.assertEqual(StaffAlert.objects.count(), 1)
        self.assertEqual(len(mail.outbox), first)

    def test_test_accounts_are_not_customers(self):
        for n, email in enumerate(('a@example.com', 'b@sub.example.org', 'journey-1@attnd.app', 'x@attnd.test',
                                   'y@shop.invalid')):
            self.assertFalse(staff_alerts.is_customer(User.objects.create_user(f't{n}', email)), email)
        self.assertTrue(staff_alerts.is_customer(self.owner))
        self.assertFalse(staff_alerts.is_customer(self.su))


class SettingsPageTests(AlertCase):
    def test_the_page_lists_every_kind_and_saves_the_switches(self):
        client = TwoFactorClient()
        client.force_login(self.su)
        page = client.get(reverse('platform:staff_alerts'), secure=True).content.decode()
        for name in staff_alerts.KINDS:
            self.assertIn(f'value="{name}"', page)
        on = [k for k in staff_alerts.KINDS if k not in ('visitor', 'visitor_digest')]
        client.post(reverse('platform:staff_alerts_save'), {'on': on}, secure=True)
        self.assertEqual(sorted(PlatformSettings.load().staff_alerts_off), ['visitor', 'visitor_digest'])
        self.assertFalse(staff_alerts.enabled('visitor'))
        self.assertTrue(staff_alerts.enabled('claim'))
        organizer = TwoFactorClient()
        organizer.force_login(self.owner)
        self.assertIn(organizer.get(reverse('platform:staff_alerts'), secure=True).status_code, (302, 403, 404))

    def test_a_ref_shows_the_alert_and_the_banner(self):
        staff_alerts.send('signup', staff_alerts.reference('signup', 5), 'New organizer: x', ['Para one.'],
                          reverse('platform:staff_alerts'), context=[('Who', 'x@y.co')])
        ref = StaffAlert.objects.get().ref
        client = TwoFactorClient()
        client.force_login(self.su)
        page = client.get(reverse('platform:staff_alerts') + f'?ref={ref.lower()}', secure=True).content.decode()
        self.assertIn('Para one.', page)
        self.assertIn('x@y.co', page)
        self.assertIn('data-staff-alert', page)  # the banner every Platform page shows for ?ref=

    def test_the_reads(self):
        staff_alerts.send('signup', staff_alerts.reference('signup', 5), 'New organizer: x', ['Para one.'], '/console/')
        ref = StaffAlert.objects.get().ref
        self.assertEqual(alerts.tool({'ref': ref})['alerts'][0]['summary'], ['Para one.'])
        self.assertIn('error', alerts.tool({'ref': 'nope'}))
        listed = alerts.tool({})
        self.assertEqual(len(listed['kinds']), len(staff_alerts.KINDS))
        self.assertEqual(listed['alerts'][0]['ref'], ref)
        self.assertEqual(alerts.visitors_tool({'day': '2026-12-10'})['sessions'], [])


# --- Customers --------------------------------------------------------------------------------------------------

class CustomerAlertTests(AlertCase):
    def test_claim(self):
        from prospects import claims
        claimer = User.objects.create_user('sam', 'sam@riverfest.org', 'pw')
        free = Event.objects.create(name='Unowned Fest', event_code='UNOWN', start_time=timezone.now())
        with mock.patch('prospects.claims.claimable', return_value=True):
            claims.request_claim(claimer, free, {'email': 'sam@riverfest.org', 'role': 'Organizer'})
        row = self.sent('claim')
        self.assertIn('Unowned Fest', row.subject)
        self.staff_only(row)
        from prospects.models import ClaimRequest
        self.off('claim', lambda: claims.alert(ClaimRequest.objects.get()))

    def test_upgrade(self):
        from platform_admin import plans
        from platform_admin.models import UpgradeRequest
        plans.request_upgrade(self.event, self.owner, 'standard', 'Please')
        req = UpgradeRequest.objects.get()
        row = self.sent('upgrade')
        self.assertIn('River Fest', row.subject)
        self.staff_only(row)
        self.off('upgrade', lambda: plans.alert(req))

    def test_publish_review(self):
        from studio import safety
        from studio.models import Site, SiteVersion
        site = Site.objects.create(event=self.event, slug='river-fest')
        version = SiteVersion.objects.create(site=site, number=3, files={'index.html': '<p>x</p>'})
        safety.hold(site, version, self.owner, ['Looks like a login form'])
        row = self.sent('publish_review')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [site.pk, 3])
        self.staff_only(row)
        safety.hold(site, version, self.owner, ['again'])  # the same version held again: one email
        self.sent('publish_review')

    @override_settings(SIGNUPS_OPEN=True)
    def test_signup(self):
        self.client.post(reverse('console:signup'), {'email': 'new@harvestfair.com', 'password': 'a-strong-password-123'},
                         secure=True, HTTP_USER_AGENT=UA)
        row = self.sent('signup')
        self.assertIn('new@harvestfair.com', row.subject)
        self.staff_only(row)
        self.client.post(reverse('console:signup'), {'email': 'ci@example.com', 'password': 'a-strong-password-123'},
                         secure=True)
        self.sent('signup')  # a test address is not a customer

    def test_new_event(self):
        with self.captureOnCommitCallbacks(execute=True):
            event = Event.objects.create(name='Harvest Fair', event_code='HARVF', user=self.owner,
                                         start_time=timezone.now() + timedelta(days=20), timezone='America/Chicago',
                                         source_urls=['https://harvestfair.com'])
        row = self.sent('new_event')
        self.assertIn('imported with AI', row.summary[0])
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [event.pk])
        self.staff_only(row)
        with self.captureOnCommitCallbacks(execute=True):
            Event.objects.create(name='Staff test', event_code='STFTS', user=self.su, start_time=timezone.now())
        self.sent('new_event')  # staff events don't alert
        self.off('new_event', lambda: alerts.new_event_alert(event.pk))

    def test_support(self):
        from agent.models import SupportMessage
        client = TwoFactorClient()
        client.force_login(self.owner)
        with mock.patch('console.mail.email_enabled', return_value=True):
            data = client.post(reverse('agent:contact'), {'message': 'My import is stuck', 'page': '/console/'},
                               secure=True).json()
        self.assertTrue(data['sent'])
        row = self.sent('support')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [SupportMessage.objects.get().pk])
        self.assertEqual([m for m in mail.outbox if row.ref in m.subject][0].reply_to, ['maria@riverfest.org'])
        self.staff_only(row)

    @override_settings(API_KEY='alert-key', STATIC_API_KEY_ENABLED=True)
    def test_answer_report(self):
        """API-033: a reported Ask Attnd answer alerts once an hour per event, however many reports arrive."""
        from django.core.cache import cache

        from diagnostics.models import AnswerReport
        cache.clear()

        def fire(answer='Taco Row is closed.'):
            return self.client.post(f'/api/v2/events/{self.event.id}/assistant/reports/',
                                    json.dumps({'answer': answer, 'reason': 'wrong', 'device_id': 'd-1'}),
                                    content_type='application/json', secure=True,
                                    HTTP_AUTHORIZATION='Bearer alert-key')
        with mock.patch('console.mail.email_enabled', return_value=True):
            self.assertEqual(fire().status_code, 200)
            self.assertEqual(fire('A second report').status_code, 200)
        row = self.sent('answer_report')
        first = AnswerReport.objects.order_by('pk').first()
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [self.event.id, first.pk])
        self.assertIn('River Fest', row.subject)
        self.assertEqual(AnswerReport.objects.count(), 2)
        self.staff_only(row)
        self.off('answer_report', fire)


# --- Money ------------------------------------------------------------------------------------------------------

@override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
class MoneyAlertTests(AlertCase):
    def paid_invoice(self):
        invoice = billing.issue(self.event, 'standard', amount=Decimal('299'))
        invoice = billing.mark_paid(invoice, Invoice.STRIPE)
        invoice.stripe_payment_intent, invoice.stripe_charge = 'pi_1', 'ch_1'
        invoice.total_paid_usd = Decimal('299')
        invoice.save()
        return invoice

    def test_payment(self):
        invoice = billing.issue(self.event, 'standard', self.owner)
        session = {'id': 'cs_9', 'payment_status': 'paid', 'amount_total': 29900, 'payment_intent': '',
                   'metadata': {'invoice': invoice.number, 'server': 'dev.attnd.app'}}
        with self.captureOnCommitCallbacks(execute=True):
            billing.complete_session(session)
            billing.complete_session(session)  # a retried webhook
        row = self.sent('payment')
        self.assertIn('River Fest', row.subject)
        self.staff_only(row)

    def test_payment_failed(self):
        invoice = billing.issue(self.event, 'standard', self.owner)
        invoice.stripe_session = 'cs_7'
        invoice.save()
        session = {'id': 'cs_7', 'metadata': {'invoice': invoice.number}}
        with self.captureOnCommitCallbacks(execute=True):
            billing.payment_failed('checkout.session.expired', session)
            billing.payment_failed('checkout.session.expired', session)
        row = self.sent('payment_failed')
        self.assertIn('Checkout expired', row.summary[0])
        self.staff_only(row)
        # A declined PaymentIntent: its session is looked up.
        listed = mock.Mock()
        listed.to_dict.return_value = {'data': [session]}
        with mock.patch('stripe.checkout.Session.list', return_value=listed), \
                self.captureOnCommitCallbacks(execute=True):
            billing.payment_failed('payment_intent.payment_failed',
                                   {'id': 'pi_5', 'last_payment_error': {'message': 'Card declined',
                                                                         'decline_code': 'insufficient_funds'}})
        self.assertEqual(StaffAlert.objects.filter(kind='payment_failed').count(), 2)

    def test_the_webhook_routes_failures_and_disputes(self):
        invoice = self.paid_invoice()
        body = {'id': 'evt_1', 'type': 'charge.dispute.created', 'data': {'object': {
            'id': 'dp_1', 'charge': 'ch_1', 'amount': 29900, 'reason': 'fraudulent',
            'evidence_details': {'due_by': int(time.time()) + 86400 * 7}}}}
        payload = json.dumps(body)
        t = int(time.time())
        sig = hmac.new(b'whsec_x', f'{t}.{payload}'.encode(), hashlib.sha256).hexdigest()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('console:stripe_webhook'), data=payload,
                                        content_type='application/json', HTTP_STRIPE_SIGNATURE=f't={t},v1={sig}',
                                        secure=True)
        self.assertEqual(response.status_code, 200)
        row = self.sent('dispute')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [invoice.pk])
        self.assertIn('fraudulent', ' '.join(row.summary))
        self.staff_only(row)

    def test_refund(self):
        invoice = self.paid_invoice()
        client = TwoFactorClient()
        client.force_login(self.su)
        made = mock.Mock()
        made.to_dict.return_value = {'id': 're_1', 'amount': 29900, 'currency': 'usd', 'status': 'succeeded'}
        with mock.patch('stripe.Refund.create', return_value=made), self.captureOnCommitCallbacks(execute=True):
            client.post(reverse('platform:refund_invoice', args=[self.event.pk]),
                        {'invoice': invoice.number, 'note': 'Cancelled'}, secure=True)
        row = self.sent('refund')
        self.assertIn('$299.00', row.subject)
        self.staff_only(row)

    def test_dispute_without_an_invoice_still_alerts(self):
        with self.captureOnCommitCallbacks(execute=True):
            billing.dispute_opened({'id': 'dp_9', 'charge': 'ch_unknown', 'amount': 500})
            billing.dispute_opened({'id': 'dp_9', 'charge': 'ch_unknown', 'amount': 500})
        row = self.sent('dispute')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [0])

    def test_stripe_webhook_failures_once_an_hour(self):
        for _ in range(3):
            response = self.client.post(reverse('console:stripe_webhook'), data='{}', content_type='application/json',
                                        HTTP_STRIPE_SIGNATURE='t=1,v1=bad', secure=True)
            self.assertEqual(response.status_code, 400)
        row = self.sent('stripe_webhook')
        self.staff_only(row)
        self.off('stripe_webhook', lambda: self.client.post(
            reverse('console:stripe_webhook'), data='{}', content_type='application/json',
            HTTP_STRIPE_SIGNATURE='t=1,v1=bad', secure=True))

    def test_stripe_webhook_without_a_signature_header_does_not_alert(self):
        # Stripe always signs its deliveries: an unsigned POST (a release smoke test, a scanner) is answered 400 and
        # logged as a warning, but it isn't Stripe failing, so no alert and no email.
        for headers in ({}, {'HTTP_STRIPE_SIGNATURE': ''}, {'HTTP_STRIPE_SIGNATURE': '  '}):
            with mock.patch('diagnostics.log.caught') as caught, self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse('console:stripe_webhook'), data='{}',
                                            content_type='application/json', secure=True, **headers)
            self.assertEqual(response.status_code, 400)
            self.assertIsInstance(caught.call_args.args[0], billing.BadSignature)
            self.assertEqual(caught.call_args.kwargs['level'], 'warning')
            self.assertEqual(caught.call_args.kwargs['detail'], 'no_header')
        self.assertFalse(StaffAlert.objects.filter(kind='stripe_webhook').exists())
        self.assertEqual(mail.outbox, [])
        # A header that fails verification still alerts.
        self.client.post(reverse('console:stripe_webhook'), data='{}', content_type='application/json',
                         HTTP_STRIPE_SIGNATURE='t=1,v1=bad', secure=True)
        self.sent('stripe_webhook')


# --- Sales ------------------------------------------------------------------------------------------------------

class SalesAlertTests(AlertCase):
    def test_pitch_once_a_day(self):
        from prospects import pitch_page
        from prospects.models import Prospect
        prospect = Prospect.objects.create(name='Harvest Fair', city='Austin')
        for how in ('page', 'test_event', 'page'):
            pitch_page.alert_opened(prospect, how)
        row = self.sent('pitch')
        self.assertIn('Harvest Fair opened their pitch page', row.subject)
        self.assertEqual(staff_alerts.parse(row.ref)['ids'][0], prospect.pk)
        self.staff_only(row)
        self.off('pitch', lambda: pitch_page.alert_opened(prospect, 'page'))


# --- Visitors ---------------------------------------------------------------------------------------------------

class VisitorAlertTests(AlertCase):
    def visit(self, client, path='/', **headers):
        return client.get(path, HTTP_HOST='dev.attnd.app', HTTP_USER_AGENT=UA, HTTP_ACCEPT_LANGUAGE='en-US',
                          secure=True, **headers)

    def test_a_new_visitor_once_and_no_ip_kept(self):
        response = self.visit(self.client, HTTP_REFERER='https://www.google.com/search?q=x')
        self.assertEqual(response.status_code, 200)
        self.assertIn(visits.COOKIE, response.cookies)
        self.visit(self.client, '/privacy/')
        session = VisitSession.objects.get()
        self.assertEqual((session.site, session.views, session.pages, session.referrer, session.first_visit),
                         ('attnd', 2, ['/', '/privacy/'], 'www.google.com', True))
        self.assertNotIn('127.0.0.1', json.dumps(list(VisitSession.objects.values())[0], default=str))
        row = self.sent('visitor')
        self.staff_only(row)

    def test_bots_staff_and_the_console_are_not_visitors(self):
        self.client.get('/', HTTP_HOST='dev.attnd.app', HTTP_USER_AGENT='Googlebot/2.1', secure=True)
        staff = TwoFactorClient()
        staff.force_login(self.su)
        response = self.visit(staff, '/privacy/')
        self.assertTrue(response.cookies[visits.COOKIE].value.startswith('x'))
        marked = self.client_class()
        marked.cookies[visits.COOKIE] = 'xmarked'
        self.visit(marked, '/privacy/')  # signed out, but the browser is marked
        self.visit(self.client, '/console/')
        self.assertFalse(VisitSession.objects.exists())
        self.assertFalse(StaffAlert.objects.exists())

    def test_app_clip_opens_and_the_daily_cap(self):
        device = Device.objects.create(id='phone-1', event=self.event, platform='ios', app_clip=True)
        visits.on_app_open(Event, self.event, device=device)
        visits.on_app_open(Event, self.event, device=device)
        session = VisitSession.objects.get()
        self.assertEqual((session.site, session.views, session.event_id), ('app_clip', 2, self.event.pk))
        self.sent('visitor')
        with override_settings(STAFF_ALERT_VISITORS_PER_DAY=1):
            other = Device.objects.create(id='phone-2', event=self.event, platform='ios', app_clip=True)
            visits.on_app_open(Event, self.event, device=other)
        self.sent('visitor')  # the cap

    def test_the_daily_digest(self):
        visits.record('vabc', 'attnd', 'dev.attnd.app', '/', 'news.ycombinator.com', 'ios', new=False)
        visits.record('vdef', 'studio', 'dev.attnd.site/river-fest', '/river-fest/', '', 'android')
        day = staff_alerts.today()
        alerts.visitor_digest(day)
        alerts.visitor_digest(day)
        row = self.sent('visitor_digest')
        self.assertIn('2 sessions', row.subject)
        self.assertIn('news.ycombinator.com', ' '.join(row.summary))
        self.staff_only(row)
        self.off('visitor_digest', lambda: alerts.visitor_digest(day - timedelta(days=1)))


# --- System -----------------------------------------------------------------------------------------------------

class SystemAlertTests(AlertCase):
    def test_job_failed_once_an_hour(self):
        from background import runs
        from background.models import JobRun
        for _ in range(2):
            job = runs.start('ingest', trigger='test', event_id=self.event.pk)
            runs.finish(job, outcome='failed', ms=1200, detail='The page did not load')
        row = self.sent('job_failed')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'][0], JobRun.objects.order_by('pk').first().pk)
        self.staff_only(row)

    def test_ai_spend_once_a_day(self):
        from credit.models import AiLimits, AiSpend
        limits = AiLimits.load()
        limits.daily_alert_usd = Decimal('5')
        limits.save()
        now = timezone.now()
        AiSpend.objects.create(feature='ingest', cost_usd=Decimal('3'), event=self.event)
        self.assertEqual(alerts.ai_spend(now), 0)
        AiSpend.objects.create(feature='studio', cost_usd=Decimal('3'))
        alerts.ai_spend(now)
        alerts.ai_spend(now)
        row = self.sent('ai_spend')
        self.assertIn('$6.00', row.subject)
        self.staff_only(row)

    def test_google_quota(self):
        from django.core.cache import cache

        from attnd import google
        cache.clear()
        google._quota_hit('places', 'Quota exceeded per day', daily=True)
        google._quota_hit('places', 'Quota exceeded per day', daily=True)
        cache.clear()
        google._quota_hit('places', 'Quota exceeded per day', daily=True)  # again the same day: one email
        row = self.sent('google_quota')
        self.staff_only(row)

    @override_settings(MAILGUN_WEBHOOK_SIGNING_KEY='key-123')
    def test_mail_bounce_and_unsubscribe(self):
        from console import mail as console_mail
        optional = next(k for k in console_mail.KINDS if console_mail.is_optional(k))
        row = EmailLog.objects.create(kind=optional, to='maria@riverfest.org', subject='x', status='sent',
                                      message_id='m1@mg', user=self.owner)

        def post(event, **extra):
            ts, token = str(int(time.time())), 'tok'
            sig = hmac.new(b'key-123', (ts + token).encode(), hashlib.sha256).hexdigest()
            return self.client.post(reverse('mailgun_webhook'), json.dumps({
                'signature': {'timestamp': ts, 'token': token, 'signature': sig},
                'event-data': {'event': event, 'recipient': 'maria@riverfest.org',
                               'message': {'headers': {'message-id': 'm1@mg'}}, **extra}}),
                content_type='application/json', secure=True)
        post('failed', severity='permanent', reason='bounce')
        post('failed', severity='permanent', reason='bounce')
        alert = self.sent('mail_bounce')
        self.assertEqual(staff_alerts.parse(alert.ref)['ids'][0], row.pk)
        self.staff_only(alert)
        post('unsubscribed')
        self.staff_only(self.sent('unsubscribe'))

    def test_do_not_contact(self):
        from prospects import summary
        from prospects.models import Prospect, ProspectContact
        prospect = Prospect.objects.create(name='Harvest Fair', urls=['https://harvestfair.com/'])
        ProspectContact.objects.create(prospect=prospect, email='owner@harvestfair.com', name='Pat')
        summary.block_email('owner@harvestfair.com', self.su)
        summary.block_email('owner@harvestfair.com', self.su)
        row = self.sent('unsubscribe')
        self.assertIn('owner@harvestfair.com', row.subject)
        self.staff_only(row)

    @override_settings(DEPLOY_ALERT_SECRET='s3cret')
    def test_deploy_failed_signed_and_once_per_run(self):
        notice = {'app': 'attnd-dev', 'sha': 'abc1234567890', 'run_url': 'https://github.com/x/y/actions/runs/77',
                  'run_id': '77', 'ref': 'develop', 'job': 'deploy-dev', 'ts': int(time.time())}

        def post(body, secret='s3cret'):
            raw = json.dumps(body).encode()
            sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            return self.client.post(reverse('platform:deploy_hook'), raw, content_type='application/json',
                                    HTTP_X_ATTND_SIGNATURE=f'sha256={sig}', secure=True)
        self.assertEqual(post(notice, secret='wrong').status_code, 403)
        self.assertEqual(post({**notice, 'ts': 1}).status_code, 403)  # an old notice
        self.assertEqual(post(notice).status_code, 200)
        self.assertEqual(post(notice).status_code, 200)
        row = self.sent('deploy_failed')
        self.assertEqual(row.link, notice['run_url'])
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [77])
        with override_settings(DEPLOY_ALERT_SECRET=''):
            self.assertEqual(post(notice).status_code, 404)

    def test_error_alerts_still_throttle_themselves(self):
        staff_alerts.send('error', 'ATTND-ERR-DEV-1', 'Boom', 'x', '/console/', key=None)
        staff_alerts.send('error', 'ATTND-ERR-DEV-1', 'Boom', 'x', '/console/', key=None)
        self.assertEqual(StaffAlert.objects.filter(kind='error').count(), 2)  # errors.py throttles by ALERT_GAP


# --- Security ---------------------------------------------------------------------------------------------------

class SecurityAlertTests(AlertCase):
    def test_staff_sign_in_from_a_new_device(self):
        from django.contrib.auth.signals import user_logged_in
        from django.test import RequestFactory
        from django.contrib.sessions.backends.db import SessionStore

        def sign_in(user, token):
            request = RequestFactory().get('/', HTTP_USER_AGENT=UA, secure=True)
            request.session = SessionStore()
            request.COOKIES['attnd_device'] = token
            user_logged_in.send(sender=User, request=request, user=user)
        sign_in(self.su, 'device-a')
        row = self.sent('staff_sign_in')
        self.staff_only(row)
        sign_in(self.owner, 'device-b')  # an organizer: no staff alert
        self.sent('staff_sign_in')

    def test_mcp_connect(self):
        from oauth2_provider.models import get_application_model

        from mcp_server import grants
        app = get_application_model().objects.create(name='Claude', client_type='public',
                                                     authorization_grant_type='authorization-code',
                                                     redirect_uris='https://claude.ai/api/mcp/auth_callback')
        with self.captureOnCommitCallbacks(execute=True):
            grant = grants.start(self.su, app, '0b6f3f5e-1c2d-4e5f-8a9b-0c1d2e3f4a5b', 'https://claude.ai/api/mcp/auth_callback')
        row = self.sent('mcp_connect')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [grant.pk])
        self.staff_only(row)


# --- Summaries --------------------------------------------------------------------------------------------------

class SummaryAlertTests(AlertCase):
    def test_weekly_summary_once_a_week(self):
        monday = staff_alerts.today() - timedelta(days=staff_alerts.today().weekday())
        alerts.weekly_summary(monday)
        alerts.weekly_summary(monday)
        row = self.sent('weekly')
        self.assertIn('sign-ups', row.subject)
        self.staff_only(row)

    def test_unpaid_started_once_per_event(self):
        Event.objects.filter(pk=self.event.pk).update(status=Event.STATUS_PUBLISHED, paid=False,
                                                      start_time=timezone.now() - timedelta(hours=2))
        alerts.unpaid_started(timezone.now())
        alerts.unpaid_started(timezone.now())
        row = self.sent('unpaid_started')
        self.assertEqual(staff_alerts.parse(row.ref)['ids'], [self.event.pk])
        self.staff_only(row)
        Event.objects.filter(pk=self.event.pk).update(paid=True)
        StaffAlert.objects.all().delete()
        self.assertEqual(alerts.unpaid_started(timezone.now()), 0)

    def test_the_scheduler_step(self):
        from datetime import datetime, time as clock
        monday = date(2026, 12, 7)
        at = datetime.combine(monday, clock(15), staff_alerts.time_zone())
        with mock.patch('platform_admin.alerts.visitor_digest', return_value=1) as digest, \
                mock.patch('platform_admin.alerts.weekly_summary', return_value=1) as weekly:
            alerts.scheduled(at)
            digest.assert_called_once_with(date(2026, 12, 6))
            weekly.assert_called_once_with(date(2026, 11, 30))
            digest.reset_mock()
            alerts.scheduled(at.replace(hour=6))  # before 7:00: not yet
            digest.assert_not_called()
