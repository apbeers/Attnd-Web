"""Database connection settings by process (attnd/dbconfig.py; docs/web/performance.md → Database connections)."""
from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase, TestCase

from attnd import dbconfig


class RoleTests(SimpleTestCase):
    def test_roles(self):
        self.assertEqual(dbconfig.role(['/app/.heroku/python/bin/gunicorn', 'attnd.asgi']), 'web')
        self.assertEqual(dbconfig.role(['manage.py', 'test']), 'web')
        self.assertEqual(dbconfig.role(['manage.py', 'runserver']), 'web')
        self.assertEqual(dbconfig.role(['manage.py', 'migrate', '--noinput']), 'migrate')
        self.assertEqual(dbconfig.role(['manage.py', 'run_scheduled_tasks']), 'command')
        self.assertEqual(dbconfig.role(['manage.py', 'process_ingest_jobs']), 'command')

    def test_timeouts_per_role(self):
        self.assertEqual(dbconfig.timeouts('web', {}), {
            'statement_timeout': 30_000, 'lock_timeout': 0, 'idle_in_transaction_session_timeout': 60_000})
        self.assertEqual(dbconfig.timeouts('command', {})['statement_timeout'], 300_000)
        self.assertEqual(dbconfig.timeouts('migrate', {}),
                         {'statement_timeout': 0, 'lock_timeout': 10_000, 'idle_in_transaction_session_timeout': 60_000})
        self.assertEqual(dbconfig.timeouts('web', {'DB_STATEMENT_TIMEOUT_MS': '0'})['statement_timeout'], 0)
        self.assertEqual(dbconfig.options('migrate', {}), '-c statement_timeout=0 -c lock_timeout=10000 '
                                                          '-c idle_in_transaction_session_timeout=60000')

    def test_pool_fits_essential_0(self):
        """One web process (12) + the release phase, the scheduler and a worker or tasks dyno (3 each) stay under
        essential-0's 20 connections."""
        web, command = dbconfig.pool('web', {}), dbconfig.pool('command', {})
        self.assertLessEqual(web['max_size'] + 2 * command['max_size'], 20)
        self.assertEqual((web['max_size'], command['max_size'], web['timeout']), (12, 3, 10.0))
        self.assertTrue(callable(web['check']))
        self.assertEqual(dbconfig.pool('web', {'DB_POOL_MAX': '6'})['max_size'], 6)

    def test_web_keeps_a_connection_open_per_request_thread(self):
        """Dec 28, 2026: opening a connection to production's database stalled 1-7 s at times; a request that had to
        open one waited, and past 10 s failed (the Mailgun 500s of Dec 16). The web pool keeps WEB_THREADS open."""
        self.assertEqual(dbconfig.pool('web', {})['min_size'], 4)
        self.assertEqual(dbconfig.pool('web', {'WEB_THREADS': '6'})['min_size'], 6)
        self.assertEqual(dbconfig.pool('web', {'DB_POOL_MIN': '2', 'WEB_THREADS': '6'})['min_size'], 2)
        self.assertEqual(dbconfig.pool('web', {'DB_POOL_MAX': '3'})['min_size'], 3)  # never above the maximum
        self.assertEqual(dbconfig.pool('command', {})['min_size'], 1)

    def test_a_command_waits_out_a_slow_connect(self):
        self.assertEqual(dbconfig.pool('command', {})['timeout'], 30.0)
        self.assertEqual(dbconfig.pool('command', {'DB_POOL_TIMEOUT': '5'})['timeout'], 30.0)  # the web's setting
        self.assertEqual(dbconfig.pool('command', {'DB_POOL_TIMEOUT_COMMAND': '12'})['timeout'], 12.0)


class LiveConnectionTests(TestCase):
    def test_this_process_has_the_web_timeouts(self):
        self.assertEqual(settings.DB_ROLE, 'web')
        with connection.cursor() as cursor:
            cursor.execute('SHOW statement_timeout')
            self.assertEqual(cursor.fetchone()[0], '30s')
            cursor.execute('SHOW idle_in_transaction_session_timeout')
            self.assertEqual(cursor.fetchone()[0], '1min')

    def test_a_slow_statement_is_cancelled(self):
        from django.db import OperationalError
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '50ms'")
            with self.assertRaises(OperationalError):
                cursor.execute('SELECT pg_sleep(1)')


class SitemapTests(TestCase):
    def test_the_sitemap_is_bounded(self):
        from django.utils import timezone

        from events.models import Event
        from home import sitemaps
        for i in range(3):
            Event.objects.create(name=f'Fair {i}', event_code=f'FAIR{i}', start_time=timezone.now(), public=True,
                                 paid=True)
        with self.assertNumQueries(1):
            items = sitemaps.EventSitemap().items()
        self.assertEqual([e.event_code for e in items], ['FAIR2', 'FAIR1', 'FAIR0'])
        original = sitemaps.MAX_EVENTS
        sitemaps.MAX_EVENTS = 2
        try:
            self.assertEqual(len(sitemaps.EventSitemap().items()), 2)
        finally:
            sitemaps.MAX_EVENTS = original
        xml = self.client.get('/sitemap.xml', secure=True).content.decode()
        self.assertIn('/join/FAIR0/', xml)


class ThreadConnectionTests(SimpleTestCase):
    def test_every_background_thread_gives_its_connection_back(self):
        """A thread that ends holding a pooled connection never returns it: the pool runs dry (production, Nov 30 and
        Dec 6, 2026). Every module that starts a thread closes its connection (`connection.close()`,
        `connections.close_all()`) in the thread's `finally`."""
        import re
        from pathlib import Path
        root = Path(settings.BASE_DIR)
        missing = []
        for path in root.rglob('*.py'):
            rel = path.relative_to(root).as_posix()
            if rel.startswith(('.venv/', 'scripts/', 'live_tests/', 'journey/')) or '/tests' in rel or \
                    rel.split('/')[-1].startswith('tests'):
                continue
            text = path.read_text()
            if re.search(r'threading\.Thread\(', text) and not re.search(
                    r'connection\.close\(\)|connections\.close_all\(\)', text):
                missing.append(rel)
        self.assertEqual(missing, [])
