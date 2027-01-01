"""Staff screens as components (capabilities follow-up, Dec 11, 2026): Platform → Staff alerts, Visitors and Emails
and the Logs search (console/components/catalog_staff.py) and Platform → Books (catalog_books.py) draw on their pages,
in the chat and as MCP cards; their buttons and forms are the registry's writes, and a card refuses what its component
doesn't offer."""
from datetime import date, timedelta
from decimal import Decimal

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
from platform_admin.models import (BankStatement, EmailLog, Expense, OwnerEntry, PlatformSettings, StaffAlert,
                                   StatementLine)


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


class LogSearchTests(Surfaces, TestCase):
    def setUp(self):
        from django.utils import timezone

        from diagnostics.models import LEVELS, LogRecord
        self.staff = User.objects.create_user('st', 'st@example.com', 'pw', is_staff=True)
        now = timezone.now()
        LogRecord.objects.create(received_at=now, ts=now, level=LEVELS.index('error'), cat='server',
                                 name='server.exception', msg='<b>boom</b>', source='server', req_id='req-a1234567')
        LogRecord.objects.create(received_at=now, ts=now, level=LEVELS.index('info'), cat='server',
                                 name='server.request', msg='fine', source='server')

    def test_the_search_draws_its_lines_and_a_card_shows_the_day_s_warnings(self):
        self.assert_draws(self.staff, [('log_search', {})], [(reverse('diagnostics:logs'), 'log_search')])
        card = C.load(self.staff, 'log_search', {})
        self.assertEqual([r['msg'] for r in card['rows']], ['<b>boom</b>'])  # warnings and errors only
        html = C.render('log_search', card, None, surface='chat')
        self.assertIn('&lt;b&gt;boom&lt;/b&gt;', html)  # log text is escaped
        with self.assertRaises(Http404):
            C.load(User.objects.create_user('o', 'o@example.com', 'pw'), 'log_search', {})


class BooksData(TestCase):
    def setUp(self):
        super().setUp()
        from platform_admin import books
        self.su = User.objects.create_user('su', 'su@example.com', 'pw', is_superuser=True, is_staff=True)
        self.staff = User.objects.create_user('st', 'st@example.com', 'pw', is_staff=True)
        day = books.today()
        self.expense = Expense.objects.create(date=day, payee='Heroku', amount_usd=Decimal('25'), category='other',
                                              description='Heroku hosting', created_by=self.su)
        self.draft = Expense.objects.create(date=day, payee='FIGMA', amount_usd=Decimal('15'), created_by=self.su)
        self.entry = OwnerEntry.objects.create(date=day, kind='contribution', amount_usd=Decimal('500'),
                                               note='Opening deposit', created_by=self.su)
        statement = BankStatement.objects.create(bank='Mercury', filename='november.csv', uploaded_by=self.su)
        self.line = StatementLine.objects.create(statement=statement, bank='Mercury',
                                                 date=max(day - timedelta(days=1), day.replace(month=1, day=1)),
                                                 description='HEROKU*HOSTING', amount_usd=Decimal('-25'),
                                                 fingerprint='t-heroku', status=StatementLine.SUGGESTED)

    def cases(self):
        return [('books_report', {}), ('expense_row', {'expense_id': self.expense.pk}), ('expense_form', {}),
                ('expense_form', {'expense_id': self.draft.pk}), ('owner_entry_row', {'owner_entry_id': self.entry.pk}),
                ('owner_entry_form', {'owner_entry_id': self.entry.pk}), ('owner_entry_form', {}),
                ('statement_line_row', {'statement_line_id': self.line.pk}), ('bank_statements', {}),
                ('books_stripe', {})]


class BooksComponentTests(Surfaces, BooksData):
    def test_each_draws_on_its_page_and_in_the_chat(self):
        home = reverse('books:home')
        self.assert_draws(self.su, self.cases(), [
            (home, 'books_report'), (home + '?tab=expenses', 'expense_row'), (home + '?tab=owner', 'owner_entry_row'),
            (home + '?tab=stripe', 'books_stripe'), (home + '?tab=statements', 'bank_statements'),
            (home + '?tab=statements', 'statement_line_row'),
            (reverse('books:expense', args=[self.expense.pk]), 'expense_form'),
            (reverse('books:expense_new'), 'expense_form'), (reverse('books:owner_new'), 'owner_entry_form'),
            (reverse('books:owner_entry', args=[self.entry.pk]), 'owner_entry_form'),
            (reverse('books:statement_upload'), 'bank_statements')])

    def test_platform_admins_only(self):
        for name, ids in self.cases():
            with self.subTest(name, ids=ids), self.assertRaises(Http404):
                C.load(self.staff, name, ids)

    def test_the_report_counts_by_line_and_what_waits(self):
        rep = C.load(self.su, 'books_report', {})
        self.assertEqual(rep['total_expenses'], '25.00')
        self.assertEqual(rep['net_profit'], '-25.00')
        self.assertEqual([p['description'] for p in rep['part_v']], ['Heroku hosting'])
        self.assertEqual((rep['waiting']['expenses'], rep['waiting']['lines']), (1, 1))
        self.assertEqual(len(C.instances(self.su, 'expense_row', [{}])), 2)

    def test_the_buttons_and_forms_are_the_books_writes(self):
        line = C.load(self.su, 'statement_line_row', {'statement_line_id': self.line.pk})
        url = reverse('books:line_resolve', args=[self.line.pk])
        self.assertEqual([(a['fields'], a['url'], a['confirm']) for a in line['actions']],
                         [({'action': 'link_expense', 'entry_id': str(self.expense.pk)}, url, False),
                          ({'action': 'draft'}, url, False), ({'action': 'ignore'}, url, False)])
        row = C.load(self.su, 'expense_row', {'expense_id': self.expense.pk})
        self.assertEqual(row['actions'][0]['url'], reverse('books:expense_delete', args=[self.expense.pk]))
        entry = C.load(self.su, 'owner_entry_form', {'owner_entry_id': self.entry.pk})
        self.assertEqual(entry['actions'][0]['url'], reverse('books:owner_delete', args=[self.entry.pk]))
        for name, ids, url, posted, write in (
                ('expense_form', {'expense_id': self.draft.pk}, reverse('books:expense', args=[self.draft.pk]), {},
                 'edit_expense'),
                ('expense_form', {}, reverse('books:expense_new'), {}, 'add_expense'),
                ('expense_row', {'expense_id': self.expense.pk},
                 reverse('books:expense_delete', args=[self.expense.pk]), {}, 'delete_expense'),
                ('statement_line_row', {'statement_line_id': self.line.pk}, url, {'action': 'ignore'},
                 'resolve_statement_line'),
                ('bank_statements', {}, reverse('books:statement_upload'), {}, 'upload_bank_statement'),
                ('books_stripe', {}, reverse('books:stripe_sync'), {'from_start': '1'}, 'sync_stripe_books')):
            with self.subTest(name, write=write):
                sub = A.offered(self.su, name, ids, url=url, posted=posted)
                self.assertEqual((sub.action.name, sub.gated), (write, False))
        with self.assertRaises(A.Refused):  # another expense's delete is not this row's
            A.offered(self.su, 'expense_row', {'expense_id': self.expense.pk},
                      url=reverse('books:expense_delete', args=[self.draft.pk]), posted={})
        with self.assertRaises(A.Refused):  # the report offers no write
            A.offered(self.su, 'books_report', {}, url=reverse('books:stripe_sync'), posted={})


class BooksCardsOverMcpTests(StaffCardsOverMcpTests):
    def test_the_switchboard_saves_from_its_card(self):
        pass  # (StaffCardsOverMcpTests' own; here the books)

    def test_books_cards_run_their_writes(self):
        from platform_admin import books
        expense = Expense.objects.create(date=books.today(), payee='Heroku', amount_usd=Decimal('25'),
                                         category='other', description='Heroku hosting')
        statement = BankStatement.objects.create(bank='Mercury', filename='n.csv')
        line = StatementLine.objects.create(statement=statement, bank='Mercury', date=books.today(),
                                            description='COFFEE', amount_usd=Decimal('-4'), fingerprint='t-coffee',
                                            status=StatementLine.SUGGESTED)
        for name in ('books_report', 'books_stripe', 'expense_form', 'owner_entry_form'):
            self.card(name)
        ref, html = self.card('statement_line_row', {'statement_line_id': line.pk})
        self.assertIn('data-component-form', html)
        out = service.call(self.principal, 'card_action', {
            'card': ref, 'url': reverse('books:line_resolve', args=[line.pk]), 'fields': {'action': 'ignore'}})
        self.assertFalse(out['is_error'], out['text'])
        line.refresh_from_db()
        self.assertEqual(line.status, StatementLine.IGNORED)
        ref, _ = self.card('expense_row', {'expense_id': expense.pk})
        refused = service.call(self.principal, 'card_action', {
            'card': ref, 'url': reverse('books:stripe_sync'), 'fields': {}})  # not this card's
        self.assertEqual(refused['structured']['status'], 'refused')
        out = service.call(self.principal, 'card_action', {
            'card': ref, 'url': reverse('books:expense_delete', args=[expense.pk]), 'fields': {}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertFalse(Expense.objects.filter(pk=expense.pk).exists())
