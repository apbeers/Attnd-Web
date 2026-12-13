"""Platform → Journeys and Platform → Geo block (platform admins; docs/web/platform-and-billing.md → Journeys and
docs/web/security.md → Rough location and geo-block monitoring).

- **Journeys** (`platform:journeys`): the funnel, the drop-off points and the sessions of the journeys that started in
  a window; `?who=humans|bots|all` (likely humans by default: the bot score), `?days=7|30|90` or `?start=&end=`
  (YYYY-MM-DD, the owner's days), `?source=` (a utm_source or referring host, `direct`), `?device=`, `?country=`,
  `?stage=` (sessions that stopped there), `?flow=` (sessions behind a page, link or drop-off of the visitor flow:
  journey_flow tokens), `?page=`.
- **A session** (`platform:journey`): one journey's timeline.
- **Geo block** (`platform:geo_block`): what geo-blocking would have refused (`?days=`, `?country=`).
All three draw components (platform_admin/journey_components.py), which the chat and the MCP cards draw too.
"""
from django.http import Http404
from django.shortcuts import render

from agent.registry import agent_action
from attnd.permissions import requires
from platform_admin import bot_score, journey_stats

ADMIN = 'platform_admin.change_platformsettings'


@agent_action('platform_journeys', 'Visitor journeys (platform admins): the funnel from attnd.app into the console, '
              'where visitors drop off, and their sessions.',
              help='?who=humans|bots|all (likely humans by default, by the bot score), '
                   '?days=7|30|90 or ?start=&end= (YYYY-MM-DD), ?source= (utm_source or referring host, or direct), '
                   '?device=desktop|ios|android, ?country= (ISO code), ?stage= (sessions that stopped at that stage), '
                   '?flow= (sessions behind a page, link or drop-off of the visitor flow), ?page=. Each session opens its timeline (platform_journey). The journey_* reads return the same '
                   'as data.',
              kind='read')
@requires(ADMIN)
def journeys_page(request):
    f = journey_stats.filters_of(request.GET)
    return render(request, 'platform_admin/journeys.html', {
        'filters': f, 'page': request.GET.get('page') or 1, 'options': journey_stats.options(f),
        'window': journey_stats.window(f['days'], f['start'], f['end']), 'threshold': bot_score.THRESHOLD,
        'day_choices': [('7', 'Last 7 days'), ('30', 'Last 30 days'), ('90', 'Last 90 days')]})


@agent_action('platform_journey', "One visitor's journey (platform admins): each page and step with its time and the "
              'time spent, where they stopped, their account.',
              kind='read')
@requires(ADMIN)
def journey_page(request, journey_id):
    from platform_admin.models import Journey
    journey = Journey.objects.select_related('user').filter(pk=journey_id).first()
    if journey is None:
        raise Http404
    return render(request, 'platform_admin/journey.html', {'journey': journey})


@agent_action('platform_geo_block', 'Geo-block monitor (platform admins): requests from outside the US that blocking '
              'would have refused; nothing is blocked.',
              help='?days= (1-90, default 7), ?country= (ISO code). Per country and route with first and last seen; '
                   'never IP addresses.',
              kind='read')
@requires(ADMIN)
def geo_block_page(request):
    try:
        days = max(1, min(int(request.GET.get('days') or 7), 90))
    except ValueError:  # Not logged: a bad ?days= is the default week
        days = 7
    return render(request, 'platform_admin/geo_block.html', {
        'days': days, 'country': (request.GET.get('country') or '').upper()[:2]})
