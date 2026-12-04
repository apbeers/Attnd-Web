# Event creator: round 2 fixes (last round before the final rerun)

Reference material only: don't merge this folder. Beside this file: `round-2.md` (scorecard), `round-2-A/B/C.md`
(per-event evidence, job ids, root causes), `truth-A/B/C.md` (what each official site says, for test cases).

Round 2 (develop 166bbd0): the 19 imports that ran score **130/190, up from 113/190** on the same 19. Dates +7,
places +8, address +3, schedule 0, details -1. The fetch block, one push per import, the edition/date update, the
"time to be confirmed" and carried-over labels and the place gate all helped. Two imports crashed on new bugs, and
4 events went down. Every call was claude-haiku-5-5; the 21 imports cost about $0.14.

## Constraints (unchanged)
- Every AI call the platform makes stays on `claude-haiku-5-5`; keep per-import cost near today's.
- Dev only: push to `develop`; don't merge to `main` or touch production.
- Root causes in the pipeline, not per-event fixes. Add tests from the real cases below.
- Respect sites that refuse us (403, closed connection, robots.txt): no browser impersonation, proxies, caches or
  archives of the refusing site.

## 1. Two crashes build nothing (397 MAIN ST, 398 ArtsGoggle)
- Job 5474: `'<' not supported between instances of 'NoneType' and 'datetime.datetime'` at "Saving 11 locations and
  0 schedule items", after extraction and geocoding. Likely the new date/hours code compares a None day time or a None
  start/end (MAIN ST has daily hours Thu-Sun, one day may come back with no time, and 0 items). Guard every date and
  hours comparison against None; regression test from this case.
- Job 5477: Claude rejected `messages.0.content.2.image`: an image over 8000 px. Downscale every image before sending
  (long edge about 1568 px), tile very tall ones, and on an image error drop that image and retry once without it.
  Test with a 1000 x 9000 px image.
- A failed job keeps no fetch block and no traceback summary, and both crashes were filed under the unrelated error
  group 1 ("refresh: No content could be retrieved"). Keep the fetch block (with the files read, their sizes and pixel
  sizes) and a short traceback on failure; give a new exception its own group.

## 2. Event pin vs places (7 events: 399, 402, 406, 414, 415, 416, 417)
The new place gate trusts the event pin, but the event pin is often the weak one:
- 415 Main Street Fest and 406 GrapeFest: event pin 4.6 km west of Grapevine's Main Street; the one correct place
  ("Historic Main Street District") was then dropped as "4.6 km from the event".
- 416, 417: the fallback writes "Main Street, Grapevine"; its street-centre (route-level / GEOMETRIC_CENTER) geocode is
  accepted as the event pin, 1.2 km south of the event's own place.
- 399 Gallery Night (city-wide, 5 of 12 galleries unpinned) and 402 Lone Star (Bowie House unpinned): the gate is
  measured from a city-centroid pin, so real venues 3-6 km out lose their pins.
- 414 Harvest Moon: the place whose match was promoted to the event pin was left unpinned.
Fix: don't accept route-level or locality results as the event pin when a venue place exists; reconcile the other way
(when the event pin is far from its own venue place or from the median of the places, move the event pin, don't drop
the places); for a city-level or multi-venue event, gate against the city's bounds or the places' median; never drop
the only real place; a promoted place keeps its pin.

## 3. Dates and ends (8 events)
- A date-only end on the right day is stored as 00:00 and passes the "missing or other day" check (411, 415, 407): treat
  a 00:00 end as missing and use the source's closing time, else 23:59 local.
- With no prospect end_date, 417's six-week Christmas season ends on its first day: take the source's span, or leave it
  open-ended rather than invent a one-day end.
- A past schedule is shifted by the plain day gap, which breaks weekdays (401 Red Steagall moved 365 days: every item a
  weekday late, 5 on Mon Oct 25 after the Oct 24 end; 402's gala lands after the end). Shift by a multiple of 7, check
  every item against the new range, and extend the range or flag items that fall outside (408, 409 likewise: items on
  days outside the event).
- The site's future edition updates the prospect only when the prospect has differing dates, not when it has none
  (410 Art in the Square Apr 2027, 407 Thin Line, 412 South Street Apr 9-11 2027): do it when the prospect has none too.
- Unknown times stored as real ones (404 Cowtown: the 10K at 06:00, Half and Full at 00:00, which also sets off the
  overlap warning): keep the "time to be confirmed" item from showing a made-up clock time and from the overlap check.
  If that needs a new API field, start it in API_CHANGES.md as usual; otherwise keep it server-side.
- Use the public opening time, not set-up or artist times, for the event start (412: 3 PM vs the 4 PM public opening).

## 4. Text not moved with the dates (5 events: 401, 402, 408, 409, 413)
Description, place hours and details, item text, the generated "opening hours" FAQ and the event name keep the source
edition's dates and year (413 "2026" in the name and "Sep 11-13"; 408 "Saturday, October 24, 2026"; 409 "Saturday,
July 11"; 402 "Lone Star Film Festival 2026" on a 2027 event; 401 "Oct 25" in place snippets). Write derived text after
`align_job_dates`, give the name the event's own edition year, and rewrite or label past-edition dates in text.

## 5. Schedules lost (3 events)
- 410 Art in the Square: the event is dated to 2027 and the lineup is 2026's, and the 24 stage items were dropped.
  Keep them with the carried-over label, as when the whole source is a past edition.
- 413 Denton Arts & Jazz: 119 items in round 1, 36 now; only stages that also have HTML pages are complete, the PDF
  grid is mostly lost. Likely low-value pages (blog, donate, newsletter, 3 photos from 2017) squeezing the budget, or
  PDFs now going to Haiku as page images: send a PDF's text layer when it has one.
- 400 Stock Show: 10 items in round 1, 0 now, although `/p/tickets` was read (job 5483): check the raw extraction.
- Add a check: when schedule sources were read and the extraction returns 0 items or far fewer than the last import
  of the same prospect, rerun the extraction on the schedule sources alone (Haiku), and say so in the job.

## 6. Prospect and staff notes leak into attendee text (3 events: 411, 414, 415) - important
On the fallback path the prospect's notes are fed as source text, and Haiku quotes them in fields the apps answer from:
"staff notes", "Attnd records", "Same partner as GrapeFest". Never pass sales notes as a source (or mark them internal
and forbid quoting them), and add a test that no prospect note text reaches any attendee field. Same path: 403 Food +
Wine got 4 invented "Food and wine night N (of 4)" items from the notes, "the website gives only the day", though
nothing was read: don't make items from prospect notes.

## 7. When the official site can't be read (7 events: 403, 406, 411, 414, 415, 416, 417)
grapevinetexasusa.com and visitgranbury.com answer 403 to AttndBot, fwfwf.org closes the connection, West Main's seed
is 404. All are now reported, good. Nothing else is tried, so these score 3-5. Without working round the refusing site:
- try other public pages about this edition: the prospect's other URLs, the city's news or calendar page, the
  organizer's own page or a listing, found through a web search (whichever search the platform already has; keep it
  cheap); say in the job which source was used.
- 405 Mayfest: the hop off the city page followed a dead deep link (404) and never tried mayfest.org's root, yet the job
  says the event's site was read. Try the root of the hop's domain, and only say "read" when a page came back.
- Sitemap `/event/` URLs are queued without matching the event's name (414 wasted 6 fetches): rank them by name match.

## 8. Places
- Places stay in prose (4 events: 404, 409, 410, 405): parking lots, finish line, hotel pickups, restrooms, kids
  areas and garages stay in FAQ text; 410 went from 8 places to 1 between runs.
- Places without their own address stack on one pin (413: 16 on one point, 4 gates on a street centre; 400: 5 on one
  point; 411: 2): search by name with city and state; don't take a street-only address as a pin.
- Buildings named on a map PDF (413 Fair Hall, Rodeo Arena, Livestock Barn; 400's grounds map) should become places.

## 9. Crawl and files
- PDFs at URLs without ".pdf" are skipped (404 Cowtown's parking and race maps; 413's page URL that now serves a PDF):
  decide by Content-Type.
- The image picker reads sponsor logos, an artist photo and 2017 photos as maps and schedules, and missed 409 Peach's
  map JPG: choose by file name, alt text and link text that say map, schedule or lineup, and skip logos.
- Past-year, press, blog, donate and form pages are still crawled in bulk (410: 19; 402: 2022 camp photos, jobs,
  donate 2025); the same page is read under two URLs (400: 5 duplicates): normalise URLs and drop identical content.
- Say in the job when a schedule lives on a host or widget we don't read (402 Eventive, 400's `/events` widget).

## 10. Minor
- 401 logged `server.exception` "Could not link test event 124 to its prospect", though the link exists.
- 399: the first Claude call failed in 199 ms with no error text, then the retry worked: log the error.

When it's live on dev, please say so with the develop commit and a short list of what changed. The 21 then get their
third and final run.
