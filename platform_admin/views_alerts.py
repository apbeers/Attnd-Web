"""Platform → Staff alerts and Platform → Visitors (docs/web/emails.md → Staff alerts), and the deploy notice.

- **Staff alerts** (`platform:staff_alerts`, platform admins): every alert kind by group with its switch (one place
  to turn any of them off; STAFF_ALERTS_OFF still overrides), who gets it, and the alerts sent (the log, 90 days).
  `?ref=ATTND-…` shows that alert (its summary and context) with the link to its record; `?kind=` filters.
- **Visitors** (`platform:visitors`): one day's real visitor sessions (platform_admin/visits.py); `?day=`, `?ref=`.
- Both pages draw components (console/components/catalog_staff.py: `staff_alerts`, `staff_alert`, `visitors`), which
  the chat and MCP cards draw too; the switchboard's Save posts to `save_staff_alerts` there as well.
- **Deploy notice** (`platform:deploy_hook`, public, POST): the deploy workflow's failure step sends
  `{"app", "sha", "run_url", "ref", "job"}` signed `X-Attnd-Signature: sha256=<HMAC-SHA256 of the body with
  DEPLOY_ALERT_SECRET>` and a `ts` within 15 minutes; it becomes a `deploy_failed` alert, once per run and app.
"""
import hashlib
import hmac
import json
import time
from datetime import date

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from agent.registry import agent_action
from attnd import staff_alerts
from attnd.permissions import requires
from attnd.public import public
from console import paging
from credit import history
from platform_admin import alerts

ADMIN = 'platform_admin.change_platformsettings'


class StaffAlertsForm(forms.Form):
    on = forms.MultipleChoiceField(
        label='Kinds that are on', required=False, widget=forms.CheckboxSelectMultiple,
        choices=sorted((name, k.label) for name, k in staff_alerts.KINDS.items()),
        help_text='Every kind not listed is switched off (STAFF_ALERTS_OFF on the server overrides this).')


def _alert_of(ref):
    from platform_admin.models import StaffAlert
    found = staff_alerts.parse(ref)
    return StaffAlert.objects.filter(ref=found['ref']).order_by('-created_at').first() if found else None, found


@agent_action('platform_staff_alerts', 'Staff alerts (platform admins): every kind with its switch and recipients, '
              'and the alerts sent.',
              help='?ref=ATTND-… shows one alert (summary, context, link to its record); ?kind= filters the log. '
                   'save_staff_alerts switches kinds on or off.',
              kind='read')
@requires(ADMIN)
def staff_alerts_page(request):
    from platform_admin.models import StaffAlert
    ref = (request.GET.get('ref') or '').strip()
    kind = request.GET.get('kind', '')
    alert, found = _alert_of(ref) if ref else (None, None)
    rows = StaffAlert.objects.all()
    if kind in staff_alerts.KINDS:
        rows = rows.filter(kind=kind)
    if found:
        rows = rows.filter(ref=found['ref'])
    pager = paging.page(request, rows)  # the switchboard and one alert are components (staff_alerts, staff_alert)
    return render(request, 'platform_admin/staff_alerts.html', {
        'rows': pager, 'pager': pager, 'kind': kind, 'ref': ref, 'found': found, 'alert': alert,
        'retention_days': getattr(settings, 'STAFF_ALERT_DAYS', 90)})


@agent_action('save_staff_alerts', 'Switch staff alert kinds on or off (platform admins): `on` lists the kinds to keep '
              'on, every other kind goes off.',
              help='The kinds: see platform_staff_alerts. STAFF_ALERTS_OFF on the server still overrides.',
              form=StaffAlertsForm, prefill='platform:staff_alerts', title='Changed which staff alerts are on',
              example={'on': ['claim', 'upgrade', 'support', 'payment', 'refund', 'dispute', 'error']})
@requires(ADMIN)
@require_POST
def save_staff_alerts(request):
    from platform_admin.models import PlatformSettings
    form = StaffAlertsForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Pick from the listed kinds.')
        return redirect('platform:staff_alerts')
    on = set(form.cleaned_data['on'])
    before, after = alerts.save_off([k for k in staff_alerts.KINDS if k not in on], request.user)
    if before != after:
        history.log(request.user, PlatformSettings.load(), {'staff_alerts_off': ', '.join(before) or 'none'},
                    {'staff_alerts_off': ', '.join(after) or 'none'})
    messages.success(request, f'Saved: {len(staff_alerts.KINDS) - len(after)} kinds on, {len(after)} off.')
    return redirect('platform:staff_alerts')


def _day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):  # Not logged: no or a bad ?day= means today
        return staff_alerts.today()


@agent_action('platform_visitors', "Real visitors (platform admins): one day's sessions on attnd.app, Studio sites, the "
              'App Clip and the app.',
              help='?day=YYYY-MM-DD (the owner’s day, default today); ?ref=ATTND-VIS-… marks that session. Pages, '
                   'coarse city, referring host, device; never IP addresses.',
              kind='read')
@requires(ADMIN)
def visitors(request):
    # One day's sessions are the visitors component (console/components/catalog_staff.py).
    return render(request, 'platform_admin/visitors.html', {'day': _day(request.GET.get('day')),
                                                            'ref': request.GET.get('ref') or ''})


@public
@csrf_exempt
@require_POST
def deploy_hook(request):
    """A failed deploy (the workflow's failure step): a signed notice → the `deploy_failed` staff alert."""
    secret = getattr(settings, 'DEPLOY_ALERT_SECRET', '')
    if not secret:
        raise Http404
    given = (request.headers.get('X-Attnd-Signature') or '').removeprefix('sha256=')
    expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, given):
        return HttpResponse(status=403)
    try:
        data = json.loads(request.body)
        ts = int(data.get('ts') or 0)
    except (ValueError, TypeError, AttributeError):  # Not logged: a signed but unreadable notice, answered 400
        return HttpResponse(status=400)
    if abs(time.time() - ts) > 900:
        return HttpResponse(status=403)  # an old notice sent again
    sent = deploy_alert({k: str(data.get(k) or '')[:300] for k in ('app', 'sha', 'run_url', 'run_id', 'ref', 'job',
                                                                    'step', 'actor')})
    return JsonResponse({'ok': True, 'sent': sent})


def deploy_alert(notice):
    """Kind `deploy_failed`: once per workflow run and app."""
    run_id = ''.join(c for c in notice.get('run_id', '') if c.isdigit())[:15] or '0'
    ref = staff_alerts.reference('deploy_failed', run_id)
    app = notice.get('app') or '?'
    return staff_alerts.send(
        'deploy_failed', ref, f'Deploy failed: {app} at {notice.get("sha", "")[:10]}',
        [f'The deploy of {notice.get("sha", "")[:10] or "a commit"} ({notice.get("ref") or "?"}) to Heroku app {app} '
         f'failed in “{notice.get("step") or notice.get("job") or "the deploy job"}”. The release before it is still '
         'running (Heroku keeps it until a deploy succeeds).',
         'The run’s log says why: a failed build, the release phase (migrations) or the health check.'],
        notice.get('run_url') or f"{reverse('platform:staff_alerts')}?ref={ref}",
        link_label='Open the run in GitHub Actions' if notice.get('run_url') else 'Open it in Platform',
        context=[('App', app), ('Commit', notice.get('sha')), ('Branch', notice.get('ref')),
                 ('Started by', notice.get('actor')), ('Run', notice.get('run_url'))],
        after=[f'Staff link: {settings.SITE_URL}{reverse("platform:staff_alerts")}?ref={ref}'],
        key=f'deploy_failed:{app}:{run_id}')
