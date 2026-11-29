---
kind: decision
summary: Dated owner decisions behind how things work, one line each, newest last, linked to the doc that describes the result.
read-when: you wonder why something is the way it is, or record a new decision
owns:
---

# Decisions

One line per decision: date · the doc it changed · what was decided (and why, when given). The docs say how things
work now; this log says when and why it became so. Add a line whenever an owner decision changes a doc. Older
decisions are also in git history and in `API_CHANGES.md` (API entries).

- 2026-11-19 · [Deployment](system/release-and-ci.md) · on every deploy). They stay on production on purpose: App Re
- 2026-11-21 · [AI credit](web/ai-credit.md) · AI credit: batch 6 §2, owner
- 2026-11-21 · [Accounts](web/security.md) · Open sign-ups, demo events
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md)
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Background tasks in the chat: batch 5
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Canvas layout rules
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Colours apply at once
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Everything in full screen
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Full-screen chat has no task tray: the work is in the chat (live task cards and lines)
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Status marks: no rounded boxes with a coloured left border anywhere
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · Tab bar
- 2026-11-21 · [Ask Attnd](web/ask-attnd.md) · standing button
- 2026-11-21 · [Attnd Studio](web/studio.md) · Access
- 2026-11-21 · [Attnd Studio](web/studio.md) · Inside Ask Attnd: batch 5, owner : one chat
- 2026-11-21 · [Attnd Studio](web/studio.md) · Retry: Studio runs on Anthropic on dev and production
- 2026-11-21 · [Console UX](web/console.md) · Add with AI
- 2026-11-21 · [Console UX](web/console.md) · At most 5 tabs, Home included
- 2026-11-21 · [Console UX](web/console.md) · Draft and Publish: batch 6 §4, owner
- 2026-11-21 · [Console UX](web/console.md) · History of everything, the Django way
- 2026-11-21 · [Console UX](web/console.md) · Undo for every change
- 2026-11-21 · [Console UX](web/console.md) · Your events in sections: batch 6, owner
- 2026-11-21 · [Console UX](web/console.md) · open
- 2026-11-21 · [Console](web/console.md) · Colour theme editor (API-023)
- 2026-11-21 · [Console](web/console.md) · Screens editor (API-024)
- 2026-11-21 · [Environment Variables](web/env-vars.md) · | AGENT_ANTHROPIC_MODEL | No | Ask Attnd on Anthropic, defau
- 2026-11-21 · [Google APIs and caching](web/google-and-images.md) · Google APIs and caching
- 2026-11-21 · [Images](web/google-and-images.md) · Images
- 2026-11-21 · [Onboarding: the home page and "Try it on your event"](web/home-and-onboarding.md) · Layout
- 2026-11-21 · [Onboarding: the home page and "Try it on your event"](web/home-and-onboarding.md) · Onboarding: the home page and "Try it on your event"
- 2026-11-21 · [Plans and the Platform admin](web/platform-and-billing.md) · Plans and the Platform admin
- 2026-11-21 · [Security](web/security.md) · How long a sign-in lasts
- 2026-11-21 · [Security](web/security.md) · Recent sign-in check ("sudo mode", `console/recent_auth.py`, owner Nov 21, 2026)
- 2026-11-21 · [Security](web/security.md) · Search engines
- 2026-11-21 · [Security](web/security.md) · Where you're signed in
- 2026-11-22 · [Ask Attnd](web/ask-attnd.md) · One chat
- 2026-11-22 · [Branching](system/coordination.md) · Run it yourself
- 2026-11-22 · [Console UX](web/console.md) · One responsive codebase
- 2026-11-22 · [Plans and the Platform admin](web/platform-and-billing.md) · One Platform entry
- 2026-11-22 · [Platform and billing](web/platform-and-billing.md) · Billing (batch 7)
- 2026-11-22 · [Security](web/security.md) · IndexNow (batch 7)
- 2026-11-26 · [Console](web/console.md) · Design system: one centralised system, the whole screen at every width
- 2026-11-26 · [MCP server](web/mcp.md) · Running the business
- 2026-11-26 · [MCP server](web/mcp.md) · Tools
- 2026-11-29 · [Plans and the Platform admin](web/platform-and-billing.md) · Payments is on: Stripe handles sales tax
- 2026-11-29 · [The legal entity](system/legal-entity.md) · The legal entity
- 2026-11-?? · [Ask Attnd](web/ask-attnd.md) · No 👍 / 👎 under answers since Nov 21, 2026: clutter
- 2026-11-?? · [Ask Attnd](web/ask-attnd.md) · off: batch 6
- 2026-11-?? · [Attnd Studio](web/studio.md) · Quality, SEO, analytics, safeguards: batch 7 §6, spec §15
- 2026-11-?? · [Attnd Studio](web/studio.md) · Site styles: batch 7 Track D, `studio/styles.py`, spec §16
- 2026-11-?? · [Console UX](web/console.md) · Live editing:: batch 7: a 4th preview phone joins as an ordinary attendee, `preview: false`, never replacing one
- 2026-11-?? · [Console UX](web/console.md) · One confirm, floating toasts: batch 7 Track B
- 2026-11-?? · [Console UX](web/console.md) · Overview by importance: batch 7 Track B, `console/tests_overview.py`
- 2026-11-?? · [Console UX](web/console.md) · Page ↔ chat parity: batch 7
- 2026-11-?? · [Console UX](web/console.md) · Theme: Layla-like
- 2026-11-?? · [Console UX](web/console.md) · Width and phones: batch 7
- 2026-11-?? · [Dependency policy](web/stack.md) · httpx[http2], CBOR for App Attest and passkeys; cryptography: batch 7 billing, off until its keys exist
- 2026-11-?? · [Emails](web/emails.md) · Emails: batch 7 Track B
- 2026-11-?? · [Environment Variables](web/env-vars.md) · | STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET | No | Billing: batch 7
- 2026-11-?? · [MCP server](web/mcp.md) · so it outlives the browser: connect once
- 2026-11-?? · [Performance](web/performance.md) · Database review: batch 7, `docs/archive/db-review.md`
- 2026-11-?? · [Plans and the Platform admin](web/platform-and-billing.md) · Architecture, App options, Brand: batch 7 Track E
- 2026-11-?? · [Plans and the Platform admin](web/platform-and-billing.md) · Plan and override badges: batch 7
- 2026-11-?? · [Plans and the Platform admin](web/platform-and-billing.md) · Preview onboarding: batch 7
- 2026-11-?? · [Platform model](web/content-pipeline.md) · Reading the website: batch 7 A
- 2026-11-?? · [Security](web/security.md) · not: its confirm is enough
- 2026-11-?? · [Tech Stack](web/stack.md) · Gunicorn: batch 7
- 2026-11-?? · [Tickets: parked on git branch `parked/tickets`](web/stack.md) · Nov 19, 2026: organizers use Eventbrite for now
