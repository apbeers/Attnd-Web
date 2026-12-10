"""Bookkeeping for Schedule C (Platform → Books; docs/web/bookkeeping.md): the Schedule C lines, what each row counts
for, and the report for any date range (a page, two CSVs, the `books_report` read).

A bookkeeping aid, not tax advice. Attnd, LLC is a single-member LLC, so its profit goes on the owner's Schedule C:

* **Income** comes from Stripe (books_stripe.py): line 1 gross receipts = charges less the sales tax Managed Payments
  collected (tax is not income: it is shown apart, as a pass-through); line 2 returns and allowances = refunds and
  disputes lost (less the tax that went back with them); Stripe's own fees are line 10.
* **Expenses** are entered by hand or drafted from a bank statement (books_statements.py), each on its line; meals
  count 50%; home office (line 30) and vehicle (line 9) are manual entries; Part V other expenses carry a
  description. Drafts (no category yet) are left out until the owner categorises them.
* **Owner entries** (draws and contributions) and **payouts** (Stripe → the bank) are never on the totals. An
  expense paid from the owner's personal card is also an owner contribution.
"""

import csv
import io
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

ZERO = Decimal('0.00')
CENT = Decimal('0.01')
# The business's books are kept in Texas time (Attnd, LLC is a Texas LLC): a Stripe charge at 11 pm on Dec 31 in
# Austin belongs to that year.
BOOKS_TZ = ZoneInfo('America/Chicago')
DISCLAIMER = ('A bookkeeping aid, not tax advice: check the numbers and the categories with your tax preparer before '
              'you file.')

# (key, Schedule C line, label, help). Part II lines 8–27, then line 30. Order = the form's.
CATEGORIES = [
    ('advertising', '8', 'Advertising', 'Ads, sponsorships, promotional material.'),
    ('car_truck', '9', 'Car and truck expenses', 'Enter by hand: the standard mileage rate × business miles, or the '
                                                 'actual costs (Part IV of Schedule C asks for the miles).'),
    ('commissions_fees', '10', 'Commissions and fees', 'Payment processing and marketplace fees; Stripe fees are '
                                                       'added from the Stripe sync.'),
    ('contract_labor', '11', 'Contract labor', 'Contractors (1099-NEC when $600 or more in a year).'),
    ('depletion', '12', 'Depletion', ''),
    ('depreciation', '13', 'Depreciation and section 179', 'Equipment you deduct over time or at once (Form 4562).'),
    ('employee_benefits', '14', 'Employee benefit programs', ''),
    ('insurance', '15', 'Insurance (other than health)', 'Business liability, E&O, cyber.'),
    ('interest_mortgage', '16a', 'Interest: mortgage', 'Paid to banks on business property.'),
    ('interest_other', '16b', 'Interest: other', 'Business loans and cards.'),
    ('legal_professional', '17', 'Legal and professional services', 'Lawyers, accountants, the LLC filing agent.'),
    ('office', '18', 'Office expense', 'Postage, small office costs.'),
    ('pension', '19', 'Pension and profit-sharing plans', ''),
    ('rent_vehicles', '20a', 'Rent or lease: vehicles, machinery, equipment', ''),
    ('rent_property', '20b', 'Rent or lease: other business property', 'Coworking, a rented office.'),
    ('repairs', '21', 'Repairs and maintenance', ''),
    ('supplies', '22', 'Supplies', 'Things used up in the business (not equipment).'),
    ('taxes_licenses', '23', 'Taxes and licenses', 'The Texas LLC fees, business licenses (not income tax).'),
    ('travel', '24a', 'Travel', 'Flights, hotels and transport for business trips.'),
    ('meals', '24b', 'Deductible meals (50%)', 'Business meals: half counts.'),
    ('utilities', '25', 'Utilities', 'Phone and internet used for the business.'),
    ('wages', '26', 'Wages', 'Employees (not the owner: owner pay is a draw).'),
    ('energy_efficient', '27a', 'Energy efficient commercial buildings deduction', 'Form 7205.'),
    ('other', '27b', 'Other expenses (Part V)', 'Software and services (hosting, the Apple and Google developer '
                                                'programs, AI APIs, domains), each with a description.'),
    ('home_office', '30', 'Business use of your home', 'Enter by hand once a year: the simplified method ($5 × '
                                                       'square feet, up to 300) or Form 8829.'),
]
LABELS = {key: label for key, _, label, _ in CATEGORIES}
LINES = {key: line for key, line, _, _ in CATEGORIES}
HELP = {key: text for key, _, _, text in CATEGORIES}
CHOICES = [(key, f'Line {line}: {label}') for key, line, label, _ in CATEGORIES]
MEALS_SHARE = Decimal('0.5')
PART_II = [key for key, *_ in CATEGORIES if key != 'home_office']  # lines 8–27 (total on line 28)
# Self-employment tax: 15.3% on 92.35% of net earnings (the Social Security part stops at the wage base).
SE_RATE, SE_SHARE = Decimal('0.153'), Decimal('0.9235')
QUARTER_DUE = ['Apr 15', 'Jun 15', 'Sep 15', 'Jan 15']


def money(value):
    return (Decimal(value or 0)).quantize(CENT)


def deductible(category, amount):
    """What an expense of `amount` counts for on its line (meals: half)."""
    amount = money(amount)
    return money(amount * MEALS_SHARE) if category == 'meals' else amount


# ---------------------------------------------------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------------------------------------------------

PERIODS = [('ytd', 'Year to date'), ('month', 'A month'), ('quarter', 'A quarter'), ('year', 'A full year'),
           ('custom', 'Custom dates')]


def today():
    from django.utils import timezone
    return timezone.now().astimezone(BOOKS_TZ).date()


def _int(value, default):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):  # Not logged: a missing or mistyped number falls back to the default
        return default


def _date(value):
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):  # Not logged: an empty or mistyped date falls back to the period's default
        return None


def period(params, now=None):
    """(start, end, label, params) for ?period=ytd|month|quarter|year|custom with year / quarter / month (YYYY-MM)
    / start / end (YYYY-MM-DD). Both ends inclusive; the default is the year to date."""
    now = now or today()
    kind = params.get('period') or 'ytd'
    year = _int(params.get('year'), now.year)
    if not 2000 <= year <= 2100:
        year = now.year
    if kind == 'month':
        month = str(params.get('month') or f'{now:%Y-%m}')
        start = _date(month + '-01') or now.replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return start, end, f'{start:%B %Y}', {'period': kind, 'month': f'{start:%Y-%m}'}
    if kind == 'quarter':
        q = min(4, max(1, _int(params.get('quarter'), (now.month - 1) // 3 + 1)))
        start = date(year, 3 * q - 2, 1)
        end = (date(year, 3 * q, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return start, end, f'Q{q} {year}', {'period': kind, 'year': year, 'quarter': q}
    if kind == 'year':
        return date(year, 1, 1), date(year, 12, 31), str(year), {'period': kind, 'year': year}
    if kind == 'custom':
        start = _date(params.get('start')) or date(now.year, 1, 1)
        end = _date(params.get('end')) or now
        if end < start:
            start, end = end, start
        return start, end, f'{start:%b %-d, %Y} – {end:%b %-d, %Y}', {'period': kind, 'start': start.isoformat(),
                                                                       'end': end.isoformat()}
    start = date(now.year, 1, 1)
    return start, now, f'{now.year} to date ({now:%b %-d})', {'period': 'ytd'}


def bounds(start, end):
    """The UTC instants of a date range in the books' time zone (start inclusive, end exclusive)."""
    return (datetime.combine(start, time.min, BOOKS_TZ), datetime.combine(end + timedelta(days=1), time.min, BOOKS_TZ))


def local_date(moment):
    return moment.astimezone(BOOKS_TZ).date()


# ---------------------------------------------------------------------------------------------------------------------
# What each row counts for
# ---------------------------------------------------------------------------------------------------------------------

def stripe_parts(tx):
    """What one Stripe transaction adds: {'receipts', 'returns', 'fees', 'tax', 'payout'} (Decimals; missing = 0).
    Charges and refunds count without their sales tax; Stripe's fees (`fee_usd`, already without the withheld tax)
    are line 10."""
    from platform_admin.models import StripeTransaction as T
    out = {}
    amount, fee, tax = money(tx.amount_usd), money(tx.fee_usd), money(tx.tax_usd)
    if tx.kind == T.PAYOUT:
        out['payout'] = -amount  # money to the bank: positive
        return out
    if tx.kind == T.OTHER:
        return out
    if tx.kind == T.CHARGE:
        out['receipts'] = amount - tax
        out['tax'] = tax
    elif tx.kind in (T.REFUND, T.DISPUTE):
        out['returns'] = -(amount - tax)
        out['tax'] = tax
    elif tx.kind == T.FEE:
        out['fees'] = -amount
    if fee:
        out['fees'] = out.get('fees', ZERO) + fee
    return out


def _stripe_rows(start, end, user):
    from platform_admin.models import StripeTransaction
    lo, hi = bounds(start, end)
    return StripeTransaction.objects.for_user(user).filter(created__gte=lo, created__lt=hi).order_by('created', 'id')


def report(start, end, user, label=''):
    """The Schedule C picture of a date range (both ends inclusive), as Decimals: income lines 1–7, every expense
    line, totals 28–31, Part V, the owner's draws and contributions, the sales tax collected, Stripe's payouts and
    what still waits (drafts, statement lines, Stripe rows not counted)."""
    from platform_admin.models import Expense, OwnerEntry, StatementLine, StripeSync
    receipts = returns = tax = payouts = stripe_fees = ZERO
    other_stripe = 0
    for tx in _stripe_rows(start, end, user):
        parts = stripe_parts(tx)
        receipts += parts.get('receipts', ZERO)
        returns += parts.get('returns', ZERO)
        tax += parts.get('tax', ZERO)
        payouts += parts.get('payout', ZERO)
        stripe_fees += parts.get('fees', ZERO)
        other_stripe += tx.kind == 'other'
    lines = OrderedDict((key, ZERO) for key, *_ in CATEGORIES)
    lines['commissions_fees'] += stripe_fees
    paid = OrderedDict((key, ZERO) for key, *_ in CATEGORIES)
    part_v = OrderedDict()
    personal = ZERO
    expenses = Expense.objects.for_user(user).filter(date__gte=start, date__lte=end)
    drafts = 0
    for e in expenses:
        if not e.category:
            drafts += 1
            continue
        paid[e.category] = paid.get(e.category, ZERO) + money(e.amount_usd)
        lines[e.category] = lines.get(e.category, ZERO) + deductible(e.category, e.amount_usd)
        if e.category == 'other':
            name = (e.description or e.payee).strip()
            part_v[name] = part_v.get(name, ZERO) + money(e.amount_usd)
        if e.paid_from == Expense.PERSONAL:
            personal += money(e.amount_usd)
    owners = OwnerEntry.objects.for_user(user).filter(date__gte=start, date__lte=end)
    draws = sum((money(o.amount_usd) for o in owners if o.kind == OwnerEntry.DRAW and not o.draft), ZERO)
    contributed = sum((money(o.amount_usd) for o in owners if o.kind == OwnerEntry.CONTRIBUTION and not o.draft), ZERO)
    owner_drafts = sum(1 for o in owners if o.draft)
    line3 = receipts - returns
    cogs = other_income = ZERO
    gross_income = line3 - cogs + other_income
    total = sum((lines[k] for k in PART_II), ZERO)
    tentative = gross_income - total
    net = tentative - lines['home_office']
    open_lines = sum(1 for line in StatementLine.objects.for_user(user).filter(date__gte=start, date__lte=end)
                     if line.open)
    last_sync = StripeSync.objects.for_user(user).exclude(status=StripeSync.RUNNING).first()
    return {
        'start': start, 'end': end, 'label': label or f'{start} – {end}',
        'gross_receipts': receipts, 'returns': returns, 'line3': line3, 'cogs': cogs, 'gross_profit': line3 - cogs,
        'other_income': other_income, 'gross_income': gross_income,
        'lines': [{'key': key, 'line': line, 'label': name, 'amount': lines[key], 'paid': paid[key],
                   'note': _line_note(key, stripe_fees, paid[key])} for key, line, name, _ in CATEGORIES],
        'total_expenses': total, 'tentative_profit': tentative, 'home_office': lines['home_office'], 'net_profit': net,
        'part_v': [{'description': k, 'amount': v} for k, v in sorted(part_v.items(), key=lambda kv: -kv[1])],
        'owner': {'draws': draws, 'contributions': contributed + personal, 'contribution_entries': contributed,
                  'paid_personally': personal},
        'sales_tax': tax, 'stripe': {'payouts': payouts, 'fees': stripe_fees, 'not_counted': other_stripe,
                                     'last_sync': last_sync},
        'waiting': {'draft_expenses': drafts, 'draft_owner_entries': owner_drafts, 'statement_lines': open_lines},
        'estimate': estimate(net, start, end),
    }


def _line_note(key, stripe_fees, paid):
    if key == 'commissions_fees' and stripe_fees:
        return f'includes ${stripe_fees:,.2f} of Stripe fees'
    if key == 'meals' and paid:
        return f'50% of ${paid:,.2f} paid'
    return ''


def estimate(net, start, end):
    """A rough self-employment tax figure for the range (an estimate, not advice)."""
    se = money(max(net, ZERO) * SE_SHARE * SE_RATE)
    return {'self_employment_tax': se, 'quarterly': money(se / 4) if (end - start).days > 300 else None,
            'due': QUARTER_DUE,
            'note': 'Rough estimate, not tax advice: self-employment tax only (15.3% of 92.35% of net profit, before '
                    'the Social Security wage base). Income tax depends on your whole return; ask your tax preparer '
                    'what to pay each quarter.'}


# ---------------------------------------------------------------------------------------------------------------------
# The rows behind the report (the transactions CSV) and the data answer
# ---------------------------------------------------------------------------------------------------------------------

def transactions(start, end, user):
    """Every row in the range with the Schedule C line it counts on: Stripe transactions, expenses, owner entries.
    `counted` is what goes into the totals (meals at half, tax and payouts nothing)."""
    from platform_admin.models import Expense, OwnerEntry
    rows = []
    for tx in _stripe_rows(start, end, user):
        parts = stripe_parts(tx)
        base = {'date': local_date(tx.created), 'source': 'stripe', 'id': tx.stripe_id, 'kind': tx.kind,
                'description': tx.description, 'amount': money(tx.amount_usd), 'tax': money(tx.tax_usd),
                'paid_from': '', 'note': tx.type}
        if 'receipts' in parts:
            rows.append({**base, 'line': '1', 'category': 'Gross receipts', 'counted': parts['receipts']})
        if 'returns' in parts:
            rows.append({**base, 'line': '2', 'category': 'Returns and allowances', 'counted': parts['returns']})
        if parts.get('fees'):
            rows.append({**base, 'line': '10', 'category': 'Commissions and fees (Stripe)', 'counted': parts['fees']})
        if parts.get('tax'):
            rows.append({**base, 'line': '', 'category': 'Sales tax collected (not income)', 'counted': ZERO})
        if 'payout' in parts:
            rows.append({**base, 'line': '', 'category': 'Payout to the bank (not income)', 'counted': ZERO})
        if not parts:
            rows.append({**base, 'line': '', 'category': 'Not counted (check it)', 'counted': ZERO})
    for e in Expense.objects.for_user(user).filter(date__gte=start, date__lte=end).order_by('date', 'id'):
        rows.append({'date': e.date, 'source': 'expense', 'id': str(e.pk), 'kind': e.category or 'draft',
                     'description': f'{e.payee}' + (f' · {e.description}' if e.description else ''),
                     'amount': money(e.amount_usd), 'tax': ZERO, 'paid_from': e.get_paid_from_display(),
                     'note': e.note, 'line': LINES.get(e.category, ''),
                     'category': LABELS.get(e.category, 'Draft: not categorised yet'),
                     'counted': deductible(e.category, e.amount_usd) if e.category else ZERO})
    for o in OwnerEntry.objects.for_user(user).filter(date__gte=start, date__lte=end).order_by('date', 'id'):
        rows.append({'date': o.date, 'source': 'owner', 'id': str(o.pk), 'kind': o.kind,
                     'description': o.get_kind_display() + (' (draft)' if o.draft else ''), 'amount': money(o.amount_usd),
                     'tax': ZERO, 'paid_from': '', 'note': o.note, 'line': '',
                     'category': 'Owner draw (not on Schedule C)' if o.kind == 'draw'
                     else 'Owner contribution (not on Schedule C)', 'counted': ZERO})
    rows.sort(key=lambda r: (r['date'], r['source'], r['id']))
    return rows


def as_data(rep):
    """The report as JSON-safe data (amounts as strings with cents) for Ask Attnd, MCP and the summary CSV."""
    def m(v):
        return f'{v:.2f}' if isinstance(v, Decimal) else v
    sync = rep['stripe']['last_sync']
    return {
        'period': {'label': rep['label'], 'start': rep['start'].isoformat(), 'end': rep['end'].isoformat()},
        'income': {'line_1_gross_receipts': m(rep['gross_receipts']), 'line_2_returns_and_allowances': m(rep['returns']),
                   'line_3': m(rep['line3']), 'line_4_cost_of_goods_sold': m(rep['cogs']),
                   'line_5_gross_profit': m(rep['gross_profit']), 'line_6_other_income': m(rep['other_income']),
                   'line_7_gross_income': m(rep['gross_income'])},
        'expenses': [{'line': r['line'], 'category': r['key'], 'label': r['label'], 'amount': m(r['amount']),
                      **({'note': r['note']} if r['note'] else {})} for r in rep['lines'] if r['amount']],
        'part_v_other_expenses': [{'description': p['description'], 'amount': m(p['amount'])} for p in rep['part_v']],
        'line_28_total_expenses': m(rep['total_expenses']), 'line_29_tentative_profit': m(rep['tentative_profit']),
        'line_30_home_office': m(rep['home_office']), 'line_31_net_profit': m(rep['net_profit']),
        'owner': {k: m(v) for k, v in rep['owner'].items()},
        'sales_tax_collected': m(rep['sales_tax']),
        'stripe': {'payouts_to_bank': m(rep['stripe']['payouts']), 'fees': m(rep['stripe']['fees']),
                   'rows_not_counted': rep['stripe']['not_counted'],
                   'last_sync': sync.finished_at.isoformat(timespec='minutes') if sync and sync.finished_at else None,
                   'last_sync_status': sync.status if sync else None},
        'waiting': rep['waiting'],
        'estimate': {'self_employment_tax': m(rep['estimate']['self_employment_tax']),
                     'quarterly': m(rep['estimate']['quarterly']), 'note': rep['estimate']['note']},
        'disclaimer': DISCLAIMER,
    }


# ---------------------------------------------------------------------------------------------------------------------
# CSV exports
# ---------------------------------------------------------------------------------------------------------------------

def _writer():
    buffer = io.StringIO()
    return buffer, csv.writer(buffer)


def transactions_csv(start, end, user):
    from attnd.csv_export import csv_safe
    buffer, w = _writer()
    w.writerow(['date', 'source', 'id', 'kind', 'description', 'schedule_c_line', 'category', 'amount_usd',
                'sales_tax_usd', 'counted_usd', 'paid_from', 'note'])
    for r in transactions(start, end, user):
        w.writerow([r['date'].isoformat(), r['source'], csv_safe(r['id']), r['kind'], csv_safe(r['description']),
                    r['line'], csv_safe(r['category']), f"{r['amount']:.2f}", f"{r['tax']:.2f}", f"{r['counted']:.2f}",
                    csv_safe(r['paid_from']), csv_safe(r['note'])])
    return buffer.getvalue()


def summary_rows(rep):
    """(line, label, amount) rows: the Schedule C summary, then what is kept apart."""
    rows = [('1', 'Gross receipts (charges less sales tax)', rep['gross_receipts']),
            ('2', 'Returns and allowances (refunds, disputes)', rep['returns']),
            ('3', 'Subtract line 2 from line 1', rep['line3']), ('4', 'Cost of goods sold', rep['cogs']),
            ('5', 'Gross profit', rep['gross_profit']), ('6', 'Other income', rep['other_income']),
            ('7', 'Gross income', rep['gross_income'])]
    rows += [(r['line'], r['label'], r['amount']) for r in rep['lines'] if r['key'] != 'home_office']
    rows += [('28', 'Total expenses', rep['total_expenses']), ('29', 'Tentative profit', rep['tentative_profit']),
             ('30', 'Business use of your home', rep['home_office']), ('31', 'Net profit', rep['net_profit'])]
    rows += [('Part V', p['description'], p['amount']) for p in rep['part_v']]
    rows += [('', 'Owner draws (not on Schedule C)', rep['owner']['draws']),
             ('', 'Owner contributions (not on Schedule C; includes expenses paid personally)',
              rep['owner']['contributions']),
             ('', 'Sales tax collected by Stripe Managed Payments (not income)', rep['sales_tax']),
             ('', 'Stripe payouts to the bank (not income)', rep['stripe']['payouts']),
             ('', 'Rough self-employment tax (estimate, not advice)', rep['estimate']['self_employment_tax'])]
    return rows


def summary_csv(rep):
    from attnd.csv_export import csv_safe
    buffer, w = _writer()
    w.writerow(['period', rep['label'], rep['start'].isoformat(), rep['end'].isoformat()])
    w.writerow(['schedule_c_line', 'label', 'amount_usd'])
    for line, label, amount in summary_rows(rep):
        w.writerow([line, csv_safe(label), f'{amount:.2f}'])
    w.writerow([])
    w.writerow(['', csv_safe(DISCLAIMER), ''])
    return buffer.getvalue()


# ---------------------------------------------------------------------------------------------------------------------
# The scheduler step
# ---------------------------------------------------------------------------------------------------------------------

RECEIPT_KEEP_DAYS = 2  # a receipt no expense uses any more (removed, or its expense deleted) outlives Undo's 24 hours


def purge_receipts(now=None):
    from django.utils import timezone

    from platform_admin.models import Expense, Receipt
    cutoff = (now or timezone.now()) - timedelta(days=RECEIPT_KEEP_DAYS)
    used = Expense.objects.exclude(receipt=None).values('receipt_id')
    return Receipt.objects.filter(created_at__lt=cutoff).exclude(pk__in=used).delete()[0]


def scheduled():
    """`run_scheduled_tasks` → `books`: the Stripe sync every 6 hours (books_stripe.scheduled) and receipts no expense
    uses any more."""
    from platform_admin import books_stripe
    purged = purge_receipts()
    synced = books_stripe.scheduled()
    return ', '.join(p for p in (synced, f'{purged} unused receipts purged' if purged else '') if p)
