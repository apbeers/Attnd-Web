"""The clickable prototype (/see-it-work/try/) and the per-prospect pitch pages (/for/<token>/), owner Dec 3, 2026.

Every view here is public (home.urls is a public_include, attnd/tests_public.py lists them). Pitch pages are noindex,
out of the sitemap, never cached, sent with no referrer, and answer a friendly 404 for an unknown, revoked or expired
link (prospects/pitch_page.py). Their counts are anonymous. docs/web/home-and-onboarding.md → Pitch pages and the
prototype; docs/web/prospects.md → Pitch pages."""

import json

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from home import prototype

NOINDEX = 'noindex, nofollow, noarchive'


def _site_url():
    return getattr(settings, 'SITE_URL', 'https://attnd.app').rstrip('/')


@require_GET
def try_prototype(request):
    """The prototype on its own page (linked from See it work; 404 while See it work is off, SEE_IT_WORK). Its images
    (try_image) stay, since every pitch page embeds the prototype."""
    from home import story_page
    if not story_page.enabled():
        raise Http404('Not here')
    from home.models import HomeMetric
    HomeMetric.add('try_view')
    return render(request, 'home/try.html', {'proto': prototype.data(), 'site_url': _site_url(),
                                             'metric_url': reverse('home:metric'), 'see_it_work': True})


@require_GET
def try_image(request, app, screen):
    """One captured app screen (WebP, shipped next to the platform graph by the deploy)."""
    file = prototype.image_file(app, screen)
    if file is None:
        raise Http404('No such screen')
    response = FileResponse(file.open('rb'), content_type='image/webp')
    response['Cache-Control'] = 'public, max-age=86400'
    return response


# ---------------------------------------------------------------------------
# Pitch pages
# ---------------------------------------------------------------------------

def _is_staff(request):
    user = getattr(request, 'user', None)
    return bool(user is not None and user.is_authenticated and user.has_perm('prospects.view_prospect'))


def _counts(request):
    """Count this visit? Not bots (the join pages' rule) and not signed-in staff checking their own link."""
    from join.views import client_kind
    return not _is_staff(request) and client_kind(request.headers.get('User-Agent') or '') != 'bot'


def _not_found(request):
    from home import story_page
    response = render(request, 'home/pitch_gone.html', {'site_url': _site_url(), 'see_it_work': story_page.enabled()},
                      status=404)
    response['X-Robots-Tag'] = NOINDEX
    response['Cache-Control'] = 'no-store'
    response['Referrer-Policy'] = 'no-referrer'
    return response


def _look(event):
    """The phone preview of their event (home/_phone.html's look): name, address, places, the next items, its theme."""
    from events import theme as T
    from home import onboarding
    theme = T.normalize(event.theme) or T.default_theme()
    tokens = T.tokens(theme['light'], 'light')
    places = list(event.location_set.filter(hidden=False).order_by('name').values_list('name', flat=True)[:3])
    items = list(event.scheduleditem_set.filter(hidden=False).order_by('start_time', 'name')
                 .values_list('name', flat=True)[:3])
    city, _ = onboarding.card_city(event)
    return {'key': 'pitch', 'name': event.name, 'address': city or (event.address or '')[:60],
            'places': places or ['Main entrance', 'Info booth', 'Food court'],
            'items': items or ['Gates open'],
            'style': ';'.join(f'--ph-{k}:{v}' for k, v in (
                ('brand', tokens['--color-brand']), ('on', tokens['--color-on-brand']),
                ('soft', tokens['--color-brand-soft']), ('text', tokens['--color-brand-text']),
                ('accent', theme['light']['tertiary'])))}


# Their event's name in the See it work steps where it reads naturally (else the manifest's own text).
STEP_TEXT = {
    'scan': 'On the poster at the gate of {name}, your flyer or your website. Any phone camera works.',
    'home': 'Before the gates open: the countdown to {name}, what’s on and each attendee’s own plan.',
    'map': 'Every stage, stand and restroom of {name} on one map, with walking times.',
    'urgent': 'When plans change, everyone at {name} knows at once.',
    'ask': 'Attendees ask and get answers on their phone, from {name}’s own details.',
    'wrap': 'That’s a wrap. See you at {name} next year.',
}


def _steps(event):
    from home import story_page
    steps = []
    for s in story_page.load()['tracks']['going']['steps']:
        text = STEP_TEXT.get(s['id'])
        steps.append({**s, 'text': text.format(name=event.name) if text else s['text']})
    return steps


def _price(value):
    """platform_admin.plans.price_label's format: $299, $12.50."""
    return f'${value:,.0f}' if value == int(value) else f'${value:,.2f}'


def _prices(event=None):
    """The plans' prices from the Platform admin's settings (events.hooks.platform_settings: the one source), or the
    event's own where staff gave it one (events.hooks.event_override; platform_admin.plans.prices(event))."""
    from events import hooks
    s = hooks.platform_settings()
    own = hooks.event_override(event) if event is not None else None
    standard = getattr(own, 'standard_price_usd', None)
    studio = getattr(own, 'studio_price_usd', None)
    return {'free_limit': int(getattr(settings, 'FREE_DEVICE_LIMIT', 20)),
            'standard': _price(s.standard_price_usd if standard is None else standard),
            'studio': _price(s.studio_price_usd if studio is None else studio)}


@require_GET
def pitch_page(request, token):
    """attnd.app/for/<token>/: one prospect's pitch page."""
    from attnd.links import join_url, open_in_app_links, qr_svg
    from django.utils.safestring import mark_safe
    from home import onboarding
    from home import story_page
    from prospects import claims, pitch_page as pages
    page = pages.find(token)
    if page is None:
        return _not_found(request)
    if _counts(request):
        pages.count(page, 'view')
        pages.alert_opened(page.prospect, 'page')  # the staff alert (kind `pitch`): once a day per prospect
    event = page.prospect.event
    cover, credit = onboarding._cover(event)
    city, _ = onboarding.card_city(event)
    svg = qr_svg(join_url(event), box_size=8)
    claim = claims.claimable(event.event_code)
    context = {
        'event': event, 'name': event.name, 'dates': onboarding._dates(event), 'city': city, 'cover': cover,
        'credit': credit, 'look_list': [_look(event)], 'join': join_url(event), 'open': open_in_app_links(event),
        'qr_svg': mark_safe(svg[svg.find('<svg'):]),  # our own SVG, inline (no XML header)
        'steps': _steps(event), 'proto': prototype.data(), 'prices': _prices(event),
        'claim_url': reverse('home:claim', args=[event.event_code]) if claim else '',
        'contact_email': getattr(settings, 'CONTACT_EMAIL', ''), 'site_url': _site_url(),
        'count_url': reverse('home:pitch_metric', args=[page.token]),
        'see_it_work': story_page.enabled(),  # off: the prototype stays, links to the hidden page don't
    }
    response = render(request, 'home/pitch.html', context)
    response['X-Robots-Tag'] = NOINDEX
    response['Cache-Control'] = 'no-store'
    response['Referrer-Policy'] = 'no-referrer'
    return response


@csrf_exempt
@require_POST
def pitch_metric(request, token):
    """The page's anonymous taps (sendBeacon): prototype tap, QR shown, CTA clicked. Always 204: an unknown link
    learns nothing."""
    from attnd.ratelimit import RateLimit, client_ip
    from prospects import pitch_page as pages
    limit, ip = RateLimit('home_metric_ip'), client_ip(request)
    if not limit.exceeded(ip) and not _is_staff(request):
        limit.hit(ip)
        try:
            data = json.loads(request.body or b'{}')
        except (ValueError, UnicodeDecodeError):  # Not logged: a malformed beacon counts nothing
            data = {}
        what = str(data.get('what', '')) if isinstance(data, dict) else ''
        if what in ('tap', 'qr', 'cta'):
            pages.count(pages.find(token), what)
    response = HttpResponse(status=204)
    response['X-Robots-Tag'] = NOINDEX
    return response
