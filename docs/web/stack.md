---
kind: reference
summary: Python/Django/Postgres stack, the Django apps and what each is for, the dependency policy, parked tickets.
read-when: adding a dependency, a Django app or a top-level folder
owns:
  - "attnd/**"
  - "templates/**"
  - "manage.py"
  - "pyproject.toml"
  - "uv.lock"
  - "app.json"
  - "Procfile"
  - "bin/post_compile"
  - ".python-version"
  - "scripts/upgrade_deps.py"
  - "scripts/longpoll_load.py"
  - "scripts/runserver.command"
  - ".github/workflows/upgrade-deps.yml"
---
# Web stack, structure and dependencies

## System Overview

Attnd is an event attendance app. This repo is the single backend for both mobile clients:

- **[attnd-ios](https://github.com/apbeers/Attnd-iOS)** — SwiftUI app
- **[attnd-android](https://github.com/apbeers/Attnd-Android)** — Kotlin/Compose app

Current mobile apps use **API v2** (`/api/v2/`, see `API_V2.md`): one `bundle/` request returns the event, locations, schedule, notifications and the server-resolved **display config**. The v1 events API (`/api/v1/events/`) is retired (410, see API v1 below); `/api/v1/attest/` stays. There is no Django REST Framework — all API views are plain Django views returning `JsonResponse`.

## Dependency policy

Avoid third-party libraries. Use Django and the Python standard library first; the organizer console uses
its own design system (`design/`, docs/web/design-system.md, see Console UX), inline SVG icons
(`console_tags.icon`) and vanilla JS (`console.js`) — no CSS/JS frameworks or CDNs. The MCP server (`mcp_server/`, `docs/web/mcp-design.md`) uses the official MCP Python SDK
`mcp` and `django-oauth-toolkit` (its OAuth server), approved exceptions, always the latest version, pinned in `uv.lock`, bumped with
`scripts/upgrade_deps.py`. Existing server dependencies are kept where the standard
library has no equivalent (Postgres driver, Pillow, the official Anthropic SDK `anthropic` (every AI call, stage C),
the OpenAI SDK (Studio's images only), Google auth, HTTP/2 for APNs via
`httpx[http2]`, CBOR for App Attest and passkeys; `cryptography`, installed with google-auth, verifies App Attest and passkey signatures). The Stripe SDK `stripe` is the one addition (billing, off until its keys exist). Also approved: `dj-database-url` (the Heroku `DATABASE_URL`), `django-cloudinary-storage` (media on Cloudinary), `qrcode` (join QR codes), `beautifulsoup4` (reading organizers' web pages in the importer), `pyjwt` (signed attestation tokens, `attestation/tokens.py`) and `tblib` (tracebacks from parallel test workers). The architecture check's `approved-dependencies` rule holds this list. The public site (`home/`, `join/`) uses the same design system
(its area file `home/static/home/site.css`) — no vendored frameworks, icon fonts or web fonts.
Upgrade Python packages with `uv run python scripts/upgrade_deps.py`; the weekly maintenance runs it with everything else (Python, the Heroku stack, Postgres, Actions, the apps), and `upgrade-deps.yml` is now its manual **Weekly maintenance** workflow ([`docs/ops/weekly-maintenance.md`](../ops/weekly-maintenance.md)). Dependency and GitHub Actions updates come only from that run: none of the three repos has a .github/dependabot.yml (no Dependabot version updates). Dependabot security alerts and security updates stay on (a repository setting).

## Tech Stack

- **Python 3.15** managed with `uv` (`.python-version` says `3.15`, which Heroku's buildpack resolves to the newest
  3.15.x on each deploy, 3.15.3 since Dec 8, 2026; `requires-python = ">=3.15"`). Every dependency is pinned exactly
  in `pyproject.toml`, `stripe` too. Tools pinned outside it: Playwright for the journey (`pip install playwright==…`
  in `journey.yml`) and the screenshot stories (`npm install playwright@…` in `web.yml` / `story.yml`); CI installs
  the newest `uv`, and `scripts/dev_db.sh` runs `postgres:18` (the newest 18.x when pulled)
- **Django 6.1** (no DRF)
- **PostgreSQL 18** in CI and locally, Heroku Postgres (essential-0) in production (still **17.10** on Dec 11, 2026, until the upgrade in `SETUP.md` → Keeping Heroku current): CI (`postgres:18` service) and local dev/tests (`scripts/dev_db.sh`, Docker). No SQLite: without `DATABASE_URL` the settings point at the local `postgres://attnd:attnd@localhost:5432/attnd`
- **Cloudinary** for media storage in production (falls back to local filesystem)
- **Whitenoise** for static files
- **Gunicorn** with its own **ASGI worker** (no extra dependency): `attnd/asgi.py` = Django's WSGI app on a
  fixed pool of `WEB_THREADS` (4) threads (`attnd/wsgi_bridge.py`: the same middleware and views as under gthread)
  behind `attnd/longpoll_asgi.py`, which lets the preview phones' `changes/` and Ask Attnd's `?wait=` long-polls wait
  on the event loop (no thread, no DB connection; one poller per process checks every waiter in two queries every
  0.5 s; ≤ 500 per process) and then hands them to Django marked as waited. `attnd/wsgi.py` still works (the views keep
  their thread-based wait, ≤ 2). Numbers: `docs/archive/db-review.md` → Async server. Tests: `attnd/tests_asgi.py`.
- **psycopg 3** with Django's connection pool (`psycopg[binary,pool]`, `DB_POOL` on by default, `DB_POOL_MAX` 12 in
  the web process and 3 per manage.py process, statement / lock timeouts per connection; essential-0 allows 20
  connections in all: [performance.md](performance.md) → Database connections); **database cache** (`django_cache` table `attnd_cache`, made by
  `createcachetable` in the release phase) for rate limits and shared caches, `caches['local']` (LocMemCache) for
  per-process rebuildable ones (the bundle, the diagnostics size)
- **Outside web pages** (`attnd/fetch.py`, the standard library's `urllib`): one SSRF-guarded fetcher for the AI
  import's crawl and place images (public hosts only, every redirect checked, size caps), sending the honest
  `AttndBot/1.0 (+https://attnd.app/bot)` user agent, browser `Accept` / `Accept-Language` / gzip headers and 20 s
  timeouts; an HTTP error keeps its status (`FetchError.status`) for the crawl's log. Website watching
  (`scrape/watch.py`, httpx) sends the same headers.
- **IP geolocation** (`attnd/geoip.py`): a standard-library reader of the MaxMind DB format over the free DB-IP Lite
  city and ASN files (no `maxminddb` dependency); the Python buildpack's `bin/post_compile` hook downloads the month's
  files into the slug (`var/geoip/`, ~120 MB city + ~10 MB ASN unpacked, never fails the build), the web process refreshes it in a thread when
  a new month starts, `manage.py update_geoip` fetches it locally. Tests write tiny files with `attnd.testing.write_mmdb`
- **Heroku** (Cedar generation, `heroku-26` stack, Basic dynos) deployment via `Procfile`

## Project Structure

```
attnd/          # Django project: settings, root urls.py, wsgi/asgi
events/         # Core models + entire REST API (apis.py, urls.py)
console/        # Organizer console (/console/): AI create, editors, review, layout, push, history, team; components/ (pieces drawn once for pages and the Ask Attnd chat)
home/           # Marketing/landing pages
join/           # /join/<code>/ redirect + AASA & assetlinks well-known files
scrape/         # AI import/refresh: crawl + Claude extraction, jobs, diff/changesets
attestation/    # Apple App Attest + Google Play Integrity + JWT issuance
credit/         # AI credit: the AiSpend ledger, monthly limits, overrides, the staff AI spend page
diagnostics/    # API-013/014: debug log uploads, crash reports, R8 retrace, request log middleware, staff panel
studio/         # Attnd Studio (admins only): AI-designed event websites hosted on SITES_HOST, flyer art, app look
prospects/      # Staff only: sales pipeline (web-search discovery of events that suit the app, organizer contacts, test events)
agent/          # Ask Attnd: the console's AI agent (registry of console views, internal requests, run loop, panel)
background/     # django.tasks on our own Postgres queue (F5): DatabaseBackend, QueuedTask, run_tasks
journey/        # Dev only: the customer journey's run API, test festival site and Playwright runner (journey/web/, CI only); docs/system/journey.md
public/         # Files served at root by Whitenoise (robots.txt, favicon.ico + icons + site.webmanifest from scripts/make_icons.py)
brand/          # app-icon-1024.png: the source of every website icon (scripts/make_icons.py)
```

## Tickets: parked on git branch `parked/tickets`

Attnd Tickets (API-017: Stripe Checkout + Connect, QR tokens, Wallet passes, door mode) was moved off `develop` on
Nov 19, 2026. The whole `tickets/` app, its settings, URLs, console tools,
Studio element, AI drafts, tests, CI steps and spec are on the git branch **`parked/tickets`** (cut from `develop`
before the removal, tag `tickets-parked-2026-11-19` on the same commit). On `develop` the bundle's `event.tickets_url` and
`bundle.tickets` stay in v2 and are always `null` (installed apps decode them; `events/tests_contract.py` checks it);
the `tickets/` and `door/` endpoints are gone. Restore by merging or cherry-picking from that branch.
