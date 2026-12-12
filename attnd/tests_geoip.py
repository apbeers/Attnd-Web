"""attnd/geoip.py: the stdlib MaxMind DB reader over a tiny file (attnd/testing.write_mmdb), the place it gives
(city, region, country; never anything for private or unknown addresses) and its status."""
import os
import tempfile

from django.test import SimpleTestCase, override_settings

from attnd import geoip
from attnd.testing import write_mmdb

NETWORKS = [
    ('8.8.8.0/24', {'city': {'names': {'en': 'Austin'}}, 'subdivisions': [{'names': {'en': 'Texas'}}],
                    'country': {'iso_code': 'US', 'names': {'en': 'United States'}},
                    'location': {'latitude': 30.27, 'longitude': -97.74}}),
    ('81.2.69.0/25', {'city': {'names': {'en': 'Berlin'}}, 'country': {'iso_code': 'de'}}),
    ('2a00:1450::/32', {'city': {'names': {'en': 'Lyon'}}, 'country': {'iso_code': 'FR'}}),
]


class GeoipTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'city.mmdb')
        write_mmdb(self.path, NETWORKS, build_epoch=1_796_000_000)
        geoip.reset(self.path)

    def tearDown(self):
        geoip.reset()
        self.dir.cleanup()

    def test_places_v4_and_v6(self):
        self.assertEqual(geoip.place('8.8.8.8'), {'city': 'Austin', 'region': 'Texas', 'country': 'US'})
        self.assertEqual(geoip.place('81.2.69.10'), {'city': 'Berlin', 'region': '', 'country': 'DE'})
        self.assertEqual(geoip.country('2a00:1450:4001::1'), 'FR')

    def test_unknown_private_and_junk_give_nothing(self):
        for ip in ('81.2.69.200', '1.1.1.1', '10.0.0.1', '127.0.0.1', 'unknown', '', None):
            self.assertEqual(geoip.place(ip), geoip.EMPTY, ip)

    def test_status_names_the_build_and_the_credit(self):
        found = geoip.status()
        self.assertTrue(found['loaded'])
        self.assertEqual(found['month'], '2026-11')
        self.assertEqual((found['credit'], found['credit_url']), ('IP geolocation by DB-IP', 'https://db-ip.com'))

    def test_no_file_no_place(self):
        with override_settings(GEOIP_PATH=os.path.join(self.dir.name, 'missing.mmdb')):
            geoip.reset()
            self.assertEqual(geoip.place('8.8.8.8'), geoip.EMPTY)
            self.assertFalse(geoip.status()['loaded'])

    def test_a_broken_file_is_not_loaded(self):
        bad = os.path.join(self.dir.name, 'bad.mmdb')
        with open(bad, 'wb') as f:
            f.write(b'not a database')
        geoip.reset(bad)
        self.assertEqual(geoip.place('8.8.8.8'), geoip.EMPTY)
