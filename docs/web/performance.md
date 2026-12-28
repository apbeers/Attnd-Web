---
kind: reference
summary: Search, front-end loading, bundle caching, gzip, Lighthouse passes, database review rules.
read-when: touching hot paths, the bundle, page loading or adding indexes
owns:
  - "attnd/search.py"
  - "attnd/dbconfig.py"
  - "attnd/middleware.py"
  - "events/tests_perf.py"
  - "events/request_counts.py"
---
# Performance

## Performance

- **Search** (`attnd/search.py`, F3): Postgres full text (English stemming, weighted fields, `websearch`) plus pg_trgm
  word similarity (≥ 0.3, typos) in one query; Ask Attnd's `search_events` (an event's own fields, its locations and
  schedule items) and the Prospects search use it.
- **Console front end** (H): `console.js`, `tz.js`, `passkeys.js` and `maps.js` load in `<head>` with `defer` (page
  scripts in `{% block scripts %}` use `defer` too; inline page scripts that need them wait for `DOMContentLoaded`). Ask Attnd's `agent.js` (~1,500 lines) loads lazily through `agent/agent-loader.js`: at
  once on the full-screen page, when the panel was open on the previous page or while a run is active
  (`sessionStorage attnd.agent.active`), else on the launcher's hover / focus / click or an "Add with AI" click
  (replayed once loaded). Polling backs off: Ask Attnd 1.5 s → 6 s while nothing changes, 15 s in a hidden tab; the
  task tray's fallback 10 s hidden. Root files (`public/`): icons `max-age=86400` + a week stale-while-revalidate,
  robots / manifest an hour (`attnd/static_headers.py`). Console thumbnails go through Cloudinary transforms
  (`app_image_url` kinds `thumb` 96, `preview` 192) with `loading="lazy"` and sizes. `django.contrib.humanize`
  (`naturaltime`, `intcomma`) for "… ago" and counts. Not done: splitting `agent.js` into modules (ROADMAP).
- **Bundle** (`events/apis_v2.py`): with `If-None-Match` the 304 is answered from `content_version` alone (one
  query, the bundle is never built); the serialized bundle is cached per (event, content_version, origin) for 5 min
  in Django's cache; a device's `last_seen` is written at most every 10 min by polls (a new build, catalogue version
  or App Clip state from the headers joins the same single UPDATE's condition, so it is written on the first poll).
- **gzip**: `attnd.middleware.CompressionMiddleware` (after WhiteNoise) compresses text responses (API JSON, HTML;
  the DEMO bundle 22 KB → 4 KB) and keeps ETags strong, because every view compares `If-None-Match` exactly.
- **Images for the apps**: v2 rewrites Cloudinary image URLs to `f_auto,q_auto,c_limit,w_<n>` (locations 1200,
  logo 512, flyer 2000; `content.app_image_url`); other hosts, PDFs and GIFs are untouched.
- **API request counts** (`events/request_counts.py`, `ApiRequestDay`: UTC day × method × route × platform × app
  version → requests, exact, `/api/v2/` only, for the deprecation check in
  [`platform-and-billing.md`](platform-and-billing.md)): `ApiCountMiddleware` (after the request log) adds 1 to an
  in-memory dict under a lock after the view (route = the URL pattern with ids as `{id}`, as the request log and
  endpoint timings name it); one daemon thread per process writes it every 60 s (sooner at 2,000 keys, and once more
  at exit) as one `INSERT … ON CONFLICT DO UPDATE SET count = count + EXCLUDED.count` in key order, so flushes from
  several processes add up exactly; a failed write puts the counts back for the next flush; a hard kill loses at most
  a minute. Only authenticated requests, never CI keys or `ci-…` devices. Platform: the attestation token, else the
  User-Agent; app version: `X-Attnd-App-Version` when an app sends it (none does yet), else the device the request
  names: join/ and devices/ hand theirs over, bundle/ and changes/ look `X-Device-Id` up once per device per process
  and hour (one primary-key read, cached, 20,000 devices at most); nearby/, lookup/, usage/ and the uploads count
  without a version. Cost in the request path: a dict update (no write); in tests `API_REQUEST_COUNTS = 'off'`
  (`manual` where a test checks it). Tests: `events/tests_versions.py` (concurrent writers stay exact).
- Usage counts are one `INSERT … ON CONFLICT` per batch (`events/usage.py`). Console lists count related rows with
  subqueries, never with joins + DISTINCT (the dashboard took 1.7 s on the DEMO event that way).
- Query-count regression tests: `events/tests_perf.py`.
- **Lighthouse pass**: the console's manifest is public (browsers fetch it without cookies); every page
  has exactly one `<main>` (`attnd/tests_landmarks.py`; Studio's check flags sites without one and its autofix wraps
  the content); console / accounts / admin pages say `noindex` on every host (meta + `X-Robots-Tag`,
  `middleware.private_path`) and carry no canonical; Maps JS loads only `marker` up front, `places` on an address
  field's focus, drops the Roboto stylesheet it injects, and the event map starts as a Static Maps JPEG (size × DPR)
  that becomes interactive on hover / focus / touch or when idle on screen (needs the Maps Static API on the browser
  key, SETUP.md); attndReveal's pulse / glow / collapse and the chat's pulses animate only opacity / transform
  (`.reveal-ring`, `::after` rings); collectstatic minifies our own CSS (`attnd/static_storage.py`, comments and
  whitespace only; JS not minified: no safe stdlib minifier, gzip / brotli apply). Second pass (Nov 22, 2026,
  measured signed in as the dev-only `lighthouse-test@attnd.app`, SETUP.md): `/console/sw.js` public (a cookie-less
  fetch was a redirect registration refused); status fills read at 4.5:1 in both modes (`--color-on-success / -info /
  -danger`, `console/tests_contrast.py`); headings in order on Schedule, Team, Metrics, History (components use h2 on
  pages, their old level in the chat); the full-screen chat places chat and canvas by grid column (the canvas jumped
  when the chat arrived, CLS 0.57); `/brand/` absolute canonical + description (`home/tests_seo.py`); home.js
  remembers a Geolocation 404 for a day. **Studio sites**: attnd.js fixes unreadable text in its elements (dark or white,
  whichever reads), merges map pins closer than 32px into a numbered pin that zooms in, lazy map tiles with sizes;
  served pages get Google Fonts preconnects; site CSS / JS / attnd.js carry strong ETags + stale-while-revalidate; the
  pre-publish check adds button / link names, field labels, frame titles, zoom blocked, unsized / eager / oversized
  images, render-blocking head scripts and Google Fonts (headings and meta description now warnings), and Fix
  automatically adds frame titles, a zoomable viewport, aspect-ratio for assets of known size, lazy loading after the
  first three images, defer on head scripts (pages without inline scripts only) and fonts preconnect + display=swap;
  the designer's prompt and every site style carry the same rules.
  Third pass (Nov 22, 2026, the staff pages, measured as the dev-only staff account `lighthouse-staff@attnd.app` with
  `manage.py seed_staff_volume` volume, SETUP.md): long staff lists are paged 50 at a time with Newer / Older links
  that keep the filters (`console/paging.py` + `console/_pager.html`: Diagnostics sessions and reports, Emails,
  Prospects, Claims; they used to draw the first 200–300 rows and drop the rest; CSV exports stay complete); the
  Customers list loads AI-limit overrides once (`ledger.monthly_limit(user, override, settings_row)`, 51 → 10 queries);
  the Architecture page reads the source tree once per process (`architecture.called_hosts`, os.walk pruning `.venv`);
  Site styles previews get their `srcdoc` only near the screen (`iframe[data-srcdoc]`, console.js
  `enhanceLazyFrames`; Chrome's `loading=lazy` doesn't defer srcdoc frames); the Components gallery rows use
  `content-visibility: auto` (phone_check.cjs turns it off to measure) and row components sit in a `<ul>`; table
  headers always have text (`visually-hidden` for action columns) and headings step down one level.
  `platform_admin/tests_staff_pages.py` keeps paging, query / size budgets, the Customers query count, headings and
  header text for every staff page.
- **Database review**: covered FK indexes off (`db_index=False` where a composite starts
  with the column), partial indexes for live preview phones, due notifications and nearby events, the task feed's
  `(created_by, -created_at)` / `finished_at`, JSON shape CHECKs (`attnd.db.json_is`), `push.reach(event)` (one
  aggregate for the phones a notification reaches). New JSON columns get a `json_is` check; new FKs whose column
  starts a composite index get `db_index=False`.
- **Database connections** (`attnd/dbconfig.py`, read by settings; launch audit, Dec 11, 2026: the pool ran dry on
  production on Nov 30 and Dec 6, "couldn't get a connection after 20 s", failing the sitemap and AI imports).
  Production is one web process (gunicorn's ASGI worker, `attnd/wsgi_bridge.py`, `WEB_THREADS` 4 request threads)
  on essential-0, which allows 20 connections in all:
  - **Pools**: the web process up to `DB_POOL_MAX` 12 (its 4 request threads plus the background threads: up to 3 AI
    import runners, Ask Attnd and Studio runs, place images, music links, the log capture and request-count
    flushers); every `manage.py` process (release phase, Heroku Scheduler, a worker or tasks dyno, one-offs) up to
    `DB_POOL_MAX_COMMAND` 3, so web + two commands stay under 20. A request waits `DB_POOL_TIMEOUT` 10 s for a free
    connection, then fails; a `manage.py` process waits `DB_POOL_TIMEOUT_COMMAND` 30 s. Connections are checked before
    use (`ConnectionPool.check_connection`); extra ones close after 30 idle minutes, each is replaced after an hour.
  - **Warm connections**: opening a connection to essential-0 stalls for seconds at times (p50 ~100 ms, bursts of
    1-7 s; queries on an open connection stay ~1 ms), so the web pool keeps `DB_POOL_MIN` (default `WEB_THREADS`, 4)
    connections open and replaces them in the background: a request doesn't open one itself.
  - **Timeouts** (libpq start-up options, so a pooled connection never carries another process's setting): web
    `statement_timeout` 30 s (`DB_STATEMENT_TIMEOUT_MS`); other commands 5 min (`DB_JOB_STATEMENT_TIMEOUT_MS`);
    `migrate` no statement limit but `lock_timeout` 10 s (`DB_MIGRATE_LOCK_TIMEOUT_MS`): a migration that would wait
    behind live traffic, and make every request queue behind it, fails the release instead (run it again, or split
    it); `idle_in_transaction_session_timeout` 60 s everywhere. A cancelled statement is an `OperationalError` like
    any other database error (logged, 500).
  - **Threads give their connection back**: every thread started in the web process closes its connection in its
    `finally` (`connection.close()` returns it to the pool; a thread that ends holding one never does), long-lived
    flushers between batches; `attnd/tests_dbconfig.py` checks every module that starts a thread.
  - **The sitemap** (`home/sitemaps.py`) reads at most 5,000 events (three columns, newest first, one query) and is
    cached an hour per process (`caches['local']`), so crawlers never queue for connections.
  - Platform → Jobs shows the connections in use against the limit and the pool's size (`platform_admin/jobs.py`).
