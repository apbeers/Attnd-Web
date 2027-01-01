---
kind: reference
summary: Accounts and sign-ups, declaring permissions for views, sign-in methods, passkeys, CSP, sessions, rate limits, search engines, rough location and the geo-block monitor.
read-when: adding a view, changing sign-in, sessions, permissions or security headers
owns:
  - "attnd/permissions.py"
  - "attnd/public.py"
  - "attnd/ratelimit.py"
  - "attnd/geoip.py"
  - "console/twofactor.py"
  - "console/webauthn.py"
  - "console/passkeys.py"
  - "console/recent_auth.py"
  - "console/user_sessions.py"
  - "console/session_expiry.py"
  - "console/views_auth.py"
  - "console/auth_backends.py"
---
# Accounts, permissions and security

## Accounts

Organizers stay signed in up to 14 days (7 days idle); staff sign in once a day, until midnight in their own time zone (see Security). Signed in,
`/` goes to the console, the attnd. logo goes to `/home/` (always the home page, which then says **Console** instead of
Sign in and makes no passkey prompt), and the sign-in, sign-up and two-factor pages send a fully signed-in person on
to the console (`console/tests_signin_flow.py`). People only ever see and sign in with their **email** (`console.auth_backends.EmailOrUsernameBackend`, case-insensitive). The account's `username` is an internal generated id (`u` + 10 hex, `console.accounts.new_username`), so an email can change (Account page, `/console/account/`) without losing the account. Emails are unique case-insensitively (Postgres index `auth_user_email_lower_uniq` + `email_in_use`). Create a site admin with `python manage.py create_admin you@example.com` (`--link` emails a link to choose the password; they set up two-factor sign-in at their first sign-in; see Security). Deleting an account never deletes events: they become unassigned.
- **Verifying the email is optional for now** (`settings.EMAIL_CONFIRM_REQUIRED`, a code setting, default False):
  sign-up goes straight to the console, an Account page email change applies at once (claims invitations, clears
  "Verified"), `is_confirmed` is True for every account (so none of the gates below hold anyone, including accounts
  made while it was on), and the Account page shows **Verified** / **Not verified** with **Verify email**
  (`email_verify`, `start_verify`: a code to the current address via `pending_email`, entered on Check your email;
  `is_verified` = `email_confirmed_at` set). Tests: `OptionalVerificationTests`. Set it True to turn on what follows.
- **Confirmed email, when required** (`console/email_confirm.py`, fields on `console.SignInSecurity`): invitations, prospect
  handovers, event claims and the home page's pending import go to whoever holds an address, so sign-up makes the
  account with `email_unconfirmed` set, signs it in and emails a 6-digit code (kind `email_confirm`, security; 10 min,
  single use, an HMAC of code + address stored, sends limited per account `email_confirm_user`, wrong codes
  `otp_user`). **Check your email** (`/accounts/confirm-email/`, `views_auth.confirm_email`) takes the code, resends
  it, switches to another address ("Wrong address?", same checks as sign-up) or signs out; `TwoFactorMiddleware` sends
  an unconfirmed account there from the console, the admin, `/claim/` and `/oauth/authorize/` (the MCP consent page
  also needs the second step, like the console; a confirmed account is
  remembered in the session, `_email_confirmed`, set at sign-in and on confirming, so pages pay no query). Until it confirms,
  `claim_invites` (also run at every sign-in), `prospects.handover`, `prospects.claims.request_claim`, the team page's
  direct add / owner assignment and `home.onboarding.consume` skip it (Prospects and home ask through
  `events.hooks.email_confirmed`, which the console provides); confirming claims its invitations at once.
  Passkey and staff second-factor sign-ins don't confirm anything. **Changing the email** (Account, recent sign-in +
  password) sets `pending_email` and sends the code there; the old address keeps working until the code is entered
  (or "Keep <old>" cancels; an address another account took meanwhile is refused). Only sign-up sets the flag:
  `create_account(..., confirmed=)` is a required keyword (`create_admin` and `create_review_account` pass True), and
  accounts made in the admin or tests' `create_user` count as confirmed; migration `console.0017` stamped every
  existing account confirmed (`email_confirmed_at`). Someone who squats an address gets nothing; the inbox's owner
  resets the password (that signs the squatter out) and confirms. Tests: `console/tests_email_confirm.py`
  (`console.testing.confirm_email` / `emailed_code` read the code from the test outbox); with `DEBUG` and no SMTP the
  code is printed in the server's console output (the page says so).
- **Open sign-ups, demo events** (`console/signups.py`, `SIGNUPS_OPEN`, default **on**): anyone
  can create an account and demo (unpaid) events; **going live stays invite-only**: an admin marks the event paid
  (`mark_event_paid`, staff; no checkout yet), which lifts the free limit and allows nearby listing. Unpaid events take
  20 different phones (API-025, `events/free_limit.py`, `FREE_DEVICE_LIMIT`; the event's status card shows "14 of 20
  free spots used" and **Remove the limit**, which emails the admins). `SIGNUPS_OPEN=0` goes back to invited emails only
  (the old invite-only page and 403s).

## Declaring permissions for new views

Deny by default (`attnd/permissions.py`, review: `docs/archive/permissions-review.md`). Every
decision is `user.has_perm(...)`: platform roles are Django Groups (**Staff**, **Platform admins**; `ROLES`, synced
after every migrate; `is_staff` accounts have the Staff role, superusers everything), event roles (owner / admin /
contributor) are object permissions from `PermissionMixin` (on the site's one auth backend) (`user.has_perm('events.change_location', event)`).
- **Every view declares its permission**, or `DeclaredPermissionMiddleware` refuses it (404 when the URL names an
  object, 403 otherwise) and the architecture check reports it (`views-declare-permission`,
  `event-routes-per-event-permission`; [`system/architecture-checks.md`](../system/architecture-checks.md)):
  - one event's page: `@event_view` (any team role, `events.change_event`) or `@event_view(perm='events.manage_event')`
    (owner + event admins; `events.delete_event` / `transfer_event` = owner); Studio: `@studio_event_view`;
  - a platform area: `@requires('<app>.<codename>')` (404 for everyone without it); add a new permission to the
    model's `Meta.permissions` and to `ROLES` (`STAFF` or `PLATFORM_ADMIN`);
  - the person's own things: `@signed_in` (never read or write another person's rows: filter by `request.user`);
  - public pages: `attnd.public.public` (listed in `attnd/tests_public.py`); anything else: `@declare(perm)`.
- **Querysets** of events and their rows: `Event.objects.for_user(user, perm)`, `Location / ScheduledItem /
  Notification.objects.for_user(user, perm)`, or filter by the event the view already checked. A raw
  `get_object_or_404(Model, pk=…)` / `Model.objects.get|filter(pk=…)` of an event-owned model in a view is
  reported by the `scoped-lookups` rule unless its function is in that rule's allow-list (`docs/arch.toml`) with the
  reason.
- **Components** declare `permission=` (event components get `events.view_event` and their data function checks the
  event with `editable_event`; platform ones the area's permission; the person's own cards `'signed_in'`). **Ask
  Attnd** tools take their view's permission (`agent_action(..., permission=)` when a view's action needs more, e.g.
  `assign_event_owner`). **Templates** ask `perms.<app>.<codename>`, never `user.is_staff` for access.
- **Buttons and cards**: a console button names its write (`capability=`; the registry gives its URL
  and whether it asks, rule `console-buttons-declare-capability`). A chat or MCP card's button or form runs only a
  write its component offers (`offered_by` = the component's `actions` + `renders`, `agent/card_actions.py`; 409
  otherwise) and only as the person, through the gate: a card may run anything that person can do, and an always-ask
  write started from a card waits for them (the chat's confirm card, over MCP the approval prompt or a confirmation
  link). A link a card opens in place is a read of that component as the person (`show_component` / the components
  endpoint: `Http404` when they may not see it); it carries no right of its own. Platform billing and Jobs cards are
  platform-admin / superuser components (`permission=`).
- Inline checks inside a view use the same permissions (`event.can_edit` / `can_manage_team` are
  `has_perm('events.change_event' / 'events.manage_event', event)`; `studio.access.can_publish` =
  `studio.publish_site` + the Studio plan). `is_staff` / `is_superuser` stay only for role facts that aren't access
  (strong second factor, once-a-day sign-in, no monthly AI limit).

## Security

- **HTTPS**: outside `DEBUG`, HTTP redirects to HTTPS, session/CSRF cookies are `Secure` (+ `HttpOnly`, `SameSite=Lax`), HSTS 1 year with subdomains (not preloaded). `SECURE_PROXY_SSL_HEADER` trusts the host's `X-Forwarded-Proto`. A form Django refuses (CSRF) shows Attnd's own 403 page (`CSRF_FAILURE_VIEW`, `console.views_auth.form_refused`).
- **Rate limits** (`attnd/ratelimit.py`, in the database cache shared by every process and dyno; the value carries its window end so the window stays fixed): failed sign-ins 5 per email and 20 per IP per 15 min (a success clears the email's count); password-reset requests 3 per email and 10 per IP per hour; signups 10 per IP per hour; wrong two-factor codes 5 per account per 15 min; failed passkey sign-ins 20 per IP per 15 min; emailed sign-in codes 3 per account per 15 min; email confirmation codes 4 per account per 15 min; See it work's remote-control demos 4 per IP per hour (`sandbox_ip`) and their buttons 60 per IP per 10 min (`sandbox_action_ip`), with at most 50 live sandboxes at once (`home/sandbox.py`, docs/web/home-and-onboarding.md). Over the limit: the same page with a friendly message and HTTP 429, worded the same whether or not the email has an account. Client IP = the **last** `X-Forwarded-For` hop (the one Heroku's router appends). Override with `RATE_LIMIT_<NAME>=count/seconds` or `settings.RATE_LIMITS`. The admin's own login page redirects to the site's sign-in (`/accounts/login/`, `console.views_auth.SignInView`).
- **Sign-in methods** (`console/twofactor.py` = the policy, `TwoFactorMiddleware`, models `console.Passkey`, `console.SignInSecurity`, `console.TwoFactorDevice`):
  - **Passkeys (WebAuthn), the default sign-in.** `console/webauthn.py` is the relying party (stdlib + cbor2 + cryptography): ES256, EdDSA and RS256 keys; checks clientDataJSON type/challenge/origin, the RP ID hash, User Present + User Verified, the signature and the sign counter (both non-zero and not increasing → rejected and logged as a possible clone). Attestation is `none` and not verified (synced passkeys have none; it only says which make of authenticator made the key). Challenges are 32 random bytes in the session, 5 minutes, single use (up to 8 outstanding: sheet on load + autofill + button + other tabs). `console/passkeys.py` runs the ceremonies, `console/views_passkeys.py` serves the JSON endpoints under `/accounts/passkeys/`, `console/static/console/passkeys.js` is the browser side (vanilla `navigator.credentials`; passkey UI stays hidden without WebAuthn support). The sign-in page offers usernameless sign-in (autofill via `autocomplete="username webauthn"` / conditional mediation, plus a "Sign in with a passkey" button); a passkey sign-in counts as **both** factors. A browser that signed in with or added a passkey here is remembered (`localStorage` `attnd.passkey.used`): its sign-in page goes passkey-first (password form folded under "Use a password instead") and opens the passkey sheet on load once per tab (`data-autoprompt`, not after a failed password; Safari refuses that without a click, so the button stays on top). The home page's "Sign in" links try WebAuthn immediate UI mode on click (`uiMode: 'immediate'`, only where `getClientCapabilities().immediateGet`, Chrome 149+; it needs a user gesture, so never on load) and otherwise just open the sign-in page. Only one WebAuthn request runs at a time (autofill is aborted and settled first). Failed passkey sign-ins are limited per IP. Each account gets a random 32-byte WebAuthn user handle (`SignInSecurity.user_handle`). Passkeys belong to one domain: `WEBAUTHN_RP_ID` (default: `SITE_URL`'s host), origins `WEBAUTHN_ORIGINS` (default `SITE_URL`'s origin, + `http://localhost:8000` with `DEBUG`, where pages on localhost use the RP ID `localhost`). Dev (`dev.attnd.app`) and production (attnd.app) passkeys are separate.
  - **Password sign-in + second step** (`/accounts/2fa/`): required when the account has any second factor: a passkey, an authenticator app (`console/totp.py` RFC 6238, ±1 step, each step once) or **emailed codes** (6 digits, 10 min, single use, stored as an HMAC, sends limited per account). Recovery codes (10, SHA-256 hashes on `SignInSecurity`, removed with the last second factor) work for any of them; they are optional and never made automatically: Account → "Set up recovery codes" / "New recovery codes" (needs a second factor plus an authenticator code or the password). Adding a passkey is refused while a second step is pending, so a password alone can't add one.
  - **Staff and superusers** must have a **strong** method (passkey or authenticator app); without one they are sent to enrollment (`/accounts/2fa/setup/`: "Add a passkey" as the one default action, the authenticator app under a folded "Other options" `<details>`, shown directly without WebAuthn support) before the console, admin or password change open. Emailed codes are organizers-only (never accepted for staff). Removing the last strong method is blocked for staff.
  - **Organizers**: nothing required. After a password sign-in on a browser with a built-in authenticator the console shows "Sign in faster with a passkey" once ("No thanks" is remembered per account). **Account** lists passkeys (name, added, last used, synced) with add/rename/remove, the authenticator app, emailed codes (only when email is configured) and recovery codes. Authenticator setup: an "Open in your authenticator app" button (the `otpauth://` link: Apple Passwords on Apple platforms, 1Password etc.; no TOTP support found for Google Password Manager, Nov 2026), the QR code and key, code field `inputmode="numeric" autocomplete="one-time-code"`.
  - Lockouts: `python manage.py reset_2fa <email>` removes every second factor (authenticator, passkeys, emailed and recovery codes) and signs the account out everywhere; superusers can also delete a device or passkey in the admin. Tests that sign in as staff use `console.testing.TwoFactorClient`; `console/tests_passkeys.py` drives a software authenticator.
- **Content Security Policy** (Django's built-in `ContentSecurityPolicyMiddleware`, `CSP_POLICY` in settings): `default-src 'self'`; scripts from self + a per-request nonce (+ Google Maps hosts when `GOOGLE_MAPS_BROWSER_KEY` is set, per Google's Maps JS CSP guidance); `img-src` self, `data:`, `blob:`, `https:` (organizer image URLs, Cloudinary, map tiles); `style-src` allows inline styles; `frame-ancestors 'none'` (and `X-Frame-Options: DENY`) on every page except the **embed widget** `/embed/<code>/`
(`home.views_story.embed`: `csp_override` with `frame-ancestors *` and `xframe_options_exempt` on that view only, the
rest of the policy unchanged; only published, listed, non-test events; `noindex`; `home/tests_story.py` `EmbedTests`),
`base-uri`/`form-action 'self'`, `object-src 'none'`; violations go to `/csp-report/` and are logged (`attnd.csp`). `CSP_MODE=enforce|report|off`. Rules for templates: every inline `<script>` gets `nonce="{{ csp_nonce }}"` (or move it to a static file), and **no inline event handlers** (`onclick=` …): use `data-confirm="…"`, `data-autosubmit`, `data-copy="…"` (handled in `console.js`) or `addEventListener`. `console/tests_security.py` checks every template.
- **Recent sign-in check ("sudo mode", `console/recent_auth.py`)**: changing the sign-in email or
  password (the email change then waits for the new address's code), adding or removing a passkey, the authenticator app, emailed codes and recovery codes, transferring or
  deleting an event and removing a team member need a full sign-in from the last 20 minutes (`_auth_at` in the session:
  set by a complete sign-in, `user_logged_in` for accounts without a second factor, `twofactor.mark_verified`, and
 every re-check). Sending an urgent notification does **not** (its confirm is enough). Without one the view
  answers with a redirect to **Confirm it's you** (`/accounts/confirm/`, `views_auth.confirm_identity`: a passkey with
  mode `reauth`, or the password plus the second step's code where the account has one; limited like sign-in:
  `login_email` / `login_ip`, codes `otp_user`) that comes back to the page, or 403 JSON `{error, reauth}` for fetch.
  Ask Attnd: `agent:confirm` checks the person's own request before releasing an action declared `reauth=True`
  (`agent/gate.py` `needs_reauth`: delete_event, remove_team_member, transfer_event_ownership; the chat shows a "Confirm it's you" card and the
  action keeps waiting), and its internal requests hit the same check. Staff enrollment (`two_factor_setup` while
  pending) is exempt. `console.testing.TwoFactorClient` marks it fresh. Tests: `console/tests_recent_auth.py`.
- **Where you're signed in** (`console/user_sessions.py`, model `console.UserSession`): every
  sign-in (`user_logged_in`) records the session key, the User-Agent and a SHA-256 of the browser's long-lived
  `attnd_device` cookie (random, two years, HttpOnly; no place is stored); `SessionTrackingMiddleware` keeps the key in
  step (the second step's new key) and last-active (written at most every 10 minutes). Account → **Signed in on other
  devices** (`#sessions`) lists live sessions ("Safari on iPhone", last active, "This device"), signs one out or
  **Sign out everywhere else** (deletes their Django sessions); `run_scheduled_tasks` purges rows of ended sessions.
  A sign-in from a browser the account hasn't used (`SignInSecurity.known_devices`, ≤ 30 hashes) emails **New
  sign-in to Attnd** (time, browser, link to `#sessions`), not for a brand-new account's first device and not without
  a User-Agent or from `attnd-ci` (tests, CI); EMAIL_ALLOWED_RECIPIENTS applies. Tests: `console/tests_user_sessions.py`.
- **How long a sign-in lasts** (`console/session_expiry.py`): **organizers** 14 days at most, sliding: `SessionLifetimeMiddleware` (after AuthenticationMiddleware) renews the idle expiry on use, at most once an hour, to 7 days (never past 14 days after the sign-in time kept in the session, `_signed_in_at`) and signs the person out after 14 days; 7 days without a request ends it. **Staff and superusers** sign in once a day: `console/static/console/tz.js` (on the sign-in, sign-up and two-factor pages, the homepage and every console page) stores the browser's zone (`Intl…timeZone`) in the `attnd_tz` cookie (zone name only, a year, `SameSite=Lax`), and every successful sign-in (password, passkey, a new account: the `user_logged_in` signal; the second step keeps it, `cycle_key` carries the expiry) calls `request.session.set_expiry(<next local midnight>)`, or the midnight after when the next one is under an hour away (11:30 PM → the following night). The zone is validated with zoneinfo (unknown, missing, path-like → `America/Chicago`). An explicit expiry overrides `SESSION_EXPIRE_AT_BROWSER_CLOSE` (off) and is never longer than `SESSION_COOKIE_AGE` (two weeks, unchanged). Ask Attnd's internal requests never renew. Tests: `console/tests_session_expiry.py`.
- **Hosts, passwords, headers, keys** (stage G): `ALLOWED_HOSTS` is only our own hostnames (`SITE_URL`'s host, + `www`
  for attnd.app, the Studio sites host; `ALLOWED_HOSTS_EXTRA` adds more), never `.herokuapp.com`. Passwords hash with
  **scrypt** first (old PBKDF2 hashes still work and are upgraded at sign-in). Every page but Studio's sites sends
  `Permissions-Policy` (`PERMISSIONS_POLICY`; camera, microphone, payment, USB off; geolocation self). `SECRET_KEY`
  rotation: set the new key and put the old one in `SECRET_KEY_FALLBACKS` for two weeks (SETUP.md). Ask Attnd:
  `agent_start_user` limits requests per person (30 / 10 min), chat buttons' quiet runs `agent_quiet_runs`, and
  attachments are checked by their first bytes (PDF, PNG, JPEG, WebP, GIF, HEIC, UTF-8 text), not their name.
- **Sign-in required by default** (stage F2): Django's `LoginRequiredMiddleware`; public views are marked with
  `attnd.public.public()` / `public_include()` (the API, join and shared-plan links, the home page, sign-in, sign-up,
  password reset, passkey endpoints, well-known files, health, CSP reports, Studio's sites) and
  `attnd/tests_public.py` lists every one of them.
- **Search engines**: off production (`SITE_URL` not `https://attnd.app`: dev.attnd.app and
  dev.attnd.site) `attnd.middleware.NoIndexMiddleware` (first in MIDDLEWARE) answers robots.txt with `Disallow: /` (with
  `JOURNEY_CI_KEY` set, dev only, `AttndBot` may also read `/journey/site/`: the customer journey's import,
  [`system/journey.md`](../system/journey.md)) and sends `X-Robots-Tag: noindex, nofollow` on everything. Self-canonicals on the home page, privacy and join / shared
  plan pages (`SITE_URL`-based, no query); join pages of events that aren't published + listed + paid (test, showcase,
  demo, shared plans) say `noindex`; `sitemap.xml` lists the static pages and those events' join pages
  (`home/sitemaps.py`: at most 5,000 events, the newest; cached an hour per process); the sites host has its own `sitemap.xml` of published sites and each site page a canonical
  to its address. `public/llms.txt` says what Attnd is; the home page's JSON-LD has Organization (+ `sameAs` from
  `SOCIAL_PROFILES`), WebSite and SoftwareApplication. One host: `WwwRedirectMiddleware` 301s www.attnd.app to
  https://attnd.app (same path and query) except `/.well-known/` (the AASA must not redirect), and 302s page visits on
  Azure's own address (`…azurewebsites.net`) to `SITE_URL` except `/health/`; http → https is
  `SECURE_SSL_REDIRECT`. Old app links `/download/`, `/app/`, `/get/` → App Store / Google Play / the home page's app
  section (302, by device). Tests: `home/tests_seo.py`. **IndexNow** (`attnd/indexnow.py`, production only with
  `INDEXNOW_KEY`): a listed event's join page (published content, listed / unlisted) and a Studio site's address
  (published, unpublished, taken down) are queued in the database cache and sent by `run_scheduled_tasks` as one POST
  per host (`api.indexnow.org`); the key file `/<key>.txt` on attnd.app (`indexnow_key`) and the sites host
  (`studio.middleware`); counters on Diagnostics → Endpoints. Tests: `attnd/tests_indexnow.py`.
- **Admin** lives at `ADMIN_URL_PATH` (default `manage-attnd/`); `/admin/` is a 404. Link to it with `{% url 'admin:index' %}`.

## Rough location and the geo-block monitor

- **Rough location** (`attnd/geoip.py`): the free DB-IP Lite "IP to City" file (CC BY 4.0, no account; credit "IP
  geolocation and network owners by DB-IP" with a link to db-ip.com on the privacy page and Platform → Geo block), read locally by a
  standard-library MaxMind DB reader; no request leaves per visitor. `place(ip)` = city, region, country (ISO);
  nothing for private, reserved or unknown addresses; an in-process LRU cache of 20,000 addresses. Only that place is
  stored (on a visitor journey), never the IP. **Network owner**: the DB-IP "IP to ASN Lite" file (same licence and
  credit) gives `network(ip)` = the autonomous system number and its owner's name (`GEOIP_ASN_PATH`, default
  `var/geoip/dbip-asn-lite.mmdb`), stored on a visitor journey for its bot score ([platform-and-billing.md](platform-and-billing.md)
  → Bot score). **The files**: `bin/post_compile` (the Python buildpack's hook) downloads this month's
  `dbip-city-lite-YYYY-MM.mmdb.gz` and `dbip-asn-lite-YYYY-MM.mmdb.gz` (else last month's) from `download.db-ip.com`
  into `var/geoip/` in the slug on every deploy and never fails the build (no file = no answer). A process on a Heroku
  dyno (`DYNO` set) whose file is from an earlier month downloads the new one in a thread (to `GEOIP_REFRESH_DIR`, default the
  temp directory) and swaps it in, so a month without a deploy still refreshes; `manage.py update_geoip [--month
  YYYY-MM] [--only city|asn [--to PATH]]` does it by hand (locally: then set `GEOIP_PATH` / `GEOIP_ASN_PATH`). The sandbox proxy of Claude Code cloud
  sessions refuses `download.db-ip.com`; Heroku reaches it.
- **Geo-block monitor** (`platform_admin/geo_block.py`, `GeoBlockMiddleware` after `VisitMiddleware`):
  `GEO_BLOCK_MODE` `off` / `monitor` (unset: `monitor` on dev, `off` elsewhere; `enforce` isn't built and counts like
  `monitor`). In monitor mode a request whose country is known and not the US is **counted, never refused**: per UTC
  day, country and route (the URL pattern, `diagnostics.middleware.path_template`), with first and last seen
  (`GeoBlockDay`, 90 days), in memory and written by a daemon thread every 60 s as one upsert (at most 2,000 keys
  pending), so the hot path is a cached lookup and a dict update. Never counted: the Stripe webhook, Mailgun callbacks,
  `/mcp`, `/oauth/`, `/.well-known/` (App Clip and app links), the health check, attestation, the deploy hook,
  static files, CSP reports, and search crawlers by user agent (Googlebot, Bingbot, Applebot, DuckDuckBot, …; by user
  agent only: enforcing would need a reverse-DNS check, since a user agent is easy to fake). Platform → Geo block and
  the `geo_block` read show it. Pending ([decisions.md](../decisions.md)): about a week of data, then in-app
  enforcing or Cloudflare. Tests: `attnd/tests_geoip.py`, `platform_admin/tests_geo_block.py`.
