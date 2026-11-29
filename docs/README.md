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
- **Generated, not hand-kept**, where the code knows: [`web/data-model.md`](web/data-model.md)
  (`manage.py docs_models`), [`web/parity.md`](web/parity.md) (console/tests_parity.py), `LOG_EVENTS.md`
  (`scripts/logging/gen.py`), the rules in `.claude/rules/docs/`, this index and the "Read before" list in
  `CLAUDE.md` (`python3 scripts/docs/check.py --write`).
- **Checked on every test run** (`events/tests_docs.py` → `scripts/docs/check.py`; the apps run the same script in
  CI): front matter; every source file owned by a doc; backticked file names exist (here or in a sibling checkout);
  links resolve; `CLAUDE.md` ≤ 200 lines and each doc ≤ 40,000 characters (Claude Code cuts on-demand files there);
  no history in reference docs; every environment variable the settings read is in
  [`web/env-vars.md`](web/env-vars.md); generated parts current.
- **Kinds**: `reference` (how it works now), `shared-spec` (rules both apps implement), `spec` (an agreed spec of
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
| [`llc-migration.md`](ops/llc-migration.md) | Running list of every account, key, service, domain and listing to move to Attnd, LLC. (plan) | adding an account, key, certificate, service, domain, store listing or legal text |
| [`privacy-policy-draft.md`](ops/privacy-policy-draft.md) | The privacy policy text and what it promises. (plan) | changing what data is collected or shared |

### `docs/plans/`

| Doc | What it covers | Read when |
|---|---|---|
| [`event-ops.md`](plans/event-ops.md) | Work mode, roles, staff tools and modular features (agreed, not built). (plan) | planning event ops features |

### `docs/shared/`

| Doc | What it covers | Read when |
|---|---|---|
| [`assistant.md`](shared/assistant.md) | The event assistant both apps implement: actions, blocks, router, model path, plan editing, live help, sharing. (shared-spec) | changing the in-app assistant in either app |
| [`glance.md`](shared/glance.md) | Glance, hearts, distances, walking, planner, onboarding and Live Activity / Live Update rules both apps implement. (shared-spec) | changing glanceables, distances, walking, hearts, the planner or the Lock Screen follow in either app |
| [`logging.md`](shared/logging.md) | Unified logging, record format v2: the catalogue, envelope, levels, redaction, uploads, storage and how to query. (shared-spec) | logging anything, adding a log event, or reading logs (all three repos) |
| [`my-schedule.md`](shared/my-schedule.md) | One list: My schedule is the only stored list and the planner proposes edits to it. (shared-spec) | changing My schedule, the planner or proposals in either app |
| [`search.md`](shared/search.md) | In-app search both apps implement: matching, weights, time words, results. (shared-spec) | changing search in either app |

### `docs/system/`

| Doc | What it covers | Read when |
|---|---|---|
| [`auth-and-links.md`](system/auth-and-links.md) | API keys, attestation JWTs, CI keys, the retired v1 API, join and shared-plan links, well-known files. (reference) | changing API authentication, attestation, join links or app links |
| [`ci-pipelines.md`](system/ci-pipelines.md) | CI/CD for all three repos: lean mode now, the full pipeline and how to restore it. (reference) | changing CI workflows in any repo |
| [`coordination.md`](system/coordination.md) | Branching, who leads API changes, the contract and tracker, never breaking installed apps, the cloud environment. (reference) | changing anything the apps consume, or working across repos |
| [`legal-entity.md`](system/legal-entity.md) | Attnd is a service of Attnd, LLC: where that must appear. (reference) | adding a customer-facing surface (page, email, invoice, store text) |
| [`overview.md`](system/overview.md) | How attnd-web, attnd-ios and attnd-android work together: who does what, the bundle, pushes, offline, the shared specs. (reference) | starting work in any of the three repos, or on anything that crosses them |
| [`release-and-ci.md`](system/release-and-ci.md) | Heroku Procfile and release phase; see ci-pipelines.md for CI. (reference) | changing deployment, the release phase or Heroku setup |

### `docs/web/`

| Doc | What it covers | Read when |
|---|---|---|
| [`ai-credit.md`](web/ai-credit.md) | The AI spend ledger, monthly limits, overrides, warnings and the staff AI spend page. (reference) | adding an AI call or entry point, or changing AI limits |
| [`ask-attnd.md`](web/ask-attnd.md) | Registry of console views as tools, internal requests, the run loop, confirms, the chat and full-screen canvas, components in the chat. (reference) | changing Ask Attnd, its tools, the chat panel, the full-screen canvas or agent.js |
| [`background-work.md`](web/background-work.md) | AI jobs, django.tasks on Postgres, the 10-minute scheduler, push sending. (reference) | adding background or scheduled work, or changing push sending |
| [`console.md`](web/console.md) | Components, history, undo, drafts and Publish, theme, screens editor, maps, forms, toasts, overview, parity, widths and breakpoints. (reference) | changing console pages, components, forms, undo/history, drafts, the theme or the console JavaScript |
| [`content-pipeline.md`](web/content-pipeline.md) | AI import, manual editing and locks, website watching, review and change sets, content_version and pushes, the adaptive layout preset. (reference) | changing the AI import, the crawler, website watching, change sets or how content reaches the apps |
| [`data-model.md`](web/data-model.md) | Every model of our Django apps with its fields, relations and indexes, generated from the code. (generated) | you need a table's exact fields (the notes on what they mean are in docs/web/event-content.md and each area's doc) |
| [`design-system.md`](web/design-system.md) | One CSS design system: tokens, layers, layout primitives, components, rules. (reference) | writing CSS, templates or new page layouts |
| [`diagnostics.md`](web/diagnostics.md) | App log uploads, crash reports, request log, symbols and retrace, the staff panel and Logs explorer. (reference) | changing diagnostics uploads, storage, retention, symbols or the staff diagnostics pages |
| [`emails.md`](web/emails.md) | The one mail.send, email kinds and unsubscribe, the Emails log and Mailgun webhook. (reference) | sending a new email or changing email templates |
| [`env-vars.md`](web/env-vars.md) | Every environment variable the server reads, with its default. (reference) | adding or changing a setting read from the environment |
| [`event-content.md`](web/event-content.md) | What an event, place and item hold beyond the basic fields: context, music links, plan suggestions, place images, themes, screen layouts, tags. (reference) | changing event / location / schedule item fields, context, themes, layouts or place images |
| [`google-and-images.md`](web/google-and-images.md) | The one Google helper and its caching rules and quotas; the image pipeline and self-hosting. (reference) | calling a Google API or drawing / storing an image |
| [`home-and-onboarding.md`](web/home-and-onboarding.md) | The public home page, the composer, showcase events, the gallery, claims, covers. (reference) | changing the public site, sign-up onboarding, showcase events or gallery covers |
| [`mcp-design.md`](web/mcp-design.md) | Design notes behind the MCP server: OAuth choices, grants, tool exposure. (spec) | changing the MCP server design |
| [`mcp.md`](web/mcp.md) | OAuth, grants, the /mcp endpoint, which tools are offered, MCP Apps cards. (reference) | changing MCP tools, OAuth or the MCP cards |
| [`parity.md`](web/parity.md) | Every console URL, the components that draw it, and how the chat reaches each write. (generated) | adding a console page or write action (console/tests_parity.py fails on a gap) |
| [`performance.md`](web/performance.md) | Search, front-end loading, bundle caching, gzip, Lighthouse passes, database review rules. (reference) | touching hot paths, the bundle, page loading or adding indexes |
| [`platform-and-billing.md`](web/platform-and-billing.md) | Free/Standard/Studio plans, Stripe billing and invoices, the Platform area and its sub-tabs. (reference) | changing plans, prices, billing, invoices, Stripe or Platform admin pages |
| [`prospects.md`](web/prospects.md) | Discovery with web search, contacts checked against their pages, test events, outreach rules. (reference) | changing Prospects discovery, contacts, test events or pitches |
| [`security.md`](web/security.md) | Accounts and sign-ups, declaring permissions for views, sign-in methods, passkeys, CSP, sessions, rate limits, search engines. (reference) | adding a view, changing sign-in, sessions, permissions or security headers |
| [`stack.md`](web/stack.md) | Python/Django/Postgres stack, the Django apps and what each is for, the dependency policy, parked tickets. (reference) | adding a dependency, a Django app or a top-level folder |
| [`studio-spec.md`](web/studio-spec.md) | The full Studio spec: tiers, hosting, data library, AI, import, publishing, quality, styles. (spec) | changing Studio behaviour in depth |
| [`studio.md`](web/studio.md) | AI-designed event websites: access, hosting and security, the data library, AI runs, import, publishing, quality and safety. (reference) | changing Studio, hosted sites or website publishing |
| [`testing.md`](web/testing.md) | Local Postgres, the test suite, live integration tests against a server. (reference) | running or adding tests, or setting up locally |
<!-- /generated:index -->
