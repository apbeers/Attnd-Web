---
kind: reference
summary: Free/Standard/Studio plans, Stripe billing and invoices, the Platform area and its sub-tabs.
read-when: changing plans, prices, billing, invoices, Stripe or Platform admin pages
owns:
  - "platform_admin/**"
  - "console/views_billing.py"
  - "console/components/catalog_billing.py"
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
  there (`price_label`). No checkout yet (Stripe, ROADMAP): **Remove the limit** (a Standard request) and **Upgrade to
  publish** (a Studio request) make an `UpgradeRequest` (one pending per event and kind) and email `ADMINS`.
- **One Platform entry** (`platform_admin/areas.py`): the console's top bar shows organizers and
  staff the same links except one **Platform** button (only with a platform permission; it opens the person's first
  sub-tab). Every admin tool is a Platform sub-tab gated by its own permission (`{% platform_nav "<key>" %}` at the
  top of each area page; their URLs are unchanged, so old links work): Health, Customers, Upgrade requests, Pricing,
  Overrides (platform admins), AI spend, Diagnostics, Prospects, Claims, Studio reports (staff), App usage (platform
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
  Markdown. **Adding an integration = add it to docs/system/architecture.toml**: the `architecture-toml-drift` architecture rule reports a
  Django app, an https host our code names, a settings env var or a push type is missing there. **App options**
  (`platform:app_options`): every server-driven option (display config and preset defaults, the layout catalogue
  per screen with since / needs / parts, conditions, theme roles and defaults, Live Activity settings). **Brand**
  (`platform:brand`, staff; public copy `/brand/`, `home:brand`): wordmark and app icon SVG, the PNG icons, colours,
  type, voice, do / don't, a zip of everything. The brand data, files and page response are the design system's
  (`design/brand.py`, `design/_brand_body.html`); `home.views.brand_public` draws the public copy.
- **Connected apps** (`platform:connected_apps`, `platform_admin/views_mcp.py`, `mcp_server.use_mcp`): the MCP
  grants ([`mcp-design.md`](mcp-design.md)). The page reads and revokes them through `platform_admin/hooks.py`
  (`mcp_grants`, `revoke_mcp_grant`), which `mcp_server/apps.py` provides: the Platform admin never imports the MCP
  server above it.
- **Billing** (`platform_admin/billing.py`, `Invoice`, `console/views_billing.py`, component `event_billing`,
  sidenav **Billing**, owner + event admins): plan, total paid, invoices (sequential `ATT-2026-0001`, date, amount,
  Paid / Due, a hand-written PDF), **Send a receipt** (always asks; the PDF attached), CSV export. **Pay now** = Stripe
  Checkout for an open invoice; the webhook (`console:stripe_webhook`, public, Stripe's signature) marks it paid;
  Customer Portal for card customers. Without `STRIPE_SECRET_KEY` + `STRIPE_WEBHOOK_SECRET`: "Payments aren't set up
  yet" and the upgrade requests as before. With them, every upgrade (Billing's Pay now / Upgrade to Studio, the Website tab's Upgrade
  to publish, Remove the limit) is a `pay_invoice` → Checkout, no request email; chat cards get JSON `{open}` and
  go to Stripe. Line items carry `STRIPE_TAX_CODE` (default `txcd_10103001`, SaaS business use): Stripe **Managed
 Payments** is on (Stripe handles sales tax) and refuses items without one. A completed Stripe payment stores what was charged (`tax_usd`, `total_paid_usd`, `paid_method`,
  `stripe_payment_intent`, `stripe_charge`) and emails the owner (and `billed_to`) **Payment received** with every
  reference and the receipt PDF (once, also on a retried webhook). Sessions carry `metadata.server` (this host): a
  payment matches its invoice by number + server, and Pay now / Billing's `?paid=1` ask Stripe first
  (`billing.reconcile`), so an invoice is never charged twice. Dev and production
  both use the **sandbox** keys for now (two webhook destinations, `checkout.session.completed` only). Every payment lands in `billing.mark_paid` (a `PaymentRecord`, the plan
  applied, the invoice paid; idempotent): Stripe, approved upgrade requests and the Platform's **Record a payment**
  (`record_payment`, always asks). Tests: `platform_admin/tests_billing.py`.
- **Platform admin** (`/console/platform/`, `platform:home`; the page needs `platform_admin.view_platformsettings`
  (staff), its own tabs `change_platformsettings` (platform admins; others are sent to their first sub-tab)): tabs **Health** (health: AI spend
  vs the alert, events live now, sign-ups this week, failed AI jobs and push failures in 24 h, Google API counters),
  **Pricing** (`save_platform_pricing`), **Customers** (every account: events, plans, paid total, AI month / all vs
  limit, last active, features used: AI imports, Ask Attnd runs, Studio sites built / published, notifications sent,
  themes, screens edited, claims, phones joined; search, sort, CSV `platform:customers_csv`; a customer page
  `platform:customer`), **Upgrade requests** (Approve = plan + paid + a `PaymentRecord` at the request's price, Decline),
  **Event overrides** (`platform:event`: plan Free / Standard / Studio, free phone limit (a number or none), allow site
  publishing, Studio daily AI cap, nearby listing, website watching, the owner's AI credit (`AiLimitOverride`), notes;
  `EventOverride`, read by `events.free_limit` (through `events.hooks.event_override`, provided in
  `platform_admin/apps.py`), `studio.ai.daily_cap` and `studio.access.can_go_live` the same way), **AI spend** (the
  credit components; `/console/ai-spend/` still works). Pricing and Event overrides are drawn by the generic form
  component (`form_json` + `_form.html`, `confirm_action`), the buttons by the action button component
  ([`console.md`](console.md)). Every change always asks (page `data-confirm`, Ask Attnd
  `save_platform_pricing`, `approve_upgrade_request`, `decline_upgrade_request`, `save_event_overrides`, confirm=True,
  namespace audience `superuser`) and is a History `LogEntry`. Tests: `platform_admin/tests.py`.
