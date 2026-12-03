"""See it work (/see-it-work/, owner Dec 2, 2026): both sides of Attnd as a scroll story, "Watch us build yours",
the remote-control demo (home/sandbox.py) and the embed widget for organizers' own sites (/embed/<code>/).

Every view here is public (home.urls is a public_include); the sandbox ones find the visitor's copy from a signed
cookie and answer 404 without one. docs/web/home-and-onboarding.md → See it work."""

import uuid
from functools import wraps

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csp import csp_override, csp_report_only_override
from django.views.decorators.http import require_GET, require_POST

from home import sandbox, story_page as story

NOINDEX = 'noindex, nofollow'


def see_it_work_only(view):
    """404 while See it work is off (`SEE_IT_WORK`, story_page.enabled)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not story.enabled():
            raise Http404('Not here')
        return view(request, *args, **kwargs)
    return wrapper


def _site_url():
    return getattr(settings, 'SITE_URL', 'https://attnd.app').rstrip('/')


def _demo():
    from attnd.links import open_in_app_links
    from events.apis import demo_event
    demo = demo_event()
    if demo is None:
        return None
    return {'code': demo.event_code, 'name': demo.name, 'qr': reverse('join:join_qr', args=[demo.event_code]),
            'open': open_in_app_links(demo)}


def _sandbox_context(box):
    if box is None:
        return None
    from attnd.links import qr_svg
    from django.utils.safestring import mark_safe
    links = sandbox.links(box)
    svg = qr_svg(links['join'], box_size=8)
    return {'code': box.event.event_code, 'name': box.event.name, 'open': links['open'],
            'qr_svg': mark_safe(svg[svg.find('<svg'):]), 'status': sandbox.status(box)}  # inline: no XML header


@see_it_work_only
@require_GET
def see_it_work(request):
    """The page. ?build=<job id>: the signed-in visitor's own import as the story (after the composer)."""
    from home import onboarding
    from home.models import HomeMetric
    HomeMetric.add('story_view')
    build = None
    job_id = request.GET.get('build', '')
    try:
        job = story.build_job(request.user, uuid.UUID(job_id)) if job_id else None
    except ValueError:  # Not logged: a malformed id in the address shows the page without it
        job = None
    if job is not None:
        build = {'url': reverse('home:story_build', args=[job.pk]), 'status': story.build_status(job)}
    box = _sandbox_context(sandbox.current(request))
    context = {
        'story': story.load(), 'site_url': _site_url(), 'placeholders': onboarding.PLACEHOLDERS,
        'placeholders_short': onboarding.PLACEHOLDERS_SHORT,
        'build': build, 'sandbox': box, 'demo': _demo(),
        'buttons': box['status']['buttons'] if box else sandbox.buttons(None),
        'refused': request.GET.get('sandbox', '') if request.GET.get('sandbox') in ('full', 'rate_limited',
                                                                                     'no_demo', 'error') else '',
        'free_limit': int(getattr(settings, 'FREE_DEVICE_LIMIT', 20)),
    }
    return render(request, 'home/see_it_work.html', context)


def _json_or_back(request, data, status=200, box=None):
    """fetch() gets JSON; the plain form (no JavaScript) goes back to the section."""
    wants_json = 'application/json' in request.headers.get('Accept', '')
    if wants_json:
        response = JsonResponse(data, status=status)
    else:
        query = f'?sandbox={data["refused"]}' if data.get('refused') else ''
        response = redirect(reverse('home:see_it_work') + query + '#remote')
    response['X-Robots-Tag'] = NOINDEX
    response['Cache-Control'] = 'no-store'
    if box is not None:
        sandbox.remember(response, box)
    return response


@see_it_work_only
@require_POST
def sandbox_start(request):
    """Make the visitor's copy of DEMO (or keep the one they have)."""
    from attnd.ratelimit import client_ip
    from home.models import HomeMetric
    box = sandbox.current(request)
    if box is None:
        box, reason = sandbox.create(client_ip(request))
        if box is None:
            return _json_or_back(request, {'refused': reason, 'demo': _demo()}, status=200)
        HomeMetric.add('sandbox_created')
    context = _sandbox_context(box)
    return _json_or_back(request, {'code': context['code'], 'name': context['name'], 'open': context['open'],
                                   'qr_svg': str(context['qr_svg']), 'status': context['status']}, box=box)


@see_it_work_only
@require_POST
def sandbox_action(request):
    """One of the fixed buttons on the visitor's own copy."""
    from attnd.ratelimit import RateLimit, client_ip
    from home.models import HomeMetric
    box = sandbox.current(request)
    if box is None:
        if 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({'error': 'Your demo has ended. Start a new one.', 'ended': True}, status=404)
        return redirect(reverse('home:see_it_work') + '#remote')
    limit, ip = RateLimit('sandbox_action_ip'), client_ip(request)
    key = request.POST.get('action', '')
    if limit.exceeded(ip):
        return _json_or_back(request, {'error': 'That’s a lot of changes. Try again in a few minutes.',
                                       'status': sandbox.status(box)}, status=429)
    limit.hit(ip)
    ok, message = sandbox.apply(box, key)
    if ok:
        HomeMetric.add('sandbox_action', key)
    return _json_or_back(request, {'ok': ok, 'error': message, 'status': sandbox.status(box)},
                         status=200 if ok else 400)


@see_it_work_only
@require_GET
def sandbox_state(request):
    """The page's poll: has the phone joined, does it have the latest change."""
    box = sandbox.current(request)
    if box is None:
        return JsonResponse({'ended': True}, status=404)
    response = JsonResponse(sandbox.status(box))
    response['Cache-Control'] = 'no-store'
    response['X-Robots-Tag'] = NOINDEX
    return response


@see_it_work_only
@require_GET
def sandbox_qr(request):
    """The visitor's preview join QR as an SVG file (the page inlines the same code)."""
    from attnd.links import qr_svg
    box = sandbox.current(request)
    if box is None:
        raise Http404
    response = HttpResponse(qr_svg(sandbox.links(box)['join'], box_size=12), content_type='image/svg+xml')
    response['Cache-Control'] = 'private, no-store'
    response['X-Robots-Tag'] = NOINDEX
    return response


@see_it_work_only
@require_GET
def story_build(request, job_id):
    """"Watch us build yours": the signed-in visitor's own import, polled by the page."""
    job = story.build_job(request.user, job_id)
    if job is None:
        return JsonResponse({'error': 'Not found'}, status=404)
    response = JsonResponse(story.build_status(job))
    response['Cache-Control'] = 'no-store'
    return response


def _embed_csp(policy):
    """The site's policy with any site allowed to frame the page (this view only)."""
    return {**policy, 'frame-ancestors': ['*']} if policy else policy


@require_GET
@xframe_options_exempt
@csp_report_only_override(_embed_csp(settings.SECURE_CSP_REPORT_ONLY))
@csp_override(_embed_csp(settings.SECURE_CSP))
def embed(request, event_code):
    """The embed widget organizers put on their own site (an iframe): a mini attendee story with the event's join QR
    and Open in Attnd. Only published, listed events; never test, showcase or draft events."""
    from attnd.links import join_url, open_in_app_links
    from home import onboarding
    from home.models import HomeMetric
    event = story.embed_event(event_code)
    if event is None:
        raise Http404
    HomeMetric.add('embed_view', event.event_code)
    response = render(request, 'home/embed.html', {
        'event': event, 'dates': onboarding._dates(event), 'join': join_url(event), 'open': open_in_app_links(event),
        'qr': reverse('join:join_qr', args=[event.event_code]), 'site_url': _site_url(),
        'see_it_work': story.enabled()})  # "Made with Attnd" goes to See it work, else the home page
    response['X-Robots-Tag'] = NOINDEX
    return response
