"""
Dates written in an event's text, moved with the event (event-creator round 2, Dec 4, 2026).

A prospect's test event made from last year's website is moved onto the next edition's days (prospects.testing
.align_dates), but its name, description, opening-hours FAQ and place details still said "Friday, September 11,
2026". `rewrite_dates` moves every date the text gives inside the old edition's window by the same whole-week shift
as the schedule (so a weekday stays right), keeps the way it was written (weekday or not, full or short month, year or
not, ranges, "10/24"), and `rewrite_year` turns the old edition's year into the new one.

Round 3 (Dec 4, 2026): only the event's own dates move. A sentence about the source edition in the past tense ("The
41st festival ran Saturday, July 11, 2026", "the offer ended October 15, 2026") keeps its date, and a bare year is
rewritten only in the event's name and where the text names the event with it ("2026 gala honorees" and "New for
2026" stay). Pure: no database.
"""

import re
from datetime import date, timedelta

MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
          'november', 'december']
SHORT = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10,
         'nov': 11, 'dec': 12}
WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
_MONTH = r'(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|' \
         r'jun|jul|aug|sept|sep|oct|nov|dec)'
_WEEKDAY = r'(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues|tue|wed|thurs|thur|thu|fri|sat|sun)'
_DAY = r'(\d{1,2})(?:st|nd|rd|th)?'
DATE = re.compile(
    rf'\b(?:(?P<wd>{_WEEKDAY})\.?,?\s+)?(?P<mon>{_MONTH})\.?\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\b'
    rf'(?:\s*(?P<sep>-|–|—|to|through|thru)\s*(?:(?P<wd2>{_WEEKDAY})\.?,?\s+)?(?:(?P<mon2>{_MONTH})\.?\s+)?'
    rf'(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b)?(?:,?\s+(?P<year>20\d\d)\b)?', re.I)
NUMERIC = re.compile(
    rf'(?<![\w/.-])(?:(?P<wd>{_WEEKDAY})\.?,?\s+)?(?P<m>1[0-2]|0?[1-9])/(?P<d>3[01]|[12]\d|0?[1-9])'
    rf'(?:/(?P<y>(?:20)?\d\d))?(?![\w/-])', re.I)
PAST = re.compile(r"\b(?:ran|was|were|ended|took place|held|closed|sold out|drew|attracted|welcomed|hosted|raised|"
                  r"featured|celebrated|honou?red|had|last year|previous|expired)\b", re.I)
SENTENCE = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"“(])')
WINDOW = 45  # days around the old edition that count as its dates


def _month(name):
    name = name.lower().rstrip('.')
    return MONTHS.index(name) + 1 if name in MONTHS else SHORT.get(name)


def _same_case(word, like):
    return word.upper() if like.isupper() else word.capitalize() if like[:1].isupper() else word.lower()


def _month_name(n, like):
    full = MONTHS[n - 1]
    if like.lower().rstrip('.') in MONTHS:
        return _same_case(full, like)
    return _same_case('sept' if n == 9 and like.lower().startswith('sept') else full[:3], like)


def _weekday_name(d, like):
    full = WEEKDAYS[d.weekday()]
    short = like.lower() not in WEEKDAYS
    return _same_case(full[:len(like)] if short and len(like) <= 5 else full[:3] if short else full, like)


def rewrite_dates(text, first, last, shift):
    """`text` with every date inside [first - WINDOW, last + WINDOW] (the old edition) moved `shift` days. A date
    without a year is read in the old edition's year."""
    if not isinstance(text, str) or not text or not shift:
        return text
    lo, hi = first - timedelta(days=WINDOW), last + timedelta(days=WINDOW)

    def move(m):
        mon = _month(m.group('mon'))
        year = int(m.group('year')) if m.group('year') else first.year
        try:
            d1 = date(year, mon, int(m.group('d1')))
            d2 = None
            if m.group('d2'):
                mon2 = _month(m.group('mon2')) if m.group('mon2') else mon
                d2 = date(year + (1 if mon2 < mon else 0), mon2, int(m.group('d2')))
        except ValueError:  # Not logged: "May 45" isn't a date; the text stays as it is
            return m.group(0)
        if not lo <= d1 <= hi:
            return m.group(0)
        n1 = d1 + timedelta(days=shift)
        out = (f"{_weekday_name(n1, m.group('wd'))}, " if m.group('wd') else '') + \
            f"{_month_name(n1.month, m.group('mon'))} {n1.day}"
        if d2 is not None:
            n2 = d2 + timedelta(days=shift)
            sep = m.group('sep')
            spaced = ' ' if f' {sep} ' in m.group(0) or sep.isalpha() else ''
            second = (f"{_weekday_name(n2, m.group('wd2'))}, " if m.group('wd2') else '') + \
                (f"{_month_name(n2.month, m.group('mon2') or m.group('mon'))} " if m.group('mon2') or
                 n2.month != n1.month else '') + str(n2.day)
            out += f'{spaced}{sep}{spaced}{second}'
        if m.group('year'):
            n_last = n2 if d2 is not None else n1
            out += (',' if re.search(r',\s+20\d\d$', m.group(0)) else '') + f' {n_last.year}'
        return out
    out = DATE.sub(move, text)

    def move_numeric(m):
        year = m.group('y')
        full = int(year) + (2000 if len(year) == 2 else 0) if year else first.year
        try:
            d = date(full, int(m.group('m')), int(m.group('d')))
        except ValueError:  # Not logged: "2/30" isn't a date; the text stays as it is
            return m.group(0)
        if not lo <= d <= hi:
            return m.group(0)
        n = d + timedelta(days=shift)
        wd = m.group('wd')
        lead = m.group(0)[:m.start('m') - m.start(0)]
        if wd:
            lead = lead.replace(wd, _weekday_name(n, wd), 1)
        month = f'{n.month:02d}' if len(m.group('m')) == 2 and n.month < 10 else str(n.month)
        day = f'{n.day:02d}' if len(m.group('d')) == 2 and n.day < 10 else str(n.day)
        tail = f'/{n.year % 100:02d}' if year and len(year) == 2 else f'/{n.year}' if year else ''
        return f'{lead}{month}/{day}{tail}'
    return NUMERIC.sub(move_numeric, out)


def _present(text, fn):
    """`fn` on each sentence of `text` that isn't about the source edition in the past tense."""
    parts = SENTENCE.split(text)
    if len(parts) == 1:
        return text if PAST.search(text) else fn(text)
    seps = SENTENCE.findall(text)
    out = [p if PAST.search(p) else fn(p) for p in parts]
    return ''.join(o + (seps[i] if i < len(seps) else '') for i, o in enumerate(out))


def rewrite_year(text, old_year, new_year):
    """The old edition's year as the new one ("Denton Arts & Jazz Festival 2026" → 2027), not inside a longer number."""
    if not isinstance(text, str) or not text or not old_year or old_year == new_year:
        return text
    return re.sub(rf'(?<![\d/.-]){old_year}(?![\d/-])', str(new_year), text)


def rewrite(value, first, last, shift, old_year=None, new_year=None, name=''):
    """rewrite_dates on a string (or every string of a list / dict), outside past-tense sentences. The year: in the
    event's name when `name` is True, else only right after the event's `name` ("Mayfest 2026")."""
    if isinstance(value, str):
        if name is True:
            out = rewrite_dates(value, first, last, shift)
            return rewrite_year(out, old_year, new_year) if old_year and new_year else out
        out = _present(value, lambda t: rewrite_dates(t, first, last, shift))
        if old_year and new_year and name and old_year != new_year:
            base = re.sub(rf'\s*\b{old_year}\b\s*', ' ', name).strip()
            if len(base) >= 4:
                out = re.sub(rf'({re.escape(base)}\s+){old_year}(?![\d/-])', rf'\g<1>{new_year}', out, flags=re.I)
        return out
    if isinstance(value, list):
        return [rewrite(v, first, last, shift, old_year, new_year, name) for v in value]
    if isinstance(value, dict):
        return {k: rewrite(v, first, last, shift, old_year, new_year, name) for k, v in value.items()}
    return value
