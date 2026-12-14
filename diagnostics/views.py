"""Diagnostics panel (API-013) in the console's staff area: /console/diagnostics/.

Staff only (is_staff or superuser; the console's two-factor middleware already requires a strong second
factor for them); everyone else gets a 404. All log text comes from apps, so templates escape it and the
JavaScript only ever sets textContent.
"""
import json
from datetime import datetime, time, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from attnd.permissions import requires
from agent.registry import agent_action, param as P

from console import paging
from diagnostics import hooks, records, retrace, storage, summary, symbolicate, timing
from diagnostics.models import (APP_CATEGORIES, LEVELS, REASONS, SERVER_CATEGORY, AnswerReport, DiagnosticReport,
                                DiagnosticSession, SymbolFile)


# Staff (attnd.permissions: the Staff role has diagnostics.view_diagnosticsession; 404 for everyone else).
staff_required = requires('diagnostics.view_diagnosticsession')


def _day(value, end=False):
    day = parse_date(value or '')
    if day is None:
        return None
    moment = datetime.combine(day, time.max if end else time.min)
    return timezone.make_aware(moment, timezone.get_current_timezone())


def _event_names(ids):
    return {pk: name for pk, (name, _) in hooks.event_labels({i for i in ids if i}).items()}


@agent_action('diagnostics_overview', 'Debug log sessions and API-014 performance (staff).', kind='read')
@staff_required
def overview(request):
    sessions = DiagnosticSession.objects.all()
    q = request.GET.get('q', '').strip()
    if q:
        code = q.upper() if q.upper().startswith('D-') else 'D-' + q.upper()
        sessions = sessions.filter(code__startswith=code[:7])
    for key in ('platform', 'reason'):
        if request.GET.get(key):
            sessions = sessions.filter(**{key: request.GET[key]})
    if request.GET.get('app'):
        sessions = sessions.filter(Q(app_version__icontains=request.GET['app']) | Q(build=request.GET['app']))
    event_q = request.GET.get('event', '').strip()
    if event_q:
        if event_q.isdigit():
            sessions = sessions.filter(event_id=int(event_q))
        else:
            sessions = sessions.filter(event_id__in=hooks.event_ids_with_code(event_q))
    if request.GET.get('errors'):
        sessions = sessions.filter(error_count__gt=0)
    since, until = _day(request.GET.get('since')), _day(request.GET.get('until'), end=True)
    if since:
        sessions = sessions.filter(last_entry_at__gte=since)
    if until:
        sessions = sessions.filter(started_at__lte=until)
    pager = paging.page(request, sessions)
    sessions = list(pager)
    names = _event_names({s.event_id for s in sessions})
    for s in sessions:
        s.event_name = names.get(s.event_id, '')

    week = timezone.now() - timedelta(days=7)
    groups = (DiagnosticReport.objects.filter(received_at__gte=week).values('signature', 'platform', 'kind')
              .annotate(n=Count('id'), latest=Max('received_at'), last_id=Max('id')).order_by('-n')[:15])
    latest = {r.pk: r for r in DiagnosticReport.objects.filter(pk__in=[g['last_id'] for g in groups])}
    report_groups = [{**g, 'report': latest.get(g['last_id'])} for g in groups]
    used, cap = storage.used_bytes(), storage.cap_bytes()
    return render(request, 'diagnostics/overview.html', {
        'section': 'diagnostics', 'sessions': sessions, 'pager': pager, 'filters': request.GET, 'reasons': REASONS,
        'used_mb': used / 1024 / 1024, 'cap_mb': cap / 1024 / 1024, 'used_pct': min(100, round(100 * used / cap)) if cap else 0,
        'report_groups': report_groups, 'perf': hooks.perf_table(7),
        'symbol_count': SymbolFile.objects.count(),
    })


@agent_action('diagnostics_session', 'One debug log session (staff).', kind='read')
@staff_required
def session_detail(request, code):
    session = get_object_or_404(DiagnosticSession, code=code.upper())
    label = hooks.event_labels({session.event_id}).get(session.event_id) if session.event_id else None
    event = {'id': session.event_id, 'name': label[0], 'event_code': label[1]} if label else None
    return render(request, 'diagnostics/session.html', {
        'section': 'diagnostics', 'session': session, 'event_obj': event, 'summary': summary.build(session),
        'reports': DiagnosticReport.objects.filter(diag=session.code)[:20],
        'levels': LEVELS, 'categories': (*APP_CATEGORIES, SERVER_CATEGORY), 'limit': summary.MAX_SCAN,
    })


@agent_action('diagnostics_session_entries', 'A debug session\'s entries as JSON (?level=, ?cat=, ?q=).', kind='read')
@staff_required
def session_entries(request, code):
    session = get_object_or_404(DiagnosticSession, code=code.upper())
    rows = summary.timeline(session)
    return JsonResponse({'code': session.code, 'levels': LEVELS, 'categories': [*APP_CATEGORIES, SERVER_CATEGORY],
                         'total': session.entry_count, 'entries': rows})


@agent_action('diagnostics_session_export', 'One debug log session\'s entries as rows (the .jsonl download; staff).',
              kind='read', data='jsonl')
@staff_required
def session_export(request, code):
    session = get_object_or_404(DiagnosticSession, code=code.upper())

    def lines():
        for entry in session.entries.order_by('ts', 'id').iterator(chunk_size=2000):
            yield json.dumps(records.record_dict(entry, session), separators=(',', ':')) + '\n'
    response = StreamingHttpResponse(lines(), content_type='application/x-ndjson')
    response['Content-Disposition'] = f'attachment; filename="attnd-{session.code}.jsonl"'
    return response


@agent_action('delete_diagnostics_session', 'Delete a debug log session and its entries (staff).', ask='always',
              title='Deleted a log session',
              example={'code': '$diagnostics'})
@staff_required
@require_POST
def session_delete(request, code):
    session = get_object_or_404(DiagnosticSession, code=code.upper())
    session.delete()
    storage.forget()
    messages.success(request, f'Deleted session {code.upper()}.')
    return redirect('diagnostics:overview')


@agent_action('diagnostics_reports', 'Crash / hang / ANR reports (staff).', kind='read')
@staff_required
def reports(request):
    rows = DiagnosticReport.objects.all()
    for key in ('platform', 'kind'):
        if request.GET.get(key):
            rows = rows.filter(**{key: request.GET[key]})
    if request.GET.get('app'):
        rows = rows.filter(Q(app_version__icontains=request.GET['app']) | Q(build=request.GET['app']))
    if request.GET.get('signature'):
        rows = rows.filter(signature=request.GET['signature'])
    pager = paging.page(request, rows.defer('payload', 'stack', 'retraced', 'symbolication'))
    return render(request, 'diagnostics/reports.html', {
        'section': 'diagnostics', 'reports': pager, 'pager': pager,
        'filters': request.GET, 'kinds': DiagnosticReport.KINDS})


def mapping_for(report):
    return (SymbolFile.objects.filter(platform='android', kind=SymbolFile.KIND_R8, build=report.build).first()
            if report.build else None)


@agent_action('symbolicate_report', 'Start symbolicating an iOS report (GitHub workflow).', ask='always',
              fixed={'action': 'symbolicate'}, title='Started symbolication',
              example={'pk': '$report:ios'})
@agent_action('retrace_report', 'Retrace an Android report with its R8 mapping.', fixed={'action': 'retrace'},
              title='Retraced a report',
              example={'pk': '$report:android'})
@agent_action('delete_diagnostics_report', 'Delete a crash report.', ask='always', fixed={'action': 'delete'},
              title='Deleted a report',
              example={'pk': '$report:android'})
@agent_action('diagnostics_report', 'One crash report (staff).', kind='read')
@staff_required
def report_detail(request, pk):
    report = get_object_or_404(DiagnosticReport, pk=pk)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'symbolicate':
            ok, message = symbolicate.request(report, site_url=request.build_absolute_uri('/').rstrip('/'))
            (messages.success if ok else messages.error)(request, message)
        elif action == 'retrace':
            mapping = mapping_for(report)
            if mapping is None or not report.stack:
                messages.error(request, f'No R8 mapping for build {report.build or "?"} (CI uploads one per release).')
            else:
                report.retraced = retrace.retrace(report.stack, mapping.text())
                report.save(update_fields=['retraced'])
                messages.success(request, f'Retraced with the mapping of {mapping.app_version} ({mapping.build}).')
        elif action == 'delete':
            report.delete()
            messages.success(request, 'Report deleted.')
            return redirect('diagnostics:reports')
        return redirect('diagnostics:report', pk=report.pk)
    mapping = mapping_for(report) if report.platform == 'android' else None
    if mapping is not None and report.stack and not report.retraced:
        report.retraced = retrace.retrace(report.stack, mapping.text())
        report.save(update_fields=['retraced'])
    return render(request, 'diagnostics/report.html', {
        'section': 'diagnostics', 'report': report, 'mapping': mapping,
        'ios_text': symbolicate.render(report) if report.platform == 'ios' and report.payload else '',
        'can_symbolicate': report.platform == 'ios' and bool(symbolicate.frames_of(report.payload or {})),
        'symbolicate_configured': symbolicate.configured(),
        'payload_json': json.dumps(report.payload, indent=2)[:200_000] if report.payload else '',
        'same': DiagnosticReport.objects.filter(signature=report.signature).count(),
    })


@agent_action('diagnostics_answer_reports', 'Ask Attnd answers attendees reported from the apps (staff).',
              kind='read')
@staff_required
def answer_reports(request):
    """API-033: "Report this answer" from the apps' assistant, newest first; New first by default."""
    status = request.GET.get('status', AnswerReport.NEW)
    rows = AnswerReport.objects.all()
    if status in (AnswerReport.NEW, AnswerReport.REVIEWED):
        rows = rows.filter(status=status)
    if request.GET.get('reason') in AnswerReport.REASONS:
        rows = rows.filter(reason=request.GET['reason'])
    if (request.GET.get('event') or '').isdigit():
        rows = rows.filter(event_id=int(request.GET['event']))
    pager = paging.page(request, rows)
    return render(request, 'diagnostics/answer_reports.html', {
        'section': 'diagnostics', 'reports': pager, 'pager': pager, 'filters': request.GET, 'status': status,
        'reasons': AnswerReport.REASONS, 'new_count': AnswerReport.objects.filter(status=AnswerReport.NEW).count()})


def _opened_with(report):
    from diagnostics.answer_reports import describe
    return describe(report.context)


@agent_action('review_answer_report', 'Mark a reported Ask Attnd answer as reviewed.', fixed={'action': 'reviewed'},
              title='Marked an answer report reviewed', example={'pk': '$answer_report'})
@agent_action('reopen_answer_report', 'Mark a reviewed Ask Attnd answer report as new again.',
              fixed={'action': 'new'}, title='Reopened an answer report', example={'pk': '$answer_report'})
@agent_action('diagnostics_answer_report', 'One reported Ask Attnd answer (staff).', kind='read')
@staff_required
def answer_report(request, pk):
    report = get_object_or_404(AnswerReport, pk=pk)
    if request.method == 'POST':
        if request.POST.get('action') == 'reviewed':
            report.status, report.reviewed_at = AnswerReport.REVIEWED, timezone.now()
            messages.success(request, 'Marked reviewed.')
        elif request.POST.get('action') == 'new':
            report.status, report.reviewed_at = AnswerReport.NEW, None
            messages.success(request, 'Marked new again.')
        report.save(update_fields=['status', 'reviewed_at'])
        return redirect('diagnostics:answer_report', pk=report.pk)
    return render(request, 'diagnostics/answer_report.html', {
        'section': 'diagnostics', 'report': report, 'opened_with': _opened_with(report),
        'same_event': AnswerReport.objects.filter(event_id=report.event_id).count() if report.event_id else 0})


@agent_action('diagnostics_endpoints', 'API endpoint timings p50/p95 (staff).', kind='read')
@staff_required
def endpoints(request):
    window = request.GET.get('window', '24h')
    hours = {'1h': 1, '24h': 24, '7d': 24 * 7, '30d': 24 * 30}.get(window, 24)
    since = (timezone.now() - timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)
    timing.flush()
    from datetime import date

    from attnd import google
    today = date.fromisoformat(google._today())
    days = [(today - timedelta(days=n)).isoformat() for n in range(3)]
    return render(request, 'diagnostics/endpoints.html', {
        'section': 'diagnostics', 'rows': timing.table(since), 'window': window,
        'windows': ['1h', '24h', '7d', '30d'],
        'google': [{'day': d, 'api': api, 'over': i == 0 and google.over_quota(api), **n}
                   for i, d in enumerate(days) for api, n in google.usage(d).items()],
        'music': hooks.music_usage(), 'indexnow': _indexnow_rows()})


def _indexnow_rows():
    """IndexNow pings per UTC day (attnd.indexnow)."""
    from datetime import date

    from attnd import indexnow
    today = date.fromisoformat(indexnow._today())
    from django.core.cache import cache
    return {'enabled': indexnow.enabled(), 'pending': len(cache.get(indexnow.QUEUE) or []),
            'days': [{'day': d, **indexnow.usage(d)} for d in ((today - timedelta(days=n)).isoformat() for n in range(3))]}


@agent_action('retrace_stack', 'Retrace a pasted Android stack trace with a stored mapping.', returns_page=True,
              params={'mapping': P('integer', 'mapping id'), 'stack': P('string', 'the stack trace')},
              title='Retraced a stack',
              example={'mapping': '$symbols',
                       'stack': 'java.lang.IllegalStateException: boom\n\tat a.b.c(SourceFile:12)'})
@agent_action('delete_symbol_mapping', 'Delete a stored R8 mapping.', ask='always', fixed={'action': 'delete'},
              params={'id': P('integer', 'mapping id')}, title='Deleted a mapping',
              example={'id': '$symbols'})
@agent_action('diagnostics_symbols', 'Stored Android R8 mappings (staff).', kind='read')
@staff_required
def symbols(request):
    result = None
    if request.method == 'POST':
        if request.POST.get('action') == 'delete':
            SymbolFile.objects.filter(pk=request.POST.get('id') or 0).delete()
            messages.success(request, 'Mapping deleted.')
            return redirect('diagnostics:symbols')
        mapping = SymbolFile.objects.filter(pk=request.POST.get('mapping') or 0).first()
        stack = request.POST.get('stack', '')[:200_000]
        if mapping is None or not stack.strip():
            messages.error(request, 'Choose a mapping and paste a stack trace.')
        else:
            result = retrace.retrace(stack, mapping.text())
    return render(request, 'diagnostics/symbols.html', {
        'section': 'diagnostics', 'files': SymbolFile.objects.defer('data'), 'result': result,
        'stack': request.POST.get('stack', '') if request.method == 'POST' else '',
        'selected': request.POST.get('mapping', '')})
