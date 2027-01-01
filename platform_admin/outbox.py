"""Emails that wait (docs/web/emails.md → Sending limits). Azure limits how many emails its whole subscription may send
and answers 429 over that. An email somebody needs is kept here and tried again; ones that can wait don't even ask
while Azure refuses, so that they never use up the room.

    keep(kind, message, recipients, error)   console.mail.send: a refused email stays for later (False: it can't)
    refused_lately()                         Azure refused an email in the last hour
    flush()                                  send what is due: the task worker every 30 s, the scheduler every 10 min

The content is stored encrypted (it may hold a sign-in code or a reset link) and deleted once sent or too old.
"""
import base64
import json
import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from attnd import azure

logger = logging.getLogger(__name__)
REFUSED = 'mail:refused_until'
PAUSE = timedelta(hours=1)  # the limit counts an hour
BACKOFF = (60, 120, 240, 600, 1200, 1800, 3600)  # seconds before each next try, when Azure names no time
LEASE = timedelta(minutes=5)  # a row being sent is nobody else's for this long
# How long an email is still worth sending. A code is useless after ten minutes: its sender must hear of the failure.
CODES = ('sign_in_code', 'email_confirm')
LIFE = {**dict.fromkeys(CODES, timedelta(minutes=10)), 'new_sign_in': timedelta(days=1)}
DEFAULT_LIFE = timedelta(days=2)
PRIORITY = {'security': 0, 'transactional': 1, 'optional': 2, 'internal': 3}


def wait_seconds(error, attempt=0):
    """Seconds until another try makes sense; None when the same email would be refused again."""
    backoff = BACKOFF[min(attempt, len(BACKOFF) - 1)]
    refusal = azure.refusal(error)
    if refusal is None:
        return backoff if isinstance(error, (ConnectionError, TimeoutError)) else None
    status, asked = refusal
    return max(backoff, min(asked, 3600)) if status in (0, 429) or status >= 500 else None


def note_refusal(error, seconds):
    """Remember a 429, so that emails that can wait stay out of the way."""
    if (azure.refusal(error) or (0,))[0] == 429:
        until = timezone.now() + timedelta(seconds=seconds)
        cache.set(REFUSED, until.isoformat(), PAUSE.total_seconds())
        return until
    return None


def refused_lately():
    return cache.get(REFUSED) is not None


def _fernet():
    from cryptography.fernet import Fernet
    from django.utils.crypto import salted_hmac
    return Fernet(base64.urlsafe_b64encode(salted_hmac('attnd.outbox', 'v1', algorithm='sha256').digest()))


def _seal(message):
    data = {'subject': message.subject, 'text': message.body, 'html': [a[0] for a in message.alternatives][:1],
            'from': message.from_email, 'to': message.to, 'reply_to': message.reply_to, 'headers': message.extra_headers,
            'files': [[name, base64.b64encode(content.encode() if isinstance(content, str) else content).decode(), kind]
                      for name, content, kind in message.attachments]}
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def _open(sealed):
    from console.mail import rebuild
    data = json.loads(_fernet().decrypt(sealed.encode()))
    data['files'] = [(name, base64.b64decode(content), kind) for name, content, kind in data['files']]
    return rebuild(data)


def _message_id(message):
    return message.extra_headers.get('Message-ID', '').strip('<>')[:250]


def keep(kind, category, message, error=None):
    """Keep an email for another try. `error`: what refused it; None when it waits without having asked. False when
    another try is no use: the error is final, or the email would be too late."""
    from platform_admin.models import WaitingEmail
    now = timezone.now()
    seconds = BACKOFF[3] if error is None else wait_seconds(error)
    if seconds is None:
        return False
    if error is not None:
        note_refusal(error, seconds)
    next_try, expires = now + timedelta(seconds=seconds), now + LIFE.get(kind, DEFAULT_LIFE)
    if next_try >= expires:
        return False
    WaitingEmail.objects.create(kind=kind, to=','.join(message.to)[:1000], priority=PRIORITY[category],
                                message_id=_message_id(message), sealed=_seal(message), next_try=next_try,
                                expires_at=expires, attempts=0 if error is None else 1)
    return True


def replace_older(kind, to):
    """A new code makes the one still waiting useless."""
    from platform_admin.models import WaitingEmail
    if kind in CODES:
        for row in WaitingEmail.objects.filter(kind=kind, to=','.join(to)[:1000]):
            _done(row, 'failed', 'replaced by a newer one')


def _done(row, status, error=''):
    from diagnostics import log
    from platform_admin.models import EmailLog
    people = EmailLog.objects.filter(message_id=row.message_id, status=EmailLog.WAITING).update(status=status,
                                                                                              error=error[:300])
    row.delete()
    (log.info if status == 'sent' else log.warning)('mail.sent', f'{row.kind} email {status} after waiting',
                                                    kind=row.kind, status=status, recipients=people)


def _claim(now):
    from platform_admin.models import WaitingEmail
    with transaction.atomic():
        row = (WaitingEmail.objects.select_for_update(skip_locked=True).filter(next_try__lte=now)
               .order_by('priority', 'created_at').first())
        if row is not None:
            row.attempts += 1
            row.next_try = now + LEASE
            row.save(update_fields=['attempts', 'next_try'])
    return row


def flush(limit=20):
    """Send what is due, the most urgent first. A refusal ends the round and moves everything due behind it."""
    from platform_admin.models import WaitingEmail
    sent = 0
    for _ in range(limit):
        now = timezone.now()
        row = _claim(now)
        if row is None:
            break
        if row.expires_at <= now:
            _done(row, 'failed', 'too late to send')
            continue
        try:
            _open(row.sealed).send(fail_silently=False)
        except Exception as error:
            seconds = wait_seconds(error, row.attempts)
            if seconds is None:
                logger.exception('A waiting email (%s) failed', row.kind)
                _done(row, 'failed', type(error).__name__)
                continue
            until = now + timedelta(seconds=seconds)
            WaitingEmail.objects.filter(pk=row.pk).update(next_try=until)
            if note_refusal(error, seconds):
                WaitingEmail.objects.filter(next_try__lt=until).update(next_try=until)
            logger.warning('A waiting email (%s) was refused again: %s', row.kind, type(error).__name__)
            break
        _done(row, 'sent')
        sent += 1
    return sent
