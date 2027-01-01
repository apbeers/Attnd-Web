---
kind: reference
summary: Index of every doc, and the rules that keep them true to the code.
read-when: adding, moving or splitting a doc, or changing scripts/docs/check.py
owns:
  - "scripts/docs/**"
  - "events/tests_docs.py"
---

# Attnd docs

`CLAUDE.md` in each repo is a short index that loads in every session. Everything else is here, loaded only when it
is needed: each doc's `owns` globs become a path-scoped rule in `.claude/rules/docs/` (generated), so Claude Code is
pointed at the right doc as soon as it opens one of those files.

attnd-web is the coordinating repo: [`system/`](system/overview.md) says how the three repos work together and
[`shared/`](shared/) holds the rules both apps implement. The app repos have their own `docs/` for how each app does
it, and link back here.

## Keeping docs true

- **One home per fact.** Each doc says what it covers (`summary`), when to read it (`read-when`) and which files it
  describes (`owns`). Shared app rules live in `docs/shared/` only; an app doc links to them and says what differs.
- **Present tense, current state.** A reference doc says how things work now. When a decision changes something,
  rewrite the doc and add one dated line to [`decisions.md`](decisions.md). No dated owner notes, batch or build
  numbers in reference docs (the check fails on them). Git has the rest of the history.
- **Same commit.** A change that alters behaviour updates the doc that owns the file in the same commit.
  `python3 scripts/docs/check.py --owner <path>` names the doc; `--changed origin/develop` lists docs whose files
  changed without them.
- **Generated, not hand-kept**, where the code knows: [`web/data-model.md`](web/data-model.md) and [`web/data-model-platform.md`](web/data-model-platform.md)
  (`manage.py docs_models`), [`web/capabilities.md`](web/capabilities.md) (`manage.py docs_capabilities`, also run by
  `check.py --write`), [`web/parity.md`](web/parity.md) (the `console-parity` rule of `scripts/arch/check.py`), `LOG_EVENTS.md`
  (`scripts/logging/gen.py`), the rules in `.claude/rules/docs/`, this index and the "Read before" list in
  `CLAUDE.md` (`python3 scripts/docs/check.py --write`).
- **Checked** by `scripts/docs/check.py` (here as the architecture check's `docs-check` rule, a warning in CI
  until it is flipped to an error, [`system/architecture-checks.md`](system/architecture-checks.md); the apps run the
  same script in their CI): front matter; every source file owned by a doc; backticked file names exist (here or in a sibling checkout);
  links resolve; `CLAUDE.md` ≤ 200 lines and each doc ≤ 40,000 characters (Claude Code cuts on-demand files there);
  no history in reference docs; every environment variable the settings read is in
  [`web/env-vars.md`](web/env-vars.md); generated parts current.
- **Kinds**: `reference` (how it works now), `shared-spec` (the current rules both apps implement; no history, like `reference`), `spec` (an agreed spec of
  one repo with its dated updates), `plan` (agreed, not built, or a running checklist), `decision` (the log),
  `snapshot` (a dated review or handoff, frozen: `archive/`), `generated`.
- **Size.** Over 40,000 characters, split by sub-area (e.g. `web/ask-attnd.md` → the loop / the chat UI).

## Index

<!-- generated:index -->
### `docs/`

| Doc | What it covers | Read when |
|---|---|---|
| [`decisions.md`](decisions.md) | Dated owner decisions behind how things work, one line each, newest last, linked to the doc that describes the result. (decision) | you wonder why something is the way it is, or record a new decision |

### `docs/archive/`

| Doc | What it covers | Read when |
|---|---|---|
| [`db-review.md`](archive/db-review.md) | The database review of Nov 22, 2026: indexes, constraints, measurements. (snapshot) | checking why an index or constraint exists |
| [`decisions-2026-11.md`](archive/decisions-2026-11.md) | The dated owner decisions of November 2026, moved out of decisions.md to keep it under the doc budget. (decision) | you wonder why something decided in November 2026 is the way it is |
| [`decisions-2026-12-01.md`](archive/decisions-2026-12-01.md) | The dated owner decisions of December 1–5, 2026, moved out of decisions.md to keep it under the doc budget. (decision) | you wonder why something decided in the first days of December 2026 is the way it is |
| [`decisions-2026-12-08.md`](archive/decisions-2026-12-08.md) | The dated owner decisions of December 8–10, 2026, moved out of decisions.md to keep it under the doc budget. (decision) | you wonder why something decided on December 8–10, 2026 is the way it is |
| [`handoff.md`](archive/handoff.md) | Where work stopped on Nov 22, 2026. (snapshot) | only for history |
| [`logging-spec.md`](archive/logging-spec.md) | The first logging spec (Nov 15, 2026), replaced by docs/shared/logging.md. (snapshot) | only for history |
| [`permissions-review.md`](archive/permissions-review.md) | The permissions review of Nov 22, 2026 (deny by default). (snapshot) | checking why a permission rule exists |
| [`planner-view-spec.md`](archive/planner-view-spec.md) | The plan page spec of Nov 19, 2026 (replaced by the Ask Attnd chat and the one list). (snapshot) | only for history |

### `docs/assistant_eval/`

| Doc | What it covers | Read when |
|---|---|---|
| [`README.md`](assistant_eval/README.md) | The shared assistant eval: questions, the frozen DEMO bundle, grading, how each app runs it. (reference) | changing the assistant or the DEMO event |
| [`findings-ios-2026-11-22.md`](assistant_eval/findings-ios-2026-11-22.md) | Findings from the first iOS assistant eval run. (snapshot) | only for history |

### `docs/ops/`

| Doc | What it covers | Read when |
|---|---|---|
| [`azure.md`](ops/azure.md) | How Attnd runs on Azure: the resources, start-up, settings and keys, files, email, releases and one-off commands. (reference) | changing anything about Azure hosting, its start-up, settings, files or email, or releasing to Azure |
| [`go-to-market.md`](ops/go-to-market.md) | Who Attnd sells to, the offer and pricing ladder, the channels, and how Claude Duet runs prospecting with the owner approving. (plan) | working on prospecting, pitches, pricing, onboarding of new organizers, or the MCP tools Duet uses |
| [`llc-migration.md`](ops/llc-migration.md) | Running list of every account, key, service, domain and listing to move to Attnd, LLC. (plan) | adding an account, key, certificate, service, domain, store listing or legal text |
| [`privacy-policy-draft.md`](ops/privacy-policy-draft.md) | The privacy policy text and what it promises. (plan) | changing what data is collected or shared |
| [`weekly-maintenance.md`](ops/weekly-maintenance.md) | The weekly maintenance runbook: health, upgrades, build, the dev gate, the release of the proven commits to production and the stores, rollback and the report; the standing authorization, the launch suite and the gap audit. (reference) | running the weekly maintenance, or changing what it does, its scripts or its flow diagram |

### `docs/plans/`

| Doc | What it covers | Read when |
|---|---|---|
| [`event-ops.md`](plans/event-ops.md) | Work mode, roles, staff tools and modular features (agreed, not built). (plan) | planning event ops features |
| [`multi-brand.md`](plans/multi-brand.md) | Draft, not started. What a second product (a passport app) on the Attnd platform takes: brand config, hosting, platform vs product code, billing, Books, MCP, the apps, stores and legal, and the prep work worth doing now. (plan) | planning a second product or brand on the platform |

### `docs/shared/`

| Doc | What it covers | Read when |
|---|---|---|
| [`assistant-open.md`](shared/assistant-open.md) | What's open when Ask Attnd starts (API-037): the open context, the focus, subject-less questions, the chip, the OPEN prompt line, reports, logging, eval. (shared-spec) | changing how the in-app assistant uses what the attendee had open, in either app |
| [`assistant.md`](shared/assistant.md) | Ask Attnd, the in-app assistant both apps implement: actions, blocks, components, router, memory, model path, proposals, plan edits, live help, why-not, sharing, the chat, logging, tests. (shared-spec) | changing the in-app assistant in either app |
| [`foldables.md`](shared/foldables.md) | Two panes and fold postures both apps implement: PanePair, the primary pane per screen, posture rules, detail and Home columns, the tabletop glance and split, the Undo toast pane, keeping state across fold / unfold. (shared-spec) | changing layouts, panes, the map arrangement, tabletop or anything posture-related in either app |
| [`glance.md`](shared/glance.md) | Glance rules both apps implement: relative times, distance units, the compass arrow, walking estimates and routes, map glanceables, peek, the updates badge and banner, hearts in the UI, tags and urgent display, screenshot mode, events without a map. (shared-spec) | changing glanceables, distances, the compass, walking, map pins, the updates badge or hearts in either app |
| [`live-follow.md`](shared/live-follow.md) | Follow on Lock Screen both apps implement (iOS Live Activity, Android Live Update): what it follows, content, start, wake-ups, links and buttons, urgent announcements, reminders. (shared-spec) | changing the Live Activity / Live Update, what it follows or shows, reminders or urgent announcements on the Lock Screen in either app |
| [`logging.md`](shared/logging.md) | Unified logging, record format v2: the catalogue, envelope, levels per build, redaction, request ids, debug mode, uploads, crash reports, perf counts, how to read logs. (shared-spec) | logging anything, adding a log event, or reading logs (all three repos) |
| [`my-schedule.md`](shared/my-schedule.md) | My schedule, the one stored list both apps keep: entries, sources and reasons, reminders, organizer changes, migration, the heart, sections, proposals and Undo, the derived day view, sharing. (shared-spec) | changing My schedule, the heart, reminders, the planner's proposals or the Undo history in either app |
| [`planner.md`](shared/planner.md) | The planner both apps implement (preferences, plan requests, TF-IDF similarity, scheduling rules 1–20, reasons, swap, summary, change detection) and the onboarding cards. (shared-spec) | changing the planner, plan requests, the planner's example requests or onboarding in either app |
| [`screens.md`](shared/screens.md) | Server-driven screens and display both apps implement: the sections header and saved ETag, the refresh retry backoff, layout rules and facts, the one renderer, catalogue 2 screens, display defaults, tabs, schedule-only events (no map), theme colours, status pills, swipe to dismiss, the in-app banner. (shared-spec) | changing server-driven screens, Home, the details, tabs, display config, the theme, status pills or banners in either app |
| [`search.md`](shared/search.md) | In-app search both apps implement: the sheet, matching, weights, time words, ranking, results, the My Schedule list, jumps, usage. (shared-spec) | changing search in either app |

### `docs/system/`

| Doc | What it covers | Read when |
|---|---|---|
| [`architecture-checks.md`](system/architecture-checks.md) | The architecture check of all three repos: one engine (scripts/arch/check.py), rules as data (docs/arch.toml), severities, output, the web, iOS, Android and cross-repo rules, the layering graph, adding a rule, flipping warn to error, how agents use it. (reference) | adding or changing an architecture rule, reading the arch report, or before committing (run it with --changed) |
| [`auth-and-links.md`](system/auth-and-links.md) | API keys, attestation JWTs, CI keys, the retired v1 API, join and shared-plan links, well-known files. (reference) | changing API authentication, attestation, join links or app links |
| [`ci-pipelines.md`](system/ci-pipelines.md) | CI/CD for all three repos: lean mode now, the full pipeline and how to restore it. (reference) | changing CI workflows in any repo |
| [`coordination.md`](system/coordination.md) | Branching, who leads API changes, the contract and tracker, never breaking installed apps, the cloud environment. (reference) | changing anything the apps consume, or working across repos |
| [`journey.md`](system/journey.md) | The customer journey on dev: one workflow drives a real customer's path end to end (public site, sign-up and AI import, claim, Stripe test payments, console edits seen by attendees); the run API, the test festival site, step names, timeouts, the participant protocol for the apps, cleanup and the release gate. (reference) | changing the customer journey, its run API or test site, adding a participant (iOS, Android), or the release gate |
| [`legal-entity.md`](system/legal-entity.md) | Attnd is a service of Attnd, LLC: where that must appear. (reference) | adding a customer-facing surface (page, email, invoice, store text) |
| [`overview.md`](system/overview.md) | How attnd-web, attnd-ios and attnd-android work together: who does what, the bundle, pushes, offline, the shared specs. (reference) | starting work in any of the three repos, or on anything that crosses them |
| [`platform-graph.md`](system/platform-graph.md) | The platform connection graph: one graph of the server, the API and both apps (traced on the DEMO fixture + the apps scanned), how CI builds and ships it, node ids, annotations, screen elements and the captured screenshots, the Trace / iOS / Android / Screens / Roots 3D / Changes views, the stored releases and their diff, the deprecation link and the MCP trace tool. (reference) | changing the graph builder, its scanners, layout or views, annotating an app screen or element, capturing the screens, comparing releases, checking whether an API field can go, or reading a trace |
| [`release-and-ci.md`](system/release-and-ci.md) | How the web reaches dev and production, the Procfile and its release steps; see ci-pipelines.md for CI. (reference) | changing deployment, the release phase or Heroku setup |

### `docs/web/`

| Doc | What it covers | Read when |
|---|---|---|
| [`ai-credit.md`](web/ai-credit.md) | The AI spend ledger, monthly limits, overrides, warnings and the staff AI spend page. (reference) | adding an AI call or entry point, or changing AI limits |
| [`ask-attnd-chat.md`](web/ask-attnd-chat.md) | The Ask Attnd chat UI: the panel and its one composer, one chat on every width, working cards, the send animation, status marks, the thinking line. (reference) | changing the chat panel, the composer, working cards (editable components in the chat) or how the chat looks and scrolls |
| [`ask-attnd-model.md`](web/ask-attnd-model.md) | What Ask Attnd sends the model: its tools in tiers (core loaded, catalog deferred behind tool search), the provider and request rules, the quality harness. (reference) | changing the chat's tool list, the model, the provider's request, the system prompt or the quality harness |
| [`ask-attnd.md`](web/ask-attnd.md) | Registry of console views as tools, internal requests, the run loop, confirms, the chat and full-screen canvas, components in the chat. (reference) | changing Ask Attnd, its tools, the chat panel, the full-screen canvas or agent.js |
| [`background-work.md`](web/background-work.md) | AI jobs, django.tasks on Postgres, the 10-minute scheduler, push sending. (reference) | adding background or scheduled work, or changing push sending |
| [`bookkeeping.md`](web/bookkeeping.md) | Platform → Books, the business's bookkeeping for Schedule C: the Stripe sync, expenses and receipts, owner entries, bank statements, the report and its exports. (reference) | changing the books, the Stripe sync, expense categories, bank statement imports or the Schedule C report |
| [`capabilities-console.md`](web/capabilities-console.md) | An event and the console: each capability with who may run it, whether it asks, how MCP and the chat reach it and the components that offer it. (generated) | you need one console or event capability's permission, ask, MCP / chat tier or the cards that offer it (what a capability is: docs/web/capabilities.md) |
| [`capabilities-platform.md`](web/capabilities-platform.md) | The Platform and the books: each capability with who may run it, whether it asks, how MCP and the chat reach it and the components that offer it. (generated) | you need one Platform, billing, jobs or books capability's permission, ask, tier or cards (what a capability is: docs/web/capabilities.md) |
| [`capabilities-staff.md`](web/capabilities-staff.md) | Staff areas: each capability with who may run it, whether it asks, how MCP and the chat reach it and the components that offer it. (generated) | you need one Diagnostics, Prospects, Studio or AI credit capability's permission, ask, tier or cards (what a capability is: docs/web/capabilities.md) |
| [`capabilities.md`](web/capabilities.md) | Every capability (console views, components, function reads, the runners' own tools) and how each surface reaches it. (generated) | adding an action, component or MCP tool, or changing who may run it, whether it asks, or where it is offered |
| [`console.md`](web/console.md) | Components, history, undo, drafts and Publish, theme, screens editor, maps, forms, toasts, overview, parity, widths and breakpoints. (reference) | changing console pages, components, forms, undo/history, drafts, the theme or the console JavaScript |
| [`content-pipeline.md`](web/content-pipeline.md) | AI import, manual editing and locks, website watching, review and change sets, content_version and pushes, the adaptive layout preset. (reference) | changing the AI import, the crawler, website watching, change sets or how content reaches the apps |
| [`data-model-platform.md`](web/data-model-platform.md) | Every model of the platform-side Django apps (platform_admin, prospects, studio, home, background, mcp_server, attestation, join) with its fields, relations and indexes, generated from the code. (generated) | you need the exact fields of a platform, billing, books, prospects, Studio or home table |
| [`data-model.md`](web/data-model.md) | Every model of the event-side Django apps (events, scrape, console, agent, credit, diagnostics) with its fields, relations and indexes, generated from the code. (generated) | you need a table's exact fields (the notes on what they mean are in docs/web/event-content.md and each area's doc; the platform apps are in docs/web/data-model-platform.md) |
| [`design-system.md`](web/design-system.md) | One CSS design system: tokens, layers, layout primitives, components, rules. (reference) | writing CSS, templates or new page layouts |
| [`diagnostics.md`](web/diagnostics.md) | The server side of unified logging: the logger and capture, request log, uploads, storage and purge, error groups, symbols and retrace, the staff panel and Logs explorer, the browser capture. (reference) | changing diagnostics uploads, storage, retention, symbols or the staff diagnostics pages |
| [`emails.md`](web/emails.md) | The one mail.send, email kinds and unsubscribe, sending limits and retries, staff alerts (reference ids and links), the Emails log and Mailgun webhook. (reference) | sending a new email or changing email templates, or adding a staff alert |
| [`env-vars.md`](web/env-vars.md) | Every environment variable the server reads, with its default. (reference) | adding or changing a setting read from the environment |
| [`event-content.md`](web/event-content.md) | What an event, place and item hold beyond the basic fields: context, music links, plan suggestions, place images, themes, screen layouts, tags. (reference) | changing event / location / schedule item fields, context, themes, layouts or place images |
| [`google-and-images.md`](web/google-and-images.md) | The one Google helper and its caching rules and quotas; the image pipeline and self-hosting. (reference) | calling a Google API or drawing / storing an image |
| [`home-and-onboarding.md`](web/home-and-onboarding.md) | The public home page, the composer, showcase events, the gallery, claims, covers; See it work (the story manifest, the remote-control sandbox, the embed widget), the clickable prototype and per-prospect pitch pages. (reference) | changing the public site, sign-up onboarding, showcase events or gallery covers |
| [`mcp-design.md`](web/mcp-design.md) | Design notes behind the MCP server: OAuth choices, grants, tool exposure. (spec) | changing the MCP server design |
| [`mcp.md`](web/mcp.md) | OAuth, grants, the /mcp endpoint, which tools are offered, MCP Apps cards. (reference) | changing MCP tools, OAuth or the MCP cards |
| [`parity.md`](web/parity.md) | Every console URL, the components that draw it, and how the chat reaches each write. (generated) | adding a console page or write action (the console-parity architecture rule reports a gap) |
| [`performance.md`](web/performance.md) | Search, front-end loading, bundle caching, gzip, Lighthouse passes, database review rules. (reference) | touching hot paths, the bundle, page loading or adding indexes |
| [`platform-and-billing.md`](web/platform-and-billing.md) | Free/Standard/Studio plans, Stripe billing and invoices, the Platform area and its sub-tabs. (reference) | changing plans, prices, billing, invoices, Stripe or Platform admin pages |
| [`prospects.md`](web/prospects.md) | Discovery with web search, contacts checked against their pages, test events, outreach rules. (reference) | changing Prospects discovery, contacts, test events or pitches |
| [`security.md`](web/security.md) | Accounts and sign-ups, declaring permissions for views, sign-in methods, passkeys, CSP, sessions, rate limits, search engines, rough location and the geo-block monitor. (reference) | adding a view, changing sign-in, sessions, permissions or security headers |
| [`see-it-work-story.md`](web/see-it-work-story.md) | The "See it work" story: the story files, the captures (app story states, console capture), the videos, the story.json manifest the page reads, publish_story and the CI that makes a set. (reference) | changing the See it work story, its captures, videos, manifest or publish_story, or adding a story step |
| [`stack.md`](web/stack.md) | Python/Django/Postgres stack, the Django apps and what each is for, the dependency policy, parked tickets. (reference) | adding a dependency, a Django app or a top-level folder |
| [`studio-spec.md`](web/studio-spec.md) | The full Studio spec: tiers, hosting, data library, AI, import, publishing, quality, styles. (spec) | changing Studio behaviour in depth |
| [`studio.md`](web/studio.md) | AI-designed event websites: access, hosting and security, the data library, AI runs, import, publishing, quality and safety. (reference) | changing Studio, hosted sites or website publishing |
| [`testing.md`](web/testing.md) | Local Postgres, the test suite, live integration tests against a server. (reference) | running or adding tests, or setting up locally |
<!-- /generated:index -->
