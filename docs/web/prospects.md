---
kind: reference
summary: Discovery with web search, contacts checked against their pages, test events, outreach rules.
read-when: changing Prospects discovery, contacts, test events or pitches
owns:
  - "prospects/**"
---
# Prospects (staff sales pipeline)

## Prospects (staff only; `prospects/`)

A sales pipeline for the growth plan (offer organizers the free app first, then sell Attnd Studio): find upcoming
events in a region that suit the app (outdoor or mostly outdoor, people walk between several stops), keep the
organizer contacts their own pages publish, and make testing-only copies of them.
- **Access**: `/console/prospects/` (Platform sub-tabs "Prospects" and "Claims" for staff), `is_staff` or superuser, else 404
  (`diagnostics.views.staff_required`; the console's 2FA middleware applies). Tabs: Prospects (search, filters, sort,
  bulk actions, CSV), Runs (Run now, log, cost), Settings.
- **Models** (`prospects/models.py`): `ProspectSettings` (singleton pk 1: region, time zone, themes one per line,
  horizon days, new events per run, schedule on/off + interval days, last run), `ProspectRun` (trigger, status,
  found/new/updated/skipped, cost, log), `Prospect` (event, organizer, dates, city, venue, urls, fit 0–100 + reasons,
  traits, pipeline status, notes, dedupe keys `url_key` (host without www + path) and `name_key` (normalised name +
  year), linked `Event` and `IngestJob`), `ProspectContact` (`source_url` required, `do_not_contact`),
  `ProspectActivity`.
- **Discovery** (`prospects/discover.py`): A) **Claude Sonnet with Anthropic's web search** (`web_search_20260209`,
  `PROSPECT_MODEL`; Haiku can't search; JSON in the reply, `pause_turn` resumed), 5 themes per call;
  B) each unknown candidate (not a known prospect by either key, not an `Event.source_urls`) is read with Studio's
  SSRF-guarded `studio.importer.fetch` + `scrape.service._page_text` (its page plus ≤ 2 same-site about / contact /
  sponsor / vendor pages), then one Claude Haiku structured call (`PROSPECT_SCORE_MODEL`) scores the fit and lists contacts. **Contacts are checked in code**:
  the `source_url` must be a page we fetched and an email / phone is kept only when it is written on that page (never
  guessed). Known prospects are merged (dates, links, blanks), never their status or notes. Cost = `studio.ai.token_cost`
  (`STUDIO_PRICES`) + `PROSPECT_WEB_SEARCH_CALL_USD` per `web_search_call`. A run stops at `PROSPECT_RUN_MAX_MINUTES`,
  at its cap of new events, or at `PROSPECT_DAILY_SPEND_CAP_USD` (all runs, UTC day). `claim` locks the settings row,
  so runs never overlap (a running one older than the time cap + 10 min counts as interrupted).
- **Running it**: "Run now" (a daemon thread in the web dyno, like AI imports), `python manage.py find_prospects
  [--max N]` (inline), or the schedule: `run_scheduled_tasks` calls `prospects.schedule.maybe_run()` (inline, only
  when enabled and `interval_days` have passed since the last run started; off by default; a scheduled run stops
  after 8 minutes so it ends before the next scheduler dyno).
- **Test events** (`prospects/testing.py`): "Create test event" (detail or bulk) queues the normal AI import
  (`IngestJob`, `trigger='prospect'`, `testing_only=True`) owned by the staff member who clicked. The event is
  published, `public=False`, `paid=False` (Demo) and `Event.testing_only=True`: never in `nearby` (`events.apis`),
  never website-watched (`refresh_schedule` off, `watch.due_events` excludes it), never brought into Studio; lookup by
  code / QR and join work. Console badge "Testing only". `testing_only` is not in the API (the contract is unchanged).
  When the job is done the prospect links the event and moves to "Test event created". Nobody is invited or emailed.
- **Outreach rules**: Attnd never emails prospects itself. People who reach out follow CAN-SPAM (identify the sender,
  a physical mailing address, an easy opt-out that is honoured) and never contact a contact marked do not contact (the
  CSV leaves out their email, phone and profile). The dashboard says so. CSV export is formula-safe (`csv_safe`).
