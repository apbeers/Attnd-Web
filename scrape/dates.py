"""
Dates written in an event's text, moved with the event (event-creator round 2, Dec 4, 2026).

A prospect's test event made from last year's website is moved onto the next edition's days (prospects.testing
.align_dates), but its name, description, opening-hours FAQ and place details still said "Friday, September 11,
2026". `rewrite_dates` moves every date the text gives inside the old edition's window by the same whole-week shift
as the schedule (so a weekday stays right), keeps the way it was written (weekday or not, full or short month, year or
not, ranges), and `rewrite_year` turns the old edition's year into the new one. Pure: no database.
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
    return DATE.sub(move, text)


def rewrite_year(text, old_year, new_year):
    """The old edition's year as the new one ("Denton Arts & Jazz Festival 2026" → 2027), not inside a longer number."""
    if not isinstance(text, str) or not text or not old_year or old_year == new_year:
        return text
    return re.sub(rf'(?<![\d/.-]){old_year}(?![\d/-])', str(new_year), text)


def rewrite(value, first, last, shift, old_year=None, new_year=None):
    """rewrite_dates (and rewrite_year when given) on a string, or on every string of a list / dict."""
    if isinstance(value, str):
        out = rewrite_dates(value, first, last, shift)
        return rewrite_year(out, old_year, new_year) if old_year and new_year else out
    if isinstance(value, list):
        return [rewrite(v, first, last, shift, old_year, new_year) for v in value]
    if isinstance(value, dict):
        return {k: rewrite(v, first, last, shift, old_year, new_year) for k, v in value.items()}
    return value
