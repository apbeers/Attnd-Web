---
kind: reference
summary: The one mail.send, email kinds and unsubscribe, the Emails log and Mailgun webhook.
read-when: sending a new email or changing email templates
owns:
  - "console/mail.py"
  - "templates/emails/**"
  - "platform_admin/views_email.py"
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
  reset, sign-in codes, email confirmation codes, new sign-in) and **internal** (to `ADMINS`: upgrade requests, claims, help requests, platform
  alerts) can't be unsubscribed. A new email = a kind in `KINDS` + `mail.send`.
- **Emails log** (`platform_admin.EmailLog`, Platform sub-tab **Emails**, `platform_admin.view_emaillog` = Staff): one
  row per recipient (to, kind, subject with 6-digit codes masked, status sent / logged / blocked (allow list) / skipped
  (turned off) / failed, Mailgun's later events); **never the body**. Kept `EMAIL_LOG_DAYS` (90), purged by
  `run_scheduled_tasks`. `EMAIL_ALLOWED_RECIPIENTS` still applies (blocked rows are logged; the SMTP backend still
  drops them too). **Mailgun webhook** `POST /email/mailgun/` (HMAC of timestamp + token with
  `MAILGUN_WEBHOOK_SIGNING_KEY`, ≤ 15 min old; 404 without the key, 406 on a bad signature): delivered → delivered,
  failed → bounced (permanent) / delayed, complained, unsubscribed (also turns that kind off). Our own `Message-ID`
  joins them. The Architecture page's Mailgun status reads the log (24 h sent vs failed / bounced).
