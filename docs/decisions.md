---
kind: decision
summary: Dated owner decisions behind how things work, one line each, newest last, linked to the doc that describes the result.
read-when: you wonder why something is the way it is, or record a new decision
owns:
---

# Decisions

One line per decision: date · the doc it changed · what was decided (and why, when given). The docs say how things
work now; this log says when and why it became so. Add a line whenever an owner decision changes a doc. Older
decisions are also in git history and in `API_CHANGES.md` (API entries). App-only decisions are in
`../Attnd-iOS/docs/decisions.md` and `../Attnd-Android/docs/decisions.md`.

- 2026-11-15 · [Planner (shared)](shared/planner.md) · Plan similarity is a TF-IDF cosine on both apps, not NLEmbedding or ML Kit embeddings (an alpha), so both make the same plan.
- 2026-11-15 · [Glance (shared)](shared/glance.md) · Glance, hearts, the planner and the Lock Screen follow are one spec both apps implement with the same unit-test cases.
- 2026-11-15 · [Assistant (shared)](shared/assistant.md) · The planner grows into an on-device event assistant both apps build from one spec.
- 2026-11-19 · [Attnd Studio](web/studio.md) · Studio is limited to admins while ticketing is parked (opened to every organizer on Nov 21).
- 2026-11-19 · [Web stack](web/stack.md) · Ticketing (API-017) is parked on the git branch `parked/tickets` (tag `tickets-parked-2026-11-19`) and its bundle keys are always null, because organizers use Eventbrite for now.
- 2026-11-19 · [Auth and links](system/auth-and-links.md) · The v1 events API is retired (API-020): every `/api/v1/events/…` path answers 410 `update_required`, and only `/api/v1/attest/` stays because both current apps attest there.
- 2026-11-19 · [Deployment](system/release-and-ci.md) · The App Review sample events (FWFM2026, ATIS2026, DACN2026) stay on production with their times rolled forward on every deploy, because App Review uses them.
- 2026-11-20 · [Auth and links](system/auth-and-links.md) · Join and shared-plan links use `https://attnd.app`, except on the dev server, which makes `https://dev.attnd.app` links so a dev event opened in a browser reaches the dev server instead of production's 404.
- 2026-11-21 · [Organizer console](web/console.md) · Your events are in sections (Happening now, Upcoming, Past, and Showcase & demo for staff) everywhere, and every section starts open with nothing remembering a fold.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Chat cards have no "Open page ↗" link: tapping a card opens its detail in the chat or the canvas.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Colour changes apply at once on the page without a reload (`window.attndRefreshTheme()`).
- 2026-11-21 · [Accounts and security](web/security.md) · Changing sign-in details, transferring or deleting an event and removing a team member need a full sign-in from the last 20 minutes; sending an urgent notification doesn't, because its confirm is enough.
- 2026-11-21 · [Attnd Studio](web/studio.md) · Studio's own chat, editor page and JavaScript are removed and its engine runs behind Ask Attnd actions such as `design_website`, so there is one chat.
- 2026-11-21 · [Live follow (shared)](shared/live-follow.md) · No Heart / Add button on the Lock Screen: the space shows more about Next.
- 2026-11-21 · [Assistant (shared)](shared/assistant.md) · "Ask About This" is removed from both apps; the `ask_about` section still validates and draws nothing.
- 2026-11-21 · [Screens (shared)](shared/screens.md) · Home is always on, first and the default tab; the built-in Home has no `now_next` (organizers can add it) and always ends with the website.
- 2026-11-21 · [Organizer console](web/console.md) · Every form component offers Add with AI / Edit with AI, which opens Ask Attnd aimed at that form.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · No rounded boxes with a coloured left border anywhere: status is a small mark in a tinted circle, and a guard test checks the stylesheets.
- 2026-11-21 · [Organizer console](web/console.md) · Organizers edit the apps' screens (API-024) per screen with section switches, order, limits and a phone-shaped preview.
- 2026-11-21 · [Home page and onboarding](web/home-and-onboarding.md) · The home page becomes "Try it on your event" onboarding (API-025) with a tight hero so the gallery starts within a 1440×900 screen, the instant App Clip in three steps and an accurate Android line (no Instant App promise).
- 2026-11-21 · [Organizer console](web/console.md) · Organizers edit an event's colour theme (API-023) with six hex colours, contrast notes, a live preview and Generate with AI.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · The canvas tab bar scrolls sideways only, with an edge fade and a chevron on each side that has more tabs.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · No 👍 / 👎 under answers, because they were clutter.
- 2026-11-21 · [Attnd Studio](web/studio.md) · Every signed-in organizer can build, edit and preview their event's website; publishing it needs the Studio plan.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Turning "Chat as default" off leaves the full-screen chat for the page it was about.
- 2026-11-21 · [Organizer console](web/console.md) · Every create, update and delete is recorded as a Django admin `LogEntry` attributed to the signed-in person, the Django way.
- 2026-11-21 · [Organizer console](web/console.md) · The console theme is Layla-like: a soft lavender tint on a light base, large rounded cards, pills and underline tabs, with brand purple `#431f86` as the accent.
- 2026-11-21 · [Plans and billing](web/platform-and-billing.md) · Events have three plans, Free (unpaid demo with the phone limit), Standard ($299, no limit, nearby listing) and Studio ($499, adds publishing the website), with prices kept in `PlatformSettings`.
- 2026-11-21 · [Accounts and security](web/security.md) · Sign-ups are open: anyone can create an account and demo events (`SIGNUPS_OPEN` on), unpaid events take 20 different phones (API-025), and going live stays invite-only.
- 2026-11-21 · [Organizer console](web/console.md) · Home is the first and default tab for apps that send `X-Attnd-Sections`, and automatic tabs leave out tabs with nothing to show.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · "Talk to a person" is the `/contact` command or a chip the agent offers when it can't help, never a standing button.
- 2026-11-21 · [Google APIs and images](web/google-and-images.md) · Every server-side Google call goes through `attnd/google.py` and is cached as the Maps Platform terms allow.
- 2026-11-21 · [AI credit](web/ai-credit.md) · Every AI call goes into one ledger and counts toward a monthly credit per person.
- 2026-11-21 · [Screens (shared)](shared/screens.md) · No Demo badge in the apps: the free limit of unpaid events is the server's (API-025).
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Every canvas tab uses the full width (no max-width on a pane, grid or section) and tabs with several sections put them in columns on wide canvases (`agent/tests_canvas_width.py`).
- 2026-11-21 · [Accounts and security](web/security.md) · Nothing off production is indexed by search engines (robots `Disallow: /`, `X-Robots-Tag: noindex`).
- 2026-11-21 · [Accounts and security](web/security.md) · Every sign-in is recorded so people can see where they're signed in and sign out other devices.
- 2026-11-21 · [Organizer console](web/console.md) · Every change can be undone on its own (`console/undo.py`), never as a whole-event rollback.
- 2026-11-21 · [Attnd Studio](web/studio.md) · Studio runs on Anthropic (`claude-sonnet-5-5`) on dev and production.
- 2026-11-21 · [Organizer console](web/console.md) · The apps show at most 5 tabs with Home included, because iOS shows five, and the tabs editor enforces it.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · A step that starts a background job is drawn as a live task card in the chat, with its steps and a Retry on failure.
- 2026-11-21 · [Environment variables](web/env-vars.md) · Ask Attnd runs on Anthropic with `claude-haiku-5-5` (`AGENT_ANTHROPIC_MODEL`) on dev and production.
- 2026-11-21 · [Organizer console](web/console.md) · Console edits are a draft that the organizer's preview phones see live; attendees get the published copy until Publish changes.
- 2026-11-21 · [Auth and links](system/auth-and-links.md) · On phones the QR card shows an Open in Attnd button, because people can't scan their own screen.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · The full-screen chat has no task tray, because the work is shown in the chat as live task cards and lines; the tray stays on ordinary console pages.
- 2026-11-21 · [Google APIs and images](web/google-and-images.md) · Every image the platform draws or ships goes through one pipeline (`images.variant`, `{% img %}`) at exact pixel sizes.
- 2026-11-21 · [Accounts and security](web/security.md) · Organizer sign-ins last at most 14 days (7 idle) and staff and superusers sign in once a day.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Every Claude call of a run uses the same parameters (one `AGENT_EFFORT`, no `thinking`, no sampling settings, no prefill, `strict` only on Ask Attnd's small tools), because switching effort between calls missed the prompt cache each time.
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Every console area is a tab of the full-screen chat's canvas ("Everything in full screen").
- 2026-11-22 · [Plans and billing](web/platform-and-billing.md) · The top bar has one Platform button and every admin tool is a Platform sub-tab gated by its own permission (Architecture, App options, Brand, Emails, Site styles, Components, Preview onboarding).
- 2026-11-22 · [Attnd Studio](web/studio.md) · A pre-publish check (links, images, contrast, SEO, safeguards) runs before Publish and its errors block publishing.
- 2026-11-22 · [Organizer console](web/console.md) · The event Overview is ordered by importance, with the status line and the free limit at the very top.
- 2026-11-22 · [Attnd Studio](web/studio.md) · Studio has five documented site styles and a from-scratch design always names one.
- 2026-11-22 · [Web stack](web/stack.md) · The web runs Gunicorn with its own ASGI worker (no extra dependency) so the preview phones' and Ask Attnd's long-polls wait on the event loop without holding a thread or a database connection.
- 2026-11-22 · [Organizer console](web/console.md) · Every component's root is a container so one template serves the chat, a phone and a wide canvas, and phone tap targets are at least 44 × 44 px.
- 2026-11-22 · [Page ↔ chat parity](web/parity.md) · Every console write must be reachable from a chat component (or be listed as tool-only), checked by a generated table and `console/tests_parity.py`.
- 2026-11-22 · [My schedule (shared)](shared/my-schedule.md) · My schedule is the only stored list in both apps and the planner proposes edits to it (iOS first, then Android).
- 2026-11-22 · [Plans and billing](web/platform-and-billing.md) · Billing is per event (sequential invoices, PDFs, receipts, CSV export) with Stripe Checkout wired but off until its keys exist.
- 2026-11-22 · [Foldables (shared)](shared/foldables.md) · Two detail columns only with at least three sections beside the header; the tabletop top half is a glance that never scrolls; the Undo toast stays in the pane that was tapped.
- 2026-11-22 · [Assistant eval](assistant_eval/README.md) · Both apps' assistants are measured on one catalogue of 247 platform-neutral questions over the DEMO bundle.
- 2026-11-22 · [Accounts and security](web/security.md) · Permissions are deny by default and every check is `user.has_perm(...)`, with platform roles as Django Groups and event roles as object permissions.
- 2026-11-22 · [Assistant (shared)](shared/assistant.md) · Safety questions are answered by the rule-based router (911 + First Aid), never the model; event-fact questions go to the model when it is there.
- 2026-11-22 · [Organizer console](web/console.md) · No `window.confirm` / `alert` / `prompt` anywhere: one in-app confirm dialog and floating toasts.
- 2026-11-22 · [Content pipeline](web/content-pipeline.md) · Reading an event's website has one budget per source URL (40 pages, 120 s, no page twice) and reaches detail pages through sitemaps and detail links, every request through the SSRF-guarded fetcher.
- 2026-11-22 · [Web stack](web/stack.md) · The Stripe SDK is the one new dependency, for billing.
- 2026-11-22 · [Live follow (shared)](shared/live-follow.md) · The Lock Screen follow starts on join with Follow on Lock Screen on by default, and shows no direction, distance or walk from the attendee's position, because those froze between app visits.
- 2026-11-22 · [Ask Attnd](web/ask-attnd.md) · Phones use the full-screen chat page, with no phone-only chat code paths, and "Chat as default" is one preference for every screen.
- 2026-11-22 · [Emails](web/emails.md) · Every email is a branded HTML email sent through `console.mail.send` with a kind, with one-click unsubscribe and an Emails log.
- 2026-11-22 · [Organizer console](web/console.md) · Layouts follow the width, never the device: three breakpoints written once in `layout.css`, container queries in components and one width check in JavaScript.
- 2026-11-22 · [Performance](web/performance.md) · After the database review, new JSON columns get a `json_is` CHECK and FKs covered by a composite index get `db_index=False`.
- 2026-11-22 · [Accounts and security](web/security.md) · Listed events' join pages and Studio sites are announced to IndexNow, on production only.
- 2026-11-22 · [Organizer console](web/console.md) · A 4th preview phone joins as an ordinary attendee instead of replacing one, and adding a preview phone is a guided three-step flow.
- 2026-11-22 · [Plans and billing](web/platform-and-billing.md) · The event header shows the plan (Free / Standard / Studio) and an Override badge when an override changes something.
- 2026-11-22 · [Working across the repos](system/coordination.md) · Claude sets keys and runs Heroku commands itself through the Heroku Platform API instead of asking the owner; only destructive commands need the owner's go-ahead.
- 2026-11-25 · [MCP server](web/mcp.md) · Each MCP connection gets its own Django session so it outlives the browser, because staff should connect once.
- 2026-11-26 · [Auth and links](system/auth-and-links.md) · Open in Attnd on an iPhone links to `https://www.attnd.app/join/<code>/`, because iOS doesn't open a Universal Link to the domain Safari is showing and `attnd://` made Safari say the address is invalid without the app.
- 2026-11-26 · [Design system](web/design-system.md) · There is one centralised design system that uses the whole screen at every width, and pages load CSS only through its bundles.
- 2026-11-26 · [MCP server](web/mcp.md) · MCP offers read-only tools for running the business (what's new, organizers, support messages, AI reviews, do-not-contact list).
- 2026-11-26 · [MCP server](web/mcp.md) · The MCP server is on in production too, as a separate server with its own clients, tokens and data.
- 2026-11-26 · [MCP server](web/mcp.md) · MCP offers editing and publishing tools, and the ones that always ask come back as a confirmation link.
- 2026-11-27 · [Ask Attnd](web/ask-attnd.md) · The Ask Attnd quality harness runs on demand only, with no nightly run, to save AI credits.
- 2026-11-29 · [The legal entity](system/legal-entity.md) · Attnd is a service of Attnd, LLC, and everything a customer sees names the LLC, never a person.
- 2026-11-29 · [Logging (shared)](shared/logging.md) · Logging moves to record format v2 (API-032): one catalogue for every source, one `LogRecord` table on the server, and production apps upload errors anonymously.
- 2026-11-29 · [Plans and billing](web/platform-and-billing.md) · Stripe Managed Payments is on, so Stripe handles sales tax, and every line item carries a product tax code (`STRIPE_TAX_CODE`).
- 2026-11-29 · [Diagnostics](web/diagnostics.md) · The diagnostics tables are capped at 300 MB of the 1 GB database (was 250 MB).
- 2026-11-29 · [Glance (shared)](shared/glance.md) · Both apps show an urgent announcement in the update banner's place above every tab except Updates, with a 5 min clock skew, and use one rule for the 24 h banner edge, grouped whole-number distances and zero-length routes.
- 2026-11-29 · [Screens (shared)](shared/screens.md) · Both apps set `within_walk` on the place detail, reserve the status pills' height except over the map, share one dismissed set for urgent announcements (Home card, banner, Lock Screen), show urgent pushes as the in-app banner with a silent notification while open, follow the WCAG rule for text on the tint, and wash cards at 14 % / 24 %.
- 2026-11-30 · [Search (shared)](shared/search.md) · Both apps: weekday abbreviations are time words only when the content lacks the word, time words of one kind are alternatives, day words match the start day, clock times take `3p` / `p.m.` / `midnight` with a `[t, t + 30 min)` window and `12:30` as both halves, the event code weighs 3, suggestions only lead to results, ties end on the numeric id, and an update result opens the updates list.
- 2026-11-30 · [Logging (shared)](shared/logging.md) · Both apps: production keeps errors on disk and the last 50 `debug`+ records in memory as crumbs, `anon_id` follows the UTC month, error uploads debounce 2 s within a sliding hour of 20 sends and drop (not retry) what fails or doesn't fit, the first 401 isn't a `perf_api_error`, API paths are logged relative to the API root, request ids are 32 hex, sensitive keys match by word, and the viewer is "Recent logs" in production.
- 2026-11-30 · [Go to market](ops/go-to-market.md) · Sales start in DFW with recurring organizers and partner organizations; the pitch is the prospect's own working test event.
- 2026-11-30 · [Go to market](ops/go-to-market.md) · The free 20-phone limit stays; the owner lifts it per event through Platform, Ask Attnd or MCP.
- 2026-11-30 · [Go to market](ops/go-to-market.md) · Claude Duet runs prospecting on the production MCP server with Gmail (andrew@attnd.app) and Calendar; it drafts and asks, the owner approves every email.
- 2026-11-30 · [Prospects](web/prospects.md) · Pitches carry no postal address while the owner sends them personally; `LEGAL_ADDRESS`, when set, adds it.
- 2026-11-30 · [Prospects](web/prospects.md) · Follow-ups: a sent pitch sets the next one (+4 days, +10 after a second, none after a third); a reply, decline, bounce or do not contact clears it. Handing a test event over invites the organizer's email as owner (no Attnd email), clears testing-only and keeps the free limit.
- 2026-11-30 · [Security](web/security.md) · New accounts confirm their email with an emailed code before invitations, handovers, claims or the pending import attach to it; an email change waits for the new address's code; existing accounts count as confirmed.
- 2026-11-30 · [Security](web/security.md) · Email verification is optional for now (`EMAIL_CONFIRM_REQUIRED` off): sign-up and email changes don't wait for a code; the Account page offers **Verify email**. The required flow stays in the code behind the setting.
- 2026-11-30 · [Home and onboarding](web/home-and-onboarding.md) · The home page leads with starting from a website or a flyer: the Plan a festival / Plan a market chips are gone and the copy and placeholders point at links and flyers.
- 2026-11-30 · [Home and onboarding](web/home-and-onboarding.md) · The home page gallery is just the grid of events: the Grid | Map toggle and the map view are gone.
- 2026-11-30 · [Prospects](web/prospects.md) · Staff (and Claude Duet over MCP) add and manage prospects by hand: create_prospect refuses a duplicate by website or name (allow_duplicate overrides), a contact whose email is already do-not-contact is saved do-not-contact, and delete_prospect (always asks) is refused once pitched, handed over or holding a do-not-contact contact; its test event stays.
- 2026-11-30 · [MCP server](web/mcp.md) · Always-ask MCP tools ask the person in the chat (MCP elicitation: accept runs it as the confirm page would, decline cancels it, dismissed / no answer leaves the link valid); clients without elicitation keep the confirmation link. No tool or argument can approve. Standing rule (owner): anything the chat (Duet / MCP) can't do without opening the platform UI is a gap: add it to the MCP server.
- 2026-11-30 · [Ask Attnd](web/ask-attnd.md) · Ask Attnd and MCP ask first only for what is public, reaches someone outside Attnd or moves money, touches access or security, or can't be undone (pinned in `agent.tests` ALWAYS_ASK); undoable changes inside Attnd (place / schedule item / scheduled-notification deletes, applying AI suggestions, restoring or discarding versions, test event imports) run at once, their page buttons keep their dialog (`page_confirm`), and editing a scheduled notification now asks.
- 2026-11-30 · [Background work](web/background-work.md) · AI jobs run at most 3 at a time per process (the rest queue; 21 imports at once had run production out of database connections and left 8 stuck on "Importing…"); a job with no sign of life for 15 minutes is recovered by the scheduler or when someone looks at it, and `restart_import` / `stop_import` restart or stop one by hand.
- 2026-11-30 · [Prospects](web/prospects.md) · Test events can import from another URL, pasted text or the prospect's own details, fall back to the prospect's details when the website refuses the crawler, are moved to the prospect's dates (the next edition) and can be imported again (`replace`, the join code kept); `edit_event` (an event's name, dates, address…) is offered over MCP.
- 2026-12-01 · [MCP](web/mcp.md) · Every read-only MCP tool carries `readOnlyHint` so clients allow it by default; writes stay marked as writes (always-ask ones as destructive).
- 2026-12-01 · [Prospects](web/prospects.md) · Imports never invent a date: without the prospect's dates they keep what the source states (a past edition is said in the result, to fix with the prospect's next date and `align_test_event_dates`), and a source with no date marks the event `dates_unknown` (off the home page and nearby search) instead of placing it a week out; the map pin follows a changed address even when the client sends the old coordinates back, `geocode_event_address` re-geocodes on request, and `fill_in_details` takes `source_url` / `source_text` and falls back to the prospect's details.
- 2026-12-01 · [Follow on Lock Screen (shared)](shared/live-follow.md) · The Live Activity / Live Update starts 3 h (was 2 h) before the first followed entry or the gates and never by itself before that, in the foreground too (no longer "starts on join" a day ahead: the owner saw it far too early); an explicit start (iOS Start Now, the "tap to follow" notification) still starts it at once, only on the followed day.
