# Attnd Web: backend, API and organizer console

Django 6.1 on Postgres 18, hosted on Azure since 2027-01-01 ([`docs/ops/azure.md`](docs/ops/azure.md)). The single backend for **attnd-ios** and **attnd-android** (REST API v2), plus the
organizer console with the Ask Attnd agent, Attnd Studio websites, the public site, diagnostics and the MCP server.
**This is the coordinating repo**: the API contract, the cross-repo tracker and the rules both apps share live here
only. Start with [`docs/system/overview.md`](docs/system/overview.md) for how the three repos fit together.

## Working here

- **Keep the main chat free**: do the owner's requests in background sub-agents (builds, tests, CI and deploy waits, releases included); the main session plans, launches, answers and reports, and never sits waiting on a pipeline.
- `main` = production (default branch), `develop` = dev. Pushing to `develop` goes to TestFlight and Play internal testing in the
  app repos. **The web is released by hand** with the Azure connector (`docs/ops/azure.md` → Release), dev first. While there are no real users, commit and push straight to
  `develop` (no feature branches or PRs); merge `develop` → `main` to release.
- **Run it yourself**: set keys and run Heroku commands through the Heroku Platform API (`api.heroku.com`, the proxy
  injects the token; `Accept: application/vnd.heroku+json; version=3`; apps `attnd-web` = production, `attnd-dev` =
  dev) instead of asking the owner. Never print secret values (check them by name, shape or fingerprint). Changing
  production config needs the owner's go-ahead; a destructive command (deleting data, apps, add-ons, scaling to zero)
  always does. Config vars read right after a `PATCH` can be a stale cached copy: read with `?t=<now>` and
  `Cache-Control: no-cache` and check the release list before retrying. Something on the owner's own machine or
  accounts: give a command to paste, not click-by-click steps.
- **No Attnd MCP tools from Claude Code** (they spend the owner's AI credits): read production / dev logs with the Azure connector's `app_logs`, and run one `manage.py` command with the `RUN_ONCE` setting ([`docs/ops/azure.md`](docs/ops/azure.md)). Heroku holds only the switched-off old copies.
- **`SETUP.md`** is the living setup checklist: record a step the owner reports done there. **At the start of each
  working session, remind the owner of the unchecked "Open owner tasks" in `SETUP.md`.**
- **`ROADMAP.md`** lists agreed future work: add parked ideas, remove built ones.
- **`docs/ops/llc-migration.md`**: whenever a feature adds an account, key, certificate, service, domain, store listing
  or legal text, add it there in the same commit.
- iPhone Duo is new (late Oct 2026): for anything Duo-related, check Apple's current docs online, not training data.
- **Errors in AI-generated events** (import, scraper, estimated dates, covers): fix the generation pipeline so the
  platform gets it right next time, with a regression test from the real case. Hand-edit the event only as a stopgap,
  and say so ([`docs/web/content-pipeline.md`](docs/web/content-pipeline.md)).

## Cross-repo rules

- **API changes start here** ([`docs/system/coordination.md`](docs/system/coordination.md)): a row + log entry in
  `API_CHANGES.md` (what iOS and Android must do) → server, `API_V2.md`, the contract snapshot
  (`UPDATE_CONTRACT=1 uv run python manage.py test events.tests_contract`), tests → then the apps (same session when
  all three repos are present). Entry id in commit messages; tick the tracker.
- **Never break installed apps**: only additive changes in v2; `events/tests_contract.py` fails on a removed or renamed
  key, endpoint, push type or a changed type. Breaking = a new `/api/v3/` beside v2.
- **Shared app rules** live in `docs/shared/` only. When behaviour both apps share changes, update the shared doc
  here, then each app's own doc for what it does differently.

## Rules for code here

- **Before committing**, run `uv run python scripts/arch/check.py --changed origin/develop` and fix the warnings in
  files you touched ([`docs/system/architecture-checks.md`](docs/system/architecture-checks.md)).
- **Dependencies**: Django and the standard library first; no CSS/JS frameworks, CDNs, icon fonts or web fonts.
  Approved exceptions and the upgrade routine: [`docs/web/stack.md`](docs/web/stack.md).
- **Every view declares its permission** (`@event_view`, `@requires(...)`, `@signed_in`, `public(...)`); querysets go
  through `for_user`: [`docs/web/security.md`](docs/web/security.md) → Declaring permissions.
- **Every console URL is an Ask Attnd action** (read and/or write) or in `agent/registry.py` EXCLUDED with a reason;
  always-ask actions are `ask='always'`: [`docs/web/ask-attnd.md`](docs/web/ask-attnd.md).
- **Logging** through `diagnostics.log` with events from `diagnostics/log_catalogue.json` (edit the catalogue, then
  `python3 scripts/logging/gen.py`); no silent `except`: [`docs/shared/logging.md`](docs/shared/logging.md).
- **Emails** only through `console.mail.send` with a kind; **AI calls** only through the shared helpers inside a
  `spend_context` (the credit ledger); **Google** calls only through `attnd/google.py`; images through `{% img %}`.
- **CSS**: tokens only, layout primitives, no inline event handlers, inline scripts carry the CSP nonce
  ([`docs/web/design-system.md`](docs/web/design-system.md)).
- **Customer-facing surfaces** name Attnd, LLC ([`docs/system/legal-entity.md`](docs/system/legal-entity.md)); a new
  outside service, host or env var goes into `docs/system/architecture.toml` (the architecture check reports it otherwise).

## Commands

```bash
uv sync && scripts/dev_db.sh                       # Postgres 18 in Docker (`dockerd &` first in a cloud session)
export DEBUG=1 SECRET_KEY=dev-secret API_KEY=dev-key
uv run python manage.py migrate && uv run python manage.py runserver
uv run python manage.py test --parallel auto       # the whole suite (always on Postgres)
uv run python manage.py logs errors                # query the unified logs (also as a Heroku one-off)
python3 scripts/docs/check.py --write              # refresh generated doc parts, then check the docs
```

More: [`docs/web/testing.md`](docs/web/testing.md) (live integration tests), [`docs/web/env-vars.md`](docs/web/env-vars.md),
[`docs/system/release-and-ci.md`](docs/system/release-and-ci.md).

## Docs

Detail lives in `docs/` ([`docs/README.md`](docs/README.md) is the index and the writing rules). Each doc names the
files it describes, and Claude Code loads a matching rule from `.claude/rules/docs/` when you open one of them.
**A change that alters behaviour updates the doc that owns the file in the same commit**
(`python3 scripts/docs/check.py --owner <path>` names it). Docs say how things work now; a decision that changes
something gets one dated line in `docs/decisions.md`. The architecture check runs the docs check as a rule.

Read before working on:

<!-- generated:read-before -->
- `docs/assistant_eval/README.md`: changing the assistant or the DEMO event
- `docs/ops/azure.md`: changing anything about Azure hosting, its start-up, settings, files or email, or releasing to Azure
- `docs/ops/go-to-market.md`: working on prospecting, pitches, pricing, onboarding of new organizers, or the MCP tools Duet uses
- `docs/ops/llc-migration.md`: adding an account, key, certificate, service, domain, store listing or legal text
- `docs/ops/privacy-policy-draft.md`: changing what data is collected or shared
- `docs/ops/weekly-maintenance.md`: running the weekly maintenance, or changing what it does, its scripts or its flow diagram
- `docs/plans/event-ops.md`: planning event ops features
- `docs/plans/multi-brand.md`: planning a second product or brand on the platform
- `docs/shared/assistant-open.md`: changing how the in-app assistant uses what the attendee had open, in either app
- `docs/shared/assistant.md`: changing the in-app assistant in either app
- `docs/shared/foldables.md`: changing layouts, panes, the map arrangement, tabletop or anything posture-related in either app
- `docs/shared/glance.md`: changing glanceables, distances, the compass, walking, map pins, the updates badge or hearts in either app
- `docs/shared/live-follow.md`: changing the Live Activity / Live Update, what it follows or shows, reminders or urgent announcements on the Lock Screen in either app
- `docs/shared/logging.md`: logging anything, adding a log event, or reading logs (all three repos)
- `docs/shared/my-schedule.md`: changing My schedule, the heart, reminders, the planner's proposals or the Undo history in either app
- `docs/shared/planner.md`: changing the planner, plan requests, the planner's example requests or onboarding in either app
- `docs/shared/screens.md`: changing server-driven screens, Home, the details, tabs, display config, the theme, status pills or banners in either app
- `docs/shared/search.md`: changing search in either app
- `docs/system/architecture-checks.md`: adding or changing an architecture rule, reading the arch report, or before committing (run it with --changed)
- `docs/system/auth-and-links.md`: changing API authentication, attestation, join links or app links
- `docs/system/ci-pipelines.md`: changing CI workflows in any repo
- `docs/system/coordination.md`: changing anything the apps consume, or working across repos
- `docs/system/journey.md`: changing the customer journey, its run API or test site, adding a participant (iOS, Android), or the release gate
- `docs/system/legal-entity.md`: adding a customer-facing surface (page, email, invoice, store text)
- `docs/system/overview.md`: starting work in any of the three repos, or on anything that crosses them
- `docs/system/platform-graph.md`: changing the graph builder, its scanners, layout or views, annotating an app screen or element, capturing the screens, comparing releases, checking whether an API field can go, or reading a trace
- `docs/system/release-and-ci.md`: changing deployment, the release phase or Heroku setup
- `docs/web/ai-credit.md`: adding an AI call or entry point, or changing AI limits
- `docs/web/ask-attnd-chat.md`: changing the chat panel, the composer, working cards (editable components in the chat) or how the chat looks and scrolls
- `docs/web/ask-attnd-model.md`: changing the chat's tool list, the model, the provider's request, the system prompt or the quality harness
- `docs/web/ask-attnd.md`: changing Ask Attnd, its tools, the chat panel, the full-screen canvas or agent.js
- `docs/web/background-work.md`: adding background or scheduled work, or changing push sending
- `docs/web/bookkeeping.md`: changing the books, the Stripe sync, expense categories, bank statement imports or the Schedule C report
- `docs/web/capabilities-console.md`: you need one console or event capability's permission, ask, MCP / chat tier or the cards that offer it (what a capability is: docs/web/capabilities.md)
- `docs/web/capabilities-platform.md`: you need one Platform, billing, jobs or books capability's permission, ask, tier or cards (what a capability is: docs/web/capabilities.md)
- `docs/web/capabilities-staff.md`: you need one Diagnostics, Prospects, Studio or AI credit capability's permission, ask, tier or cards (what a capability is: docs/web/capabilities.md)
- `docs/web/capabilities.md`: adding an action, component or MCP tool, or changing who may run it, whether it asks, or where it is offered
- `docs/web/console.md`: changing console pages, components, forms, undo/history, drafts, the theme or the console JavaScript
- `docs/web/content-pipeline.md`: changing the AI import, the crawler, website watching, change sets or how content reaches the apps
- `docs/web/data-model-platform.md`: you need the exact fields of a platform, billing, books, prospects, Studio or home table
- `docs/web/data-model.md`: you need a table's exact fields (the notes on what they mean are in docs/web/event-content.md and each area's doc; the platform apps are in docs/web/data-model-platform.md)
- `docs/web/design-system.md`: writing CSS, templates or new page layouts
- `docs/web/diagnostics.md`: changing diagnostics uploads, storage, retention, symbols or the staff diagnostics pages
- `docs/web/emails.md`: sending a new email or changing email templates, or adding a staff alert
- `docs/web/env-vars.md`: adding or changing a setting read from the environment
- `docs/web/event-content.md`: changing event / location / schedule item fields, context, themes, layouts or place images
- `docs/web/google-and-images.md`: calling a Google API or drawing / storing an image
- `docs/web/home-and-onboarding.md`: changing the public site, sign-up onboarding, showcase events or gallery covers
- `docs/web/mcp-design.md`: changing the MCP server design
- `docs/web/mcp.md`: changing MCP tools, OAuth or the MCP cards
- `docs/web/parity.md`: adding a console page or write action (the console-parity architecture rule reports a gap)
- `docs/web/performance.md`: touching hot paths, the bundle, page loading or adding indexes
- `docs/web/platform-and-billing.md`: changing plans, prices, billing, invoices, Stripe or Platform admin pages
- `docs/web/prospects.md`: changing Prospects discovery, contacts, test events or pitches
- `docs/web/security.md`: adding a view, changing sign-in, sessions, permissions or security headers
- `docs/web/see-it-work-story.md`: changing the See it work story, its captures, videos, manifest or publish_story, or adding a story step
- `docs/web/stack.md`: adding a dependency, a Django app or a top-level folder
- `docs/web/studio-spec.md`: changing Studio behaviour in depth
- `docs/web/studio.md`: changing Studio, hosted sites or website publishing
- `docs/web/testing.md`: running or adding tests, or setting up locally
<!-- /generated:read-before -->
