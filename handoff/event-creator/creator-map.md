# Event creator map (attnd-web develop fc721f2, read Dec 4 2026)
- Chain: MCP create_test_events (prospects/views.py:93) -> prospects/testing.py:create_test_event (118) -> IngestJob KIND_CREATE -> scrape/jobs.py _run_create (457): service.scrape_event (crawl, _extract, detail fill, _enrich_with_places) -> diff.create_event_from_extraction -> testing.align_job_dates -> watch.sync_pages, theme -> job_finished links prospect.
- Fetch: attnd/fetch.py plain urllib, UA "AttndStudio/1.0", no JS rendering. crawler.py MAX_PAGES 40, MAX_SECONDS 120, same host only (www stripped, no subdomains), depth 2, OTHER_HOST_PAGES 8, sitemaps, PDFs <=3 same host with schedule/map/menu words, tribe events API. NoContent only when no text at all -> fallback to prospect facts(); a 200 bot/challenge page with text never falls back.
- AI: _extract service.py:367 Haiku (AI_MODEL default claude-haiku-5-5), effort medium, max_tokens 48000; sources truncated 200K chars; schema EVENT_SCHEMA; "Coordinates null unless explicitly given".
- Dates: AI start_time, else earliest item, else import day 00:00 dates_unknown. Prospect start/end -> align_dates shifts by day difference.
- Geocoding (_enrich_with_places service.py:528): event pin only if AI gave none: Geocoding API on "name + address", no region bias, no city/prospect fallback. Places: geocode own address if differs; else Places Text Search "loc_name event_name" biased 50 km around event pin; >50 km dropped; failures leave null.
- Items: skipped without parseable start_time (diff.py:622). Items link to places by name (>=0.9 similarity).
- Detail fill in import skipped on fallback path. fill_in_details adds context only, never items/places/times/coords.
- Concurrency MAX_RUNNING 3 per process; STALE_AFTER 15 min.
- Tests: prospects/tests_imports.py, prospects/tests.py, scrape/tests_crawler.py, tests_no_content.py, scrape/tests.py, tests_steps.py.
