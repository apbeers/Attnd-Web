# Event creator: round 1 fixes (from testing the 21 DFW prospects on dev)

Reference material only: don't merge this folder. Files beside this one:
- `round-1.md`: the scorecard (21 events, 5 checks, 0-2 each) and `round-1-A/B/C.md`: per-event evidence and root causes
- `truth-A/B/C.md`: what each official site actually says (dates, venue, places, schedule, pitfalls), for test cases
- `rubric.md`: how the scores are given; `creator-map.md`: the pipeline as read on develop fc721f2

Round 1 (develop fc721f2, prospects 397-417 on dev, events 100-120): **128/210**. Dates 26/42, address and pin 32/42,
places 12/42, schedule 27/42, details 31/42. Website read 13/21 (8 fell back to prospect fields), places good 2/21,
end time missing on about 11. Every import was on claude-haiku-5-5; the 21 cost about $0.19 in all.

## Constraints
- Every AI call the platform makes stays on `claude-haiku-5-5` (`fast_model()` / `AI_MODEL`); no Sonnet anywhere in the
  import. Keep per-import cost near today's ($0.001-0.04; the round's AI spend is capped at $10 in total).
- Dev only: push to `develop`, don't merge to `main` or touch production.
- Fix root causes in the pipeline, not single events. Add tests (real cases are in truth-*.md).

## 1. Fetching: 8 of 21 sites gave nothing, so the import fell back to prospect fields (biggest single loss)
Evidence: grapevinetexasusa.com (4 events), fwfwf.org, fortworthgallerynight.com, grapevine GrapeFest, granbury: "No
content could be retrieved" 0.1-2 s after start; the same pages read fine in an ordinary reader the same day. West Main's
seed link is dead; Harvest Moon's seed is a 2017 post; Mayfest's seed is a stale city page and the crawl spent 37 pages on
the city portal without reaching mayfest.org.
- Send normal request headers (Accept, Accept-Language, Accept-Encoding gzip/br where supported) and an honest,
  standard-format bot user agent with a contact URL (for example `Mozilla/5.0 (compatible; AttndBot/1.0; +https://attnd.app/bot)`).
  Don't impersonate a browser and don't get round bot checks; respect robots.txt. A site that still refuses is fine:
  say so in the job.
- Log each fetched page's HTTP status, final URL, bytes and why it was empty, and show it in the job timeline
  (and `jobs(job_id)` on MCP).
- Before falling back: try the prospect's other URLs, the site root, `https://`/`www.` variants.
- When the seed is a city, tourism or listing page and it links to the event's own site (a domain or link text that
  matches the event name), follow that one hop off-host and crawl the event's own site.
- The fallback path currently skips detail fill; when a site was read partly, keep what was read.

## 2. Dates and hours (lost 16 of 42)
- `prospects/testing.py:align_dates` only sets `end_time` when `dates_unknown`; `_shift(None)` keeps a missing end
  missing. After aligning, always end the event on the prospect's `end_date` (at the source's closing time, else 23:59
  local) when the end is missing or on another day.
- The extraction should return daily opening hours when the site gives them (MAIN ST, Peach, Stock Show have them) and a
  start/end time per day; don't use 00:00 placeholders when hours exist. Never use the import day as a date
  (Gallery Night got the import day).
- When the site announces a FUTURE edition with dates that differ from the prospect's (Food + Wine: site Apr 1-4 2027,
  prospect Apr 8-11), use the site's dates, update the prospect and say so in the job note. Keep the prospect's dates
  when the site only shows a past edition. When the site says the next edition is paused or cancelled (ArtsGoggle 2027),
  say so in the job note.
- A range printed on the page ("March 10-14") should set both start and end.

## 3. Places (lost 30 of 42: the weakest area)
- Extraction: make every place an attendee goes to a location (stages, venues, galleries, gates, entrances, parking
  lots, shuttle and transit stops, info booths, first aid, restrooms, ticket booths), including places named only in
  schedule items, FAQs, parking or getting-there pages. Today they stay as FAQ text (Peach: 0 places and 0 items though
  both pages were read; Cowtown, Art in the Square, Stock Show likewise).
- Never use the organizer's office or a visitors bureau as the event venue (Stock Show, Lone Star, GrapeFest).
- Dedupe one place under two names (Arts & Jazz "Jazz Stage" / "Main Stage").
- `scrape/service.py:_enrich_with_places`:
  - a location address is geocoded with no region (`_geocode(loc_address)`): street corners like "Locust and E.
    Sycamore" landed 1,000+ km away and were then skipped with `continue`, so they got no pin at all. Add the event's
    city and state to partial addresses (or use components/bounds), and when a result is far, retry the biased Places
    search instead of giving up.
  - the Places query is "<place> <event name>": small venues fail. Retry "<place>, <city>, <state>".
  - accepting anything within 50 km is too wide: Denton's 12 places sit 1.5-2.4 km away at the festival's old venue,
    West Main's one place is 10 km away in Grand Prairie, "Reata" matched a restaurant 3.4 km off. Accept a pin only
    near the event area (for example within a few km of the event pin, or of the median of the other pins), else
    leave it unpinned for the apps' fallback.
  - places with no address of their own all stack on the event's exact pin: search them by name instead.
  - event pin: geocode venue + city + state, fall back to the city (Harvest Moon has no event pin while its own place
    was pinned fine); sanity-check against the places' pins (GrapeFest's event pin is 4.6 km off its Main Street).

## 4. Schedule (lost 15 of 42)
- Items with a day but no time are dropped (Cowtown's 10K, Half and Full; one each on ArtsGoggle and Stock Show): keep
  them on their day, flagged as time to be confirmed.
- Lineups carried over from a past edition onto next-edition days are not marked (Red Steagall, Day of the Dead, Art in
  the Square, MAIN ST kids zone): mark them in the item and the event description ("from the 2026 schedule; the 2027
  lineup isn't out yet").
- Schedules the plain fetch can't see: read iCal feeds (`.ics` links, `?ical=1`) and the WordPress events REST API where
  the site is WordPress (the crawler already detects WordPress), read lineup and schedule images and more than 3 PDFs
  when they are schedule/map/lineup files (MAIN ST's map PDF wasn't read; Arts & Jazz has 100 sets in a PDF). JS-only
  widgets and other hosts that block reading (Eventive) can stay out: say so in the job.

## 5. Crawl budget (hurt 5)
- Rank visitor pages (schedule, lineup, music, map, parking, FAQ, tickets, vendors, artists, directions, info) above
  blog, news, press, past-year pages, artist-profile variants and forms. Cap pages per path prefix.
- Order sources so the 200K cut drops low-value pages first (ArtsGoggle lost about 46K characters), and strip repeated
  nav/footer boilerplate.

## 6. Logs
- About 35-100 "Content push for event N: joins the follow-up" lines per import (one per write while creating an
  unpublished test event). Schedule one push at the end of the import.

## MCP asks (gaps hit while checking)
- A read tool that returns an event's whole data in one call: event dates/hours/address/pin, every location with its pin,
  address and distance from the event pin, every schedule item with its place. Checking 21 imports took about 180 page
  reads today.
- `jobs(job_id)`: each page's fetch status (see 1) and why the import fell back.

When it's live on dev, please say so with the develop commit and a short list of what changed, so the 21 can be rerun.
