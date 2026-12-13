"""Platform → Journeys and Geo block as components (platform admins: change_platformsettings, like Visitors): the
funnel with what stands out, the visitor flow (every journey, Sankey-like), the drop-offs, the sessions list, one
session's timeline, and the geo-block monitor. The pages draw them (platform_admin/views_journeys.py) and so do the
Ask Attnd chat and the MCP App cards: there a session's link opens its timeline in the card (its `page`), and a card
shows the default window (the last 30 days); the reads (platform_admin/reads.py) take every filter. Imported by
platform_admin/components.py."""
from urllib.parse import urlencode

from django.http import Http404
from django.urls import reverse

from console.components import component
from platform_admin import journey_stats as S

ADMIN = 'platform_admin.change_platformsettings'
CHAT_ROWS = 12


def _needs(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm(ADMIN)):
        raise Http404


def _query(f, **extra):
    f = {**f, 'who': '' if f.get('who') == 'humans' else f.get('who')}  # likely humans is the default
    keep = {k: v for k, v in {**f, **extra}.items() if v and k in ('days', 'start', 'end', 'who', 'source',
                                                                    'device', 'country', 'stage', 'flow',
                                                                    'page')}
    return ('?' + urlencode(keep)) if keep else ''


@component('journey_funnel', 'Visitor funnel', 'Platform admins: how far visitors get, from attnd.app to an account, '
           'an event, publishing and paying.',
           help='Stages count journeys that started in the window and reached that stage or a later one, with the share '
                'of all, from the stage before and how many stopped there, plus a few sentences on where they drop '
                'off. Likely humans only by default (the bot score); the page filters by who (humans, bots, all), '
                'dates, source, device and country (the chat: likely humans, the last 30 days).',
           ids=(), audience='superuser', permission=ADMIN, opens=('platform:journeys',),
           page=lambda ids: reverse('platform:journeys'))
def journey_funnel(user, filters=None):
    _needs(user)
    f = S.filters_of(filters)
    data = S.funnel(f)
    url = reverse('platform:journeys')
    for s in data['stages']:
        s['sessions_url'] = url + _query(f, stage=s['key']) + '#sessions'
    insights = S.insights(f)['insights'] if data['visitors'] else []
    bots_url = url + _query(f, who='bots') if data['who'] == 'humans' and data['split']['bots'] else ''
    return {'name': 'Visitor funnel', **data, 'insights': insights, 'url': url + _query(f), 'bots_url': bots_url}


@component('journey_dropoffs', 'Drop-off points', 'Platform admins: where visitors stop: their last page and step, '
           'overall and per funnel stage.',
           help="Journeys that started in the window, stopped before paying and haven't been seen for 30 minutes.",
           ids=(), audience='superuser', permission=ADMIN, page=lambda ids: reverse('platform:journeys'))
def journey_dropoffs(user, filters=None):
    _needs(user)
    f = S.filters_of(filters)
    data = S.dropoffs(f)
    url = reverse('platform:journeys')
    for s in data['by_stage']:
        s['sessions_url'] = url + _query(f, stage=s['stage']) + '#sessions'
    return {'name': 'Drop-off points', **data, 'url': url + _query(f)}


@component('journey_flow_all', 'Visitor flow', 'Platform admins: the pages all visitors went through, step by step, '
           'where they went next and where they left.',
           help='Step 1, 2, 3… (the first pages of each journey, a page repeated right after itself once): the most '
                'common pages at each step with their visitors, the rest as Other; links sized by how many went from '
                'one to the next; at each page how many left here (no page after it) and their share; milestones '
                '(account, event, published, paid) marked. A page, link or drop-off opens the sessions behind it. '
                'The latest 3,000 journeys of the window; likely humans by default (the chat: the last 30 days).',
           ids=(), audience='superuser', permission=ADMIN, page=lambda ids: reverse('platform:journeys'))
def journey_flow_all(user, filters=None):
    from platform_admin import journey_flow
    _needs(user)
    f = {**S.filters_of(filters), 'flow': '', 'stage': ''}
    data = journey_flow.aggregate(f)
    url = reverse('platform:journeys')

    def link(token):
        return url + _query(f, flow=token) + '#sessions'
    labels = {(c['step'], n['name']): n['label'] for c in data['columns'] for n in c['nodes']}
    for c in data['columns']:
        for n in c['nodes']:
            n['url'], n['left_url'] = link(n['flow']), link(n['flow'] + '|') if n['left'] else ''
            n['next'] = [{**k, 'url': link(k['flow']), 'label': labels[(k['step'] + 1, k['to'])]}
                         for k in data['links'] if k['step'] == c['step'] and k['from'] == n['name']][:3]
    return {'name': 'Visitor flow', **data, 'chart': journey_flow.chart(data, link), 'url': url + _query(f),
            'limit': journey_flow.COMMON_JOURNEYS}


@component('journey_sessions', 'Visitor sessions', "Platform admins: visitors' journeys, latest first: source, "
           'device, place, how far they got, their account.',
           help='Each opens its timeline and shows its bot score. The page pages through the window and filters by '
                'who (likely humans by default, bots, all), stage (where they stopped), source, device and country; '
                'the chat shows the latest 12 likely humans.',
           ids=(), audience='superuser', permission=ADMIN, detail='journey_timeline',
           page=lambda ids: reverse('platform:journeys'))
def journey_sessions(user, filters=None, page=1, surface_rows=None):
    _needs(user)
    f = S.filters_of(filters)
    try:
        page = max(1, int(page or 1))
    except (TypeError, ValueError):  # Not logged: a bad ?page= is the first page
        page = 1
    size = surface_rows or (S.PAGE_SIZE if filters is not None else CHAT_ROWS)
    data = S.sessions(f, limit=size, offset=(page - 1) * size)
    url = reverse('platform:journeys')
    pages = max(1, -(-data['total'] // size))
    return {'name': 'Visitor sessions', **data, 'page': page, 'pages': pages, 'flow': f['flow'],
            'all_url': url + _query({**f, 'flow': ''}) + '#sessions' if f['flow'] else '',
            'prev_url': url + _query(f, page=page - 1 if page > 2 else '') + '#sessions' if page > 1 else '',
            'next_url': url + _query(f, page=page + 1) + '#sessions' if page < pages else '',
            'url': url + _query(f) + '#sessions'}


@component('journey_timeline', 'Visitor session', "Platform admins: one visitor's journey step by step, where they "
           'stopped and their account.',
           help='Pages and key moments with times and time spent, split into visits (a pause of 30 minutes starts a '
                'new one). Source, device, rough place (city, '
                'region, country from DB-IP; never the IP address), the network owner, the funnel stages it '
                'reached, and its bot score with the reasons.',
           ids=('journey_id',), audience='superuser', permission=ADMIN,
           page=lambda ids: reverse('platform:journey', args=[ids['journey_id']]))
def journey_timeline(user, journey_id=None, journey=None):
    from platform_admin.models import Journey
    _needs(user)
    journey = journey or Journey.objects.select_related('user').filter(pk=journey_id).first()
    if journey is None:
        raise Http404
    return {'name': f'Visitor #{journey.pk}', **S.timeline(journey), 'back_url': reverse('platform:journeys')}


@component('geo_block_report', 'Geo-block monitor', 'Platform admins: requests from outside the US that blocking '
           'would have refused (nothing is blocked), by country and route.',
           help='Counts per country and route for the last 7 days, first and last seen, with the mode (monitor) and '
                'the DB-IP database in use. Never IP addresses. Stripe, Mailgun, MCP / OAuth, /.well-known/, the '
                'health check and search crawlers are never counted.',
           ids=(), audience='superuser', permission=ADMIN, page=lambda ids: reverse('platform:geo_block'))
def geo_block_report(user, days=7, country=''):
    from django.utils.dateparse import parse_datetime
    from django.utils import timezone

    from platform_admin import geo_block
    _needs(user)
    data = geo_block.report(days, country)
    tz = S._zone()

    def local(iso):
        return f'{timezone.localtime(parse_datetime(iso), tz):%b %-d, %H:%M}'
    for r in data['rows']:
        r['first'], r['last'] = local(r['first_seen']), local(r['last_seen'])
    top = max((c['count'] for c in data['countries']), default=0) or 1
    for c in data['countries']:
        c['bar'] = round(100 * c['count'] / top)
    return {'name': 'Geo-block monitor', **data, 'rows': data['rows'][:100], 'zone': tz.key,
            'url': reverse('platform:geo_block')}
