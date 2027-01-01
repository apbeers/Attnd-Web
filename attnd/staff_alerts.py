"""Staff alerts (docs/web/emails.md → Staff alerts): internal emails about something that just happened, each naming
the exact record with a reference id and linking to it on a staff-only page, so a person or Duet reading the email
can find it at once.

    KINDS['claim'] = Kind(...)                    one entry per alert kind (below): label, permission, mail kind, prefix
    reference('error', 42, 918273)                'ATTND-ERR-DEV-42-918273'  (ATTND-<PREFIX>-<ENV>-<ids…>)
    parse('… [attnd-err-dev-42-918273]')         {'kind': 'error', 'env': 'dev', 'ids': [42, 918273], 'ref': …}
    recipients('error')                           the kind's permission holders (else ADMIN_EMAILS) + STAFF_ALERT_EMAILS
    send('claim', ref, subject, summary, link, context=[('Event', '…')], after=[…], key=ref)

- **On / off**: every kind is on unless switched off on Platform → Staff alerts (PlatformSettings.staff_alerts_off,
  `off_kinds` below) or named in `STAFF_ALERTS_OFF` (comma-separated kinds, or `all`: the environment's override).
- **Once**: `key` (default: the reference) is claimed in the alert log (platform_admin.StaffAlert, unique) before
  anything is sent, so one happening is one email however often its code runs (a retried webhook, two dynos, a
  scheduler run that overlaps). A throttle is a key with its time bucket in it (`…:2026121114` = once that hour).
  `key=None` sends without claiming (error alerts throttle themselves) but still logs the alert.
- **Recipients**: everyone given the kind's permission (attnd.recipients.with_perm: not superusers for being one;
  ADMIN_EMAILS when nobody has it)
  plus every address in `STAFF_ALERT_EMAILS` (the owner's business mailbox, read by Duet), each address once.
- **When** (`Kind.when`): at once, in the next combined email, or in the morning's (platform_admin.alerts.send_waiting).
  Dev emails none of them (console.mail.quiet); its alert log has them.
- **The email**: one internal `mail.send` per recipient (a refused address never blocks the others) of the kind's mail
  kind (console.mail.KINDS has one per kind; the Emails log shows it), the reference at the end of the subject and
  first in the details, the link as the button (an absolute URL on this server: `mail.site_url`).
- **Never raises**: an alert never breaks what it reports on; a failure is logged (`error.caught`, where
  `staff_alerts.send`).
- **A new kind**: add a `Kind` to KINDS (a reference prefix of capital letters that no other kind uses; its mail kind
  is added to console.mail.KINDS from here unless it reuses one), call `send` where the thing happens, link to the
  record's staff page with `?ref=` (every Platform page shows the alert a `?ref=` names: platform_nav).

The alert log, the settings and the switches live in platform_admin (above this kit): it provides `off_kinds`,
`claim` and `logged` from its AppConfig.ready (attnd/hooks.py).
"""
import re
from dataclasses import dataclass

from django.conf import settings

from attnd.hooks import Provider


@dataclass(frozen=True)
class Kind:
    label: str       # what it is about, for docs and listings
    permission: str  # 'app_label.codename' of the people who get it
    mail_kind: str   # console.mail.KINDS key (internal)
    prefix: str      # the reference's second part: ATTND-<prefix>-…
    group: str = 'System'  # the Platform → Staff alerts heading it is listed under
    when: str = 'soon'  # when it is emailed: NOW, SOON or DAILY (below)


NOW = 'now'      # a customer waits or money is at risk: at once, while there is room (alerts.has_room)
SOON = 'soon'    # with whatever else happened: one combined email after ten minutes, at most one an hour
DAILY = 'daily'  # nothing to do about it: in the morning's email
ALERTS = 'platform_admin.receive_staff_alerts'  # the Platform admins role (attnd.permissions)
GROUPS = ('Customers', 'Money', 'Sales', 'Visitors', 'System', 'Security', 'Summaries')

KINDS = {
    # Customers
    'claim': Kind('Event claim submitted (approve or decline)', 'prospects.receive_claims', 'claim_request', 'CLM',
                  'Customers', when=NOW),
    'upgrade': Kind('Upgrade, publish or remove-the-limit request waiting', 'platform_admin.receive_upgrade_requests',
                    'upgrade_request', 'UPG', 'Customers', when=NOW),
    'publish_review': Kind("Studio website held for review before it goes live (approve or reject)",
                           'studio.review_site', 'staff_publish_review', 'PUB', 'Customers', when=NOW),
    'signup': Kind('New organizer sign-up', ALERTS, 'staff_signup', 'SGN', 'Customers'),
    'new_event': Kind('An organizer (not staff) created or imported an event', ALERTS, 'staff_new_event', 'EVT',
                      'Customers'),
    'support': Kind('Support message ("Talk to a person")', 'agent.receive_support_messages', 'contact', 'SUP',
                    'Customers', when=NOW),
    'answer_report': Kind('An attendee reported an Ask Attnd answer (at most one an hour per event)', ALERTS,
                          'staff_answer_report', 'AIR', 'Customers', when=DAILY),
    # Money
    'payment': Kind('Payment received (Stripe)', ALERTS, 'staff_payment', 'PAY', 'Money', when=NOW),
    'payment_failed': Kind('Payment failed or Checkout expired', ALERTS, 'staff_payment_failed', 'PFL', 'Money',
                           when=NOW),
    'refund': Kind('Refund issued (from Attnd or the Stripe dashboard)', ALERTS, 'staff_refund', 'RFD', 'Money',
                   when=DAILY),
    'dispute': Kind('Dispute or chargeback opened', ALERTS, 'staff_dispute', 'DSP', 'Money', when=NOW),
    'stripe_webhook': Kind('Stripe webhook failing (at most one an hour)', ALERTS, 'staff_stripe_webhook', 'WHK',
                           'Money'),
    # Sales
    'pitch': Kind('A prospect opened their pitch page or test event (once a day per prospect)', ALERTS, 'staff_pitch',
                  'PCH', 'Sales', when=DAILY),
    # Visitors
    'visitor_digest': Kind("Yesterday's real visitors: attnd.app, Studio sites, App Clip and instant app opens",
                           ALERTS, 'staff_visitor_digest', 'VDG', 'Visitors'),
    'visitor': Kind("A new visitor's first visit (once a day per visitor)", ALERTS, 'staff_visitor', 'VIS',
                    'Visitors', when=DAILY),
    # System
    'error': Kind('New, reopened or spiking errors (diagnostics.errors)', 'diagnostics.receive_alerts', 'error_alert',
                  'ERR'),
    'job_failed': Kind('Background job failed (at most one an hour per kind of job)', ALERTS, 'staff_job_failed',
                       'JOB'),
    'ai_spend': Kind("AI spend passed the day's alert amount", 'credit.receive_spend_alerts', 'staff_ai_spend', 'AIS'),
    'google_quota': Kind('Google Maps quota reached or refused (once a day per API)', ALERTS, 'staff_google_quota',
                         'GQT'),
    'mail_bounce': Kind('Email bounced or marked as spam', ALERTS, 'staff_mail_bounce', 'MBN'),
    'unsubscribe': Kind('Unsubscribe or do-not-contact', ALERTS, 'staff_unsubscribe', 'UNS', when=DAILY),
    'deploy_failed': Kind('Deploy failed', ALERTS, 'staff_deploy_failed', 'DPL'),
    # Security
    'staff_sign_in': Kind('Staff sign-in from a new device', ALERTS, 'staff_sign_in', 'SSI', 'Security'),
    'mcp_connect': Kind('New MCP / OAuth connection authorized', ALERTS, 'staff_mcp_connect', 'MCP', 'Security'),
    # Summaries
    'weekly': Kind('Weekly business summary (Mondays)', ALERTS, 'staff_weekly', 'WKS', 'Summaries'),
    'unpaid_started': Kind('A published event started without its organizer paying', ALERTS, 'staff_unpaid_started',
                           'UNP', 'Summaries', when=DAILY),
}
HEROKU_APPS = {'prod': 'attnd-web', 'dev': 'attnd-dev'}
_REF = re.compile(r'\bATTND-([A-Z]{2,8})-(?:(PROD|DEV)-)?(\d{1,15}(?:-\d{1,15})*)\b', re.IGNORECASE)
TEST_DOMAINS = ('example.com', 'example.org', 'example.net', 'attnd.test')

# Provided by platform_admin (its AppConfig.ready): the switches and the alert log.
off_kinds = Provider('attnd.staff_alerts.off_kinds')  # () → set of kinds switched off on Platform → Staff alerts
claim = Provider('attnd.staff_alerts.claim')  # (kind, ref, key, subject) → the log row, or None when key was taken
logged = Provider('attnd.staff_alerts.logged')  # (row, summary, context, link, sent, wait) → stores it; wait: for a combined email
has_room = Provider('attnd.staff_alerts.has_room')  # () → whether another alert may go out by itself now


def time_zone():
    """The owner's time zone (STAFF_ALERT_TIME_ZONE, default America/Los_Angeles): days of the daily limits, digests."""
    from zoneinfo import ZoneInfo
    return ZoneInfo(getattr(settings, 'STAFF_ALERT_TIME_ZONE', '') or 'America/Los_Angeles')


def today():
    from django.utils import timezone
    return timezone.localtime(timezone.now(), time_zone()).date()


def env():
    """This server's env: prod on production (attnd.environment), else dev."""
    from attnd import environment
    return 'prod' if environment.is_production() else 'dev'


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


def env_off():
    """Kinds STAFF_ALERTS_OFF turns off (`all` / `*`: every kind)."""
    names = {k.strip().lower() for k in getattr(settings, 'STAFF_ALERTS_OFF', []) if k.strip()}
    return set(KINDS) if names & {'all', '*'} else names


def enabled(kind):
    """On unless STAFF_ALERTS_OFF (the environment's override) or Platform → Staff alerts switched it off."""
    if kind not in KINDS or kind in env_off():
        return False
    try:
        return kind not in off_kinds()
    except Exception as exc:  # the settings row unreadable: the alert still goes (a missed alert is worse)
        from diagnostics import log
        log.caught(exc, 'server', where='staff_alerts.off_kinds', level='warning', detail=kind)
        return True


def recipients(kind):
    """The kind's permission holders (else ADMIN_EMAILS) plus STAFF_ALERT_EMAILS, each address once."""
    from attnd.recipients import with_perm
    out = {}
    for address in [*with_perm(KINDS[kind].permission), *getattr(settings, 'STAFF_ALERT_EMAILS', [])]:
        if address and address.strip():
            out.setdefault(address.strip().lower(), address.strip())
    return list(out.values())


def is_test_email(email):
    """A test or CI address (example.com and friends, the customer journey's `journey-…@`): never a customer alert."""
    email = (email or '').strip().lower()
    domain = email.rsplit('@', 1)[-1]
    return (not email or domain in TEST_DOMAINS or domain.endswith(tuple('.' + d for d in TEST_DOMAINS))
            or domain.endswith(('.test', '.invalid')) or email.startswith('journey-'))


def is_ci_email(email):
    """The customer journey's accounts (`journey-<run>-<role>@…`, docs/system/journey.md): never alerted, even for
    requests that are alerted whoever makes them (claims, upgrades, support)."""
    return (email or '').strip().lower().startswith('journey-')


def is_staff(user):
    """Signed-in staff (the Staff role, is_staff, superusers): their own doings are never customer alerts."""
    return bool(user is not None and getattr(user, 'is_authenticated', False) and (
        user.is_staff or user.is_superuser or user.has_perm('platform_admin.view_platformsettings')))


def is_customer(user):
    """A real organizer account: not staff, not a test address."""
    return user is not None and not is_staff(user) and not is_test_email(getattr(user, 'email', ''))


def send(kind, ref, subject, summary, link, *, context=(), after=(), heading=None, link_label='Open it in Attnd',
         key='', reply_to=None):
    """Email one staff alert. `summary`: paragraphs; `link`: a path or an absolute URL on this server; `context`:
    (label, value) pairs shown under the reference (empty values left out); `key`: sent once per key (default the
    reference; None: no claim). Returns how many were sent at once (0 also when it waits for a combined email,
    the kind is off, nobody gets it or the key was already used). Never raises."""
    try:
        return _send(kind, ref, subject, summary, link, context=context, after=after, heading=heading,
                     link_label=link_label, key=ref if key == '' else key, reply_to=reply_to)
    except Exception as exc:
        from diagnostics import log
        log.caught(exc, 'server', where='staff_alerts.send', level='warning', detail=kind)
        return 0


def send_on_commit(*args, **kwargs):
    """`send` once the current transaction commits (at once outside one): a rolled-back change emails nobody."""
    from django.db import transaction
    transaction.on_commit(lambda: send(*args, **kwargs))


def _send(kind, ref, subject, summary, link, *, context, after, heading, link_label, key, reply_to):
    from console import mail
    if not enabled(kind):
        return 0
    to = recipients(kind)
    if not to:
        return 0
    row = claim(kind, ref, key, subject)
    if row is None:
        return 0  # this happening was already emailed (or is being emailed by another process)
    url = link if str(link).startswith(('http://', 'https://')) else mail.site_url(link)
    paragraphs = [summary] if isinstance(summary, str) else list(summary)
    context = [(k, str(v)) for k, v in context if v not in (None, '')]
    if mail.quiet():  # dev: on Platform → Staff alerts only
        logged(row, paragraphs, context, url, 0)
        return 0
    sent = 0
    if not settings.STAFF_ALERTS_COMBINE or (KINDS[kind].when == NOW and has_room()):
        sent = email(kind, to, ref, subject, paragraphs, context, url, after=after, heading=heading,
                     link_label=link_label, reply_to=reply_to)
    logged(row, paragraphs, context, url, sent, wait=settings.STAFF_ALERTS_COMBINE and not sent)
    return sent


def email(kind, to, ref, subject, paragraphs, context, url, *, after=(), heading=None, link_label='Open it in Attnd',
          reply_to=None):
    """One alert as an email of its own. Returns how many were sent."""
    from console import mail
    app = HEROKU_APPS.get(env(), '')
    sent = 0
    for address in to:  # one message each: a recipient the mail server refuses never blocks the others
        sent += mail.send(KINDS[kind].mail_kind, [address], f'{subject} [{ref}]', heading=heading or subject,
                          paragraphs=paragraphs, details=[('Reference', ref), *context],
                          button={'label': link_label, 'url': url},
                          after=[*after, f'Reference {ref} is from Heroku app {app} ({settings.SITE_URL}).'],
                          reply_to=reply_to)
    return sent
