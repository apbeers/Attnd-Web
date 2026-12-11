"""Staff screens as components (capabilities follow-up, Dec 11, 2026): Platform → Staff alerts, Visitors and Emails
(console/components/catalog_staff.py) draw on their pages, in the chat and as MCP cards; the switchboard's Save works
from a card, and a card refuses what its component doesn't offer."""
from django.contrib.auth.models import User
from django.http import Http404
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from agent import card_actions as A
from attnd import staff_alerts
from console import components as C
from console.testing import TwoFactorClient
from mcp_server import grants, service
from mcp_server.tests import McpTestCase
from platform_admin.models import EmailLog, PlatformSettings, StaffAlert


class Surfaces:
    """Each (component, ids) draws as a page section and as a chat card, and as the MCP card of `principal`."""

    def assert_draws(self, user, cases, page_markers=()):
        request = RequestFactory().get('/')
        request.user = user
        for name, ids in cases:
            with self.subTest(name):
                data = C.load(user, name, ids)
                for surface in ('page', 'chat'):
                    html = C.render(name, data, request, surface=surface)
                    self.assertIn(f'component--{name}', html)
        client = TwoFactorClient()
        client.force_login(user)
        for url, marker in page_markers:
            with self.subTest(url, marker=marker):
                response = client.get(url, secure=True)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'component--{marker}')


@override_settings(STAFF_ALERT_EMAILS=['andrew@attnd.app'], STAFF_ALERTS_OFF=['visitor'])
class StaffAlertsVisitorsEmailsTests(Surfaces, TestCase):
    def setUp(self):
        self.su = User.objects.create_user('su', 'su@example.com', 'pw', is_superuser=True, is_staff=True)
        self.staff = User.objects.create_user('st', 'st@example.com', 'pw', is_staff=True)
        self.owner = User.objects.create_user('o', 'o@example.com', 'pw')
        staff_alerts.send('signup', staff_alerts.reference('signup', 5), 'New organizer: x', ['Para one.'],
                          '/console/', context=[('Who', 'x@y.co')])
        self.alert = StaffAlert.objects.get()
        from platform_admin import visits
        visits.record('vabc', 'attnd', 'dev.attnd.app', '/', 'news.ycombinator.com', 'ios', new=True)
        EmailLog.objects.create(kind='invite', to='a@example.com', subject='Join River Fest', status='bounced',
                                events=[{'event': 'failed', 'reason': 'no such mailbox'}])

    def test_each_draws_on_its_page_and_in_the_chat(self):
        self.assert_draws(self.su, [('staff_alerts', {}), ('staff_alert', {'staff_alert_id': self.alert.pk}),
                                    ('visitors', {}), ('email_log', {})],
                          [(reverse('platform:staff_alerts'), 'staff_alerts'),
                           (reverse('platform:staff_alerts') + f'?ref={self.alert.ref}', 'staff_alert'),
                           (reverse('platform:visitors'), 'visitors'), (reverse('platform:emails'), 'email_log')])

    def test_what_they_show(self):
        board = C.load(self.su, 'staff_alerts', {})
        kinds = {k['kind']: k for g in board['groups'] for k in g['kinds']}
        self.assertEqual(set(kinds), set(staff_alerts.KINDS))
        self.assertTrue(kinds['visitor']['env_off'])
        self.assertEqual(board['extra'], ['andrew@attnd.app'])
        self.assertEqual(board['save_url'], reverse('platform:staff_alerts_save'))
        alert = C.load(self.su, 'staff_alert', {'staff_alert_id': self.alert.pk})
        self.assertEqual((alert['summary'], alert['context']), (['Para one.'], [['Who', 'x@y.co']]))
        self.assertEqual(len(C.instances(self.su, 'staff_alert', [{}])), 1)
        day = C.load(self.su, 'visitors', {})
        self.assertEqual((day['count'], day['rows'][0]['referrer']), (1, 'news.ycombinator.com'))
        emails = C.load(self.staff, 'email_log', {})
        self.assertEqual(emails['rows'][0]['events'][0]['reason'], 'no such mailbox')

    def test_who_may_see_them(self):
        for name, ids in (('staff_alerts', {}), ('staff_alert', {'staff_alert_id': self.alert.pk}), ('visitors', {})):
            with self.subTest(name), self.assertRaises(Http404):
                C.load(self.staff, name, ids)  # platform admins only
        with self.assertRaises(Http404):
            C.load(self.owner, 'email_log', {})

    def test_the_switchboard_offers_its_save_and_nothing_else(self):
        sub = A.offered(self.su, 'staff_alerts', {}, url=reverse('platform:staff_alerts_save'), posted={'on': ['claim']})
        self.assertEqual((sub.action.name, sub.gated), ('save_staff_alerts', False))
        with self.assertRaises(A.Refused):  # another write's address
            A.offered(self.su, 'staff_alerts', {}, url=reverse('platform:pricing'), posted={})
        with self.assertRaises(A.Refused):  # a card that offers no write
            A.offered(self.su, 'visitors', {}, url=reverse('platform:staff_alerts_save'), posted={})


@override_settings(STAFF_ALERTS_OFF=[])
class StaffCardsOverMcpTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.staff.is_superuser = True
        self.staff.save()
        self.principal = grants.principal(self.connect()['access_token'])

    def card(self, name, ids=None):
        out = service.call(self.principal, 'show_component', {'component': name, 'items': [ids or {}]})
        self.assertFalse(out['is_error'], out['text'])
        html = out['structured']['html']
        self.assertIn(f'component--{name}', html)
        return html.split('data-card="', 1)[1].split('"', 1)[0], html

    def test_the_switchboard_saves_from_its_card(self):
        for name in ('visitors', 'email_log'):
            self.card(name)
        ref, html = self.card('staff_alerts')
        self.assertIn('data-component-form', html)
        on = [k for k in staff_alerts.KINDS if k != 'visitor_digest']
        out = service.call(self.principal, 'card_action', {'card': ref, 'url': reverse('platform:staff_alerts_save'),
                                                           'fields': {'on': on}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(PlatformSettings.load().staff_alerts_off, ['visitor_digest'])
        refused = service.call(self.principal, 'card_action', {'card': ref, 'url': reverse('platform:pricing'),
                                                               'fields': {'standard_price_usd': '1'}})
        self.assertTrue(refused['is_error'])
        self.assertEqual(refused['structured']['status'], 'refused')
