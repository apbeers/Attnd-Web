"""platform_admin/geo_block.py: the non-US geo-block monitor counts what blocking would refuse (never blocks),
skips exempt routes and crawlers, batches its counts per day, country and route, and shows them to platform admins
only (Platform → Geo block, the geo_block read)."""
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
from platform_admin import geo_block
from platform_admin.models import GeoBlockDay

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15'
BERLIN, AUSTIN = '81.2.69.10', '8.8.8.8'


@override_settings(GEO_BLOCK_MODE='monitor', ALLOWED_HOSTS=['*'])
class GeoBlockTests(TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        path = os.path.join(self.dir.name, 'city.mmdb')
        write_mmdb(path, [('81.2.69.0/24', {'city': {'names': {'en': 'Berlin'}}, 'country': {'iso_code': 'DE'}}),
                          ('8.8.8.0/24', {'country': {'iso_code': 'US'}})])
        geoip.reset(path)
        geo_block.reset()
        self.su = User.objects.create_user('su', 'boss@attnd.app', 'pw', is_superuser=True, is_staff=True)

    def tearDown(self):
        geo_block.reset()
        geoip.reset()
        self.dir.cleanup()

    def get(self, path, ip, ua=UA):
        return self.client.get(path, HTTP_X_FORWARDED_FOR=ip, HTTP_USER_AGENT=ua)

    def test_counts_without_blocking_and_batches(self):
        self.assertEqual(self.get('/privacy/', BERLIN).status_code, 200)
        self.get('/privacy/', BERLIN)
        self.get('/privacy/', AUSTIN)
        self.assertFalse(GeoBlockDay.objects.exists())  # pending until the flush
        geo_block.flush()
        row = GeoBlockDay.objects.get()
        self.assertEqual((row.country, row.count), ('DE', 2))
        self.assertIn('privacy', row.path)
        self.get('/privacy/', BERLIN)
        geo_block.flush()
        self.assertEqual(GeoBlockDay.objects.get().count, 3)
        self.assertNotIn(BERLIN, str(list(GeoBlockDay.objects.values())))

    def test_exempt_routes_and_crawlers(self):
        for path in ('/.well-known/apple-app-site-association', '/health/', '/oauth/authorize/', '/mcp'):
            self.get(path, BERLIN)
        self.get('/privacy/', BERLIN, ua='Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)')
        geo_block.flush()
        self.assertFalse(GeoBlockDay.objects.exists())

    def test_modes(self):
        with override_settings(GEO_BLOCK_MODE='off'):
            self.get('/privacy/', BERLIN)
            self.assertEqual(geo_block.mode(), 'off')
        with override_settings(GEO_BLOCK_MODE='enforce'):
            self.assertEqual(geo_block.mode(), 'monitor')  # enforce is not built: it only counts
            self.assertEqual(self.get('/privacy/', BERLIN).status_code, 200)
        geo_block.flush()
        self.assertEqual(GeoBlockDay.objects.get().count, 1)

    def test_report_page_read_and_purge(self):
        geo_block.add('DE', '/privacy/', 4)
        geo_block.add('BR', '/', 1)
        geo_block.flush()
        old = timezone.now() - timedelta(days=200)
        GeoBlockDay.objects.create(day=old.date(), country='FR', path='/', count=1, first_seen=old, last_seen=old)
        found = geo_block.report(7)
        self.assertEqual((found['mode'], found['total']), ('monitor', 5))
        self.assertEqual(found['countries'][0], {'country': 'DE', 'count': 4})
        self.assertEqual(registry.call_function(self.su, 'geo_block', {'country': 'br'})['total'], 1)
        admin = TwoFactorClient()
        admin.force_login(self.su)
        page = admin.get(reverse('platform:geo_block'))
        self.assertContains(page, 'IP geolocation and network owners by DB-IP')
        self.assertContains(page, '/privacy/')
        owner = User.objects.create_user('maria', 'maria@riverfest.org', 'pw')
        self.assertIn('error', registry.call_function(owner, 'geo_block', {}))
        self.client.force_login(owner)
        self.assertIn(self.client.get(reverse('platform:geo_block')).status_code, (302, 403, 404))
        GeoBlockDay.purge()
        self.assertFalse(GeoBlockDay.objects.filter(country='FR').exists())
