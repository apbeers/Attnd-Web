"""Visitor journeys (platform_admin/journeys.py, journey_stats.py, journey_components.py; docs/web/platform-and-
billing.md → Journeys): a real visitor's way from attnd.app into the console, keyed by the attnd_v cookie and tied to
the account at sign-up; DNT / GPC, bots, staff and our CI leave nothing; the funnel, drop-offs, sessions, timeline
and insights for platform admins only (pages, components and reads); 90 days' retention."""
import json
import os
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agent import registry
from attnd import geoip
from attnd.testing import write_mmdb
from console.testing import TwoFactorClient
from events.models import Event
from platform_admin import journey_stats, journeys, visits
from platform_admin.models import Journey, JourneyStep

UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 '
      'Mobile/15E148 Safari/604.1')
AUSTIN = '8.8.8.8'


@override_settings(SITE_URL='https://dev.attnd.app', ALLOWED_HOSTS=['*'], GEO_BLOCK_MODE='off')
class JourneyCase(TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        path, asn = os.path.join(self.dir.name, 'city.mmdb'), os.path.join(self.dir.name, 'asn.mmdb')
        write_mmdb(path, [('8.8.8.0/24', {'city': {'names': {'en': 'Austin'}},
                                          'subdivisions': [{'names': {'en': 'Texas'}}], 'country': {'iso_code': 'US'}}),
                          ('3.5.0.0/16', {'city': {'names': {'en': 'Ashburn'}}, 'country': {'iso_code': 'US'}})])
        write_mmdb(asn, [('8.8.8.0/24', {'autonomous_system_number': 7922,
                                         'autonomous_system_organization': 'Comcast Cable Communications, LLC'}),
                         ('3.5.0.0/16', {'autonomous_system_number': 16509,
                                         'autonomous_system_organization': 'Amazon.com, Inc.'})])
        geoip.reset(path, asn)
        self.su = User.objects.create_user('su', 'boss@attnd.app', 'pw', is_superuser=True, is_staff=True)

    def tearDown(self):
        geoip.reset()
        self.dir.cleanup()

    def visit(self, client, path='/', method='get', **headers):
        return getattr(client, method)(path, secure=True, **{
            'HTTP_HOST': 'dev.attnd.app', 'HTTP_USER_AGENT': UA, 'HTTP_ACCEPT_LANGUAGE': 'en-US',
            'HTTP_X_FORWARDED_FOR': AUSTIN, 'HTTP_SEC_FETCH_MODE': 'navigate', **headers})

    def steps(self, journey=None):
        journey = journey or Journey.objects.get()
        return list(journey.journey_steps.order_by('at', 'id').values_list('step', flat=True))


class RecordingTests(JourneyCase):
    def test_landing_with_utm_referrer_and_place_no_ip(self):
        response = self.visit(self.client, '/?utm_source=Newsletter&utm_medium=email&utm_campaign=dec<script>',
                              HTTP_REFERER='https://news.ycombinator.com/item?id=1')
        cookie = response.cookies[visits.COOKIE].value
        journey = Journey.objects.get()
        self.assertEqual(journey.visitor, cookie[:32])
        self.assertEqual((journey.source, journey.medium, journey.campaign, journey.referrer),
                         ('newsletter', 'email', 'decscript', 'news.ycombinator.com'))
        self.assertEqual((journey.city, journey.region, journey.country, journey.client),
                         ('Austin', 'Texas', 'US', 'ios'))
        self.assertEqual((self.steps(), journey.landing), (['home'], '/'))
        self.assertEqual(self.visit(self.client, '/privacy/').status_code, 200)
        self.assertEqual(self.steps(), ['home', 'page'])
        journey.refresh_from_db()
        self.assertEqual(journeys.STAGES[journey.reached][0], 'explore')
        self.assertNotIn(AUSTIN, json.dumps(list(Journey.objects.values()), default=str))
        self.assertNotIn(AUSTIN, json.dumps(list(JourneyStep.objects.values()), default=str))

    def test_a_reload_is_one_step(self):
        self.visit(self.client, '/')
        self.visit(self.client, '/')
        self.assertEqual(self.steps(), ['home'])

    def test_dnt_gpc_bots_staff_and_ci_leave_nothing(self):
        r = self.visit(self.client, '/', HTTP_DNT='1')
        self.assertNotIn(visits.COOKIE, r.cookies)
        self.visit(self.client_class(), '/', HTTP_SEC_GPC='1')
        self.client_class().get('/', HTTP_HOST='dev.attnd.app', HTTP_USER_AGENT='Googlebot/2.1', secure=True)
        self.client_class().get('/', HTTP_HOST='dev.attnd.app', HTTP_ACCEPT_LANGUAGE='en', secure=True,
                                HTTP_USER_AGENT='Mozilla/5.0 attnd-ci journey')
        self.visit(self.client_class(), '/', HTTP_X_ATTND_AGENT='1')
        staff = TwoFactorClient()
        staff.force_login(self.su)
        self.visit(staff, '/')
        self.assertFalse(Journey.objects.exists())

    def test_beacon_whitelist(self):
        self.visit(self.client, '/')
        for step, detail in (('section', 'features'), ('section', 'cost'), ('cta', 'chip'), ('section', 'nope'),
                             ('cta', '<b>'), ('signup_complete', 'x')):
            r = self.visit(self.client, reverse('home:journey_beacon'), method='post',
                           data=json.dumps({'step': step, 'detail': detail}), content_type='application/json',
                           HTTP_REFERER='https://dev.attnd.app/')
            self.assertEqual(r.status_code, 204)
        self.assertEqual(self.steps(), ['home', 'section', 'pricing', 'cta'])
        # A beacon alone never starts a journey
        self.visit(self.client_class(), reverse('home:journey_beacon'), method='post',
                   data=json.dumps({'step': 'section', 'detail': 'features'}), content_type='application/json')
        self.assertEqual(Journey.objects.count(), 1)

    def test_signup_ties_the_account_and_key_moments_follow(self):
        self.visit(self.client, '/')
        owner = User.objects.create_user('maria', 'maria@riverfest.org', 'pw')
        self.client.force_login(owner)
        self.visit(self.client, reverse('console:dashboard'))
        journey = Journey.objects.get()
        self.assertEqual(journey.user, owner)
        self.assertIn('signup_complete', self.steps())
        event = Event.objects.create(name='River Fest', event_code='RIVRF', user=owner, start_time=timezone.now())
        event.status = Event.STATUS_PUBLISHED
        event.save(update_fields=['status'])
        event.save(update_fields=['status'])  # once
        journeys.user_step(owner.pk, 'checkout', 'pro')
        journeys.user_step(owner.pk, 'paid', 'pro')
        found = self.steps()
        self.assertEqual(found.count('published'), 1)
        self.assertEqual(found[-4:], ['event_created', 'published', 'checkout', 'paid'])
        journey.refresh_from_db()
        self.assertEqual(journeys.STAGES[journey.reached][0], 'paid')

    def test_an_older_account_signs_in_and_staff_never_counts(self):
        self.visit(self.client, '/')
        owner = User.objects.create_user('maria', 'maria@riverfest.org', 'pw')
        User.objects.filter(pk=owner.pk).update(date_joined=timezone.now() - timedelta(days=2))
        owner.refresh_from_db()
        self.client.force_login(owner)
        self.visit(self.client, reverse('console:dashboard'))
        self.assertIn('sign_in', self.steps())
        self.assertIsNone(journeys.user_step(self.su.pk, 'paid'))

    def test_import_signals(self):
        from scrape.models import IngestJob
        self.visit(self.client, '/')
        owner = User.objects.create_user('maria', 'maria@riverfest.org', 'pw')
        self.client.force_login(owner)
        self.visit(self.client, reverse('console:dashboard'))
        job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, created_by=owner, urls=['https://fest.example/'])
        job.status = IngestJob.DONE
        job.save()
        job.save()
        self.assertEqual(self.steps()[-2:], ['import_started', 'import_finished'])

    def test_purge(self):
        self.visit(self.client, '/')
        old = timezone.now() - timedelta(days=120)
        Journey.objects.update(last_at=old, started_at=old)
        Journey.purge()
        self.assertFalse(Journey.objects.exists())
        self.assertFalse(JourneyStep.objects.exists())


class ReportTests(JourneyCase):
    def seed(self):
        now = timezone.now()
        a = Journey.objects.create(visitor='va', started_at=now - timedelta(hours=3), last_at=now - timedelta(hours=3),
                                   landing='/', source='google', client='ios', city='Austin', country='US')
        for i, step in enumerate(('home', 'see_it_work', 'section')):
            journeys.add(a, step, '/see-it-work/' if i else '/', 'how' if step == 'section' else '',
                         now=now - timedelta(hours=3) + timedelta(minutes=i))
        owner = User.objects.create_user('maria', 'maria@riverfest.org', 'pw')
        b = Journey.objects.create(visitor='vb', user=owner, started_at=now - timedelta(hours=2),
                                   last_at=now - timedelta(hours=2), landing='/', client='desktop', country='DE')
        for i, step in enumerate(('home', 'signup_start', 'signup_complete', 'onboarding', 'event_created')):
            journeys.add(b, step, '/console/', now=now - timedelta(hours=2) + timedelta(minutes=i * 2))
        c = Journey.objects.create(visitor='vc', started_at=now - timedelta(hours=1), last_at=now - timedelta(hours=1),
                                   landing='/pitch/', source='google', client='android')
        journeys.add(c, 'pitch', '/pitch/', now=now - timedelta(hours=1))
        return a, b, c

    def test_funnel_dropoffs_sessions_timeline_insights(self):
        a, b, c = self.seed()
        f = journey_stats.filters_of({'days': 7})
        stages = {s['key']: s for s in journey_stats.funnel(f)['stages']}
        self.assertEqual((stages['visit']['count'], stages['explore']['count'], stages['account']['count'],
                          stages['event']['count'], stages['paid']['count']), (3, 3, 1, 1, 0))
        self.assertEqual(stages['explore']['stopped_here'], 2)
        drops = journey_stats.dropoffs(f)
        self.assertEqual(drops['stopped'], 3)
        rows = journey_stats.sessions(journey_stats.filters_of({'days': 7, 'source': 'google'}))['rows']
        self.assertEqual([r['id'] for r in rows], [c.pk, a.pk])
        self.assertEqual(rows[1]['place'], 'Austin, US')
        only = journey_stats.sessions(journey_stats.filters_of({'days': 7, 'stage': 'event'}))
        self.assertEqual([r['account'] for r in only['rows']], ['maria@riverfest.org'])
        line = journey_stats.timeline(b)
        self.assertEqual(line['account'], 'maria@riverfest.org')
        self.assertEqual([s['step'] for v in line['visits'] for s in v['steps']][-1], 'event_created')
        self.assertTrue(journey_stats.insights(f)['insights'])

    def test_pages_components_and_reads_for_admins_only(self):
        a, b, c = self.seed()
        admin = TwoFactorClient()
        admin.force_login(self.su)
        page = admin.get(reverse('platform:journeys') + '?days=7&device=ios')
        self.assertContains(page, 'Visitor funnel')
        self.assertContains(page, reverse('platform:journey', args=[a.pk]))
        self.assertNotContains(page, reverse('platform:journey', args=[c.pk]))
        self.assertContains(admin.get(reverse('platform:journey', args=[b.pk])), 'maria@riverfest.org')
        for name, args in (('journey_insights', {}), ('journey_funnel', {'days': 7}), ('journey_dropoffs', {}),
                           ('journey_sessions', {'stage': 'explore'}), ('journey_session', {'journey_id': a.pk})):
            found = registry.call_function(self.su, name, args)
            self.assertNotIn('error', found, name)
        self.assertEqual(registry.call_function(self.su, 'journey_sessions', {'stage': 'explore'})['total'], 2)
        owner = b.user
        self.assertIn('error', registry.call_function(owner, 'journey_funnel', {}))
        self.client.force_login(owner)
        self.assertIn(self.client.get(reverse('platform:journeys')).status_code, (302, 403, 404))
        self.assertIn(self.client.get(reverse('platform:journey', args=[a.pk])).status_code, (302, 403, 404))


class FlowTests(JourneyCase):
    """The flow chart (platform_admin/journey_flow.py): one node per page, repeats collapsed, visits, milestones, the
    end marker, the cap; drawn by journey_timeline everywhere and returned compact by journey_session."""

    def journey(self, steps, start=None, **fields):
        start = start or timezone.now() - timedelta(hours=5)
        j = Journey.objects.create(visitor=f'v{Journey.objects.count()}', started_at=start, last_at=start, **fields)
        for minutes, step, path, detail in steps:
            journeys.add(j, step, path, detail, now=start + timedelta(minutes=minutes))
        j.refresh_from_db()
        return j

    def test_collapse_marks_milestones_visits_and_left_here(self):
        from platform_admin import journey_flow
        j = self.journey([(0, 'home', '/', ''), (0.5, 'section', '/', 'features'), (1, 'home', '/', ''),
                          (2, 'home', '/', ''), (3, 'signup_start', '/console/signup/', ''),
                          (4, 'signup_complete', '/console/', ''), (5, 'onboarding', '/console/', ''),
                          (80, 'event_created', '', '7'), (81, 'console', '/console/events/7/', '')])
        flow = journey_flow.build(j)
        nodes = [n for n in flow['items'] if not n.get('pause') and not n.get('more')]
        self.assertEqual([(n['step'], n['count']) for n in nodes],
                         [('home', 3), ('signup_start', 1), ('onboarding', 1), ('event_created', 1), ('console', 1)])
        self.assertEqual(nodes[0]['marks'], ['Scrolled to Features'])
        self.assertEqual((nodes[0]['seconds'], nodes[0]['gap']), (180, 60))
        self.assertEqual((nodes[1]['stage'], nodes[1]['moments']), ('account', ['Signed up']))
        self.assertEqual(nodes[3]['stage'], 'event')
        self.assertEqual([n['visit'] for n in nodes], [1, 1, 1, 2, 2])
        pause = [n for n in flow['items'] if n.get('pause')]
        self.assertEqual((len(pause), pause[0]['seconds']), (1, 75 * 60))
        self.assertFalse(nodes[2]['edge'])  # no arrow into a visit pause
        self.assertEqual((flow['end'], flow['end_label'], nodes[-1]['end']), ('left', 'Left here', 'left'))
        self.assertEqual(flow['visits'], 2)
        out = journey_flow.compact(flow)
        self.assertEqual(out['nodes'][0], {'step': 'home', 'path': '/', 'seconds': 180, 'count': 3, 'stage': None,
                                           'visit': 1, 'marks': ['Scrolled to Features']})
        self.assertEqual(out['left_at'], {'step': 'console', 'label': 'Console page', 'path': '/console/events/7/'})
        self.assertFalse(out['converted'])
        json.dumps(flow)  # plain data: the reads and the MCP card serialize it

    def test_converted_and_active(self):
        from platform_admin import journey_flow
        paid = self.journey([(0, 'pricing', '/console/events/1/billing/', ''), (1, 'paid', '', 'standard')])
        flow = journey_flow.build(paid)
        self.assertEqual((flow['end'], flow['end_label']), ('converted', 'Converted'))
        self.assertTrue(journey_flow.compact(flow)['converted'])
        self.assertIsNone(journey_flow.compact(flow)['left_at'])
        live = self.journey([(0, 'home', '/', '')], start=timezone.now() - timedelta(minutes=2))
        self.assertEqual(journey_flow.build(live)['end'], 'active')

    def test_cap_keeps_the_start_and_the_end(self):
        from platform_admin import journey_flow
        steps = [(i * 0.5, 'page', f'/p{i}/', '') for i in range(120)]
        j = self.journey(steps)
        flow = journey_flow.build(j)
        nodes = [n for n in flow['items'] if not n.get('more')]
        more = [n for n in flow['items'] if n.get('more')]
        self.assertEqual(len(nodes), journey_flow.HEAD + journey_flow.TAIL)
        self.assertEqual((flow['nodes'], flow['hidden'], more[0]['hidden']), (120, 72, 72))
        self.assertEqual((nodes[0]['path'], nodes[-1]['path'], nodes[-1]['end']), ('/p0/', '/p119/', 'left'))
        self.assertEqual(journey_flow.compact(flow)['nodes'][journey_flow.HEAD], {'more': 72, 'steps': 72})

    def test_component_renders_the_flow_and_reads(self):
        j = self.journey([(0, 'home', '/', ''), (1, 'home', '/', ''), (2, 'pitch', '/pitch/', '')], source='google')
        self.journey([(0, 'home', '/', ''), (1, 'pitch', '/pitch/', '')])
        self.journey([(0, 'pitch', '/pitch/', '')])
        Journey.objects.filter(pk=j.pk).update(likely_bot=True)
        admin = TwoFactorClient()
        admin.force_login(self.su)
        page = admin.get(reverse('platform:journey', args=[j.pk]))
        self.assertContains(page, 'class="journey-flow__list"')
        self.assertContains(page, '×2')
        self.assertContains(page, 'Left here')
        self.assertContains(page, '<span class="visually-hidden">then, </span>')
        from console import components as C
        chat = C.render('journey_timeline', C.load(self.su, 'journey_timeline', {'journey_id': j.pk}), surface='chat')
        self.assertIn('journey-flow__list', chat)
        json.dumps(C.load(self.su, 'journey_timeline', {'journey_id': j.pk}), default=str)
        found = registry.call_function(self.su, 'journey_session', {'journey_id': j.pk})
        self.assertEqual([(n['step'], n['count']) for n in found['flow']['nodes']], [('home', 2), ('pitch', 1)])
        self.assertEqual(found['flow']['end'], 'left')
        json.dumps(found)
        flows = registry.call_function(self.su, 'journey_flows', {'days': 7})
        self.assertEqual((flows['who'], flows['journeys']), ('humans', 2))  # the likely bot is left out
        self.assertEqual({tuple(p['pages']): p['count'] for p in flows['paths']},
                         {('Home page', 'Pitch page'): 1, ('Pitch page',): 1})
        self.assertEqual(flows['paths'][0]['ended'][0]['path'], '/pitch/')
        everyone = registry.call_function(self.su, 'journey_flows', {'days': 7, 'who': 'all'})
        self.assertEqual(everyone['paths'][0], {**everyone['paths'][0], 'pages': ['Home page', 'Pitch page'],
                                                'count': 2})
        self.assertIn('error', registry.call_function(User.objects.create_user('o', 'o@x.org', 'pw'),
                                                      'journey_flows', {}))


class FlowAllTests(JourneyCase):
    """The aggregate flow (journey_flow.aggregate): every journey's first pages as columns, the top pages and Other,
    links between steps, left here and its %, milestones, the filters and `who`; the component (SVG and the list),
    the journey_flow_all read and the sessions list's `flow` filter."""

    def journey(self, pages, bot=False, minutes=1.0, **fields):
        start = timezone.now() - timedelta(hours=5)
        j = Journey.objects.create(visitor=f'v{Journey.objects.count()}', started_at=start, last_at=start, **fields)
        for i, step in enumerate(pages):
            step, path = step if isinstance(step, tuple) else (step, '')
            journeys.add(j, step, path or ('/' if step == 'home' else f'/{step}/'), '',
                         now=start + timedelta(minutes=i * minutes))
        Journey.objects.filter(pk=j.pk).update(likely_bot=bot)
        return j

    def seed(self):
        self.a = self.journey(['home', 'pricing', 'signup_start', 'onboarding'], source='google', client='ios')
        self.b = self.journey(['home', 'home', 'pricing'])  # the repeat collapses: home → pricing
        self.c = self.journey(['home', 'pitch'])
        self.d = self.journey(['pitch'])
        self.e = self.journey([('page', '/about/'), 'home'], country='DE')
        self.bot = self.journey(['home', 'pricing'], bot=True)

    def node(self, flow, step, name):
        return next(n for n in flow['columns'][step - 1]['nodes'] if n['name'] == name)

    def test_counts_links_left_here_and_milestones(self):
        from platform_admin import journey_flow
        self.seed()
        flow = journey_flow.aggregate(journey_stats.filters_of({}))
        self.assertEqual((flow['journeys'], flow['who'], flow['steps']), (5, 'humans', 4))
        self.assertEqual([c['count'] for c in flow['columns']], [5, 4, 1, 1])
        home = self.node(flow, 1, 'home')
        self.assertEqual((home['count'], home['share'], home['left'], home['left_pct']), (3, 60, 0, 0))
        pitch = self.node(flow, 1, 'pitch')
        self.assertEqual((pitch['left'], pitch['left_pct'], pitch['flow']), (1, 100, '1:pitch'))
        pricing = self.node(flow, 2, 'pricing')
        self.assertEqual((pricing['count'], pricing['left'], pricing['left_pct']), (2, 1, 50))
        self.assertEqual(self.node(flow, 1, '/about/')['label'], '/about/')
        self.assertEqual(self.node(flow, 4, 'onboarding')['stage'], 'account')  # a milestone, as on one session
        self.assertEqual(self.node(flow, 4, 'onboarding')['milestones'], {'account': 1})
        links = {(k['step'], k['from'], k['to']): k['count'] for k in flow['links']}
        self.assertEqual(links, {(1, 'home', 'pricing'): 2, (1, 'home', 'pitch'): 1, (1, '/about/', 'home'): 1,
                                 (2, 'pricing', 'signup_start'): 1, (3, 'signup_start', 'onboarding'): 1})
        for c in flow['columns']:  # every visitor at a node either left there or took one link on
            for n in c['nodes']:
                out = sum(k['count'] for k in flow['links'] if k['step'] == c['step'] and k['from'] == n['name'])
                self.assertEqual(n['count'], n['left'] + out + n['on'])
        json.dumps(flow)

    def test_other_last_column_and_filters(self):
        from platform_admin import journey_flow
        self.seed()
        flow = journey_flow.aggregate(journey_stats.filters_of({}), steps=2, top=1)
        first = flow['columns'][0]['nodes']
        self.assertEqual([(n['name'], n['count'], n['other']) for n in first], [('home', 3, 0), ('*', 2, 2)])
        self.assertEqual(first[1]['label'], 'Other (2 pages)')
        last = self.node(flow, 2, 'pricing')
        self.assertEqual((last['left'], last['on']), (1, 1))  # one went on past the last column
        two = journey_flow.aggregate(journey_stats.filters_of({}), steps=2, top=2)  # an Other of one page isn't one
        self.assertEqual({n['name'] for n in two['columns'][0]['nodes']}, {'home', 'pitch', '/about/'})
        self.assertEqual(journey_flow.aggregate(journey_stats.filters_of({'who': 'bots'}))['journeys'], 1)
        self.assertEqual(journey_flow.aggregate(journey_stats.filters_of({'who': 'all'}))['journeys'], 6)
        self.assertEqual(journey_flow.aggregate(journey_stats.filters_of({'source': 'google'}))['journeys'], 1)
        self.assertEqual(journey_flow.aggregate(journey_stats.filters_of({'device': 'ios'}))['journeys'], 1)
        self.assertEqual(journey_flow.aggregate(journey_stats.filters_of({'country': 'de'}))['journeys'], 1)
        old = journey_stats.filters_of({'start': '2020-01-01', 'end': '2020-01-02'})
        self.assertEqual(journey_flow.aggregate(old)['columns'], [])

    def test_members_and_the_sessions_filter(self):
        from platform_admin import journey_flow
        self.seed()
        f = journey_stats.filters_of({})
        self.assertEqual(set(journey_flow.members(f, '2:pricing')), {self.a.pk, self.b.pk})
        self.assertEqual(set(journey_flow.members(f, '2:pricing|')), {self.b.pk})
        self.assertEqual(set(journey_flow.members(f, '1:home>pitch')), {self.c.pk})
        self.assertEqual(set(journey_flow.members(f, '1:*', top=1)), {self.d.pk, self.e.pk})
        self.assertEqual(set(journey_flow.members(journey_stats.filters_of({'who': 'all'}), '2:pricing')),
                         {self.a.pk, self.b.pk, self.bot.pk})
        self.assertEqual(journey_flow.members(f, 'nonsense'), [])
        self.assertEqual(journey_stats.filters_of({'flow': 'x>y>z'})['flow'], '')
        rows = journey_stats.sessions(journey_stats.filters_of({'flow': '2:pricing|'}))
        self.assertEqual(([r['id'] for r in rows['rows']], rows['total']), ([self.b.pk], 1))
        self.assertIn('left at “Prices” at step 2', rows['filters'])
        admin = TwoFactorClient()
        admin.force_login(self.su)
        page = admin.get(reverse('platform:journeys') + '?flow=1%3Ahome%3Epitch')
        self.assertContains(page, 'went from “Home page” to “Pitch page” at step 1')
        self.assertContains(page, 'Show every path')
        self.assertContains(page, 'name="flow" value="1:home&gt;pitch"')
        found = registry.call_function(self.su, 'journey_sessions', {'flow': '2:pricing'})
        self.assertEqual({r['id'] for r in found['rows']}, {self.a.pk, self.b.pk})

    def test_component_and_read(self):
        self.seed()
        admin = TwoFactorClient()
        admin.force_login(self.su)
        page = admin.get(reverse('platform:journeys') + '?days=7')
        self.assertContains(page, 'class="journey-flow-all__svg"')
        self.assertContains(page, 'journey-flow-all__steps')
        self.assertContains(page, 'Visitor flow, step by step')  # the screen readers' table
        self.assertContains(page, 'journey-flow-all__bar--milestone')
        self.assertContains(page, '?days=7&amp;flow=2%3Apricing%7C#sessions')  # a drop-off opens its sessions
        self.assertContains(page, '?days=7&amp;flow=1%3Ahome%3Epricing#sessions')  # and a link
        self.assertContains(page, '1 left here (50%)')
        self.assertNotContains(page, 'onclick')
        from console import components as C
        data = C.load(self.su, 'journey_flow_all', {})
        chat = C.render('journey_flow_all', data, surface='chat')
        self.assertIn('journey-flow-all__steps', chat)
        json.dumps(data, default=str)
        read = registry.call_function(self.su, 'journey_flow_all', {'days': 7, 'steps': 3, 'top': 2})
        self.assertEqual((read['journeys'], [s['visitors'] for s in read['steps']]), (5, [5, 4, 1]))
        self.assertEqual(read['steps'][1]['nodes'][0], {'page': 'Prices', 'flow': '2:pricing', 'count': 2,
                                                        'left': 1, 'left_pct': 50})
        self.assertIn({'step': 1, 'from': 'home', 'to': 'pricing', 'count': 2}, read['links'])
        json.dumps(read)
        self.assertIn('error', registry.call_function(User.objects.create_user('o', 'o@x.org', 'pw'),
                                                      'journey_flow_all', {}))
