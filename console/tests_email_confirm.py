"""Confirming the email address (console/email_confirm.py): a new account gets nothing tied to its email (team
invitations, prospect handovers, event claims, the home page's pending import) until it enters the emailed code;
changing the email waits for the new address's code."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from console import email_confirm
from console.accounts import claim_invites, create_account
from console.models import SignInSecurity
from console.testing import TwoFactorClient, confirm_email, emailed_code
from events.models import Event, EventInvite, EventMember

PASSWORD = 'a-Long-pass-123'


@override_settings(SIGNUPS_OPEN=True, EMAIL_CONFIRM_REQUIRED=True)
class SignUpConfirmationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user('owner', 'owner@example.com', 'pw')
        self.event = Event.objects.create(name='Art Walk', event_code='ARTWALK1', timezone='America/Chicago',
                                          start_time=timezone.now(), user=self.owner)
        EventInvite.objects.create(event=self.event, email='helper@example.com', role='admin', invited_by=self.owner)

    def sign_up(self, email='helper@example.com', client=None):
        client = client or self.client
        return client.post(reverse('console:signup'), {'email': email, 'password': PASSWORD}, secure=True)

    def helper(self):
        return User.objects.get(email='helper@example.com')

    def test_sign_up_emails_a_code_and_holds_the_account(self):
        response = self.sign_up()
        self.assertRedirects(response, reverse('confirm_email'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['helper@example.com'])
        self.assertEqual(mail.outbox[0].extra_headers['X-Attnd-Kind'], 'email_confirm')
        code = emailed_code()
        self.assertIn(code, mail.outbox[0].body)
        row = SignInSecurity.objects.get(user=self.helper())
        self.assertTrue(row.email_unconfirmed)
        self.assertNotIn(code, row.confirm_code_hash)  # only an HMAC is stored
        page = self.client.get(reverse('confirm_email'), secure=True)
        self.assertContains(page, 'Check your email')
        self.assertContains(page, 'helper@example.com')
        self.assertContains(page, 'Sign out')

    def test_an_unconfirmed_account_gets_nothing(self):
        self.sign_up()
        helper = self.helper()
        self.assertFalse(email_confirm.is_confirmed(helper))
        self.assertFalse(EventMember.objects.filter(user=helper).exists())
        self.assertTrue(EventInvite.objects.filter(email='helper@example.com').exists())
        self.assertEqual(claim_invites(helper), [])
        # Signing in again (password, passkey or anything else that logs in) doesn't claim it either.
        other = Client()
        other.force_login(helper)
        self.assertFalse(EventMember.objects.filter(user=helper).exists())
        # The console, the admin, a claim and OAuth sign-in all send it to Check your email.
        for path in ('/console/', reverse('console:account'), f'/console/events/{self.event.pk}/',
                     '/claim/ANYCODE/', '/oauth/authorize/'):
            response = self.client.get(path, secure=True)
            self.assertEqual(response.status_code, 302, path)
            self.assertTrue(response['Location'].startswith(reverse('confirm_email')), (path, response['Location']))
        # Public pages and signing out still work.
        self.assertEqual(self.client.get(reverse('home:home_page'), secure=True).status_code, 200)
        self.client.post(reverse('logout'), secure=True)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_staff_second_factor_does_not_confirm_the_email(self):
        user = create_account('staffer@example.com', PASSWORD, confirmed=False, is_staff=True)
        client = TwoFactorClient()
        client.force_login(user)  # past the second step
        response = client.get('/console/', secure=True)
        self.assertTrue(response['Location'].startswith(reverse('confirm_email')))

    def test_the_right_code_confirms_and_claims_the_invitation(self):
        self.sign_up()
        wrong = self.client.post(reverse('confirm_email'), {'code': '000000' if emailed_code() != '000000'
                                                            else '111111'}, secure=True)
        self.assertContains(wrong, 'That code didn’t work')
        self.assertFalse(EventMember.objects.filter(user=self.helper()).exists())
        response = confirm_email(self.client, secure=True, follow=True)
        self.assertContains(response, 'Thanks, your email is confirmed. You’re now on the team for Art Walk.')
        helper = self.helper()
        self.assertTrue(email_confirm.is_confirmed(helper))
        self.assertIsNotNone(SignInSecurity.objects.get(user=helper).email_confirmed_at)
        self.assertEqual(EventMember.objects.get(event=self.event, user=helper).role, 'admin')
        self.assertFalse(EventInvite.objects.exists())
        self.assertEqual(self.client.get(f'/console/events/{self.event.pk}/locations/', secure=True).status_code, 200)
        # The code works once.
        self.assertRedirects(self.client.get(reverse('confirm_email'), secure=True), '/console/',
                             fetch_redirect_response=False)

    def test_an_expired_code_does_not_work(self):
        self.sign_up()
        code = emailed_code()
        SignInSecurity.objects.filter(user=self.helper()).update(
            confirm_code_expires_at=timezone.now() - timedelta(seconds=1))
        self.client.post(reverse('confirm_email'), {'code': code}, secure=True)
        self.assertFalse(email_confirm.is_confirmed(self.helper()))

    def test_wrong_codes_and_resends_are_limited(self):
        self.sign_up()
        for _ in range(3):  # sign-up sent the first of 4
            self.assertEqual(self.client.post(reverse('confirm_email'), {'action': 'resend'}, secure=True)
                             .status_code, 200)
        self.assertEqual(len(mail.outbox), 4)
        limited = self.client.post(reverse('confirm_email'), {'action': 'resend'}, secure=True)
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(len(mail.outbox), 4)
        code = emailed_code()
        bad = '000000' if code != '000000' else '111111'
        for _ in range(5):
            self.client.post(reverse('confirm_email'), {'code': bad}, secure=True)
        self.assertEqual(self.client.post(reverse('confirm_email'), {'code': code}, secure=True).status_code, 429)
        self.assertFalse(email_confirm.is_confirmed(self.helper()))

    def test_a_typo_can_be_fixed_and_the_old_code_stops_working(self):
        self.sign_up('helpr@example.com')
        old_code = emailed_code()
        response = self.client.post(reverse('confirm_email'), {'action': 'change_email', 'email': 'Helper@Example.com'},
                                    secure=True)
        self.assertContains(response, 'We sent a code to helper@example.com.')
        self.client.post(reverse('confirm_email'), {'code': old_code}, secure=True)
        self.assertFalse(email_confirm.is_confirmed(self.helper()))
        confirm_email(self.client, 'helper@example.com', secure=True)
        self.assertEqual(EventMember.objects.get(event=self.event, user=self.helper()).role, 'admin')

    def test_a_typo_fix_cannot_take_another_accounts_email(self):
        self.sign_up('helpr@example.com')
        response = self.client.post(reverse('confirm_email'), {'action': 'change_email', 'email': 'owner@example.com'},
                                    secure=True)
        self.assertContains(response, 'You can’t use that email for a new account.')
        self.assertTrue(User.objects.filter(email='helpr@example.com').exists())

    def test_squatting_an_email_gets_nothing_and_the_real_owner_recovers_it(self):
        attacker = Client()
        self.sign_up(client=attacker)  # someone else signs up with the invited address first
        self.assertFalse(EventMember.objects.exists())
        # The owner of the inbox resets the password (the reset link goes to their inbox), signs in and confirms.
        helper = self.helper()
        helper.set_password('the-real-owner-9')
        helper.save()
        self.assertTrue(attacker.get('/console/', secure=True)['Location'].startswith(reverse('login')))
        real = Client()
        real.post(reverse('login'), {'username': 'helper@example.com', 'password': 'the-real-owner-9'}, secure=True)
        real.post(reverse('confirm_email'), {'action': 'resend'}, secure=True)
        confirm_email(real, 'helper@example.com', secure=True)
        self.assertTrue(EventMember.objects.filter(user=helper, event=self.event).exists())


@override_settings(SIGNUPS_OPEN=True, EMAIL_CONFIRM_REQUIRED=True)
class AttachOnlyWhenConfirmedTests(TestCase):
    """Prospect handovers, team adds, owner assignment, claims and the pending import skip unconfirmed accounts."""

    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_superuser('staff', 'staff@example.com', 'pw')
        self.event = Event.objects.create(name='River Fest', event_code='RIVER1', timezone='America/Chicago',
                                          start_time=timezone.now(), user=self.staff, testing_only=True,
                                          status=Event.STATUS_PUBLISHED)
        from prospects.models import Prospect
        self.prospect = Prospect.objects.create(name='River Fest', event=self.event, status=Prospect.TEST_EVENT)
        self.sam = create_account('sam@river.example', PASSWORD, confirmed=False)

    def test_a_handover_waits_for_the_confirmed_email(self):
        from prospects import handover
        moved, text = handover.hand_over(self.prospect, 'sam@river.example', self.staff)
        self.assertFalse(moved)
        self.assertIn('confirm', text)
        self.event.refresh_from_db()
        self.assertEqual(self.event.user, self.staff)
        self.assertEqual(EventInvite.objects.get(event=self.event).role, EventInvite.ROLE_OWNER)
        client = Client()
        client.force_login(self.sam)  # a sign-in alone doesn't claim it
        self.event.refresh_from_db()
        self.assertEqual(self.event.user, self.staff)
        client.post(reverse('confirm_email'), {'action': 'resend'}, secure=True)
        confirm_email(client, 'sam@river.example', secure=True)
        self.event.refresh_from_db()
        self.prospect.refresh_from_db()
        self.assertEqual(self.event.user, self.sam)
        self.assertIsNotNone(self.prospect.handover_accepted_at)
        self.assertFalse(EventInvite.objects.exists())

    def test_a_confirmed_account_still_gets_a_handover_at_once(self):
        from prospects import handover
        confirmed = User.objects.create_user('kim', 'kim@river.example', 'pw')
        moved, _ = handover.hand_over(self.prospect, 'kim@river.example', self.staff)
        self.assertTrue(moved)
        self.event.refresh_from_db()
        self.assertEqual(self.event.user, confirmed)

    def test_team_page_invites_instead_of_adding_an_unconfirmed_account(self):
        self.event.testing_only = False
        self.event.save()
        client = TwoFactorClient()
        client.force_login(self.staff)
        client.post(reverse('console:team', args=[self.event.pk]),
                    {'action': 'invite', 'email': 'sam@river.example', 'role': 'admin'}, secure=True)
        self.assertFalse(EventMember.objects.filter(user=self.sam).exists())
        self.assertTrue(EventInvite.objects.filter(event=self.event, email='sam@river.example').exists())
        client.post(reverse('console:team', args=[self.event.pk]),
                    {'action': 'assign_owner', 'email': 'sam@river.example'}, secure=True)
        self.event.refresh_from_db()
        self.assertEqual(self.event.user, self.staff)

    def test_claims_need_a_confirmed_email(self):
        from prospects import claims
        ok, text = claims.request_claim(self.sam, self.event, {'email': 'sam@river.example', 'role': 'Organizer'})
        self.assertFalse(ok)
        self.assertIn('Confirm your email', text)
        self.assertFalse(self.event.claim_requests.exists())

    def test_the_pending_import_waits_for_the_confirmed_email(self):
        from home import onboarding
        from home.models import PendingImport
        from scrape.models import IngestJob
        client = Client()
        client.post(reverse('home:start'), {'text': 'A market in the park on Saturday'}, secure=True)
        self.assertEqual(PendingImport.objects.count(), 1)
        client.force_login(self.sam)
        client.get('/console/', secure=True)
        self.assertFalse(IngestJob.objects.exists())
        request = type('R', (), {'user': self.sam, 'session': client.session})()
        self.assertEqual(onboarding.consume(request), (None, ''))
        client.post(reverse('confirm_email'), {'action': 'resend'}, secure=True)
        confirm_email(client, 'sam@river.example', secure=True)
        self.assertRedirects(client.get('/console/', secure=True),
                             reverse('console:job', args=[IngestJob.objects.get().pk]), fetch_redirect_response=False)


@override_settings(EMAIL_CONFIRM_REQUIRED=True)
class EmailChangeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_account('me@example.com', PASSWORD, confirmed=True)
        self.client = TwoFactorClient()  # a fresh full sign-in: the email change's recent-sign-in check passes
        self.client.force_login(self.user)

    def change(self, email):
        return self.client.post(reverse('console:account'), {'action': 'email', 'email-email': email,
                                                              'email-password': PASSWORD}, secure=True)

    def test_the_new_address_takes_over_only_after_its_code(self):
        owner = User.objects.create_user('owner', 'owner@example.com', 'pw')
        event = Event.objects.create(name='Fair', event_code='FAIR1', start_time=timezone.now(), user=owner)
        EventInvite.objects.create(event=event, email='new@example.com', role='contributor', invited_by=owner)
        response = self.change('New@Example.com')
        self.assertTrue(response['Location'].startswith(reverse('confirm_email')))
        self.assertEqual(mail.outbox[-1].to, ['new@example.com'])
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'me@example.com')
        self.assertFalse(EventMember.objects.filter(user=self.user).exists())
        page = self.client.get(reverse('console:account'), secure=True)
        self.assertContains(page, 'We sent a code to <strong>new@example.com</strong>')
        self.assertTrue(Client().login(username='me@example.com', password=PASSWORD))  # the old one still works
        response = confirm_email(self.client, 'new@example.com', secure=True, follow=True)
        self.assertContains(response, 'You now sign in with new@example.com.')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'new@example.com')
        self.assertTrue(EventMember.objects.filter(user=self.user, event=event).exists())
        self.assertEqual(email_confirm.pending_email(self.user), '')

    def test_cancel_keeps_the_old_address(self):
        self.change('new@example.com')
        code = emailed_code('new@example.com')
        self.client.post(reverse('console:account'), {'action': 'email_cancel'}, secure=True)
        self.client.post(reverse('confirm_email'), {'code': code}, secure=True)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'me@example.com')

    def test_an_address_taken_meanwhile_is_refused(self):
        self.change('new@example.com')
        User.objects.create_user('quick', 'new@example.com', 'pw')
        response = confirm_email(self.client, 'new@example.com', secure=True, follow=True)
        self.assertContains(response, 'Another account started using new@example.com first')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'me@example.com')

    def test_create_account_must_say_whether_the_email_is_confirmed(self):
        with self.assertRaises(TypeError):
            create_account('x@example.com', PASSWORD)  # noqa: the keyword is required on purpose


@override_settings(SIGNUPS_OPEN=True, EMAIL_CONFIRM_REQUIRED=False)
class OptionalVerificationTests(TestCase):
    """EMAIL_CONFIRM_REQUIRED off (the default for now): nothing waits for a code; Account → Verify is optional."""

    def setUp(self):
        cache.clear()

    def test_sign_up_goes_straight_to_the_console_and_claims_invites(self):
        owner = User.objects.create_user('owner', 'owner@example.com', 'pw')
        event = Event.objects.create(name='Fair', event_code='FAIR2', start_time=timezone.now(), user=owner)
        EventInvite.objects.create(event=event, email='new@example.com', role='contributor', invited_by=owner)
        client = Client()
        response = client.post(reverse('console:signup'), {'email': 'new@example.com', 'password': PASSWORD},
                             secure=True)
        self.assertRedirects(response, reverse('console:dashboard'), fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])
        user = User.objects.get(email='new@example.com')
        self.assertTrue(EventMember.objects.filter(user=user, event=event).exists())
        self.assertFalse(email_confirm.is_verified(user))

    def test_verify_on_the_account_page(self):
        user = create_account('me@example.com', PASSWORD, confirmed=True)
        client = TwoFactorClient()
        client.force_login(user)
        page = client.get(reverse('console:account'), secure=True)
        self.assertContains(page, 'Not verified')
        response = client.post(reverse('console:account'), {'action': 'email_verify'}, secure=True)
        self.assertTrue(response['Location'].startswith(reverse('confirm_email')))
        self.assertEqual(mail.outbox[-1].to, ['me@example.com'])
        response = confirm_email(client, 'me@example.com', secure=True, follow=True)
        self.assertContains(response, 'Thanks, me@example.com is verified.')
        self.assertTrue(email_confirm.is_verified(user))
        self.assertEqual(email_confirm.pending_email(user), '')
        self.assertContains(client.get(reverse('console:account'), secure=True), 'Verified')

    def test_an_email_change_applies_at_once_and_is_no_longer_verified(self):
        user = create_account('me@example.com', PASSWORD, confirmed=True)
        email_confirm.start_verify(user)
        email_confirm.complete(user, email_confirm.check_code(user, emailed_code('me@example.com')))
        self.assertTrue(email_confirm.is_verified(user))
        client = TwoFactorClient()
        client.force_login(user)
        client.post(reverse('console:account'), {'action': 'email', 'email-email': 'new@example.com',
                                                 'email-password': PASSWORD}, secure=True)
        user.refresh_from_db()
        self.assertEqual(user.email, 'new@example.com')
        self.assertFalse(email_confirm.is_verified(user))

    def test_an_account_made_while_required_is_not_held(self):
        user = create_account('held@example.com', PASSWORD, confirmed=False)
        client = TwoFactorClient()
        client.force_login(user)
        self.assertEqual(client.get(reverse('console:dashboard'), secure=True).status_code, 200)
