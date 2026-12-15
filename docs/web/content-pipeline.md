---
kind: reference
summary: AI import, manual editing and locks, website watching, review and change sets, content_version and pushes, the adaptive layout preset.
read-when: changing the AI import, the crawler, website watching, change sets or how content reaches the apps
owns:
  - "scrape/**"
---
# How event content gets in and stays current

**When an AI-generated event comes out wrong** (the import, the scraper, estimated dates, covers): fix the generation
pipeline so the platform gets it right next time, with a regression test built from the real case (its saved pages
and a recorded AI answer, as the `prospects/eval_fixtures_round*.py` scorecards do). Hand-edit the event only as a
stopgap, and say so.

## Platform model (the "full vision")

1. **AI import** — an organizer (or a visitor through the home page's composer, after signing up) gives URLs / a PDF or image / pasted text. An `IngestJob` crawls + extracts with Claude Haiku structured output (`attnd/claude.py`) and creates the event (`scrape/jobs.py`, `scrape/service.py`; a job deleted while it runs, with its event, ends with a warning, not an error). What the import asks of the features above it
   goes through `scrape/hooks.py` (`attnd/hooks.py`; `scrape` never imports them): Prospects provides
   `test_import_dates` (a prospect's next dates, `align_job_dates`) and receives `job_restarted` (the prospect follows
   the copy) and `test_import_done` (`job_finished`); Studio receives `studio_import_requested` (bring the website in,
   `studio.importer.bring_in_import`). Each registers in its `AppConfig.ready`.
 **Reading the website** (`scrape/crawler.py`): one budget for every source URL (40 pages, 150 s, no page
   twice), every request through the SSRF-guarded fetcher (`attnd/fetch.py`: an honest `AttndBot/1.0` user agent with
   the `/bot/` page's URL, browser `Accept` / `Accept-Language` / gzip headers, 20 s timeouts; `robots.txt` rules for
   `AttndBot` are kept, its sitemaps used). Every request lands in the crawl's log (URL, HTTP status, ms, bytes, used
   or why not), which the job keeps in `result.fetch` (the job page's "Pages read", the MCP `jobs(job_id)` `fetch`) and
   `task.ingest.pages` summarises. `sitemap.xml` and links like "Event details" / `/artists/<slug>/` give the detail
   pages; order = start page, visitor pages (schedule, lineup, map, parking, FAQ…), listing pages, detail pages, the
   rest; blog / news / press / forms / results and past years' pages come last, at most 6 pages per path prefix and 2
   query-string variants of one page. A deep seed on a city or tourism portal ranks its own section first; when the
   start page isn't the event's own site and links to a site named like the event, the crawl follows that one hop and
   makes it the main site. When the start pages give nothing: the site root (https / www / http variants, used only
   when it names the event), then the prospect's other links (`hints.fallback_urls`). Up to 4 same-site PDFs whose
   link says schedule / lineup / map / menu / vendors / program (≤ 10 MB, 24 pages in all), up to 3 images of
   schedule / lineup pages, iCal feeds linked from the pages and The Events Calendar's data on WordPress sites (REST,
   else `/events/?ical=1`) go to the model; thin JS pages keep their `__NEXT_DATA__` / `__NUXT__` /
   `__INITIAL_STATE__`; lines repeated on 3+ pages (menus, footers) are kept once. **Sources that give no text** (a site that blocks readers, needs a sign-in or is down: `scrape.service.NoContent`) are an expected outcome, not an error: the job ends failed with a message saying what to do (`jobs.no_content_message`: another page, pasted text, a flyer; `source_url` / `source_text` for Fill in details; `from_prospect_fields` for a prospect's test event), `result.no_content` is set, `task.ingest.no_content` (warning) is logged and its task run is `skipped`, so no error group opens; exceptions in our code still fail the task run as errors (`scrape/tests_no_content.py`). The website watcher keeps its own fingerprinting (`service._page_text`, unchanged). **Detail-fill pass**
   (`scrape/detail_fill.py`): after the extraction of a crawl (imports and full refreshes), every item / place with an
   empty context gets a focused second look in batches of 15 with only the text that mentions it (Claude Haiku,
   context only, `events.context.normalize`; step "Added details for 38 schedule items"); **Fill in details**
   (`console:event_fill_details`, Ask Attnd `fill_in_details`, a background task card, `IngestJob` kind `details`) runs
   it alone on the event's rows: only empty, unlocked contexts; `source_url` reads another page instead of the event's
   websites and `source_text` adds pasted text (for a site that refuses the reader), and a prospect's test event whose
   pages give nothing reads the prospect's details (`prospects.testing.event_facts`, `result.fallback_text`; the step says so). The readiness / attention checks say "Details on 2 of
   43 schedule items" (and places) with that button. Tests: `scrape/tests_crawler.py`.
   **Dates** (`scrape.diff.create_event_from_extraction`): the event's start from the sources, else the first schedule
   item's (even a past one), never an invented one (a prospect's estimate from a stated rhythm comes later, round 6): with no date at all the start is a placeholder (00:00 of the
   import's day in the event's zone, no end) and `Event.dates_unknown` is set, which keeps the event out of nearby
   search (`events.apis.nearby_events`) and the home page's "Happening near you" until someone sets its start or end
   (`edit_event` / the details form) or a prospect's dates align it; the job's notes say so. The extraction also
   gives `daily_hours` (they set the event's first opening and last closing, and become an FAQ answer) and `edition`
   (the year shown, and the next edition when the site announces it). An item with a day but no time is kept at the
   day's opening (else midnight) with the time-to-be-confirmed note (`diff.TIME_TBC`) in its description. A prospect's import then
   (`prospects.testing.align_job_dates`): a future edition the site announces with a quote wins over the prospect's
   dates (and updates the prospect), the end goes on the last day when the model gave none, and a past edition's
   lineup moved onto the next one is marked "From the 2026 schedule; the 2027 lineup isn't out yet." The schedule
   moves by whole weeks (`testing.week_shift`: 364 days for a year, so Friday's set stays on a Friday) and an item that
   lands outside the new days is marked to check; when the event's start was an item's that moved to another day, it
   opens with the earliest item on its new first day; a source end is kept unless the schedule runs past it (a season
   without an end ends on its last item's day). Only the event's own dates move in its text (`scrape/dates.py`,
   `testing.rewrite_text`): dates (also "10/24") in the name, description, FAQ and place details, except in a
   past-tense sentence about the source edition ("ran Saturday, July 11, 2026", "the offer ended …"); the old year
   changes only in the name and right after it ("Mayfest 2026"), so "2026 gala honorees" and "New for 2026" stay. A
   site saying the next edition is paused or cancelled leaves the event on the edition it shows (nothing is moved or
   rewritten; the note says so). A past lineup still under an event already dated to the next edition (a retried
   schedule, a stage PDF) is moved onto it and marked on its items, not in the description (`carry_items_over`); one
   two or more editions old with no times (Thin Line's 2024 film list) is left out and said.
   **Places** (`scrape.service._enrich_with_places`): every attendee destination is a location (stages, gates,
   parking, shuttle stops, rest stations). Every Google query carries the city and state (`hints.city`, else the
   address's); an address that looks like an office (suite, P.O. box, visitors bureau) is never the event's place; the
   event pin tries the address, the prospect's venue, a Places search for the name in the city, then the city itself
   (said in the notes). A place's address answer more than 3 km from the event retries a Places search for its name
   biased to the event's footprint (below); pins more than 3 km from the event stay empty (the apps use the event's pin), and when
   most places agree and the event pin is off, it moves to their median. Notes go to the job (`geo_notes`).
   **Rooms** (API-034): a place that reads as a room of the venue (`looks_like_room`: room, hall, ballroom, suite,
   salon, floor, stage, level, track, breakout or a bare code such as "204" / "B", with no address or the event's) is
   never geocoded or searched on Google (it can still take the venue's pin on the grounds). The import form's
   **Single venue (don't pin rooms)** (`AIImportForm.single_venue` → `IngestJob.result.hints.single_venue`), or every
   place being a room (`single_venue(data)`, at least two), pins only the event and the new event is created with
   the map off (`display_config` `map: false`, said in the notes). A refresh never geocodes new places of an event
   with the map off (`jobs._geocode_new_locations`). Tests: `scrape/tests.py` `RoomsTests`.
   **One push per import**: the import runs inside `events.content.deferred_bumps()`, so its 35-100 row writes bump
   the content version (and send the silent push) once.
   **Scorecard** (`manage.py import_eval`, `prospects/import_eval.py`, fixtures in `prospects/eval_fixtures.py`): runs a
   prospect's import end to end on saved pages, a recorded AI answer per fixture and a small gazetteer, in a throwaway
   database with no network and no AI, and scores D / A / P / S (handoff rubric, 0-2 each) with an estimated cost;
   round 1 went from 17/32 to 30/32; round 2 added nine fixtures from its real jobs (`prospects/eval_fixtures_round2.py`,
   with `X`: internal notes or past-edition text that reach attendees) and went from 72/104 (2 crashes, X 10) to
   102/104 (X 0); round 3 added sixteen (`prospects/eval_fixtures_round3.py`, checks for the event's name, the unread
   site, pins, times, links and stale items) and went from 105/128 (X 35) to 128/128 (X 0), rounds 1-2 unchanged, at
   about the same estimated cost ($0.0248 → $0.0252 for all 29); round 4 added fourteen
   (`prospects/eval_fixtures_round4.py`, checks for text that must not reach attendees, what the job says and its
   first step, widgets named as not read and the crawl's fetches) and went from 101/112 (X 33) to 112/112 (X 0),
   rounds 1-3 unchanged (230/232), at about the same cost ($0.0345 → $0.0347 for all 43); round 5 added six
   (`prospects/eval_fixtures_round5.py`, checks `no_search`, `estimated` and `dates_unknown`) and went from 48/48 with
   X 16 to 48/48 with X 0, rounds 1-4 unchanged (342/344, X 0; two round-3 checks that wanted the guessed date moved
   into the text now want it left out), at about the same cost ($0.0382 → $0.0384 for all 49). Since round 4 the
   gazetteer is served as Google's HTTP answers under the real `attnd/google.py` (key check, cache, counters, quota
   latch; `geo_refuse` answers an API with Google's 429). Tests: `prospects/tests_import_round1.py` to
   `prospects/tests_import_round5.py`.
   **Since round 2**:
   - *Failures*: a day the model lists without hours is skipped (`diff.daily_hours`; MAIN ST crashed on it); a 00:00
     end is a date-only end, the end of that day (its closing hour, else 23:59). Every image goes to Claude at most
     1568 px on its long edge, a very tall or wide one in up to three tiles (`scrape/images.py`), each after a
     `[image: <file name>]` line; an image the API still refuses is dropped and the call retried once
     (`service.structured_dropping_images`, `task.ingest.image_dropped`). An answer without the event's name is unwrapped
     when the submit tool's input came wrapped (one key, or a JSON string: `service.unwrap_extraction`), else the
     sources are read once more before "The AI could not find an event" (`task.ingest.no_event_retry`; journey #53,
     Dec 14, 2026: a 9.7K-token answer without `name` where the same sources read fine a minute later). A failed job keeps `result.failure` (type,
     message, our own frames, `code`) and the crawl's `fetch` block (job page, MCP `jobs(job_id)`); its task run fails
     with that code (`TaskHandle.fail(code=…, exc=…)`), so each kind of failure has its own error group.
   - *Pins*: geocodes carry a precision (`attnd.google.precision_of`: venue, corner, street, city); a street's middle or
     the town is weak, as is a Places hit on the town's own pin. A weak event pin moves to the venue's place, else the
     places' consensus (parking, shuttles and rideshare don't count), else its one place; places are gated against
     that reconciled pin (a pin still weak gates at 5 km for a street, 15 km for a city); a promoted or venue place
     keeps its pin. Event coordinates the sources don't state are dropped (the model made Main Street Fest's up).
     A street-only address (`service.street_only`) or a street / city answer is never a place's pin. Since round 3
     `_enrich_with_places` works in two passes: places with a house number or a crossing (`intersection_query`: "Lot at
     Bridge & N Waco", "Gendy St. south of Lancaster", "Industrial & Mulberry") are geocoded first (an answer more than
     3 km off is searched by name near the event instead), the event pin is reconciled against them (`_is_venue`
     ignores a place whose address is only the town, so "Aloft Fort Worth Downtown" is never the venue), and the
     event's footprint is set (`_footprint`: 1.25 × its farthest own-address place, 0.8-3 km, else by the pin's
     precision). The rest are looked up near the event within that footprint (`_nearby_pin`): the landmark they are
     described against ("near Lululemon", "adjacent to Ariat Arena": `landmark_of`), their name unless it is generic
     (`generic_place`), their named address; one that misses and shares the event's own venue address (not just the
     city: `city_only`) takes the venue's pin; a several-spot amenity ("Porta-Johns at five spots", `MULTI_SPOT`) gets
     none. 3+ places on one identical point are left unpinned and logged ("Left … unpinned"), except within
     `VENUE_KM` of the event's pin (its grounds) and on a point that is a place's own address or a landmark.
     Parking, shuttles, first aid, information, entrances and restrooms named only in the amenities become places
     (`service.places_from_amenities`); an accessible "entrance" needs an entrance word or an address ("Accessible
     fairgrounds" isn't a place). **Parking** said only in prose (getting there, FAQ, a parking amenity's text) becomes
     places too (`service.parking_from_context`, API-035 batch, Dec 2026): each named lot / garage with its street address
     (`parking_spots`, ≤ `MAX_PARKING_PLACES` 4, category "Parking", tag `parking`, unpinned until the lookup above pins
     it), else one generic "Parking" place carrying the first parking sentence; never when a parking place already
     exists (in this extraction or, on a refresh, in the current data) or the text says there is none ("no parking").
     Tests: `scrape/tests_parking.py` (Third Thursday's getting-there text, ArtsGoggle's P1/P2/P6 lots, a garage, refresh
     without duplicates, the import pipeline). The readiness check `parking` nudges organizers when the details
     mention parking but no place is parking ([Ask Attnd](ask-attnd.md) → What needs attention).
   - *Links for everyone involved* (API-036): the crawler appends a "[Links on this page]" block of a page's off-site
     links with their labels (`crawler.page_links`, ≤ 60, share links dropped) so the model can give places,
     performers (`performers[].links`) and the event's organizer / sponsors / partners (`context.involved`) their real
     sites and socials; `service.links_in_sources` drops any such link whose URL isn't in the sources (no invented
     links). Tests: `events/tests_links.py`, `scrape/tests_parking.py` `PageLinksTests`.
   - *Schedule*: when the extraction has no items although a schedule page gives clock times (or a schedule file is
     attached), fewer than half of the last import's (`hints.previous_items` ≥ 8), fewer than the last import's while
     a schedule file was sent, or under 40% of the clock times on the schedule pages, the schedule sources alone are
     read again with a schedule-only answer (`service.retry_schedule`, Claude Haiku, given the event's place names to
     link to) and the better result kept (`task.ingest.schedule_retry`, `result.schedule_retry`, a step); its items go
     through the same pins and dates as the first answer's. An item's time-only start ("10:00", "6 PM") is read on
     its `day`, and a day in words ("December 2, 2027") is a day (`diff.item_start`, `diff.parse_day`); an item with
     no readable day is left out and said (`task.ingest.items_dropped`, the job's notes). A morning start before its
     day's opening that fits 12 hours later is moved and said (`diff.am_pm_fix`: a DJ at 06:00 on a day opening at
     16:00).
   - *Internal text*: staff notes and sales reasons are never import content (`prospects.testing.facts`); they go as
     `hints.internal` to a guard (`scrape/internal.py`) that drops any sentence in attendee fields that names Attnd's
     records or staff notes or repeats five words of them, and any item made from them.
   - *Refusing sites*: two 401 / 403 answers from a host leave the rest of it alone (no variants, no caches or
     archives); when nothing could be read, the websites Google Places lists for the event's name and its venue in its
     city are tried (`service.find_alternates`, never the refusing host or a social / ticketing site), also when the
     site closed the connection. One is used only when it names the event and, within 600 characters of the name,
     this edition's dates (± 3 days, or the same days a year earlier) or its year (`crawler.names_edition`); it never
     renames the event and none of its links is followed (`Crawl(follow=False)`); a page turned down is a note row
     and `fetch.alternates_rejected`. The job says which (`fetch.alternate`). Whenever the event's own site gave
     nothing, the job says so first: "Couldn’t read <host>: <reason>; built from the prospect’s details only" (or
     "built from <alternate>, which names this edition"; `service.unread_note`), as its first step, `result.unread`
     (first in the notes), the console's job and event overview pages, MCP `jobs(job_id)` and the replies that start
     an import for the same prospect (`testing.unread_before`); logged as `task.ingest.unread`. A followed hop that fails tries that
     site's root; "Read the event's own site" only when a page of it came back. Sitemap `/event(s)/` pages are read
     only when their slug names the event.
   - *Files and waste*: a page URL that answers with a PDF (by type or `%PDF-`) is read as a document, named after its
     path; PDFs named for an edition before the last one (`crawler.file_year`: "2024", or "TLF24"; measured against the
     prospect's next edition, else this year), an older edition's file when a newer one is linked, and applications,
     grants, forms or sponsor kits are skipped; images are scored by file name, alt and link text (map / schedule /
     lineup up; logo / sponsor / presenting / banner / headshot, camera names like IMG_4989 and past years down) and
     need a positive score; the same image twice (same bytes, or the same name in another size) is sent once, and an
     image a page link serves (Mayfest's `/mayfestmap2025/`) is considered as an image. Pages are not read twice under
     another spelling (scheme, www, trailing slash) or with identical text; at most 3 low-value pages (blog, gallery,
     donate, thank-you, honorees, winners, camps, training, /page/N…); schedule or ticket widgets the crawl doesn't
     read (Eventive, Sched, Eventbrite…) and visitor pages whose content a script loads ("a script on /entertainers/")
     are named in the fetch log and `summary.not_read`.
   **Since round 4**:
   - *Google's quota*: a lookup Google refuses for a quota is said, not taken for "not found": the job's notes say how
     many were refused and how many places have no pin for that reason (`data.places_refused`,
     `task.ingest.places_refused`), and a refused search for another public page is said in the unread line. Place
     images leave the last 150 Places searches of the day to imports (`google.text_search(keep=…)`, details in
     [google-and-images.md](google-and-images.md)).
   - *Grounds*: a place the lookups didn't pin takes the event's pin when it is on the event's own grounds
     (`service._on_grounds`): its address is the event's (also on a street-level pin: West Main Street), it is addressed
     at the venue or at a grounds place others are addressed at ("Main Street Festival Grounds", `_grounds`), or it
     has no address at a single-venue event (Mayfest's stages in Trinity Park). At the event's own address only a
     place's name can make it a several-spot amenity (`_multi_spot`). Places sharing one point are not a stack when
     they all share one building's address (the Will Rogers buildings) or the point is a name hit within the
     footprint; an address with a district word ("Cultural District") still is.
   - *The right event*: another site's page is first read alone; it is used only when it names this edition
     (`names_edition`) and the event is its subject: the event's name is in its `<title>` or H1
     (`crawler.about_event`, `Crawl.subjects`); else it is turned down with its title ("isn’t about … : its title is
     …") and nothing of it is crawled. Of an accepted site, only pages about the event are kept (`_about_only`).
     The unread line is the job's first step (`Steps.lead`) and is on the event's status line, so the overview shows
     it in the console and in MCP `show_event_overview` (`scrape.jobs.import_unread`).
   - *Dates*: a start at 00:00 with no opening hours opens with the day's earliest timed item (on create, and after
     the dates are aligned: `prospects.testing.open_with_first_item`). An item whose day names weekdays or a month
     and day without a year ("Fri and Sat", "Friday", "4/17") is placed on those days of the event
     (`diff.days_in_span`, one item per day) before "no readable day" applies. A WordPress upload folder
     (`/uploads/2025/07/`) is when a file was uploaded, not its edition: `file_year` reads the year from the file's
     name (a date such as `9.3.26` is 2026) or its link text; a page URL that serves an old edition's PDF
     (`/2024-mayfest-…-schedule/`) is skipped too.
   - *Attendee text*: the extraction prompt forbids talk about the sources or the import, and `internal.strip_source_talk`
     removes what still comes through ("not named in the sources", "(2026 page)", "according to the website");
     links and place websites the import found dead (a 4xx) or refusing are dropped (`internal.drop_dead_links`).
     Jury, team, green, invitation and deadline pages count as low value, and a "Learn more" detail link no longer
     lifts one over the cap; a visitor or lineup page whose content an embedded widget script loads is named in
     `summary.not_read`.
   **Since round 5**:
   - *Amenities without an address*: a place whose address is only the city (or empty) and whose name is an amenity
     (shuttle, parking, restrooms, info booth, first aid…, maybe with the event's own name: "Gallery shuttle" at
     Gallery Night; `service.amenity_place`) is never searched by name: no Places call is spent and it stays unpinned
     (the apps use the event's pin), said in the notes ("Left Gallery shuttle unpinned: its address is only the
     city…"). One on the event's own grounds still takes its pin; a real venue with a city-only address ("Kimbell Art
     Museum, Fort Worth, TX") is still searched.
   - *Estimated dates*: when a prospect's import ends on the prospect's dates and no page it read announced them
     (moved from a past edition, a source with no date, or built from the prospect's details; not when the site
     shows them or announces the next edition with a quote), the dates are kept but marked as a guess
     (`prospects.testing.mark_estimated`): attendee text never states them (`scrape.dates.unannounce`: a present-tense
     sentence giving the past edition's or the guessed dates becomes "2027 dates aren't announced yet; usually late
     October.", the "usually" from the past edition's part of its month; a sentence with clock times keeps its
     weekdays and hours; past-tense facts keep their dates) and the description ends with that line. The job's
     `result.dates_estimated` (start, end, usually, line, label), its notes and the task card say "Dates not
     announced yet (estimated): …", shown on the staff job page (`platform_admin.jobs`, MCP `jobs(job_id)`) and on the
     event's overview status line while the event is still on those dates (`scrape.jobs.import_dates_estimated`,
     console and MCP `show_event_overview`). The API has no tentative-dates field, so the apps show the dates with the
     description saying they aren't announced. The extraction is told the prospect's dates are Attnd's estimate,
     never to be written in attendee text.
   **Since round 6** (Dec 13, 2026, from Third Thursday, thirdthursdayftw.org: an art crawl on the third Thursday of
   every other month whose site showed the November 19, 2026 edition and "Stay tuned for 2027 schedule";
   `scrape/edition.py`, `prospects/tests_import_round6.py`, `prospects/eval_fixtures_round6.py` with the site's
   saved pages in `prospects/fixtures/third_thursday/`):
   - *Recurrence*: the extraction gives `edition.recurrence` (frequency: weekly, biweekly, monthly, every other
     month, quarterly, annual; weekday; ordinal "third"; a quote), completed from the event's own words
     (`edition.from_text`: its name "Third Thursday", "every-other-month" in its description, the prospect's
     summary). A prospect without dates whose import shows a past edition (or none, for a weekly or monthly rhythm)
     gets the next occurrence after the last edition (`edition.next_after`, `prospects.testing.infer_dates`: set as
     the prospect's dates and said in its activity), so the event moves onto it and is marked estimated like any
     guess. Without a stated rhythm that places a date nothing is invented, as before.
   - *Said once*: the estimated line is the event's: at the end of its description and once in its assistant
     context (`about`); a place's present-tense sentence giving the dates just goes (production had the line in all
     26 places' details), and a FAQ answer that said only the dates goes with its question
     (`scrape.estimated.context_once` / `place_text`; `scrape.dates.unannounce` with an empty line drops instead of
     replacing).
   - *The estimated line*: a recurring event's says its rhythm ("2027 dates aren't announced yet; it runs every
     other month, on the third Thursday.", `dates_estimated.recurrence`, the label too); "usually <part of a month>"
     is only for an annual event (Third Thursday's November edition made it "usually mid-November"); a rhythm
     without a weekday still says it ("it runs every other month."). One implementation for the import and the
     refresh: `scrape/estimated.py` (`line_for`, `event_texts`, `place_text`, `site_edition`).
   - *An edition's lineup*: each place's artists, acts or exhibits at the edition shown go in `edition_lineup` (the
     prompt keeps them out of snippets and descriptions). When a prospect's event is moved off that edition, they
     leave the place's snippet, description and context (`edition.strip_lineup`: "…, hosting artist Enchanted
     Cottage" goes; a sentence still naming one goes whole, a description left empty takes the snippet; a name
     inside the place's own name stays) and are kept
     in its context labelled with the edition ("Hosted at the November 19, 2026 edition: artist Enchanted Cottage.",
     past tense so `scrape.dates` never moves or unannounces it; `prospects.testing.label_lineup`). A recurring
     event's carried-over schedule names its one-day edition by date ("From the November 19, 2026 edition; the next
     edition's lineup isn't out yet.", `mark_carried_over(when=…)`), not by a year it shares with five others.
   - *Which venue an artist is at* (Dec 15, 2026, production event 238: "Listed as the venue for artist Pam Powell
     at 120 S Main St." on The Bearded Lady, when that is Amphibian Stage's address): every extraction (import and
     refresh, `scrape_event`) runs `edition.match_lineups`: a place's sentence that gives a street address of
     another place, or one that differs from its own (`edition.address_key`: house number and street name, so "120
     South Main Street" is "120 S Main St."), or another place's name next to one of its lineup, goes, and the
     artists it names move to the place whose address or name it gives (or leave the lineup when no place has it).
     A place giving its own address ("120 St Louis Ave, Suite 112") keeps it.
   - *Area-wide places*: a place spread over several spots or the whole area ("Free parking throughout South Main
     Village", `MULTI_SPOT`) stays unpinned as the pin rules intend (the apps show it at the event's pin), and the
     job's notes now say so ("Left … unpinned: it is spread over several spots or the whole area…"). A district
     named "Near …" ("South Main Village, Near Southside", `NEAR_DISTRICT`) is a name, not "near" a landmark
     (`landmark_of`): dev's run searched "Southside" and pinned the parking on what it found.
   - *Covers*: the cover's 2-minute wait runs in a thread that is no daemon in a one-off or scheduler dyno
     (`events.covers.short_lived`), so a test event created from a `manage.py shell` one-off gets its cover before
     the process exits (Third Thursday's card kept a gradient); `refresh_due` still catches anything missed, and an
     AI picture the image model refused (the catch-up got OpenAI's 429) is marked `cover_source` "retry" and looked
     at again after 6 hours (`covers.RETRY_HOURS`) instead of never.
2. **Manual management** — the organizer console (`/console/`) edits everything. Any field a person edits is added to that row's `locked_fields`. An event has an owner plus a team (`EventMember`: admins manage the team and settings, contributors edit content); invites by email work before the person has an account (`EventInvite`, claimed on sign-up/sign-in).
3. **Website watching + AI refresh** — `scrape/watch.py` fingerprints the event's pages (conditional GET + hash of visible text/JSON-LD; every 10 min during the event, hourly the week before, 6-hourly earlier) and runs the AI only on pages that changed (never for archived, hidden or testing-only events: `watch.due_events`), with a minimum gap and daily cap (`WATCH_MIN_AI_GAP_MINUTES`, `WATCH_MAX_AI_RUNS_PER_DAY`). A page that keeps failing backs off (`watch.backoff`: 30 min, 1 h, 2 h… at most a day between checks): a fetch error (403, timeout) or a watched refresh that got no text from the changed page (`watch.read_failed`: the change stays pending, `last_status` "gave no text" on the Website watching card) adds a failure; an unchanged page or a change the AI read (`mark_read`) resets it. `update_mode` review/minor/auto decides what applies itself (removals and locked fields always wait). Manual "Check for updates now" re-crawls everything. The AI re-reads the sources *with the current data* and returns its view; `scrape/diff.py` turns that into a `ChangeSet` of field-level `Change`s. Locked fields become conflicts (unticked), empty AI values never blank data, removals need cited evidence. The refresh runs two of the import's text steps again on what it would leave (`diff._fix_texts`, Dec 15, 2026, from Third Thursday's refresh, which kept "2027 dates aren't announced yet; usually mid-November" in its about text and every venue's details): an upcoming event whose text still says a not-announced line gets the line said afresh from the rhythm (`scrape.estimated.for_refresh`: in its description and context, none in its places), or removed once the sources announce the next edition (or move it to a newer one); and a place's sentence giving another place's address or name next to an artist (or an address that isn't its own) is proposed for removal, with that artist's entry in the place's "Hosted at the … edition" label. Both go through the ChangeSet like the AI's own changes (a locked field is a conflict) and the review's notes say why. Tests: `scrape/tests.py` `EstimatedDatesRefreshTests`, `ForeignVenueRefreshTests`; the import's matching: `scrape/tests_steps.py` `LineupVenueTests`.
4. **Review** — the organizer accepts per change / per field; `apply_changeset` applies atomically, snapshots an `EventRevision` first (rollback from History), and bumps `content_version` once.
5. **Apps follow** — every content change bumps `Event.content_version` (signals in `events/signals.py`); a silent `content_updated` push (to every device with a token) tells apps to refetch `bundle/` with `If-None-Match`; they also poll slowly.
6. **Adaptive layout** — `events/display.py` picks a preset (intimate / standard / festival) from size + spread; organizers override any key in **App layout**; the resolved dict ships in the bundle.
