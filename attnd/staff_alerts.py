"""Staff alerts (docs/web/emails.md → Staff alerts): internal emails about something that just happened, each naming
the exact record with a reference id and linking to it on a staff-only page, so a person or Duet reading the email
can find it at once.

    KINDS['error'] = Kind(...)                    one entry per alert kind (below): label, permission, mail kind, prefix
    reference('error', 42, 918273)                'ATTND-ERR-DEV-42-918273'  (ATTND-<PREFIX>-<ENV>-<ids…>)
    parse('… [attnd-err-dev-42-918273]')         {'kind': 'error', 'env': 'dev', 'ids': [42, 918273], 'ref': …}
    recipients('error')                           the kind's permission holders (else ADMIN_EMAILS) + STAFF_ALERT_EMAILS
    send('error', ref, subject, summary, link, context=[('Request', 'req-…')], after=[…])

- **On / off**: every kind is on unless named in `STAFF_ALERTS_OFF` (comma-separated kinds, one setting for all).
- **Recipients**: everyone with the kind's permission (attnd.recipients.with_perm; ADMIN_EMAILS when nobody has it)
  plus every address in `STAFF_ALERT_EMAILS` (the owner's business mailbox, read by Duet), each address once.
- **The email**: one internal `mail.send` per recipient (a refused address never blocks the others) of the kind's mail kind (the Emails log shows it), the reference at the end
  of the subject and first in the details, the link as the button (an absolute URL on this server: `mail.site_url`).
- **A new kind**: add a `Kind` to KINDS (its mail kind in console.mail.KINDS, a reference prefix of capital letters
  that no other kind uses), call `send` where the thing happens, make its page read `?ref=` (parse with `kind=`).
"""
import re
from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class Kind:
    label: str       # what it is about, for docs and listings
    permission: str  # 'app_label.codename' of the people who get it
    mail_kind: str   # console.mail.KINDS key (internal)
    prefix: str      # the reference's second part: ATTND-<prefix>-…


KINDS = {
    'error': Kind('New, reopened or spiking errors (diagnostics.errors)', 'diagnostics.receive_alerts', 'error_alert',
                  'ERR'),
}
HEROKU_APPS = {'prod': 'attnd-web', 'dev': 'attnd-dev'}
_REF = re.compile(r'\bATTND-([A-Z]{2,8})-(?:(PROD|DEV)-)?(\d{1,15}(?:-\d{1,15})*)\b', re.IGNORECASE)


def env():
    """This server's env: prod on https://attnd.app, else dev."""
    return 'prod' if settings.SITE_URL.rstrip('/') == 'https://attnd.app' else 'dev'


def reference(kind, *ids, env_name=None):
    """ATTND-<PREFIX>-<ENV>-<id>[-<id>…]; ids that are None or empty are left out."""
    parts = ['ATTND', KINDS[kind].prefix, (env_name or env()).upper(), *(str(i) for i in ids if i not in (None, ''))]
    return '-'.join(parts)


def parse(text, kind=None):
    """{'kind', 'env', 'ids', 'ref'} of the first reference in `text` (of `kind` when given; case-insensitive; the env
    is optional and None when absent), else None."""
    prefixes = {k.prefix: name for name, k in KINDS.items()}
    for match in _REF.finditer(str(text or '')):
        prefix, env_name, ids = match.groups()
        name = prefixes.get(prefix.upper())
        if name is None or (kind and name != kind):
            continue
        return {'kind': name, 'env': env_name.lower() if env_name else None,
                'ids': [int(i) for i in ids.split('-')], 'ref': match.group(0).upper()}
    return None


def enabled(kind):
    return kind in KINDS and kind not in getattr(settings, 'STAFF_ALERTS_OFF', [])


def recipients(kind):
    """The kind's permission holders (else ADMIN_EMAILS) plus STAFF_ALERT_EMAILS, each address once."""
    from attnd.recipients import with_perm
    out = {}
    for address in [*with_perm(KINDS[kind].permission), *getattr(settings, 'STAFF_ALERT_EMAILS', [])]:
        if address and address.strip():
            out.setdefault(address.strip().lower(), address.strip())
    return list(out.values())


def send(kind, ref, subject, summary, link, *, context=(), after=(), heading=None, link_label='Open it in Attnd'):
    """Email one staff alert. `summary`: paragraphs; `link`: a path or an absolute URL on this server; `context`:
    (label, value) pairs shown under the reference (empty values left out). Returns how many were sent (0 when the
    kind is off or nobody gets it)."""
    from console import mail
    if not enabled(kind):
        return 0
    to = recipients(kind)
    if not to:
        return 0
    url = link if str(link).startswith(('http://', 'https://')) else mail.site_url(link)
    app = HEROKU_APPS.get(env(), '')
    details = [('Reference', ref), *[(k, v) for k, v in context if v not in (None, '')]]
    sent = 0
    for address in to:  # one message each: a recipient the mail server refuses (dev's sandbox) never blocks the others
        sent += mail.send(KINDS[kind].mail_kind, [address], f'{subject} [{ref}]', heading=heading or subject,
                          paragraphs=[summary] if isinstance(summary, str) else list(summary), details=details,
                          button={'label': link_label, 'url': url},
                          after=[*after, f'Reference {ref} is from Heroku app {app} ({settings.SITE_URL}).'])
    return sent
