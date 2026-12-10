"""Platform → Books (docs/web/bookkeeping.md): the Schedule C lines, sales tax kept out of income, refunds, fees,
payouts and owner entries off the totals, date ranges, the statement import (matching, payouts, dedupe), who may see
it, the exports, Undo, the Stripe sync (Stripe mocked: idempotent, the permission error) and the actions as Ask Attnd
and MCP run them."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from console.testing import TwoFactorClient
from platform_admin import books, books_statements, books_stripe
from platform_admin.models import (BankMapping, Expense, OwnerEntry, Receipt, StatementLine, StripeSync,
                                   StripeTransaction)

D = Decimal
PDF = b'%PDF-1.4\n%receipt\n'


def at(day, hour=12):
    """A moment on `day` at `hour` in the books' time zone."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=books.BOOKS_TZ)


def tx(stripe_id, kind, amount, day, fee='0', tax='0', **extra):
    return StripeTransaction.objects.create(
        stripe_id=stripe_id, type=extra.pop('type', kind), kind=kind, created=at(day), amount_usd=D(amount),
        fee_usd=D(fee), tax_usd=D(tax), net_usd=D(amount) - D(fee) - D(tax), **extra)


def bt(id_, type_, amount, fee=0, tax=0, created=None, category=None, source='ch_1', currency='usd'):
    """A balance transaction as Stripe sends it (cents)."""
    details = [{'type': 'stripe_fee', 'amount': fee}] + ([{'type': 'tax', 'amount': tax}] if tax else [])
    return {'id': id_, 'object': 'balance_transaction', 'type': type_, 'amount': amount, 'fee': fee + tax,
            'fee_details': details, 'net': amount - fee - tax, 'currency': currency, 'source': source,
            'reporting_category': category or type_, 'description': f'{type_} {id_}',
            'created': int((created or datetime(2026, 11, 3, 18, tzinfo=dt_timezone.utc)).timestamp())}


class BooksTestCase(TestCase):
    def setUp(self):
        self.root = User.objects.create_user('root', 'root@example.com', 'pw', is_superuser=True, is_staff=True)
        self.admin = User.objects.create_user('padmin', 'padmin@example.com', 'pw', is_staff=True)
        self.admin.groups.add(Group.objects.get(name='Platform admins'))
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw', is_staff=True)
        self.organizer = User.objects.create_user('org', 'org@example.com', 'pw')
        self.client = TwoFactorClient()
        self.client.force_login(self.root)

    def report(self, start=date(2026, 1, 1), end=date(2026, 12, 31), user=None):
        return books.report(start, end, user or self.root)

    def line(self, rep, key):
        return next(r['amount'] for r in rep['lines'] if r['key'] == key)


class LineMappingTests(BooksTestCase):
    def test_every_category_is_on_a_schedule_c_line(self):
        lines = [line for _, line, _, _ in books.CATEGORIES]
        for n in range(8, 27):
            self.assertTrue(any(line.rstrip('ab') == str(n) for line in lines), n)
        self.assertIn('27b', lines)
        self.assertIn('30', lines)
        self.assertEqual(books.LINES['car_truck'], '9')
        self.assertEqual(books.LINES['meals'], '24b')

    def test_expenses_land_on_their_lines_and_meals_count_half(self):
        Expense.objects.create(date=date(2026, 3, 1), payee='Acme Ads', amount_usd=D('100'), category='advertising')
        Expense.objects.create(date=date(2026, 3, 2), payee='Diner', amount_usd=D('80.50'), category='meals')
        Expense.objects.create(date=date(2026, 3, 3), payee='Heroku', amount_usd=D('25'), category='other',
                               description='Hosting')
        Expense.objects.create(date=date(2026, 12, 1), payee='Home office', amount_usd=D('1500'),
                               category='home_office')
        Expense.objects.create(date=date(2026, 3, 4), payee='Mileage', amount_usd=D('300'), category='car_truck')
        rep = self.report()
        self.assertEqual(self.line(rep, 'advertising'), D('100.00'))
        self.assertEqual(self.line(rep, 'meals'), D('40.25'))
        self.assertEqual(self.line(rep, 'other'), D('25.00'))
        self.assertEqual(self.line(rep, 'car_truck'), D('300.00'))
        self.assertEqual(rep['part_v'], [{'description': 'Hosting', 'amount': D('25.00')}])
        self.assertEqual(rep['total_expenses'], D('465.25'))  # line 30 is not in line 28
        self.assertEqual(rep['home_office'], D('1500.00'))
        self.assertEqual(rep['net_profit'], D('-1965.25'))

    def test_drafts_are_left_out_and_counted_as_waiting(self):
        Expense.objects.create(date=date(2026, 3, 1), payee='Something', amount_usd=D('9'))
        OwnerEntry.objects.create(date=date(2026, 3, 1), kind='contribution', amount_usd=D('5'), draft=True)
        rep = self.report()
        self.assertEqual(rep['total_expenses'], D('0'))
        self.assertEqual(rep['owner']['contributions'], D('0'))
        self.assertEqual(rep['waiting']['draft_expenses'], 1)
        self.assertEqual(rep['waiting']['draft_owner_entries'], 1)


class IncomeTests(BooksTestCase):
    def test_sales_tax_is_not_gross_receipts(self):
        tx('txn_1', 'charge', '299.00', date(2026, 4, 1), fee='8.97', tax='24.67')
        tx('txn_2', 'charge', '0.53', date(2026, 4, 2), fee='0.32', tax='0.03')
        rep = self.report()
        self.assertEqual(rep['gross_receipts'], D('274.83'))  # 299 - 24.67 + 0.53 - 0.03
        self.assertEqual(rep['sales_tax'], D('24.70'))
        self.assertEqual(self.line(rep, 'commissions_fees'), D('9.29'))

    def test_refunds_and_disputes_are_returns_net_of_their_tax(self):
        tx('txn_1', 'charge', '53.00', date(2026, 4, 1), fee='1.84', tax='3.00')
        tx('txn_2', 'refund', '-53.00', date(2026, 4, 5), tax='-3.00')
        tx('txn_3', 'dispute', '-20.00', date(2026, 4, 9), fee='15.00', type='adjustment')
        rep = self.report()
        self.assertEqual(rep['gross_receipts'], D('50.00'))
        self.assertEqual(rep['returns'], D('70.00'))
        self.assertEqual(rep['line3'], D('-20.00'))
        self.assertEqual(rep['sales_tax'], D('0.00'))  # the tax went back with the refund
        self.assertEqual(self.line(rep, 'commissions_fees'), D('16.84'))

    def test_stripe_fees_are_line_10_with_hand_entered_fees(self):
        tx('txn_1', 'fee', '-2.00', date(2026, 5, 1), type='stripe_fee')
        Expense.objects.create(date=date(2026, 5, 2), payee='Marketplace', amount_usd=D('10'),
                               category='commissions_fees')
        rep = self.report()
        self.assertEqual(self.line(rep, 'commissions_fees'), D('12.00'))
        self.assertIn('Stripe fees', next(r['note'] for r in rep['lines'] if r['key'] == 'commissions_fees'))

    def test_payouts_and_unknown_kinds_are_not_income(self):
        tx('txn_1', 'charge', '100.00', date(2026, 6, 1), fee='3.20')
        tx('txn_2', 'payout', '-96.80', date(2026, 6, 3))
        tx('txn_3', 'other', '5.00', date(2026, 6, 4), type='topup')
        rep = self.report()
        self.assertEqual(rep['gross_receipts'], D('100.00'))
        self.assertEqual(rep['stripe']['payouts'], D('96.80'))
        self.assertEqual(rep['stripe']['not_counted'], 1)
        self.assertEqual(rep['net_profit'], D('96.80'))

    def test_owner_entries_and_personal_card_expenses_are_kept_apart(self):
        OwnerEntry.objects.create(date=date(2026, 2, 1), kind='draw', amount_usd=D('1000'))
        OwnerEntry.objects.create(date=date(2026, 2, 2), kind='contribution', amount_usd=D('500'))
        Expense.objects.create(date=date(2026, 2, 3), payee='Apple', amount_usd=D('99'), category='other',
                               description='Apple Developer Program', paid_from='personal')
        rep = self.report()
        self.assertEqual(rep['owner']['draws'], D('1000.00'))
        self.assertEqual(rep['owner']['contributions'], D('599.00'))
        self.assertEqual(rep['owner']['paid_personally'], D('99.00'))
        self.assertEqual(rep['net_profit'], D('-99.00'))  # the expense counts; the owner money doesn't


class RangeTests(BooksTestCase):
    def test_periods(self):
        now = date(2026, 12, 10)
        self.assertEqual(books.period({}, now)[:2], (date(2026, 1, 1), now))
        self.assertEqual(books.period({'period': 'month', 'month': '2026-02'}, now)[:2],
                         (date(2026, 2, 1), date(2026, 2, 28)))
        self.assertEqual(books.period({'period': 'quarter', 'year': '2026', 'quarter': '4'}, now)[:2],
                         (date(2026, 10, 1), date(2026, 12, 31)))
        self.assertEqual(books.period({'period': 'year', 'year': '2025'}, now)[:2],
                         (date(2025, 1, 1), date(2025, 12, 31)))
        self.assertEqual(books.period({'period': 'custom', 'start': '2026-05-09', 'end': '2026-03-01'}, now)[:2],
                         (date(2026, 3, 1), date(2026, 5, 9)))
        self.assertEqual(books.period({'period': 'year', 'year': 'abc'}, now)[0], date(2026, 1, 1))

    def test_both_ends_are_inclusive_in_texas_time(self):
        tx('txn_dec31', 'charge', '10.00', date(2025, 12, 31))
        late = StripeTransaction.objects.create(  # 11:30 pm Dec 31 in Austin = Jan 1 in UTC: still 2025
            stripe_id='txn_late', type='charge', kind='charge', amount_usd=D('7'), net_usd=D('7'),
            created=datetime(2026, 1, 1, 5, 30, tzinfo=dt_timezone.utc))
        tx('txn_jan1', 'charge', '20.00', date(2026, 1, 1))
        Expense.objects.create(date=date(2026, 1, 31), payee='A', amount_usd=D('3'), category='office')
        Expense.objects.create(date=date(2026, 2, 1), payee='B', amount_usd=D('4'), category='office')
        self.assertEqual(self.report(date(2025, 1, 1), date(2025, 12, 31))['gross_receipts'], D('17.00'))
        jan = self.report(date(2026, 1, 1), date(2026, 1, 31))
        self.assertEqual(jan['gross_receipts'], D('20.00'))
        self.assertEqual(jan['total_expenses'], D('3.00'))
        self.assertEqual(books.local_date(late.created), date(2025, 12, 31))

    def test_the_data_answer_and_estimate(self):
        tx('txn_1', 'charge', '1000.00', date(2026, 3, 1), fee='30.00')
        data = books.as_data(books.report(date(2026, 1, 1), date(2026, 12, 31), self.root, '2026'))
        self.assertEqual(data['line_31_net_profit'], '970.00')
        self.assertEqual(data['income']['line_1_gross_receipts'], '1000.00')
        self.assertEqual(data['expenses'], [{'line': '10', 'category': 'commissions_fees',
                                             'label': 'Commissions and fees', 'amount': '30.00',
                                             'note': 'includes $30.00 of Stripe fees'}])
        self.assertEqual(data['estimate']['self_employment_tax'], '137.06')  # 970 × 0.9235 × 0.153
        self.assertIn('not tax advice', data['estimate']['note'])
        self.assertIn('not tax advice', data['disclaimer'])


class StatementTests(BooksTestCase):
    CSV = ('Date,Description,Amount\n'
           '12/01/2026,STRIPE TRANSFER,96.80\n'
           '12/02/2026,HEROKU,-25.00\n'
           '12/03/2026,COFFEE SHOP,-12.40\n'
           '12/04/2026,Owner deposit,500.00\n'
           '12/05/2026,COFFEE SHOP,-12.40\n')

    def upload(self, text=None, bank='Mercury', **mapping):
        f = SimpleUploadedFile('statement.csv', (text or self.CSV).encode(), 'text/csv')
        return self.client.post('/console/platform/books/statements/upload/', {'bank': bank, 'file': f, **mapping})

    def test_import_payouts_matches_drafts_and_dedupe(self):
        payout = tx('txn_po', 'payout', '-96.80', date(2026, 11, 29), source='po_1')
        heroku = Expense.objects.create(date=date(2026, 12, 1), payee='Heroku', amount_usd=D('25'), category='other',
                                        description='Hosting')
        response = self.upload()
        self.assertEqual(response.status_code, 302)
        lines = {ln.description + str(ln.date.day): ln for ln in StatementLine.objects.all()}
        self.assertEqual(len(lines), 5)
        self.assertEqual(lines['STRIPE TRANSFER1'].status, StatementLine.PAYOUT)
        self.assertEqual(lines['STRIPE TRANSFER1'].payout, payout)
        self.assertEqual(lines['HEROKU2'].status, StatementLine.SUGGESTED)
        self.assertEqual(books_statements.suggestions(lines['HEROKU2'], self.root)[0]['id'], heroku.pk)
        self.assertEqual(lines['COFFEE SHOP3'].status, StatementLine.DRAFT)
        self.assertEqual(lines['COFFEE SHOP3'].expense.category, '')
        self.assertEqual(lines['Owner deposit4'].owner_entry.kind, 'contribution')
        self.assertTrue(lines['Owner deposit4'].owner_entry.draft)
        self.assertEqual(Expense.objects.filter(category='').count(), 2)  # the two coffees: separate lines
        mapping = BankMapping.objects.get(bank='Mercury')
        self.assertEqual((mapping.date_column, mapping.amount_column), ('Date', 'Amount'))
        # The payout never counts: income stays 0 and no draft came from it.
        self.assertEqual(self.report()['gross_receipts'], D('0'))
        # The same file again: nothing new.
        self.upload()
        self.assertEqual(StatementLine.objects.count(), 5)
        self.assertEqual(Expense.objects.count(), 3)
        # The same line twice in one later file: only the second is new.
        self.upload('Date,Description,Amount\n12/03/2026,COFFEE SHOP,-12.40\n12/03/2026,COFFEE SHOP,-12.40\n')
        self.assertEqual(StatementLine.objects.count(), 6)

    def test_link_a_suggestion_and_the_rules(self):
        heroku = Expense.objects.create(date=date(2026, 12, 3), payee='Heroku', amount_usd=D('25'),
                                        category='other', description='Hosting')
        self.upload('Date,Description,Amount\n12/02/2026,HEROKU,-25.00\n')
        line = StatementLine.objects.get()
        url = f'/console/platform/books/statements/lines/{line.pk}/'
        self.client.post(url, {'action': 'link_expense', 'entry_id': heroku.pk})
        line.refresh_from_db()
        self.assertEqual((line.status, line.expense), (StatementLine.MATCHED, heroku))
        self.assertFalse(line.open)
        self.upload('Date,Description,Amount\n12/09/2026,AWS,-30.00\n')
        aws = StatementLine.objects.get(description='AWS')
        aws.status, aws.expense = StatementLine.SUGGESTED, None
        aws.save()
        response = self.client.post(f'/console/platform/books/statements/lines/{aws.pk}/',
                                    {'action': 'link_expense', 'entry_id': heroku.pk}, follow=True)
        self.assertContains(response, 'The amounts differ')
        self.client.post(f'/console/platform/books/statements/lines/{aws.pk}/', {'action': 'ignore'})
        aws.refresh_from_db()
        self.assertEqual(aws.status, StatementLine.IGNORED)

    def test_debit_and_credit_columns_and_guessing(self):
        text = ('Posting Date,Details,Withdrawals,Deposits,Balance\n'
                '2026-12-01,Notion,10.00,,990.00\n2026-12-02,Owner,,200.00,1190.00\n')
        self.upload(text, bank='Chase business')
        mapping = BankMapping.objects.get(bank='Chase business')
        self.assertEqual((mapping.debit_column, mapping.credit_column), ('Withdrawals', 'Deposits'))
        self.assertEqual(sorted(StatementLine.objects.values_list('amount_usd', flat=True)), [D('-10.00'), D('200.00')])

    def test_parsing(self):
        self.assertEqual(books_statements.parse_amount('($1,234.50)'), D('-1234.50'))
        self.assertEqual(books_statements.parse_amount('12.00 CR'), D('12.00'))
        self.assertEqual(books_statements.parse_date('Dec 1, 2026'), date(2026, 12, 1))
        self.assertEqual(books_statements.parse_date('12/1/26'), date(2026, 12, 1))
        with self.assertRaises(books_statements.StatementError):
            books_statements.parse_date('soon')

    def test_a_bad_mapping_is_explained(self):
        response = self.upload(date_column='When', description_column='Description', amount_column='Amount')
        self.assertEqual(StatementLine.objects.count(), 0)
        self.assertContains(self.client.get(response['Location']), 'has no column')


class PageAndPermissionTests(BooksTestCase):
    URLS = ['/console/platform/books/', '/console/platform/books/expenses/new/',
            '/console/platform/books/transactions.csv', '/console/platform/books/schedule-c.csv']

    def test_platform_admins_and_superusers_only(self):
        for user in (self.staff, self.organizer):
            client = TwoFactorClient()
            client.force_login(user)
            for url in self.URLS:
                self.assertEqual(client.get(url).status_code, 404, (user.username, url))
        client = TwoFactorClient()
        client.force_login(self.admin)
        for url in self.URLS:
            self.assertEqual(client.get(url).status_code, 200, url)
        self.assertEqual(Expense.objects.for_user(self.staff).count(), 0)

    def test_pages_render_every_tab(self):
        tx('txn_1', 'charge', '10.00', date(2026, 12, 1))
        Expense.objects.create(date=date(2026, 12, 2), payee='Diner', amount_usd=D('8'), category='meals')
        for tab in ('report', 'expenses', 'owner', 'stripe', 'statements'):
            response = self.client.get(f'/console/platform/books/?tab={tab}&period=year&year=2026')
            self.assertEqual(response.status_code, 200, tab)
            self.assertContains(response, 'not tax advice')
        self.assertContains(self.client.get('/console/platform/books/?tab=expenses&period=year&year=2026'),
                            'Line 24b')

    def test_the_exports(self):
        tx('txn_1', 'charge', '53.00', date(2026, 12, 1), fee='1.84', tax='3.00', description='Invoice ATT-1')
        tx('txn_2', 'payout', '-48.16', date(2026, 12, 3))
        Expense.objects.create(date=date(2026, 12, 2), payee='=HYPERLINK("x")', amount_usd=D('8'), category='meals')
        rows = self.client.get('/console/platform/books/transactions.csv?period=year&year=2026').content.decode()
        self.assertIn('date,source,id,kind,description,schedule_c_line', rows)
        self.assertIn(',1,Gross receipts,53.00,3.00,50.00,', rows)
        self.assertIn(',10,Commissions and fees (Stripe),53.00,3.00,1.84,', rows)
        self.assertIn('Payout to the bank (not income)', rows)
        self.assertIn(",24b,Deductible meals (50%),8.00,0.00,4.00,", rows)
        self.assertIn("'=HYPERLINK", rows)  # no spreadsheet formulas
        summary = self.client.get('/console/platform/books/schedule-c.csv?period=year&year=2026').content.decode()
        self.assertIn('1,Gross receipts (charges less sales tax),50.00', summary)
        self.assertIn('31,Net profit,44.16', summary)
        self.assertIn('Sales tax collected by Stripe Managed Payments (not income),3.00', summary)


class ExpenseTests(BooksTestCase):
    def test_add_with_a_receipt_view_it_and_undo_a_delete(self):
        receipt = SimpleUploadedFile('r.pdf', PDF, 'application/pdf')
        response = self.client.post('/console/platform/books/expenses/new/', {
            'date': '2026-12-01', 'payee': 'Heroku', 'amount_usd': '25.00', 'category': 'other',
            'description': 'Hosting', 'paid_from': 'business', 'note': '', 'receipt_file': receipt})
        self.assertEqual(response.status_code, 302)
        expense = Expense.objects.get()
        self.assertEqual(expense.receipt.content_type, 'application/pdf')
        file = self.client.get(f'/console/platform/books/expenses/{expense.pk}/receipt/')
        self.assertEqual((file.status_code, file.content), (200, PDF))
        self.assertEqual(file['Cache-Control'], 'private, no-store')
        response = self.client.post(f'/console/platform/books/expenses/{expense.pk}/delete/')
        undo_id = response['X-Attnd-Undo']
        self.assertFalse(Expense.objects.exists())
        self.client.post(f'/console/undo/{undo_id}/')
        back = Expense.objects.get()
        self.assertEqual((back.payee, back.receipt_id), ('Heroku', expense.receipt_id))

    def test_validation(self):
        response = self.client.post('/console/platform/books/expenses/new/', {
            'date': '2026-12-01', 'payee': 'Things', 'amount_usd': '5', 'category': 'other', 'paid_from': 'business',
            'receipt_file': SimpleUploadedFile('r.pdf', b'not a pdf', 'application/pdf')})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Part V other expenses need a description')
        self.assertContains(response, 'PDF or an image')
        self.assertFalse(Expense.objects.exists())

    def test_history_and_undo_of_an_owner_entry(self):
        response = self.client.post('/console/platform/books/owner/new/', {
            'date': '2026-12-01', 'kind': 'draw', 'amount_usd': '100', 'note': 'December'})
        entry = OwnerEntry.objects.get()
        from console.models import HistoryRecord
        self.assertTrue(HistoryRecord.objects.filter(log_entry__object_id=str(entry.pk)).exists())
        self.client.post(f'/console/undo/{response["X-Attnd-Undo"]}/')
        self.assertFalse(OwnerEntry.objects.exists())

    def test_purge_keeps_receipts_in_use(self):
        used = Receipt.objects.create(name='a.pdf', content_type='application/pdf', size=3, data=b'abc')
        Expense.objects.create(date=date(2026, 1, 1), payee='x', amount_usd=D('1'), receipt=used)
        Receipt.objects.create(name='b.pdf', content_type='application/pdf', size=3, data=b'abc')
        from django.utils import timezone
        self.assertEqual(books.purge_receipts(timezone.now() + timedelta(days=3)), 1)
        self.assertEqual(list(Receipt.objects.all()), [used])


@override_settings(STRIPE_SECRET_KEY='sk_test_x', STRIPE_WEBHOOK_SECRET='whsec_x')
class StripeSyncTests(BooksTestCase):
    def fetching(self, rows):
        return mock.patch('platform_admin.books_stripe.fetch', return_value=rows)

    def test_sync_is_idempotent_and_splits_the_tax(self):
        rows = [bt('txn_1', 'charge', 5300, fee=184, tax=300, source='ch_9'),
                bt('txn_2', 'refund', -5300, fee=0, tax=-300, source='re_1'),
                bt('txn_3', 'payout', -4816, source='po_1'),
                bt('txn_4', 'adjustment', -1500, category='dispute', source='dp_1'),
                bt('txn_5', 'stripe_fee', -200, category='fee', source=None),
                bt('txn_6', 'topup', 1000, category='topup')]
        with self.fetching(rows):
            first = books_stripe.sync(via='command')
        self.assertEqual((first.status, first.fetched, first.created), (StripeSync.OK, 6, 6))
        charge = StripeTransaction.objects.get(stripe_id='txn_1')
        self.assertEqual((charge.kind, charge.amount_usd, charge.fee_usd, charge.tax_usd),
                         ('charge', D('53.00'), D('1.84'), D('3.00')))
        kinds = dict(StripeTransaction.objects.values_list('stripe_id', 'kind'))
        self.assertEqual(kinds, {'txn_1': 'charge', 'txn_2': 'refund', 'txn_3': 'payout', 'txn_4': 'dispute',
                                 'txn_5': 'fee', 'txn_6': 'other'})
        with self.fetching(rows):
            again = books_stripe.sync()
        self.assertEqual((again.created, again.updated), (0, 0))
        self.assertEqual(StripeTransaction.objects.count(), 6)
        changed = [dict(rows[0], description='changed')]
        with self.fetching(changed):
            third = books_stripe.sync()
        self.assertEqual((third.created, third.updated), (0, 1))

    def test_tax_from_our_invoice_when_stripe_gives_none(self):
        from events.models import Event
        from platform_admin.models import Invoice
        event = Event.objects.create(name='Fest', start_time=at(date(2026, 11, 1)), user=self.organizer)
        Invoice.objects.create(number='ATT-2026-0099', event=event, plan='standard', amount_usd=D('0.50'),
                               status='paid', stripe_charge='ch_7', tax_usd=D('0.03'))
        with self.fetching([bt('txn_1', 'charge', 53, fee=32, source='ch_7')]):
            books_stripe.sync()
        row = StripeTransaction.objects.get()
        self.assertEqual((row.tax_usd, row.fee_usd), (D('0.03'), D('0.32')))
        self.assertEqual(books.stripe_parts(row)['receipts'], D('0.50'))

    def test_a_missing_permission_is_explained(self):
        import stripe
        error = stripe.PermissionError('The provided key does not have the required permissions', http_status=403)
        with mock.patch('platform_admin.books_stripe.fetch', side_effect=error), \
                mock.patch('diagnostics.log.warning') as warn:
            run = books_stripe.sync()
        self.assertEqual(run.status, StripeSync.NO_PERMISSION)
        self.assertIn('Balance: Read', run.message)
        warn.assert_called_once()
        response = self.client.get('/console/platform/books/')
        self.assertContains(response, 'Balance: Read')

    def test_sync_now_button_and_the_schedule(self):
        with self.fetching([bt('txn_1', 'charge', 1000, fee=59)]):
            response = self.client.post('/console/platform/books/stripe/sync/')
            self.assertEqual(response.status_code, 302)
            self.assertEqual(books_stripe.scheduled(), '')  # synced a moment ago
        StripeSync.objects.update(started_at=at(date(2026, 1, 1)))
        with self.fetching([]) as fetch:
            self.assertIn('books: ok', books.scheduled())
        fetch.assert_called_once()
        self.assertIsNotNone(fetch.call_args.args[0])  # only the last few days
        with self.fetching([]) as fetch:
            self.client.post('/console/platform/books/stripe/sync/', {'from_start': '1'})
        self.assertIsNone(fetch.call_args.args[0])  # everything again

    @override_settings(STRIPE_SECRET_KEY='')
    def test_without_stripe(self):
        self.assertEqual(books_stripe.scheduled(), '')
        self.assertEqual(books_stripe.sync().status, StripeSync.FAILED)


class CapabilityTests(BooksTestCase):
    NAMES = ['add_expense', 'edit_expense', 'delete_expense', 'add_owner_entry', 'edit_owner_entry',
             'delete_owner_entry', 'upload_bank_statement', 'resolve_statement_line', 'sync_stripe_books']

    def test_declared_with_examples_and_listed_only_for_people_who_keep_the_books(self):
        from agent import capabilities as K
        caps = K.capabilities()
        for name in self.NAMES + ['books_report', 'page:books', 'page:books_transactions_export',
                                  'page:books_summary_export']:
            cap = caps[name]
            self.assertEqual(cap.permission, 'platform_admin.manage_books', name)
            self.assertTrue(cap.allowed(self.admin), name)
            self.assertFalse(cap.allowed(self.staff), name)
            if cap.kind == 'write':
                self.assertIsNotNone(cap.example, name)
                self.assertNotEqual(cap.ask, 'always', name)
        self.assertEqual(caps['delete_expense'].ask, 'page')
        self.assertEqual(caps['sync_stripe_books'].ask, 'never')
        self.assertTrue(caps['sync_stripe_books'].idempotent)

    def test_ask_attnd_and_mcp_run_the_same_views(self):
        from agent import internal, registry
        from agent.models import AgentRun
        run = AgentRun.objects.create(user=self.root, goal='Add my Heroku bill',
                                      session_key=self.client.session.session_key, host='testserver', secure=True)
        writes = registry.registry()['writes']
        out = internal.execute(run, writes['add_expense'], {
            'date': '2026-12-01', 'payee': 'Heroku', 'amount_usd': 25, 'category': 'other',
            'description': 'Hosting', 'paid_from': 'business', 'note': None, 'receipt_file': None})
        self.assertTrue(out['ok'], out)
        expense = Expense.objects.get()
        out = internal.execute(run, writes['edit_expense'], {'expense_id': expense.pk, 'category': 'utilities'})
        self.assertTrue(out['ok'], out)
        expense.refresh_from_db()
        self.assertEqual((expense.category, expense.payee), ('utilities', 'Heroku'))
        out = internal.execute(run, writes['add_owner_entry'], {'date': '2026-12-02', 'kind': 'draw',
                                                                 'amount_usd': 200, 'note': None})
        self.assertTrue(out['ok'], out)
        from agent.registry import call_function
        data = call_function(self.root, 'books_report', {'period': 'year', 'year': 2026})
        self.assertEqual(data['line_28_total_expenses'], '25.00')
        self.assertEqual(data['owner']['draws'], '200.00')
        self.assertEqual(call_function(self.staff, 'books_report', {}), {'error': 'Not available to you.'})
