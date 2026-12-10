"""Platform → Books (`/console/platform/books/`, platform admins and superusers: `platform_admin.manage_books`):
bookkeeping for the owner's Schedule C (docs/web/bookkeeping.md). The report for any date range, expenses with their
receipts, owner draws and contributions, the Stripe sync and bank statement uploads.

Every change is a registered action (Ask Attnd, MCP and the page run the same view). Expenses and owner entries are
tracked by Undo and History (console/undo.py TRACKED), so their deletes are undoable and ask only on the page
(ask='page'); the Stripe sync only reads Stripe; the exports are reads (the person's own download)."""

from urllib.parse import urlencode

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from agent.registry import agent_action
from agent.registry import param as P
from attnd.permissions import requires
from credit import history
from diagnostics import log
from platform_admin import books, books_statements, books_stripe
from platform_admin.forms_books import ExpenseForm, OwnerEntryForm, StatementForm
from platform_admin.models import (BOOKS_PERMISSION, BankMapping, BankStatement, Expense, OwnerEntry, Receipt,
                                   StatementLine, StripeSync)

books_required = requires(BOOKS_PERMISSION)
TABS = [('report', 'Schedule C'), ('expenses', 'Expenses'), ('owner', 'Owner'), ('stripe', 'Stripe'),
        ('statements', 'Bank statements')]
PERIOD_HELP = ('?period=ytd (default) | month&month=YYYY-MM | quarter&year=&quarter=1-4 | year&year= | '
               'custom&start=YYYY-MM-DD&end=YYYY-MM-DD')


def _back(tab, request=None):
    query = {'tab': tab}
    if request is not None:
        query.update({k: v for k, v in request.GET.items() if k in ('period', 'year', 'quarter', 'month', 'start',
                                                                    'end')})
    return redirect(reverse('books:home') + '?' + urlencode(query))


def _component(form, action, label):
    from console.components import form_json
    return form_json(form, [bf.name for bf in form], action=action, submit=[{'label': label, 'style': 'primary'}])


def _errors(form):
    return '; '.join(f'{k}: {v[0]}' for k, v in form.errors.items())


@agent_action('books', 'The business books (Platform → Books): the Schedule C report for a date range, expenses, '
              'owner entries, Stripe, bank statements.',
              help='?tab=report|expenses|owner|stripe|statements and ' + PERIOD_HELP + '. books_report returns the '
                   'same report as data.', kind='read')
@books_required
def home(request):
    tab = request.GET.get('tab') if request.GET.get('tab') in dict(TABS) else 'report'
    start, end, label, params = books.period(request.GET)
    user = request.user
    rep = books.report(start, end, user, label)
    ctx = {'tabs': TABS, 'tab': tab, 'rep': rep, 'params': params, 'periods': books.PERIODS,
           'disclaimer': books.DISCLAIMER, 'query': request.GET.urlencode(), 'stripe_mode': books_stripe.key_mode(),
           'years': list(range(books.today().year, 2024, -1)), 'period_query': urlencode(params),
           'quarter': str(params.get('quarter') or (start.month - 1) // 3 + 1)}
    if tab == 'expenses':
        rows = list(Expense.objects.for_user(user).filter(date__gte=start, date__lte=end).select_related('receipt'))
        for e in rows:
            e.line_label = f'Line {books.LINES[e.category]}: {books.LABELS[e.category]}' if e.category in books.LINES \
                else ''
        ctx['expenses'] = sorted(rows, key=lambda e: (bool(e.category), -e.date.toordinal()))
    elif tab == 'owner':
        ctx['entries'] = OwnerEntry.objects.for_user(user).filter(date__gte=start, date__lte=end)
    elif tab == 'stripe':
        ctx['transactions'] = [{'tx': t, 'date': books.local_date(t.created)}
                               for t in books._stripe_rows(start, end, user).order_by('-created')[:500]]
        ctx['syncs'] = StripeSync.objects.for_user(user)[:8]
        ctx['configured'] = books_stripe.configured()
    elif tab == 'statements':
        ctx['upload'] = _component(StatementForm(), reverse('books:statement_upload'), 'Upload and import')
        ctx['mappings'] = BankMapping.objects.for_user(user)
        ctx['statements'] = BankStatement.objects.for_user(user)[:12]
        lines = StatementLine.objects.for_user(user).select_related('expense', 'owner_entry', 'payout')
        ctx['open_lines'] = [{'line': ln, 'suggestions': books_statements.suggestions(ln, user)}
                             for ln in lines.filter(status__in=(StatementLine.SUGGESTED, StatementLine.MATCHED,
                                                                StatementLine.DRAFT))[:400] if ln.open]
        ctx['recent_lines'] = lines[:60]
    return render(request, 'platform_admin/books.html', ctx)


# ---------------------------------------------------------------------------------------------------------------------
# Expenses
# ---------------------------------------------------------------------------------------------------------------------

def _save_receipt(form, expense, user):
    upload = form.cleaned_data.get('receipt_file')
    if upload:
        expense.receipt = Receipt.objects.create(name=upload.name[:200], content_type=upload.receipt_type,
                                                 size=upload.size, data=upload.read(), created_by=user)
    elif form.cleaned_data.get('remove_receipt'):
        expense.receipt = None  # the Receipt row stays a day, so Undo can bring it back (books.purge_receipts)


def _expense_page(request, form, expense=None):
    action = reverse('books:expense', args=[expense.pk]) if expense else reverse('books:expense_new')
    return render(request, 'platform_admin/books_form.html', {
        'title': 'Edit the expense' if expense else 'Add an expense', 'tab': 'expenses', 'expense': expense,
        'form': _component(form, action, 'Save'), 'disclaimer': books.DISCLAIMER, 'help': books.CATEGORIES})


@agent_action('add_expense', 'Add a business expense on its Schedule C line (Platform → Books), with a receipt.',
              help='category = the line (meals count 50%; home_office = line 30, car_truck = line 9: enter the '
                   "year's figure by hand; other = Part V with a description); empty category = a draft. paid_from "
                   'personal = the owner paid with a personal card (also an owner contribution). Undo removes it.',
              form=ExpenseForm, exclude_fields=('remove_receipt',), title='Added an expense',
              example={'date': '2026-12-01', 'payee': 'Heroku', 'amount_usd': 25, 'category': 'other',
                       'description': 'Heroku hosting', 'paid_from': 'business', 'note': None,
                       'receipt_file': None})
@books_required
def expense_new(request):
    if request.method != 'POST':
        return _expense_page(request, ExpenseForm(initial={'date': books.today()}))
    form = ExpenseForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, 'Check the expense: ' + _errors(form))
        return _expense_page(request, form)
    expense = form.save(commit=False)
    expense.created_by = request.user
    _save_receipt(form, expense, request.user)
    expense.save()
    messages.success(request, f'Added the expense {expense}.')
    return _back('expenses')


def _expense(request, expense_id):
    expense = Expense.objects.for_user(request.user).filter(pk=expense_id).first()
    if expense is None:
        raise Http404
    return expense


@agent_action('edit_expense', 'Change an expense: date, payee, amount, Schedule C category, description, paid from, '
              'note or receipt.',
              help='A draft (from a bank statement) becomes a real expense once it has a category. Undo takes it back.',
              form=ExpenseForm, prefill=True, title='Changed an expense',
              example={'expense_id': 1, 'category': 'other', 'description': 'Heroku hosting'})
@books_required
def expense_edit(request, expense_id):
    expense = _expense(request, expense_id)
    if request.method != 'POST':
        return _expense_page(request, ExpenseForm(instance=expense), expense)
    form = ExpenseForm(request.POST, request.FILES, instance=expense)
    if not form.is_valid():
        messages.error(request, 'Check the expense: ' + _errors(form))
        return _expense_page(request, form, expense)
    expense = form.save(commit=False)
    _save_receipt(form, expense, request.user)
    expense.save()
    messages.success(request, f'Saved the expense {expense}.')
    return _back('expenses')


@agent_action('delete_expense', 'Delete an expense (Undo brings it back, with its receipt).', ask='page',
              title='Deleted an expense', example={'expense_id': 1})
@books_required
@require_POST
def expense_delete(request, expense_id):
    expense = _expense(request, expense_id)
    text = str(expense)
    expense.delete()
    messages.success(request, f'Deleted the expense {text}.')
    return _back('expenses')


@books_required
def receipt(request, expense_id):
    """An expense's receipt file, only for people who keep the books (never a public address)."""
    expense = _expense(request, expense_id)
    row = Receipt.objects.for_user(request.user).filter(pk=expense.receipt_id).first()
    if row is None:
        raise Http404
    response = HttpResponse(bytes(row.data), content_type=row.content_type)
    safe = ''.join(c for c in row.name if c.isalnum() or c in '._- ')[:120] or 'receipt'
    response['Content-Disposition'] = f'inline; filename="{safe}"'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response


# ---------------------------------------------------------------------------------------------------------------------
# Owner entries
# ---------------------------------------------------------------------------------------------------------------------

def _owner_page(request, form, entry=None):
    action = reverse('books:owner_entry', args=[entry.pk]) if entry else reverse('books:owner_new')
    return render(request, 'platform_admin/books_form.html', {
        'title': 'Edit the owner entry' if entry else 'Add an owner draw or contribution', 'tab': 'owner',
        'entry': entry, 'form': _component(form, action, 'Save'), 'disclaimer': books.DISCLAIMER})


@agent_action('add_owner_entry', 'Record an owner draw (money to the owner) or contribution (money in from the '
              'owner); never on Schedule C.', form=OwnerEntryForm, title='Added an owner entry',
              help='Undo removes it.',
              example={'date': '2026-12-01', 'kind': 'contribution', 'amount_usd': 500, 'note': 'Opening deposit'})
@books_required
def owner_new(request):
    if request.method != 'POST':
        return _owner_page(request, OwnerEntryForm(initial={'date': books.today()}))
    form = OwnerEntryForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Check the entry: ' + _errors(form))
        return _owner_page(request, form)
    entry = form.save(commit=False)
    entry.created_by = request.user
    entry.save()
    messages.success(request, f'Added the owner entry {entry}.')
    return _back('owner')


def _entry(request, entry_id):
    entry = OwnerEntry.objects.for_user(request.user).filter(pk=entry_id).first()
    if entry is None:
        raise Http404
    return entry


@agent_action('edit_owner_entry', 'Change an owner draw or contribution (a draft from a bank statement becomes a '
              'real entry when saved).', form=OwnerEntryForm, prefill=True, title='Changed an owner entry',
              example={'entry_id': 1, 'kind': 'draw'})
@books_required
def owner_edit(request, entry_id):
    entry = _entry(request, entry_id)
    if request.method != 'POST':
        return _owner_page(request, OwnerEntryForm(instance=entry), entry)
    form = OwnerEntryForm(request.POST, instance=entry)
    if not form.is_valid():
        messages.error(request, 'Check the entry: ' + _errors(form))
        return _owner_page(request, form, entry)
    entry = form.save(commit=False)
    entry.draft = False
    entry.save()
    messages.success(request, f'Saved the owner entry {entry}.')
    return _back('owner')


@agent_action('delete_owner_entry', 'Delete an owner draw or contribution (Undo brings it back).', ask='page',
              title='Deleted an owner entry', example={'entry_id': 1})
@books_required
@require_POST
def owner_delete(request, entry_id):
    entry = _entry(request, entry_id)
    text = str(entry)
    entry.delete()
    messages.success(request, f'Deleted the owner entry {text}.')
    return _back('owner')


# ---------------------------------------------------------------------------------------------------------------------
# Bank statements
# ---------------------------------------------------------------------------------------------------------------------

@agent_action('upload_bank_statement', "Import a bank statement CSV: payouts recognised, matches suggested, the rest "
              'drafted for the owner to categorise.',
              help="Column names are saved per bank (empty = the bank's saved mapping, else a guess from the header). "
                   'Lines already imported are skipped; Stripe payouts are never counted as income. Undo removes the '
                   'drafts it made.',
              form=StatementForm, title='Imported a bank statement',
              example={'bank': 'Mercury', 'file': None, 'date_column': 'Date', 'description_column': 'Description',
                       'amount_column': 'Amount', 'debit_column': None, 'credit_column': None, 'negate': False})
@books_required
def statement_upload(request):
    if request.method != 'POST':
        return render(request, 'platform_admin/books_form.html', {
            'title': 'Upload a bank statement', 'tab': 'statements', 'disclaimer': books.DISCLAIMER,
            'form': _component(StatementForm(), reverse('books:statement_upload'), 'Upload and import')})
    form = StatementForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, 'Check the upload: ' + _errors(form))
        return _back('statements')
    d = form.cleaned_data
    upload = d['file']
    data = upload.read(books_statements.MAX_BYTES + 1)
    saved = BankMapping.objects.for_user(request.user).filter(bank__iexact=d['bank']).first()
    given = {k: (d.get(k) or '').strip() for k in StatementForm.MAPPING}
    try:
        headers, _ = books_statements.read_csv(data)
        if any(given.values()):
            mapping = given
        elif saved is not None:
            mapping = {k: getattr(saved, k) for k in StatementForm.MAPPING}
        else:
            found = books_statements.guess(headers)
            mapping = {'date_column': found.get('date', ''), 'description_column': found.get('description', ''),
                       'amount_column': found.get('amount', ''),
                       'debit_column': '' if found.get('amount') else found.get('debit', ''),
                       'credit_column': '' if found.get('amount') else found.get('credit', '')}
        mapping['negate'] = d['negate'] if any(given.values()) or saved is None else (d['negate'] or saved.negate)
        books_statements.lines_of(headers, [], mapping)  # the columns exist
    except books_statements.StatementError as exc:  # Not logged: the person's own file; the message tells them why
        messages.error(request, f'Couldn’t read the statement: {exc}')
        return _back('statements')
    BankMapping.objects.update_or_create(bank=saved.bank if saved else d['bank'], defaults=mapping)
    statement = BankStatement.objects.create(bank=saved.bank if saved else d['bank'], filename=upload.name[:200],
                                             uploaded_by=request.user)
    try:
        counts = books_statements.import_statement(statement, data, mapping, request.user)
    except books_statements.StatementError as exc:  # Not logged: the person's own file; the message tells them why
        statement.delete()
        messages.error(request, f'Couldn’t import the statement: {exc}')
        return _back('statements')
    history.log(request.user, statement, flag=history.ADDITION)
    log.info('server.books.statement_imported', f'{counts["new"]} new statement lines', **counts)
    messages.success(request, f'Imported {counts["new"]} new lines from {statement.bank} ({counts["duplicates"]} '
                              f'already imported): {counts["payouts"]} Stripe payouts, {counts["suggested"]} possible '
                              f'matches to check, {counts["drafts"]} drafts to categorise.')
    return _back('statements')


RESOLVE = ['link_expense', 'link_owner_entry', 'draft', 'ignore']


@agent_action('resolve_statement_line', 'Decide a bank statement line: link it to an existing expense or owner '
              'entry, make a draft from it, or ignore it.',
              params={'action': P('string', 'What to do', enum=RESOLVE),
                      'entry_id': P('integer', 'The expense or owner entry id (link_… only)', nullable=True)},
              title='Decided a statement line', example={'line_id': 1, 'action': 'draft', 'entry_id': None})
@books_required
@require_POST
def line_resolve(request, line_id):
    line = StatementLine.objects.for_user(request.user).filter(pk=line_id).first()
    if line is None:
        raise Http404
    action = request.POST.get('action')
    before = {'status': line.status}
    try:
        if action in ('link_expense', 'link_owner_entry'):
            target = books_statements.link(line, action[5:], request.POST.get('entry_id'), request.user)
            text = f'Matched the line to {target}.'
        elif action == 'draft':
            books_statements.make_draft(line, request.user)
            text = 'Made a draft from the line: categorise it under Expenses or Owner.'
        elif action == 'ignore':
            line.status = StatementLine.IGNORED
            line.save(update_fields=['status'])
            text = 'Ignored the line.'
        else:
            raise books_statements.StatementError(f'Choose one of {", ".join(RESOLVE)}.')
    except books_statements.StatementError as exc:  # Not logged: a choice the person made; the message tells them why
        messages.error(request, str(exc))
        return _back('statements')
    history.log(request.user, line, before, {'status': line.status})
    messages.success(request, text)
    return _back('statements')


# ---------------------------------------------------------------------------------------------------------------------
# Stripe and the exports
# ---------------------------------------------------------------------------------------------------------------------

@agent_action('sync_stripe_books', "Read Stripe's balance transactions into the books now (charges, refunds, fees, "
              'disputes, payouts).',
              help='Read-only on Stripe; each transaction is stored once, so running it again changes nothing that '
                   'is already there. It also runs every 6 hours.',
              params={'from_start': P('boolean', 'read every transaction again, not only the last few days '
                                                 '(after a permission was added to the key)')},
              idempotent=True, title='Synced Stripe into the books', example={'from_start': False})
@books_required
@require_POST
def stripe_sync(request):
    from_start = request.POST.get('from_start', '').lower() in ('1', 'true', 'on', 'yes')
    run = books_stripe.sync(via='button', user=request.user, from_start=from_start)
    history.log(request.user, run, flag=history.ADDITION)
    (messages.success if run.status == StripeSync.OK else messages.error)(request, run.message)
    return _back('stripe')


def _csv(text, name):
    response = HttpResponse(text, content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{name}"'
    return response


@agent_action('books_transactions_export', 'Every transaction of a date range with its Schedule C line, as rows '
              '(the CSV export).', kind='read', data='csv', help='Query: ' + PERIOD_HELP)
@books_required
def transactions_csv(request):
    start, end, _, _ = books.period(request.GET)
    return _csv(books.transactions_csv(start, end, request.user), f'attnd-books-{start}-to-{end}.csv')


@agent_action('books_summary_export', 'The Schedule C summary of a date range by line, as rows (the CSV export).',
              kind='read', data='csv', help='Query: ' + PERIOD_HELP)
@books_required
def summary_csv(request):
    start, end, label, _ = books.period(request.GET)
    return _csv(books.summary_csv(books.report(start, end, request.user, label)),
                f'attnd-schedule-c-{start}-to-{end}.csv')

