---
kind: plan
summary: Draft, not started. What a second product (a passport app) on the Attnd platform takes: brand config, hosting, platform vs product code, billing, Books, MCP, the apps, stores and legal, and the prep work worth doing now.
read-when: planning a second product or brand on the platform
owns:
---
# Multi-brand platform and a second product (draft)

**Status: Draft, not started.** Nothing here is agreed or built. Written Dec 11, 2026 from the code on `develop` to
answer the owner's question: what would it take, and what would we modularise, for a second business under Attnd,
LLC to share the platform? The working example is a **passport** product (visit 10 coffee shops, collect stamps, get
a reward) with its own brand (a DBA), domain, Stripe account (same Stripe organization), separate iOS and Android
apps (new repos and store listings, same developer accounts), and the same back office Attnd has: accounts and teams,
the console, Ask Attnd and MCP (Duet runs the business through them), staff alerts, emails, logging and diagnostics,
Books, push, offline and the attendee app foundations.

## 1. Summary

**What it takes.** The server side is closer to ready than it looks. Almost everything that names the brand is already
a process-wide setting read from the environment (`SITE_URL`, `LEGAL_NAME`, `DEFAULT_FROM_EMAIL`, `STRIPE_*`,
`APNS_*`, `APPLE_APP_BUNDLE_ID`, `ANDROID_PACKAGE_NAME`, `WEBAUTHN_RP_NAME`, `TWO_FACTOR_ISSUER`, and the OAuth / MCP
URLs, which derive from `SITE_URL`). What is *not* ready is the domain model: **billing, teams and the console are
built around `events.Event`**, and the console app mixes platform pieces (sign-in, passkeys, mail, undo) with event
editing. The apps are single-module code bases with the Attnd hosts and ids written in a handful of places.

**Earlier recommendations, tested against the code:**

| Recommendation | Verdict | Why |
|---|---|---|
| attnd-web stays the single backend and coordinating repo | **Confirmed** | One codebase, one contract process, one arch / docs check; the passport code is a new Django app beside `events/`. |
| One server made multi-brand, brand chosen by domain per request | **Refined: one codebase, one deployment per brand** | Brand config is already per process (above); no table has a tenant column; Stripe is set module-wide (`platform_admin/billing.py` `_stripe()` sets `stripe.api_key`). A second Heroku app per environment with `PRODUCT=passport` gets separate Stripe, Books, logs, staff alerts, MCP server, OAuth issuer and passkey RP ID with no tenancy code. Per-request brands stay possible later (section 2.3). |
| Per-brand Stripe account and keys, mail sender, theme, legal pages, alert labels | **Confirmed**, as settings of the deployment | Most exist as env vars; the rest are literals to lift (section 2.2). |
| Separate passport API namespace, own contract and tracker | **Confirmed for the namespace and contract**; tracker refined | `/api/passport/v1/` with `contract/passport-v1.json` beside `contract/v2.json`; one `API_CHANGES.md` with a product column keeps one process. |
| Books split by business | **Confirmed, and free with per-brand deployments** | Books reads the deployment's own `STRIPE_SECRET_KEY` (`platform_admin/books_stripe.py`); shared costs and bank accounts are the open part. |
| New app repos start as a copy of the Attnd foundation, shared packages later | **Confirmed**, with a managed copy | iOS forbids SPM (a local package is SPM); Android allows a Gradle module but sharing one across repos needs a composite build or a shared checkout. Copy with a provenance header and a drift check (like the log catalogue's `gen.py`), extract later. |
| (not discussed) Payments and teams are platform pieces | **Contradicted** | `Invoice`, `PaymentRecord`, `UpgradeRequest` and `EventOverride` all point at `events.Event`; teams are `EventMember` rows per event; there is no organisation model. Both need a generic layer before passport can bill or have teams. |
| (not discussed) Store listings only need new bundle ids | **Contradicted for Apple** | An organisation's App Store seller name is its legal entity, so the passport app would show "Attnd, LLC" (section 5). |

**Phases, sizes and order** (S = days, M = 1-2 weeks, L = several weeks of agent work plus owner time):

| # | Phase | Size | Depends on |
|---|---|---|---|
| 0 | Prep in attnd-web and the Attnd apps (section 6): one environment helper, brand settings instead of literals, Stripe client per call, product claim in tokens and logs, foundation grouped in the apps | S-M | nothing; safe now |
| 1 | Owner decisions: LLC name and DBA, payment model (merchants, consumers, both), stamp verification, hosting (section 7) | owner | nothing |
| 2 | Platform extraction in attnd-web: generic accounts / teams, billing over a "billable" instead of an event, console split into platform + event console, push transport | L | 0 |
| 3 | Passport server: the `passport` app (models, API, console pages, capabilities, MCP), its contract, its log events, a second pair of Heroku apps | L | 1, 2 |
| 4 | Store, legal and ops: DBA, domain, Mailgun, Stripe account, Apple / Google listings, APNs / FCM, privacy policy and terms | M (mostly owner) | 1 |
| 5 | Passport iOS and Android apps, copied from the foundation | L each | 0, 3 |
| 6 | Optional: extract shared Swift / Kotlin foundation packages | M | 5 shipped |

Recommended order: 0 now (cheap, no behaviour change); 1 before anything that costs money or a store listing; then 2
and 4 in parallel; 3; 5 (iOS first, as for Attnd); 6 only once both products ship and the copies start to drift.

## 2. The backend

### 2.1 What is platform, what is Attnd, what is new

Counted on `develop`: non-test Python files per app that import `events`.

| App | Imports `events` | Classification | Notes |
|---|---|---|---|
| `attnd/` (kit) | 3 of 34 | **Platform** | settings, permissions, `staff_alerts.py`, `claude.py`, `google.py`, `fetch.py`, `images.py`, `ratelimit.py`, `links.py` (Attnd join links: product) |
| `background/` | 0 | **Platform** | task queue, `JobRun` |
| `credit/` | 0 | **Platform** | AI spend ledger and limits (`AiSpend.event` is a nullable FK: product) |
| `diagnostics/` | 0 | **Platform** | logging, uploads, error groups, symbols |
| `attestation/` | 0 | **Platform** | App Attest, Play Integrity, JWTs; bundle ids from settings |
| `design/` | 0 | **Platform** (themeable) | tokens carry the Attnd purple; `design/brand.py` is Attnd's brand centre |
| `mcp_server/` | 1 of 15 | **Platform** | OAuth, grants, gateway; tool list comes from capabilities |
| `agent/` | 12 of 51 | **Mixed** | registry, capabilities, gate, loop, internal requests, MCP history = platform; `prompts.py`, `help.md`, `examples.py` (DEMO fixture), event reads = Attnd |
| `console/` | 18 of 75 | **Mixed** | sign-in, passkeys, TOTP, email confirm, sessions, `mail.py`, undo / history, components framework, action buttons = platform; event editors, `views_events.py`, `places.py`, `rollover.py`, most of `components/` = Attnd |
| `platform_admin/` | 18 of 63 | **Mixed** | Books, staff alerts, Emails log, Jobs, Architecture, graph = platform; `plans.py`, `billing.py`, upgrade requests, overrides = Attnd today (FK to `Event`) |
| `home/`, `join/` | 6 of 22, 1 of 4 | **Attnd** (pattern reusable) | public site, onboarding, pitch pages; join links, AASA and assetlinks |
| `events/`, `scrape/`, `studio/`, `prospects/`, `journey/` | most | **Attnd** | the event model and API v2, AI import, Studio sites, sales pipeline, customer journey |
| `passport/` (new) | - | **Passport** | programs, venues, stamps, rewards, redemptions, `/api/passport/v1/`, console pages, capabilities |

The layering rule (`docs/arch.toml` → `layering`) already orders kit → `events` → features → console / agent /
platform admin → MCP. A passport app sits beside `events/`, but it cannot import the console's platform pieces
without going *up* through a layer that imports `events`. That is why phase 2 moves those pieces down (2.4, 2.5).

Phase 3 can start before phase 2 finishes by keeping every app installed in the passport deployment and switching
Attnd's routes and capabilities off by product (a `PRODUCT` check in `attnd/urls.py` and in `agent/capabilities.py`'s
listing). Unused Attnd tables then exist, empty, in the passport database. That is the cheap first step; the
extraction is the clean one.

### 2.2 Brand config: what each brand needs, and where it is today

Proposed: a `Brand` dataclass in the kit (`attnd/brand.py`), built once from a `PRODUCT` env var plus the existing
env vars, exposed as `settings.BRAND` and a context processor. Not a database model while each deployment serves one
brand. Every field below has an Attnd default, so Attnd's output is unchanged.

| Field | Today |
|---|---|
| name, short name, wordmark, icon | literal "Attnd": 14 hits in `templates/`, 60 in `console/templates`, 88 in `home/templates`, 192 in `agent/` (incl. `agent/prompts.py` `SYSTEM_PROMPT`), `design/brand.py` (`BRAND`, `MARK_SVG`, `ICON_SVG`), `brand/app-icon-1024.png` |
| site URL, domains, environment | `SITE_URL`; `www.attnd.app` special cases in `attnd/settings.py` (passkey origins, `ALLOWED_HOSTS`); `attnd/links.py` `PRODUCTION_ORIGIN` / `DEV_ORIGIN`; "is this production" decided by host in six places: `platform_admin/models.py` `_production`, `attnd/staff_alerts.py` `env()`, `events/push.py`, `journey/runs.py`, `events/showcase.py`, `events/drafts.py` |
| legal entity, DBA line | `LEGAL_NAME`, `LEGAL_ADDRESS`, `LEGAL_EMAIL`; `templates/legal/_line.html` hard-codes "Attnd is a service of"; `attnd/tests_legal.py` |
| mail sender, email look | `DEFAULT_FROM_EMAIL` (default `Attnd <noreply@mg.attnd.app>`); `console/mail.py` `KINDS` labels ("to the Attnd team"), its fallback domain; `templates/emails/message.html` literal purple colours and `attnd-` classes |
| Stripe | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_TAX_CODE`; invoice numbers `ATT-<year>-<n>` (`platform_admin/billing.py`, `InvoiceCounter`) |
| staff alerts | reference prefix `ATTND-` (regex and `reference()` in `attnd/staff_alerts.py`; `platform_admin/alerts.py`); `STAFF_ALERT_EMAILS`; "Open it in Attnd" button label; error subjects `[Attnd dev]` |
| MCP and OAuth identity | `mcp_server/server.py` `Server('attnd', title='Attnd')`; `OAUTH2_PROVIDER` scope text "Use Attnd from an AI assistant" and `OAUTH2_PROTECTED_RESOURCE_NAME = 'Attnd'` in settings; `MCP_RESOURCE_URL` from `SITE_URL` |
| sign-in names | `TWO_FACTOR_ISSUER`, `WEBAUTHN_RP_NAME` (default "Attnd"); RP ID from `SITE_URL` |
| app ids | `APPLE_APP_BUNDLE_ID`, `APPLE_TEAM_ID`, `APNS_TOPIC`, `APNS_CLIP_TOPIC`, `FCM_PROJECT_ID`, `ANDROID_PACKAGE_NAME` (default `com.arcu.attnd`), `ANDROID_SIGNING_CERT_SHA256`, `IOS_APP_STORE_URL`; `join/views.py` reads `APPLE_APP_BUNDLE_ID`, `APPLE_TEAM_ID` and `ANDROID_SHA256_FINGERPRINT` with `os.getenv` directly (defaults `com.arcu.Attnd`), bypassing settings |
| attestation tokens | `attestation/tokens.py` issues `iss='attnd'` with no audience; one `ATTESTATION_JWT_SECRET` |
| theme | design tokens (Attnd purple), `design/brand.py` |
| assistant name | "Ask Attnd" in `agent/prompts.py`, the chat UI, `agent/help.md`, mail kinds |
| other | `SITES_HOST` defaults hard-code the Heroku hostnames (`_HEROKU_SITES_HOSTS` in settings: Studio is Attnd-only); the crawler's `AttndBot/1.0` user agent (`attnd/fetch.py`); `GITHUB_SYMBOLICATE_REPO` default `apbeers/Attnd-iOS` |

### 2.3 Hosting: one Heroku app per brand, or one for both

| | A. A deployment per brand (recommended) | B. One deployment, brand by domain |
|---|---|---|
| Heroku | `attnd-web` / `attnd-dev` plus two passport apps, same repo and release; CI deploys a matrix (`HEROKU_APP` is already a variable in `.github/workflows/web.yml`) | the two existing apps, extra custom domains |
| Data separation | separate Postgres: nothing can leak between brands | a `brand` column on customer-facing rows, checked in every `for_user`; one missed filter leaks |
| Settings | env vars as today, per app | every setting in 2.2 becomes per request; background jobs (scheduler, emails, Books sync) need the brand from the row, not the request |
| Stripe, Books | per deployment, no change | Stripe client chosen per row; Books filtered by brand |
| OAuth, MCP, passkeys | one issuer, one `/mcp`, one RP ID per deployment, as today | still one issuer and RP ID per domain: per-request OAuth config in django-oauth-toolkit and the MCP SDK |
| Staff | staff accounts made on each (`create_admin`); Duet adds two MCP connectors | one staff account sees both, needs brand filters on every Platform page |
| Shared customers | none (a person signs up on each) | one account across brands, if ever wanted |
| Cost | a second set of dynos, Postgres and add-ons (Mailgun, Cloudinary) per environment | none extra |
| Code | a `PRODUCT` switch for routes, capabilities and installed apps | that plus tenancy everywhere |

A costs some Heroku spend and gives every separation the owner asked for (Books, Stripe, alerts, logs) for free. B is
only worth it for customers who use both products with one account, which a coffee-shop passport and a festival app
are unlikely to share. Moving A → B later is possible: the prep in section 6 is the same for both.

### 2.4 Accounts, teams, tenancy and permissions

- **Accounts**: one `auth.User` table per deployment (A), emails unique per deployment as today
  (`auth_user_email_lower_uniq`). The sign-in code (`console/accounts.py`, `auth_backends.py`, `passkeys.py`,
  `webauthn.py`, `totp.py`, `twofactor.py`, `email_confirm.py`, `recent_auth.py`, `session_expiry.py`,
  `user_sessions.py`, `views_auth.py`, `views_passkeys.py` and the models `SignInSecurity`, `TwoFactorDevice`,
  `Passkey`, `UserSession`) is already generic; it lives in `console/` only by history. Phase 2 moves it to a platform
  `accounts/` app below `events` (code moves first; the models stay in `console` or move with
  `SeparateDatabaseAndState` migrations, so no table changes).
- **Teams**: today a team is per event: `Event.user` is the owner, `EventMember` adds `admin` / `contributor`,
  `Event.role_for(user)` answers and `attnd/permissions.py` maps roles to permissions (`EVENT_ROLES`, object
  permissions through `PermissionMixin`). Passport needs the same around its own top object (a **program**: a
  merchant's or organiser's passport, with its venues). Recommended: lift the pattern into the kit (an abstract member
  model, a `role_for` mixin, an object-permission hook keyed by model) and give `passport` its own `ProgramMember` and
  `ProgramInvite`, rather than a generic membership table (a generic foreign key loses the indexes and the clear
  `for_user` querysets). An organisation / workspace above events is a separate product question for Attnd too
  (`docs/plans/event-ops.md` → accounts).
- **`for_user` and decorators**: `Event.objects.for_user` and `@event_view` stay Attnd's; passport gets
  `Program.objects.for_user` and a `@program_view`, and the `views-declare-permission`, `scoped-lookups` and
  `event-routes-per-event-permission` rules in `docs/arch.toml` gain the passport equivalents.
- **Platform roles** (Staff, Platform admins in `attnd/permissions.py` `ROLES`) are generic and stay.

### 2.5 Billing and payments

Billing is Attnd's today, not the platform's: `Invoice.event`, `PaymentRecord.event` and `UpgradeRequest.event` are
foreign keys to `events.Event` (protected), `EventOverride` is one-to-one with it, the plans (Free / Standard /
Studio, `platform_admin/plans.py`) are event plans, and `billing.complete_session` lifts an event's free limit.
What is generic: Checkout Sessions with Stripe Managed Payments, the webhook, refunds and disputes, invoice
numbering, receipts, the payment staff alerts and the Books sync.

Phase 2: a billing core that issues an invoice for a **billable** (a small protocol: owner email, label, plan
catalogue, `on_paid`, `on_refunded`), with the event as Attnd's billable and the program as passport's. Invoice keeps
its columns plus a generic reference (or one nullable foreign key per product, simpler and still indexed). Passport
probably needs **subscriptions** (a merchant pays monthly), which Attnd's one-off Checkout invoices don't cover: Stripe
Billing subscriptions, their webhooks, and Books rows for them. If consumers buy passports in the app, Apple's and
Google's in-app purchase rules decide whether Stripe may be used at all (section 7).

### 2.6 Capabilities, components, Ask Attnd and MCP

The engine is platform: `agent/registry.py` (`@agent_action`), `agent/capabilities.py`, `agent/gate.py`,
`agent/loop.py`, `agent/internal.py`, `agent/card_actions.py`, the components framework, and `mcp_server/`
(`service.py`, `gateway.py`, OAuth). Passport registers its console views and components the same way, and they
appear in the chat and over MCP with nothing else to do. Per product: the system prompt (`agent/prompts.py`), the
platform help (`agent/help.md`), the DEMO fixture the contract test runs every write's example on
(`agent/examples.py`; passport needs its own fixture), the core tool budget (60 tools) and the generated
capability docs (`docs/web/capabilities*.md` gain a passport page).

**One MCP server per domain**, brand-scoped by deployment: `https://attnd.app/mcp` and the passport domain's `/mcp`.
Even under B, OAuth's issuer and protected resource are per domain, so two servers is the natural shape; Duet
connects both and keeps each business's state in its own server.

### 2.7 API namespace, contract and tracker

- **Namespace**: `/api/passport/v1/` in `passport/urls_api.py`, beside `api/v2/` in `attnd/urls.py` (before the
  `retired_api_view` catch-all for `api/v<n>/`). Attestation (`/api/v1/attest/`) and `api/diagnostics/` are shared
  endpoints; each deployment trusts only its own bundle ids.
- **Contract**: `contract/passport-v1.json` with its own snapshot test beside `events/tests_contract.py`, and the
  contract in `API_PASSPORT.md` beside `API_V2.md`. The same never-break rule.
- **Tracker**: one `API_CHANGES.md`, a Product column and passport ids `PAS-001`; the apps' commit messages carry them.
- **Attendee identity** differs: Attnd attendees have no account and nothing they type reaches the server
  (`docs/system/overview.md`). Stamps and rewards need a server-side record per device (or an account) so a reward
  can't be claimed twice. The attested device id (`attestation/`, `AttestedDevice`) is the starting point; whether
  passport holders get accounts is an owner decision (section 7).
- **Reusable server pieces for the apps**: device registration and push tokens (the `Device` model is tied to an
  event: passport gets its own), the bundle-with-ETag pattern (`events/content.py`), usage counts, app versions and the
  deprecation check (`events/versions.py`, `events/client_info.py`: product-specific minimum versions).

### 2.8 Logging and diagnostics

- **Catalogue**: one `diagnostics/log_catalogue.json` (175 events; sources `ios`, `android`, `server`, `browser`).
  Add a `products` list per event (default both), so passport apps generate only their own and shared ones
  (`net.*`, `lifecycle.*`, `push.*`, `logging.*`, `perf.*`).
- **Generator**: `scripts/logging/gen.py` hard-codes the app targets (`Attnd/LogCatalogue.generated.swift`,
  `com/arcu/attnd/domain/LogCatalogue.kt`); make it `--app <product>:<platform>=<path>` with the package and folder
  per target.
- **Records**: `LogRecord` has no product field. Under A the databases are separate, so none is needed; add an
  optional `bundle` to the envelope anyway (additive) so a mis-pointed build is visible. Symbolication and R8 mapping
  uploads are per deployment (`GITHUB_SYMBOLICATE_REPO` per app).

### 2.9 Books and staff alerts

- **Books**: per deployment, nothing to build: each syncs its own Stripe account and keeps its own expenses, receipts,
  owner entries and bank statements, and produces its own Schedule C report. Open: costs that serve both businesses
  (Apple and Google developer fees, Anthropic, GitHub, Heroku if shared) need a split rule, and one LLC bank account
  shared by both would put each statement line in two books (a bank account per DBA avoids it). Confirm with the CPA
  that two Schedule Cs is the right treatment.
- **Staff alerts**: kinds, switches and the alert log are per deployment. The reference prefix becomes per brand
  (`ATTND-CLM-…` and, say, `PASS-CLM-…`) so Duet reading the owner's mailbox routes each alert to the right MCP
  server, and `parse()` accepts the brand's prefix. Same recipients (`STAFF_ALERT_EMAILS`).

### 2.10 Heroku and CI

Two more Heroku apps (passport production and dev) on the same pipeline, each with its Postgres, scheduler, Mailgun
domain and Cloudinary add-on. `.github/workflows/web.yml` runs tests once and deploys to both apps of an environment
(`scripts/ci/heroku_deploy.sh` per `HEROKU_APP`); the release phase migrates each database. The customer journey
(`journey/`, `.github/workflows/journey.yml`) stays Attnd's; passport gets its own later. Add both apps to
`docs/system/architecture.toml` (nodes, hosts, env vars) and `SETUP.md`.

## 3. The apps

Each Attnd app is one module: iOS a flat `Attnd/` folder (80 Swift files, about 37,500 lines) compiled into the app,
the App Clip and the widgets; Android one Gradle module `:app` (`com.arcu.attnd`: `domain/` 69 files, `data/` 22,
`ui/` 11 plus sub-packages, `push/`, `live/`, `util/integrity/`).

### 3.1 What a passport app reuses

| Area | iOS (Attnd-iOS) | Android (Attnd-Android, under `app/src/main/java/com/arcu/attnd/`) | Reuse |
|---|---|---|---|
| Networking, server switch | `Attnd/APIClient.swift` (hosts `attnd.app` / `dev.attnd.app` as constants) | `data/net/HttpClient.kt`, `data/net/ServerHost.kt`, `domain/ServerSwitch.kt`; `ATTND_SERVER` in `app/build.gradle` | copy; hosts and paths from a product config |
| Attestation | `Attnd/AttestationManager.swift`, `Attnd/KeychainHelper.swift` | `util/integrity/`, `data/attest/AttestationApi.kt`, `data/AttestedTokenProvider.kt` | copy as is |
| Device id | `DeviceIdentity` in `Attnd/Helpers.swift` (keys `com.arcu.attnd.deviceId`) | `domain/DeviceIdentity.kt`, `data/BlockStoreDeviceId.kt` | copy; key names per product |
| Logging, diagnostics | `Attnd/AppLog.swift`, `LogModel.swift`, `LogViewer.swift`, `Diagnostics.swift`, `MetricKitReporter.swift`, `LogCatalogue.generated.swift` | `domain/AppLog.kt`, `Logging.kt`, `LogContext.kt`, `LogRedaction.kt`, `PerfMetrics.kt`, `Diagnostics.kt`, `DebugMode.kt`, `data/log/` | copy; the catalogue generated per product |
| Push | `Attnd/AppDelegate.swift` (registration) | `push/AttndMessagingService.kt`, `push/PushNotifications.kt` | copy; message types are product |
| Offline store, images | `Attnd/ImageStore.swift`, the saved-bundle part of `AppState.swift` | `data/ImageDiskCache.kt`, `data/ImageLoader.kt`, `data/prefs/` | copy; `AppState` / `EventRepository` are product |
| Usage counts, app update | `UsageReporter` / `UsageAggregator` (in `AppState.swift`, `Models.swift`) | `data/UsageReporter.kt`, `domain/UsageAggregator.kt`, `domain/AppUpdate.kt` | copy |
| Support info | `SupportInfo` in `Helpers.swift` | `domain/SupportInfo.kt` | copy |
| Theme, server-driven screens | `ThemeColors.swift`, `ThemeContrast.swift`, `Component.swift`, `Components/`, `ScreenLayout.swift`, `ScreenLayoutViews.swift` | `domain/Theme.kt`, `ui/theme/`, `domain/Component.kt`, `domain/ScreenLayout.kt`, `ui/components/ComponentView.kt` | copy if passport uses server-driven screens (likely: per-merchant branding) |
| Foldables, Duo | `PanePair.swift`, `FoldableLayout.swift`, `DuoFeatures.swift`, `DuoViews.swift` | `domain/FoldRules.kt`, `domain/FoldFeatures.kt`, `ui/components/PanePair.kt`, `FoldAwareBox.kt` | copy |
| QR, location, maps, distance | `QRScannerView.swift`, `LocationPermissionManager.swift`, `MapView.swift`, `Glance.swift` (distance, compass, walking) | `ui/components/QrScanner.kt`, `domain/Geo.kt`, `domain/Walking.kt`, `data/WalkRouter.kt`, `domain/QrCode.kt` | copy: scanning a venue's QR and "nearest shop" are core passport features |
| Links, App Clip | `AppHandover.swift`, deep-link parsing in `Helpers.swift` (`attnd.app` literal) | `domain/JoinLinks.kt`, `domain/WebLinks.kt`, `data/InstallReferrer.kt`, manifest `android:host="attnd.app"` | copy the mechanism; a passport App Clip ("scan at the counter, get a stamp") fits well |
| Lock Screen follow | `LiveActivity*.swift`, `LiveFollowController.swift`, `AttndWidgets/` | `live/` | mechanism only; content is product |
| Event features | `Planner.swift`, `MySchedule.swift`, `Assistant*.swift`, `EventSearch*.swift`, `ScheduleView.swift`, `LocationsView.swift`, `FlyerView.swift`, `PlanShare.swift` | `domain/Planner.kt`, `MySchedule.kt`, `Assistant*.kt`, `EventSearch.kt`, `ui/screens/` | Attnd only |

New in passport: programs and venues, the stamp card, scanning and verifying a stamp (rotating QR, NFC or location;
owner decision), rewards and redemption at the counter, maybe an account and a wallet pass.

### 3.2 Copy first, or shared packages

- **iOS**: the rule is "Apple frameworks only: no SPM, CocoaPods, Carthage". A *local* Swift package is still SPM, so
  sharing one needs the owner to narrow the rule to third-party packages. Without it the options are a shared source
  folder referenced by both projects (a sibling checkout or a git submodule; CI must check it out, and the App Clip's
  15 MB limit counts it) or copies.
- **Android**: a first-party Gradle module is allowed (no third-party code), but across repos it needs a composite
  build (`includeBuild("../…")`) or a published artifact (no Maven repo exists): both add CI and local-setup steps.
- **Recommended**: copy first, as a **managed copy**: every copied foundation file starts with a provenance line
  (source repo and path), and a script modelled on `scripts/logging/gen.py` (which already writes into both app repos)
  copies the listed files into the passport repos with the package and product names rewritten; `--check` reports
  drift, run by the cross-repo arch rules. Extract real packages (phase 6) only once both products ship and the
  copies diverge in ways that hurt.
- **Prep in the Attnd apps now**: group the foundation (iOS: one product config file for hosts, link domain, keychain
  and defaults keys; Android: a `platform` package beside `domain`), so the copy is a list of folders, not a hunt.

## 4. Cross-repo coordination

- **Shared specs**: `docs/shared/` holds Attnd's product rules (search, glance, planner, my-schedule, assistant,
  live-follow, foldables, screens) plus one platform rule (logging). Keep them in place (the apps' path-scoped rules
  point at them) and add `docs/shared/passport/` for the passport apps' rules; mark logging, foldables and the screens
  renderer as platform specs that passport follows too.
- **Log catalogue**: `gen.py` with per-product targets (2.8); `docs/shared/logging.md` names the products.
- **Checks**: `scripts/docs/check.py` has a fixed `SIBLINGS` map (attnd-web, attnd-ios, attnd-android) and the arch
  rules name `../Attnd-iOS` / `../Attnd-Android` in `requires`; both take the passport repos. Each new repo copies
  `scripts/arch/check.py` and `scripts/docs/check.py` as the Attnd apps did, with its own `docs/arch.toml`.
- **CI**: `.github/workflows/web.yml` clones the Attnd apps for the shared-catalogue and log-catalogue rules; add the
  passport repos. `journey.yml` and `story.yml` stay Attnd's. The passport repos copy `ios.yml` / `android.yml` and the
  store workflows with their own App Store Connect and Play ids.
- **CLAUDE.md**: the new repos copy the Attnd apps' structure ("read attnd-web first"); attnd-web's `CLAUDE.md` and
  `docs/system/overview.md` describe both products.

## 5. Store, legal and ops

- **DBA**: an assumed name certificate for the passport brand filed by the LLC with the Texas Secretary of State
  (Form 503); trademark search on the name first. Confirm with the CPA / attorney.
- **App Store seller name**: for an organisation account Apple shows the legal entity's name as the seller, not a
  DBA, so the passport app would read "Attnd, LLC". Options: accept it; rename the LLC to a neutral holding name with
  "Attnd" and the passport brand as two DBAs (best done before the Attnd listings ship under the LLC, since every
  account in `docs/ops/llc-migration.md` names the entity); or a second Apple developer account under a second
  entity. Check Apple's current rules before deciding.
- **Google Play**: the developer name is one per developer account and shows on every app in it. Same options: a
  neutral developer name, or a second developer account (verification and fee; check current Play policy).
- **Bundle ids, push**: new App IDs (app, App Clip, widgets) under the same team; the existing APNs `.p8` key works
  for every app of the team, with the passport deployment's own `APNS_TOPIC`; a new Firebase project (or a second
  Android app in Attnd's) for FCM and its service account; Play Integrity linked to the passport app's Cloud project;
  App Attest per bundle id; a new upload key and signing certificate (assetlinks fingerprint).
- **Stripe**: a second account in the same organisation, its own public business name, statement descriptor, tax
  registrations and Managed Payments eligibility check; webhook endpoint on the passport domain; a restricted key
  with Balance Read for Books.
- **Domains and mail**: the passport domain plus `dev.` on Namecheap, its `mg.` Mailgun domain, `support@` address;
  AASA and assetlinks served by the passport deployment.
- **Legal pages**: privacy policy and terms per brand (`docs/ops/privacy-policy-draft.md` is Attnd's); passport likely
  collects more (stamp history per device or account, venue visits, maybe location), so its policy and the store
  privacy answers differ.
- **`docs/ops/llc-migration.md`**: when phase 4 starts, add a section for the second business listing each item above
  (DBA, domain, Mailgun domain, Stripe account, Apple App IDs and listing, Play listing and developer name, Firebase
  project, Play Integrity project, Heroku apps and add-ons, privacy policy and terms).

## 6. Prep work worth doing now

Each item keeps Attnd's behaviour identical (Attnd defaults), so it can ship before any decision. Sizes as above.

| # | Change | Files | Size | Risk |
|---|---|---|---|---|
| 1 | **Done Dec 11, 2026**: one environment helper (`ENVIRONMENT` = production / dev / local, default from `SITE_URL`; `attnd/environment.py`) replacing the host checks | `attnd/settings.py`, `platform_admin/models.py`, `attnd/staff_alerts.py`, `events/push.py`, `journey/runs.py`, `events/showcase.py`, `events/drafts.py` | S | low; journey's "never on production" guard must stay as strict |
| 2 | Brand settings with Attnd defaults (name, assistant name, reference and invoice prefixes, MCP server name and title, OAuth scope text) and a `brand` context processor; replace the literals | `attnd/settings.py`, `console/context_processors.py`, `templates/legal/_line.html`, `templates/emails/message.html`, `console/mail.py`, `mcp_server/server.py`, `attnd/staff_alerts.py`, `platform_admin/billing.py` | M | low; `attnd/tests_legal.py` and the staff-alert tests pin the output |
| 3 | `join/views.py` reads settings, not `os.getenv`; `attnd/links.py` derives its origins from `SITE_URL` | `join/views.py`, `attnd/links.py`, `attnd/settings.py` | S | low; AASA / assetlinks tests |
| 4 | A Stripe client per call (`stripe.StripeClient(key)`) instead of setting `stripe.api_key` module-wide | `platform_admin/billing.py`, `platform_admin/books_stripe.py` | S-M | medium: money paths; covered by the billing and Books tests with Stripe mocked |
| 5 | Attestation tokens carry the product (`aud`), verified when present, old tokens still accepted | `attestation/tokens.py` | S | low if additive; installed apps keep working |
| 6 | Log catalogue `products` field and per-target `gen.py`; optional `bundle` in the envelope | `diagnostics/log_catalogue.json`, `scripts/logging/gen.py`, `docs/shared/logging.md` | S | low |
| 7 | Push transport split from event fan-out (`send_apns`, `send_fcm`, `apns_topic` into the kit; `send_notification` stays in `events`) | `events/push.py` | S | low |
| 8 | Agent prompt and help built from the brand (product sections in `SYSTEM_PROMPT`) | `agent/prompts.py`, `agent/help.md` | S | low; the harness re-run |
| 9 | Apps: one product config (hosts, link domain, keychain / defaults prefixes) | iOS `Attnd/APIClient.swift`, `Attnd/Helpers.swift`, `Attnd/LogModel.swift`; Android `domain/ServerSwitch.kt`, `domain/JoinLinks.kt`, `app/build.gradle` | S each | low |
| 10 | `scripts/docs/check.py` `SIBLINGS` and the arch rules' sibling paths from one list | `scripts/docs/check.py`, `docs/arch.toml` | S | low |

Only once passport is green-lit (they cost real time and touch migrations):

| # | Change | Size | Risk |
|---|---|---|---|
| 11 | Move the platform half of `console/` (sign-in, passkeys, 2FA, sessions, mail, undo / history, components framework) into kit apps below `events`; update the layering rule | L | medium-high: many imports; models kept in place or moved with state-only migrations |
| 12 | Billing over a billable (2.5); plans per product | M-L | medium: invoices, webhooks, Books |
| 13 | Teams as a kit pattern (2.4) | M | medium |
| 14 | Group the foundation in each Attnd app (folder / package moves; iOS edits both `compile-sources` lists) | M | low |

## 7. Risks and open questions for the owner

1. **The LLC's name on the stores**: keep "Attnd, LLC" as the seller of the passport app, or rename the LLC to a
   neutral name with two DBAs (cheapest before the Attnd store accounts move to the LLC)?
2. **Who pays for passport**: merchants (subscriptions through Stripe), consumers (buying a passport: in-app purchase
   rules may require Apple's and Google's billing for digital goods), or sponsors? It changes billing (2.5) and the
   stores' review.
3. **Stripe Managed Payments** is how Attnd charges today (merchant of record, sales tax): check that passport's
   products qualify, else Stripe Tax with our own registrations.
4. **Stamp verification and holder identity**: rotating QR at the counter, NFC tag, location, or staff confirm? Do
   holders get accounts (to move phones, to redeem), or stay anonymous with an attested device id? This changes the
   privacy policy and the "nothing typed reaches the server" promise Attnd makes.
5. **Hosting**: agree a deployment per brand (A) over brand-by-domain (B), knowing one person can't then use one
   account for both products.
6. **Books**: two Schedule Cs; how shared costs are split; one bank account per DBA (CPA to confirm).
7. **Capacity**: two products double the app work; Android already trails iOS (`../Attnd-Android/docs/ios-parity-plan.md`).
   Is passport iOS-only first?
8. **Duet**: two MCP connectors and two alert prefixes in one mailbox; is that the operating model the owner wants?
9. **Risk of the platform extraction** (11-13): large, touches sign-in and money. Doing it before passport has a
   customer is speculative; the cheap path is passport on top of the mixed apps with Attnd's routes switched off
   (2.1), extracting only what passport actually uses.
