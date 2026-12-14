"""Ask Attnd answer reports (API-033): an attendee taps "Report this answer" under an answer of the apps' on-device
assistant (Google Play's policy for AI-generated content). `events/apis_v2.AnswerReportV2` authenticates the app and
calls `receive`; staff read the reports on Diagnostics → Answer reports (views.answer_reports).

    receive(event, body, save=True)   → the stored AnswerReport (None when not saved); raises ingest.Refused (400)

- Lenient like every v2 body: text is cut to its cap (never refused for length), an unknown `reason` is stored as
  `other`, a missing one as '', an unknown `platform` as ''. Only a missing or empty `answer` is refused.
- `context` (API-037, optional): what the attendee had open, checked against the event (events/assistant_context.py);
  anything that doesn't check out is dropped, never refused.
- One staff alert (kind `answer_report`) per event per hour, however many reports arrive (`key` with the hour).
"""
from diagnostics.ingest import Refused
from diagnostics.models import AnswerReport


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ''


def clean(body):
    """The report's fields from an app's body (see the module docstring), or Refused(400)."""
    answer = _text(body.get('answer'), AnswerReport.MAX_ANSWER)
    if not answer:
        raise Refused(400, 'answer is required')
    reason = _text(body.get('reason'), 16).lower()
    return {
        'answer': answer,
        'question': _text(body.get('question'), AnswerReport.MAX_QUESTION),
        'reason': reason if reason in AnswerReport.REASONS or not reason else 'other',
        'note': _text(body.get('note'), AnswerReport.MAX_NOTE),
        'platform': body.get('platform') if body.get('platform') in ('ios', 'android') else '',
        'app_version': _text(body.get('app_version'), 32),
        'device_id': _text(body.get('device_id'), 64),
    }


def receive(event, body, save=True, context=None):
    """`context`: the open context already checked against the event by the caller (events.assistant_context)."""
    fields = clean(body)
    fields['context'] = context if isinstance(context, dict) else {}  # API-037: optional, never refused
    if not save:
        return None
    report = AnswerReport.objects.create(event_id=event.id, event_name=(event.name or '')[:200], **fields)
    alert(report)
    return report


def describe(context):
    """"Schedule item “Juniper Lane” (1001), from the schedule tab" for staff pages (API-037); '' without one."""
    if not isinstance(context, dict) or not context.get('type'):
        return ''
    if context['type'] == 'tab':
        return f'The {context.get("tab")} tab (nothing selected)'
    label = {'schedule_item': 'Schedule item', 'location': 'Place', 'update': 'Update'}.get(context['type'], 'Item')
    text = f'{label} “{context.get("name", "")}” ({context.get("id")})'
    return text + (f', from the {context["tab"]} tab' if context.get('tab') else '')


def alert(report):
    """Kind `answer_report` (attnd/staff_alerts.py), at most one an hour per event: the newest report's text, the
    count waits on the page. Never raises (staff_alerts.send)."""
    from django.urls import reverse
    from django.utils import timezone

    from attnd import staff_alerts
    ref = staff_alerts.reference('answer_report', report.event_id, report.pk)
    hour = timezone.now().strftime('%Y%m%d%H')
    reason = report.reason or 'no reason given'
    summary = [f'An attendee of {report.event_name or "an event"} reported an Ask Attnd answer ({reason}).',
               f'Answer: {report.answer[:600]}']
    if report.note:
        summary.append(f'Their note: {report.note[:400]}')
    return staff_alerts.send(
        'answer_report', ref, f'Ask Attnd answer reported: {report.event_name or report.event_id}', summary,
        f'{reverse("diagnostics:answer_report", args=[report.pk])}?ref={ref}', heading='Answer reported',
        link_label='Open the report', key=f'answer_report:{report.event_id}:{hour}',
        context=[('Event', f'{report.event_id} {report.event_name}'), ('Question', report.question[:300]),
                 ('Reason', reason), ('App', f'{report.platform} {report.app_version}'.strip())],
        after=['Later reports for this event within the hour are on Diagnostics → Answer reports without an email.'])
