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


# --- Which venue an artist is at (Dec 15, 2026) -------------------------------------------------------------------
# Third Thursday (production event 238): the import's model wrote "Listed as the venue for artist Pam Powell at 120 S
# Main St." on The Bearded Lady, with Pam Powell in its lineup, when 120 S Main St is Amphibian Stage's address. A
# place's sentence naming a street address that isn't its own, or another place's name next to one of its lineup, is
# about another place: the import moves the artist to the place whose address (or name) it gives (`match_lineups`),
# and the refresh proposes removing such sentences from the event's places (`drop_foreign`, scrape.diff).

STREET_ADDRESS = re.compile(r"\b\d{1,6}[A-Za-z]?\s+(?:[NSEW]\.?\s+)?[A-Z0-9][\w.']*(?:\s+[A-Z0-9][\w.']*){0,4}\s+"
                            r"(?:St|Street|Ave|Avenue|Blvd|Boulevard|Rd|Road|Dr|Drive|Ln|Lane|Pkwy|Parkway|Hwy|Highway|"
                            r"Way|Pl|Place|Plaza|Ct|Court|Cir|Circle|Sq|Square|Trl|Trail|Fwy|Freeway)\b\.?")
_DIRECTIONS = {'n', 's', 'e', 'w', 'north', 'south', 'east', 'west', 'ne', 'nw', 'se', 'sw'}
_SUFFIXES = {'st', 'street', 'ave', 'avenue', 'blvd', 'boulevard', 'rd', 'road', 'dr', 'drive', 'ln', 'lane', 'pkwy',
             'parkway', 'hwy', 'highway', 'way', 'pl', 'place', 'plaza', 'ct', 'court', 'cir', 'circle', 'sq',
             'square', 'trl', 'trail', 'fwy', 'freeway'}
_ROLE_NAME = re.compile(r"\b(?:artists?|bands?|exhibits?|exhibitions?|musicians?|performers?|chefs?|makers?|vendors?|"
                        r"photographers?|painters?|potters?)\s+[\"“]?((?:[A-Z][\w'’.&-]*)(?:\s+(?:[A-Z][\w'’.&-]*|of|the|"
                        r"and|de|la)){0,4})")
_LABEL = re.compile(r"Hosted at the (?P<when>[^:]+?) edition: (?P<who>[^.]*)\.")


def address_key(text):
    """('120', 'main') for '120 S Main St., Fort Worth' (house number, street name without its direction and
    kind), from the first street address the text gives; None without one."""
    found = STREET_ADDRESS.search(text or '')
    if found is None:
        first = (text or '').split(',')[0].strip()
        if not re.match(r'^\d', first):
            return None
        found = re.match(r'.*', first)
    words = re.sub(r"[^\w\s]", ' ', found.group(0).lower()).split()
    number, rest = words[0], words[1:]
    while rest and rest[0] in _DIRECTIONS and len(rest) > 1:
        rest = rest[1:]
    while rest and rest[-1] in _SUFFIXES and len(rest) > 1:
        rest = rest[:-1]
    return (re.sub(r'\D', '', number) or number, ' '.join(rest)) if rest else None


def addresses_in(text):
    """Every street address a text gives, as address keys."""
    return [k for k in (address_key(m.group(0)) for m in STREET_ADDRESS.finditer(text or '')) if k]


def _sentences(text):
    return _SENTENCE.split(text.strip()) if isinstance(text, str) and text.strip() else []


def foreign_sentences(text, own, others, own_name='', lineup=()):
    """The sentences of `text` about another place: [(sentence, index of that place in `others` or None)]. A
    sentence is another place's when it gives a street address of one of `others` [(name, address key)] that isn't
    `own` (the place's address key), or one that differs from `own`; or names another place next to a name of the
    place's `lineup`."""
    out = []
    names = _names(lineup, own_name)
    for sentence in _sentences(text):
        keys = addresses_in(sentence)
        owner = next((i for k in keys if k != own for i, (_, key) in enumerate(others) if key == k), None)
        if owner is not None or (own and any(k != own for k in keys)):
            out.append((sentence, owner))
            continue
        lowered = sentence.lower()
        if names and any(n.lower() in lowered for n in names):
            owner = next((i for i, (name, _) in enumerate(others)
                          if len(name) >= 4 and name.lower() in lowered and name.lower() not in own_name.lower()),
                         None)
            if owner is not None:
                out.append((sentence, owner))
    return out


def without(text, sentences):
    """`text` without `sentences` (as foreign_sentences gave them)."""
    if not sentences:
        return text
    drop = {s for s, _ in sentences}
    return ' '.join(s for s in _sentences(text) if s not in drop).strip()


def named_in(sentence, lineup=()):
    """The lineup's names a sentence gives, else the names it gives after a role ("artist Pam Powell")."""
    lowered = sentence.lower()
    names = [n for n in _names(lineup) if n.lower() in lowered]
    return names or [m.group(1).strip() for m in _ROLE_NAME.finditer(sentence)]


def unlabel(text, names):
    """`text` without `names` in its "Hosted at the … edition: …" line (the line goes when no one is left)."""
    if not isinstance(text, str) or not names:
        return text

    def keep(m):
        who = [w.strip() for w in m.group('who').split(',') if w.strip()]
        left = [w for w in who if not any(n.lower() in w.lower() for n in names)]
        return f"Hosted at the {m.group('when')} edition: {', '.join(left)}." if left else ''
    out = _LABEL.sub(keep, text)
    return re.sub(r'\s{2,}', ' ', out).strip() if out != text else text


def _lineup_key(entry):
    return ' '.join(str((entry or {}).get('name') or '').lower().split())


def match_lineups(locations):
    """The extraction's places (dicts) after the model wrote another place's artist on one: a sentence of a place's
    snippet, description or context about another place (`foreign_sentences`) goes, and the lineup names it gives
    move to the place whose address or name it gives (or leave the lineup, when no place of the event has it).
    Returns how many sentences moved."""
    places = [loc for loc in locations or [] if isinstance(loc, dict) and loc.get('name')]
    others = [(str(loc['name']), address_key(loc.get('address'))) for loc in places]
    moved = 0
    for i, loc in enumerate(places):
        own = others[i][1]
        rest = [(n, k) if j != i else ('', None) for j, (n, k) in enumerate(others)]
        lineup = [e for e in loc.get('edition_lineup') or [] if isinstance(e, dict)]
        found = []
        for field in ('snippet', 'description'):
            hits = foreign_sentences(loc.get(field), own, rest, loc['name'], lineup)
            if hits:
                loc[field] = without(loc[field], hits)
                found += hits
        ctx = loc.get('context') if isinstance(loc.get('context'), dict) else None
        if ctx and isinstance(ctx.get('about'), str):
            hits = foreign_sentences(ctx['about'], own, rest, loc['name'], lineup)
            if hits:
                ctx['about'] = without(ctx['about'], hits)
                found += hits
        if not found:
            continue
        moved += len(found)
        if not loc.get('description') and loc.get('snippet'):
            loc['description'] = loc['snippet']  # never left empty: what the place is
        gone = []
        for sentence, owner in found:
            names = {n.lower() for n in named_in(sentence, lineup)}
            going = [e for e in lineup if _lineup_key(e) in names or any(n in _lineup_key(e) for n in names)]
            if not going:
                continue
            lineup = [e for e in lineup if e not in going]
            gone += going
            if owner is not None:
                target = places[owner]
                have = {_lineup_key(e) for e in target.get('edition_lineup') or [] if isinstance(e, dict)}
                target['edition_lineup'] = list(target.get('edition_lineup') or []) + [
                    e for e in going if _lineup_key(e) not in have]
        loc['edition_lineup'] = lineup
        if gone:  # what else the place said about them ("On November 19, 2026 it hosted artist Pam Powell.") goes too
            for field in ('snippet', 'description'):
                loc[field] = strip_lineup(loc.get(field), gone, loc['name'])
            if ctx and isinstance(ctx.get('about'), str):
                ctx['about'] = strip_lineup(ctx['about'], gone, loc['name'])
            if not loc.get('description') and loc.get('snippet'):
                loc['description'] = loc['snippet']
    return moved
