"""Which server this is (attnd/environment.py): derived from SITE_URL, the ENVIRONMENT override, the call sites that
read it, and the architecture rule that keeps host comparisons out of the code."""
import re
import tomllib
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from attnd import environment, indexnow, middleware, staff_alerts
from diagnostics import context
from events import push, showcase
from journey import runs


class DeriveTests(SimpleTestCase):
    def test_derived_from_site_url(self):
        cases = {
            'https://attnd.app': 'production', 'https://attnd.app/': 'production', 'https://www.attnd.app': 'production',
            'https://ATTND.app': 'production', 'https://dev.attnd.app': 'dev', 'http://127.0.0.1:8000': 'local',
            'https://dev.example.com': 'local', 'https://attnd.app.example.com': 'local', '': 'local',
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(environment.derive(url), expected)

    @override_settings(ENVIRONMENT='')
    def test_unset_follows_site_url(self):
        for url, prod, dev in (('https://attnd.app', True, False), ('https://dev.attnd.app', False, True),
                               ('http://localhost:8000', False, False)):
            with self.subTest(url=url), override_settings(SITE_URL=url):
                self.assertEqual((environment.is_production(), environment.is_dev()), (prod, dev))

    def test_explicit_setting_wins(self):
        with override_settings(SITE_URL='https://attnd.app', ENVIRONMENT='dev'):
            self.assertEqual(environment.name(), 'dev')
            self.assertFalse(environment.is_production())
        with override_settings(SITE_URL='https://dev.attnd.app', ENVIRONMENT='production'):
            self.assertTrue(environment.is_production())
        with override_settings(SITE_URL='https://attnd.app', ENVIRONMENT='local'):
            self.assertEqual(environment.name(), 'local')


@override_settings(ENVIRONMENT='', DEBUG=False, SHOWCASE_EVENTS=None, JOURNEY_CI_KEY='k', INDEXNOW_KEY='abcd1234',
                   INDEXNOW_ANY_SITE=False)
class CallSiteTests(SimpleTestCase):
    """Every former host check gives today's answer on each server, and follows ENVIRONMENT when it is set."""

    def facts(self):
        return {'indexable': middleware.indexable(), 'indexnow': indexnow.enabled(), 'alerts': staff_alerts.env(),
                'logs': context.env(), 'showcase': showcase.enabled(), 'journey': runs.enabled(),
                'journey_pushes': push.journey_pushes()}

    def test_production(self):
        expected = {'indexable': True, 'indexnow': True, 'alerts': 'prod', 'logs': 'prod', 'showcase': False,
                    'journey': False, 'journey_pushes': False}
        for kw in ({'SITE_URL': 'https://attnd.app'}, {'SITE_URL': 'https://www.attnd.app'},
                   {'SITE_URL': 'https://dev.attnd.app', 'ENVIRONMENT': 'production'}):
            with self.subTest(**kw), override_settings(**kw):
                self.assertEqual(self.facts(), expected)

    def test_production_on_azures_own_address_is_not_indexed(self):
        with override_settings(SITE_URL='https://attnd-prod-x.azurewebsites.net', ENVIRONMENT='production'):
            self.assertEqual((middleware.indexable(), staff_alerts.env()), (False, 'prod'))

    def test_dev(self):
        expected = {'indexable': False, 'indexnow': False, 'alerts': 'dev', 'logs': 'dev', 'showcase': True,
                    'journey': True, 'journey_pushes': True}
        for kw in ({'SITE_URL': 'https://dev.attnd.app'}, {'SITE_URL': 'https://attnd.app', 'ENVIRONMENT': 'dev'}):
            with self.subTest(**kw), override_settings(**kw):
                self.assertEqual(self.facts(), expected)

    def test_local(self):
        with override_settings(SITE_URL='http://127.0.0.1:8000'):
            self.assertEqual(self.facts(), {'indexable': False, 'indexnow': False, 'alerts': 'dev', 'logs': 'dev',
                                            'showcase': False, 'journey': True, 'journey_pushes': True})


class ArchRuleTests(SimpleTestCase):
    """The environment-from-helper rule (docs/arch.toml) catches the host comparisons it replaced."""

    def pattern(self):
        rules = tomllib.loads((Path(settings.BASE_DIR) / 'docs' / 'arch.toml').read_text())['rule']
        rule = next(r for r in rules if r['id'] == 'environment-from-helper')
        return re.compile(rule['pattern'])

    def test_catches_host_checks(self):
        rx = self.pattern()
        for code in ("settings.SITE_URL.rstrip('/') == 'https://attnd.app'",
                     "host in ('attnd.app', 'www.attnd.app')",
                     "host not in ('attnd.app', 'www.attnd.app')",
                     "not settings.SITE_URL.endswith('//attnd.app')",
                     "host == 'dev.attnd.app'",
                     "location.hostname === 'attnd.app'"):
            with self.subTest(code=code):
                self.assertTrue(rx.search(code))

    def test_leaves_other_uses(self):
        rx = self.pattern()
        for code in ("SITE_URL = os.getenv('SITE_URL', 'https://attnd.app')", "environment.is_production()",
                     "STAFF_ALERT_EMAILS=['andrew@attnd.app']", "f'https://attnd.app/join/{code}/'"):
            with self.subTest(code=code):
                self.assertFalse(rx.search(code))
