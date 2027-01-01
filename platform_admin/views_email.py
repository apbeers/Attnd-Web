"""Emails (batch 7 Track B): the staff Emails log (Platform sub-tab), the one-click unsubscribe page (RFC 8058) and
Mailgun's event webhook, which moves a log row on to delivered / delayed / bounced / marked as spam."""

import hashlib
import hmac
import json
import time

from django.conf import settings
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from agent.registry import agent_action
from attnd.permissions import requires
from attnd.public import public
from console import mail, paging
from platform_admin.models import EmailLog

@agent_action('platform_emails', 'The Emails log (staff): every email the platform sent, to whom, its kind, subject, '
              'status and Mailgun events (never the body).',
              help='Filter with ?kind=, ?status=, ?q= (address).',
              kind='read')
@requires('platform_admin.view_emaillog')
def emails(request):
    rows = EmailLog.objects.all()
    kind, status, q = request.GET.get('kind', ''), request.GET.get('status', ''), (request.GET.get('q') or '').strip()
    if kind in mail.KINDS:
        rows = rows.filter(kind=kind)
    if status in dict(EmailLog.STATUSES):
        rows = rows.filter(status=status)
    if q:
        rows = rows.filter(Q(to__icontains=q) | Q(subject__icontains=q))
    pager = paging.page(request, rows)  # the status and the rows are the email_log component (catalog_staff.py)
    return render(request, 'platform_admin/emails.html', {
        'rows': list(pager), 'pager': pager,
        'kinds': [{'key': k, 'label': label, 'category': cat} for k, (label, cat) in mail.KINDS.items()],
        'statuses': EmailLog.STATUSES, 'kind': kind, 'status': status, 'q': q,
        'retention_days': getattr(settings, 'EMAIL_LOG_DAYS', 90)})


@public
@csrf_exempt
def unsubscribe(request, token):
    """GET: a page that asks (link scanners never unsubscribe anyone). POST: one click (RFC 8058: the mail app
    posts `List-Unsubscribe=One-Click` without cookies), or the page's buttons (`action=resubscribe` undoes it)."""
    user, kind = mail.read_unsubscribe_token(token)
    if user is None:
        raise Http404
    label = mail.KINDS[kind][0]
    done = undone = False
    if request.method == 'POST':
        on = request.POST.get('action') == 'resubscribe'
        mail.set_wanted(user, kind, on)
        done, undone = not on, on
        if not on:
            unsubscribe_alert(user, kind, 'the unsubscribe link in the email')
        if request.POST.get('List-Unsubscribe') == 'One-Click':
            return HttpResponse('Unsubscribed.', content_type='text/plain')
    wanted = mail.wants(user, kind)
    return render(request, 'platform_admin/unsubscribe.html', {
        'label': label, 'email': user.email, 'wanted': wanted, 'done': done, 'undone': undone,
        'account_url': '/console/account/#emails'})


MAILGUN_STATUS = {'delivered': EmailLog.DELIVERED, 'complained': EmailLog.COMPLAINED,
                  'unsubscribed': EmailLog.UNSUBSCRIBED}


def _verified(signature):
    key = getattr(settings, 'MAILGUN_WEBHOOK_SIGNING_KEY', '')
    if not key or not isinstance(signature, dict):
        return False
    timestamp, token, given = (str(signature.get(k) or '') for k in ('timestamp', 'token', 'signature'))
    if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > 900:
        return False
    expected = hmac.new(key.encode(), (timestamp + token).encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, given)


@public
@csrf_exempt
@require_POST
def mailgun_webhook(request):
    """Mailgun's webhooks (delivered, failed, complained, unsubscribed): signed with the webhook signing key
    (MAILGUN_WEBHOOK_SIGNING_KEY); unknown messages are answered 200 and ignored. Off (404) without the key."""
    if not getattr(settings, 'MAILGUN_WEBHOOK_SIGNING_KEY', ''):
        raise Http404
    try:
        payload = json.loads(request.body or b'{}')
    except ValueError:  # Not logged: a malformed webhook body, answered 400
        return HttpResponse(status=400)
    if not _verified(payload.get('signature')):
        return HttpResponse(status=406)  # Mailgun stops retrying on 406
    data = payload.get('event-data') or {}
    event = str(data.get('event') or '')
    message_id = str(((data.get('message') or {}).get('headers') or {}).get('message-id') or '').strip('<>')
    if not message_id:
        return JsonResponse({'ok': True})
    if event == 'failed':
        status = EmailLog.BOUNCED if data.get('severity') == 'permanent' else EmailLog.DEFERRED
    else:
        status = MAILGUN_STATUS.get(event)
    reason = str(data.get('reason') or (data.get('delivery-status') or {}).get('description') or '')
    _record(EmailLog.objects.filter(message_id=message_id), data.get('recipient'), event, status, reason, 'Mailgun')
    return JsonResponse({'ok': True})


def _record(rows, recipient, event, status, reason, provider):
    """Move the log rows of one message (and its recipient, when known) on to what the provider reports."""
    recipient = str(recipient or '').lower()
    if recipient:
        rows = rows.filter(to__iexact=recipient) if rows.filter(to__iexact=recipient).exists() else rows
    note = {'event': event, 'at': timezone.now().isoformat(timespec='seconds'), 'reason': reason[:120]}
    for row in rows[:20]:
        row.events = (list(row.events or []) + [note])[-10:]
        fields = ['events']
        if status:
            row.status = status
            fields.append('status')
        row.save(update_fields=fields)
        if event == 'unsubscribed' and row.user_id and mail.is_optional(row.kind):
            mail.set_wanted(row.user, row.kind, False)
            unsubscribe_alert(row.user, row.kind, f'their mail app ({provider})')
        if status in (EmailLog.BOUNCED, EmailLog.COMPLAINED):
            bounce_alert(row, event, note['reason'])


AZURE_STATUS = {'Delivered': EmailLog.DELIVERED, 'Bounced': EmailLog.BOUNCED, 'Failed': EmailLog.BOUNCED,
                'Suppressed': EmailLog.BOUNCED, 'Quarantined': EmailLog.BOUNCED, 'FilteredSpam': EmailLog.BOUNCED}


@public
@csrf_exempt
@require_POST
def azure_events(request, key):
    """Azure's delivery reports (Event Grid, docs/ops/azure.md): the address holds the key ACS_EVENTS_KEY. Event Grid
    first asks for its validation code back. Off (404) without the key."""
    wanted = settings.ACS_EVENTS_KEY
    if not wanted or not hmac.compare_digest(wanted.encode(), key.encode()):
        raise Http404
    try:
        events = [e for e in json.loads(request.body or b'[]') if isinstance(e, dict)]
    except (TypeError, ValueError):  # Not logged: a malformed body, answered 400
        return HttpResponse(status=400)
    for event in events[:100]:
        data = event.get('data') if isinstance(event.get('data'), dict) else {}
        if event.get('eventType') == 'Microsoft.EventGrid.SubscriptionValidationEvent':
            return JsonResponse({'validationResponse': data.get('validationCode')})
        message_id, status = str(data.get('messageId') or ''), str(data.get('status') or '')
        if event.get('eventType') == 'Microsoft.Communication.EmailDeliveryReportReceived' and message_id:
            reason = str((data.get('deliveryStatusDetails') or {}).get('statusMessage') or '')
            _record(EmailLog.objects.filter(message_id__startswith=f'{message_id}@'), data.get('recipient'),
                    status.lower(), AZURE_STATUS.get(status), reason, 'Azure')
    return JsonResponse({'ok': True})


def bounce_alert(row, event, reason):
    """Kind `mail_bounce`: a permanent bounce or a spam complaint, once per email row and event. Never about an
    internal email (a staff alert that bounced would only bounce again)."""
    from urllib.parse import urlencode

    from django.urls import reverse

    from attnd import staff_alerts
    if mail.KINDS.get(row.kind, ('', ''))[1] == mail.INTERNAL:
        return 0
    complained = row.status == EmailLog.COMPLAINED
    ref = staff_alerts.reference('mail_bounce', row.pk)
    label = mail.KINDS.get(row.kind, (row.kind, ''))[0]
    return staff_alerts.send(
        'mail_bounce', ref, f'{"Marked as spam" if complained else "Email bounced"}: {row.to}',
        [f'{row.to} {"marked an Attnd email as spam" if complained else "didn’t get an Attnd email: it bounced"} '
         f'({label}: “{row.subject}”, sent {row.created_at:%b %-d %H:%M} UTC).',
         'Mailgun stops sending to an address that bounces or complains. Check the address with the person, or '
         'stop emailing them.' if complained else
         'Mailgun stops sending to an address that bounced permanently: fix the address (Account, the team list or '
         'the prospect\'s contacts) before sending again.'],
        f"{reverse('platform:emails')}?{urlencode({'q': row.to, 'ref': ref})}", link_label='Open the Emails log',
        context=[('Email', f'#{row.pk}'), ('To', row.to), ('Kind', row.kind), ('Mailgun says', reason),
                 ('Account', getattr(row.user, 'email', '') if row.user_id else '')],
        key=f'mail_bounce:{row.pk}:{event}')


def unsubscribe_alert(user, kind, how):
    """Kind `unsubscribe`: someone turned off an email kind (once per person, kind and day)."""
    from django.urls import reverse

    from attnd import staff_alerts
    if staff_alerts.is_test_email(user.email):
        return 0
    day = staff_alerts.today().strftime('%Y%m%d')
    ref = staff_alerts.reference('unsubscribe', user.pk, day)
    return staff_alerts.send(
        'unsubscribe', ref, f'Unsubscribed: {user.email} from {mail.KINDS[kind][0].lower()}',
        [f'{user.email} turned off “{mail.KINDS[kind][0]}” emails with {how}. They can turn them back on in Account '
         '→ Email me when….'],
        f"{reverse('platform:customer', args=[user.pk])}?ref={ref}", link_label='Open the customer in Platform',
        context=[('Account', f'#{user.pk}'), ('Email kind', kind)], key=f'unsubscribe:{user.pk}:{kind}:{day}')
