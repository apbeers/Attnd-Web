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
