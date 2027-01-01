---
kind: reference
summary: The one mail.send, email kinds and unsubscribe, sending limits and retries, staff alerts (reference ids and links), the Emails log and Mailgun webhook.
read-when: sending a new email or changing email templates, or adding a staff alert
owns:
  - "console/mail.py"
  - "platform_admin/outbox.py"
  - "platform_admin/tests_outbox.py"
  - "attnd/log_email.py"
  - "attnd/tests_log_email.py"
  - "templates/emails/**"
  - "platform_admin/views_email.py"
  - "attnd/staff_alerts.py"
  - "attnd/recipients.py"
  - "attnd/tests_staff_alerts.py"
  - "platform_admin/alerts.py"
  - "platform_admin/visits.py"
  - "platform_admin/views_alerts.py"
  - "platform_admin/tests_staff_alerts.py"
  - "platform_admin/templates/platform_admin/staff_alerts.html"
  - "platform_admin/templates/platform_admin/visitors.html"
  - "scripts/ci/deploy_alert.py"
---
# Emails

## Emails (`console/mail.py`, `templates/emails/`, `platform_admin/views_email.py`)

- **One way to send**: `console.mail.send(kind, to, subject, heading=, paragraphs=, code=, details=, button=, after=,
  reply_to=, attachments=)` renders `templates/emails/message.html` (branded card, logo, dark mode via
  `prefers-color-scheme`; the only place literal colours are allowed: email clients ignore CSS custom properties) and
  `message.txt` (the plain-text part) from the same parts. No `send_mail` / `EmailMessage` anywhere else
  (the `email-through-console-mail` architecture rule reports one). Password reset goes through `views_auth.BrandedPasswordResetForm`.
- **Kinds** (`mail.KINDS`: label + category): **optional** (import done, review waiting, notification sent, AI credit
  warnings, website form entries) = one message per person, only when `ConsolePreference.notify[kind]` isn't off, with
  RFC 8058 one-click unsubscribe (`List-Unsubscribe: <…/email/unsubscribe/<signed token>/>` + `List-Unsubscribe-Post`;
  the page asks on GET, a POST unsubscribes without a session, "Turn them back on" undoes it; Account → Email me when…
  lists the same kinds); **transactional** (invites, receipts, claim approved, website review), **security** (password
  reset, sign-in codes, email confirmation codes, new sign-in) and **internal** (to a permission's holders, else `ADMINS`: upgrade requests, claims, help requests, platform
  alerts; staff alerts below also go to `STAFF_ALERT_EMAILS`) can't be unsubscribed. A new email = a kind in `KINDS` + `mail.send`.
- **Emails log** (`platform_admin.EmailLog`, Platform sub-tab **Emails**, `platform_admin.view_emaillog` = Staff): one
  row per recipient (the `email_log` component on the page and as a chat / MCP card: sending on, 24 h by status, the
  rows; the filters and pager stay page parts) (to, kind, subject with 6-digit codes masked (not the digits of an id such as `ATTND-ERR-DEV-12-918273`), status sent / logged / blocked (allow list) / skipped
  (turned off, or dev) / waiting / failed, the provider's later events); **never the body**. Kept `EMAIL_LOG_DAYS` (90), purged by
  `run_scheduled_tasks`. `EMAIL_ALLOWED_RECIPIENTS` still applies (blocked rows are logged; the SMTP backend still
  drops them too). **Mailgun webhook** `POST /email/mailgun/` (HMAC of timestamp + token with
  `MAILGUN_WEBHOOK_SIGNING_KEY`, ≤ 15 min old; 404 without the key, 406 on a bad signature): delivered → delivered,
  failed → bounced (permanent) / delayed, complained, unsubscribed (also turns that kind off). Our own `Message-ID`
  joins them. The Architecture page's Mailgun status reads the log (24 h sent vs failed / bounced).

## Sending limits (`platform_admin/outbox.py`)

Azure limits how many emails the whole subscription may send, other projects included, and answers 429 over that. On
2027-01-01 it took about ten in half an hour. So every email Attnd sends has to matter:

- **Somebody waits for it** (security, transactional): sent at once. Refused (429, 5xx, no connection), it is kept in
  `WaitingEmail`, encrypted, and tried again after 1, 2, 4, 10, 20, 30, then every 60 minutes, or when Azure's
  `Retry-After` says, for 2 days (`new_sign_in` 1 day). The id stays the same, so Azure never sends it twice. A code
  lives ten minutes: if the next try would be later, the page says at once that it couldn't be sent.
- **Optional** emails go straight to the waiting ones for an hour after a refusal.
- **Staff alerts** never use up the room: see When below.
- **Dev** (`console.mail.quiet`, `EMAIL_QUIET`) sends only what somebody asked for: codes, resets, invitations,
  receipts. Everything else is `skipped` in the Emails log, and alerts are on Platform → Staff alerts.

The task worker looks every 30 seconds, the scheduler every 10 minutes (`outbox.flush`, `alerts.send_waiting`).

## Staff alerts (`attnd/staff_alerts.py`, `platform_admin/alerts.py`)

An internal email about something that just happened, naming the exact record so a person, or Duet reading the
owner's mailbox, finds it at once: a reference id, a concise summary with the context to act on, and a staff-only
link to the record.

- **One sender**: `staff_alerts.send(kind, ref, subject, summary, link, context=[(label, value)], after=[…], key=ref,
  reply_to=None)` = an internal `mail.send` of the kind's mail kind per recipient (so the Emails log has it, and an
  address dev's Mailgun sandbox refuses doesn't fail the others): subject `<subject> [<ref>]`, the summary
  paragraphs, details `Reference: <ref>` then the context pairs (empty ones left out), the link as the button (a path
  becomes `SITE_URL` + path), and a last line naming the Heroku app the reference belongs to. `send_on_commit` sends
  after the transaction commits (billing, MCP grants). It never raises: a failure is logged (`error.caught`).
- **Once** (idempotent): `key` (default: the reference) is claimed in the alert log (`platform_admin.StaffAlert`,
  unique) before anything is sent, so a retried webhook, a second dyno or an overlapping scheduler run sends nothing
  more. A throttle is a key with its time bucket (`job_failed:ingest:2026121114` = once that hour). `key=None` (error
  alerts, which throttle per group by `ALERT_GAP`) logs without claiming.
- **When** (`Kind.when`): `now` (claim, upgrade, held website, help request, payment, failed payment, dispute) goes out
  at once, as long as fewer than 3 internal emails went out in the last hour and Azure refused nothing. `daily`
  (refund, unpaid start, unsubscribe, reported answer, visitors, pitches) waits for 7:00. `soon`, every other kind and
  a `now` without room, is collected for ten minutes and emailed together, at most once an hour (`alerts.send_waiting`,
  `StaffAlert.due_at`, mail kind `alert_summary`). One waiting alert alone is a normal alert email.
- **References**: `ATTND-<PREFIX>-<ENV>-<id>[-<id>…]` (`reference(kind, *ids)`; ENV is the sending server's, PROD or
  DEV), e.g. `ATTND-CLM-DEV-42`. `parse(text, kind=None)` finds one in any text (case-insensitive, env optional)
  → `{kind, env, ids, ref}`. Every Platform page shows a banner for the alert a `?ref=` names (`platform_nav`); list
  pages filter to it (claims, upgrade requests, the alert log); the `staff_alerts` read takes `ref` too.
- **On / off, one place**: **Platform → Staff alerts** (`platform:staff_alerts`, platform admins; `save_staff_alerts`)
  lists every kind by group with its switch, reference prefix, who gets it and when it was last sent, and the alert
  log (`STAFF_ALERT_DAYS`, 90 days). The switchboard is the `staff_alerts` component and one alert (`?ref=`) is
  `staff_alert` (`console/components/catalog_staff.py`, also chat / MCP cards; the card's Save runs `save_staff_alerts`,
  which never asks: History shows the change); the log table and its pager stay page parts. The switches are `PlatformSettings.staff_alerts_off`; `STAFF_ALERTS_OFF`
  (comma-separated kinds, or `all`) overrides them on a server.
- **Recipients** (`recipients(kind)`): everyone given the kind's permission (`attnd.recipients.with_perm`: through a
  role or directly; a superuser only when given it too, never for being a superuser; `ADMIN_EMAILS` when nobody has
  it) plus `STAFF_ALERT_EMAILS`, each address once (case-insensitive). Both apps: `ADMIN_EMAILS` and
  `STAFF_ALERT_EMAILS` are `andrew@attnd.app` and nobody holds the roles, so every staff alert goes to that mailbox
  only. Studio's "reports about a site" email goes to the `publish_review` kind's recipients.
  On dev, `EMAIL_ALLOWED_RECIPIENTS` and the Mailgun sandbox's authorized recipients still apply. Kinds without a
  permission of their own use `platform_admin.receive_staff_alerts` (the Platform admins role).
- **Not customers**: customer kinds skip test and CI accounts (`is_customer`: example.com / .org / .net and their
  subdomains, `.test`, `.invalid`, `journey-…@`) and staff.
- **A new kind**: a `Kind` in `KINDS` (label, permission, mail kind, a prefix no other kind uses, group; its mail kind
  joins `mail.KINDS` as `Staff alert: <label>`), `send` where it happens with a dedupe key, `?ref=` on its staff page,
  a row below and a test in `platform_admin/tests_staff_alerts.py`.

| Kind | Prefix | Fires | Once per | Links to | Sample subject |
|---|---|---|---|---|---|
| **Customers** | | | | | |
| `claim` | CLM | `prospects.claims.request_claim` | claim | Prospects → Claims (filtered) | `Claim: River Fest by sam@riverfest.org` |
| `upgrade` | UPG | `platform_admin.plans.request_upgrade` | request | Platform → Requests (filtered) | `Upgrade request: River Fest → Standard` |
| `publish_review` | PUB | `studio.safety.hold` (content scan held a version) | site version | Studio reports | `Studio site held for review: River Fest` |
| `signup` | SGN | `console.views.SignUpView` | account | Platform → customer | `New organizer: new@harvestfair.com` |
| `new_event` | EVT | `Event` post_save (on commit), organizers only | event | Platform → event | `New event: Harvest Fair by maria@riverfest.org` |
| `support` | SUP | `agent.views.contact` ("Talk to a person"; reply-to the sender) | message | Platform → Staff alerts | `Attnd help request from maria@riverfest.org` |
| `answer_report` | AIR | `diagnostics.answer_reports.receive` ("Report this answer" in the apps, API-033) | event + hour | Diagnostics → Answer reports → report | `Ask Attnd answer reported: River Fest` |
| **Money** | | | | | |
| `payment` | PAY | `billing.complete_session` (the call that pays) | invoice | Platform → event #invoices | `Payment received: $299.00 for River Fest` |
| `payment_failed` | PFL | webhook: Checkout expired / delayed payment failed / PaymentIntent declined, open invoices only | Stripe object + type | Platform → event | `Payment failed: River Fest (ATT-2026-0007)` |
| `refund` | RFD | `billing._record_refund` (Attnd, or the Stripe dashboard via `charge.refunded`) | refund | Platform → event | `Refund: $299.00 on ATT-2026-0007 (River Fest)` |
| `dispute` | DSP | webhook `charge.dispute.created` | dispute | Platform → event | `Dispute opened: $299.00 on ATT-2026-0007 (River Fest)` |
| `stripe_webhook` | WHK | `console:stripe_webhook` answering 400 / 500 (not 400 `no_header`: an unsigned POST isn't Stripe) | hour | Diagnostics → Logs | `Stripe webhook failing: BadSignature` |
| **Sales** | | | | | |
| `pitch` | PCH | pitch page view, test event join / QR / App Clip | prospect + day | Prospects → prospect | `Harvest Fair opened their pitch page` |
| **Visitors** | | | | | |
| `visitor_digest` | VDG | scheduler, after 7:00 owner time, yesterday, if anyone came | day | Platform → Visitors | `Visitors Thu Dec 10: 14 sessions` |
| `visitor` | VIS | a new visitor's first page / an App Clip's first open (≤ `STAFF_ALERT_VISITORS_PER_DAY`) | visitor + day | Platform → Visitors | `New visitor on attnd.app: Austin` |
| **System** | | | | | |
| `error` | ERR | `diagnostics.errors` (new, regressed, spiking groups) | group, `ALERT_GAP` | Diagnostics → error group | `[Attnd dev] New error: KeyError in bundle` |
| `job_failed` | JOB | `background.runs.finish` with a failure | job name + hour | Platform → Jobs → run | `Job failed: ingest` |
| `ai_spend` | AIS | scheduler: today's AI spend (UTC) ≥ `AiLimits.daily_alert_usd` | UTC day | AI spend | `AI spend today passed $20: $23.41` |
| `google_quota` | GQT | `attnd.google._quota_hit` (first refusal) | API + Pacific day | Diagnostics → Endpoints | `Google places quota reached` |
| `mail_bounce` | MBN | Mailgun webhook: permanent bounce or complaint (not internal mail) | email + event | Platform → Emails (searched) | `Email bounced: maria@riverfest.org` |
| `unsubscribe` | UNS | an unsubscribe link or Mailgun `unsubscribed`; a prospect contact marked do not contact | person + kind + day / contact | Platform → customer / prospect | `Unsubscribed: maria@riverfest.org from event reminders` |
| `deploy_failed` | DPL | the deploy jobs' failure step → `platform:deploy_hook` (signed) | run + app | the GitHub Actions run | `Deploy failed: attnd-dev at abc1234567` |
| **Security** | | | | | |
| `staff_sign_in` | SSI | `console.user_sessions` sign-in on an unknown device, staff only | sign-in | Platform → customer | `Staff sign-in on a new device: boss@attnd.app` |
| `mcp_connect` | MCP | `mcp_server.grants.start` (OAuth code exchanged) | grant | Platform → Connected apps | `New MCP connection: Claude for boss@attnd.app` |
| **Summaries** | | | | | |
| `weekly` | WKS | scheduler, Mondays after 7:00 owner time | week | Platform → Staff alerts | `Attnd week of Dec 7: 3 sign-ups, $598 revenue` |
| `unpaid_started` | UNP | scheduler: a published organizer event started (≤ 3 days ago) still unpaid | event | Platform → event | `Started unpaid: River Fest` |

**Visitors** (`platform_admin/visits.py`, `VisitSession`): `VisitMiddleware` counts GET 200 HTML pages on attnd.app
and the Studio sites host (not the console, API, admin, previews); `events.hooks.event_opened` with a device counts
App Clip and app opens (the Android instant app has no flag of its own and counts as App). Real visitors only: a
browser user agent with `Accept-Language`, not a bot (`attnd.user_agents.client_kind`), not our CI (`attnd-ci` in
the user agent) or Ask Attnd's own requests (`X-Attnd-Agent`), not signed-in staff (whose browser gets a marked
cookie, so it stays out when signed out). A browser sending DNT or GPC gets no cookie (counted under the daily hash,
no journey). No IP is stored: the visitor id is a first-party
cookie (`attnd_v`, 400 days, HttpOnly) or, where no cookie is set (Studio sites set none, a browser refusing
cookies), a daily hash of SECRET_KEY, the day, the IP and the user agent; app opens hash the device id. Kept: pages
(paths, ≤ 30), views, the referring host, a coarse city (only the home page's "Happening near" answer), the device
family and the event. `VISIT_DAYS` (90) days. Platform → Visitors (`platform_visitors`, the `visitors` read) shows a
day: the `visitors` component (today in a chat / MCP card). The same cookie keys the visitor's journey
([platform-and-billing.md](platform-and-billing.md) → Visitor journeys): `VisitMiddleware` hands each request to
`platform_admin/journeys.track` after counting it.

**Deploy failures**: the `deploy-dev` / `deploy-prod` jobs end with an `if: failure()` step
(`scripts/ci/deploy_alert.py`) that POSTs the run's facts, HMAC-signed with the `DEPLOY_ALERT_SECRET` environment
secret, to `/console/platform/hooks/deploy/` on the server, which still runs its previous release. Without the secret
the step and the endpoint do nothing (404), and GitHub's own failure email is the fallback (also when the server is
down). A finished deploy is never emailed.

**Django's own error email** (`attnd/log_email.py`, to `ADMINS`): only when the database is down, at most one an hour,
because staff alerts need the database. Every other failed request is an error group and reaches staff as an `error` alert.
