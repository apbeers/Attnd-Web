"""The customer journey's endpoints on dev (docs/system/journey.md): the run API the CI participants call and the
test festival website the run's imports read.

Every view is public at the URL level and guarded here: with JOURNEY_CI_KEY unset (production, local) or on
production whatever its config, each answers 404. The API needs `Authorization: Bearer <JOURNEY_CI_KEY>` (401
otherwise; `X-Journey-Key` works too); the test site needs no key (the AI import's crawler reads it) but answers only for a run that is still
open (`runs.live`).
"""
import json
from functools import wraps

from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from attnd.public import public
from journey import runs, site
from journey.models import JourneyRun


def _on():
    if not runs.enabled():
        raise Http404


def _bearer(request):
    """The key: `X-Journey-Key`, or `Authorization: Bearer` (a proxy that owns Authorization for the host, like a
    cloud agent's, still lets the first through)."""
    if request.headers.get('X-Journey-Key'):
        return request.headers['X-Journey-Key'].strip()
    auth = request.headers.get('Authorization', '')
    return auth[7:].strip() if auth.lower().startswith('bearer ') else ''


def api(methods):
    """A run-API view: on (404 otherwise), the key (401), JSON in and out, the run by token (404) when the URL names
    one."""
    def wrap(view):
        @public
        @csrf_exempt
        @never_cache
        @wraps(view)
        def inner(request, *args, **kwargs):
            _on()
            if not runs.key_ok(_bearer(request)):
                return JsonResponse({'error': 'unauthorized'}, status=401)
            if request.method not in methods:
                return JsonResponse({'error': 'method not allowed'}, status=405)
            body = {}
            if request.method == 'POST' and request.body:
                try:
                    body = json.loads(request.body)
                except ValueError:  # Not logged: a malformed body from CI, answered 400
                    return JsonResponse({'error': 'the body is not JSON'}, status=400)
                if not isinstance(body, dict):
                    return JsonResponse({'error': 'the body must be a JSON object'}, status=400)
            if 'token' in kwargs:
                run = JourneyRun.objects.filter(token=kwargs.pop('token')).first()
                if run is None:
                    return JsonResponse({'error': 'no such run'}, status=404)
                kwargs['run'] = run
            return view(request, body, *args, **kwargs)
        return inner
    return wrap


@api(('POST',))
def create_run(request, body):
    run = runs.create(refs=body.get('refs'), options=body.get('options'), ci_url=body.get('ci_url', ''),
                      web_sha=str(body.get('web_sha') or ''))
    return JsonResponse(runs.describe(run), status=201)


@api(('GET',))
def run_detail(request, body, run):
    return JsonResponse(runs.describe(run))


@api(('POST',))
def run_event(request, body, run):
    """The web journey names the attendees' event (one of the run's own) once it is published."""
    event = runs.own_event(run, body.get('code') or body.get('id'))
    if event is None:
        return JsonResponse({'error': 'not an event this run made'}, status=404)
    runs.set_event(run, event)
    return JsonResponse(runs.describe(run))


@api(('POST',))
def run_price(request, body, run):
    """The stripe.pay step gives the run's event its own plan price (set_event_price's rule: $0.50 or more), so the
    customer pays an event price through Checkout as the owner's live 50-cent test does."""
    from decimal import Decimal, InvalidOperation

    from platform_admin import plans
    event = runs.own_event(run, body.get('code') or body.get('id'))
    if event is None:
        return JsonResponse({'error': 'not an event this run made'}, status=404)
    kind = body.get('plan')
    try:
        price = Decimal(str(body.get('price')))
    except InvalidOperation:  # Not logged: a bad price from CI, answered 400
        price = None
    if kind not in (plans.STANDARD, plans.STUDIO) or price is None or price < plans.MIN_EVENT_PRICE:
        return JsonResponse({'error': 'plan standard or studio and a price of 0.50 or more'}, status=400)
    now, voided = plans.set_event_price(event, kind, price, via='journey')
    return JsonResponse({'event': event.pk, 'plan': kind, 'price': f'{now:.2f}', 'voided': voided})


@api(('GET', 'POST'))
def run_marks(request, body, run):
    if request.method == 'POST':
        if not runs.live(run):
            return JsonResponse({'error': 'this run is closed'}, status=409)
        try:
            seq = runs.mark(run, body.get('participant', ''), body.get('step', ''), body.get('status', ''),
                            body.get('detail'))
        except ValueError as exc:  # Not logged: a bad mark from CI, answered 400 with the reason
            return JsonResponse({'error': str(exc)}, status=400)
        return JsonResponse({'seq': seq, 'marks': runs.marks(run)})
    try:
        since = int(request.GET.get('since') or 0)
    except ValueError:  # Not logged: a bad cursor reads every mark
        since = 0
    return JsonResponse({'run': run.token, 'status': run.status, 'event_code': run.event_code,
                         'marks': runs.marks(run, since)})


@api(('GET',))
def run_inspect(request, body, run):
    return JsonResponse(runs.inspect(run))


@api(('GET',))
def run_health(request, body, run):
    return JsonResponse(runs.health(run))


@api(('POST',))
def run_finish(request, body, run):
    runs.finish(run, str(body.get('status') or ''), body.get('summary'))
    return JsonResponse(runs.describe(run))


@api(('POST',))
def run_cleanup(request, body, run):
    return JsonResponse({'run': run.token, 'deleted': runs.cleanup(run)})


@api(('GET',))
def run_qr(request, body, run):
    """The attendees' event's join QR (PNG), the code a phone camera scans in phases 2–3."""
    from attnd.links import join_url, qr_png
    event = runs.own_event(run, run.event_code) if run.event_code else None
    if event is None:
        raise Http404
    return HttpResponse(qr_png(join_url(event), box_size=12), content_type='image/png')


# ---------------------------------------------------------------------------
# Attended runs: the owner's own phone (docs/system/journey.md → Attended runs)
# ---------------------------------------------------------------------------

def _attend_run(attend):
    _on()
    run = runs.run_for_attend(attend)
    if run is None:
        raise Http404
    return run


@public
@never_cache
def attend_page(request, attend):
    """The page the owner opens on a computer: the QR their phone scans (the event's join link with the attend token)
    and what the phone has reported so far. No key: the attend token is the page's only secret, and only an open
    attended run has one."""
    run = _attend_run(attend)
    event = runs.own_event(run, run.event_code) if run.event_code else None
    links = runs.attend_links(run, event)
    marks = [m for m in runs.marks(run) if m['participant'] in ('device', 'web')
             and (m['participant'] == 'device' or m['step'].startswith(('live.', 'attended.')))]
    response = render(request, 'journey/attend.html', {'run': run, 'event': event, 'links': links, 'marks': marks})
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


@public
@never_cache
def attend_qr(request, attend):
    """The attended run's QR (PNG): the event's join link with the attend token; 404 until the event is named."""
    from attnd.links import qr_png
    run = _attend_run(attend)
    event = runs.own_event(run, run.event_code) if run.event_code else None
    if event is None:
        raise Http404
    return HttpResponse(qr_png(runs.attend_links(run, event)['join'], box_size=10), content_type='image/png')


@public
@csrf_exempt
@never_cache
def attend_marks(request, attend):
    """POST {step, status, detail} from the owner's phone (dev / debug builds only post it): participant `device`,
    steps `device.…`. The attend token in the URL is the credential; 404 once the run is closed."""
    run = _attend_run(attend)
    if request.method != 'POST':
        return JsonResponse({'error': 'method not allowed'}, status=405)
    try:
        body = json.loads(request.body or b'{}')
        seq = runs.device_mark(run, body.get('step'), body.get('status') or 'done', body.get('detail'))
    except (ValueError, AttributeError) as exc:  # Not logged: a malformed mark from a test phone, answered 400
        return JsonResponse({'error': str(exc)[:200]}, status=400)
    return JsonResponse({'seq': seq})


# ---------------------------------------------------------------------------
# The test festival website
# ---------------------------------------------------------------------------

def _site_run(token):
    _on()
    run = JourneyRun.objects.filter(token=token).first()
    if run is None or not runs.live(run) or run.cleaned_at:
        raise Http404
    return run


def _page(request, token, page, title=''):
    run = _site_run(token)
    response = render(request, 'journey/site.html', {
        'f': site.festival(run.started_at), 'page': page, 'page_title': title,
        'base': request.path[:request.path.index(token) + len(token) + 1]})
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


@public
def site_home(request, token):
    return _page(request, token, 'home')


@public
def site_schedule(request, token):
    return _page(request, token, 'schedule', 'Schedule')


@public
def site_map(request, token):
    return _page(request, token, 'map', 'Map and places')


@public
def site_faq(request, token):
    return _page(request, token, 'faq', 'FAQ')


@public
def site_pdf(request, token):
    run = _site_run(token)
    return HttpResponse(site.schedule_pdf(site.festival(run.started_at)), content_type='application/pdf')


@public
def site_map_image(request, token):
    run = _site_run(token)
    return HttpResponse(site.map_png(site.festival(run.started_at)), content_type='image/png')
