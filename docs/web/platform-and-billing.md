---
kind: reference
summary: Free/Standard/Studio plans, Stripe billing and invoices, the Platform area and its sub-tabs.
read-when: changing plans, prices, billing, invoices, Stripe or Platform admin pages
owns:
  - "platform_admin/**"
  - "console/views_billing.py"
  - "console/components/catalog_billing.py"
  - "console/components/catalog_staff.py"
  - "events/versions.py"
  - "events/client_info.py"
  - "console/templates/console/admin_usage.html"
---
# Plans, billing and the Platform admin

## Plans and the Platform admin (D1 + D2; `platform_admin/`)

- **Plan and override badges**: the `event_header` component (every event page and the chat) shows the plan
  (`plans.header_badges`: Free / Standard / Studio; the old Paid badge is dropped there) and **Override** when an
  `EventOverride` or the owner's `AiLimitOverride` changes something (`plans.override_details`; a notes-only row doesn't
  count). Staff see what it changes in its title, platform admins get a link to the event's Platform page; organizers
  only see that one applies.
- **Plans** (`platform_admin/plans.py`): **Free** (unpaid demo, the free phone limit, API-025), **Standard** ($299:
  paid, no phone limit, nearby listing), **Studio** ($499: Standard + publishing the Studio website). `plan_of(event)`
  from `Event.plan` / `paid`. Prices, the free phone limit and new accounts' daily AI imports live in
  `PlatformSettings` (pk 1, cached 30 s; first values 299 / 499 / `FREE_DEVICE_LIMIT`); every price label comes from
  there (`price_label`), or from the event's own price (below). Without Stripe keys **Remove the limit** (a Standard
  request) and **Upgrade to publish** (a Studio request) make an `UpgradeRequest` (one pending per event and kind) and
  email `ADMINS`; with them they go to Checkout (Billing, below).
- **Per-event prices** (so a real 50-cent test payment works, and Duet can price a customer's event):
  `EventOverride.standard_price_usd` / `studio_price_usd` (nullable; empty = the platform price). `plans.prices(event)`
  / `price_label(kind, event)` apply them, and every price for an event goes through them: the upgrade request's
  `price_usd` and its email, `billing.issue` (Pay now's invoice, `send_invoice` without an amount, approving a
  request), so the Checkout amount, and every label the organizer sees (Billing's Pay now / Upgrade to Studio, Remove
  the limit, Upgrade to publish, Home's limit line, the request thank-you, the pitch page's prices through
  `events.hooks.event_override`). Set on the Platform event page's **Price for this event** panel or with
  `set_event_price` (`platform:event_price`, POST `plan` + `price`; platform admins; always asks; Ask Attnd and MCP):
  at least `plans.MIN_EVENT_PRICE` ($0.50, Stripe's card minimum), no price = back to the platform's; a free event
  is its plan in the overrides, not a $0 price. The event's open invoices for that plan at another amount become void
  (`billing.void_open_at_other_price`), so the next Pay now is issued at the new price; a Checkout already started for
  one still records its payment. A History entry on the `EventOverride`, logged `server.billing.price_set`; not in
  Undo (like every Platform change: it always asks). The event header's Override badge lists it ("Standard price:
  $0.50").
- **Staff-made events**: `create_event` (`platform:event_create`, POST, platform admins; Platform →
  Event overrides → **New event**, Ask Attnd, MCP) makes a regular draft event (not `testing_only`, no prospect):
  name, start, optional end (a date alone = the end of that day), IANA time zone, address. `create_event` owns it
  yourself and runs at once (Undo removes it); `create_event_for_owner` (always asks) gives it to an account by
  email, which must exist with a confirmed email (as `assign_event_owner`). It lands on the owner's Your events like
  one they made, so they can open it, set its price on the Platform and pay on its Billing page, also when the staff
  member is the owner. Logged `server.event.created_by_staff`.
- **One Platform entry** (`platform_admin/areas.py`): the console's top bar shows organizers and
  staff the same links except one **Platform** button (only with a platform permission; it opens the person's first
  sub-tab). Every admin tool is a Platform sub-tab gated by its own permission (`{% platform_nav "<key>" %}` at the
  top of each area page; their URLs are unchanged, so old links work): Health, Customers, Upgrade requests, Pricing,
  Overrides (platform admins), AI spend, Diagnostics, Jobs (superusers), Prospects, Claims, Studio reports (staff), App usage (platform
 admins), plus the actions **Preview onboarding** and **Django admin** (superusers). Architecture, App options, Brand, Emails, Site styles and Components are sub-tabs. The full-screen canvas likewise has one **Platform** tab (Health, AI spend,
  Prospects sections, each only with its permission; toolbar AI limits / Overrides / Discovery settings / CSV).
  `platform_admin/tests_nav.py` asserts the top bar and the canvas tabs of an organizer and of staff / a superuser
  differ only by Platform. A new admin tool = a row in `areas.AREAS` + the nav tag on its page, never a top-bar link.
- **Architecture, App options, Brand** (Platform sub-tabs): **Architecture** (`platform:architecture`,
  superusers: `platform_admin.view_architecture` is in no role) = `docs/system/architecture.toml` (hand-written nodes for
  what code can't see: apps, App Clip, widgets, Heroku, DNS, every outside service with hosts, env vars, edges; flows;
  TOML because the standard library reads it) + what `platform_admin/architecture.py` generates (Django apps, models
  as an ERD with admin links, URL namespaces, API v2 endpoints, push types, Ask Attnd counts, env vars set / missing)
  + a live status per service (Google counters, push delivered / failed, the AI ledger, the email log, endpoint
  timings: green / amber / red). A server-drawn layered SVG (Clients → Edge → Django apps → Data → External) with pan /
  zoom, search, layer toggles, a side panel (code links on GitHub develop), Flows (QR → join, AI import, watching,
  urgent, preview phone, Studio publish, AI credit; step by step, Reduce Motion: a list), Data tab, export SVG / PNG /
  Markdown. **Maintenance** (`platform:architecture_maintenance`, the same permission) draws the weekly maintenance
  flow from `platform_admin/maintenance.py` (the `maintenance_flow` component: phases, steps, gates with their fail
  targets, the database branch, the one-line rule and a Last run strip from the `maintenance:weekly` JobRun); the
  runbook is [`docs/ops/weekly-maintenance.md`](../ops/weekly-maintenance.md). More tabs draw the platform connection graph CI ships with the deploy: **Trace** (any node's
  upstream and downstream paths, and for an API field or endpoint who still reads it), **iOS**, **Android**,
  **Screens**, **Roots 3D** (`roots.js`, WebGL, no libraries) and **Changes** (between two deploys' stored graphs,
  `GraphSnapshot`) ([`platform-graph.md`](../system/platform-graph.md)). **Adding an integration = add it to docs/system/architecture.toml**: the `architecture-toml-drift` architecture rule reports a
  Django app, an https host our code names, a settings env var or a push type is missing there. **App options**
  (`platform:app_options`): every server-driven option (display config and preset defaults, the layout catalogue
  per screen with since / needs / parts, conditions, theme roles and defaults, Live Activity settings). **Brand**
  (`platform:brand`, staff; public copy `/brand/`, `home:brand`): wordmark and app icon SVG, the PNG icons, colours,
  type, voice, do / don't, a zip of everything. The brand data, files and page response are the design system's
  (`design/brand.py`, `design/_brand_body.html`); `home.views.brand_public` draws the public copy.
- **Books** (`books:home`, `/console/platform/books/`, `platform_admin.manage_books`: platform admins and superusers):
  the business's bookkeeping for Schedule C: Stripe's balance transactions synced as income, fees, refunds and payouts
  (the sales tax kept apart), expenses with private receipts, owner draws and contributions, bank statement CSVs and
  the report for any date range with its CSVs. Its own doc: [bookkeeping](bookkeeping.md).
- **Jobs** (`platform:jobs`, `platform_admin/views_jobs.py` + `platform_admin/jobs.py`; Dec 3, 2026): the background
  jobs that ran, from `background.JobRun` ([background-work](background-work.md) → Job runs). Superusers only
  (`background.view_jobrun` / `change_jobrun` are in no role); Ask Attnd reads `platform_jobs` and `platform_job`.
  Components (`console/components/catalog_staff.py`, also chat / MCP cards): `jobs_overview` (the alerts, the four numbers,
  Running now), `job_detail` (a job's top: status, the facts, its result, Stop / Retry) and `job_row` (chat only).
  The page: alerts (scheduler not run for 25 min or steps overdue, the month's AI spend on course past the platform
  alert, connections ≥ 80 % of the limit), four numbers (running now; jobs, failures and failure rate in 24 h; their
  AI cost and time; AI this month with the straight-line projection), **Running now** (stuck ones flagged past their
  kind's limit: scheduler steps 15 min, AI imports 20, Studio / Ask Attnd their own cap + 5, discovery 45, tasks 30, the customer
  journey `journey` 90 ([`system/journey.md`](../system/journey.md)),
  **Recent jobs** (100, filters kind / status / `?event=`; scheduler steps that went fine only with "Scheduler steps
  that went fine", `?scheduler=1`, as 15 of them run every 10 minutes): started, kind and detail, who or what it ran
  for (person → their customer page, event → its overview, the event's owner when someone else ran it, else
  Scheduler / Prospects / Attnd), status, duration, peak memory (+ growth), AI cost and tokens, changes. **Totals per
  kind** for 24 h and 7 days (runs, failed incl. lost, failure rate, total time, AI cost), **Scheduler** (each step's
  last run in 7 days, status, time, Overdue after 25 min), **AI cost this month** (whole ledger, the part in jobs,
  projection vs `AiLimits.platform_alert_usd`, cost by kind) and **Database connections** (`pg_stat_activity` of this
  database by state vs `max_connections`, the per-process pool size). A job's page (`platform:job`): who / when /
  took + CPU / peak memory / AI calls and tokens, its result (the task card's title, summary and link for imports and
  Studio runs, the change set, the Ask Attnd goal and summary, discovery's counts, a task's return value or
  traceback), for an AI import whose site gave nothing a warning first ("Couldn’t read <host>: <reason>; built from
  …", `result.unread`) and one that kept a prospect's guessed dates a warning too ("Dates not announced yet
  (estimated): …", `result.dates_estimated`), **Pages read** (every page the crawl asked for: URL, HTTP status, ms, bytes, used or why not, image pixel sizes and PDF pages; the one-hop follow, another public page read when the site refused, and the fall back to the prospect's details; `result.fetch`), for a failed import **Failure** (the exception's type, message and our own frames, `result.failure`, kept with the pages read), its error group and TaskRun (DB time), a **timeline** (start, the job's own steps, outside calls from its
  spans, the end), **What it changed** (the History entries it wrote, old → new, Undo for the person who can still
  undo them; the event's History), its **AI calls** (`AiSpend.job_run`) and **log lines** (the context's lines while
  it ran; Open in Logs). **Stop** (running AI imports: `scrape.jobs.stop`; Ask Attnd runs: `agent.loop.stop`) and
  **Retry** (failed or lost AI imports that didn't read an attached file: `jobs.restart` / a prospect's
  `testing.restart`; Studio runs: `studio.agent.retry` within the event's Studio budget, one run at a time; discovery:
  a new run; queued tasks: a copy of the row) always ask (page `data-confirm`, Ask Attnd `stop_job` / `retry_job`,
  `ask='always'`) and log `task.job.action`; scheduler steps aren't retried (the next run is ≤ 10 min away). The
  scheduler's `jobs` step (`jobs.watch`) closes running rows whose worker is gone as `lost` (a newer run of the same
  key, its own row ended, or 6 h with nothing to ask), logs `task.job.stuck` once per run past its limit and
  `task.job.failing` when a kind's last 3 finished runs in 24 h all failed (error records: an error group per kind, so
  the alert email of [logging](../shared/logging.md) §6), and `task.job.cost_forecast` once a month when the
  projection passes the platform alert before the spend does (`AiCreditNotice` level `forecast`). The MCP tool `jobs`
  (superusers, read-only, [mcp](mcp.md)) returns the same. Tests: `platform_admin/tests_jobs.py`.
- **Connected apps** (`platform:connected_apps`, `platform_admin/views_mcp.py`, `mcp_server.use_mcp`): the MCP
  grants ([`mcp-design.md`](mcp-design.md)). The page reads and revokes them through `platform_admin/hooks.py`
  (`mcp_grants`, `revoke_mcp_grant`), which `mcp_server/apps.py` provides: the Platform admin never imports the MCP
  server above it. The connections are components (`console/components/catalog_staff.py`, also chat / MCP cards):
  `connected_apps` (every connection the person may see, and the recently ended ones) of `connected_app_row` (one
  connection with Revoke, which always asks). **Recent sessions** (Dec 2, 2026, replacing the last 30 MCP runs): the last 30 MCP sessions
  ([`mcp.md`](mcp.md) → Sessions and history) in a `data_table`: started, person (admins), assistant, length,
  changes (with "N waiting" / "N failed" badges), reads, events touched and **Open** →
  `platform:connected_app_session` (`/console/platform/connected-apps/sessions/<id>/`, `@requires(mcp_server.use_mcp)`, the
  read action `platform_connected_app_session`): every call in a table (time, tool, the change's line and the argument
  summary, event, outcome badge, result count and size, time taken), and for the person's own session a link that
  opens it in Ask Attnd (`/console/assistant/?mcp=<id>`, where Undo is). Staff see their own sessions; platform admins
  (`mcp_server.manage_mcp`) see everyone's; anyone else's session is a 404.
- **Billing** (`platform_admin/billing.py`, `Invoice`, `console/views_billing.py`, component `event_billing`,
  sidenav **Billing**, owner + event admins): plan, total paid, invoices (sequential `ATT-2026-0001`, date, amount,
  Paid / Due, a hand-written PDF; numbers never repeat: `billing.next_number` takes them from `InvoiceCounter`, one row
  per year locked while a number is taken, which only goes up, so deleting an invoice or its event (the customer
  journey's cleanup) never frees its number; never below the highest number still on an invoice; seeded by
  migration 0008 from the invoices and the receipt / invoice email subjects in `EmailLog`), **Send a receipt** (always asks; the PDF attached), CSV export. **Pay now** = Stripe
  Checkout for an open invoice; the webhook (`console:stripe_webhook`, public, Stripe's signature) marks it paid.
  `billing.handle_webhook` takes **both payload styles**, so the Stripe side can be set up either way: it checks the
  `Stripe-Signature` header first (`stripe.WebhookSignature.verify_header`, the same scheme for both), then reads the
  JSON: a **thin event notification** (`object: v2.core.event`, or a `related_object` and no `data`) goes through
  `StripeClient.parse_event_notification`, and on `v1.checkout.session.completed` or
  `v1.checkout.session.async_payment_succeeded` (a delayed payment method's money arriving after Checkout completed
  unpaid) the session named by `related_object.id` is retrieved (`billing.retrieve_session`, the same call as the
  return path's) and completed; a **snapshot event** (`checkout.session.completed` /
  `checkout.session.async_payment_succeeded` with `data.object`) is completed from its payload. Completing pays only a
  session whose `payment_status` is paid, once, under the invoice's row lock (`billing.COMPLETED_TYPES`); every other
  type is answered 200 and ignored, except the staff alerts' ([emails.md](emails.md) → Staff alerts):
  `checkout.session.expired`, `checkout.session.async_payment_failed` and `payment_intent.payment_failed` (or `v1.`
  thin; a PaymentIntent's session is looked up) → `payment_failed` for this server's open invoice;
  `charge.dispute.created` / `v1.charge.dispute.created` (the dispute retrieved) → `dispute`. A refused or failed
  delivery (400 / 500) also sends `stripe_webhook`, at most once an hour, except a POST with no `Stripe-Signature`
  header at all (Stripe always signs, so that is a probe or a scanner: still 400 and logged, never an alert). **Production uses a Workbench event
  destination with payload "thin"** (`v1.checkout.session.completed`,
  `v1.checkout.session.async_payment_succeeded`, `v1.charge.refunded`, and for the alerts the four types above:
  SETUP.md). Answers: a signature failure is 400 and `error.caught` `BadSignature`
  (warning, `detail` = `no_header` / `bad_header` / `too_old` / `wrong_secret` / `body_changed` / `no_match`, never
  the secret or the payload); a signed but unreadable payload is 400 and `MalformedPayload` (`detail` says what was
  wrong); anything else (Stripe unreachable while retrieving, a bug) is 500 and `error.caught` at error level with
  the exception's own type, so Stripe retries. Completing a session is idempotent: the webhook (and its retries) and
  `?paid=1` may all complete one session, and only the call that pays the invoice under its row lock sends the email;
  **Card and receipts** (`billing_portal`, shown once an invoice was paid by card) opens Stripe's Customer Portal for
  that invoice's customer (the button was missing until the customer journey's `stripe.portal` step found it). `billing.delete_test_customer` deletes a Stripe customer only with a test key
  (`sk_test_` / `rk_test_`) and a `cus_` id (the customer journey's cleanup on dev). Without `STRIPE_SECRET_KEY` + `STRIPE_WEBHOOK_SECRET`: "Payments aren't set up
  yet" and the upgrade requests as before. With them, every upgrade (Billing's Pay now / Upgrade to Studio, the Website tab's Upgrade
  to publish, Remove the limit) is a `pay_invoice` → Checkout, no request email; chat cards get JSON `{open}` and
  go to Stripe. Every Checkout Session (`billing._create_session`, `mode='payment'`, one line item from `price_data`)
  asks for Stripe **Managed Payments** with `managed_payments={'enabled': True}` (Stripe is the merchant of record and
  handles sales tax; the request needs API version `2025-03-31.basil` or later, and stripe-python 17.1.0 sends its own
  pinned `2026-11-18.endive`); line items carry `STRIPE_TAX_CODE` (default `txcd_10103001`, SaaS business use), which
  Managed Payments needs on every item. A completed Stripe payment stores what was charged (`tax_usd`, `total_paid_usd`, `paid_method`,
  `stripe_payment_intent`, `stripe_charge`) and emails the owner (and `billed_to`) **Payment received** with every
  reference and the receipt PDF (once, also on a retried webhook). Sessions carry `metadata.server` (this host): a
  payment matches its invoice by number + server + event (before `InvoiceCounter` a number came back once its invoice
  was deleted, as the customer journey's cleanup did on dev, and those older paid sessions still exist), and Pay now / Billing's `?paid=1` ask Stripe first
  (`billing.reconcile`), so an invoice is never charged twice. Dev and production
  use separate keys (dev the sandbox, production live, each with its own destination). Every payment lands in `billing.mark_paid` (a `PaymentRecord`, the plan
  applied, the invoice paid; idempotent): Stripe, approved upgrade requests and the Platform's **Record a payment**
  (`record_payment`, always asks). **Refunds** (`refund_invoice`, `platform:refund_invoice`, POST `invoice`
  (default: the event's latest paid invoice with money left), optional `amount` (USD; default everything left),
  `note`, `back_to_free`; platform admins; always asks; Ask Attnd and MCP, so Duet refunds without the Stripe
  connector; the Platform event page's **Invoices and refunds** panel): `billing.refund` locks the invoice, refuses
  one that isn't Paid, nothing left, more than is left, $0, or `back_to_free` with a partial refund. A **card
  payment** (`method` stripe) gets a Stripe Refund on its `stripe_payment_intent` (reason `requested_by_customer`,
  metadata invoice / event / server / note) with an idempotency key
  `attnd-refund-<host>-<number>-<pk>-<cents refunded before>-<cents | full>`: a retried request (timeout, double
  click) is the same refund, the next partial refund a new one. **"Everything" is what Stripe charged**
  (`Invoice.charged_usd` = `total_paid_usd`: the price plus the sales tax Managed Payments added, e.g. $0.53 for a
  $0.50 price), because Stripe refunds the tax with the payment; a full refund sends no amount (Stripe refunds what's
  left on the charge, in its own currency), a partial one sends cents and needs a USD charge (another currency,
  from Adaptive Pricing, is refused: refund in full or from the dashboard). Stripe's refusal (e.g. a key without
  **Refunds: Write**) is shown and logged `error.caught` (warning, `where=refund_invoice`). A **payment recorded by
  hand** is only recorded (pay it back yourself). The invoice stays **Paid** (so its event still can't be deleted)
  and records `refunded_usd`, `refund_status` (`partial` / `full`: "Partly refunded" / "Refunded"),
  `refunded_at`, `refunded_by`, `stripe_refund` (the latest `re_…`) and `refunds` (each one: amount, at, by, Stripe
  id, note, via). `back_to_free` (default false; full refunds only) sets the event unpaid on Standard = Free; the
  `PaymentRecord` is kept. A History entry on the invoice (and the event when it went back to Free), logged
  `server.billing.refunded`. They show on the Platform event page, the organizer's Billing (the badge, "$x back",
  "refunded $y" beside the paid total), the PDF (a Refunded / Partly refunded line and the refund id) and the CSV
  (`refund_status`, `refunded_usd`, `refunded_at`, `stripe_refund_id`). **Refunds made in Stripe** (its dashboard,
  or Stripe's own support, which may refund Managed Payments within 60 days) arrive through the webhook:
  `charge.refunded` (snapshot) or `v1.charge.refunded` (thin) → `billing.sync_charge_refunds` retrieves the charge
  with its refunds (Charges: Read) and adds the ones not recorded yet (by refund id, so a refund made here isn't
  counted twice; `via` `stripe_dashboard`, no person). The destination must list **`v1.charge.refunded`** for this.
  **Billing outlives its event**: an event with a paid or open
  invoice or a `PaymentRecord` can't be deleted. `Invoice.event` and `PaymentRecord.event` use
  `platform_admin.models.protect_billing` as `on_delete` (a `ProtectedError` for kept rows, whatever deletes: the
  console, Ask Attnd, the admin, a queryset delete in a command); `billing.delete_refusal(event)` is the message the
  console's delete, the Details page's Delete panel, `event_lifecycle` (Delete disabled: "Kept for its invoices: hide it
  instead") and Ask Attnd's `delete_event` confirmation (through `events.hooks.delete_refusal`) show, offering **Hide**
  (docs/web/event-content.md → `hidden_at`; logged `server.event.delete_refused`). Open invoices refuse too (one can still be paid by its link or Checkout; staff void it first);
  void invoices are deleted with their event (their numbers never come back). `expire_trial_events` and See it work's
  sandbox purge skip events with kept billing. Only dev's test cleanups (the customer journey) delete their own
  invoices and payments, inside `deleting_test_billing()`, which raises on production (`SITE_URL` attnd.app).
  Tests: `platform_admin/tests_billing.py` (`KeptBillingTests`, `HideEventTests`).
- **Platform admin** (`/console/platform/`, `platform:home`; the page needs `platform_admin.view_platformsettings`
  (staff), its own tabs `change_platformsettings` (platform admins; others are sent to their first sub-tab)): tabs **Health** (health: AI spend
  vs the alert, events live now, sign-ups this week, failed AI jobs and push failures in 24 h, Google API counters),
  **Pricing** (`save_platform_pricing`), **Customers** (every account: events, plans, paid total, AI month / all vs
  limit, last active, features used: AI imports, Ask Attnd runs, Studio sites built / published, notifications sent,
  themes, screens edited, claims, phones joined; search, sort, CSV `platform:customers_csv`; a customer page
  `platform:customer`), **Upgrade requests** (Approve = plan + paid + a `PaymentRecord` at the request's price, Decline),
  **Event overrides** (`platform:event`: plan Free / Standard / Studio, free phone limit (a number or none), allow site
  publishing, Studio daily AI cap, nearby listing, website watching, the owner's AI credit (`AiLimitOverride`), notes;
  the plan can't go below what a paid invoice with money left to refund covers (`billing.paid_plan`: the save is
  refused and names the invoice; a full refund with Back to Free lowers it);
  `EventOverride`, read by `events.free_limit` (through `events.hooks.event_override`, provided in
  `platform_admin/apps.py`), `studio.ai.daily_cap` and `studio.access.can_go_live` the same way), **AI spend** (the
  credit components; `/console/ai-spend/` still works). The billing pages are components
  (`platform_admin/components.py`, audience `superuser`, permission `change_platformsettings`), so the chat and MCP
  cards draw them with working forms and buttons: `platform_pricing` (Pricing), `upgrade_request_row` (one request,
  Approve / Decline), `platform_new_event` (New event), `platform_event_overrides` and `platform_event_billing` (the
  event page: prices, payments, invoices, Refund, Send an invoice; `platform_event` = both, chat only),
  `customer_row` (chat only; the tab stays a sortable table with the CSV) and `customer_detail` (the customer page);
  tests `platform_admin/tests_components.py`. `platform_admin/components.py` holds only these billing components; every
  other staff component (Platform health, jobs, connected apps, error groups, staff alerts, visitors, the Emails log) is in
  `console/components/catalog_staff.py`,
  which the component registry imports with the other catalogs (console may import the Platform admin; the Platform
  admin's billing file still imports only `console.components`). Every change always asks (page `data-confirm`, Ask Attnd
  `save_platform_pricing`, `approve_upgrade_request`, `decline_upgrade_request`, `save_event_overrides`, `ask='always'`,
  namespace audience `superuser`) and is a History `LogEntry`. Tests: `platform_admin/tests.py`.

## Visitor journeys and the geo-block monitor (`platform_admin/journeys.py`, `journey_stats.py`, `geo_block.py`)

How far attnd.app visitors get and where they drop off, for the owner and for Claude to improve the home page and
onboarding. **Recording** (`journeys.py`, models `Journey` + `JourneyStep`): one
`Journey` per `attnd_v` cookie (the Visitors cookie, [emails.md](emails.md) → Visitors), first-party and
server-side; `VisitMiddleware` calls `journeys.track` after a request it counted (same exclusions: bots, staff, our
CI, `X-Attnd-Agent`), and nothing at all for DNT / `Sec-GPC` browsers. The landing page keeps the referring host,
`utm_source` / `utm_medium` / `utm_campaign` (cleaned, 60 chars), the device family and a rough place (city, region,
country from DB-IP, `attnd/geoip.py`; [security.md](security.md) → Rough location). Steps (`STEPS`, each in one of
the funnel `STAGES` visit → explore → start → account → verified → event → published → paid): page views by URL name
(`PAGE_STEPS`: home, see it work, prototype, pitch, claim, sign-up, sign-in, confirm email, console pages; a second
public page is "explore"), the composer (`request.journey_marks` in `home.views.start`), the beacon
(`home/static/home/journey.js` → `POST /home/j/`, `home.views.journey_beacon`: a whitelisted section id scrolled into
view or a `data-metric` button; attaches only to an existing journey; the pitch page's `cost` section counts as
Prices), and account moments without a request through `journeys.user_step` (signals wired in `apps.py`: event made,
published, AI import started / finished, email confirmed, walkthrough done, Studio site published, the first phone;
`billing.checkout_url` → checkout, `billing._pay` → paid, `plans.request_upgrade` → asked to upgrade). Sign-up ties
the journey to the account the first time a signed-in request carries its cookie (`signup_complete` within 15 minutes
of `date_joined`, else `sign_in`); console pages count only for customer accounts younger than 30 days, never the
Platform / diagnostics / agent pages. A reload within 5 s is one step; at most 500 steps. No IP, no query strings
(but the UTM tags), no form contents. `Journey.purge` (daily, `alerts.scheduled`) drops steps and journeys after
`VISIT_DAYS` (90). Indexes: `journey_started`, `journey_recent`, `journey_step_order` (journey, at), `journey_step_at`.

**Bot score** (`platform_admin/bot_score.py`): self-declared bots never get a journey; the rest
get `bot_score` 0–100, `bot_reasons` (`[{signal, points, why}]`, largest first) and `likely_bot` = score ≥
`THRESHOLD` (50). Points (`WEIGHTS`): Google / Bing crawler claim (user agents without "bot" in the name, e.g.
GoogleOther, Google-InspectionTool) verified by reverse + forward DNS 80, failed 90, unchecked 60; headless hints
(`Sec-CH-UA` or the user agent: HeadlessChrome, Puppeteer, Playwright, Selenium, Lighthouse…) 60; scanner paths
(`PROBE`: /wp-admin, /xmlrpc.php, .env, .git, `*.php`…) 50; a data-center network owner 40 (DB-IP ASN Lite →
`Journey.asn` + `network`; `HOSTING_ASNS`, else words in the owner's name; never iCloud Private Relay's Akamai /
Cloudflare / Fastly or Apple); 5+ pages under 2 s each 35, 10+ under 1 s 50; the page script (journey.js) never
reporting back over pages that load it 30 (40 over 3+; a JS browser reports the top section within a moment, a quick
bounce or JS off doesn't, so it never decides alone); a navigation without `Sec-Fetch-Mode` from Chrome 80+ /
Firefox 90+ / Safari 16.4+ 30; a later page without the cookie the first one set 20; Chrome or Firefox below 100 20;
HEAD requests 15; a beacon −20; a confirmed email −40. **Cost**: `journeys.add` rescores from the journey's own
fields (`pages`, `beacons`, `asn` / `network`, the flags and counts in `signals`) inside the UPDATE it already makes;
a page folds its headers into `signals` (`bot_score.observe`); a request that isn't a page is only looked at when it
is a HEAD or a scanner path (a regex on the path in `VisitMiddleware`), then `journeys.note_suspect` reads the
visitor's journey (cookie, else the day's hash) and counts it (at most 50 each). A crawler claim is checked once per
journey in a thread after the response (`check_crawler_later`, 2 s timeout, results cached per process for 6 h by a
hash of the address). The IP is never stored. Migration 0015 backfilled pages, beacons and the score from the steps
(the network and headers weren't kept before); `manage.py rescore_journeys` recomputes all after a weights change.

**Reading** (`journey_stats.py`): a cohort is the journeys started in a window (7 / 30 / 90 days or a date range in
the owner's time zone, at most 90), filtered by source (`direct` = none), device and country. `funnel` (reached-or-
later per stage, of all, from the stage before, lost, stopped here), `dropoffs` (journeys quiet for 30 minutes and
not paid: last page, last step, per stage), `sessions` (latest first, `stage` = stopped there), `timeline` (visits
split at a 30-minute pause, time on each step, key moments, the account, the bot score with its reasons and the
network owner) and `insights` (sentences: biggest loss, exit pages, source / device conversion, home sections
reached, imports, time to sign up, stuck accounts, how many likely bots were left out). **Who**: `who` = `humans`
(the default: `likely_bot` false), `bots` or `all`; every result says which (`who`, and `split` with both counts on
the funnel and insights); session rows carry `bot_score`, `likely_bot`, `bot_reasons`, `network`, `asn`.
**Platform → Journeys** (`platform:journeys`, `platform:journey`; `views_journeys.py`, `ADMIN`) draws the components
in `journey_components.py` (`journey_funnel` with a "N likely bots left out" link, `journey_dropoffs`,
`journey_sessions` with each row's bot score → detail `journey_timeline` with a Bot score panel listing the reasons;
a Who filter on the page; a chat or MCP card shows likely humans of the last 30 days and a session's link opens its
timeline in the card). Reads (`reads.py`, area platform): `journey_insights` (start here), `journey_funnel`,
`journey_dropoffs`, `journey_sessions`, `journey_session`, `journey_flows`, all taking `who`, `days`, `start`,
`end`, `source`, `device`, `country`.

**Flow** (`platform_admin/journey_flow.py`, drawn by `components/_journey_flow.html` inside `journey_timeline`, so the
page, the chat and the MCP card show the same chart): one box per page in order (a page is a step in `PAGE_NAMES`
with no detail; beacons carry one), a page repeated right after itself collapsed into one box with ×N; sections,
taps and key moments join the page they happened on ("N things here", a `<details>`), and the first time a
milestone stage (account, event, published, paid) is reached marks that box; a key moment with no page before it in
its visit (Stripe's webhook, an import finishing) is a box of its own. A box shows the step, the path, the time and
the time spent (to the next box); the arrow between boxes the gap since the box's last step. A 30-minute pause is a
full-width "Visit N · back after …" row. The last box says **Left here** (quiet 30 minutes), **Converted** (paid) or
Still here. At most 36 + 12 boxes: the first 36, "+N more", the last 12. HTML / CSS boxes and arrows (console.css →
Journey flow; no script), rows that wrap on wide containers, top to bottom under 34rem (the chat, a phone); an
ordered list with hidden "then, … later" words for screen readers. Claude: `journey_session` returns `flow` compact
(`nodes` `{step, path, seconds, count, stage, visit}` plus `marks` / `moments` when any, `end` left / converted /
active, `left_at`, `hidden`); `journey_flows` gives the most common paths through the first `pages` (6) pages, repeats
collapsed (`page` steps keyed by path, named steps by name), top `top` (10) with count, share, how many paid, stages
reached and the top last pages they left from, over the latest 3,000 journeys of the window and the `who` filter.
**Visitor flow** (`journey_flow_all`, between the funnel and drop-offs; `journey_flow.aggregate` + `chart`): every
journey's first 6 pages (`common`'s keys and collapsing, shared `_walk`, 2 queries, the same 3,000 cap) as Sankey-like
columns: the top 5 pages per step, the rest "Other"; links sized by who went on; per node its count, **left here** (no
page after it) and % of those who reached it, "on" past the last step, ★ milestones as on one session. Inline SVG at its
natural size in a labelled sideways-scrolling area, a hidden table for screen readers; under 48rem a list. A node, link
or drop-off opens the sessions behind it: `?flow=` (`2:pricing`, `2:home>pricing`, `2:pricing|`; `*` = Other;
`journey_flow.members`), also on `journey_sessions`. Read `journey_flow_all` (`steps`, `top`): compact steps and links.

**Platform → Geo block** (`platform:geo_block`, component `geo_block_report`, read `geo_block`): the non-US
monitor's counts per day, country and route with first and last seen, the mode and the DB-IP file in use
([security.md](security.md) → Geo-block monitor). Tests: `platform_admin/tests_journeys.py` (the flow: `FlowTests`),
`platform_admin/tests_bot_score.py`, `platform_admin/tests_geo_block.py`, `attnd/tests_geoip.py`.

## App usage: app versions and the deprecation check (`console:admin_usage`, `events/versions.py`)

Platform → **App usage** (`events.view_all_usage`, site admins; Ask Attnd read `app_usage_page`, which takes the
query parameters below) shows, besides installs, joins, activity and the support lookup:

- **What each device sent** (`events/client_info.py`, no app release needed): iOS (app and App Clip) sends
  `app_version` and `app_clip` in the join/ and devices/ bodies and URLSession's default User-Agent on every request,
  `Attnd/<CFBundleVersion> CFNetwork/… Darwin/…` (the clip: `AttndAppClip/<build> …`), so the **build** and App vs
  App Clip come from there; Android sends `app_version` (versionName, `2.0.<run>` from CI) in the bodies and a
  `Dalvik/2.1.0 (Linux; U; Android …)` User-Agent with no build (versionCode isn't sent anywhere: the Build column
  stays empty for Android). Both send **`X-Attnd-Sections`** (the layout catalogue) and `X-Device-Id` on bundle/.
  Neither sends `X-Attnd-App-Version` / `X-Attnd-Platform` yet (the server reads them first when they come; ROADMAP).
  `Device.build`, `Device.sections` and `Device.app_clip` are written on join/ and devices/ (with the rest of the row)
  and by bundle/ polls inside the existing `_touch_device` UPDATE: a changed build, catalogue or App Clip state joins
  its `WHERE` like a stale `last_seen` does, so an app update is recorded on its first poll and an unchanged device
  is never written more than every 10 minutes. The body's `app_clip` wins over the User-Agent's.
- **App versions in use**: active devices (seen in the last 7 / 30 / 90 / 365 days, `?versions_days=`, default 30;
  CI devices never count) per platform, App / App Clip, app version, build, API version and catalogue version, with
  their share; newest version first within each platform (`versions_table`).
- **Version share, last 90 days**: each version's share of the day's active devices (`share_chart`: the six versions
  with the most device-days, the rest as "Older and other"; the `line_chart` helper with `share=True`, one 0–100%
  scale). It reads **`DeviceVersionDay`** (day × platform × App / App Clip × app version → devices seen that UTC day):
  the scheduler's `versions` step (`versions.daily`, every run) upserts today's and yesterday's counts from
  `Device.last_seen` with `GREATEST` (idempotent; yesterday's row never shrinks when its devices are seen again
  today, and devices seen in the last minutes before midnight still land in it), and keeps `VERSION_DAYS_KEPT` (400)
  days of it and of `ApiRequestDay`.
- **Deprecation check** (`deprecation_check`; also the read-only MCP tool `deprecation_check`, [`mcp.md`](mcp.md)):
  inputs platform, minimum app version, optionally an `/api/v2/` route (picked from the routes counted so far) and a
  window (default 30 days, up to 400): `?platform=ios&min_version=2.0.205&route=/api/v2/events/{id}/bundle/&days=30`.
  It answers active devices in the window below that version (count and share, by version, App vs App Clip; devices
  that sent no version are counted apart, never as below), the events they are joined to now (top 10), and for the
  route the requests from versions below it (by version and day, from `ApiRequestDay`,
  [`performance.md`](performance.md) → API request counts), the requests at or above it and those that named no app
  version, plus a one-line verdict. Versions compare by number (`version_key`: 2.0.189 < 2.0.205 < 2.1.0, `2.1` =
  `2.1.0`, a suffix such as `-debug` ignored, a string without a leading number is unknown). How to use it:
  [`coordination.md`](../system/coordination.md) → Deprecating old app behaviour. Tests: `events/tests_versions.py`.
