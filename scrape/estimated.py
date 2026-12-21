"""The estimated-dates line: what attendee text says while an event is on guessed dates (Dec 15, 2026).

A prospect's import that moves an event onto dates no page announced (prospects.testing.align_job_dates) never says
them as fact: the event's description and assistant context end with "2027 dates aren't announced yet; it runs every
other month, on the third Thursday." (scrape.dates.not_announced), and a place's sentence giving the dates goes
(`mark_estimated` there). The AI refresh runs the same step (`for_refresh`, applied by scrape.diff.compute_changes
through the ChangeSet, so a locked field is a conflict like any other): production's Third Thursday (event 238)
kept "2027 dates aren't announced yet; usually mid-November" in its about text and in every venue's details, written
before round 6 knew its rhythm, while its site says it runs every other month. One implementation for both:

- `line_for`: the line, from the event's rhythm (scrape.edition.Rule) or, for an annual event, its usual part of the
  year; `usually` only for an annual one (a rule that isn't annual says its rhythm even without a weekday).
- `event_texts` / `place_text`: the event's description and context with the line said once, a place's text with
  no line and no sentence giving the guessed or past dates. Any other not-announced line (a stale one) goes.
- `site_edition`: what the website says about the next edition (moved here from prospects.testing): announced
  dates end the estimate, and the refresh then proposes removing the line.
"""

import json
import re

from scrape.dates import GUESS_WINDOW, WINDOW, not_announced, unannounce, usually

NOT_ANNOUNCED = re.compile(r"\b20\d\d dates aren['’]t announced yet\b[^.!?]*[.!?]?")
USUALLY = re.compile(r"\b20\d\d dates aren['’]t announced yet; usually ([^.!?]+)")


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
    if not isinstance(edition, dict):
        return None, None, None
    status = edition.get('next_status')
    if status in ('paused', 'cancelled'):
        return status, None, None
    start, end = _date(edition.get('next_start_date')), _date(edition.get('next_end_date'))
    today = today or timezone.localdate()
    if status == 'announced' and start and start > today and str(edition.get('evidence') or '').strip():
        return 'announced', start, (end if end and end >= start else None)
    return None, None, None


def runs_of(rule):
    """'it runs every other month, on the third Thursday' for a rhythm that isn't annual ('' otherwise)."""
    return rule.describe() if rule and not rule.annual else ''


def line_for(year, rule=None, past_first=None, start=None, usual=''):
    """(line, runs, usual): what attendees read for a `year` edition on guessed dates. A recurring event says its
    rhythm; an annual one its usual part of the year: the past edition's (`past_first`, when before the guess
    `start`), else `usual` (kept from the line it had)."""
    runs = runs_of(rule)
    if runs:
        usual = ''
    elif past_first and (start is None or past_first < start):
        usual = usually(past_first)
    return not_announced(year, usual, runs), runs, usual


def windows_for(start, end, past=None):
    """The guessed dates (and a day either side), and the past edition's (`past` = (first, last)) with its slack."""
    return [(start, end, GUESS_WINDOW)] + ([(past[0], past[1], WINDOW)] if past else [])


def _tidy(text):
    text = re.sub(r'\s+([.,;])', r'\1', text)
    return re.sub(r'\s{2,}', ' ', text).strip()


def strip_lines(value, keep=''):
    """`value` (a string, or every string of a list / dict) without the not-announced lines other than `keep`, and
    `keep` once."""
    if isinstance(value, list):
        return [strip_lines(v, keep) for v in value]
    if isinstance(value, dict):
        return {k: strip_lines(v, keep) for k, v in value.items()}
    if not isinstance(value, str) or not NOT_ANNOUNCED.search(value):
        return value
    seen = []

    def one(m):
        if keep and m.group(0).strip() == keep and not seen:
            seen.append(m)
            return m.group(0)
        return ''
    out = _tidy(NOT_ANNOUNCED.sub(one, value))
    return value if out == value.strip() else out


def has_line(*values):
    """Whether any of `values` (strings, lists, dicts) says a not-announced line."""
    return any(NOT_ANNOUNCED.search(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
               for v in values if v)


def usual_in(*values):
    """The "usually …" an existing line gives ('mid-November'), else ''."""
    for v in values:
        found = USUALLY.search(v if isinstance(v, str) else json.dumps(v or '', ensure_ascii=False))
        if found:
            return found.group(1).strip()
    return ''


def context_once(context, windows, line):
    """The event's assistant context without the guessed or past dates said as fact, and the line once: in `about`
    (a FAQ answer that said only the dates goes with its question). Without a line, only stale lines go."""
    if not isinstance(context, dict) or not context:
        return context
    out = strip_lines(context, line)
    if not line:
        return out
    out = unannounce(out, windows, '')
    if isinstance(out.get('faq'), list):
        out['faq'] = [row for row in out['faq'] if not isinstance(row, dict) or str(row.get('a') or '').strip()]
    if line not in json.dumps(out, ensure_ascii=False):
        out['about'] = f'{str(out.get("about") or "").strip()} {line}'.strip()
    return out


def event_texts(description, context, windows, line):
    """(description, context) of an event on guessed dates (`line`), or whose dates are now announced (`line` ''):
    a present-tense sentence giving the guessed or past dates becomes the line, the description ends with it, the
    context says it once, and any other not-announced line goes."""
    if not line:
        return strip_lines(description), context_once(context, windows, '')
    out = unannounce(strip_lines(description or '', line), windows, line)
    out = strip_lines(out, line)  # the line once, if a sentence became it next to the one already there
    if line not in (out or ''):
        out = f'{(out or "").strip()} {line}'.strip()
    return out, context_once(context, windows, line)


def place_text(value, windows):
    """A place's text (string, list or dict): the line is the event's, said once (its description and context), so a
    place says none, and a sentence giving the guessed or past dates goes (Third Thursday had the line in all 26
    places' details, round 6)."""
    return unannounce(strip_lines(value), windows, '') if windows else strip_lines(value)


def for_refresh(event, data, proposed_start=None, past=None, today=None):
    """The dates-note step of an AI refresh: None when it has nothing to do, else {'line', 'windows', 'note'}. It
    runs while the event (upcoming, with dates) says a not-announced line anywhere in its text: the line is said
    afresh from the rhythm the sources and the event's words give (`line` '' when the website now announces the next
    edition, or the refresh moves the event onto a newer one: the line goes). `proposed_start` is the start the
    refresh proposes (None: unchanged), `past` the past edition the sources show ((first, last) local dates)."""
    from django.utils import timezone

    from attnd.zones import tz_or_utc
    from scrape import edition
    if event.dates_unknown or not event.start_time or event.start_time < timezone.now():
        return None
    locations = list(event.location_set.all())
    if not has_line(event.description, event.context,
                    *[v for loc in locations for v in (loc.description, loc.snippet, loc.context)]):
        return None
    tz = tz_or_utc(event.timezone)
    start = event.start_time.astimezone(tz).date()
    end = max((event.end_time or event.start_time).astimezone(tz).date(), start)
    status, _, _ = site_edition(data, today)
    if status == 'announced' or (proposed_start is not None and proposed_start != event.start_time
                                 and proposed_start >= timezone.now()):
        return {'line': '', 'windows': [], 'note': 'The sources now give the next edition\'s dates: proposed '
                                                   'removing "dates aren\'t announced yet" from the event\'s text.'}
    rule = edition.of(data, event.name, strip_lines(event.description or ''))
    line, _, _ = line_for(start.year, rule, past[0] if past else None, start,
                          usual_in(event.description, event.context))
    return {'line': line, 'windows': windows_for(start, end, past),
            'note': f'The event is still on estimated dates: its text says “{line}”'}
