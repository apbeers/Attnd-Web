"""Testing-only events made from prospects (staff): the existing AI import (scrape.jobs, an IngestJob) reads the
prospect's pages and creates the event, owned by the staff member who asked, published but unlisted
(Event.testing_only: never in nearby search, never website-watched, never brought into Studio, a Demo event).
Nobody else is invited or emailed: the prospect's organizer only hears about Attnd from a person.

Sources (Nov 30, 2026): the prospect's website by default, or another URL (`source_url`), pasted text
(`source_text`), or the prospect's own fields (`from_prospect_fields`: name, dates, city, venue, organizer, summary,
website; never the staff notes or sales reasons, which only feed the guard in scrape.internal). When the website can't be read (a site that refuses the crawler), the import falls back to the
prospect's fields by itself (`facts`, kept on the job as `result.fallback_text`). The prospect's start / end date are
the next edition: the AI is told so, and the new event and its schedule are moved to them afterwards
(`align_dates`), so a website still showing last year never leaves the test event in the past.

Dates (Dec 1, 2026): every path that imports a prospect (create_test_event(s), replace, restart_import, the console's
Retry, the website fallback) ends in `align_job_dates` and builds its instructions from the prospect's current dates.
Without prospect dates nothing is invented: a source with no date leaves the event `dates_unknown` (off nearby search
and the home page), and a source showing a past edition is kept as it is, with a note saying so ("source dates are
from 2023: set the prospect's next date and run align_test_event_dates").

Estimated dates (Dec 5, 2026): the prospect's dates are often a guess (annual, usually late October). When the import
uses them and no page it read announced them, the event keeps them (a close guess beats none) but nothing states them
as fact: attendee text says "2027 dates aren't announced yet; usually late October." (scrape.dates.unannounce; the
"usually" comes from the past edition's month, never from the guessed days), and the job's result
(`dates_estimated`), its notes, the staff job page and the event's overview status line say "Dates not announced yet
(estimated)". The API has no such field: the apps show the dates, and the description says they are not announced.

Recurring events (Dec 13, 2026, Third Thursday): a source that states a rhythm ("every other month", "the third
Thursday", scrape.edition) gives a prospect without dates an estimated next date after the last edition shown
(`infer_dates`), marked like any guess; the line says the rhythm ("it runs every other month, on the third
Thursday"), "usually <month>" only for an annual event; and an edition's lineup (the artists each venue hosted)
leaves the places' descriptions when the event is moved off that edition, kept labelled with its date
(`label_lineup`)."""

import json
from datetime import datetime, timedelta

from django.db import transaction

from prospects.models import Prospect, ProspectActivity
from scrape import jobs
from scrape.models import IngestJob

INSTRUCTIONS = ('This is an internal test copy for Attnd staff. Import the event as it is published; '
                'do not add contact details of people.')
FACTS_HEADER = 'About this event (public facts Attnd collected)'
FACTS_NOTE = (f'"{FACTS_HEADER}" lists public facts about the event (name, dates, place, what happens): use it for '
              'those facts only.')
MAX_TEXT = 50000


class CannotCreate(ValueError):
    pass


def active_job(prospect):
    job = prospect.ingest_job
    return job if job and job.status in (IngestJob.QUEUED, IngestJob.RUNNING) else None


def _day(d):
    return f'{d:%A, %B} {d.day}, {d.year}'


def instructions(prospect):
    """The import's instructions: the standard ones plus, with the prospect's dates, the next edition's dates."""
    parts = [INSTRUCTIONS, FACTS_NOTE]
    if prospect.start_date:
        span = _day(prospect.start_date) + (f' to {_day(prospect.end_date)}' if prospect.end_date and
                                            prospect.end_date != prospect.start_date else '')
        parts.append(f'Attnd\'s records estimate the next edition of this event at {span}. Give the dates the '
                     'sources show (Attnd moves a past edition\'s schedule to the next edition\'s days itself and '
                     'marks it), set edition.year_shown, and when the sources announce the next edition on other '
                     'dates, give those in edition.next_start_date / next_end_date. Never write Attnd\'s estimate '
                     'in attendee text: only dates a source announces.')
    return '\n'.join(parts)


def facts(prospect):
    """The prospect's public fields as a short text the import can read when there is no website to read: never the
    staff notes or the sales reasons (round 2: they came back in attendees' FAQ), which go to the import only as
    `hints['internal']`, for the guard that keeps them out (scrape.internal)."""
    dates = ''
    if prospect.start_date:
        dates = _day(prospect.start_date) + (f' to {_day(prospect.end_date)}' if prospect.end_date and
                                             prospect.end_date != prospect.start_date else '')
    rows = [('Name', prospect.name), ('Organizer', prospect.organizer), ('Dates (next edition, estimated)', dates),
            ('City', prospect.city), ('Venue or area', prospect.venue), ('Website', prospect.primary_url or ''),
            ('Summary', prospect.summary)]
    lines = [f'{label}: {str(value).strip()}' for label, value in rows if str(value or '').strip()]
    return FACTS_HEADER + '\n' + '\n'.join(lines)


def internal_text(prospect):
    """What staff wrote about the prospect for themselves (notes, sales reasons): never attendee content."""
    return [t for t in [prospect.notes or '', *(prospect.fit_reasons or [])] if isinstance(t, str) and t.strip()]


def event_facts(event):
    """A prospect's test event: the prospect's own details as text (`facts`), the fallback for Fill in details when the
    event's pages give nothing; '' for any other event."""
    if not event.testing_only:
        return ''
    prospect = Prospect.objects.filter(event=event).first()
    return facts(prospect) if prospect else ''


def _enough_facts(prospect):
    return bool(prospect.start_date or prospect.city or prospect.venue or prospect.summary.strip())


def inputs(prospect, source_url='', source_text='', from_prospect_fields=False):
    """(urls, text, result) for a prospect's import. Raises CannotCreate when there is nothing to read."""
    source_url = (source_url or '').strip()
    if source_url and not source_url.startswith(('http://', 'https://')):
        raise CannotCreate('source_url must start with http:// or https://.')
    text = (source_text or '').strip()[:MAX_TEXT]
    if from_prospect_fields:
        urls = []
    elif source_url:
        urls = [source_url]
    else:
        urls = [u for u in prospect.urls if isinstance(u, str) and u.startswith(('http://', 'https://'))][:3]
    use_facts = from_prospect_fields or (not urls and not text)
    if use_facts and not text and not _enough_facts(prospect):
        raise CannotCreate(f'{prospect.name} has no website and too few details (dates, city, venue or summary) '
                           'to import from. Add some with edit_prospect, or pass source_text.')
    if use_facts:
        text = '\n\n'.join(filter(None, [text, facts(prospect)]))
    result = {} if use_facts else {'fallback_text': facts(prospect)}
    result['hints'] = hints(prospect, urls)
    return urls, text, result


def hints(prospect, urls=()):
    """What the import knows about the event before reading anything (scrape.service.scrape_event `hints`): its name
    and city (to recognise its own site from a city or tourism page, and with every geocoding query), the next
    edition's `start` / `end` (another site's page must name them; files of older editions are skipped), its venue, the
    prospect's other links to try when the given ones give nothing, the staff's internal text (`internal`: kept
    out of attendee fields by scrape.internal) and how many items its last import found (`previous_items`)."""
    others = [u for u in prospect.urls if isinstance(u, str) and u.startswith(('http://', 'https://'))
              and u not in urls][:5]
    return {k: v for k, v in (('name', prospect.name), ('city', (prospect.city or '').strip()),
                               ('start', prospect.start_date.isoformat() if prospect.start_date else ''),
                               ('end', prospect.end_date.isoformat() if prospect.end_date else ''),
                               ('venue', (prospect.venue or '').strip()), ('fallback_urls', others),
                               ('internal', internal_text(prospect)), ('previous_items', previous_items(prospect)))
            if v}


def previous_items(prospect):
    """Schedule items of the prospect's current test event: an import that finds far fewer reads the schedule
    again (scrape.service.retry_schedule)."""
    return prospect.event.scheduleditem_set.count() if prospect.event_id else 0


def _describe(urls, text, result):
    from_facts = 'fallback_text' not in result
    pasted = bool(text) and not text.startswith((FACTS_HEADER, "About this event (Attnd's records)"))
    parts = [', '.join(urls) if urls else '', 'pasted text' if pasted else '',
             "the prospect's details" if from_facts else '']
    return 'from ' + ' and '.join(p for p in parts if p)


def create_test_event(prospect, user, timezone_name='America/Chicago', *, source_url='', source_text='',
                      from_prospect_fields=False, replace=False):
    """Queue the AI import for one prospect. Returns the IngestJob; raises CannotCreate with the reason.
    `replace`: import again for a prospect that has a test event (the new event takes over its join code when done,
    the old one is archived); refused once handed over."""
    replaces = None
    if prospect.event_id:
        if not replace:
            raise CannotCreate(f'{prospect.name} already has a test event (pass replace to import it again).')
        if prospect.handed_over_at or prospect.status in (Prospect.CLAIMED, Prospect.WON) \
                or not prospect.event.testing_only:
            raise CannotCreate(f'{prospect.name}\'s test event was handed over: it is the organizer\'s now.')
        replaces = prospect.event_id
    if active_job(prospect):
        raise CannotCreate(f'{prospect.name} is already being imported (restart_import starts it again).')
    urls, text, result = inputs(prospect, source_url, source_text, from_prospect_fields)
    if replaces:
        result['replaces_event_id'] = replaces
    with transaction.atomic():
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, trigger=IngestJob.TRIGGER_PROSPECT,
                                       created_by=user, urls=urls, text=text, timezone=timezone_name,
                                       instructions=instructions(prospect), testing_only=True, studio_import=False,
                                       result=result)
        prospect.ingest_job = job
        prospect.save(update_fields=['ingest_job', 'updated_at'])
        ProspectActivity.objects.create(
            prospect=prospect, user=user,
            text=f'Test event import started {_describe(urls, text, result)}'
                 + (' (replaces the current test event)' if replaces else ''))
        jobs.enqueue(job)
    return job


def unread_before(prospect, job):
    """Said when an import starts (the console's and MCP's answer): the prospect's last import couldn't read the same
    website, so this one may be built from the prospect's details only. '' otherwise."""
    from scrape.crawler import _host
    hosts = {_host(u) for u in job.urls or []}
    last = IngestJob.objects.filter(kind=IngestJob.KIND_CREATE, trigger=IngestJob.TRIGGER_PROSPECT,
                                    status=IngestJob.DONE, result__hints__name=prospect.name).exclude(pk=job.pk) \
        .order_by('-created_at').first()
    unread = ((last.result or {}).get('unread') or '') if last else ''
    if not unread or not hosts or not any(h and h in unread for h in hosts):
        return ''
    return (f'Its last import said: “{unread}” If the website still gives nothing, this one is built the same way '
            'and its job says so first.')


def restart(job, user, *, source_url='', source_text='', from_prospect_fields=False):
    """restart_import for a prospect's import: the same prospect, new sources when given (else the job's own)."""
    prospect = Prospect.objects.filter(ingest_job=job).first()
    if prospect is None:
        return jobs.restart(job, user)
    if not (source_url or source_text or from_prospect_fields):
        # The same sources, but the prospect's current dates (they may have been set since the first try).
        return jobs.restart(job, user, instructions=instructions(prospect))
    urls, text, result = inputs(prospect, source_url, source_text, from_prospect_fields)
    if 'replaces_event_id' in (job.result or {}):
        result['replaces_event_id'] = job.result['replaces_event_id']
    again = jobs.restart(job, user, urls=urls, text=text, instructions=instructions(prospect), result=result)
    ProspectActivity.objects.create(prospect=prospect, user=user,
                                    text=f'Test event import started again {_describe(urls, text, result)}')
    return again


# --- Dates ------------------------------------------------------------------------------------------------------

def _shift(value, tz, days):
    """The same wall-clock time `days` later in the event's time zone."""
    if value is None:
        return None
    local = value.astimezone(tz).replace(tzinfo=None) + timedelta(days=days)
    return local.replace(tzinfo=tz)


def _end_on(start, end, tz, start_date, end_date, last_item=None):
    """The end the event should have on the next edition (`start` / `end` already moved there): the prospect's end
    day at the source's closing time (else 23:59). Without the prospect's end day the source's span is kept, and
    with no end at all the end is the last schedule item's day (`last_item`), else it stays open (a season whose end
    nobody gives isn't made one day long). A 00:00 end is a date-only end: the end of that day. None when the
    current end is already right."""
    last = end_date if end_date and end_date >= start_date else None
    current = end.astimezone(tz) if end else None
    if current is not None and (current.hour, current.minute) == (0, 0) and current.date() > start_date:
        current = current.replace(hour=23, minute=59)  # "to May 3" ended the event at the start of May 3
        if last is None:
            return current
    if last is None:
        # No end day from the prospect: the source's end stands unless the schedule runs past it (a season whose
        # end nobody gives, Christmas Capital: items to Dec 7 under a one-day end).
        if last_item is None or last_item <= max(start_date, current.date() if current is not None else start_date):
            return None
        last = last_item
    if current is not None and current.date() == last:
        return None
    hour, minute = (current.hour, current.minute) if current is not None else (23, 59)
    new = datetime(last.year, last.month, last.day, hour, minute, tzinfo=tz)
    return new if new > start else datetime(last.year, last.month, last.day, 23, 59, tzinfo=tz)


def open_with_first_item(event):
    """A start at 00:00 (the sources gave the day, not the hour) opens with the earliest timed item on that day, once
    the schedule is on the event's days (Red Steagall and Day of the Dead round 4: 00:00, not noon or the 11:00
    gates). Returns the new start, or None when it stands."""
    from attnd.zones import tz_or_utc
    from scrape.diff import TIME_TBC
    tz = tz_or_utc(event.timezone)
    start = event.start_time.astimezone(tz) if event.start_time else None
    if start is None or event.dates_unknown or (start.hour, start.minute) != (0, 0):
        return None
    first = sorted(i.start_time.astimezone(tz) for i in event.scheduleditem_set.all()
                   if i.start_time and i.start_time.astimezone(tz).date() == start.date()
                   and (i.start_time.astimezone(tz).hour, i.start_time.astimezone(tz).minute) != (0, 0)
                   and TIME_TBC not in (i.description or ''))
    if not first or (event.end_time and first[0] >= event.end_time):
        return None
    event.start_time = first[0]
    event.save(update_fields=['start_time'])
    return first[0]


def week_shift(days):
    """The schedule's shift for an event moved `days`: whole weeks (364 days for a year), so a Friday night set stays
    on a Friday (Red Steagall's 2026 Friday rodeo landed on a Saturday in round 2); a shift under a week is kept."""
    return round(days / 7) * 7 if abs(days) >= 7 else days


def align_dates(event, start_date, end_date=None):
    """Move the event and its schedule items so the event starts on `start_date` (the event's time zone, times of
    day kept), and end it on `end_date` (at the source's closing time, else 23:59) when its end is missing or on
    another day (about 11 of 21 imports had no end, Dec 4, 2026). The items move by whole weeks (`week_shift`) and
    one that lands outside the new days is marked (`event.outside`: how many). Row by row, so a console request's
    History and Undo record it. An event imported without any date (`dates_unknown`) gets the prospect's dates as
    they are (start at 00:00, end at 23:59 of `end_date`, or of the start day) and is no longer date-unknown. Returns
    the days moved (0 = none; check `dates_unknown` before, and `event.end_set` for an end that was set)."""
    from events.content import batch_changes
    from attnd.zones import tz_or_utc
    event.end_set, event.outside = False, 0
    if not start_date or not event.start_time:
        return 0
    tz = tz_or_utc(event.timezone)
    days = (start_date - event.start_time.astimezone(tz).date()).days
    item_days = week_shift(days)
    start, end = _shift(event.start_time, tz, days), _shift(event.end_time, tz, days)
    items = list(event.scheduleditem_set.all())
    if days != item_days and any(i.start_time == event.start_time for i in items):
        # The start was the first item's (Day of the Dead: a Thursday preview at 19:00), and that item moved by whole
        # weeks onto another day: the event opens with the earliest item on its new first day.
        first_day = sorted(t for t in (_shift(i.start_time, tz, item_days) for i in items if i.start_time)
                           if t.date() == start_date)
        if first_day and (end is None or first_day[0] < end):
            start = first_day[0]
    if event.dates_unknown:
        last = end_date if end_date and end_date >= start_date else start_date
        end = datetime(last.year, last.month, last.day, 23, 59, tzinfo=tz)
    else:
        moved = [_shift(i.start_time, tz, item_days).date() for i in items if i.start_time]
        later = _end_on(start, end, tz, start_date, end_date, max(moved) if moved else None)
        if later is not None:
            end, event.end_set = later, True
    if not days and not event.dates_unknown and not event.end_set:
        return 0
    with transaction.atomic(), batch_changes(event):
        event.start_time, event.end_time = start, end
        fields = ['start_time', 'end_time']
        if event.dates_unknown:
            event.dates_unknown = False
            fields.append('dates_unknown')
        event.save(update_fields=fields)
        if days:
            first, last = start.date(), (end or start).astimezone(tz).date()
            for item in items:
                item.start_time = _shift(item.start_time, tz, item_days)
                item.end_time = _shift(item.end_time, tz, item_days)
                fields = ['start_time', 'end_time']
                day = item.start_time.astimezone(tz).date() if item.start_time else None
                if day and end is not None and not first <= day <= last and OUTSIDE not in item.description:
                    item.description = f'{OUTSIDE} {item.description}'.strip()[:1024]
                    fields.append('description')
                    event.outside += 1
                item.save(update_fields=fields)
    return days


OUTSIDE = 'Moved from a past edition onto a day outside the next edition’s dates: check it.'


def carry_items_over(event, today=None):
    """Schedule items of a past edition under an event dated to the next one (Art in the Square: the site shows
    April 2027, its stage PDF the 2026 sets; Mayfest's schedule-only retry kept 2026's dates): moved by whole weeks
    onto the event's edition and returned as (items, their year), for mark_carried_over. Items within ~4 months of
    the event are its own and stay. A schedule two or more editions old that gives no times (Thin Line's 2024 grid)
    says nothing about the next edition: it is deleted and returned as ([], year) with `event.dropped_old` set."""
    from attnd.zones import tz_or_utc
    from django.utils import timezone
    from scrape.diff import TIME_TBC
    tz = tz_or_utc(event.timezone)
    event.dropped_old = 0
    begins = event.start_time.astimezone(tz).date()
    if event.dates_unknown or begins < (today or timezone.localdate()):
        return [], None
    old = [i for i in event.scheduleditem_set.all()
           if i.start_time and (begins - i.start_time.astimezone(tz).date()).days > 120]
    if not old:
        return [], None
    earliest = min(i.start_time.astimezone(tz).date() for i in old)
    from events.content import batch_changes
    if begins.year - earliest.year >= 2 and all(TIME_TBC in (i.description or '') for i in old):
        with transaction.atomic(), batch_changes(event):
            for item in old:
                item.delete()
        event.dropped_old = len(old)
        return [], earliest.year
    shift = week_shift((begins - earliest).days)
    with transaction.atomic(), batch_changes(event):
        for item in old:
            item.start_time = _shift(item.start_time, tz, shift)
            item.end_time = _shift(item.end_time, tz, shift)
            item.save(update_fields=['start_time', 'end_time'])
    return old, earliest.year


def moved_text(days, start_date):
    if not days:
        return f'Set the event\'s dates to the next edition\'s ({_day(start_date)}, from the prospect).'
    when = 'later' if days > 0 else 'earlier'
    return (f'Moved the event and its schedule {abs(days)} day{"s" if abs(days) != 1 else ""} {when} to the next '
            f'edition\'s dates ({_day(start_date)}, from the prospect).')


def dates_warning(event, now=None):
    """Without the prospect's dates: what the import's dates are worth ('' when they look current)."""
    from django.utils import timezone
    from attnd.zones import tz_or_utc
    if event.dates_unknown:
        return ("The sources give no date: the event's dates are unknown, so it stays off the home page. Set the "
                "prospect's next date (edit_prospect start_date / end_date) and run align_test_event_dates.")
    now = now or timezone.now()
    if (event.end_time or event.start_time) < now:
        year = event.start_time.astimezone(tz_or_utc(event.timezone)).year
        return (f'The source dates are from {year} (a past edition): set the prospect\'s next date (edit_prospect '
                'start_date / end_date) and run align_test_event_dates.')
    return ''


def _date(value):
    from django.utils.dateparse import parse_date
    try:
        return parse_date(str(value or '')[:10])
    except ValueError:  # Not logged: a malformed date from the model is no date
        return None


def site_edition(data, today=None):
    """What the website says about the next edition (the extraction's `edition`): ('announced', start, end),
    ('paused' | 'cancelled', None, None) or (None, None, None). Announced dates count only in the future and with a
    quote from the sources."""
    from django.utils import timezone
    edition = (data or {}).get('edition') or {}
    status = edition.get('next_status')
    if status in ('paused', 'cancelled'):
        return status, None, None
    start, end = _date(edition.get('next_start_date')), _date(edition.get('next_end_date'))
    today = today or timezone.localdate()
    if status == 'announced' and start and start > today and str(edition.get('evidence') or '').strip():
        return 'announced', start, (end if end and end >= start else None)
    return None, None, None


def _use_site_dates(prospect, job, start, end):
    """The website announces the next edition on other dates than the prospect's: the site wins, the prospect is
    updated and says so in its activity. Returns the note."""
    was = (_day(prospect.start_date) + (f' to {_day(prospect.end_date)}' if prospect.end_date else '')) \
        if prospect.start_date else 'no dates'
    prospect.start_date, prospect.end_date = start, end
    prospect.save(update_fields=['start_date', 'end_date', 'updated_at'])
    now = _day(start) + (f' to {_day(end)}' if end and end != start else '')
    ProspectActivity.objects.create(prospect=prospect, user=job.created_by,
                                    text=f'Dates set from the website\'s announced next edition: {now} (was {was})')
    return f'The website announces the next edition for {now}: used those dates and updated the prospect (was {was}).'


def rewrite_text(event, first, last, shift, old_year, new_year):
    """The past edition's dates in the event's attendee text, moved with it (scrape.dates): the name (its year too),
    the description and context (the opening-hours FAQ), places' and items' text. Only the event's own dates move:
    a past-tense sentence about the source edition keeps its date, and elsewhere a year changes only right after the
    event's name ("2026 gala honorees" stays, round 3). Returns how many rows changed."""
    from events.content import batch_changes
    from scrape.dates import rewrite
    year = (old_year, new_year) if old_year and new_year and old_year < new_year else (None, None)
    changed = 0
    name = event.name
    with transaction.atomic(), batch_changes(event):
        fields = []
        for f in ('name', 'description', 'context'):
            new = rewrite(getattr(event, f), first, last, shift, *year, name=True if f == 'name' else name)
            if new != getattr(event, f):
                setattr(event, f, new)
                fields.append(f)
        if fields:
            event.save(update_fields=fields)
            changed += 1
        rows = [(loc, ('description', 'snippet', 'context')) for loc in event.location_set.all()] + \
            [(item, ('description', 'context')) for item in event.scheduleditem_set.all()]
        for row, names in rows:
            fields = []
            for f in names:
                # Item text keeps its year (it is the carried-over schedule's), its dates move with it.
                new = rewrite(getattr(row, f), first, last, shift, *(year if row.__class__.__name__ == 'Location'
                                                                    else (None, None)), name=name)
                if new != getattr(row, f):
                    setattr(row, f, new)
                    fields.append(f)
            if fields:
                row.save(update_fields=fields)
                changed += 1
    return changed


def _dates_from_event(prospect, job, event):
    """A prospect without dates whose import found a current edition: the prospect takes the event's dates (said in
    its activity). Returns the note ('' when nothing was set)."""
    from django.utils import timezone
    from attnd.zones import tz_or_utc
    if prospect.start_date or event.dates_unknown or (event.end_time or event.start_time) < timezone.now():
        return ''
    tz = tz_or_utc(event.timezone)
    start = event.start_time.astimezone(tz).date()
    end = event.end_time.astimezone(tz).date() if event.end_time else None
    prospect.start_date, prospect.end_date = start, end if end and end >= start else None
    prospect.save(update_fields=['start_date', 'end_date', 'updated_at'])
    span = _day(start) + (f' to {_day(end)}' if end and end != start else '')
    ProspectActivity.objects.create(prospect=prospect, user=job.created_by,
                                    text=f'Dates set from the website: {span} (the prospect had none)')
    return f'The prospect had no dates: set them from the website ({span}).'


def mark_carried_over(event, year_shown, year_next, items=None, when=''):
    """A past edition's schedule moved onto the next edition's days: each item (or just `items`) says so ("From the
    2026 schedule; the 2027 lineup isn't out yet"; a recurring event's one-day edition by its date, `when`: "From the
    November 19, 2026 edition", round 6). The event's description stays as written: the job's note says it
    (round 3: the label was pasted into the description)."""
    from events.content import batch_changes
    label = (f'From the {when} edition; the next edition\'s lineup isn\'t out yet.' if when else
             f'From the {year_shown} schedule; the {year_next} lineup isn\'t out yet.')
    items = list(event.scheduleditem_set.all()) if items is None else items
    if not items:
        return 0
    with transaction.atomic(), batch_changes(event):
        for item in items:
            if label not in item.description:
                item.description = f'{label} {item.description}'.strip()[:1024]
                item.save(update_fields=['description'])
    return len(items)


def align_job_dates(job, event, data=None):
    """After a prospect's import: the next edition's dates win over the edition the website showed. They are the
    website's own announced next-edition dates when they differ from the prospect's (Food + Wine: site Apr 1-4,
    prospect Apr 8-11), else the prospect's. A past edition's schedule moved onto them is marked as carried over;
    a website saying the next edition is paused or cancelled is said. Without any dates nothing is moved or
    invented, unless the sources state a rhythm that places the next edition (`infer_dates`: Third Thursday, round
    6); else a past or unknown date is said instead. Returns the note ('' = nothing to say)."""
    from attnd.zones import tz_or_utc
    from scrape.edition import edition_when
    prospect = Prospect.objects.filter(ingest_job=job).first()
    if prospect is None:
        return ''
    notes = []
    status, site_start, site_end = site_edition(data)
    if status in ('paused', 'cancelled'):
        # Never dated to an edition that isn't happening (ArtsGoggle 2027 is paused): the event keeps the edition the
        # website shows, and nothing is rolled forward.
        shown = event.start_time.astimezone(tz_or_utc(event.timezone)).year
        return (f'The website says the next edition is {status}: the event keeps the {shown} edition\'s dates '
                '(not moved to the prospect\'s). Check before pitching.')
    if status == 'announced' and (site_start != prospect.start_date or
                                  (site_end and site_end != (prospect.end_date or prospect.start_date))):
        notes.append(_use_site_dates(prospect, job, site_start, site_end))
    rule = recurrence(data, prospect)
    if not prospect.start_date and status != 'announced':
        notes.append(infer_dates(prospect, job, event, rule))
    if not prospect.start_date:
        notes.append(_carry_note(event))
        set_note = _dates_from_event(prospect, job, event)
        return ' '.join(filter(None, notes + [set_note or dates_warning(event)]))
    unknown = event.dates_unknown
    tz = tz_or_utc(event.timezone)
    shown_year = (data or {}).get('edition', {}).get('year_shown') if isinstance((data or {}).get('edition'), dict) \
        else None
    from_facts = bool((data or {}).get('_from_facts')) or (not job.urls and (job.text or '').startswith(FACTS_HEADER))
    before_year = event.start_time.astimezone(tz).year
    old_first = event.start_time.astimezone(tz).date()
    old_last = (event.end_time or event.start_time).astimezone(tz).date()
    days = align_dates(event, prospect.start_date, prospect.end_date)
    if days or unknown:
        notes.append(moved_text(0 if unknown else days, prospect.start_date))
    if days and not unknown:
        # Before the dates are unannounced: a sentence naming the old edition's artist with its date goes whole.
        notes.append(label_lineup(event, data, old_first, max(old_last, old_first)))
    if status != 'announced' and (days or unknown or from_facts):
        # The prospect's guess, and no page read announced it: kept, but never said as fact (round 5).
        notes.append(mark_estimated(event, prospect, None if unknown or from_facts and not days else
                                    (old_first, max(old_last, old_first)), rule=rule))
    if days and not unknown:
        if rewrite_text(event, old_first, max(old_last, old_first), week_shift(days), before_year,
                        prospect.start_date.year):
            notes.append('The event\'s own dates in its name, description, FAQ and place details moved with it '
                         '(past-tense facts about the source edition keep theirs).')
    if getattr(event, 'outside', 0):
        notes.append(f'{event.outside} schedule item{"s" if event.outside != 1 else ""} landed outside the next '
                     'edition\'s days and are marked to check.')
    if getattr(event, 'end_set', False):
        notes.append(f'Set the end to {_day(event.end_time.astimezone(tz).date())} (the next edition\'s last day).')
    past = shown_year if isinstance(shown_year, int) else (before_year if abs(days) >= 300 else None)
    if past and not unknown and past < prospect.start_date.year and days:
        # A recurring event's editions share a year: its one-day edition is named by its date (Third Thursday).
        when = edition_when(old_first, old_last) if rule and not rule.annual and old_first == old_last else ''
        if mark_carried_over(event, past, prospect.start_date.year, when=when):
            notes.append(f'The schedule is the {past} edition\'s, moved onto the next edition\'s days and marked '
                         'as carried over.')
    elif not unknown:
        notes.append(_carry_note(event))  # a schedule-only retry or a stage PDF still on a past edition's days
    opened = open_with_first_item(event)
    if opened:
        notes.append(f'The event opens with its first item on its first day ({opened:%H:%M}), not at midnight.')
    return ' '.join(filter(None, notes))


def _today():
    from django.utils import timezone
    return timezone.localdate()


def recurrence(data, prospect):
    """The event's rhythm (scrape.edition.Rule): the extraction's `edition.recurrence`, completed from its name and
    description and the prospect's name and summary."""
    from scrape import edition
    return edition.of(data, prospect.name, prospect.summary)


def infer_dates(prospect, job, event, rule, today=None):
    """A prospect without dates whose sources state a rhythm (Third Thursday: "every-other-month", its name) and show
    a past edition (or none, for a weekly or monthly rhythm): the next likely date after the last edition becomes the
    prospect's (said in its activity), so align_job_dates moves the event onto it and marks it estimated. Returns the
    note ('' when the rhythm can't place one)."""
    from attnd.zones import tz_or_utc
    from scrape import edition
    today = today or _today()
    last = None
    if not event.dates_unknown and event.start_time:
        last = event.start_time.astimezone(tz_or_utc(event.timezone)).date()
        if last >= today:
            return ''  # the source's own edition is still to come: those are the dates
    found = edition.next_after(rule, last, today)
    if found is None:
        return ''
    prospect.start_date, prospect.end_date = found, found
    prospect.save(update_fields=['start_date', 'end_date', 'updated_at'])
    after = f' after the last edition ({_day(last)})' if last else ''
    ProspectActivity.objects.create(prospect=prospect, user=job.created_by,
                                    text=f'Dates estimated from the website\'s rhythm ({rule.describe()}){after}: '
                                         f'{_day(found)} (no date is announced)')
    return (f'No next date is announced: estimated {_day(found)} from the website\'s rhythm ({rule.describe()})'
            f'{after}, and set it as the prospect\'s dates.')


def label_lineup(event, data, first, last):
    """The event was moved off the edition its sources showed (`first`..`last`): each place's lineup at that edition
    (the extraction's `edition_lineup`, matched by name) leaves its snippet, description and context, and is kept in
    its context labelled with the edition ("Hosted at the November 19, 2026 edition: artist Enchanted Cottage.").
    Returns the job's note ('' when no place had a lineup)."""
    from events.content import batch_changes
    from scrape import edition
    from scrape.diff import norm
    lineups = {norm(loc.get('name')): loc.get('edition_lineup') for loc in (data or {}).get('locations') or []
               if isinstance(loc, dict) and loc.get('edition_lineup')}
    if not lineups:
        return ''
    when = edition.edition_when(first, last)
    changed = 0
    with transaction.atomic(), batch_changes(event):
        for loc in event.location_set.all():
            lineup = lineups.get(norm(loc.name))
            if not lineup:
                continue
            fields = []
            for f in ('snippet', 'description'):
                new = edition.strip_lineup(getattr(loc, f), lineup, loc.name)
                if f == 'description' and not new and getattr(loc, f):
                    new = loc.snippet  # a description that only named the artist: the place's snippet (dev event 307)
                if new != getattr(loc, f):
                    setattr(loc, f, new)
                    fields.append(f)
            ctx = dict(loc.context or {})
            about = edition.strip_lineup(ctx.get('about') or '', lineup, loc.name)
            line = edition.lineup_line(lineup, when, loc.name)
            if line and line not in about:
                about = f'{about} {line}'.strip()
            if about != (ctx.get('about') or ''):
                ctx['about'] = about[:2000]
                loc.context = ctx
                fields.append('context')
            if fields:
                loc.save(update_fields=fields)
                changed += 1
    if not changed:
        return ''
    return (f'{changed} place{"s" if changed != 1 else ""} named who {"they" if changed != 1 else "it"} hosted at the '
            f'{when} edition: moved into {"their" if changed != 1 else "its"} details, labelled with that edition.')


ESTIMATED = 'Dates not announced yet (estimated)'


def estimated_label(estimate):
    """'Dates not announced yet (estimated): Friday, October 22, 2027 to Sunday, October 24, 2027; usually late
    October.' from a job's `dates_estimated`."""
    from datetime import date
    start, end = date.fromisoformat(estimate['start']), date.fromisoformat(estimate.get('end') or estimate['start'])
    span = _day(start) + (f' to {_day(end)}' if end != start else '')
    if estimate.get('recurrence'):
        return f'{ESTIMATED}: {span}; {estimate["recurrence"]}.'
    return f'{ESTIMATED}: {span}' + (f'; usually {estimate["usually"]}.' if estimate.get('usually') else '.')


def mark_estimated(event, prospect, past=None, rule=None):
    """The event is on the prospect's guessed dates and no page announced them: its attendee text never says them as
    fact (a present-tense sentence giving the past edition's dates, `past` = (first, last), or the guessed ones
    becomes "2027 dates aren't announced yet; usually late October.", and the description ends with that line), and
    `event.dates_estimated` is what scrape.jobs keeps in the job's result. The "usually" is the past edition's part of
    its month, never the guessed days', and only for an annual event: a recurring one (`rule`, scrape.edition) says
    its rhythm ("it runs every other month, on the third Thursday"). Returns the job's note."""
    from events.content import batch_changes
    from scrape.dates import GUESS_WINDOW, WINDOW, not_announced, unannounce, usually
    start, end = prospect.start_date, prospect.end_date if prospect.end_date and \
        prospect.end_date >= prospect.start_date else prospect.start_date
    runs = rule.describe() if rule and not rule.annual and rule.weekday is not None else ''
    usual = usually(past[0]) if past and past[0] < start and not runs else ''
    line = not_announced(start.year, usual, runs)
    windows = [(start, end, GUESS_WINDOW)] + ([(past[0], past[1], WINDOW)] if past else [])
    with transaction.atomic(), batch_changes(event):
        fields = []
        description = unannounce(event.description, windows, line)
        if line not in (description or ''):
            description = f'{(description or "").strip()} {line}'.strip()
        context = _context_once(event.context, windows, line)
        for f, new in (('description', description), ('context', context)):
            if new != getattr(event, f):
                setattr(event, f, new)
                fields.append(f)
        if fields:
            event.save(update_fields=fields)
        for loc in event.location_set.all():
            changed = []
            for f in ('description', 'snippet', 'context'):
                # The line is the event's, said once (its description and context): a place's sentence giving the
                # dates just goes (Third Thursday had it in all 26 places' details, round 6).
                new = unannounce(getattr(loc, f), windows, '')
                if new != getattr(loc, f):
                    setattr(loc, f, new)
                    changed.append(f)
            if changed:
                loc.save(update_fields=changed)
    event.dates_estimated = {'start': start.isoformat(), 'end': end.isoformat(), 'usually': usual, 'line': line,
                             **({'recurrence': runs} if runs else {})}
    label = estimated_label(event.dates_estimated)
    event.dates_estimated['label'] = label
    return (f'{label} These are the prospect\'s dates: no page the import read announces the {start.year} edition, so '
            f'attendee text says “{line}”')


def _context_once(context, windows, line):
    """The event's assistant context without the guessed or past dates said as fact, and the line once: in `about`
    (a FAQ answer that said only the dates goes with its question)."""
    from scrape.dates import unannounce
    if not isinstance(context, dict) or not context:
        return context
    out = unannounce(context, windows, '')
    if isinstance(out.get('faq'), list):
        out['faq'] = [row for row in out['faq'] if not isinstance(row, dict) or str(row.get('a') or '').strip()]
    if line not in json.dumps(out, ensure_ascii=False):
        out['about'] = f'{str(out.get("about") or "").strip()} {line}'.strip()
    return out


def _carry_note(event):
    """carry_items_over + mark_carried_over, said as a note ('' when no item was a past edition's)."""
    from attnd.zones import tz_or_utc
    carried, year = carry_items_over(event)
    if getattr(event, 'dropped_old', 0):
        n = event.dropped_old
        return (f'Left out {n} schedule item{"s" if n != 1 else ""} from the {year} edition: two editions old and '
                'without times, they say nothing about the next one.')
    if not carried:
        return ''
    begins = event.start_time.astimezone(tz_or_utc(event.timezone)).date()
    mark_carried_over(event, year, begins.year, carried)
    return (f'{len(carried)} schedule item{"s" if len(carried) != 1 else ""} from the {year} edition moved onto '
            'this edition\'s days and marked as carried over.')


def align_test_event(prospect, user):
    """align_test_event_dates: move an existing test event to the prospect's dates. Returns the message."""
    event = prospect.event
    if event is None:
        raise CannotCreate(f'{prospect.name} has no test event.')
    if not event.testing_only:
        raise CannotCreate(f'{prospect.name}\'s event was handed over: change its dates with edit_event.')
    if not prospect.start_date:
        raise CannotCreate(f'{prospect.name} has no start date: set it with edit_prospect first.')
    unknown = event.dates_unknown
    days = align_dates(event, prospect.start_date, prospect.end_date)
    if not days and not unknown:
        return f'{event.name} already starts on {_day(prospect.start_date)}.'
    from events import drafts
    if drafts.enabled(event) and drafts.published(event) is not None:
        drafts.publish(event, user)  # a testing-only copy: Attnd's own fix goes straight to the phones
    text = moved_text(0 if unknown else days, prospect.start_date)
    ProspectActivity.objects.create(prospect=prospect, user=user, text=text)
    return text


# --- When the import is done ------------------------------------------------------------------------------------

def _take_over(old_id, event):
    """A re-import replaced the prospect's test event: the new one takes the old join code (links, QR codes and
    pitch drafts keep working), the old one gets a new code and is archived (not deleted)."""
    from events.models import Event, generate_event_code
    old = Event.objects.filter(pk=old_id, testing_only=True).first()
    if old is None or old.pk == event.pk:
        return
    with transaction.atomic():
        code = old.event_code
        old.event_code = generate_event_code()
        old.status = Event.STATUS_ARCHIVED
        old.save(update_fields=['event_code', 'status'])
        event.event_code = code
        event.save(update_fields=['event_code'])


def follow_restart(sender, job, again, **kwargs):
    """scrape.hooks job_restarted: the prospect that was importing `job` follows its copy `again`."""
    from django.utils import timezone
    Prospect.objects.filter(ingest_job=job).update(ingest_job=again, updated_at=timezone.now())


def _clip(text, n):
    return text if len(text) <= n else text[:n - 1].rstrip() + '…'


def on_test_import_done(sender, job, **kwargs):
    job_finished(job)


def job_finished(job):
    """Called by scrape.jobs when a testing-only import is done: link the event, move the status on."""
    replaces = (job.result or {}).get('replaces_event_id')
    if replaces:
        _take_over(replaces, job.event)
        job.result = {**job.result, 'event_code': job.event.event_code}
        IngestJob.objects.filter(pk=job.pk).update(result=job.result)
    for prospect in Prospect.objects.filter(ingest_job=job):
        prospect.event = job.event
        if prospect.status in (Prospect.NEW, Prospect.REVIEWING):
            prospect.status = Prospect.TEST_EVENT
        prospect.save(update_fields=['event', 'status', 'updated_at'])
        unread = (job.result or {}).get('unread') or ''
        via = ' from the prospect\'s details (the website couldn\'t be read)' \
            if (job.result or {}).get('source') == 'prospect_details' else ''
        note = (job.result or {}).get('dates_note') or ''
        text = ((f'{unread} ' if unread else '') + f'Test event created{via}: {job.event.name} ({job.event.event_code})'
                + (', replacing the previous one' if replaces else '') + (f'. {note}' if note else ''))
        # The activity line holds 512 characters: a long dates note failed it after the link was saved (round 2:
        # "Could not link test event 124 to its prospect", although it was linked).
        ProspectActivity.objects.create(prospect=prospect, user=job.created_by, text=_clip(text, 512))


# --- The attnd.app home page gallery (feature_on_home, owner Dec 1, 2026) -----------------------------------------

MAX_FEATURE_IDS = 100
YES = ('yes', 'on', 'true', '1')


def event_ids(values):
    """Event ids from POST values / tool arguments: ints, digit strings or comma-separated lists; order kept, no
    repeats."""
    out = []
    for value in values if isinstance(values, (list, tuple)) else [values]:
        for part in str(value).replace(' ', ',').split(','):
            if part.strip().isdigit() and int(part) not in out:
                out.append(int(part))
    return out[:MAX_FEATURE_IDS]


def feature_on_home(ids, featured, user):
    """Show (featured=True) or stop showing prospect test events on the attnd.app home page gallery ("Happening
    near …") whatever their start date. Only testing-only events made for a prospect can be featured; each one says
    whether it actually shows now and why not. Returns {'text', 'featured', 'events': [...], 'refused': [...]}."""
    from events.models import Event
    from prospects import gallery
    from prospects.models import ClaimRequest
    found = {e.pk: e for e in Event.objects.filter(pk__in=ids).prefetch_related('prospects')}
    claimed = set(ClaimRequest.objects.filter(event_id__in=ids, status=ClaimRequest.APPROVED)
                  .values_list('event_id', flat=True))
    rows, refused, changed = [], [], 0
    for pk in ids:
        event = found.get(pk)
        if event is None:
            refused.append({'event_id': pk, 'reason': 'no such event'})
            continue
        prospects = list(event.prospects.all())
        test_event = event.testing_only and prospects
        if featured and not test_event:
            refused.append({'event_id': pk, 'code': event.event_code, 'name': event.name, 'reason': (
                'handed over: no longer a test event' if prospects else
                'not a prospect test event: only testing-only events made for a prospect go on the home page')})
            continue
        if not featured and not (test_event or event.home_featured):
            refused.append({'event_id': pk, 'code': event.event_code, 'name': event.name,
                            'reason': 'not a prospect test event (and not featured)'})
            continue
        if event.home_featured != featured:
            event.home_featured = featured
            event.save(update_fields=['home_featured'])
            changed += 1
            for prospect in prospects:
                ProspectActivity.objects.create(
                    prospect=prospect, user=user,
                    text=('Test event featured on the attnd.app home page' if featured else
                          'Test event no longer featured on the attnd.app home page'))
        status = gallery.gallery_status(event, claimed=pk in claimed)
        rows.append({'event_id': pk, 'code': event.event_code, 'name': event.name, 'home_featured': featured,
                     'on_home_page': status['qualifies'], 'why_not': status['why_not']})
    if changed:
        gallery.forget_gallery()
    showing = [r for r in rows if r['on_home_page']]
    hidden = [r for r in rows if not r['on_home_page']]
    if featured:
        parts = [f'Featured {len(rows)} test event(s) on the attnd.app home page ({changed} changed); '
                 f'{len(showing)} show now (to a visitor whose location is known: within '
                 f'{gallery.NEAR_MILES} miles).']
    else:
        parts = [f'{len(rows)} test event(s) no longer featured ({changed} changed); {len(showing)} can still show '
                 f'without it (they start within {gallery.WINDOW_DAYS} days: the {gallery.NEAR_OTHERS} nearest '
                 'show).']
    if featured and hidden:
        parts.append('Not shown: ' + '; '.join(f'{r["name"]} ({", ".join(r["why_not"])})' for r in hidden[:10]) + '.')
    if refused:
        parts.append('Refused: ' + '; '.join(f'{r.get("name") or r["event_id"]} ({r["reason"]})'
                                              for r in refused[:10]) + '.')
    return {'text': ' '.join(parts), 'featured': featured, 'events': rows, 'refused': refused}


# --- The city on a home page card (set_home_card_cities, owner Dec 1, 2026) ---------------------------------------

MAX_CITY_LABELS = 100


def city_labels(value):
    """[(event_id, city)] from the tool's `labels` (a list of {event_id, city}, or that list as JSON text); the last
    one wins for a repeated event; order kept."""
    import json
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    out = {}
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        pk = item.get('event_id')
        if isinstance(pk, str) and pk.strip().isdigit():
            pk = int(pk)
        if not isinstance(pk, int) or isinstance(pk, bool):
            continue
        city = item.get('city')
        out[pk] = ' '.join(str(city).split())[:60] if city is not None else ''
    return list(out.items())[:MAX_CITY_LABELS]


def set_home_card_cities(labels, user):
    """Set (or, with an empty city, clear) the city the attnd.app home page card shows for each event
    (Event.home_city). Only events the gallery can show (prospect test events, showcase events) take one. Each row
    says the label the card shows now and where it comes from. Returns {'text', 'events': [...], 'refused': [...]}."""
    from events.models import Event
    from prospects import gallery
    found = {e.pk: e for e in Event.objects.filter(pk__in=[pk for pk, _ in labels]).prefetch_related('prospects')}
    rows, refused, changed = [], [], 0
    for pk, city in labels:
        event = found.get(pk)
        if event is None:
            refused.append({'event_id': pk, 'reason': 'no such event'})
            continue
        prospects = list(event.prospects.all())
        if city and not ((event.testing_only and prospects) or event.showcase or event.home_featured):
            refused.append({'event_id': pk, 'code': event.event_code, 'name': event.name,
                            'reason': 'not on the home page: only prospect test events and showcase events have a card'})
            continue
        if event.home_city != city:
            event.home_city = city
            event.save(update_fields=['home_city'])
            changed += 1
            for prospect in prospects:
                ProspectActivity.objects.create(
                    prospect=prospect, user=user,
                    text=(f'Home page card city set to “{city}”' if city else 'Home page card city override cleared'))
        label, source = gallery.card_city(event)
        rows.append({'event_id': pk, 'code': event.event_code, 'name': event.name, 'override': city,
                     'city': label, 'city_source': source})
    if changed:
        gallery.forget_gallery()
    parts = [f'{len(rows)} home page card(s) ({changed} changed): '
             + '; '.join(f'{r["name"]} → {r["city"] or "no city"}' for r in rows[:20]) + '.'] if rows else []
    if refused:
        parts.append('Refused: ' + '; '.join(f'{r.get("name") or r["event_id"]} ({r["reason"]})'
                                              for r in refused[:10]) + '.')
    return {'text': ' '.join(parts) or 'Nothing changed.', 'events': rows, 'refused': refused}


# --- Batch unpublish (unpublish_events, owner Dec 14, 2026) -------------------------------------------------------
# "Take the 21 Fort Worth test events off the prod home page with one card instead of 21": unpublish_event for a list,
# one approval for all of them. Exactly what unpublish_event does to each (status back to draft; nothing deleted,
# invoices, content, prospects and home_featured stay), all or nothing for the ones that may be unpublished.

MAX_UNPUBLISH_IDS = 50


def unpublish_plan(ids, user):
    """(ready, refused) for unpublish_events: ready = the events this person may move back to draft now, in the
    given order; refused = [{'event_id', 'code', 'name', 'reason'}] (no such event, not theirs, not published, the
    DEMO event)."""
    from events.apis import demo_event
    from events.models import Event
    found = {e.pk: e for e in Event.objects.filter(pk__in=ids)}
    demo = demo_event()
    ready, refused = [], []
    for pk in ids:
        event = found.get(pk)
        if event is None:
            refused.append({'event_id': pk, 'reason': 'no such event'})
            continue
        row = {'event_id': pk, 'code': event.event_code, 'name': event.name}
        if not event.can_manage_team(user):
            refused.append({**row, 'reason': 'not yours: only its owner and event admins can unpublish it'})
        elif event.status != Event.STATUS_PUBLISHED:
            refused.append({**row, 'reason': f'not published (it is {event.get_status_display().lower()})'})
        elif demo is not None and pk == demo.pk:
            refused.append({**row, 'reason': 'the DEMO event the apps and the home page show: unpublish it on its '
                                             'own (unpublish_event) if you really mean to'})
        else:
            ready.append(event)
    return ready, refused


def refused_text(refused, limit=10):
    return '; '.join(f'{r.get("name") or "event"} ({r["event_id"]}{", " + r["code"] if r.get("code") else ""}): '
                     f'{r["reason"]}' for r in refused[:limit]) + (
        f'; and {len(refused) - limit} more' if len(refused) > limit else '')


def unpublish_check(args, user):
    """Refusal text before the person is asked (registry `check`), or '': no ids, too many, or none that may be
    unpublished."""
    ids = event_ids((args or {}).get('event_ids') or [])
    if not ids:
        return 'Give event_ids: the ids of the published events to move back to draft (list_events shows them).'
    if len(ids) > MAX_UNPUBLISH_IDS:
        return f'At most {MAX_UNPUBLISH_IDS} events in one batch ({len(ids)} given): split the list.'
    ready, refused = unpublish_plan(ids, user)
    if not ready:
        return f'Nothing to unpublish: {refused_text(refused)}.'
    return ''


def unpublish_events(ids, user):
    """Move the published events among `ids` that this person may manage back to draft, all in one transaction (the
    status only, as unpublish_event does: nothing is deleted). Returns {'text', 'unpublished': [...], 'refused':
    [...]}."""
    from diagnostics import log
    from events.models import Event
    with transaction.atomic():
        list(Event.objects.select_for_update().filter(pk__in=ids).values_list('pk', flat=True))  # lock, then decide
        ready, refused = unpublish_plan(ids, user)
        for event in ready:
            event.status = Event.STATUS_DRAFT
            event.save(update_fields=['status'])
    rows = [{'event_id': e.pk, 'code': e.event_code, 'name': e.name, 'status': Event.STATUS_DRAFT} for e in ready]
    if rows:
        from prospects import gallery
        gallery.forget_gallery()  # off the home page now, not after the gallery cache's 2 minutes
        log.info('server.event.unpublished_batch', f'{len(rows)} event(s) moved back to draft in one batch',
                 event_ids=[r['event_id'] for r in rows], count=len(rows), refused=len(refused))
    parts = [f'Moved {len(rows)} event(s) back to draft: attendees can no longer open them and they are off the '
             'home page. Nothing was deleted (publish_event brings one back).'] if rows else ['Nothing unpublished.']
    if refused:
        parts.append(f'Not changed: {refused_text(refused)}.')
    return {'text': ' '.join(parts), 'unpublished': rows, 'refused': refused}
