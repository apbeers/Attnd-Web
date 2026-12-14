"""What belongs to one edition of an event, not to the event (event-creator round 6, Dec 13, 2026). Pure: no database.

Third Thursday (thirdthursdayftw.org, production prospect 34) is an art crawl on the third Thursday of every other
month. Its site showed the November 19, 2026 edition and "STAY TUNED FOR 2027 SCHEDULE!", and the import got three
things wrong that this module answers:

- **The recurrence** (`Rule`, `of`): a stated rhythm ("every other month", "the third Thursday", "every Friday") from
  the extraction's `edition.recurrence`, filled in from the event's own words (`from_text`: its name, description and
  Attnd's summary). `next_after` gives the next occurrence after the last known edition, so a recurring event whose
  next date isn't announced gets an estimated date instead of none (prospects.testing.align_job_dates).
- **How it is said** (`Rule.describe`): "it runs every other month, on the third Thursday", for the estimated-dates
  line; "usually mid-November" (scrape.dates.usually) only for an annual event. The November edition's month was
  taken for the usual month of an event that runs six times a year.
- **The edition's lineup** (`strip_lineup`, `lineup_line`): the artists, acts and exhibits a place had at the
  edition shown (the extraction's `edition_lineup`) are not what the place is. When the event is moved off that
  edition, they leave the place's snippet and description ("Our Taphouse … hosting artist Enchanted Cottage") and are
  kept in its context labelled with the edition's date ("Hosted at the November 19, 2026 edition: artist Enchanted
  Cottage.").
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
ORDINALS = {'first': 1, '1st': 1, 'second': 2, '2nd': 2, 'third': 3, '3rd': 3, 'fourth': 4, '4th': 4, 'last': -1}
ORDINAL_WORDS = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', -1: 'last'}
# frequency → (months, days) between two editions
STEPS = {'weekly': (0, 7), 'biweekly': (0, 14), 'monthly': (1, 0), 'every_other_month': (2, 0), 'quarterly': (3, 0),
         'annual': (12, 0)}
SAID = {'weekly': 'every week', 'biweekly': 'every other week', 'monthly': 'every month',
        'every_other_month': 'every other month', 'quarterly': 'every three months', 'annual': 'every year'}
FREQUENCIES = list(STEPS)

_WD = r'(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?'
ORDINAL_WEEKDAY = re.compile(rf'\b(first|1st|second|2nd|third|3rd|fourth|4th|last)\s+{_WD}\b', re.I)
EVERY_WEEKDAY = re.compile(rf'\b(?:every|each)\s+{_WD}\b', re.I)
# The first that matches wins: "every other month" before "month", "bi-weekly" before "weekly".
FREQUENCY_WORDS = [
    ('biweekly', re.compile(r'\b(every[- ]other[- ]week|bi-?weekly|every (two|2) weeks|fortnightly)\b', re.I)),
    ('every_other_month', re.compile(r'\b(every[- ]other[- ]month|bi-?monthly|every (two|2) months)\b', re.I)),
    ('quarterly', re.compile(r'\b(quarterly|every (three|3) months)\b', re.I)),
    ('monthly', re.compile(r'\b(monthly|every month|each month|once a month)\b', re.I)),
    ('weekly', re.compile(r'\b(weekly|every week|each week|once a week)\b', re.I)),
    ('annual', re.compile(r'\b(annual|annually|every year|each year|yearly|once a year)\b', re.I)),
]


@dataclass(frozen=True)
class Rule:
    """A recurrence: `frequency` (a STEPS key), `weekday` (0 = Monday) and `ordinal` (1-4, -1 = last) within the
    month for the month-based ones."""
    frequency: str = ''
    weekday: int | None = None
    ordinal: int | None = None

    def __bool__(self):
        return self.frequency in STEPS

    @property
    def annual(self):
        return self.frequency == 'annual'

    def complete(self, last=None):
        """Enough to place the next edition: a weekday, and for the month-based ones its place in the month; an
        every-other-month or longer rhythm also needs the last edition (which months it runs in)."""
        if not self or self.weekday is None:
            return False
        months, _ = STEPS[self.frequency]
        if months and self.ordinal is None:
            return False
        return last is not None or self.frequency in ('weekly', 'monthly')

    def describe(self, month=None):
        """'it runs every other month, on the third Thursday'; '' without a frequency."""
        if not self:
            return ''
        out = f'it runs {SAID[self.frequency]}'
        if self.weekday is None:
            return out
        day = WEEKDAYS[self.weekday].capitalize()
        if self.ordinal is None:
            return f'{out}, on {day}s'
        where = f' of {calendar.month_name[month]}' if self.annual and month else ''
        return f'{out}, on the {ORDINAL_WORDS[self.ordinal]} {day}{where}'


def _weekday(value):
    value = str(value or '').strip().lower().rstrip('s')
    return WEEKDAYS.index(value) if value in WEEKDAYS else None


def _ordinal(value):
    if isinstance(value, int) and value in ORDINAL_WORDS:
        return value
    return ORDINALS.get(str(value or '').strip().lower())


def from_edition(edition):
    """The extraction's `edition.recurrence` as a Rule (empty when it gives no frequency)."""
    rec = (edition or {}).get('recurrence') if isinstance(edition, dict) else None
    if not isinstance(rec, dict) or rec.get('frequency') not in STEPS:
        return Rule()
    return Rule(rec['frequency'], _weekday(rec.get('weekday')), _ordinal(rec.get('ordinal')))


def from_text(*texts):
    """A Rule from the event's own words: "every-other-month" in its description, "Third Thursday" in its name,
    "every Friday"."""
    text = ' '.join(t for t in texts if isinstance(t, str))
    frequency = next((f for f, pattern in FREQUENCY_WORDS if pattern.search(text)), '')
    weekday = ordinal = None
    found = ORDINAL_WEEKDAY.search(text)
    if found:
        ordinal, weekday = ORDINALS[found.group(1).lower()], _weekday(found.group(2))
    else:
        every = EVERY_WEEKDAY.search(text)
        if every:
            weekday = _weekday(next(g for g in every.groups() if g))
            frequency = frequency or 'weekly'
    if found and not frequency:
        frequency = 'monthly'  # "the third Thursday" with no other rhythm: of every month
    return Rule(frequency, weekday, ordinal)


def merge(first, second):
    """`first` (the extraction's), its gaps filled from `second` (the words'). A conflicting frequency keeps
    `first`'s."""
    if not first:
        return second
    if not second:
        return first
    return Rule(first.frequency, first.weekday if first.weekday is not None else second.weekday,
                first.ordinal if first.ordinal is not None else second.ordinal)


def of(data, *texts):
    """The event's recurrence: the extraction's `edition.recurrence`, completed from `texts` and the extraction's
    name, description and context."""
    data = data or {}
    ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    words = from_text(data.get('name'), data.get('description'), ctx.get('about'), *texts)
    return merge(from_edition(data.get('edition')), words)


def nth_weekday(year, month, weekday, ordinal):
    """The `ordinal`-th `weekday` of the month (-1 = the last)."""
    days = [d for d in range(1, calendar.monthrange(year, month)[1] + 1) if date(year, month, d).weekday() == weekday]
    return date(year, month, days[ordinal - 1 if ordinal > 0 else -1]) if len(days) >= abs(ordinal) else None


def _add_months(year, month, n):
    i = year * 12 + month - 1 + n
    return i // 12, i % 12 + 1


def next_after(rule, last, today):
    """The first edition on or after `today` that follows the rule from the last known one (`last`, a date; None:
    from today, for weekly and monthly rules only). None when the rule can't place one."""
    if not rule.complete(last):
        return None
    months, days = STEPS[rule.frequency]
    if not months:
        start = last or today
        if start.weekday() != rule.weekday:
            start += timedelta(days=(rule.weekday - start.weekday()) % 7)
            if last is not None:
                start -= timedelta(days=7)  # the edition in the week the last one gave
        step = timedelta(days=days)
        n = max(0, -(-(today - start).days // days))
        found = start + step * n
        return found if found >= today else found + step
    year, month = (last.year, last.month) if last else (today.year, today.month)
    for k in range(0 if last is None else 1, 61):
        y, m = _add_months(year, month, k * months)
        found = nth_weekday(y, m, rule.weekday, rule.ordinal)
        if found and found >= today:
            return found
    return None


# --- The edition's lineup -----------------------------------------------------------------------------------------

# A participle clause ("…, hosting artist X") goes; a sentence with a finite verb ("It hosted X") goes whole.
_VERBS = r'(?:hosting|featuring|showing|showcasing|presenting|with)'
_TRAIL = r'["”’\']?(?:\s+(?:exhibit|exhibition|show|installation|collection|exhibit\s+series))?'
_SENTENCE = re.compile(r'(?<=[.!?])\s+')


def _names(lineup, own=''):
    """The lineup's names that aren't part of the place's own name ("Robert Kelly" at "Robert Kelly, Artist")."""
    own = own.lower()
    out = []
    for entry in lineup or []:
        name = ' '.join(str((entry or {}).get('name') or '').split()).strip(' "“”\'')
        if len(name) >= 3 and name.lower() not in own:
            out.append(name)
    return out


def strip_lineup(text, lineup, own=''):
    """`text` without the edition's lineup: a clause naming one ("…, hosting artist Enchanted Cottage", "featuring
    the "No Signature Required" exhibit") goes, then a sentence still naming one. Names inside the place's own
    name (`own`) stay."""
    if not isinstance(text, str) or not text:
        return text
    names = _names(lineup, own)
    if not names:
        return text
    out = text
    for name in names:
        quoted = re.escape(name)
        clause = re.compile(rf'(?:\s*[,;]\s*|\s+){_VERBS}\b[^.;!?]*?["“]?{quoted}{_TRAIL}', re.I)
        out = clause.sub('', out)
    kept = [s for s in _SENTENCE.split(out) if not any(n.lower() in s.lower() for n in names)]
    out = ' '.join(kept).strip()
    out = re.sub(r'\s+([.,;])', r'\1', out)
    return re.sub(r'\s{2,}', ' ', out)


def lineup_line(lineup, when, own=''):
    """'Hosted at the November 19, 2026 edition: artist Enchanted Cottage.' ('' without a lineup). Past tense, so
    scrape.dates never moves or unannounces its date."""
    parts = []
    for entry in lineup or []:
        name = ' '.join(str((entry or {}).get('name') or '').split()).strip()
        if len(name) < 3:
            continue
        role = ' '.join(str((entry or {}).get('role') or '').split()).strip().lower()
        parts.append(f'{role} {name}' if role and role not in name.lower() else name)
    if not parts:
        return ''
    return f'Hosted at the {when} edition: {", ".join(dict.fromkeys(parts))}.'


def edition_when(first, last):
    """'November 19, 2026' for a one-day edition, else '2026'."""
    return f'{first:%B} {first.day}, {first.year}' if first == last else str(first.year)
