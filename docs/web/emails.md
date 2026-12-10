---
kind: reference
summary: The one mail.send, email kinds and unsubscribe, staff alerts (reference ids and links), the Emails log and Mailgun webhook.
read-when: sending a new email or changing email templates, or adding a staff alert
owns:
  - "console/mail.py"
  - "templates/emails/**"
  - "platform_admin/views_email.py"
  - "attnd/staff_alerts.py"
  - "attnd/recipients.py"
  - "attnd/tests_staff_alerts.py"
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
  row per recipient (to, kind, subject with 6-digit codes masked (not the digits of an id such as `ATTND-ERR-DEV-12-918273`), status sent / logged / blocked (allow list) / skipped
  (turned off) / failed, Mailgun's later events); **never the body**. Kept `EMAIL_LOG_DAYS` (90), purged by
  `run_scheduled_tasks`. `EMAIL_ALLOWED_RECIPIENTS` still applies (blocked rows are logged; the SMTP backend still
  drops them too). **Mailgun webhook** `POST /email/mailgun/` (HMAC of timestamp + token with
  `MAILGUN_WEBHOOK_SIGNING_KEY`, ≤ 15 min old; 404 without the key, 406 on a bad signature): delivered → delivered,
  failed → bounced (permanent) / delayed, complained, unsubscribed (also turns that kind off). Our own `Message-ID`
  joins them. The Architecture page's Mailgun status reads the log (24 h sent vs failed / bounced).

## Staff alerts (`attnd/staff_alerts.py`)

An internal email about something that just happened, naming the exact record so a person, or Duet reading the
owner's mailbox, finds it at once. Today: error alerts (kind `error`, [diagnostics](diagnostics.md) → Error groups and
alerts); claims, upgrade requests, payments and the other internal emails are meant to move onto it.

- **One sender**: `staff_alerts.send(kind, ref, subject, summary, link, context=[(label, value)], after=[…])` = an
  internal `mail.send` of the kind's mail kind per recipient (so the Emails log has it, and an address dev's Mailgun
  sandbox refuses doesn't fail the others): subject `<subject> [<ref>]`, the summary
  paragraphs, details `Reference: <ref>` then the context pairs (empty ones left out), the link as the button (a path
  becomes `SITE_URL` + path), and a last line naming the Heroku app the reference belongs to.
- **Kinds** (`staff_alerts.KINDS`): `Kind(label, permission, mail_kind, prefix)`; `error` = `diagnostics.receive_alerts`,
  `error_alert`, `ERR`.
- **References**: `ATTND-<PREFIX>-<ENV>-<id>[-<id>…]` (`reference(kind, *ids)`; ENV is the sending server's, PROD or
  DEV), e.g. `ATTND-ERR-DEV-42-918273`. `parse(text, kind=None)` finds one in any text (case-insensitive, env optional)
  → `{kind, env, ids, ref}`. Each kind's page takes `?ref=` and shows that record; its reads (`manage.py`, MCP) accept
  the reference too.
- **On / off**: one setting, `STAFF_ALERTS_OFF` (comma-separated kinds); every kind is on otherwise.
- **Recipients** (`recipients(kind)`): everyone with the kind's permission (`attnd.recipients.with_perm`; `ADMIN_EMAILS`
  when nobody has it) plus `STAFF_ALERT_EMAILS` (both apps: `andrew@attnd.app`), each address once (case-insensitive).
  On dev, `EMAIL_ALLOWED_RECIPIENTS` and the Mailgun sandbox's authorized recipients still apply.
- **A new kind**: a `Kind` in `KINDS` (a mail kind in `mail.KINDS`, a prefix no other kind uses), `send` where it
  happens, `?ref=` on its staff page. Tests: `attnd/tests_staff_alerts.py`.
