"""Outgoing email helpers."""
import logging
import re
import uuid

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.smtp import EmailBackend

from attnd import staff_alerts as _staff_alerts

logger = logging.getLogger(__name__)


def email_enabled():
    """True when real email can be sent (SMTP credentials configured)."""
    return bool(settings.EMAIL_ENABLED)


def site_url(path=''):
    """Absolute URL on this deployment, for links in emails."""
    return settings.SITE_URL + path


def allowed(address, allow_list):
    address = address.strip().lower()
    if '<' in address:
        address = address.rsplit('<', 1)[1].rstrip('>')
    return any(address == entry or (entry.startswith('@') and address.endswith(entry)) for entry in allow_list)


def only_allowed(email_messages):
    """The messages that may go out. With EMAIL_ALLOWED_RECIPIENTS set only those addresses (or @domains) get mail;
    other recipients are logged and dropped, so a dev deployment never emails real people."""
    allow_list = settings.EMAIL_ALLOWED_RECIPIENTS
    if not allow_list:
        return email_messages
    kept = []
    for message in email_messages:
        for field in ('to', 'cc', 'bcc'):
            addresses = getattr(message, field)
            ok = [a for a in addresses if allowed(a, allow_list)]
            dropped = [a for a in addresses if a not in ok]
            if dropped:
                logger.info('Not emailing %s (not in EMAIL_ALLOWED_RECIPIENTS): %s', dropped, message.subject)
            setattr(message, field, ok)
        if message.recipients():
            kept.append(message)
    return kept


class AllowListSMTPBackend(EmailBackend):
    """SMTP for the allowed recipients (Mailgun)."""

    def send_messages(self, email_messages):
        kept = only_allowed(email_messages)
        return super().send_messages(kept) if kept else 0


class AzureEmailBackend(BaseEmailBackend):
    """Azure Communication Services for the allowed recipients (attnd/azure.py)."""

    def send_messages(self, email_messages):
        from attnd import azure
        sent = 0
        for message in only_allowed(email_messages):
            try:
                azure.send_email(message)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
                logger.exception('Azure refused an email')
        return sent


# ---------------------------------------------------------------------------
# Every email the platform sends (batch 7 Track B): one branded HTML template + a plain-text alternative, a log row
# per recipient (platform_admin.EmailLog: never the body), and one-click unsubscribe (RFC 8058) for optional kinds.
# ---------------------------------------------------------------------------



OPTIONAL, TRANSACTIONAL, SECURITY, INTERNAL = 'optional', 'transactional', 'security', 'internal'

# kind → (label, category). Optional kinds are the ones a person turns off in Account (ConsolePreference.notify)
# or with the email's unsubscribe link; the others always go out.
KINDS = {
    'import_done': ('An AI import finished', OPTIONAL),
    'review_waiting': ('Website changes are waiting for review', OPTIONAL),
    'notification_sent': ('A scheduled notification went out', OPTIONAL),
    'ai_credit': ('AI credit warnings (80% and 100% of the month)', OPTIONAL),
    'site_form_entry': ('New entries in your website’s forms', OPTIONAL),
    'invite': ('Team invitation', TRANSACTIONAL),
    'receipt': ('Receipts and invoices', TRANSACTIONAL),
    'claim_approved': ('Event claim approved', TRANSACTIONAL),
    'site_review': ('Website review result', TRANSACTIONAL),
    'password_reset': ('Password reset', SECURITY),
    'sign_in_code': ('Sign-in code', SECURITY),
    'email_confirm': ('Email confirmation code', SECURITY),
    'new_sign_in': ('New sign-in alert', SECURITY),
    'upgrade_request': ('Upgrade request (to the Attnd team)', INTERNAL),
    'claim_request': ('Event claim (to the Attnd team)', INTERNAL),
    'contact': ('Help request (to the Attnd team)', INTERNAL),
    'platform_alert': ('Platform alert (to the Attnd team)', INTERNAL),
    'alert_summary': ('Several staff alerts in one email', INTERNAL),
    'error_alert': ('Error alert: new, reopened or spiking errors (to the Attnd team)', INTERNAL),
}
# Every other staff alert kind (attnd/staff_alerts.py) has its own internal mail kind, named there.
KINDS.update({k.mail_kind: (f'Staff alert: {k.label}', INTERNAL) for k in _staff_alerts.KINDS.values()
              if k.mail_kind not in KINDS})
_ALERT_KINDS = {'alert_summary', *(k.mail_kind for k in _staff_alerts.KINDS.values())}
OPTIONAL_KINDS = {k: label for k, (label, cat) in KINDS.items() if cat == OPTIONAL}
UNSUBSCRIBE_SALT = 'attnd.email.unsubscribe'
_CODE = re.compile(r'(?<![\w-])\d{6}(?![\w-])')  # a sign-in code, not part of an id such as ATTND-ERR-DEV-1-123456


def is_optional(kind):
    return KINDS.get(kind, ('', TRANSACTIONAL))[1] == OPTIONAL


def quiet():
    """Dev sends only what somebody asked for (EMAIL_QUIET): codes, resets, invitations, receipts."""
    from attnd import environment
    return settings.EMAIL_QUIET if settings.EMAIL_QUIET is not None else environment.is_dev()


def _unasked(kind):
    return kind == 'new_sign_in' or KINDS.get(kind, ('', TRANSACTIONAL))[1] in (OPTIONAL, INTERNAL)


def wants(user, kind):
    """Optional kinds are on unless the person turned them off; every other kind always goes out."""
    if not is_optional(kind):
        return True
    from console.models import ConsolePreference
    pref = ConsolePreference.objects.filter(user=user).values_list('notify', flat=True).first()
    return (pref or {}).get(kind, True)


def unsubscribe_token(user, kind):
    from django.core import signing
    return signing.dumps({'u': user.pk, 'k': kind}, salt=UNSUBSCRIBE_SALT, compress=True)


def read_unsubscribe_token(token):
    """(user, kind) or (None, None) for a bad token or a kind that can't be unsubscribed."""
    from django.contrib.auth.models import User
    from django.core import signing
    try:
        data = signing.loads(token, salt=UNSUBSCRIBE_SALT)
    except signing.BadSignature:  # Not logged: a bad or tampered unsubscribe link; the page says so
        return None, None
    kind = data.get('k') if isinstance(data, dict) else None
    if not is_optional(kind):
        return None, None
    return User.objects.filter(pk=data.get('u'), is_active=True).first(), kind


def set_wanted(user, kind, on):
    from console.models import ConsolePreference
    pref, _ = ConsolePreference.objects.get_or_create(user=user)
    notify = dict(pref.notify or {})
    notify[kind] = bool(on)
    pref.notify = notify
    pref.save(update_fields=['notify', 'updated_at'])


class _nothing:
    def __enter__(self):
        return {}

    def __exit__(self, *exc):
        return False


def _address(value):
    value = value.strip()
    return value.rsplit('<', 1)[1].rstrip('>').strip() if '<' in value else value


def render(kind, subject, *, heading=None, paragraphs=(), code=None, details=(), button=None, after=(),
           unsubscribe_url=None):
    """(text, html) of one email from its parts; both from the same template set (templates/emails/)."""
    from django.template.loader import render_to_string
    label, category = KINDS.get(kind, ('', TRANSACTIONAL))
    context = {
        'subject': subject, 'heading': heading or subject, 'paragraphs': [p for p in paragraphs if p],
        'code': code, 'details': list(details), 'button': button, 'after': [p for p in after if p],
        'kind_label': label, 'category': category, 'unsubscribe_url': unsubscribe_url,
        'preferences_url': site_url('/console/account/#emails') if category == OPTIONAL else None,
        'site_url': settings.SITE_URL, 'logo_url': site_url('/icon-96.png'),
        'legal_name': settings.LEGAL_NAME, 'legal_address': settings.LEGAL_ADDRESS,
    }
    text = render_to_string('emails/message.txt', context).strip() + '\n'
    html = render_to_string('emails/message.html', context)
    return text, html


def _log(kind, to, subject, status, message_id='', error='', user=None):
    try:
        from platform_admin.models import EmailLog
        EmailLog.objects.create(kind=kind, to=_address(to)[:254], subject=_CODE.sub('••••••', subject)[:200],
                                status=status, message_id=message_id.strip('<>')[:250], error=error[:300],
                                user=user if getattr(user, 'pk', None) else None)
    except Exception:  # logging never stops an email
        logger.exception('Could not log the email')


def send(kind, to, subject, *, heading=None, paragraphs=(), code=None, details=(), button=None, after=(),
         reply_to=None, attachments=(), from_email=None, fail_silently=True):
    """Send one kind of email to `to` (addresses). Optional kinds go one message per person (their own unsubscribe
    link, List-Unsubscribe + List-Unsubscribe-Post) and only to people who want them; the others go as one message.
    Every recipient gets an EmailLog row (sent / failed / blocked / logged / skipped / waiting). Returns how many were
    sent, counting those a busy mail service gets later (platform_admin/outbox.py)."""
    from django.contrib.auth.models import User
    from django.core.mail import EmailMultiAlternatives
    to = [a for a in dict.fromkeys(a.strip() for a in to if a and a.strip())]
    if not to:
        return 0
    if quiet() and _unasked(kind):
        for address in to:
            _log(kind, address, subject, 'skipped', error='this server only sends what somebody asked for')
        return 0
    allow_list = settings.EMAIL_ALLOWED_RECIPIENTS
    blocked = [a for a in to if allow_list and not allowed(a, allow_list)]
    for address in blocked:
        _log(kind, address, subject, 'blocked')
    if blocked:
        from diagnostics import log
        log.info('mail.sent', f'{kind} email blocked (allow list)', kind=kind, status='blocked', recipients=len(blocked))
    to = [a for a in to if a not in blocked]
    status = 'sent' if email_enabled() else 'logged'
    category = KINDS.get(kind, ('', TRANSACTIONAL))[1]
    from platform_admin import outbox
    if to:
        outbox.replace_older(kind, to)
    domain = _address(from_email or settings.DEFAULT_FROM_EMAIL).rsplit('@', 1)[-1] or 'attnd.app'

    def one(recipients, user=None):
        headers, unsubscribe_url = {}, None
        if user is not None and is_optional(kind):
            unsubscribe_url = site_url(f'/email/unsubscribe/{unsubscribe_token(user, kind)}/')
            headers['List-Unsubscribe'] = f'<{unsubscribe_url}>'
            headers['List-Unsubscribe-Post'] = 'List-Unsubscribe=One-Click'
        message_id = f'<{uuid.uuid4()}@{domain}>'
        headers['Message-ID'] = message_id
        headers['X-Attnd-Kind'] = kind
        text, html = render(kind, subject, heading=heading, paragraphs=paragraphs, code=code, details=details,
                            button=button, after=after, unsubscribe_url=unsubscribe_url)
        message = EmailMultiAlternatives(subject, text, from_email, recipients, reply_to=reply_to, headers=headers)
        message.attach_alternative(html, 'text/html')
        for name, content, mimetype in attachments:
            message.attach(name, content, mimetype)
        from diagnostics import log

        def kept(error=None):
            # A staff alert isn't kept here: it waits in the alert log for the next combined email.
            if kind in _ALERT_KINDS or not outbox.keep(kind, category, message, error):
                return False
            for address in recipients:
                _log(kind, address, subject, 'waiting', message_id, type(error).__name__ if error else '', user)
            log.info('mail.sent', f'{kind} email waits', kind=kind, status='waiting', recipients=len(recipients))
            return True
        if category == OPTIONAL and outbox.refused_lately() and kept():
            return len(recipients)
        try:
            with log.span('mailgun', 'smtp.send', kind=kind) if email_enabled() else _nothing():
                message.send(fail_silently=False)
        except Exception as error:
            if kept(error):
                return len(recipients)
            later = outbox.wait_seconds(error)
            if later is not None:
                outbox.note_refusal(error, later)
            for address in recipients:
                _log(kind, address, subject, 'failed', message_id, type(error).__name__, user)
            log.warning('mail.sent', f'{kind} email failed', kind=kind, status='failed', recipients=len(recipients))
            if not fail_silently:
                raise
            if later is None:  # a busy mail service is no fault of ours: the warning above is enough
                logger.exception('Email (%s) failed', kind)
            return 0
        for address in recipients:
            _log(kind, address, subject, status, message_id, '', user)
        log.info('mail.sent', f'{kind} email {status}', kind=kind, status=status, recipients=len(recipients))
        return len(recipients)

    if not is_optional(kind):
        return one(to) if to else 0
    sent = 0
    for address in to:
        user = User.objects.filter(email__iexact=_address(address), is_active=True).first()
        if user is not None and not wants(user, kind):
            _log(kind, address, subject, 'skipped', user=user)
            continue
        sent += one([address], user)
    return sent


def rebuild(data):
    """The message platform_admin/outbox.py kept for another try, with the same Message-ID."""
    from django.core.mail import EmailMultiAlternatives
    message = EmailMultiAlternatives(data['subject'], data['text'], data['from'], data['to'],
                                     reply_to=data['reply_to'], headers=data['headers'])
    for html in data['html']:
        message.attach_alternative(html, 'text/html')
    for name, content, mimetype in data['files']:
        message.attach(name, content, mimetype)
    return message


def admin_emails():
    from attnd.recipients import admin_emails as emails
    return emails()
