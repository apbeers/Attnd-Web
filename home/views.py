import json
import os

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from attnd.public import public
from design.brand import brand_response
from home import onboarding


def _release() -> str:
    """The deployed Heroku release ("v123"), set only with the runtime-dyno-metadata feature; else empty."""
    return os.getenv('HEROKU_RELEASE_VERSION', '')


def _structured_data(site_url):
    """schema.org for search engines: the organization (with its profiles, SOCIAL_PROFILES, once they exist), the
    site and the apps."""
    same_as = [u.strip() for u in (getattr(settings, 'SOCIAL_PROFILES', '') or '').split(',') if u.strip()]
    org = {'@context': 'https://schema.org', '@type': 'Organization', 'name': 'Attnd', 'url': f'{site_url}/',
           'logo': f'{site_url}/icon-512.png'}
    if same_as:
        org['sameAs'] = same_as
    return json.dumps([
        org,
        {'@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Attnd', 'url': f'{site_url}/'},
        {'@context': 'https://schema.org', '@type': 'SoftwareApplication', 'name': 'Attnd',
         'applicationCategory': 'LifestyleApplication', 'operatingSystem': 'iOS, Android',
         'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'USD'},
         'description': 'Live maps, schedules and updates for events, built from your website or flyer.'},
    ]).replace('</', '<\\/')


def home(request):
    """/: signed-in people go straight to the console (owner, Nov 21, 2026); /home/ always shows the home page."""
    if request.user.is_authenticated and request.path == '/':
        return redirect('console:dashboard')
    site_url = getattr(settings, 'SITE_URL', 'https://attnd.app').rstrip('/')
    context = onboarding.page_context(request)
    from home import story_page
    context.update(release=_release(), site_url=site_url, structured_data=_structured_data(site_url),
                   see_it_work=story_page.enabled())  # the nav link only while See it work is on (SEE_IT_WORK)
    return render(request, 'home/home.html', context)


@public
def brand_public(request):
    """The public brand center (batch 7; staff see the same at Platform → Brand)."""
    return brand_response(request, 'home/brand_public.html')


@public
def bot(request):
    """AttndBot: who reads organizers' websites for the AI import, how, and how to stop it (attnd/fetch.py)."""
    from attnd.fetch import USER_AGENT
    return render(request, template_name='home/bot.html',
                  context={'user_agent': USER_AGENT, 'contact_email': getattr(settings, 'CONTACT_EMAIL', ''),
                           'site_url': getattr(settings, 'SITE_URL', 'https://attnd.app').rstrip('/')})


def privacy(request):
    return render(request, template_name='home/privacy.html',
                  context={'contact_email': getattr(settings, 'CONTACT_EMAIL', ''),
                           'site_url': getattr(settings, 'SITE_URL', 'https://attnd.app').rstrip('/')})


@require_POST
def start(request):
    """The composer: keep what the visitor gave, then sign up (or straight on to the console when signed in), where
    it becomes their AI import (home.onboarding.consume)."""
    from attnd.ratelimit import RateLimit, client_ip
    from home.models import HomeMetric
    from home import story_page
    # See it work's "Watch us build yours" (only while that page is on, SEE_IT_WORK)
    story = request.POST.get('next') == onboarding.NEXT_STORY and story_page.enabled()
    back = reverse('console:dashboard') if request.user.is_authenticated else reverse('home:home_page') + '#try'
    if story:
        back = reverse('home:see_it_work') + '#build'
    limit = RateLimit('pending_import_ip')
    if limit.exceeded(client_ip(request)):
        messages.error(request, 'That’s a lot of events in an hour. Try again a little later.')
        return redirect(back)
    pending, error = onboarding.save_pending(request, request.POST.get('text', ''), request.FILES.get('upload'),
                                             request.POST.get('time_zone', ''))
    if error:
        messages.error(request, error)
        return redirect(back)
    limit.hit(client_ip(request))
    HomeMetric.add('submit', 'story' if story else '')
    # The visitor's journey (platform_admin/journeys.py records it after the response): what they gave, never the text.
    request.journey_marks = [('composer', 'file' if request.FILES.get('upload') else 'text')]
    if story:
        request.session[onboarding.NEXT_KEY] = onboarding.NEXT_STORY  # after consume: back to See it work
    if request.user.is_authenticated:
        return redirect('console:dashboard')
    return redirect(reverse('console:signup') + '?building=1')


@csrf_exempt
@require_POST
def metric(request):
    """Anonymous counts of the page's own taps (navigator.sendBeacon; no cookie, identifier or text is kept)."""
    from attnd.ratelimit import RateLimit, client_ip
    from home.models import HomeMetric
    limit = RateLimit('home_metric_ip')
    ip = client_ip(request)
    if not limit.exceeded(ip):
        limit.hit(ip)
        try:
            data = json.loads(request.body or b'{}')
        except (ValueError, UnicodeDecodeError):  # Not logged: a malformed beacon counts as empty
            data = {}
        if isinstance(data, dict):
            HomeMetric.add(str(data.get('name', ''))[:32], str(data.get('detail', ''))[:64])
    return HttpResponse(status=204)


@csrf_exempt
@require_POST
def journey_beacon(request):
    """journey.js: a section of a public page scrolled into view, or a tap on a counted button, for the visitor's
    journey (platform_admin/journeys.py records it on an existing journey only, never for DNT / GPC browsers). Only
    a step name and a short id from a fixed list are read; always 204."""
    from attnd.ratelimit import RateLimit, client_ip
    limit, ip = RateLimit('home_metric_ip'), client_ip(request)
    if not limit.exceeded(ip):
        limit.hit(ip)
        try:
            data = json.loads(request.body or b'{}')
        except (ValueError, UnicodeDecodeError):  # Not logged: a malformed beacon is ignored
            data = {}
        if isinstance(data, dict) and data.get('step') in ('section', 'cta'):
            request.journey_marks = [('beacon', (data['step'], str(data.get('detail') or '')[:40]))]
    return HttpResponse(status=204)


def near(request):
    """"Happening near <city>": the browser asked Google's Geolocation API for an approximate position from the
    visitor's IP (no prompt, home.js) and sends it here rounded to 0.1° (~10 km). The coordinates are never stored or
    logged; the city label it answers is kept as the visitor session's coarse city (platform_admin/visits.py)."""
    from attnd.ratelimit import RateLimit, client_ip
    try:
        lat, lng = round(float(request.GET['lat']), 1), round(float(request.GET['lng']), 1)
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError
    except (KeyError, ValueError):  # Not logged: missing or bad coordinates, answered 400
        return JsonResponse({'error': 'lat and lng are required numbers'}, status=400)
    limit, ip = RateLimit('home_near_ip'), client_ip(request)
    if limit.exceeded(ip):
        return JsonResponse({'error': 'Too many requests.'}, status=429)
    limit.hit(ip)
    near_you, _ = onboarding.gallery((lat, lng))
    html = ''.join(render_to_string('home/_card.html', {'c': c}, request=request) for c in near_you)
    request.visit_city = onboarding.near_place(near_you)  # the visitor session's coarse city (platform_admin/visits.py)
    return JsonResponse({'count': len(near_you), 'html': html, 'place': request.visit_city})


@login_required
def claim(request, event_code):
    """"Is this your event? Claim it": a prospect's test event. Never automatic: staff approve it in Prospects."""
    from prospects import claims
    event = claims.claimable(event_code)
    if event is None:
        raise Http404
    form = claims.ClaimForm(request.POST or None, initial={'email': request.user.email})
    if request.method == 'POST' and form.is_valid():
        ok, text = claims.request_claim(request.user, event, form.cleaned_data)
        (messages.success if ok else messages.error)(request, text)
        if ok:
            return redirect('console:dashboard')
    return render(request, 'home/claim.html', {'event': event, 'form': form})
