"""Bank statement CSVs for the books (docs/web/bookkeeping.md): map the columns once per bank, import each line once,
and decide what it is.

For every line not imported before (`StatementLine.fingerprint`: the bank, date, amount, description and how many
times that same line appeared earlier in the file):

1. **Money in that is a Stripe payout** (a payout of the same amount within PAYOUT_DAYS of the line, or a line that
   names Stripe) is marked a payout: never income again (the income is the Stripe charges).
2. **A possible match** (an expense or owner entry of the same amount within MATCH_DAYS days, not linked to another
   line) waits as a suggestion: the owner links it, makes a draft instead or ignores the line.
3. **Anything else** becomes a draft: money out a draft expense (no category yet), money in a draft owner
   contribution. Drafts stay off the report until the owner checks them.
"""

import csv
import hashlib
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

MATCH_DAYS = 3
PAYOUT_DAYS = 5  # a payout reaches the bank a day or more after Stripe makes it
MAX_LINES = 5000
MAX_BYTES = 5 * 1024 * 1024
DATE_FORMATS = ('%Y-%m-%d', '%m/%d/%Y', '%m/%d/%y', '%m-%d-%Y', '%Y/%m/%d', '%b %d, %Y', '%d %b %Y', '%B %d, %Y')
GUESS = {
    'date': ('posting date', 'posted date', 'transaction date', 'date'),
    'description': ('description', 'payee', 'memo', 'details', 'name', 'merchant'),
    'amount': ('amount',),
    'debit': ('debit', 'withdrawal', 'withdrawals', 'money out'),
    'credit': ('credit', 'deposit', 'deposits', 'money in'),
}


class StatementError(ValueError):
    pass


def read_csv(data):
    """(headers, rows as dicts) from the file's bytes."""
    if len(data) > MAX_BYTES:
        raise StatementError('The statement is larger than 5 MB: upload a month or a quarter at a time.')
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:  # Not logged: older bank exports are Latin-1
        text = data.decode('latin-1')
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
    except csv.Error:  # Not logged: the sniffer gives up on small files; commas then
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        raise StatementError('The file has no lines.')
    headers = [h.strip() for h in rows[0]]
    out = [{headers[i]: (r[i].strip() if i < len(r) else '') for i in range(len(headers))} for r in rows[1:]]
    if len(out) > MAX_LINES:
        raise StatementError(f'The statement has more than {MAX_LINES} lines: upload a shorter range.')
    return headers, out


def guess(headers):
    """A mapping from the column names (exact names, case-insensitive) when the bank has none saved."""
    lower = {h.lower(): h for h in headers}
    found = {}
    for key, names in GUESS.items():
        for name in names:
            hit = lower.get(name) or next((h for low, h in lower.items() if name in low), None)
            if hit and hit not in found.values():
                found[key] = hit
                break
    return found


def parse_amount(text):
    """'$1,234.50', '(12.00)', '-12', '12.00 CR', '12.00 DR' → Decimal; '' → None."""
    s = str(text or '').strip()
    if not s:
        return None
    negative = s.startswith('(') and s.endswith(')') or s.upper().endswith('DR') or s.startswith('-')
    if s.upper().endswith('CR'):
        negative = False
    digits = re.sub(r'[^0-9.]', '', s)
    if not digits:
        return None
    try:
        value = Decimal(digits).quantize(Decimal('0.01'))
    except InvalidOperation as exc:
        raise StatementError(f'“{s}” isn’t an amount.') from exc
    return -value if negative else value


def parse_date(text):
    """'2026-12-01', '12/01/2026', '12/1/26', 'Dec 1, 2026', '12/01/2026 00:00'… → date (US month-first)."""
    s = str(text or '').strip()
    for candidate in dict.fromkeys((s, s.split(' ')[0], s.split('T')[0])):
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:  # Not logged: the next format is tried
                continue
    raise StatementError(f'“{s}” isn’t a date this import reads (use YYYY-MM-DD or MM/DD/YYYY).')


def lines_of(headers, rows, mapping):
    """[(date, description, signed amount)] with the mapping (BankMapping fields as a dict)."""
    for key in ('date_column', 'description_column'):
        if mapping.get(key) not in headers:
            raise StatementError(f'The statement has no column “{mapping.get(key) or "?"}” '
                                 f'(its columns: {", ".join(headers)}).')
    single = mapping.get('amount_column')
    if single and single not in headers:
        raise StatementError(f'The statement has no column “{single}”.')
    if not single and not (mapping.get('debit_column') in headers or mapping.get('credit_column') in headers):
        raise StatementError('Name the amount column, or the debit and credit columns.')
    out = []
    for row in rows:
        if single:
            amount = parse_amount(row.get(single))
        else:
            out_ = parse_amount(row.get(mapping.get('debit_column') or '')) or Decimal('0')
            in_ = parse_amount(row.get(mapping.get('credit_column') or '')) or Decimal('0')
            amount = abs(in_) - abs(out_) if (out_ or in_) else None
        if amount is None or not str(row.get(mapping['date_column']) or '').strip():
            continue  # a balance or summary line
        if mapping.get('negate'):
            amount = -amount
        out.append((parse_date(row[mapping['date_column']]), (row.get(mapping['description_column']) or '')[:300],
                    amount))
    return out


def fingerprint(bank, day, description, amount, seen):
    norm = re.sub(r'\s+', ' ', description.strip().lower())
    key = f'{bank.strip().lower()}|{day.isoformat()}|{amount}|{norm}'
    seen[key] = seen.get(key, 0) + 1
    return hashlib.sha256(f'{key}|{seen[key]}'.encode()).hexdigest()


# ---------------------------------------------------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------------------------------------------------

def find_payout(day, amount, user):
    """The Stripe payout this deposit is (same amount, within PAYOUT_DAYS), not already linked to a line."""
    from platform_admin.books import bounds
    from platform_admin.models import StripeTransaction
    if amount <= 0:
        return None
    lo, hi = bounds(day - timedelta(days=PAYOUT_DAYS), day + timedelta(days=1))
    return (StripeTransaction.objects.for_user(user).filter(kind='payout', amount_usd=-amount, created__gte=lo,
                                                            created__lt=hi, lines__isnull=True)
            .order_by('-created').first())


def suggestions(line, user, limit=5):
    """Possible matches for a line: [{'kind': 'expense' | 'owner_entry', 'id', 'text'}]."""
    from platform_admin.models import Expense, OwnerEntry
    lo, hi = line.date - timedelta(days=MATCH_DAYS), line.date + timedelta(days=MATCH_DAYS)
    amount = abs(line.amount_usd)
    out = []
    if line.amount_usd < 0:
        for e in (Expense.objects.for_user(user).filter(amount_usd=amount, date__gte=lo, date__lte=hi,
                                                        lines__isnull=True).order_by('date')[:limit]):
            out.append({'kind': 'expense', 'id': e.pk, 'text': f'Expense: {e}'})
    kind = OwnerEntry.DRAW if line.amount_usd < 0 else OwnerEntry.CONTRIBUTION
    for o in (OwnerEntry.objects.for_user(user).filter(kind=kind, amount_usd=amount, date__gte=lo, date__lte=hi,
                                                       lines__isnull=True).order_by('date')[:limit]):
        out.append({'kind': 'owner_entry', 'id': o.pk, 'text': f'Owner entry: {o}'})
    return out[:limit]


def make_draft(line, user):
    """The draft a line becomes: money out a draft expense, money in a draft owner contribution."""
    from platform_admin.models import Expense, OwnerEntry, StatementLine
    note = f'From the {line.bank} statement'
    if line.amount_usd < 0:
        line.expense = Expense.objects.create(date=line.date, payee=(line.description or line.bank)[:200],
                                              amount_usd=abs(line.amount_usd), note=note, created_by=user)
    else:
        line.owner_entry = OwnerEntry.objects.create(date=line.date, kind=OwnerEntry.CONTRIBUTION, draft=True,
                                                     amount_usd=line.amount_usd,
                                                     note=f'{note}: {line.description}'[:300], created_by=user)
    line.status = StatementLine.DRAFT
    line.save()


def import_statement(statement, data, mapping, user):
    """Read the file, store the new lines and decide each one. Returns the counts (also on the statement)."""
    from platform_admin.models import StatementLine
    headers, rows = read_csv(data)
    parsed = lines_of(headers, rows, mapping)
    counts = {'lines': len(parsed), 'new': 0, 'duplicates': 0, 'payouts': 0, 'suggested': 0, 'drafts': 0}
    seen = {}
    for day, description, amount in parsed:
        fp = fingerprint(statement.bank, day, description, amount, seen)
        if StatementLine.objects.filter(fingerprint=fp).exists():
            counts['duplicates'] += 1
            continue
        line = StatementLine(statement=statement, bank=statement.bank, date=day, description=description,
                             amount_usd=amount, fingerprint=fp)
        counts['new'] += 1
        payout = find_payout(day, amount, user)
        if payout is not None or (amount > 0 and 'stripe' in description.lower()):
            line.status, line.payout = StatementLine.PAYOUT, payout
            line.save()
            counts['payouts'] += 1
        elif suggestions(line, user, limit=1):
            line.status = StatementLine.SUGGESTED
            line.save()
            counts['suggested'] += 1
        else:
            make_draft(line, user)
            counts['drafts'] += 1
    statement.counts = counts
    statement.save(update_fields=['counts'])
    return counts


def link(line, kind, target_id, user):
    """Link a line to an existing expense or owner entry (a match). Returns the linked row; raises StatementError."""
    from platform_admin.models import Expense, OwnerEntry, StatementLine
    model = Expense if kind == 'expense' else OwnerEntry if kind == 'owner_entry' else None
    if model is None:
        raise StatementError('Link an expense or an owner entry.')
    target = model.objects.for_user(user).filter(pk=target_id).first()
    if target is None:
        raise StatementError('That entry doesn’t exist (any more).')
    if target.amount_usd != abs(line.amount_usd):
        raise StatementError(f'The amounts differ (${target.amount_usd} and ${abs(line.amount_usd)}).')
    if StatementLine.objects.filter(**{kind: target}).exclude(pk=line.pk).exists():
        raise StatementError('That entry is already matched to another statement line.')
    line.expense = target if kind == 'expense' else None
    line.owner_entry = target if kind == 'owner_entry' else None
    line.payout, line.status = None, StatementLine.MATCHED
    line.save()
    return target
