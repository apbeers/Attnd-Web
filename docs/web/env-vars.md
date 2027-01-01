---
kind: reference
summary: Every environment variable the server reads, with its default.
read-when: adding or changing a setting read from the environment
owns:
  - "attnd/settings.py"
---
# Environment variables

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Django secret key (startup fails without it unless `DEBUG`/`CI`) |
| `SECRET_KEY_FALLBACKS` | No | Comma-separated old secret keys while rotating `SECRET_KEY` (remove after two weeks) |
| `ALLOWED_HOSTS_EXTRA` | No | Comma-separated extra hostnames to serve (default: only `SITE_URL`'s host, www for attnd.app, `SITES_HOST`) |
| `PERMISSIONS_POLICY` | No | The Permissions-Policy header (default switches off camera, microphone, payment, USB…) |
| `DEBUG` | No | Set to any truthy value to enable debug mode |
| `API_KEY` | Yes | Static bearer token for mobile API auth |
| `STATIC_API_KEY_ENABLED` | No | Default `1`; `0` on production after the first release (SETUP 4d) turns `API_KEY` off |
| `CI_API_KEYS` | No | Comma-separated CI keys (≥ 32 chars) for the live integration tests: DEMO event only, also with the static key off (API-008, SETUP "CI keys") |
| `DATABASE_URL` | Prod | PostgreSQL connection string |
| `CLOUDINARY_URL` | Prod | Cloudinary connection string |
| `AZURE_STORAGE_ACCOUNT` | No | Azure only: the storage account that holds uploads (attnd/azure.py); replaces Cloudinary ([azure.md](../ops/azure.md)) |
| `ACS_CONNECTION_STRING` | No | Azure only: Communication Services' connection string; email goes through it instead of Mailgun |
| `ACS_EVENTS_KEY` | No | Azure only: the key in `/email/azure/<key>/`, where Event Grid posts delivery reports; unset = off (404) |
| `FIRST_EVENT_ID` | No | A new database numbers its events from there (`manage.py start_event_ids`) |
| `GOOGLE_PLACES_API_KEY` | No | Location image fetching during scrape |
| `INDEXNOW_KEY` | No | IndexNow key (8–128 letters, digits, `-`), production only: ping search engines about changed public pages (attnd/indexnow.py) |
| `GOOGLE_PLACE_PHOTOS` / `GOOGLE_PHOTOS_DAILY_MAX` | No | API-031 live Google place photos (default on with the key; `0` = off) / loads per Pacific day (2000; each load is 2 billed calls) |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | Email | Mailgun SMTP credentials for the sending domain (`postmaster@mg.attnd.app` on prod; dev uses its sandbox). No password = mail goes to the log. They feed Django 6.1's `MAILERS` (settings `EMAIL_ENABLED`, `EMAIL_SMTP_OPTIONS`); the deprecated `EMAIL_*` Django settings aren't used |
| `MAILGUN_WEBHOOK_SIGNING_KEY` / `EMAIL_LOG_DAYS` | No | Mailgun's webhook signing key (delivered / bounced events in the Emails log; unset = the webhook is off) / the log's retention (90) |
| `DEFAULT_FROM_EMAIL` | No | Default `Attnd <noreply@mg.attnd.app>` |
| `SITE_URL` | No | Base URL for links in emails, default `https://attnd.app` (dev: `https://dev.attnd.app`) |
| `ENVIRONMENT` | No | Which server this is: `production`, `dev` or `local` (anything else fails at startup). Unset = derived from `SITE_URL`'s host: attnd.app / www.attnd.app → `production`, dev.attnd.app → `dev`, anything else → `local`. `attnd/environment.py` (`is_production()`, `is_dev()`, `name()`) is the only place that decides it: indexing and IndexNow, PROD / DEV in staff-alert references and the logs' `env`, the MCP pages' dev notice, the showcase default, the journey and its pushes (never on production), test-billing deletes and `seed_staff_volume`; the `environment-from-helper` architecture rule rejects new host comparisons. attnd-web: `production`, attnd-dev: `dev` |
| `SIGNUPS_OPEN` | No | Default on: anyone signs up and makes demo events (20 phones each, API-025). `0` = invited emails only (console.signups) |
| `FREE_DEVICE_LIMIT` / `NEW_ACCOUNT_DAILY_IMPORTS` | No | API-025 phones per unpaid event (20) / AI imports a day for accounts under a week old (3) |
| `SHOWCASE_EVENTS` | No | The home page's showcase events: unset = dev.attnd.app and DEBUG only; `1` / `0` overrides |
| `JOURNEY_CI_KEY` | No | Dev only: turns on the customer journey (`/journey/`: the run API's bearer key, the test festival site, `AttndBot` allowed on `/journey/site/` in robots.txt). Unset = every journey URL answers 404; production always 404 whatever its config. The CI staff account's `JOURNEY_STAFF_EMAIL` / `_PASSWORD` / `_TOTP` sit beside it on attnd-dev, read by `manage.py journey_staff_account` and the workflow ([system/journey.md](../system/journey.md)) |
| `SEE_IT_WORK` | No | Default off: See it work (`/see-it-work/`, `/see-it-work/try/`, the story-build polling, the remote-control sandbox) answers 404, has no home-page nav link, is out of the sitemap and the scheduler skips its sandbox step. `1` on dev.attnd.app; the embed widget and pitch pages work either way ([home-and-onboarding.md](home-and-onboarding.md)) |
| `CHAT_DEFAULT_ON` | No | Default on: new accounts open the console in the full-screen chat (off in tests) |
| `ADMIN_EMAILS` | No | Comma-separated; the fallback for internal emails (staff alerts, the monthly AI spend alert) when nobody is given the role's permission (both apps: `andrew@attnd.app`) |
| `STAFF_ALERT_EMAILS` | No | Comma-separated; get every staff alert on top of each kind's permission holders (both apps: `andrew@attnd.app`; [emails.md](emails.md) → Staff alerts) |
| `STAFF_ALERTS_OFF` | No | Comma-separated staff alert kinds that don't send on this server (e.g. `visitor,visitor_digest`; `all` = none send), over Platform → Staff alerts' switches; unset = the switches decide |
| `STAFF_ALERT_TIME_ZONE` | No | The owner's day for staff alerts (the visitor digest, the weekly summary, "once a day" throttles, Platform → Visitors); default `America/Los_Angeles` |
| `STAFF_ALERT_VISITORS_PER_DAY` | No | At most this many new-visitor alerts in 24 hours (default 20; the daily digest has everyone) |
| `EMAIL_QUIET` / `STAFF_ALERTS_COMBINE` | No | `1` / `0`: send only emails somebody asked for (default: on dev only) / `0` = every staff alert is its own email (default combined) |
| `STAFF_ALERT_DAYS` | No | Days the staff alert log is kept (default 90) |
| `VISIT_DAYS` | No | Days real visitor sessions are kept (default 90; [emails.md](emails.md) → Visitors) |
| `GEOIP_PATH` | No | The DB-IP Lite IP-to-city file (MaxMind DB format) for a visitor's rough place and the geo-block monitor; default `var/geoip/dbip-city-lite.mmdb`, which the build downloads (`bin/post_compile`); missing = no place ([security.md](security.md) → Rough location) |
| `GEOIP_ASN_PATH` | No | The DB-IP Lite IP-to-ASN file (MaxMind DB format) for the network owner a visitor journey's bot score reads; default `var/geoip/dbip-asn-lite.mmdb`, which the build downloads (`bin/post_compile`); missing = no network owner ([security.md](security.md) → Rough location) |
| `GEOIP_REFRESH_DIR` | No | Where the monthly in-process refresh writes a newer file (default the temp directory; the slug's copy stays until the next deploy) |
| `GEO_BLOCK_MODE` | No | `off`, `monitor` (count non-US requests, block nothing); unset = `monitor` on dev, `off` elsewhere. `enforce` isn't built and acts as `monitor` ([security.md](security.md) → Geo-block monitor) |
| `DEPLOY_ALERT_SECRET` | No | Shared with the GitHub environment secret of the same name: signs the deploy workflow's failure notice (`deploy_failed` staff alert); unset = the endpoint is off (404) |
| `EMAIL_ALLOWED_RECIPIENTS` | No | Comma-separated addresses/@domains; when set, nobody else is emailed (for dev) |
| `MAILGUN_*` | — | Set by the Mailgun add-on (SMTP server/port, API key, sandbox domain) |
| `APPLE_APP_BUNDLE_ID` | Prod | For App Attest verification |
| `APPLE_TEAM_ID` | Prod | For App Attest verification |
| `APPLE_ATTEST_ENVIRONMENT` | No | `production` (default) or `development` |
| `ANDROID_PACKAGE_NAME` | No | Default `com.arcu.attnd`; Play Integrity, Play links |
| `IOS_APP_STORE_URL` | No | Default `https://apps.apple.com/us/app/attnd/id1470627406`; join links, download badges, the update screen. Google Play is `https://play.google.com/store/apps/details?id=<ANDROID_PACKAGE_NAME>` (`ANDROID_PLAY_STORE_URL`); both are in every template's context (`console.context_processors.store_links`) |
| `APP_MIN_VERSION_IOS` / `_ANDROID` | No | Older builds get the blocking update screen (API-003) |
| `APP_LATEST_VERSION_IOS` / `_ANDROID` | No | Older builds get a dismissible "update available" banner |
| `APP_UPDATE_MESSAGE` | No | Custom text for the update screen and banner |
| `SUPPORTED_API_VERSIONS` | No | Default `2` (v1 retired, API-020); apps on other versions are told to update and `/api/vN/` returns 410 (`/api/v1/attest/` is unaffected) |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Prod | Google service account for Play Integrity |
| `ATTESTATION_JWT_SECRET` | Prod | Secret for signing attestation JWTs |
| `ATTESTATION_JWT_TTL_HOURS` | No | JWT lifetime in hours, default 24 |
| `OPENAI_API_KEY` | No | Only Studio's image generation (and its optional OpenAI text provider) |
| `AI_MODEL` / `AI_SMART_MODEL` | No | Claude for everything outside Ask Attnd's loop and Studio (`attnd/claude.py`): default `claude-haiku-5-5` (imports, website checks, tags, vision, form fills, scores) / `claude-sonnet-5-6` |
| `INGEST_RUN_INLINE` | No | `1` (default) run AI jobs in web dyno; `0` = worker dyno only |
| `APNS_AUTH_KEY` / `APNS_KEY_ID` | Push | APNs .p8 key contents and key ID |
| `APNS_TEAM_ID` / `APNS_TOPIC` | No | Default to `APPLE_TEAM_ID` / `APPLE_APP_BUNDLE_ID` |
| `APNS_CLIP_TOPIC` | No | The App Clip's bundle id for its pushes (API-019), default `<APNS_TOPIC>.clip` |
| `APNS_USE_SANDBOX` | No | Truthy for development-signed builds |
| `FCM_PROJECT_ID` | Push | Firebase project ID |
| `FCM_SERVICE_ACCOUNT_JSON` | No | Defaults to `GOOGLE_SERVICE_ACCOUNT_JSON` (needs Firebase Messaging permission) |
| `DIAGNOSTICS_MAX_MB` | No | Size cap of the diagnostics tables, default `250` (API-013) |
| `DIAGNOSTICS_DEV_DAYS` / `DIAGNOSTICS_DEBUG_DAYS` | No | Log retention for dev builds / production debug mode, default `7` / `14` |
| `DIAGNOSTICS_SESSION_MAX_ENTRIES` | No | Entries per debug session per 10 minutes, default `20000` |
| `DIAGNOSTICS_MAX_SYMBOL_FILES` | No | Android R8 mappings kept, default `20` |
| `GITHUB_SYMBOLICATE_TOKEN` | No | Fine-grained GitHub token (Attnd-iOS, Actions: read and write) for the panel's Symbolicate (SETUP.md step 14) |
| `GITHUB_SYMBOLICATE_REPO` / `GITHUB_SYMBOLICATE_REF` | No | Default `apbeers/Attnd-iOS` / `main` |
| `SITES_HOST` | No | Attnd Studio's sites domain (no scheme): `attnd.site` (production) / `dev.attnd.site` (dev) once their DNS and certificates are live (SETUP.md). Default: the Heroku app's herokuapp.com hostname for attnd.app / dev.attnd.app, `127.0.0.1:8000` with `DEBUG`. With a real domain set, the old herokuapp.com host (`OLD_SITES_HOST`) only answers 301s from a site's path to the same path on `SITES_HOST` (`studio.middleware`; console, API, accounts, static: 404). Every address (`website_url`, the console) follows it; after a change run `manage.py refresh_site_addresses` (bumps the content version of events with a published site, so the apps' cached bundles refresh) |
| `STUDIO_BETA_EMAILS` | No | Comma-separated emails that also get Studio (an explicit override; Studio is otherwise staff/superusers only), default empty |
| `ANTHROPIC_API_KEY` | Yes | Every AI call (stage C): Ask Attnd on Claude Haiku 5.5; Studio uses Claude (`STUDIO_ANTHROPIC_MODEL`, default `claude-sonnet-5-6`) per `STUDIO_AI_PROVIDER=auto/openai/anthropic` (auto = when the key is set). Set on dev and production: both Studio and Ask Attnd run on Anthropic |
| `STUDIO_ANTHROPIC_MODEL` | No | Studio's Claude model, default `claude-sonnet-5-6` ($2 / $10 per MTok; dev and production set it explicitly, so it must say `claude-sonnet-5-6` there too) |
| `STUDIO_OPENAI_MODEL` / `STUDIO_OPENAI_FALLBACK_MODEL` | No | Default `gpt-5.5` / `gpt-5` |
| `STUDIO_IMAGE_MODEL` / `STUDIO_IMAGE_FALLBACK_MODEL` | No | Default `gpt-image-2` / `gpt-image-1` (asset descriptions use `AI_MODEL`) |
| `STUDIO_DAILY_SPEND_CAP_USD` | No | Studio AI spend per event per UTC day, default `10` (a full import is ~$2–4) |
| `STUDIO_MAX_STEPS` / `STUDIO_PREVIEW_LINK_DAYS` | No | Model calls per AI run (24) / private preview link lifetime (7 days) |
| `STUDIO_IMPORT_MAX_STEPS` / `STUDIO_RUN_MAX_MINUTES` | No | Model calls per import run (40) / wall clock per run (25 min; stops and keeps the work) |
| `STUDIO_IMPORT_SECONDS` / `STUDIO_IMPORT_MAX_MB` | No | Per import run: time (300 s) and bytes (150 MB) for crawling the old site and copying its files |
| `PROSPECT_MODEL` / `PROSPECT_SCORE_MODEL` | No | Prospects discovery (staff): the web search on `claude-sonnet-5-6`, the fit score on `claude-haiku-5-5` |
| `PROSPECT_DAILY_SPEND_CAP_USD` | No | AI spend of all prospect runs per UTC day, default `5` |
| `PROSPECT_RUN_MAX_MINUTES` | No | Wall clock per prospect run, default `20` (stops and keeps what it found) |
| `AGENT_ANTHROPIC_MODEL` | No | Ask Attnd on Anthropic, default `claude-haiku-5-5` |
| `AGENT_REFUSAL_MODEL` | No | The model a run continues on when Claude Haiku declines it, default `claude-sonnet-5-6` |
| `APPLE_MUSIC_KEY_ID` / `APPLE_MUSIC_PRIVATE_KEY` | No | API-030 artist links: the MusicKit key's id and the whole `.p8` (team = `APPLE_TEAM_ID`); unset = no lookups (SETUP step 20) |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` | No | Billing: Stripe Checkout, Customer Portal and the signed webhook; unset = "Payments aren't set up yet" (SETUP open tasks) |
| `PLAN_SUGGESTIONS_MODEL` | No | API-021 "Plan your day" suggestions, default `claude-haiku-5-5` (needs `ANTHROPIC_API_KEY`; without it the deterministic fallback is used) |
| `AI_MONTHLY_CREDIT_USD` / `AI_VISITOR_CREDIT_USD` / `AI_PLATFORM_ALERT_USD` / `AI_DAILY_ALERT_USD` | No | First values of the staff-editable AI limits (credit/): monthly credit per person (30), visitor allowance (5), monthly platform alert (100), daily spend staff alert (20); the database row wins once saved, as for the per-day caps below |
| `AGENT_DAILY_SPEND_CAP_USD` | No | Ask Attnd AI spend per person per UTC day, default `2` |
| `AGENT_MAX_STEPS` / `AGENT_RUN_MAX_MINUTES` | No | Model calls per run (40) / wall clock per run while it works (15 min) |
| `AGENT_EFFORT` | No | Ask Attnd's reasoning effort, one for every call of a run and the whole conversation (so the prompt cache holds), default `medium`. Replaces `AGENT_PLANNING_EFFORT` (still read as a fallback) and `AGENT_STEP_EFFORT` (ignored) |
| `AGENT_MAX_ATTACHMENT_MB` | No | Files attached in the Ask Attnd chat, default `15` |
| `MCP_ENABLED` | No | The MCP server and its OAuth endpoints (docs/web/mcp-design.md): on in DEBUG and tests; `1` on dev.attnd.app; production off until the owner signs off |
| `MCP_GRANT_MAX_DAYS` / `MCP_GRANT_IDLE_DAYS` | No | An MCP connection's maximum age (90) / how long an unused refresh token lasts (30) |
| `MCP_CIMD_HOSTS` | No | Hosts whose Client ID Metadata Documents may identify an MCP client, default `claude.ai,claude.com` |
| `TASKS_BACKEND` | No | `threads` (default) or `database` (django.tasks on the Postgres queue, F5; scale the `tasks` dyno or rely on the scheduler) |
| `DB_POOL` / `DB_POOL_MAX` | No | psycopg 3 connection pool on (default `1`) / its size in the web process (default `12`) |
| `DB_POOL_MAX_COMMAND` | No | the pool's size in every `manage.py` process: release phase, scheduler, worker / tasks dynos, one-offs (default `3`) |
| `DB_POOL_TIMEOUT` | No | seconds a request waits for a free pooled connection before it fails (default `10`) |
| `DB_POOL_MIN` | No | connections the web process keeps open (default `WEB_THREADS`, 4; never above `DB_POOL_MAX`) |
| `DB_POOL_TIMEOUT_COMMAND` | No | seconds a `manage.py` process waits for a pooled connection (default `30`) |
| `DB_STATEMENT_TIMEOUT_MS` | No | Postgres `statement_timeout` for the web process (default `30000`; `0` = none) |
| `DB_JOB_STATEMENT_TIMEOUT_MS` | No | `statement_timeout` for `manage.py` commands other than `migrate` (default `300000`; `0` = none) |
| `DB_MIGRATE_LOCK_TIMEOUT_MS` | No | `lock_timeout` for `migrate` (the release phase; default `10000`); it has no statement limit |
| `DB_IDLE_IN_TRANSACTION_TIMEOUT_MS` | No | `idle_in_transaction_session_timeout` everywhere (default `60000`) |
| `CACHE_BACKEND` | No | `database` (default, the `attnd_cache` table) or `locmem` |
| `EVENT_COVERS_DAILY_CAP_USD` | No | The home page gallery's card covers (events/covers.py): Wikimedia checks + AI pictures per UTC day, default `2` |
| `PLACE_IMAGES_ENABLED` / `PLACE_IMAGES_DAILY_CAP_USD` | No | Place images found automatically (API-022), default on (needs `ANTHROPIC_API_KEY`) / `1` USD per UTC day for every look |
| `CSP_MODE` | No | `enforce` (default), `report` (Report-Only header, nothing blocked) or `off` |
| `ADMIN_URL_PATH` | No | Where the Django admin lives, default `manage-attnd/` (`/admin/` is a 404) |
| `RATE_LIMIT_<NAME>` | No | `count/seconds` overrides for `DIAGNOSTICS_IP` (600/600, log uploads), `DIAGNOSTICS_REPORTS_IP` (60/3600, report uploads), `LOGIN_EMAIL` (5/900), `LOGIN_IP` (20/900), `RESET_EMAIL` (3/3600), `RESET_IP` (10/3600), `SIGNUP_IP` (10/3600), `OTP_USER` (5/900), `PASSKEY_IP` (20/900, failed passkey sign-ins), `EMAIL_CODE_USER` (3/900, emailed sign-in codes), `CSP_REPORT_IP` (60/60), `STUDIO_FORM_IP` (10/600, form posts per IP per site), `STUDIO_FORM_SITE` (300/3600), `STUDIO_REPORT_IP` (5/3600), `ATTEST_NONCE_IP` (30/60, attestation challenges) |
| `RATE_LIMIT_TRUST_X_FORWARDED_FOR` | No | Default `1` (behind Heroku's router); `0` = use the socket address |
| `FORWARD_TO` | No | Only on the old Heroku apps: pass every request on to this Azure address ([`ops/azure.md`](../ops/azure.md) → The old Heroku copies) |
| `TWO_FACTOR_ISSUER` | No | Name shown in authenticator apps, default `Attnd` |
| `WEBAUTHN_RP_ID` | No | Passkey domain (relying party ID), default `SITE_URL`'s host (`attnd.app`; dev: `dev.attnd.app`). Changing it makes existing passkeys stop working |
| `WEBAUTHN_ORIGINS` | No | Comma-separated origins allowed to use passkeys, default `SITE_URL`'s origin (+ `http://localhost:8000` with `DEBUG`) |
| `WEBAUTHN_RP_NAME` | No | Name shown by the browser when creating a passkey, default `Attnd` |
| `ANDROID_SIGNING_CERT_SHA256` / `ANDROID_SHA256_FINGERPRINT` | Prod | The app's signing certificate SHA-256 for `/.well-known/assetlinks.json` (the second name is the old one) |
| `CONTACT_EMAIL` | No | Shown as the contact on public pages; default empty |
| `CONTENT_PUSH_ENABLED` / `CONTENT_PUSH_DELAY` / `CONTENT_PUSH_MIN_INTERVAL` | No | Silent `content_updated` pushes on (`1`, off in tests) / delay of the first push in seconds (`0`, API-026) / seconds a burst of changes is grouped into one follow-up (`15`) |
| `DEMO_EVENT_CODE` | No | The DEMO event's code, default `DEMO` (CI keys, demo data) |
| `DIAGNOSTICS_CAPTURE` / `DIAGNOSTICS_REQUEST_SAMPLE` | No | Server log capture: `thread` (default), `sync` or `off` (tests) / share of ordinary requests kept as RequestLog, default `0.02` |
| `GOOGLE_MAPS_BROWSER_KEY` / `GOOGLE_MAPS_MAP_ID` | No | Browser key for Maps JS, Places autocomplete, Static Maps and Geolocation (unset = OpenStreetMap pickers) / the map style id, default `DEMO_MAP_ID` |
| `IMAGE_LOCAL_VARIANTS` / `IMAGE_SELF_HOST_ON_SAVE` | No | Pillow-made resized copies without Cloudinary (on with `DEBUG`) / copy outside images into our storage after a save (on, off in tests) |
| `LEGAL_NAME` / `LEGAL_ADDRESS` / `LEGAL_EMAIL` | No | The legal entity on every customer-facing surface: default `Attnd, LLC` / its mailing address (empty until set) / contact, default `support@attnd.app` |
| `SECURE_HSTS_SECONDS` | No | HSTS max-age outside `DEBUG`, default one year |
| `SOCIAL_PROFILES` | No | Comma-separated profile URLs for the home page's Organization `sameAs` |
| `STRIPE_TAX_CODE` | No | Product tax code on every Checkout line item (Stripe Managed Payments needs one), default `txcd_10103001` |
| `STUDIO_AI_PROVIDER` | No | Studio's text provider: `auto` (default: Anthropic when its key is set), `anthropic` or `openai` |
| `WATCH_MIN_AI_GAP_MINUTES` / `WATCH_MAX_AI_RUNS_PER_DAY` | No | Website watching: minutes between AI runs for one event (`15`) / AI runs per event per day (`24`) |
