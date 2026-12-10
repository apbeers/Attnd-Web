"""Customer journey runs on dev (docs/system/journey.md): create a run, record the participants' marks, say what the
run made, check the server's health over the run's window and clean up after it.

**Only what the run made.** A run owns:
- accounts whose email is `journey-<token>-<role>@example.com` made after it started (`accounts`);
- events those accounts own, and the test events of the run's prospects (`events`);
- prospects made after it started whose websites include the run's test site (`/journey/site/<token>/`, `prospects`);
- devices with the id prefix `ci-journey-<token>-` (`DEVICE_PREFIX`), and the Stripe test customers of its events'
  invoices.
Nothing else is ever read in detail, changed or deleted: an event code the workflow names is accepted only when it is
one of the run's own (`own_event`). The CI staff account (`manage.py journey_staff_account`) belongs to no run and is
never deleted.
"""
import hmac
import os
import time
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.urls import reverse
from django.utils import timezone

from diagnostics import log
from journey.models import JourneyMark, JourneyRun

EMAIL_DOMAIN = 'example.com'  # RFC 2606: never delivered (dev's EMAIL_ALLOWED_RECIPIENTS blocks it too)
ROLES = ('org', 'claimer')  # the organizer who imports, the one who claims the test event
PARTICIPANTS = ('web', 'ios', 'android', 'device')  # device: the owner's own phone (attended runs)
MARK_STATUSES = {s for s, _ in JourneyMark.STATUSES}
RUN_HOURS = 6  # a run's test site and marks stay open this long (the workflow's own timeout is shorter)
PLACES_SEARCHES_NEEDED = 60  # the web journey's two imports and the console's place search, with room to spare


# ---------------------------------------------------------------------------
# On or off
# ---------------------------------------------------------------------------

def is_production():
    host = (urlsplit(getattr(settings, 'SITE_URL', '') or '').hostname or '').lower()
    return host in ('attnd.app', 'www.attnd.app')


def enabled():
    """True only with JOURNEY_CI_KEY set, and never on production whatever its config says."""
    return bool(getattr(settings, 'JOURNEY_CI_KEY', '')) and not is_production()


def key_ok(given):
    key = getattr(settings, 'JOURNEY_CI_KEY', '') or ''
    return bool(key and given) and hmac.compare_digest(key.encode(), str(given).encode())


def live(run):
    """The run's test site and marks answer while it runs (and a little after, for the teardown's last calls)."""
    return run.started_at >= timezone.now() - timedelta(hours=RUN_HOURS)


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def email_for(run, role):
    return f'journey-{run.token}-{role}@{EMAIL_DOMAIN}'


def device_prefix(run):
    return f'ci-journey-{run.token}-'


def site_url(run):
    return settings.SITE_URL.rstrip('/') + reverse('journey_site', args=[run.token])


def stripe_mode():
    """'test', 'live' or 'none', from the key's prefix only (never its value)."""
    key = getattr(settings, 'STRIPE_SECRET_KEY', '') or ''
    if not key:
        return 'none'
    if key.startswith(('sk_test_', 'rk_test_')):
        return 'test'
    return 'live' if key.startswith(('sk_live_', 'rk_live_')) else 'unknown'


def places_quota():
    from attnd import google
    left = google.searches_left()
    return {'searches_left': left, 'daily': getattr(settings, 'GOOGLE_PLACES_TEXT_DAILY', 400),
            'over_quota': google.over_quota('places_text'), 'needed': PLACES_SEARCHES_NEEDED,
            'enough': left >= PLACES_SEARCHES_NEEDED and not google.over_quota('places_text'),
            'key': google.key_configured()}


def create(*, refs=None, options=None, ci_url='', web_sha=''):
    from background import runs as job_runs
    run = JourneyRun.objects.create(
        refs={k: str(v)[:80] for k, v in (refs or {}).items() if k in PARTICIPANTS},
        options={k: bool(v) for k, v in (options or {}).items() if k in ('skip_payments', 'skip_ai', 'attended')},
        ci_url=(ci_url or '')[:300] if str(ci_url or '').startswith('https://github.com/') else '',
        web_sha=(os.getenv('HEROKU_SLUG_COMMIT') or web_sha or '')[:40])  # what dev runs wins
    job = job_runs.start('journey', f'journey:{run.token}', trigger='ci')
    if job:
        run.job_run_id = job['id']
        run.save(update_fields=['job_run_id'])
    log.info('server.journey.started', f'Customer journey {run.token} started', run=run.token,
             web_sha=run.web_sha[:12])
    return run


def describe(run):
    """What a participant needs: the run, its event and join links, every mark."""
    data = {'run': run.token, 'status': run.status, 'started_at': run.started_at.isoformat(),
            'finished_at': run.finished_at.isoformat() if run.finished_at else None, 'web_sha': run.web_sha,
            'refs': run.refs, 'options': run.options, 'ci_url': run.ci_url, 'site_url': site_url(run),
            'emails': {role: email_for(run, role) for role in ROLES}, 'device_prefix': device_prefix(run),
            'event': None, 'marks': marks(run),
            # What the participants check before they spend anything: Stripe's mode (by the key's prefix), the
            # Places allowance left today, and the store listings the public site must link to.
            'stripe_mode': stripe_mode(), 'places': places_quota(),
            'store': {'ios': settings.IOS_APP_STORE_URL, 'android': settings.ANDROID_PLAY_STORE_URL}}
    event = own_event(run, run.event_code) if run.event_code else None
    if event:
        data['event'] = event_links(run, event)
    if run.options.get('attended'):
        data['attend'] = attend_links(run, event)
    return data


# ---------------------------------------------------------------------------
# Attended runs: the owner's own phone joins and reports (docs/system/journey.md → Attended runs)
# ---------------------------------------------------------------------------

ATTEND_PARAM = 'journey'  # the join link's query parameter dev / debug builds read
DEVICE_STEP_PREFIX = 'device.'


def attend_token(run):
    """The run's attend token: what the owner's phone posts its marks with (derived from the run key, so nothing is
    stored; only an attended run that is still open accepts it)."""
    key = (getattr(settings, 'JOURNEY_CI_KEY', '') or '').encode()
    return hmac.new(key, f'attend:{run.token}'.encode(), 'sha256').hexdigest()[:24]


def run_for_attend(token):
    """The open attended run whose attend token this is, else None."""
    token = str(token or '')
    if len(token) != 24:
        return None
    for run in JourneyRun.objects.filter(status=JourneyRun.RUNNING, cleaned_at=None,
                                         started_at__gte=timezone.now() - timedelta(hours=RUN_HOURS)):
        if run.options.get('attended') and hmac.compare_digest(attend_token(run), token):
            return run
    return None


def attend_links(run, event=None):
    """The page the owner opens (its QR is the event's join link with ?journey=<attend token>) and that link."""
    from attnd.links import join_url
    token = attend_token(run)
    base = settings.SITE_URL.rstrip('/')
    return {'page': base + reverse('journey_attend', args=[token]),
            'join': f'{join_url(event)}?{ATTEND_PARAM}={token}' if event else None,
            'marks_url': base + reverse('journey_attend_marks', args=[token])}


def device_mark(run, step, status, detail=None):
    """A mark from the owner's phone: participant `device`, steps `device.…` only, never `reached`-only noise."""
    step = str(step or '').strip()
    if not step.startswith(DEVICE_STEP_PREFIX) or len(step) > 40:
        raise ValueError(f'step must start with {DEVICE_STEP_PREFIX!r} (at most 40 characters)')
    detail = {str(k)[:40]: v for k, v in (detail or {}).items()
              if isinstance(v, (str, int, float, bool))} if isinstance(detail, dict) else {}
    detail = {k: (v[:200] if isinstance(v, str) else v) for k, v in list(detail.items())[:12]}
    return mark(run, 'device', step, status, detail)


def event_links(run, event):
    """The event and every way a phone joins it (phases 2–3 open each of these)."""
    from attnd.links import join_url, open_in_app_links
    from events import preview
    url = join_url(event)
    owner = event.user
    return {'id': event.pk, 'code': event.event_code, 'name': event.name,
            'time_zone': event.timezone,
            'links': {'universal': url,  # iOS Universal Link / App Clip invocation URL / Android (dev: browser)
                      'qr': url,  # what the console's QR code and the poster encode
                      'qr_png': settings.SITE_URL.rstrip('/') + reverse('journey_qr', args=[run.token]),
                      'scheme': f'attnd://join/{event.event_code}',
                      'open_in_app': open_in_app_links(event),
                      'preview': preview.link(event, owner) if owner else None}}


def own_event(run, code_or_id):
    """The run's own event by code or id, else None (anything else is never touched)."""
    qs = events(run)
    value = str(code_or_id or '').strip()
    if not value:
        return None
    if value.isdigit():
        return qs.filter(pk=int(value)).first()
    return qs.filter(event_code__iexact=value).first()


def set_event(run, event):
    run.event_id, run.event_code = event.pk, event.event_code
    run.save(update_fields=['event_id', 'event_code'])


# ---------------------------------------------------------------------------
# Marks: "participant X reached / finished step Y"
# ---------------------------------------------------------------------------

def mark(run, participant, step, status, detail=None):
    if participant not in PARTICIPANTS:
        raise ValueError(f'participant must be one of {", ".join(PARTICIPANTS)}')
    if status not in MARK_STATUSES:
        raise ValueError(f'status must be one of {", ".join(sorted(MARK_STATUSES))}')
    step = str(step or '').strip()[:60]
    if not step:
        raise ValueError('step is required')
    detail = detail if isinstance(detail, dict) else {}
    if len(str(detail)) > 4000:
        detail = {'truncated': True}
    with transaction.atomic():
        JourneyRun.objects.select_for_update().filter(pk=run.pk).first()  # one writer at a time: seq stays ordered
        seq = (JourneyMark.objects.filter(run=run).aggregate(m=Max('seq'))['m'] or 0) + 1
        JourneyMark.objects.update_or_create(run=run, participant=participant, step=step,
                                             defaults={'status': status, 'detail': detail, 'at': timezone.now(),
                                                       'seq': seq})
    return seq


def marks(run, since=0):
    return [{'participant': m.participant, 'step': m.step, 'status': m.status, 'detail': m.detail,
             'at': m.at.isoformat(), 'seq': m.seq} for m in run.marks.filter(seq__gt=since or 0)]


# ---------------------------------------------------------------------------
# What the run made
# ---------------------------------------------------------------------------

def accounts(run):
    from django.contrib.auth.models import User
    return User.objects.filter(email__istartswith=f'journey-{run.token}-', email__iendswith=f'@{EMAIL_DOMAIN}',
                               date_joined__gte=run.started_at - timedelta(minutes=1))


def prospects(run):
    from prospects.models import Prospect
    site = site_url(run).rstrip('/')
    ids = [p.pk for p in Prospect.objects.filter(created_at__gte=run.started_at - timedelta(minutes=1)).only('urls')
           if any(str(u).rstrip('/').startswith(site) for u in (p.urls or []))]
    return Prospect.objects.filter(pk__in=ids)


def events(run):
    from events.models import Event
    prospect_events = prospects(run).exclude(event=None).values_list('event_id', flat=True)
    return Event.objects.filter(Q(user__in=accounts(run)) | Q(pk__in=list(prospect_events))).distinct()


def inspect(run):
    """Facts the web journey asserts that a browser can't read cheaply: the run's own rows only."""
    from events.models import Location, ScheduledItem
    from platform_admin.models import EmailLog, Invoice
    from prospects.models import ClaimRequest
    users = list(accounts(run))
    emails = [u.email for u in users]
    out = {'accounts': [{'email': u.email, 'joined': u.date_joined.isoformat()} for u in users], 'events': [],
           'prospects': [], 'emails': []}
    for e in events(run).select_related('user'):
        out['events'].append({
            'id': e.pk, 'code': e.event_code, 'name': e.name, 'owner': e.user.email if e.user else '',
            'status': e.status, 'testing_only': e.testing_only, 'paid': e.paid, 'plan': e.plan,
            'start': e.start_time.isoformat() if e.start_time else None, 'time_zone': e.timezone,
            'end': e.end_time.isoformat() if e.end_time else None, 'address': e.address,
            'lat': float(e.latitude) if e.latitude is not None else None,
            'lng': float(e.longitude) if e.longitude is not None else None,
            'places': Location.objects.filter(event=e).count(),
            'items': ScheduledItem.objects.filter(event=e).count(),
            'invoices': [{'number': i.number, 'plan': i.plan, 'status': i.status, 'method': i.method,
                          'amount': f'{i.amount_usd:.2f}',
                          'total_paid': f'{i.total_paid_usd:.2f}' if i.total_paid_usd is not None else None,
                          'paid_method': i.paid_method, 'stripe_customer': bool(i.stripe_customer)}
                         for i in Invoice.objects.filter(event=e)],
            'claims': [{'id': c.pk, 'email': c.email, 'status': c.status}
                       for c in ClaimRequest.objects.filter(event=e)]})
    for p in prospects(run):
        out['prospects'].append({'id': p.pk, 'name': p.name, 'status': p.status, 'event_id': p.event_id})
    # The run's phones as the server has them (phase 4, live pushes): whether each has a push / Live Activity token
    # (never the tokens), its opt-in and the event it is in.
    from events.models import Device
    prefix = device_prefix(run)
    out['devices'] = [{'device': d.pk.removeprefix(prefix), 'platform': d.platform, 'push_token': bool(d.push_token),
                       'live_activity_token': bool(d.live_activity_token), 'subscribed': d.subscribed,
                       'app_clip': d.app_clip, 'event': d.event_id}
                      for d in Device.objects.filter(id__startswith=prefix).order_by('pk')[:50]]
    if emails:
        rows = EmailLog.objects.filter(to__in=emails).order_by('pk')[:200]
        out['emails'] = [{'to': r.to, 'kind': r.kind, 'status': r.status, 'subject': r.subject,
                          'at': r.created_at.isoformat()} for r in rows]
    return out


# ---------------------------------------------------------------------------
# Health over the run's window
# ---------------------------------------------------------------------------

def health(run):
    """Errors and failed jobs since the run started (the whole server's: dev is quiet) plus the Places quota.

    The job watchdog's alerts about the `journey` job itself (an earlier run failed, or this one runs long) are about
    the journeys, not this run's server: they are listed under `ignored`, not as new or recurring errors."""
    from background.models import JobRun
    from diagnostics.models import DiagnosticReport, ErrorGroup, LogRecord
    since = run.started_at
    watchdog = list(ErrorGroup.objects.filter(last_seen__gte=since, event__startswith='task.job.')
                    .exclude(last_record=None).values_list('pk', 'last_record'))
    domains = dict(LogRecord.objects.filter(pk__in=[r for _, r in watchdog]).values_list('pk', 'error'))
    ignored = [pk for pk, record in watchdog if ((domains.get(record) or {}).get('domain') == 'journey')]
    new = ErrorGroup.objects.filter(first_seen__gte=since).exclude(pk__in=ignored).order_by('first_seen')
    again = ErrorGroup.objects.filter(first_seen__lt=since, last_seen__gte=since).exclude(pk__in=ignored) \
        .order_by('-last_seen')
    failed = JobRun.objects.filter(started_at__gte=since, status__in=[JobRun.FAILED, JobRun.LOST]) \
        .exclude(name='journey').order_by('started_at')
    reports = DiagnosticReport.objects.filter(received_at__gte=since)

    def group(g):
        return {'fingerprint': g.fingerprint, 'source': g.source, 'event': g.event, 'title': g.title[:200],
                'where': g.where, 'count': g.count, 'status': g.status, 'first_seen': g.first_seen.isoformat(),
                'last_seen': g.last_seen.isoformat()}

    return {'since': since.isoformat(), 'new_error_groups': [group(g) for g in new[:50]],
            'recurring_error_groups': [group(g) for g in again[:50]],
            'ignored': [group(g) for g in ErrorGroup.objects.filter(pk__in=ignored)],
            'failed_jobs': [{'id': j.pk, 'name': j.name, 'status': j.status, 'detail': j.detail[:200],
                             'started_at': j.started_at.isoformat()} for j in failed[:50]],
            'crash_reports': [{'id': r.pk, 'platform': r.platform, 'kind': r.kind, 'app_version': r.app_version,
                               'summary': r.summary[:200]} for r in reports.order_by('pk')[:50]], 'places': places_quota(),
            'ai': ai_spend(run)}


def ai_spend(run):
    """The AI credit the run's accounts and events spent (read before cleanup: the ledger rows outlive them)."""
    from credit.models import AiSpend
    rows = AiSpend.objects.filter(Q(user__in=accounts(run)) | Q(event__in=events(run)), created_at__gte=run.started_at)
    total = rows.aggregate(usd=Sum('cost_usd'), n=Count('id'))
    by = {}
    for feature, usd in rows.values_list('feature', 'cost_usd'):
        by[feature] = round(by.get(feature, 0) + float(usd), 4)
    return {'usd': round(float(total['usd'] or 0), 4), 'calls': total['n'], 'by_feature': by}


# ---------------------------------------------------------------------------
# The end
# ---------------------------------------------------------------------------

def finish(run, status, summary=None):
    from background.models import JobRun
    status = status if status in (JourneyRun.PASSED, JourneyRun.FAILED, JourneyRun.BLOCKED,
                                  JourneyRun.CANCELLED) else JourneyRun.FAILED
    now = timezone.now()
    run.status, run.finished_at = status, now
    if isinstance(summary, dict):
        run.summary = {**(run.summary or {}), **{k: v for k, v in summary.items() if k != 'cleanup'}}
    run.save(update_fields=['status', 'finished_at', 'summary'])
    if run.job_run_id:
        totals = run.summary.get('totals') or {}
        detail = f'Journey {run.token}: {status}'
        if totals:
            detail += f' ({totals.get("passed", 0)} passed, {totals.get("failed", 0)} failed, ' \
                      f'{totals.get("skipped", 0)} skipped)'
        if run.ci_url:
            detail += f' · artifacts: {run.ci_url}'
        JobRun.objects.filter(pk=run.job_run_id).update(
            status=JobRun.OK if status == JourneyRun.PASSED else
            JobRun.SKIPPED if status == JourneyRun.CANCELLED else JobRun.FAILED,
            finished_at=now, ms=max(0, int((now - run.started_at).total_seconds() * 1000)), detail=detail[:300])
    log.info('server.journey.finished', f'Customer journey {run.token} {status}', run=run.token, status=status)
    return run


def _delete(obj, tries=4):
    """Delete one event or account, again after a moment when a row pointing at it arrived meanwhile: the imports'
    follow-up tasks (place images, plan suggestions) can still be writing their AI spend while a short run cleans up,
    and the deferred foreign key then refuses the commit."""
    from django.db import IntegrityError
    model, pk = type(obj), obj.pk
    for attempt in range(tries):
        try:
            with transaction.atomic():
                for row in model.objects.filter(pk=pk):  # fresh each time: a delete clears the instance's pk
                    row.delete()
            return
        except IntegrityError:  # Not logged: retried; the last try raises (and the request logs it)
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def cleanup(run):
    """Delete what the run made (module docstring), Stripe test customers first. Idempotent; logged."""
    from events.models import Device
    from platform_admin import billing
    from platform_admin.models import Invoice
    from scrape.models import IngestJob
    started = time.monotonic()
    report = {'stripe_customers': 0, 'stripe_errors': 0, 'devices_deleted': 0, 'devices_left': 0, 'events': 0,
              'prospects': 0, 'jobs': 0, 'accounts': 0}
    event_ids = list(events(run).values_list('pk', flat=True))
    users = list(accounts(run))
    customers = set(Invoice.objects.filter(event_id__in=event_ids).exclude(stripe_customer='')
                    .values_list('stripe_customer', flat=True))
    for customer in customers:
        if billing.delete_test_customer(customer):
            report['stripe_customers'] += 1
        else:
            report['stripe_errors'] += 1
    ci = Device.objects.filter(Q(id__startswith=device_prefix(run)))
    report['devices_deleted'] = ci.delete()[0]
    # Real phones (phases 2–3) leave the event; their device rows stay, as See it work's sandbox does.
    report['devices_left'] = Device.objects.filter(event_id__in=event_ids).update(event=None)
    prospect_ids = list(prospects(run).values_list('pk', flat=True))
    from prospects.models import Prospect
    report['prospects'] = Prospect.objects.filter(pk__in=prospect_ids).delete()[0] and len(prospect_ids)
    report['jobs'] = IngestJob.objects.filter(Q(event_id__in=event_ids) | Q(created_by__in=users)).delete()[0]
    from events.models import Event
    from platform_admin.models import deleting_test_billing
    with deleting_test_billing():  # the run's own test invoices and payments go too (dev only; production refuses)
        for event in Event.objects.filter(pk__in=event_ids):
            _delete(event)
            report['events'] += 1
        for user in users:
            _delete(user)
            report['accounts'] += 1
    run.cleaned_at = timezone.now()
    run.summary = {**(run.summary or {}), 'cleanup': report}
    run.save(update_fields=['cleaned_at', 'summary'])
    log.info('server.journey.cleanup', f'Customer journey {run.token}: deleted {report["events"]} events, '
             f'{report["accounts"]} accounts, {report["prospects"]} prospects, {report["stripe_customers"]} Stripe '
             'test customers', run=run.token, ms=round((time.monotonic() - started) * 1000),
             **{k: v for k, v in report.items()})
    return report
