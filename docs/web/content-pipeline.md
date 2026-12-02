---
kind: reference
summary: AI import, manual editing and locks, website watching, review and change sets, content_version and pushes, the adaptive layout preset.
read-when: changing the AI import, the crawler, website watching, change sets or how content reaches the apps
owns:
  - "scrape/**"
---
# How event content gets in and stays current

## Platform model (the "full vision")

1. **AI import** — an organizer (or a visitor through the home page's composer, after signing up) gives URLs / a PDF or image / pasted text. An `IngestJob` crawls + extracts with Claude Haiku structured output (`attnd/claude.py`) and creates the event (`scrape/jobs.py`, `scrape/service.py`). What the import asks of the features above it
   goes through `scrape/hooks.py` (`attnd/hooks.py`; `scrape` never imports them): Prospects provides
   `test_import_dates` (a prospect's next dates, `align_job_dates`) and receives `job_restarted` (the prospect follows
   the copy) and `test_import_done` (`job_finished`); Studio receives `studio_import_requested` (bring the website in,
   `studio.importer.bring_in_import`). Each registers in its `AppConfig.ready`.
 **Reading the website** (`scrape/crawler.py`): one budget for every source URL (40 pages, 120 s, no page
   twice), every request through the SSRF-guarded fetcher (`attnd/fetch.py`); `sitemap.xml` (+ robots.txt sitemaps, one index level)
   and links like "Event details" / `/artists/<slug>/` give the detail pages; order = start page, listing pages
   (schedule, lineup, map…), detail pages, the rest; up to 3 same-site PDFs whose link says schedule / lineup / map /
   menu / vendors / program (≤ 10 MB) and the largest 1–2 images (≥ 600 px) of schedule / lineup pages go to the model
   as documents / images; thin JS pages keep their `__NEXT_DATA__` / `__NUXT__` / `__INITIAL_STATE__`, WordPress sites
   add The Events Calendar's `/wp-json/tribe/events/v1/events`; lines repeated on 3+ pages (menus, footers) are kept
   once. **Sources that give no text** (a site that blocks readers, needs a sign-in or is down: `scrape.service.NoContent`) are an expected outcome, not an error: the job ends failed with a message saying what to do (`jobs.no_content_message`: another page, pasted text, a flyer; `source_url` / `source_text` for Fill in details; `from_prospect_fields` for a prospect's test event), `result.no_content` is set, `task.ingest.no_content` (warning) is logged and its task run is `skipped`, so no error group opens; exceptions in our code still fail the task run as errors (`scrape/tests_no_content.py`). The website watcher keeps its own fingerprinting (`service._page_text`, unchanged). **Detail-fill pass**
   (`scrape/detail_fill.py`): after the extraction of a crawl (imports and full refreshes), every item / place with an
   empty context gets a focused second look in batches of 15 with only the text that mentions it (Claude Haiku,
   context only, `events.context.normalize`; step "Added details for 38 schedule items"); **Fill in details**
   (`console:event_fill_details`, Ask Attnd `fill_in_details`, a background task card, `IngestJob` kind `details`) runs
   it alone on the event's rows: only empty, unlocked contexts; `source_url` reads another page instead of the event's
   websites and `source_text` adds pasted text (for a site that refuses the reader), and a prospect's test event whose
   pages give nothing reads the prospect's details (`prospects.testing.event_facts`, `result.fallback_text`; the step says so). The readiness / attention checks say "Details on 2 of
   43 schedule items" (and places) with that button. Tests: `scrape/tests_crawler.py`.
   **Dates** (`scrape.diff.create_event_from_extraction`): the event's start from the sources, else the first schedule
   item's (even a past one), never an invented one: with no date at all the start is a placeholder (00:00 of the
   import's day in the event's zone, no end) and `Event.dates_unknown` is set, which keeps the event out of nearby
   search (`events.apis.nearby_events`) and the home page's "Happening near you" until someone sets its start or end
   (`edit_event` / the details form) or a prospect's dates align it; the job's notes say so.
2. **Manual management** — the organizer console (`/console/`) edits everything. Any field a person edits is added to that row's `locked_fields`. An event has an owner plus a team (`EventMember`: admins manage the team and settings, contributors edit content); invites by email work before the person has an account (`EventInvite`, claimed on sign-up/sign-in).
3. **Website watching + AI refresh** — `scrape/watch.py` fingerprints the event's pages (conditional GET + hash of visible text/JSON-LD; every 10 min during the event, hourly the week before, 6-hourly earlier) and runs the AI only on pages that changed, with a minimum gap and daily cap (`WATCH_MIN_AI_GAP_MINUTES`, `WATCH_MAX_AI_RUNS_PER_DAY`). A page that keeps failing backs off (`watch.backoff`: 30 min, 1 h, 2 h… at most a day between checks): a fetch error (403, timeout) or a watched refresh that got no text from the changed page (`watch.read_failed`: the change stays pending, `last_status` "gave no text" on the Website watching card) adds a failure; an unchanged page or a change the AI read (`mark_read`) resets it. `update_mode` review/minor/auto decides what applies itself (removals and locked fields always wait). Manual "Check for updates now" re-crawls everything. The AI re-reads the sources *with the current data* and returns its view; `scrape/diff.py` turns that into a `ChangeSet` of field-level `Change`s. Locked fields become conflicts (unticked), empty AI values never blank data, removals need cited evidence.
4. **Review** — the organizer accepts per change / per field; `apply_changeset` applies atomically, snapshots an `EventRevision` first (rollback from History), and bumps `content_version` once.
5. **Apps follow** — every content change bumps `Event.content_version` (signals in `events/signals.py`); a silent `content_updated` push (to every device with a token) tells apps to refetch `bundle/` with `If-None-Match`; they also poll slowly.
6. **Adaptive layout** — `events/display.py` picks a preset (intimate / standard / festival) from size + spread; organizers override any key in **App layout**; the resolved dict ships in the bundle.
