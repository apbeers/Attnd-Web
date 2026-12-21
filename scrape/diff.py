"""
Turn an AI extraction into reviewable changes, and apply the ones an organizer accepts.

Flow:
    current = current_state(event)                # sent to the AI so it can reuse ids
    data    = scrape_event(..., current=current)  # AI's view of the sources
    changes = compute_changes(event, data)        # list[dict] (not saved)
    cs      = save_changeset(event, job, changes, notes)
    apply_changeset(cs, decisions, user)          # decisions: {change_id: {"accept": bool, "fields": [...]}}

Rules:
- Fields an organizer edited by hand (``locked_fields``) are never silently overwritten — the change is
  proposed with ``conflict_fields`` and left unticked by default.
- Empty values from the AI never blank out existing data ("not found" ≠ "removed").
- Removals are only proposed when the AI cites evidence, and are never auto-applied.
- ``context`` (API-018, the assistant's details) is one field per event / location / item: the AI's view is merged
  onto the current one key by key (keys the AI left empty keep their value), and the review shows what changed.
"""

import re
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from attnd.zones import tz_or_utc
from events import context as ctx
from events.content import batch_changes, save_revision
from events.models import Event, Location, ScheduledItem, normalize_tags
from scrape.models import Change, ChangeSet

EVENT_FIELDS = ['name', 'description', 'address', 'latitude', 'longitude', 'timezone', 'start_time', 'end_time']
LOCATION_FIELDS = ['name', 'snippet', 'description', 'category', 'website', 'image_url', 'address',
                   'latitude', 'longitude', 'tags']
ITEM_FIELDS = ['name', 'description', 'start_time', 'end_time', 'location', 'tags']
MAX_LEN = {'name': 256, 'description': 1024, 'snippet': 200, 'address': 512, 'category': 64,
           'website': 1024, 'image_url': 1024, 'timezone': 64}
EVENT_MAX_LEN = {**MAX_LEN, 'description': 2048}
MINOR_FIELDS = {'description', 'snippet', 'image_url', 'website', 'category', 'tags', 'latitude', 'longitude',
                'context'}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def pending_reviews(event):
    """How many of the event's AI reviews (change sets) wait for a decision: the event pages' header (console, Studio)."""
    from scrape.models import ChangeSet
    return event.changesets.filter(status=ChangeSet.PENDING).count()


def valid_tz(name):
    if not name:
        return None
    try:
        return ZoneInfo(name).key
    except (ZoneInfoNotFoundError, ValueError):  # Not logged: an unknown zone name is not valid
        return None


def parse_local(raw, tz):
    """Parse an AI time string. Naive values are wall-clock times in ``tz``."""
    if not raw or not isinstance(raw, str):
        return None
    dt = parse_datetime(raw.strip())
    if dt is None:
        try:
            dt = datetime.fromisoformat(raw.strip())
        except ValueError:  # Not logged: an unreadable date from the source is no date
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


TIME_TBC = 'Time to be confirmed (the website gives only the day).'


def _clock(value):
    """(hour, minute) from 'HH:MM' / '7:30 PM', or None."""
    m = re.match(r'^\s*(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?\s*$', str(value or ''), re.I)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3):
        hour = hour % 12 + (12 if m.group(3).lower().startswith('p') else 0)
    return (hour, minute) if hour < 24 and minute < 60 else None


def daily_hours(data, tz):
    """[(opens, closes)] aware datetimes (either may be None) from the extraction's daily_hours, by day."""
    out = []
    for row in data.get('daily_hours') or []:
        try:
            day = datetime.strptime(str(row.get('date'))[:10], '%Y-%m-%d')
        except ValueError:  # Not logged: a malformed day from the model is skipped
            continue
        opens, closes = _clock(row.get('opens')), _clock(row.get('closes'))
        if not opens and not closes:
            continue  # a day the model listed without times (MAIN ST's Saturday) says nothing
        at = lambda hm: day.replace(hour=hm[0], minute=hm[1], tzinfo=tz) if hm else None  # noqa: E731
        out.append((at(opens), at(closes)))
    return sorted(out, key=lambda r: r[0] or r[1])


DAY_FORMATS = ('%Y-%m-%d', '%B %d, %Y', '%b %d, %Y', '%b. %d, %Y', '%A, %B %d, %Y', '%a, %b %d, %Y', '%m/%d/%Y')


def parse_day(raw):
    """A day the model wrote as ISO or in words ("December 2, 2027", "Dec 7, 2027", "Thursday, December 2, 2027"):
    a date, else None (Christmas Capital's items were dropped at save, Dec 4, 2026)."""
    text = ' '.join(str(raw or '').replace('Sept.', 'Sep.').replace('Sept ', 'Sep ').split())
    if not text:
        return None
    text = re.sub(r'(\d)(?:st|nd|rd|th)\b', r'\1', text)
    for fmt in DAY_FORMATS:
        try:
            return datetime.strptime(text[:10] if fmt == '%Y-%m-%d' else text, fmt).date()
        except ValueError:  # Not logged: the next format is tried, and an unreadable day is no day
            continue
    return None


WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


def days_in_span(raw, first, last):
    """The days a day without a year names within the event's days (`first`..`last`): weekdays ("Friday", "Fri &
    Sat", "Saturday and Sunday") or a month and day ("April 17", "4/17"); [] when it names none of them (MAIN ST
    round 4: 12 of 19 items with "Friday" / "Fri and Sat" dropped as "without a readable day")."""
    from datetime import timedelta
    text = ' '.join(str(raw or '').lower().split())
    if not text or first is None:
        return []
    last = last if last and last >= first else first
    span = [first + timedelta(days=n) for n in range((last - first).days + 1)][:31]
    out = []
    month_day = re.search(r'\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b', text)
    numeric = re.search(r'(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])', text)
    if month_day:
        month = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec').index(
            month_day.group(1)) + 1
        out = [d for d in span if (d.month, d.day) == (month, int(month_day.group(2)))]
    elif numeric:
        out = [d for d in span if (d.month, d.day) == (int(numeric.group(1)), int(numeric.group(2)))]
    if out:
        return out
    named = [i for i, w in enumerate(WEEKDAYS) if re.search(rf'\b{w}(?:[a-z]*)\b', text)]
    if re.search(r'\b(daily|every day|each day|all days)\b', text):
        named = list(range(7))
    return [d for d in span if d.weekday() in named]


def _on_day(raw, day, tz):
    """A time-only value ('10:00', '6:00 AM', '7 PM') on `day`, else None."""
    clock = _clock(raw)
    if clock is None or day is None:
        return None
    return datetime(day.year, day.month, day.day, clock[0], clock[1], tzinfo=tz)


def item_start(item, tz, hours=()):
    """(start, time_tbc) of an extracted item: its start_time (a full date-time, or a time with the item's `day`:
    Cowtown's expo came as day + '10:00' and was saved as 'time to be confirmed'), else its day (a race on Sunday
    with no time) at that day's opening hour (else midnight), flagged as time to be confirmed; (None, False)
    without either. The day may be written in words."""
    start = parse_local(item.get('start_time'), tz)
    if start is not None:
        return start, False
    day = parse_day(item.get('day'))
    if day is None:
        return None, False
    timed = _on_day(item.get('start_time'), day, tz)
    if timed is not None:
        return timed, False
    opening = next((o for o, _ in hours if o is not None and o.date() == day), None)
    return (opening or datetime(day.year, day.month, day.day, tzinfo=tz)), True


def item_end(item, tz, start):
    """The item's end: a full date-time, or a time on its start's day (the next day when it is earlier: a set to
    1 AM)."""
    end = parse_local(item.get('end_time'), tz)
    if end is not None or start is None:
        return end
    end = _on_day(item.get('end_time'), start.astimezone(tz).date(), tz)
    if end is not None and end <= start:
        from datetime import timedelta
        end += timedelta(days=1)
    return end


def am_pm_fix(start, end, hours):
    """(start, end) moved 12 hours when the start is a morning time before its day's opening and 12 hours later is
    inside the day's hours: Art in the Square's DJ read as 06:00 on a day that opens at 16:00 ("6:00-8:00" on an
    evening stage). None when the times stand."""
    from datetime import timedelta
    if start is None or start.hour >= 12:
        return None
    opens, closes = next(((o, c) for o, c in hours if o is not None and o.date() == start.date()), (None, None))
    if opens is None or start >= opens:
        return None
    later = start + timedelta(hours=12)
    if later < opens or (closes is not None and closes > opens and later >= closes):
        return None
    return later, (end + timedelta(hours=12) if end is not None and end < opens else end)


def tbc_description(description):
    text = (description or '').strip()
    return text if TIME_TBC in text else (f'{TIME_TBC} {text}'.strip())


def norm(text):
    return ' '.join(str(text or '').lower().replace('&', 'and').split())


def similar(a, b):
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def _clip(field, value, limits=MAX_LEN):
    if isinstance(value, str) and field in limits:
        return value.strip()[:limits[field]]
    return value


def _jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _same(field, old, new):
    if field in ('latitude', 'longitude'):
        if old is None or new is None:
            return old is None and new is None
        return abs(float(old) - float(new)) < 0.0005  # ~50 m
    if isinstance(old, datetime) or isinstance(new, datetime):
        return old == new
    if field == 'tags':
        return sorted(normalize_tags(old)) == sorted(normalize_tags(new))
    if field == 'location':
        return old == new
    return norm(old) == norm(new) if isinstance(old, str) or isinstance(new, str) else old == new


def _empty(value):
    return value is None or value == '' or value == [] or value == {}


def _brief_context(kind, value):
    """A location's / item's context for CURRENT DATA without its long texts (keeps the prompt small)."""
    brief = ctx.normalize(kind, value)
    brief.pop('about', None)
    if 'performers' in brief:
        brief['performers'] = [{k: v for k, v in p.items() if k != 'bio'} for p in brief['performers']]
    return brief


def find_location(event):
    """name → id of one of the event's locations (exact, else ≥ 0.9 similar), for amenities named by the AI."""
    locations = list(event.location_set.values_list('id', 'name'))

    def find(name):
        key = norm(name)
        for loc_id, loc_name in locations:
            if norm(loc_name) == key:
                return loc_id
        best = max(locations, key=lambda row: similar(row[1], name), default=None)
        return best[0] if best and similar(best[1], name) >= 0.9 else None
    return find


def current_state(event):
    """Compact JSON of the event as it is now, given to the AI on refresh."""
    from scrape.tags import VOCABULARY_HINT, event_vocabulary
    names = dict(event.location_set.values_list('id', 'name'))
    return {
        'tag_vocabulary': event_vocabulary(event)[:VOCABULARY_HINT],
        'event': {
            'name': event.name, 'description': event.description, 'address': event.address,
            'timezone': event.timezone,
            'start_time': event.start_time.astimezone(tz_or_utc(event.timezone)).replace(tzinfo=None).isoformat(),
            'end_time': (event.end_time.astimezone(tz_or_utc(event.timezone)).replace(tzinfo=None).isoformat()
                         if event.end_time else None),
            'context': ctx.normalize_named(ctx.EVENT, event.context, names),
        },
        'locations': [
            {'id': loc.id, 'name': loc.name, 'snippet': loc.snippet, 'category': loc.category,
             'address': loc.address, 'tags': normalize_tags(loc.tags),
             **({'context': c} if (c := _brief_context(ctx.LOCATION, loc.context)) else {})}
            for loc in event.location_set.all()
        ],
        'schedule': [
            {'id': it.id, 'name': it.name,
             'start_time': it.start_time.astimezone(tz_or_utc(event.timezone)).replace(tzinfo=None).isoformat(),
             'location': it.location.name if it.location_id else None, 'tags': normalize_tags(it.tags),
             **({'context': c} if (c := _brief_context(ctx.ITEM, it.context)) else {})}
            for it in event.scheduleditem_set.select_related('location')
        ],
    }


# ---------------------------------------------------------------------------
# Diff
# ---------------------------------------------------------------------------

def _field_changes(obj, proposed, fields):
    """Return ({field: {old, new}}, [conflict fields]) for fields that differ and are non-empty."""
    out, conflicts = {}, []
    locked = set(obj.locked_fields or [])
    for f in fields:
        if f not in proposed:
            continue
        new = proposed[f]
        old = getattr(obj, f) if f != 'location' else obj.location_id
        if _empty(new) or _same(f, old, new):
            continue
        out[f] = {'old': _jsonable(old), 'new': _jsonable(new)}
        if f in locked:
            conflicts.append(f)
    return out, conflicts


def _context_change(kind, obj, proposed, fields, conflicts, names=None):
    """Add a ``context`` field change when the AI's context (merged onto the current one) differs."""
    current = ctx.normalize_named(kind, obj.context, names)
    merged = ctx.merge(kind, current, proposed)
    if merged == current:
        return
    fields['context'] = {'old': current, 'new': merged}
    if 'context' in (obj.locked_fields or []):
        conflicts.append('context')


def _is_minor(fields_changed):
    keys = set(fields_changed)
    if keys <= MINOR_FIELDS:
        return True
    if keys == {'name'}:
        ch = fields_changed['name']
        return similar(ch['old'], ch['new']) >= 0.85
    return False


def _past_edition(event, proposed, tz):
    """(first, last) local dates of the past edition a refresh's sources show while the event is already on a later,
    upcoming one, else None. Third Thursday (production event 238, Dec 15, 2026): the website still showed the
    November 19, 2026 edition ("Stay tuned for 2027 schedule") and the refresh proposed moving the event, on its next
    edition (January 21, 2027), back onto that past evening, with "This edition took place on November 19, 2026." in
    its description."""
    start, now = proposed.get('start_time'), timezone.now()
    if start is None or event.start_time is None or not (start < now <= event.start_time):
        return None
    end = proposed.get('end_time') if proposed.get('end_time') and proposed['end_time'] >= start else start
    return start.astimezone(tz).date(), end.astimezone(tz).date()


def _keep_upcoming_dates(event, proposed, data, past, tz):
    """A refresh never moves an upcoming event back onto a past edition: its dates stay (and so do its schedule's,
    in compute_changes), a description written about that past edition's dates isn't proposed, and the job's notes
    say why."""
    from scrape.dates import WINDOW, names_dates
    proposed['start_time'] = proposed['end_time'] = None
    if names_dates(proposed.get('description'), [(past[0], past[1], WINDOW)]):
        proposed['description'] = None
    upcoming = event.start_time.astimezone(tz).date()
    note = (f'Kept the event on {upcoming:%B} {upcoming.day}, {upcoming.year}: the sources show the past '
            f'{past[0]:%B} {past[0].day}, {past[0].year} edition, not a newer one.')
    data['notes'] = f"{(data.get('notes') or '').strip()} {note}".strip()


def compute_changes(event, data):
    """Compare an extraction with the event's current content. Returns a list of change dicts."""
    tz_name = data.get('timezone') or event.timezone
    tz = tz_or_utc(tz_name)
    changes = []

    # ---- Event ----
    ev_proposed = {
        'name': _clip('name', data.get('name')),
        'description': _clip('description', data.get('description'), EVENT_MAX_LEN),
        'address': _clip('address', data.get('address')),
        'latitude': data.get('latitude'),
        'longitude': data.get('longitude'),
        'timezone': valid_tz(data.get('timezone')),
        'start_time': parse_local(data.get('start_time'), tz),
        'end_time': parse_local(data.get('end_time'), tz),
    }
    past = _past_edition(event, ev_proposed, tz)
    if past:
        _keep_upcoming_dates(event, ev_proposed, data, past, tz)
    fields, conflicts = _field_changes(event, ev_proposed, EVENT_FIELDS)
    _context_change(ctx.EVENT, event, data.get('context'), fields, conflicts,
                    names=dict(event.location_set.values_list('id', 'name')))
    if fields:
        changes.append({'entity': Change.ENTITY_EVENT, 'op': Change.OP_UPDATE, 'target_id': event.id,
                        'label': event.name, 'data': fields, 'conflict_fields': conflicts,
                        'minor': _is_minor(fields)})

    # ---- Locations ----
    existing_locs = {loc.id: loc for loc in event.location_set.all()}
    claimed = set()
    name_to_target = {}  # extracted location name (normalized) -> {"id": x} or {"ref": "loc:n"}

    def match_location(loc):
        eid = loc.get('existing_id')
        if eid in existing_locs and eid not in claimed:
            return existing_locs[eid]
        best, best_score = None, 0.0
        for cand in existing_locs.values():
            if cand.id in claimed:
                continue
            score = similar(cand.name, loc.get('name'))
            if score > best_score:
                best, best_score = cand, score
        return best if best_score >= 0.9 else None

    new_count = 0
    for loc in data.get('locations', []):
        if not loc.get('name'):
            continue
        proposed = {f: _clip(f, loc.get(f)) for f in LOCATION_FIELDS}
        proposed['tags'] = normalize_tags(loc.get('tags'))
        target = match_location(loc)
        if target is not None:
            claimed.add(target.id)
            name_to_target[norm(loc['name'])] = {'id': target.id, 'name': target.name}
            fields, conflicts = _field_changes(target, proposed, LOCATION_FIELDS)
            _context_change(ctx.LOCATION, target, loc.get('context'), fields, conflicts)
            if fields:
                changes.append({'entity': Change.ENTITY_LOCATION, 'op': Change.OP_UPDATE,
                                'target_id': target.id, 'label': target.name, 'data': fields,
                                'conflict_fields': conflicts, 'minor': _is_minor(fields)})
        else:
            new_count += 1
            ref = f'loc:{new_count}'
            name_to_target[norm(loc['name'])] = {'ref': ref, 'name': proposed['name']}
            proposed['context'] = ctx.normalize(ctx.LOCATION, loc.get('context'))
            changes.append({'entity': Change.ENTITY_LOCATION, 'op': Change.OP_CREATE, 'ref': ref,
                            'label': proposed['name'],
                            'data': {k: v for k, v in proposed.items() if not _empty(v)},
                            'conflict_fields': [], 'minor': False})

    for removal in data.get('removed_location_ids', []):
        loc = existing_locs.get(removal.get('id'))
        if loc is not None and loc.id not in claimed:
            changes.append({'entity': Change.ENTITY_LOCATION, 'op': Change.OP_DELETE, 'target_id': loc.id,
                            'label': loc.name, 'data': {}, 'reason': removal.get('reason', ''),
                            'conflict_fields': [], 'minor': False})

    # ---- Schedule ----
    existing_items = {it.id: it for it in event.scheduleditem_set.select_related('location')}
    claimed_items = set()

    def resolve_location(name):
        if not name:
            return None
        key = norm(name)
        if key in name_to_target:
            return name_to_target[key]
        for loc in existing_locs.values():
            if norm(loc.name) == key or similar(loc.name, name) >= 0.9:
                return {'id': loc.id, 'name': loc.name}
        return None

    def match_item(item, start):
        eid = item.get('existing_id')
        if eid in existing_items and eid not in claimed_items:
            return existing_items[eid]
        for cand in existing_items.values():
            if cand.id in claimed_items:
                continue
            if similar(cand.name, item.get('name')) >= 0.9 and (start is None or cand.start_time == start):
                return cand
        return None

    for item in data.get('schedule', []):
        if not item.get('name'):
            continue
        start = parse_local(item.get('start_time'), tz)
        loc_target = resolve_location(item.get('location_name'))
        target = match_item(item, start)
        tbc = False
        if start is None and target is None:  # a new item with a day (and maybe a time-only start): kept
            start, tbc = item_start(item, tz, daily_hours(data, tz))
        proposed = {
            'name': _clip('name', item.get('name')),
            'description': _clip('description', tbc_description(item.get('description')) if tbc
                                 else item.get('description')),
            'start_time': start,
            'end_time': None if tbc else item_end(item, tz, start),
            'tags': normalize_tags(item.get('tags')),
        }
        if target is not None:
            claimed_items.add(target.id)
            if past and start is not None and target.start_time >= timezone.now() > start:
                proposed['start_time'] = proposed['end_time'] = None  # stays on the upcoming edition, as the event
            if loc_target and 'id' in loc_target:
                proposed['location'] = loc_target['id']
            fields, conflicts = _field_changes(target, proposed, ITEM_FIELDS)
            _context_change(ctx.ITEM, target, item.get('context'), fields, conflicts)
            if loc_target and 'ref' in loc_target:
                fields['location'] = {'old': target.location_id, 'new': loc_target['ref']}
            if 'location' in fields:
                old_loc = existing_locs.get(fields['location']['old'])
                fields['location']['old_name'] = old_loc.name if old_loc else None
                fields['location']['new_name'] = loc_target['name'] if loc_target else None
                if 'location' in (target.locked_fields or []):
                    conflicts.append('location')
            if fields:
                changes.append({'entity': Change.ENTITY_ITEM, 'op': Change.OP_UPDATE, 'target_id': target.id,
                                'label': target.name, 'data': fields, 'conflict_fields': conflicts,
                                'minor': _is_minor(fields)})
        else:
            if start is None:
                continue  # an item without a time can't go on the schedule
            data_out = {k: _jsonable(v) for k, v in proposed.items() if not _empty(v)}
            if item_context := ctx.normalize(ctx.ITEM, item.get('context')):
                data_out['context'] = item_context
            if loc_target:
                data_out['location'] = loc_target.get('id') or loc_target.get('ref')
                data_out['location_name'] = loc_target['name']
            changes.append({'entity': Change.ENTITY_ITEM, 'op': Change.OP_CREATE, 'label': proposed['name'],
                            'data': data_out, 'conflict_fields': [], 'minor': False})

    for removal in data.get('removed_item_ids', []):
        it = existing_items.get(removal.get('id'))
        if it is not None and it.id not in claimed_items:
            changes.append({'entity': Change.ENTITY_ITEM, 'op': Change.OP_DELETE, 'target_id': it.id,
                            'label': it.name, 'data': {}, 'reason': removal.get('reason', ''),
                            'conflict_fields': [], 'minor': False})
    _fix_texts(event, data, changes, ev_proposed.get('start_time'), past)
    return changes


# ---------------------------------------------------------------------------
# What the refresh says again of its own: the dates line and the places' sentences about other places
# ---------------------------------------------------------------------------

def _update_change(changes, entity, obj):
    return next((c for c in changes if c['entity'] == entity and c['op'] == Change.OP_UPDATE
                 and c.get('target_id') == obj.id), None)


def _effective(change, obj, field, kind=None, names=None):
    """The value a field has once the change is applied (the change's proposal, else the current one)."""
    if change and field in change['data']:
        return change['data'][field]['new']
    if field == 'context':
        return ctx.normalize_named(kind, obj.context, names)
    return getattr(obj, field)


def _amend(changes, entity, obj, values, kind, names=None):
    """Propose `values` {field: value} for `obj` through its update change (made when it has none): a value equal to
    the current one is no change, and a locked field is a conflict (left unticked) like any other. Returns the fields
    proposed."""
    change = _update_change(changes, entity, obj)
    fields = dict(change['data']) if change else {}
    conflicts = list(change['conflict_fields']) if change else []
    locked = set(obj.locked_fields or [])
    proposed = []
    for f, new in values.items():
        old = ctx.normalize_named(kind, obj.context, names) if f == 'context' else getattr(obj, f)
        if f == 'context':
            new = ctx.normalize_named(kind, new)
        if (new == old) if f == 'context' else (_empty(new) or _same(f, old, new)):
            fields.pop(f, None)
            conflicts = [c for c in conflicts if c != f]
            continue
        fields[f] = {'old': _jsonable(old), 'new': new}
        proposed.append(f)
        if f in locked and f not in conflicts:
            conflicts.append(f)
    if change is not None:
        if fields:
            change.update(data=fields, conflict_fields=conflicts, minor=_is_minor(fields))
        else:
            changes.remove(change)
    elif fields:
        changes.append({'entity': entity, 'op': Change.OP_UPDATE, 'target_id': obj.id, 'label': obj.name,
                        'data': fields, 'conflict_fields': conflicts, 'minor': _is_minor(fields)})
    return proposed


def _about(context):
    return context.get('about') if isinstance(context, dict) and isinstance(context.get('about'), str) else None


def _fix_texts(event, data, changes, proposed_start, past):
    """The import's text steps, run again on what the refresh would leave (Third Thursday, production event 238,
    Dec 15, 2026), proposed through the ChangeSet:

    - the estimated-dates line (scrape.estimated.for_refresh): an event still on guessed dates says it afresh from
      its rhythm in its description and context, and no place says it (the stale "2027 dates aren't announced yet;
      usually mid-November" in every venue's details); the line goes once the sources announce the next edition;
    - a place's sentence about another place (scrape.edition.foreign_sentences: "Listed as the venue for artist Pam
      Powell at 120 S Main St." on The Bearded Lady, Amphibian Stage's address): proposed for removal, with the
      artist it named in the place's "Hosted at the … edition" label."""
    from scrape import edition, estimated
    notes = []
    plan = estimated.for_refresh(event, data, proposed_start, past)
    names = dict(event.location_set.values_list('id', 'name'))
    if plan:
        change = _update_change(changes, Change.ENTITY_EVENT, event)
        description, context = estimated.event_texts(
            _effective(change, event, 'description'), _effective(change, event, 'context', ctx.EVENT, names),
            plan['windows'], plan['line'])
        if _amend(changes, Change.ENTITY_EVENT, event, {'description': _clip('description', description,
                                                                             EVENT_MAX_LEN), 'context': context},
                  ctx.EVENT, names):
            notes.append(plan['note'])
    locations = list(event.location_set.all())
    others = []
    for loc in locations:
        change = _update_change(changes, Change.ENTITY_LOCATION, loc)
        others.append((loc.name, edition.address_key(_effective(change, loc, 'address'))))
    places_dated, foreign = 0, 0
    for i, loc in enumerate(locations):
        change = _update_change(changes, Change.ENTITY_LOCATION, loc)
        values = {f: _effective(change, loc, f, ctx.LOCATION) for f in ('snippet', 'description', 'context')}
        fixed = dict(values)
        if plan:
            fixed = {f: estimated.place_text(v, plan['windows']) for f, v in fixed.items()}
            places_dated += fixed != values
        own = others[i][1]
        rest = [(n, k) if j != i else ('', None) for j, (n, k) in enumerate(others)]
        found = []
        for f in ('snippet', 'description'):
            hits = edition.foreign_sentences(fixed[f], own, rest, loc.name)
            if hits:
                fixed[f] = edition.without(fixed[f], hits)
                found += hits
        about = _about(fixed['context'])
        if about:
            hits = edition.foreign_sentences(about, own, rest, loc.name)
            if hits:
                fixed['context'] = {**fixed['context'], 'about': edition.without(about, hits)}
                found += hits
        if found:
            foreign += len(found)
            gone = [n for s, _ in found for n in edition.named_in(s)]
            if gone and _about(fixed['context']):
                fixed['context'] = {**fixed['context'], 'about': edition.unlabel(_about(fixed['context']), gone)}
        if not (fixed['description'] or '').strip():
            fixed['description'] = fixed['snippet'] or values['description']  # never empty: what the place is
        if fixed != values:
            _amend(changes, Change.ENTITY_LOCATION, loc, {f: _clip(f, v) for f, v in fixed.items()}, ctx.LOCATION)
    for c in changes:  # a new place the refresh proposes says neither either
        if c['entity'] != Change.ENTITY_LOCATION or c['op'] != Change.OP_CREATE:
            continue
        if plan:
            for f in ('snippet', 'description', 'context'):
                if f in c['data']:
                    c['data'][f] = estimated.place_text(c['data'][f], plan['windows'])
        own = edition.address_key(c['data'].get('address'))
        for f in ('snippet', 'description'):
            hits = edition.foreign_sentences(c['data'].get(f), own, others, c['data'].get('name', ''))
            if hits:
                c['data'][f] = edition.without(c['data'][f], hits)
                foreign += len(hits)
        c['data'] = {k: v for k, v in c['data'].items() if not _empty(v)}
    if places_dated:
        notes.append(f'Proposed removing the dates line from {places_dated} place{"s" if places_dated != 1 else ""}\' '
                     'details: it is the event\'s, said once in its description and details.')
    if foreign:
        notes.append(f'Proposed removing {foreign} sentence{"s" if foreign != 1 else ""} from places\' details that '
                     'gave another place\'s address or name (an artist listed on the wrong venue).')
    if notes:
        data['notes'] = ' '.join([(data.get('notes') or '').strip()] + notes).strip()


def summarize(changes):
    counts = {}
    for c in changes:
        key = (c['op'], c['entity'])
        counts[key] = counts.get(key, 0) + 1
    words = {'event': ('event detail', 'event details'), 'location': ('location', 'locations'),
             'item': ('schedule item', 'schedule items')}
    verbs = {'create': 'new', 'update': 'updated', 'delete': 'removed'}
    parts = []
    for (op, entity), n in sorted(counts.items(), key=lambda kv: ('create', 'update', 'delete').index(kv[0][0])):
        noun = words[entity][0 if n == 1 else 1]
        parts.append(f'{n} {verbs[op]} {noun}' if entity != 'event' else 'event details updated')
    return ', '.join(parts) or 'No changes'


def save_changeset(event, job, changes, notes=''):
    order = {'event': 0, 'location': 1, 'item': 2}
    cs = ChangeSet.objects.create(
        event=event, job=job, notes=notes or '',
        base_version=Event.objects.filter(pk=event.pk).values_list('content_version', flat=True).first() or 0,
        status=ChangeSet.PENDING if changes else ChangeSet.EMPTY,
        summary=summarize(changes),
    )
    Change.objects.bulk_create([
        Change(changeset=cs, sort=order[c['entity']] * 10000 + i, entity=c['entity'], op=c['op'],
               target_id=c.get('target_id'), ref=c.get('ref', ''), label=(c.get('label') or '')[:256],
               data=c['data'], conflict_fields=c.get('conflict_fields', []), reason=c.get('reason', ''),
               human_fields=c.get('human_fields', []),
               minor=c.get('minor', False))
        for i, c in enumerate(changes)
    ])
    return cs


# ---------------------------------------------------------------------------
# Apply
# ---------------------------------------------------------------------------

def _value(field, value):
    if field in ('start_time', 'end_time'):
        return parse_datetime(value) if isinstance(value, str) else value
    return value


def default_decisions(changeset, minor_only=False):
    """Accept everything except conflicting fields (and, with minor_only, anything non-minor)."""
    decisions = {}
    for ch in changeset.changes.all():
        if minor_only and not (ch.minor and not ch.conflict_fields and ch.op == Change.OP_UPDATE):
            continue
        if ch.human_fields and ch.op != Change.OP_UPDATE:
            continue  # money: a person ticks it
        fields = ([f for f in ch.data if f not in ch.conflict_fields and f not in ch.human_fields]
                  if ch.op == Change.OP_UPDATE else None)
        if ch.op == Change.OP_UPDATE and not fields:
            continue
        decisions[ch.id] = {'accept': True, 'fields': fields}
    return decisions


def apply_changeset(changeset, decisions, user=None, partial_ok=False):
    """
    Apply accepted changes in one transaction. ``decisions`` maps change id → {"accept", "fields"}.
    Changes not in ``decisions`` are rejected unless ``partial_ok`` (leaves them pending).
    Returns the number of changes applied.
    """
    event = changeset.event
    owner = user or event.user  # who applied it, else the owner (may be None if unassigned)
    applied = 0
    with transaction.atomic():
        save_revision(event, f'Before applying AI changes: {changeset.summary}'[:256], user)
        ref_ids = {}
        changes = list(changeset.changes.filter(status=Change.PENDING))
        # Order: location creates/updates, item creates/updates, the event (its amenities may name a new
        # location), then deletions
        changes.sort(key=lambda c: (c.op == Change.OP_DELETE, c.entity == Change.ENTITY_EVENT, c.sort))
        with batch_changes(event):
            for ch in changes:
                decision = decisions.get(ch.id) or decisions.get(str(ch.id))
                if not decision or not decision.get('accept'):
                    if not partial_ok:
                        ch.status = Change.REJECTED
                        ch.save(update_fields=['status'])
                    continue
                fields = decision.get('fields')
                if fields is None and ch.op == Change.OP_UPDATE and ch.conflict_fields:
                    fields = [f for f in ch.data if f not in ch.conflict_fields]  # hand edits stay (P0 #7)
                    if not fields:
                        continue
                if partial_ok and fields is not None and ch.op == Change.OP_UPDATE:
                    _keep_the_rest_for_review(ch, fields)
                if _apply_one(event, owner, ch, fields, ref_ids):
                    applied += 1
                    ch.status = Change.ACCEPTED
                    ch.accepted_fields = fields
                else:
                    ch.status = Change.REJECTED
                ch.save(update_fields=['status', 'accepted_fields'])
        remaining = changeset.changes.filter(status=Change.PENDING).exists()
        if not remaining:
            changeset.status = ChangeSet.APPLIED if applied else ChangeSet.DISCARDED
            changeset.applied_at = timezone.now()
            changeset.applied_by = user if (user and user.is_authenticated) else None
            changeset.save()
    return applied


def _keep_the_rest_for_review(ch, fields):
    """An automatic apply takes only some fields of an update (never locked / hand-edited ones): the others become a
    pending change of their own, so a conflict such as the event's dates still waits in Review instead of vanishing
    with the accepted part."""
    rest = {k: v for k, v in ch.data.items() if k not in fields}
    if not rest:
        return
    Change.objects.create(changeset=ch.changeset, entity=ch.entity, op=ch.op, target_id=ch.target_id, ref=ch.ref,
                          label=ch.label, data=rest, conflict_fields=[f for f in ch.conflict_fields if f in rest],
                          human_fields=[f for f in ch.human_fields if f in rest], reason=ch.reason, minor=False,
                          sort=ch.sort)
    ch.data = {k: v for k, v in ch.data.items() if k in fields}
    ch.conflict_fields = [f for f in ch.conflict_fields if f in fields]
    ch.human_fields = [f for f in ch.human_fields if f in fields]
    ch.save(update_fields=['data', 'conflict_fields', 'human_fields'])


def _apply_one(event, owner, ch, fields, ref_ids):
    if ch.entity == Change.ENTITY_EVENT and ch.op == Change.OP_UPDATE:
        for f in (fields if fields is not None else ch.data.keys()):
            if f in ch.data and f in EVENT_FIELDS:
                setattr(event, f, _value(f, ch.data[f]['new']))
            elif f == 'context' and f in ch.data:
                event.context = ctx.resolve_named(ctx.EVENT, ch.data[f]['new'], find_location(event))
        event.save()
        return True

    if ch.entity == Change.ENTITY_LOCATION:
        if ch.op == Change.OP_CREATE:
            loc = Location(event=event, user=owner,
                           sort_order=(event.location_set.order_by('-sort_order')
                                       .values_list('sort_order', flat=True).first() or 0) + 1)
            for f, v in ch.data.items():
                if f in LOCATION_FIELDS or f == 'context':
                    setattr(loc, f, v)
            loc.save()
            ref_ids[ch.ref] = loc.id
            return True
        loc = Location.objects.filter(pk=ch.target_id, event=event).first()
        if loc is None:
            return False
        if ch.op == Change.OP_DELETE:
            loc.delete()
            return True
        for f in (fields if fields is not None else ch.data.keys()):
            if f in ch.data and (f in LOCATION_FIELDS or f == 'context'):
                setattr(loc, f, ch.data[f]['new'])
        loc.save()
        return True

    if ch.entity == Change.ENTITY_ITEM:
        def loc_id(value):
            if isinstance(value, str) and value.startswith('loc:'):
                return ref_ids.get(value)  # None if that new location was rejected
            if value and Location.objects.filter(pk=value, event=event).exists():
                return value
            return None

        if ch.op == Change.OP_CREATE:
            item = ScheduledItem(event=event, user=owner)
            for f, v in ch.data.items():
                if f == 'location':
                    item.location_id = loc_id(v)
                elif f in ITEM_FIELDS or f == 'context':
                    setattr(item, f, _value(f, v))
            if item.start_time is None:
                return False
            item.save()
            return True
        item = ScheduledItem.objects.filter(pk=ch.target_id, event=event).first()
        if item is None:
            return False
        if ch.op == Change.OP_DELETE:
            item.delete()
            return True
        for f in (fields if fields is not None else ch.data.keys()):
            if f not in ch.data or (f not in ITEM_FIELDS and f != 'context'):
                continue
            if f == 'location':
                item.location_id = loc_id(ch.data[f]['new'])
            else:
                setattr(item, f, _value(f, ch.data[f]['new']))
        item.save()
        return True
    return False


# ---------------------------------------------------------------------------
# Create a brand-new event from an extraction
# ---------------------------------------------------------------------------

def _date_only_end(end, start, hours=()):
    """A 00:00 end is a date-only end (the sources gave the last day, not a time): it means the end of that day, at
    the day's closing hour when the site lists one, else 23:59 (West Main's "May 3" ended the event at the start of
    May 3)."""
    if end is None or (end.hour, end.minute, end.second) != (0, 0, 0) or (start is not None and end <= start
                                                                         and end.date() < start.date()):
        return end
    closing = next((c for o, c in hours if c is not None and c.date() == end.date()), None)
    return closing or end.replace(hour=23, minute=59)


def create_event_from_extraction(data, owner, *, status, public, fallback_tz='UTC', source_urls=(),
                                 source_text=''):
    from events.models import generate_event_code

    tz_name = data.get('timezone') or fallback_tz
    tz = tz_or_utc(tz_name)
    start = parse_local(data.get('start_time'), tz)
    end = parse_local(data.get('end_time'), tz)
    hours = daily_hours(data, tz)
    if hours:
        # The site's daily opening hours: start at the first day's opening and end at the last day's closing, not at
        # 00:00 / 23:59 placeholders (Stock Show, GrapeFest, Mayfest).
        first_open = next((o for o, _ in hours if o is not None), None)
        last_close = next((c for _, c in reversed(hours) if c is not None), None)
        if first_open and (start is None or (start.date() == first_open.date() and (start.hour, start.minute) == (0, 0))):
            start = first_open
        if last_close and (end is None or end.date() == last_close.date() and (end.hour, end.minute) in ((0, 0), (23, 59))):
            end = last_close if last_close > (start or last_close) else end
    end = _date_only_end(end, start, hours)
    notes = []
    dates_unknown = False
    if start is not None and not hours and (start.hour, start.minute) == (0, 0):
        # A date-only start opens with the first day's first timed item (Red Steagall round 4: 00:00, not noon).
        timed = [s for s, tbc in (item_start(i, tz) for i in data.get('schedule', [])) if s and not tbc
                 and s.astimezone(tz).date() == start.date() and (s.hour, s.minute) != (0, 0)]
        if timed and (end is None or min(timed) < end):
            start = min(timed)
            notes.append(f'The sources give the first day without a time: the event opens with its first item, '
                         f'{start:%H:%M}.')
    if start is None:
        # Fall back to the first schedule item (a date the sources state, even a past one). Never invent a date: with
        # none at all, the start is a placeholder (midnight at the start of the import's day, in the event's zone) and
        # the event is marked dates_unknown, which keeps it off nearby search and the home page until dates are set.
        item_starts = [item_start(i, tz, hours)[0] for i in data.get('schedule', [])]
        item_starts = [s for s in item_starts if s]
        if item_starts:
            start = min(item_starts)
            notes.append("The start time wasn't in the sources: it is the first schedule item's — please check it.")
        else:
            start = timezone.now().astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
            dates_unknown = True
            notes.append("The sources give no date: the event's dates are unknown (a placeholder until you set "
                         'them).')

    with transaction.atomic():
        event = Event.objects.create(
            name=_clip('name', data['name']) or 'Untitled event',
            event_code=generate_event_code(),
            description=_clip('description', data.get('description') or '', EVENT_MAX_LEN),
            address=_clip('address', data.get('address') or ''),
            latitude=data.get('latitude'),
            longitude=data.get('longitude'),
            start_time=start,
            end_time=None if dates_unknown or (end is not None and end <= start) else end,
            dates_unknown=dates_unknown,
            timezone=tz.key,
            status=status,
            public=public,
            paid=False,
            user=owner,
            source_urls=list(source_urls),
            source_text=source_text,
            last_refreshed_at=timezone.now(),
        )
        name_to_loc = {}
        for i, loc in enumerate(data.get('locations', [])):
            if not loc.get('name'):
                continue
            obj = Location.objects.create(
                event=event, user=owner, sort_order=i,
                **{f: _clip(f, loc.get(f)) if loc.get(f) is not None else
                   ('' if f in ('snippet', 'description', 'address', 'category') else None)
                   for f in LOCATION_FIELDS if f != 'tags'},
                tags=normalize_tags(loc.get('tags')),
                context=ctx.normalize(ctx.LOCATION, loc.get('context')),
            )
            name_to_loc[norm(obj.name)] = obj
        dropped = []
        first_day = start.astimezone(tz).date() if start else None
        last_day = end.astimezone(tz).date() if end else first_day
        schedule = []
        for item in data.get('schedule', []):
            if item.get('name') and item_start(item, tz, hours)[0] is None and not dates_unknown:
                # A day without a year ("Friday", "Fri and Sat", "April 17"): on those of the event's days.
                days = days_in_span(item.get('day'), first_day, last_day)
                schedule += [{**item, 'day': d.isoformat()} for d in days] or [item]
            else:
                schedule.append(item)
        for item in schedule:
            start_i, tbc = item_start(item, tz, hours)
            if not item.get('name') or start_i is None:
                if item.get('name'):
                    dropped.append(str(item['name'])[:80])
                continue
            loc = name_to_loc.get(norm(item.get('location_name')))
            if loc is None and item.get('location_name'):
                loc = next((l for k, l in name_to_loc.items() if similar(k, item['location_name']) >= 0.9), None)
            end_i = None if tbc else item_end(item, tz, start_i)
            fixed = None if tbc else am_pm_fix(start_i, end_i, hours)
            if fixed:
                notes.append(f'Read “{str(item["name"])[:60]}” at {fixed[0]:%H:%M}, not {start_i:%H:%M}: the day '
                             f'opens later. Check it.')
                start_i, end_i = fixed
            ScheduledItem.objects.create(
                event=event, user=owner, location=loc,
                name=_clip('name', item['name']),
                description=_clip('description', tbc_description(item.get('description')) if tbc
                                  else item.get('description') or ''),
                start_time=start_i,
                end_time=end_i,
                tags=normalize_tags(item.get('tags')),
                context=ctx.normalize(ctx.ITEM, item.get('context')),
            )
        if dropped:
            from diagnostics import log
            log.info('task.ingest.items_dropped', f'{len(dropped)} schedule items without a readable day',
                     dropped=len(dropped), names=dropped[:10], event_id=event.pk)
            notes.append(f'Left out {len(dropped)} schedule item{"s" if len(dropped) != 1 else ""} with no readable '
                         f'day: {", ".join(dropped[:5])}{"…" if len(dropped) > 5 else ""}.')
        # API-018: the event's context last, so its amenities can point at the new locations (no version bump).
        event_context = ctx.resolve_named(ctx.EVENT, ctx.normalize_named(ctx.EVENT, data.get('context')),
                                          find_location(event))
        if event_context:
            Event.objects.filter(pk=event.pk).update(context=event_context)
        event.refresh_from_db()
        save_revision(event, 'Created by AI import')
    return event, notes
