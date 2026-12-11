"""Platform → Books as components (platform_admin.manage_books, audience `superuser`; docs/web/bookkeeping.md): the
Schedule C report of a period, expenses and owner entries (a row with Edit / Delete and the add / edit form), the bank
statements (the upload form, the saved banks, the lines to decide with Link / Make a draft / Ignore) and the Stripe
sync. The Books pages draw them and so do the chat and MCP cards, whose buttons and forms run the same writes (none
asks always: expenses and owner entries are tracked by Undo, so their deletes ask only on the page)."""
from django.http import Http404
from django.urls import reverse

from console.components import component, form_json

BOOKS = 'platform_admin.manage_books'


def _books(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(BOOKS)):
        raise Http404


def _usd(value):
    return f'{value or 0:,.2f}'


def _period(user, rep=None, period_query=''):
    """The report of the page's period, or the year to date (the chat)."""
    from urllib.parse import urlencode

    from platform_admin import books
    if rep is None:
        start, end, label, params = books.period({})
        rep, period_query = books.report(start, end, user, label), urlencode(params)
    return rep, period_query


@component('books_report', 'Books report', 'Platform admins: the Schedule C report of a period by line: income, '
           'every expense line, net profit; CSVs.',
           help='The year to date in the chat (the books_report read takes any period; the page has the period '
                'picker). Owner draws and contributions, sales tax and Stripe payouts are kept apart; drafts and '
                'statement lines still to decide are left out and counted. A bookkeeping aid, not tax advice.',
           ids=(), audience='superuser', permission=BOOKS, page=lambda ids: reverse('books:home'))
def books_report(user, rep=None, period_query=''):
    from platform_admin import books
    _books(user)
    rep, query = _period(user, rep, period_query)
    home = reverse('books:home')
    sync = rep['stripe']['last_sync']
    waiting = rep['waiting']
    return {
        'name': f"Books: {rep['label']}", 'label': rep['label'], 'disclaimer': books.DISCLAIMER,
        'gross_income': _usd(rep['gross_income']), 'total_expenses': _usd(rep['total_expenses']),
        'net_profit': _usd(rep['net_profit']), 'sales_tax': _usd(rep['sales_tax']),
        'income': [{'line': line, 'label': label, 'amount': _usd(rep[key]), 'total': line == '7'}
                   for line, label, key in (('1', 'Gross receipts (Stripe charges less sales tax)', 'gross_receipts'),
                                            ('2', 'Returns and allowances (refunds, disputes)', 'returns'),
                                            ('3', 'Line 1 less line 2', 'line3'), ('4', 'Cost of goods sold', 'cogs'),
                                            ('5', 'Gross profit', 'gross_profit'), ('6', 'Other income', 'other_income'),
                                            ('7', 'Gross income', 'gross_income'))],
        'lines': [{'line': r['line'], 'label': r['label'], 'note': r['note'],
                   'amount': _usd(r['amount']) if r['amount'] else ''} for r in rep['lines'] if r['key'] != 'home_office'],
        'totals': [{'line': line, 'label': label, 'amount': _usd(rep[key]), 'total': line in ('28', '31')}
                   for line, label, key in (('28', 'Total expenses', 'total_expenses'),
                                            ('29', 'Tentative profit', 'tentative_profit'),
                                            ('30', 'Business use of your home', 'home_office'),
                                            ('31', 'Net profit', 'net_profit'))],
        'part_v': [{'description': p['description'], 'amount': _usd(p['amount'])} for p in rep['part_v']],
        'kept_apart': [{'label': 'Owner draws', 'amount': _usd(rep['owner']['draws'])},
                       {'label': 'Owner contributions' + (f" (${_usd(rep['owner']['paid_personally'])} of expenses "
                                                          'paid personally)' if rep['owner']['paid_personally'] else ''),
                        'amount': _usd(rep['owner']['contributions'])},
                       {'label': 'Sales tax collected by Stripe Managed Payments', 'amount': _usd(rep['sales_tax'])},
                       {'label': 'Stripe payouts to the bank', 'amount': _usd(rep['stripe']['payouts'])}],
        'not_counted': rep['stripe']['not_counted'],
        'estimate': {'tax': _usd(rep['estimate']['self_employment_tax']),
                     'quarterly': _usd(rep['estimate']['quarterly']) if rep['estimate']['quarterly'] else '',
                     'due': ', '.join(rep['estimate']['due']), 'note': rep['estimate']['note']},
        'waiting': {'expenses': waiting['draft_expenses'], 'owner': waiting['draft_owner_entries'],
                    'lines': waiting['statement_lines'],
                    'any': bool(waiting['draft_expenses'] or waiting['draft_owner_entries'] or waiting['statement_lines']),
                    'expenses_url': f'{home}?tab=expenses&{query}', 'owner_url': f'{home}?tab=owner&{query}',
                    'lines_url': f'{home}?tab=statements'},
        'sync': ({'ok': sync.status == 'ok', 'message': sync.message} if sync else None),
        'summary_csv': f"{reverse('books:summary_csv')}?{query}",
        'transactions_csv': f"{reverse('books:transactions_csv')}?{query}", 'url': f'{home}?{query}',
    }


# ---------------------------------------------------------------------------------------------------------------------
# Expenses and owner entries: a row (Edit, Delete) and the form (add / edit)
# ---------------------------------------------------------------------------------------------------------------------

def _expenses(user):
    from platform_admin import books
    from platform_admin.models import Expense
    _books(user)
    start, end, _, _ = books.period({})
    rows = Expense.objects.for_user(user).filter(date__gte=start, date__lte=end).select_related('receipt')
    rows = sorted(rows, key=lambda e: (bool(e.category), -e.date.toordinal()))[:100]
    return [{'expense_id': e.pk, 'expense': e} for e in rows]


def _expense(user, expense_id):
    from platform_admin.models import Expense
    _books(user)
    expense = Expense.objects.for_user(user).select_related('receipt').filter(pk=expense_id).first()
    if expense is None:
        raise Http404
    return expense


@component('expense_row', 'Expense', 'Platform admins: one business expense: date, payee, Schedule C line (or a '
           'draft), amount, paid from, receipt; Delete.',
           help='With no ids: this year’s, drafts first (the page shows the period it is set to). Delete asks on the '
                'page; Undo brings it back with its receipt.',
           ids=('expense_id',), expand=_expenses, detail='expense_form', audience='superuser', permission=BOOKS,
           actions=(('delete_expense', 'Delete'),), page=lambda ids: reverse('books:expense', args=[ids['expense_id']]))
def expense_row(user, expense_id=None, expense=None):
    from platform_admin import books
    e = expense or _expense(user, expense_id)
    _books(user)
    return {'id': e.pk, 'name': e.payee, 'date': f'{e.date:%b %-d, %Y}', 'description': e.description,
            'draft': not e.category, 'amount': _usd(e.amount_usd), 'meals': e.category == 'meals',
            'line': f'Line {books.LINES[e.category]}: {books.LABELS[e.category]}' if e.category in books.LINES else '',
            'personal': e.paid_from == 'personal',
            'receipt': e.receipt.name if e.receipt_id else '',
            'receipt_url': reverse('books:receipt', args=[e.pk]) if e.receipt_id else '',
            'url': reverse('books:expense', args=[e.pk]),
            'actions': [{'name': 'delete_expense', 'style': 'ghost',
                         'confirm_text': 'Delete this expense? Undo brings it back.'}]}


def _form_data(form, action, label='Save'):
    data = form_json(form, [bf.name for bf in form], action=action, submit=[{'label': label, 'style': 'primary'}])
    data['no_ai'] = True  # the owner's own numbers
    return data


@component('expense_form', 'Expense form', 'Platform admins: add or edit a business expense: date, payee, amount, '
           'Schedule C category, receipt.',
           help='Without expense_id: a new one. A draft from a bank statement counts once it has a category. Undo '
                'takes a save back.',
           ids=(), optional_ids=('expense_id',), audience='superuser', permission=BOOKS,
           renders=('add_expense', 'edit_expense'), actions=(('delete_expense', 'Delete'),),
           page=lambda ids: (reverse('books:expense', args=[ids['expense_id']]) if ids.get('expense_id')
                             else reverse('books:expense_new')))
def expense_form(user, expense_id=None, expense=None, form=None):
    from platform_admin import books
    from platform_admin.forms_books import ExpenseForm
    _books(user)
    if expense is None and expense_id:
        expense = _expense(user, expense_id)
    form = form or (ExpenseForm(instance=expense) if expense else ExpenseForm(initial={'date': books.today()}))
    url = reverse('books:expense', args=[expense.pk]) if expense else reverse('books:expense_new')
    return {'id': expense.pk if expense else None, 'title': f'Expense: {expense}' if expense else 'New expense',
            'name': str(expense) if expense else 'New expense', 'form': _form_data(form, url),
            'draft': bool(expense and not expense.category),
            'receipt': expense.receipt.name if expense and expense.receipt_id else '',
            'receipt_url': reverse('books:receipt', args=[expense.pk]) if expense and expense.receipt_id else '',
            'lines': [{'line': line, 'label': label, 'help': text} for _key, line, label, text in books.CATEGORIES],
            'actions': [{'name': 'delete_expense', 'style': 'danger',
                         'confirm_text': 'Delete this expense? Undo brings it back.'}] if expense else []}


ENTRY = {'entry_id': 'owner_entry_id'}


def _entries(user):
    from platform_admin import books
    from platform_admin.models import OwnerEntry
    _books(user)
    start, end, _, _ = books.period({})
    return [{'owner_entry_id': o.pk, 'owner_entry': o}
            for o in OwnerEntry.objects.for_user(user).filter(date__gte=start, date__lte=end)[:100]]


def _entry(user, owner_entry_id):
    from platform_admin.models import OwnerEntry
    _books(user)
    entry = OwnerEntry.objects.for_user(user).filter(pk=owner_entry_id).first()
    if entry is None:
        raise Http404
    return entry


@component('owner_entry_row', 'Owner entry', 'Platform admins: one owner draw or contribution (never on Schedule C): '
           'date, kind, amount, note; Delete.',
           help='With no ids: this year’s. Delete asks on the page; Undo brings it back.',
           ids=('owner_entry_id',), expand=_entries, detail='owner_entry_form', audience='superuser', permission=BOOKS,
           kwarg_map=ENTRY, actions=(('delete_owner_entry', 'Delete'),),
           page=lambda ids: reverse('books:owner_entry', args=[ids['owner_entry_id']]))
def owner_entry_row(user, owner_entry_id=None, owner_entry=None):
    o = owner_entry or _entry(user, owner_entry_id)
    _books(user)
    return {'id': o.pk, 'name': o.get_kind_display(), 'date': f'{o.date:%b %-d, %Y}', 'kind': o.get_kind_display(),
            'draft': o.draft, 'amount': _usd(o.amount_usd), 'note': o.note[:80],
            'url': reverse('books:owner_entry', args=[o.pk]),
            'actions': [{'name': 'delete_owner_entry', 'style': 'ghost',
                         'confirm_text': 'Delete this owner entry? Undo brings it back.'}]}


@component('owner_entry_form', 'Owner entry form', 'Platform admins: add or edit an owner draw or contribution '
           '(money out to or in from the owner).',
           help='Without owner_entry_id: a new one. Saving a draft from a bank statement makes it a real entry.',
           ids=(), optional_ids=('owner_entry_id',), audience='superuser', permission=BOOKS, kwarg_map=ENTRY,
           renders=('add_owner_entry', 'edit_owner_entry'), actions=(('delete_owner_entry', 'Delete'),),
           page=lambda ids: (reverse('books:owner_entry', args=[ids['owner_entry_id']]) if ids.get('owner_entry_id')
                             else reverse('books:owner_new')))
def owner_entry_form(user, owner_entry_id=None, owner_entry=None, form=None):
    from platform_admin import books
    from platform_admin.forms_books import OwnerEntryForm
    _books(user)
    entry = owner_entry
    if entry is None and owner_entry_id:
        entry = _entry(user, owner_entry_id)
    form = form or (OwnerEntryForm(instance=entry) if entry else OwnerEntryForm(initial={'date': books.today()}))
    url = reverse('books:owner_entry', args=[entry.pk]) if entry else reverse('books:owner_new')
    return {'id': entry.pk if entry else None, 'title': f'Owner entry: {entry}' if entry else 'New owner entry',
            'name': str(entry) if entry else 'New owner entry', 'form': _form_data(form, url),
            'draft': bool(entry and entry.draft),
            'actions': [{'name': 'delete_owner_entry', 'style': 'danger',
                         'confirm_text': 'Delete this owner entry? Undo brings it back.'}] if entry else []}


# ---------------------------------------------------------------------------------------------------------------------
# Bank statements: the lines to decide and the upload
# ---------------------------------------------------------------------------------------------------------------------

LINE = {'line_id': 'statement_line_id'}


def _open_lines(user, limit=100):
    from platform_admin.models import StatementLine
    _books(user)
    lines = StatementLine.objects.for_user(user).select_related('expense', 'owner_entry', 'payout')
    found = [ln for ln in lines.filter(status__in=(StatementLine.SUGGESTED, StatementLine.MATCHED,
                                                   StatementLine.DRAFT))[:400] if ln.open]
    return [{'statement_line_id': ln.pk, 'line': ln} for ln in found[:limit]]


@component('statement_line_row', 'Bank statement line', 'Platform admins: one bank statement line to decide: link '
           'it to a possible match, make a draft from it, or ignore it.',
           help='With no ids: every line still to decide. Possible matches are expenses or owner entries of the same '
                'amount a few days around it. Undo takes a decision back.',
           ids=('statement_line_id',), expand=_open_lines, audience='superuser', permission=BOOKS, kwarg_map=LINE,
           actions=(('resolve_statement_line', 'Decide'),),
           page=lambda ids: reverse('books:home') + '?tab=statements')
def statement_line_row(user, statement_line_id=None, line=None):
    from platform_admin import books_statements
    from platform_admin.models import StatementLine
    _books(user)
    ln = line or StatementLine.objects.for_user(user).filter(pk=statement_line_id).first()
    if ln is None:
        raise Http404
    actions = []
    if ln.open:
        actions = [{'name': 'resolve_statement_line', 'label': f"Link: {s['text']}", 'style': 'secondary',
                    'fields': {'action': f"link_{s['kind']}", 'entry_id': s['id']}}
                   for s in books_statements.suggestions(ln, user)]
        actions += [{'name': 'resolve_statement_line', 'label': 'Make a draft', 'style': 'ghost',
                     'fields': {'action': 'draft'}},
                    {'name': 'resolve_statement_line', 'label': 'Ignore', 'style': 'ghost',
                     'fields': {'action': 'ignore'}}]
    became = ''
    if ln.expense_id:
        became = str(ln.expense)
    elif ln.owner_entry_id:
        became = str(ln.owner_entry)
    return {'id': ln.pk, 'name': ln.description[:70] or ln.bank, 'date': f'{ln.date:%b %-d, %Y}', 'bank': ln.bank,
            'amount': _usd(ln.amount_usd), 'out': ln.amount_usd < 0, 'open': ln.open,
            'status': ln.get_status_display(), 'became': became, 'actions': actions,
            'url': reverse('books:home') + '?tab=statements'}


@component('bank_statements', 'Bank statements', 'Platform admins: upload a bank statement CSV, the saved banks, '
           'recent uploads and every line still to decide.',
           help='Lines already imported are skipped, Stripe payouts are recognised and never count as income, '
                'possible matches wait to be decided, the rest become drafts to categorise. Undo removes an import’s '
                'drafts.',
           ids=(), audience='superuser', permission=BOOKS, parts=('statement_line_row',),
           renders=('upload_bank_statement',), page=lambda ids: reverse('books:home') + '?tab=statements')
def bank_statements(user, form=None):
    from console.components import get
    from platform_admin.forms_books import StatementForm
    from platform_admin.models import BankMapping, BankStatement
    _books(user)
    upload = _form_data(form or StatementForm(), reverse('books:statement_upload'), 'Upload and import')
    parts = [{**get('statement_line_row').data(user, line=entry['line']), 'component': 'statement_line_row',
              'ids': {'statement_line_id': entry['statement_line_id']}} for entry in _open_lines(user)]
    return {'name': 'Bank statements', 'title': 'Upload a bank statement', 'form': upload, 'parts': parts,
            'banks': [{'bank': m.bank, 'date': m.date_column, 'description': m.description_column,
                       'amount': m.amount_column, 'debit': m.debit_column, 'credit': m.credit_column,
                       'negate': m.negate} for m in BankMapping.objects.for_user(user)],
            'uploads': [{'when': f'{s.uploaded_at:%b %-d, %Y}', 'bank': s.bank, 'filename': s.filename,
                         'new': (s.counts or {}).get('new', 0), 'duplicates': (s.counts or {}).get('duplicates', 0),
                         'payouts': (s.counts or {}).get('payouts', 0), 'drafts': (s.counts or {}).get('drafts', 0)}
                        for s in BankStatement.objects.for_user(user)[:12]],
            'url': reverse('books:home') + '?tab=statements'}


@component('books_stripe', 'Stripe in the books', "Platform admins: whether Stripe's key is set, the last syncs into "
           'the books, with Sync now and Read all again.',
           help='Read-only on Stripe; it also runs every 6 hours. Read all again reads every transaction, after a '
                'permission was added to the key. The page lists the period’s transactions.',
           ids=(), audience='superuser', permission=BOOKS, actions=(('sync_stripe_books', 'Sync now'),),
           page=lambda ids: reverse('books:home') + '?tab=stripe')
def books_stripe(user):
    from platform_admin import books_stripe as S
    from platform_admin.models import StripeSync
    _books(user)
    syncs = list(StripeSync.objects.for_user(user)[:8])
    last = next((s for s in syncs if s.status != StripeSync.RUNNING), None)
    return {'name': 'Stripe in the books', 'mode': S.key_mode(), 'configured': S.configured(),
            'last_ok': bool(last and last.status == StripeSync.OK), 'last_message': last.message if last else '',
            'syncs': [{'started': f'{s.started_at:%b %-d, %H:%M}', 'via': s.via, 'ok': s.status == StripeSync.OK,
                       'status': s.get_status_display(), 'fetched': s.fetched, 'created': s.created,
                       'message': s.message} for s in syncs],
            'actions': [{'name': 'sync_stripe_books', 'label': 'Sync now', 'style': 'primary'},
                        {'name': 'sync_stripe_books', 'label': 'Read all again', 'style': 'secondary',
                         'fields': {'from_start': '1'}}],
            'url': reverse('books:home') + '?tab=stripe'}
