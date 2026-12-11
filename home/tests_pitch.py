"""The clickable prototype (/see-it-work/try/) and per-prospect pitch pages (/for/<token>/), Dec 3, 2026: unguessable
tokens and revocation, expiry, noindex and no listings, the anonymous counts, the prototype's navigation data, the
fallback with no capture, permissions, the MCP tools, the pitch draft's link and that nothing sends email."""

import json
import shutil
import tempfile
from pathlib import Path

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from console.testing import TwoFactorClient
from events.models import Event
from home import prototype
from mcp_server import grants, service
from mcp_server.tests import McpTestCase
from prospects import pitch_page as pages
from prospects.models import PitchDraft, PitchPage, Prospect, ProspectContact

PHONE_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148'
BOT_UA = 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'
NO_CAPTURE = {'PLATFORM_GRAPH_FILE': '/nonexistent/platform-graph.json', 'PLATFORM_SCREENS_DIR': '/nonexistent/screens'}


def screens_export():
    """A small screens export like build_graph writes (docs/system/platform-graph.md → Screens)."""
    def screen(sid, elements, h=1391):
        return {'id': sid, 'title': sid.title(), 'node': f'ios:page:{sid}', 'image': f'ios/{sid}.webp', 'width': 640,
                'height': h, 'elements': elements}

    def el(eid, target=None, x=5, y=10, w=50, h=10):
        return {'id': eid, 'x': x, 'y': y, 'w': w, 'h': h, 'node': f'ios:element:{eid}', 'target': target}
    ios = {'source': {'app': 'ios', 'sha': 'abcdef1234', 'run': 1, 'captured': '2026-12-03T04:10:11+00:00'},
           'not_captured': [], 'screens': [
               screen('launch', [el('launch.scan', 'home')]),
               screen('home', [el('home.map'), el('home.my_schedule'), el('home.faq'), el('tabs', x=0, y=90, w=100, h=8)]),
               screen('map', [el('map.map')]),
               screen('locations', [el('locations.row', 'location')]),
               screen('schedule', [el('schedule.row', 'item'), el('schedule.bad', 'home', w=0)]),
               screen('my-schedule', [el('schedule.row', 'item')]),
               screen('updates', []),
           ]}
    return {'ios': ios, 'web': {'screens': [screen('overview', [])]}}


class CaptureMixin:
    """A shipped capture in a temporary folder (the graph file and platform-screens/)."""

    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / 'platform-graph.json').write_text(json.dumps({'nodes': [], 'edges': [],
                                                                   'screens': screens_export()}))
        for app, names in (('ios', ['launch', 'home', 'map', 'locations', 'schedule', 'my-schedule', 'updates']),
                           ('web', ['overview'])):
            (self.tmp / 'screens' / app).mkdir(parents=True, exist_ok=True)
            for name in names:
                (self.tmp / 'screens' / app / f'{name}.webp').write_bytes(b'RIFF\x00\x00\x00\x00WEBPVP8 ')
        settings = override_settings(PLATFORM_GRAPH_FILE=str(self.tmp / 'platform-graph.json'),
                                     PLATFORM_SCREENS_DIR=str(self.tmp / 'screens'))
        settings.enable()
        self.addCleanup(settings.disable)


class PitchBase(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw-long-enough-1', is_staff=True)
        self.organizer = User.objects.create_user('org', 'org@example.com', 'pw-long-enough-2')
        from datetime import timedelta
        from django.utils import timezone
        self.event = Event.objects.create(name='Riverside Fest', event_code='RIVERSIDE', user=self.staff,
                                          status=Event.STATUS_PUBLISHED, testing_only=True,
                                          start_time=timezone.now() + timedelta(days=30))
        self.prospect = Prospect.objects.create(name='Riverside Fest', event=self.event, status=Prospect.TEST_EVENT,
                                                urls=['https://river.example/'])
        self.contact = ProspectContact.objects.create(prospect=self.prospect, name='Sam Lee', email='sam@river.example',
                                                      source_url='https://river.example/team')
        self.client = Client()

    def make_page(self):
        page, made = pages.create(self.prospect, self.staff)
        self.assertTrue(made)
        return page

    def open(self, page_or_token, **headers):
        token = getattr(page_or_token, 'token', page_or_token)
        return self.client.get(reverse('home:pitch_page', args=[token]), secure=True,
                               headers={'User-Agent': PHONE_UA, **headers})


class TokenTests(PitchBase):
    def test_tokens_are_long_random_and_not_derived_from_the_event_or_ids(self):
        page = self.make_page()
        self.assertGreaterEqual(len(page.token), 24)
        self.assertRegex(page.token, pages.TOKEN_RE)
        for derived in (self.event.event_code, str(self.event.pk), str(self.prospect.pk), 'riverside'):
            if len(derived) < 4:
                continue  # a one-to-three-digit test pk turns up in a random token by chance (flaky, Dec 8, 2026)
            self.assertNotIn(derived.lower(), page.token.lower())
        self.assertEqual(len({pages.new_token() for _ in range(200)}), 200)
        # The event code, the prospect id or a near miss find nothing
        for guess in (self.event.event_code, str(self.prospect.pk), page.token[:-1] + ('A' if page.token[-1] != 'A' else 'B'),
                      page.token.upper() if page.token.upper() != page.token else page.token.lower(), ''):
            self.assertIsNone(pages.find(guess), guess)
            self.assertEqual(self.open(guess or 'x').status_code, 404)

    def test_one_live_link_per_prospect(self):
        page = self.make_page()
        again, made = pages.create(self.prospect, self.staff)
        self.assertEqual((again.pk, made), (page.pk, False))

    def test_revoked_links_answer_a_friendly_404_and_a_new_link_is_new(self):
        page = self.make_page()
        self.assertEqual(self.open(page).status_code, 200)
        self.assertEqual(pages.revoke(self.prospect, self.staff), 1)
        gone = self.open(page)
        self.assertEqual(gone.status_code, 404)
        self.assertContains(gone, 'This link has ended', status_code=404)
        self.assertContains(gone, 'Attnd, LLC', status_code=404)
        self.assertEqual(gone['X-Robots-Tag'], 'noindex, nofollow, noarchive')
        fresh = self.make_page()
        self.assertNotEqual(fresh.token, page.token)
        self.assertEqual(self.open(page).status_code, 404)
        self.assertEqual(self.open(fresh).status_code, 200)

    def test_expires_when_dismissed_or_do_not_contact(self):
        page = self.make_page()
        self.prospect.status = Prospect.DISMISSED
        self.prospect.save()
        self.assertEqual(self.open(page).status_code, 404)
        self.prospect.status = Prospect.CONTACTED
        self.prospect.save()
        self.assertEqual(self.open(page).status_code, 200)
        self.contact.do_not_contact = True
        self.contact.save()
        self.assertEqual(self.open(page).status_code, 404)
        self.assertIn('do not contact', pages.summary(self.prospect)['why_not'])
        with self.assertRaises(pages.CannotLink):
            pages.create(self.prospect, self.staff)
        # No test event any more, or an unpublished one: gone too
        self.contact.do_not_contact = False
        self.contact.save()
        self.event.status = Event.STATUS_DRAFT
        self.event.save()
        self.assertEqual(self.open(page).status_code, 404)


class PageTests(CaptureMixin, PitchBase):
    def test_the_page_shows_their_event_the_qr_prices_and_claim(self):
        from platform_admin.models import PlatformSettings
        settings = PlatformSettings.load()
        page = self.make_page()
        response = self.open(page)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for needed in ('Riverside Fest', 'We already built', '<svg', reverse('home:claim', args=['RIVERSIDE']),
                       f'${settings.standard_price_usd:,.0f}', f'${settings.studio_price_usd:,.0f}',
                       'Attnd, LLC', 'data-proto', 'A day at Riverside Fest'):
            self.assertIn(needed, html)
        self.assertIn('/join/RIVERSIDE/', html)  # the test event's own join link (the organizer looked counts it)

    def test_noindex_no_referrer_never_cached_and_never_listed(self):
        page = self.make_page()
        response = self.open(page)
        self.assertEqual(response['X-Robots-Tag'], 'noindex, nofollow, noarchive')
        self.assertIn('<meta name="robots" content="noindex', response.content.decode())
        self.assertEqual(response['Referrer-Policy'], 'no-referrer')
        self.assertIn('no-store', response['Cache-Control'])
        sitemap = self.client.get('/sitemap.xml', secure=True).content.decode()
        self.assertNotIn('/for/', sitemap)
        self.assertNotIn(page.token, sitemap)
        self.event.refresh_from_db()
        self.assertFalse(self.event.public)  # making a link never lists the event (nearby, gallery, IndexNow)
        self.assertFalse(self.event.home_featured)
        from home import onboarding
        cards, _ = onboarding.gallery(None)
        self.assertNotIn(page.token, json.dumps(cards, default=str))
        home = self.client.get('/', secure=True).content.decode()
        self.assertNotIn(page.token, home)


@override_settings(SEE_IT_WORK=False)
class SeeItWorkOffTests(CaptureMixin, PitchBase):
    """See it work hidden (SEE_IT_WORK off, production for now): the pitch page keeps the prototype and its images
    but links nowhere near the hidden page; an ended link offers the home page only."""

    def test_pitch_page_keeps_the_prototype_without_links_to_the_hidden_page(self):
        response = self.open(self.make_page())
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-proto', html)
        self.assertIn(reverse('home:try_image', args=['ios', 'home']), html)
        self.assertNotIn('/see-it-work/"', html)
        self.assertNotIn('/see-it-work/#', html)
        self.assertNotIn('/see-it-work/try/"', html)
        image = self.client.get(reverse('home:try_image', args=['ios', 'home']), secure=True)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(self.client.get(reverse('home:try_prototype'), secure=True).status_code, 404)

    def test_ended_link_offers_the_home_page_only(self):
        response = self.open('x' * 30)
        self.assertEqual(response.status_code, 404)
        self.assertNotIn('see-it-work', response.content.decode())


class CountTests(PitchBase):
    def beacon(self, token, what, **kw):
        return self.client.post(reverse('home:pitch_metric', args=[token]), json.dumps({'what': what}),
                                content_type='application/json', secure=True, **kw)

    def test_views_and_taps_are_counted_without_identifiers(self):
        page = self.make_page()
        self.open(page)
        self.open(page)
        self.open(page, **{'User-Agent': BOT_UA})  # bots don't count
        for what in ('tap', 'tap', 'qr', 'cta', 'nonsense'):
            self.assertEqual(self.beacon(page.token, what).status_code, 204)
        page.refresh_from_db()
        self.assertEqual((page.views, page.prototype_taps, page.qr_shown, page.cta_clicks), (2, 2, 1, 1))
        self.assertIsNotNone(page.first_viewed_at)
        self.assertEqual(pages.views_line(page)[:19], 'Viewed 2 times, las')
        stored = {f.name for f in PitchPage._meta.get_fields()}
        self.assertFalse(stored & {'ip', 'user_agent', 'visitor', 'email', 'referrer'})

    def test_staff_and_unknown_or_revoked_links_count_nothing(self):
        page = self.make_page()
        staff = TwoFactorClient()
        staff.force_login(self.staff)
        staff.get(reverse('home:pitch_page', args=[page.token]), secure=True)
        staff.post(reverse('home:pitch_metric', args=[page.token]), json.dumps({'what': 'tap'}),
                   content_type='application/json', secure=True)
        self.assertEqual(self.beacon('x' * 24, 'tap').status_code, 204)
        pages.revoke(self.prospect, self.staff)
        self.beacon(page.token, 'tap')
        page.refresh_from_db()
        self.assertEqual((page.views, page.prototype_taps), (0, 0))

    def test_the_console_shows_the_counts(self):
        page = self.make_page()
        PitchPage.objects.filter(pk=page.pk).update(views=3, prototype_taps=5)
        staff = TwoFactorClient()
        staff.force_login(self.staff)
        response = staff.get(reverse('prospects:detail', args=[self.prospect.pk]), secure=True)
        self.assertContains(response, 'Viewed 3 times')
        self.assertContains(response, 'Prototype taps 5')
        self.assertContains(response, page.token)
        self.assertContains(response, 'Revoke link')


@override_settings(SEE_IT_WORK=True)
class PrototypeTests(CaptureMixin, TestCase):
    def test_navigation_data_from_the_capture(self):
        data = prototype.data()
        self.assertTrue(data['available'])
        self.assertEqual([a['id'] for a in data['apps']], ['ios'])  # the console capture is left out
        ios = data['by_app']['ios']
        self.assertEqual(ios['start'], 'home')
        self.assertEqual([t['id'] for t in ios['tabs']], ['home', 'map', 'locations', 'schedule', 'updates'])
        screens = {s['id']: s for s in ios['screens']}
        self.assertEqual(list(screens)[:3], ['launch', 'home', 'map'])  # screens.json order
        taps = {t['id']: t for t in screens['home']['taps']}
        self.assertEqual((taps['home.map']['target'], taps['home.map']['via']), ('map', 'name'))
        self.assertEqual(taps['home.my_schedule']['target'], 'my-schedule')
        self.assertNotIn('home.faq', taps)  # goes nowhere: not drawn
        tab_slices = [t for t in screens['home']['taps'] if t['via'] == 'tabs']
        self.assertEqual([t['target'] for t in tab_slices], ['home', 'map', 'locations', 'schedule', 'updates'])
        self.assertEqual([t['x'] for t in tab_slices], [0, 20, 40, 60, 80])
        self.assertEqual(screens['launch']['taps'][0]['target'], 'home')
        self.assertEqual(screens['locations']['taps'][0]['via'], 'graph')
        self.assertEqual([t['id'] for t in screens['schedule']['taps']], ['schedule.row'])  # a zero box is dropped
        self.assertEqual(ios['targets'], [{'id': 'item', 'title': 'A schedule item'},  # not captured: a plain screen
                                          {'id': 'location', 'title': 'A place (Main Stage)'}])
        self.assertEqual(screens['map']['image'], reverse('home:try_image', args=['ios', 'map']))

    def test_the_page_and_its_images(self):
        response = self.client.get(reverse('home:try_prototype'), secure=True)
        self.assertContains(response, 'Tap through the app')
        self.assertContains(response, 'id="proto-data"')
        self.assertContains(response, 'data-proto-gallery')  # the plain gallery without JavaScript
        self.assertContains(response, 'Attnd, LLC')
        image = self.client.get(reverse('home:try_image', args=['ios', 'home']), secure=True)
        self.assertEqual((image.status_code, image['Content-Type']), (200, 'image/webp'))
        for app, screen in (('web', 'overview'), ('ios', 'nothere'), ('ios', '..'), ('mac', 'home')):
            self.assertEqual(self.client.get(f'/see-it-work/try/{app}/{screen}.webp', secure=True).status_code, 404)

    @override_settings(**NO_CAPTURE)
    def test_falls_back_without_a_capture(self):
        self.assertFalse(prototype.data()['available'])
        response = self.client.get(reverse('home:try_prototype'), secure=True)
        self.assertContains(response, 'aren’t on this server yet')
        self.assertContains(response, reverse('home:see_it_work'))
        self.assertNotContains(response, 'id="proto-data"')


@override_settings(**NO_CAPTURE)
class PitchWithoutCaptureTests(PitchBase):
    def test_the_pitch_page_still_works(self):
        response = self.open(self.make_page())
        self.assertContains(response, 'aren’t on this server yet')
        self.assertContains(response, 'We already built')


class ConsoleTests(PitchBase):
    def test_only_staff_may_make_or_revoke_links(self):
        url = reverse('prospects:pitch_link', args=[self.prospect.pk])
        self.assertEqual(Client().post(url, {'action': 'create'}, secure=True).status_code, 302)  # sign in first
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.post(url, {'action': 'create'}, secure=True).status_code, 404)
        self.assertFalse(PitchPage.objects.exists())
        staff = TwoFactorClient()
        staff.force_login(self.staff)
        self.assertEqual(staff.get(url, secure=True).status_code, 405)
        made = staff.post(url, {'action': 'create'}, secure=True, headers={'Accept': 'application/json'}).json()
        page = PitchPage.objects.get()
        self.assertTrue(made['made'])
        self.assertTrue(made['url'].endswith(f'/for/{page.token}/'))
        back = staff.post(url, {'action': 'revoke'}, secure=True)
        self.assertRedirects(back, reverse('prospects:detail', args=[self.prospect.pk]), fetch_redirect_response=False)
        page.refresh_from_db()
        self.assertIsNotNone(page.revoked_at)
        self.assertTrue(self.prospect.activity.filter(text='Pitch page link revoked').exists())


class McpPitchPageTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])
        self.event.testing_only = True
        self.event.status = Event.STATUS_PUBLISHED
        self.event.save()
        self.prospect = Prospect.objects.create(name='Prairie Fest', event=self.event, status=Prospect.TEST_EVENT)
        ProspectContact.objects.create(prospect=self.prospect, name='Kim', email='kim@prairie.example',
                                       source_url='https://prairie.example/')

    def call(self, name, args):
        from mcp_server import testing as mcp_testing
        out = mcp_testing.call(self.principal, name, args)
        self.assertFalse(out['is_error'], out['text'])
        return out

    def test_make_draft_and_revoke_over_mcp(self):
        from agent import registry
        writes = registry.registry()['writes']
        self.assertTrue(writes['pitch_page_link'].mcp and not writes['pitch_page_link'].confirm)
        self.assertTrue(writes['revoke_pitch_page_link'].confirm)  # (through the gateway's run_action)
        from mcp_server import gateway
        names = {t['name'] for t in service.tools(self.staff)} | set(gateway.reachable(self.staff))
        self.assertTrue({'pitch_page_link', 'revoke_pitch_page_link'} <= names)
        theirs = {t['name'] for t in service.tools(self.organizer)} | set(gateway.reachable(self.organizer))
        self.assertFalse({'pitch_page_link', 'revoke_pitch_page_link'} & theirs)
        out = self.call('pitch_page_link', {'pk': self.prospect.pk})
        page = PitchPage.objects.get()
        self.assertIn(f'/for/{page.token}/', out['text'])
        self.assertIn('prototype_taps', out['text'])  # the link's anonymous counts come with it
        # draft_prospect_pitch includes the live link
        self.call('draft_prospect_pitch', {'pk': self.prospect.pk})
        self.assertIn(f'/for/{page.token}/', PitchDraft.objects.get().body)
        # Revoking a public page always asks
        waiting = self.call('revoke_pitch_page_link', {'pk': self.prospect.pk})
        self.assertEqual(waiting['structured']['status'], 'waiting_for_confirmation')
        self.assertIn('Revoke the public pitch page link for “Prairie Fest”', waiting['structured']['summary'])
        page.refresh_from_db()
        self.assertIsNone(page.revoked_at)
        self.assertEqual(len(mail.outbox), 0)


class NoEmailTests(CaptureMixin, PitchBase):
    def test_nothing_sends_email(self):
        page = self.make_page()
        self.open(page)
        self.client.post(reverse('home:pitch_metric', args=[page.token]), json.dumps({'what': 'cta'}),
                         content_type='application/json', secure=True)
        self.client.get(reverse('home:try_prototype'), secure=True)
        from prospects import pitch
        draft, links = pitch.draft(self.prospect, self.staff)
        self.assertIn(page.token, links['pitch_page_url'])
        pages.revoke(self.prospect, self.staff)
        self.assertEqual(len(mail.outbox), 0)
        draft2, links2 = pitch.draft(self.prospect, self.staff)
        self.assertIsNone(links2['pitch_page_url'])
        self.assertNotIn('/for/', draft2.body)
        self.assertEqual(len(mail.outbox), 0)
