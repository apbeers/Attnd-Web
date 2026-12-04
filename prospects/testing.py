"""Testing-only events made from prospects (staff): the existing AI import (scrape.jobs, an IngestJob) reads the
prospect's pages and creates the event, owned by the staff member who asked, published but unlisted
(Event.testing_only: never in nearby search, never website-watched, never brought into Studio, a Demo event).
Nobody else is invited or emailed: the prospect's organizer only hears about Attnd from a person.

Sources (Nov 30, 2026): the prospect's website by default, or another URL (`source_url`), pasted text
(`source_text`), or the prospect's own fields (`from_prospect_fields`: name, dates, city, venue, organizer, summary,
notes, website). When the website can't be read (a site that refuses the crawler), the import falls back to the
prospect's fields by itself (`facts`, kept on the job as `result.fallback_text`). The prospect's start / end date are
the next edition: the AI is told so, and the new event and its schedule are moved to them afterwards
(`align_dates`), so a website still showing last year never leaves the test event in the past.

Dates (Dec 1, 2026): every path that imports a prospect (create_test_event(s), replace, restart_import, the console's
Retry, the website fallback) ends in `align_job_dates` and builds its instructions from the prospect's current dates.
Without prospect dates nothing is invented: a source with no date leaves the event `dates_unknown` (off nearby search
and the home page), and a source showing a past edition is kept as it is, with a note saying so ("source dates are
from 2023: set the prospect's next date and run align_test_event_dates")."""

from datetime import datetime, timedelta

from django.db import transaction

from prospects.models import Prospect, ProspectActivity
from scrape import jobs
from scrape.models import IngestJob

INSTRUCTIONS = ('This is an internal test copy for Attnd staff. Import the event as it is published; '
                'do not add contact details of people.')
FACTS_NOTE = ('"About this event (Attnd\'s records)" comes from Attnd staff\'s sales records of public pages: use it '
              'for facts about the event only (name, dates, place, what happens); never copy sales remarks.')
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
        parts.append(f'Attnd\'s records say the next edition of this event is {span}. Give the dates the sources '
                     'show (Attnd moves a past edition\'s schedule to the next edition\'s days itself and marks it), '
                     'set edition.year_shown, and when the sources announce the next edition on other dates, give '
                     'those in edition.next_start_date / next_end_date.')
    return '\n'.join(parts)


def facts(prospect):
    """The prospect's own fields as a short text the import can read when there is no website to read."""
    dates = ''
    if prospect.start_date:
        dates = _day(prospect.start_date) + (f' to {_day(prospect.end_date)}' if prospect.end_date and
                                             prospect.end_date != prospect.start_date else '')
    rows = [('Name', prospect.name), ('Organizer', prospect.organizer), ('Dates (next edition)', dates),
            ('City', prospect.city), ('Venue or area', prospect.venue), ('Website', prospect.primary_url or ''),
            ('Summary', prospect.summary), ('What it offers', ', '.join(prospect.fit_reasons or [])),
            ('Staff notes', prospect.notes)]
    lines = [f'{label}: {str(value).strip()}' for label, value in rows if str(value or '').strip()]
    return 'About this event (Attnd\'s records)\n' + '\n'.join(lines)



def event_facts(event):
    """A prospect's test event: the prospect's own details as text (`facts`), the fallback for Fill in details when the
    event's pages give nothing; '' for any other event."""
    if not event.testing_only:
        return ''
    prospect = Prospect.objects.filter(event=event).first()
    return facts(prospect) if prospect else ''


def _enough_facts(prospect):
    return bool(prospect.start_date or prospect.city or prospect.venue or prospect.summary.strip()
                or prospect.notes.strip())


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
        raise CannotCreate(f'{prospect.name} has no website and too few details (dates, city, venue, summary or '
                           'notes) to import from. Add some with edit_prospect, or pass source_text.')
    if use_facts:
        text = '\n\n'.join(filter(None, [text, facts(prospect)]))
    result = {} if use_facts else {'fallback_text': facts(prospect)}
    result['hints'] = hints(prospect, urls)
    return urls, text, result


def hints(prospect, urls=()):
    """What the import knows about the event before reading anything (scrape.service.scrape_event `hints`): its name
    and city (to recognise its own site from a city or tourism page, and with every geocoding query), its venue, and
    the prospect's other links to try when the given ones give nothing."""
    others = [u for u in prospect.urls if isinstance(u, str) and u.startswith(('http://', 'https://'))
              and u not in urls][:5]
    return {k: v for k, v in (('name', prospect.name), ('city', (prospect.city or '').strip()),
                               ('venue', (prospect.venue or '').strip()), ('fallback_urls', others)) if v}


def _describe(urls, text, result):
    from_facts = 'fallback_text' not in result
    pasted = bool(text) and not text.startswith("About this event (Attnd's records)")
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


def _end_on(start, end, tz, start_date, end_date):
    """The end the event should have on the next edition (`start` / `end` already moved there): the prospect's end
    day (else, with no end at all, the start day) at the source's closing time (else 23:59). None when the current
    end is already on that day."""
    last = end_date if end_date and end_date >= start_date else None
    current = end.astimezone(tz) if end else None
    if last is None:
        if current is not None:
            return None
        last = start_date
    if current is not None and current.date() == last:
        return None
    hour, minute = (current.hour, current.minute) if current is not None else (23, 59)
    new = datetime(last.year, last.month, last.day, hour, minute, tzinfo=tz)
    return new if new > start else datetime(last.year, last.month, last.day, 23, 59, tzinfo=tz)


def align_dates(event, start_date, end_date=None):
    """Move the event and its schedule items so the event starts on `start_date` (the event's time zone, times of
    day kept), and end it on `end_date` (at the source's closing time, else 23:59) when its end is missing or on
    another day (about 11 of 21 imports had no end, Dec 4, 2026). Row by row, so a console request's History and
    Undo record it. An event imported without any date (`dates_unknown`) gets the prospect's dates as they are
    (start at 00:00, end at 23:59 of `end_date`, or of the start day) and is no longer date-unknown. Returns the days
    moved (0 = none; check `dates_unknown` before, and `event.end_set` for an end that was set)."""
    from events.content import batch_changes
    from attnd.zones import tz_or_utc
    event.end_set = False
    if not start_date or not event.start_time:
        return 0
    tz = tz_or_utc(event.timezone)
    days = (start_date - event.start_time.astimezone(tz).date()).days
    start, end = _shift(event.start_time, tz, days), _shift(event.end_time, tz, days)
    if event.dates_unknown:
        last = end_date if end_date and end_date >= start_date else start_date
        end = datetime(last.year, last.month, last.day, 23, 59, tzinfo=tz)
    else:
        later = _end_on(start, end, tz, start_date, end_date)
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
            for item in event.scheduleditem_set.all():
                item.start_time = _shift(item.start_time, tz, days)
                item.end_time = _shift(item.end_time, tz, days)
                item.save(update_fields=['start_time', 'end_time'])
    return days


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


def mark_carried_over(event, year_shown, year_next):
    """A past edition's schedule moved onto the next edition's days: each item and the description say so ("From
    the 2026 schedule; the 2027 lineup isn't out yet")."""
    from events.content import batch_changes
    label = f'From the {year_shown} schedule; the {year_next} lineup isn\'t out yet.'
    items = list(event.scheduleditem_set.all())
    if not items:
        return 0
    with transaction.atomic(), batch_changes(event):
        for item in items:
            if label not in item.description:
                item.description = f'{label} {item.description}'.strip()[:1024]
                item.save(update_fields=['description'])
        if label not in event.description:
            event.description = f'{event.description.strip()} ({label})'.strip()[:2048]
            event.save(update_fields=['description'])
    return len(items)


def align_job_dates(job, event, data=None):
    """After a prospect's import: the next edition's dates win over the edition the website showed. They are the
    website's own announced next-edition dates when they differ from the prospect's (Food + Wine: site Apr 1-4,
    prospect Apr 8-11), else the prospect's. A past edition's schedule moved onto them is marked as carried over;
    a website saying the next edition is paused or cancelled is said. Without any dates nothing is moved or
    invented; a past or unknown date is said instead. Returns the note ('' = nothing to say)."""
    from attnd.zones import tz_or_utc
    prospect = Prospect.objects.filter(ingest_job=job).first()
    if prospect is None:
        return ''
    notes = []
    status, site_start, site_end = site_edition(data)
    if status in ('paused', 'cancelled'):
        notes.append(f'The website says the next edition is {status}: check before pitching.')
    elif status == 'announced' and (site_start != prospect.start_date or
                                    (site_end and site_end != (prospect.end_date or prospect.start_date))):
        notes.append(_use_site_dates(prospect, job, site_start, site_end))
    if not prospect.start_date:
        return ' '.join(filter(None, notes + [dates_warning(event)]))
    unknown = event.dates_unknown
    tz = tz_or_utc(event.timezone)
    shown_year = (data or {}).get('edition', {}).get('year_shown') if isinstance((data or {}).get('edition'), dict) \
        else None
    before_year = event.start_time.astimezone(tz).year
    days = align_dates(event, prospect.start_date, prospect.end_date)
    if days or unknown:
        notes.append(moved_text(0 if unknown else days, prospect.start_date))
    if getattr(event, 'end_set', False):
        notes.append(f'Set the end to {_day(event.end_time.astimezone(tz).date())} (the next edition\'s last day).')
    past = shown_year if isinstance(shown_year, int) else (before_year if abs(days) >= 300 else None)
    if past and not unknown and past < prospect.start_date.year and days:
        if mark_carried_over(event, past, prospect.start_date.year):
            notes.append(f'The schedule is the {past} edition\'s, moved onto the next edition\'s days and marked '
                         'as carried over.')
    return ' '.join(notes)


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
        via = ' from the prospect\'s details (the website couldn\'t be read)' \
            if (job.result or {}).get('source') == 'prospect_details' else ''
        note = (job.result or {}).get('dates_note') or ''
        ProspectActivity.objects.create(prospect=prospect, user=job.created_by,
                                        text=f'Test event created{via}: {job.event.name} ({job.event.event_code})'
                                             + (', replacing the previous one' if replaces else '')
                                             + (f'. {note}' if note else ''))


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
