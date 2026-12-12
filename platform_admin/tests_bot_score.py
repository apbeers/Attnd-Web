"""The visitor journeys' bot score (platform_admin/bot_score.py; docs/web/platform-and-billing.md → Visitor journeys →
Bot score): each signal on a real request, the threshold, the person's own evidence, the crawler check by DNS
(mocked), the humans / bots / all filter in the stats, components, pages and reads, and the backfill."""
import json
import socket
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from agent import registry
from console.testing import TwoFactorClient
from platform_admin import bot_score, journey_stats, journeys
from platform_admin.models import Journey, JourneyStep
from platform_admin.tests_journeys import JourneyCase

AMAZON = '3.5.140.2'
CHROME = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 '
          'Safari/537.36')
GOOGLEOTHER = 'Mozilla/5.0 (compatible; GoogleOther)'


def signals(journey=None):
    journey = journey or Journey.objects.get()
    journey.refresh_from_db()
    return {r['signal'] for r in journey.bot_reasons}


class ScoreUnitTests(SimpleTestCase):
    def journey(self, **kw):
        now = timezone.now()
        base = dict(signals={}, asn=None, network='', pages=1, beacons=0, steps=1, reached=0, started_at=now,
                    last_at=now)
        return SimpleNamespace(**{**base, **kw})

    def test_threshold(self):
        self.assertEqual(bot_score.THRESHOLD, 50)
        at = self.journey(signals={'probes': 1})  # 50
        self.assertEqual(bot_score.apply(at)['bot_score'], 50)
        self.assertTrue(at.likely_bot)
        under = self.journey(signals={'headless': True}, beacons=1)  # 60 − 20
        self.assertEqual(bot_score.apply(under), {'bot_score': 40, 'bot_reasons': under.bot_reasons,
                                                  'likely_bot': False})

    def test_score_stays_within_0_and_100_and_reasons_sort_largest_first(self):
        many = self.journey(signals={'probes': 3, 'headless': True, 'crawler': 'google', 'crawler_check': 'failed',
                                     'js_pages': 4}, asn=16509, network='Amazon.com, Inc.')
        total, reasons = bot_score.score(many)
        self.assertEqual(total, 100)
        self.assertEqual(reasons[0]['signal'], 'crawler_failed')
        self.assertEqual([r['points'] for r in reasons], sorted((r['points'] for r in reasons), reverse=True))
        person = self.journey(beacons=2, reached=journeys.STAGE_INDEX['verified'])
        self.assertEqual(bot_score.score(person)[0], 0)

    def test_datacenter_list_words_and_private_relay(self):
        self.assertEqual(bot_score.datacenter(16509, 'Amazon.com, Inc.'), 'Amazon.com, Inc.')
        self.assertEqual(bot_score.datacenter(14061, ''), 'DigitalOcean')
        self.assertEqual(bot_score.datacenter(99999, 'Hetzner Online GmbH'), 'Hetzner Online GmbH')
        self.assertEqual(bot_score.datacenter(99998, 'Example Hosting Ltd'), 'Example Hosting Ltd')
        for asn, org in ((36183, 'Akamai Technologies, Inc.'), (13335, 'Cloudflare, Inc.'), (54113, 'Fastly, Inc.'),
                         (7922, 'Comcast Cable Communications, LLC'), (None, '')):
            self.assertEqual(bot_score.datacenter(asn, org), '', org)

    def test_speed(self):
        now = timezone.now()
        fast = self.journey(pages=6, started_at=now - timedelta(seconds=5), last_at=now)
        self.assertIn('fast', {r['signal'] for r in bot_score.score(fast)[1]})
        very = self.journey(pages=12, started_at=now - timedelta(seconds=6), last_at=now)
        self.assertIn('very_fast', {r['signal'] for r in bot_score.score(very)[1]})
        slow = self.journey(pages=6, started_at=now - timedelta(minutes=3), last_at=now)
        self.assertFalse(bot_score.score(slow)[1])

    def test_no_beacon_weighs_more_over_three_pages(self):
        self.assertEqual(bot_score.score(self.journey(signals={'js_pages': 1}))[0], 30)
        self.assertEqual(bot_score.score(self.journey(signals={'js_pages': 3}))[0], 40)
        self.assertEqual(bot_score.score(self.journey(signals={'js_pages': 3}, beacons=1))[0], 0)

    def test_probe_paths(self):
        for path in ('/wp-admin/', '/wp-login.php', '/xmlrpc.php', '/.env', '/.git/config', '/phpmyadmin/',
                     '/vendor/phpunit/x', '/index.php', '/cgi-bin/luci'):
            self.assertTrue(bot_score.PROBE.search(path), path)
        for path in ('/', '/home/', '/privacy/', '/console/events/1/', '/environment/', '/pitch/git-fest/'):
            self.assertFalse(bot_score.PROBE.search(path), path)

    def test_fetch_metadata_browsers(self):
        self.assertTrue(bot_score._sends_fetch_metadata(CHROME))
        self.assertTrue(bot_score._sends_fetch_metadata('Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 '
                                                        'Firefox/133.0'))
        self.assertTrue(bot_score._sends_fetch_metadata('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                                                        'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 '
                                                        'Safari/605.1.15'))
        self.assertFalse(bot_score._sends_fetch_metadata('Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) '
                                                         'AppleWebKit/605.1.15 Version/15.0 Mobile Safari/604.1'))
        self.assertFalse(bot_score._sends_fetch_metadata('Mozilla/5.0 (compatible; MSIE 10.0)'))


class CrawlerDnsTests(SimpleTestCase):
    def setUp(self):
        bot_score.clear_cache()

    def tearDown(self):
        bot_score.clear_cache()

    def dns(self, reverse_name, forward):
        return (mock.patch('socket.gethostbyaddr', return_value=(reverse_name, [], [])),
                mock.patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', (a, 0)) for a in forward]))

    def check(self, ip, family, reverse_name, forward):
        rev, fwd = self.dns(reverse_name, forward)
        with rev, fwd:
            return bot_score.verify_crawler(ip, family)

    def test_verified_when_reverse_and_forward_agree(self):
        self.assertEqual(self.check('66.249.66.1', 'google', 'crawl-66-249-66-1.googlebot.com.', ['66.249.66.1']),
                         'verified')
        self.assertEqual(self.check('40.77.167.1', 'bing', 'msnbot-40-77-167-1.search.msn.com', ['40.77.167.1']),
                         'verified')

    def test_failed_on_a_foreign_name_a_mismatch_or_no_name(self):
        self.assertEqual(self.check('3.5.140.2', 'google', 'ec2-3-5-140-2.compute.amazonaws.com', ['3.5.140.2']),
                         'failed')
        self.assertEqual(self.check('3.5.140.3', 'google', 'evil.googlebot.com.attacker.net', ['3.5.140.3']),
                         'failed')
        self.assertEqual(self.check('3.5.140.4', 'google', 'crawl.googlebot.com', ['66.249.66.9']), 'failed')
        with mock.patch('socket.gethostbyaddr', side_effect=socket.herror('no name')):
            self.assertEqual(bot_score.verify_crawler('3.5.140.5', 'google'), 'failed')

    def test_a_slow_answer_is_unknown_and_not_cached(self):
        import threading
        release = threading.Event()

        def slow(ip):
            release.wait(2)
            return ('crawl.googlebot.com', [], [])
        with mock.patch('socket.gethostbyaddr', side_effect=slow):
            self.assertEqual(bot_score.verify_crawler('66.249.66.2', 'google', timeout=0.05), 'unknown')
        release.set()
        self.assertEqual(self.check('66.249.66.2', 'google', 'crawl.googlebot.com', ['66.249.66.2']), 'verified')

    def test_cached_by_a_hash_of_the_address(self):
        self.check('66.249.66.3', 'google', 'crawl.googlebot.com', ['66.249.66.3'])
        with mock.patch('socket.gethostbyaddr', side_effect=AssertionError('not again')):
            self.assertEqual(bot_score.verify_crawler('66.249.66.3', 'google'), 'verified')
        self.assertNotIn('66.249.66.3', json.dumps([list(k) for k in bot_score._dns_cache]))


class SignalTests(JourneyCase):
    def test_network_owner_is_stored_not_the_ip_and_a_data_center_counts(self):
        self.visit(self.client, '/', HTTP_X_FORWARDED_FOR=AMAZON)
        journey = Journey.objects.get()
        self.assertEqual((journey.asn, journey.network, journey.city), (16509, 'Amazon.com, Inc.', 'Ashburn'))
        self.assertEqual(signals(journey), {'datacenter', 'no_beacon'})
        self.assertEqual((journey.bot_score, journey.likely_bot), (70, True))
        self.assertNotIn(AMAZON, json.dumps(list(Journey.objects.values()), default=str))
        # A person on a VPN: the script reports the top section, and the score drops under the threshold
        self.visit(self.client, reverse('home:journey_beacon'), method='post', content_type='application/json',
                   data=json.dumps({'step': 'section', 'detail': 'try'}), HTTP_REFERER='https://dev.attnd.app/',
                   HTTP_X_FORWARDED_FOR=AMAZON)
        journey.refresh_from_db()
        self.assertEqual((journey.beacons, journey.bot_score, journey.likely_bot), (1, 20, False))

    def test_a_home_visitor_from_home_is_a_person(self):
        self.visit(self.client, '/')
        journey = Journey.objects.get()
        self.assertEqual((journey.asn, journey.network), (7922, 'Comcast Cable Communications, LLC'))
        self.assertEqual((journey.bot_score, journey.likely_bot, journey.pages), (30, False, 1))
        self.assertEqual(signals(journey), {'no_beacon'})
        self.visit(self.client, '/privacy/')
        journey.refresh_from_db()
        self.assertEqual((journey.pages, journey.signals['js_pages']), (2, 1))

    def test_probe_and_head_requests_count_on_the_visitors_journey(self):
        self.visit(self.client, '/')
        for path in ('/wp-admin/', '/.env', '/xmlrpc.php', '/wp-admin/'):
            self.assertEqual(self.visit(self.client, path).status_code, 404)
        self.visit(self.client, '/privacy/', method='head')
        journey = Journey.objects.get()
        journey.refresh_from_db()
        self.assertEqual((journey.signals['probes'], journey.signals['heads']), (4, 1))
        self.assertEqual(journey.signals['probe_paths'], ['/wp-admin/', '/.env', '/xmlrpc.php'])
        self.assertEqual(signals(journey), {'probe', 'no_beacon', 'head'})
        self.assertTrue(journey.likely_bot)
        self.assertEqual(self.steps(), ['home'])  # none of them is a step

    def test_a_probe_without_a_journey_or_from_someone_else_leaves_nothing(self):
        self.visit(self.client_class(), '/wp-admin/')
        self.assertFalse(Journey.objects.exists())
        self.visit(self.client, '/')
        self.visit(self.client_class(), '/wp-admin/', HTTP_USER_AGENT=CHROME)  # another browser, no cookie
        self.assertNotIn('probes', Journey.objects.get().signals)

    def test_a_cookie_not_kept(self):
        self.visit(self.client_class(), '/')
        self.visit(self.client_class(), '/privacy/')  # the same address and browser, without the cookie
        journey = Journey.objects.get()
        self.assertEqual(self.steps(journey), ['home', 'page'])
        self.assertIn('cookie_dropped', signals(journey))
        self.visit(self.client, '/', HTTP_X_FORWARDED_FOR='8.8.8.20')  # a browser that keeps it
        self.visit(self.client, '/privacy/', HTTP_X_FORWARDED_FOR='8.8.8.20')
        self.assertNotIn('cookie_dropped', signals(Journey.objects.exclude(pk=journey.pk).get()))

    def test_headless_hints(self):
        self.visit(self.client, '/', HTTP_USER_AGENT=CHROME,
                   HTTP_SEC_CH_UA='"HeadlessChrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"')
        self.assertIn('headless', signals())

    def test_no_fetch_metadata_and_an_old_browser(self):
        self.visit(self.client, '/', HTTP_USER_AGENT=CHROME, HTTP_SEC_FETCH_MODE='')
        self.assertEqual(signals(), {'no_fetch_metadata', 'no_beacon'})
        self.assertTrue(Journey.objects.get().likely_bot)
        old = CHROME.replace('Chrome/131', 'Chrome/79')
        self.visit(self.client_class(), '/', HTTP_USER_AGENT=old, HTTP_X_FORWARDED_FOR='8.8.8.9')
        self.assertEqual(signals(Journey.objects.order_by('-pk').first()), {'old_browser', 'no_beacon'})

    def test_speed_on_real_steps(self):
        self.visit(self.client, '/')
        journey = Journey.objects.get()
        start = journey.started_at
        for i in range(10):
            journeys.add(journey, 'page', f'/p{i}/', now=start + timedelta(milliseconds=300 * (i + 1)))
        self.assertIn('very_fast', signals(journey))

    def test_confirming_the_email_counts_for_a_person(self):
        self.visit(self.client, '/', HTTP_X_FORWARDED_FOR=AMAZON)
        journey = Journey.objects.get()
        journeys.add(journey, 'email_verified')
        journey.refresh_from_db()
        self.assertEqual((journey.bot_score, journey.likely_bot), (30, False))
        self.assertIn('verified_email', signals(journey))

    def crawler(self, reverse_name, forward):
        with mock.patch('socket.gethostbyaddr', return_value=(reverse_name, [], [])), \
                mock.patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', (forward, 0))]):
            self.visit(self.client, '/', HTTP_USER_AGENT=GOOGLEOTHER, HTTP_X_FORWARDED_FOR='66.249.66.1')
        return Journey.objects.get()

    def test_a_crawler_claim_is_checked_by_dns_after_the_response(self):
        bot_score.clear_cache()
        journey = self.crawler('crawl-66-249-66-1.googlebot.com', '66.249.66.1')
        self.assertEqual((journey.signals['crawler'], journey.signals['crawler_check']), ('google', 'verified'))
        self.assertIn('crawler_verified', signals(journey))
        self.assertTrue(journey.likely_bot)
        self.assertNotIn('66.249.66.1', json.dumps(list(Journey.objects.values()), default=str))

    def test_a_fake_crawler_fails_the_check(self):
        bot_score.clear_cache()
        journey = self.crawler('ec2-66-249-66-1.compute.amazonaws.com', '66.249.66.1')
        self.assertEqual(journey.signals['crawler_check'], 'failed')
        self.assertIn('crawler_failed', signals(journey))
        self.assertEqual(journey.bot_score, 100)


class FilterAndReadTests(JourneyCase):
    def seed(self):
        now = timezone.now()
        person = Journey.objects.create(visitor='vp', started_at=now - timedelta(hours=2),
                                        last_at=now - timedelta(hours=2), landing='/', client='ios', country='US')
        journeys.add(person, 'home', '/', now=person.started_at)
        journeys.add(person, 'section', '/', 'features', now=person.started_at + timedelta(seconds=4), beacon=True)
        bot = Journey.objects.create(visitor='vb', started_at=now - timedelta(hours=1), last_at=now - timedelta(hours=1),
                                     landing='/home/', client='desktop', country='US', asn=16509,
                                     network='Amazon.com, Inc.')
        journeys.add(bot, 'home', '/home/', now=bot.started_at)
        person.refresh_from_db()
        bot.refresh_from_db()
        self.assertEqual((person.likely_bot, bot.likely_bot), (False, True))
        return person, bot

    def test_stats_count_likely_humans_by_default(self):
        person, bot = self.seed()
        for who, expected in (({}, [person.pk]), ({'who': 'humans'}, [person.pk]), ({'who': 'bots'}, [bot.pk]),
                              ({'who': 'all'}, [bot.pk, person.pk]), ({'who': 'nonsense'}, [person.pk])):
            f = journey_stats.filters_of({'days': 7, **who})
            self.assertEqual([r['id'] for r in journey_stats.sessions(f)['rows']], expected, who)
            self.assertEqual(journey_stats.funnel(f)['visitors'], len(expected), who)
        f = journey_stats.filters_of({'days': 7})
        fun = journey_stats.funnel(f)
        self.assertEqual((fun['who'], fun['split']), ('humans', {'humans': 1, 'bots': 1, 'threshold': 50}))
        self.assertIn('likely humans', fun['filters'])
        self.assertTrue(any('1 likely bot' in line for line in journey_stats.insights(f)['insights']))
        self.assertEqual(journey_stats.dropoffs(f)['stopped'], 1)
        self.assertEqual(journey_stats.dropoffs(journey_stats.filters_of({'who': 'all'}))['stopped'], 2)
        row = journey_stats.sessions(journey_stats.filters_of({'who': 'bots'}))['rows'][0]
        self.assertEqual((row['bot_score'], row['likely_bot'], row['network'], row['asn']),
                         (70, True, 'Amazon.com, Inc.', 16509))
        self.assertEqual([r['signal'] for r in row['bot_reasons']], ['datacenter', 'no_beacon'])
        self.assertEqual([w['label'] for w in journey_stats.options(f)['who']],
                         ['Likely humans (1)', 'Likely bots (1)', 'Humans and bots (2)'])

    def test_reads_take_who_and_carry_the_score(self):
        person, bot = self.seed()
        for name in ('journey_insights', 'journey_funnel', 'journey_dropoffs', 'journey_sessions'):
            for who in ('humans', 'bots', 'all'):
                found = registry.call_function(self.su, name, {'who': who})
                self.assertNotIn('error', found, (name, who))
                self.assertEqual(found['who'], who, name)
        self.assertEqual(registry.call_function(self.su, 'journey_sessions', {'who': 'bots'})['total'], 1)
        self.assertEqual(registry.call_function(self.su, 'journey_funnel', {})['visitors'], 1)
        one = registry.call_function(self.su, 'journey_session', {'journey_id': bot.pk})
        self.assertEqual((one['bot_score'], one['likely_bot'], one['bot_verdict'], one['bot_threshold']),
                         (70, True, 'Likely a bot', 50))
        self.assertTrue(one['bot_reasons'][0]['why'].startswith('A data-center network: Amazon.com, Inc.'))

    def test_pages_show_the_filter_and_the_reasons(self):
        person, bot = self.seed()
        admin = TwoFactorClient()
        admin.force_login(self.su)
        page = admin.get(reverse('platform:journeys'))
        self.assertContains(page, 'name="who"')
        self.assertContains(page, 'Likely bots (1)')
        self.assertContains(page, reverse('platform:journey', args=[person.pk]))
        self.assertNotContains(page, reverse('platform:journey', args=[bot.pk]))
        self.assertContains(page, '1 likely bot left out')
        bots = admin.get(reverse('platform:journeys') + '?who=bots')
        self.assertContains(bots, reverse('platform:journey', args=[bot.pk]))
        self.assertContains(bots, 'Bot 70')
        line = admin.get(reverse('platform:journey', args=[bot.pk]))
        self.assertContains(line, 'Likely a bot · 70 / 100')
        self.assertContains(line, 'A data-center network: Amazon.com, Inc. (AS16509)')
        self.assertContains(line, '+40')


class BackfillTests(JourneyCase):
    def test_rescore_recounts_from_the_steps(self):
        now = timezone.now()
        old = Journey.objects.create(visitor='vo', started_at=now - timedelta(minutes=5), last_at=now, landing='/')
        for i, (step, detail) in enumerate((('home', ''), ('section', 'try'), ('pricing', 'cost'), ('page', ''))):
            JourneyStep.objects.create(journey=old, step=step, detail=detail, path='/', at=now - timedelta(minutes=4 - i))
        quiet = Journey.objects.create(visitor='vq', started_at=now, last_at=now, landing='/home/')
        JourneyStep.objects.create(journey=quiet, step='home', path='/home/', at=now)
        Journey.objects.update(bot_score=0, bot_reasons=[], likely_bot=False, pages=0, beacons=0, signals={})
        call_command('rescore_journeys', stdout=open('/dev/null', 'w'))
        old.refresh_from_db()
        quiet.refresh_from_db()
        self.assertEqual((old.pages, old.beacons, old.signals['js_pages'], old.bot_score), (2, 2, 1, 0))
        self.assertEqual((quiet.pages, quiet.beacons, quiet.bot_score, quiet.likely_bot), (1, 0, 30, False))
