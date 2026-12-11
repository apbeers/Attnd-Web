"""The MCP server (docs/web/mcp-design.md): OAuth with grants, the tool service, the confirm page and the protocol over ASGI."""

import base64
import hashlib
import json
import secrets
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from oauth2_provider.models import Application

from agent.models import AgentRun, AgentStep
from console.testing import TwoFactorClient
from events.models import Event
from mcp_server import grants, service
from mcp_server import testing as mcp_testing
from mcp_server.models import McpGrant

CALLBACK = 'https://claude.ai/api/mcp/auth_callback'


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


class McpTestCase(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', 'staff@example.com', 'pw-long-enough-1', is_staff=True)
        self.organizer = User.objects.create_user('org', 'org@example.com', 'pw-long-enough-2')
        self.app = Application.objects.create(
            name='Claude', client_type=Application.CLIENT_PUBLIC, redirect_uris=CALLBACK,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE)
        self.event = Event.objects.create(name='Prairie Fest', event_code='PRAIRIE', user=self.staff,
                                          start_time=timezone.now() + timedelta(days=3))

    def connect(self, user=None, client=None, resource=None, client_id=None):
        """The whole OAuth dance as Claude does it: consent, then the code exchange. Returns the token JSON."""
        user = user or self.staff
        client = client or TwoFactorClient()
        client.force_login(user)
        verifier, challenge = pkce()
        client_id = client_id or self.app.client_id
        params = {'response_type': 'code', 'client_id': client_id, 'redirect_uri': CALLBACK,
                  'scope': 'mcp offline_access', 'state': 'xyz', 'code_challenge': challenge,
                  'code_challenge_method': 'S256', 'resource': resource or settings.MCP_RESOURCE_URL}
        page = client.get(reverse('oauth2_provider:authorize'), params, secure=True)
        self.assertEqual(page.status_code, 200, page.content[:500])
        self.assertContains(page, 'Connect Claude to Attnd?')
        self.assertContains(page, 'claude.ai')
        done = client.post(reverse('oauth2_provider:authorize'), {**params, 'allow': 'Authorize'}, secure=True)
        # The browser must be allowed to follow the redirect back to the assistant (CSP form-action)
        policy = page.headers.get('Content-Security-Policy', '')
        self.assertIn('https://claude.ai', policy.split('form-action', 1)[1].split(';', 1)[0])
        self.assertEqual(done.status_code, 302, done.content[:500])
        query = parse_qs(urlsplit(done['Location']).query)
        self.assertEqual(query['state'], ['xyz'])
        self.assertEqual(query['iss'], [settings.SITE_URL])  # RFC 9207
        tokens = Client().post(reverse('oauth2_provider:token'), {
            'grant_type': 'authorization_code', 'code': query['code'][0], 'redirect_uri': CALLBACK,
            'client_id': client_id, 'code_verifier': verifier,
            'resource': resource or settings.MCP_RESOURCE_URL}, secure=True)
        self.assertEqual(tokens.status_code, 200, tokens.content[:500])
        return tokens.json()

    def refresh(self, refresh_token):
        return Client().post(reverse('oauth2_provider:token'), {
            'grant_type': 'refresh_token', 'refresh_token': refresh_token, 'client_id': self.app.client_id},
            secure=True)


class OAuthTests(McpTestCase):
    def test_connect_makes_a_grant_with_its_own_session(self):
        tokens = self.connect()
        self.assertIn('refresh_token', tokens)
        self.assertEqual(tokens['expires_in'], 3600)
        grant = McpGrant.objects.get()
        self.assertEqual((grant.user, grant.client_name, grant.redirect_host), (self.staff, 'Claude', 'claude.ai'))
        principal = grants.principal(tokens['access_token'])
        self.assertEqual(principal.user, self.staff)
        self.assertEqual(principal.grant, grant)
        # Tokens are stored as checksums only (RFC 9700)
        from oauth2_provider.models import AccessToken
        self.assertFalse(AccessToken.objects.filter(token=tokens['access_token']).exists())

    def test_claudes_client_metadata_document(self):
        """Claude identifies itself with a metadata URL whose document also lists the jwt-bearer grant (Nov 25, 2026:
        the toolkit refused it); only the grants we offer are kept, and the whole connection works."""
        claude = 'https://claude.ai/oauth/mcp-oauth-client-metadata'
        document = {'client_id': claude, 'client_name': 'Claude', 'client_uri': 'https://claude.ai',
                    'redirect_uris': [CALLBACK], 'response_types': ['code'], 'token_endpoint_auth_method': 'none',
                    'grant_types': ['authorization_code', 'refresh_token',
                                    'urn:ietf:params:oauth:grant-type:jwt-bearer']}
        with mock.patch('oauth2_provider.cimd.SafeMetadataFetcher.fetch', return_value=(document, 3600)):
            tokens = self.connect(client_id=claude)
        self.assertIsNotNone(grants.principal(tokens['access_token']))
        self.assertEqual(McpGrant.objects.get().client_name, 'Claude')
        # Another host's document is refused
        client = TwoFactorClient()
        client.force_login(self.staff)
        other = 'https://evil.example/client.json'
        with mock.patch('oauth2_provider.cimd.SafeMetadataFetcher.fetch', return_value=({**document, 'client_id': other}, 3600)):
            response = client.get(reverse('oauth2_provider:authorize'), {
                'response_type': 'code', 'client_id': other, 'redirect_uri': CALLBACK, 'code_challenge': 'x' * 43,
                'code_challenge_method': 'S256'}, secure=True)
        self.assertEqual(response.status_code, 400)

    def test_refresh_rotates_and_a_reused_token_ends_the_connection(self):
        tokens = self.connect()
        again = self.refresh(tokens['refresh_token'])
        self.assertEqual(again.status_code, 200, again.content)
        fresh = again.json()
        self.assertNotEqual(fresh['refresh_token'], tokens['refresh_token'])
        self.assertIsNotNone(grants.principal(fresh['access_token']))
        provider = {**settings.OAUTH2_PROVIDER, 'REFRESH_TOKEN_GRACE_PERIOD_SECONDS': 0}
        with override_settings(OAUTH2_PROVIDER=provider):
            reused = self.refresh(tokens['refresh_token'])
            self.assertEqual(reused.status_code, 400)
            self.assertEqual(self.refresh(fresh['refresh_token']).status_code, 400)  # the whole family is gone

    def test_refresh_outlives_the_browser_session(self):
        browser = TwoFactorClient()
        tokens = self.connect(client=browser)
        browser.logout()  # signing out of the browser doesn't end the assistant's connection
        self.assertIsNotNone(grants.principal(tokens['access_token']))
        self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 200)

    def test_revoke_password_change_staff_removal_and_age_end_it(self):
        for end in ('revoke', 'password', 'staff', 'age'):
            with self.subTest(end):
                tokens = self.connect()
                grant = McpGrant.objects.order_by('-pk').first()
                if end == 'revoke':
                    grants.revoke(grant, 'test')
                elif end == 'password':
                    self.staff.set_password('a-new-password-3')
                    self.staff.save()
                elif end == 'staff':
                    User.objects.filter(pk=self.staff.pk).update(is_staff=False)
                else:
                    McpGrant.objects.filter(pk=grant.pk).update(created_at=timezone.now() - timedelta(days=91))
                self.staff.refresh_from_db()
                self.assertIsNone(grants.principal(tokens['access_token']))
                self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 400)
                grant.refresh_from_db()
                self.assertIsNotNone(grant.revoked_at)
                User.objects.filter(pk=self.staff.pk).update(is_staff=True)
                self.staff.refresh_from_db()

    def test_only_staff_and_only_this_server(self):
        client = TwoFactorClient()
        client.force_login(self.organizer)
        response = client.get(reverse('oauth2_provider:authorize'), {'client_id': self.app.client_id,
                                                                     'response_type': 'code'}, secure=True)
        self.assertEqual(response.status_code, 404)
        client.force_login(self.staff)
        response = client.get(reverse('oauth2_provider:authorize'), {
            'client_id': self.app.client_id, 'response_type': 'code', 'redirect_uri': CALLBACK,
            'resource': 'https://attnd.app.evil.example/mcp'}, secure=True)
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(grants.principal('not-a-token'))

    def test_a_password_alone_never_reaches_the_consent_page(self):
        """Launch audit B2: a session signed in with the password but not past the second step is sent to the
        second step at /oauth/authorize/ (GET and POST), so no grant can come from a password alone."""
        from oauth2_provider.models import Grant

        from console.models import TwoFactorDevice
        params = {'client_id': self.app.client_id, 'response_type': 'code', 'redirect_uri': CALLBACK,
                  'code_challenge': 'x' * 43, 'code_challenge_method': 'S256'}
        browser = Client()
        browser.force_login(self.staff)  # no authenticator yet: enrollment first
        response = browser.get(reverse('oauth2_provider:authorize'), params, secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(reverse('two_factor_setup')), response['Location'])
        TwoFactorDevice.objects.create(user=self.staff, secret='JBSWY3DPEHPK3PXP', confirmed=True)
        browser.force_login(self.staff)
        for response in (browser.get(reverse('oauth2_provider:authorize'), params, secure=True),
                         browser.post(reverse('oauth2_provider:authorize'), {**params, 'allow': 'Authorize'},
                                      secure=True)):
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response['Location'].startswith(reverse('two_factor_verify')), response['Location'])
        self.assertFalse(Grant.objects.exists())
        self.assertFalse(McpGrant.objects.exists())

    def test_the_grant_session_is_past_the_second_step_only_when_the_consent_was(self):
        from importlib import import_module

        from django.core.cache import cache

        from console import twofactor
        SessionStore = import_module(settings.SESSION_ENGINE).SessionStore
        self.connect()
        grant = McpGrant.objects.get()
        self.assertEqual(SessionStore(grant.session_key).get(twofactor.SESSION_KEY), str(self.staff.pk))
        self.assertIsNone(cache.get(grants._consent_key(self.staff)))  # the consent's mark is used up
        # a session made without a verified consent is not marked
        self.assertIsNone(SessionStore(grants.new_session(self.staff)).get(twofactor.SESSION_KEY))

    def test_a_code_from_an_unverified_consent_is_refused(self):
        """Should a code ever be issued without the second step (the mark missing or expired), the exchange is refused
        for staff and no grant is made."""
        from django.core.cache import cache
        with mock.patch.object(grants, 'note_consent', lambda request: cache.delete(grants._consent_key(request.user))):
            with self.assertRaises(AssertionError):  # connect() expects a 200 from the token endpoint
                self.connect()
        self.assertFalse(McpGrant.objects.exists())
        self.assertFalse(grants.second_step_ok(self.staff))
        self.assertTrue(grants.second_step_ok(self.organizer))  # no second step at all: nothing to skip

    def test_signed_out_people_are_sent_to_sign_in(self):
        response = Client().get(reverse('oauth2_provider:authorize'), {'client_id': self.app.client_id},
                                secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_metadata(self):
        server = Client().get('/.well-known/oauth-authorization-server', secure=True).json()
        self.assertEqual(server['issuer'], settings.SITE_URL)
        self.assertEqual(server['code_challenge_methods_supported'], ['S256'])
        self.assertTrue(server['client_id_metadata_document_supported'])
        self.assertIn('none', server['token_endpoint_auth_methods_supported'])
        self.assertNotIn('registration_endpoint', server)
        self.assertEqual(sorted(server['grant_types_supported']), ['authorization_code', 'refresh_token'])
        for path in ('/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'):
            resource = Client().get(path, secure=True).json()
            self.assertEqual(resource['resource'], settings.MCP_RESOURCE_URL, path)
            self.assertEqual(resource['authorization_servers'], [settings.SITE_URL])
        with override_settings(MCP_ENABLED=False):
            self.assertEqual(Client().get('/.well-known/oauth-authorization-server', secure=True).status_code, 404)


class ServiceTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.tokens = self.connect()
        self.principal = grants.principal(self.tokens['access_token'])

    def test_the_tool_list(self):
        names = {t['name'] for t in service.tools(self.staff)}
        self.assertTrue({'list_events', 'search_events', 'read_page', 'search_everything', 'show_event_overview',
                         'set_prospects_status', 'save_prospect', 'create_test_event', 'find_actions',
                         'describe_action', 'run_read', 'run_action'} <= names, names)
        self.assertFalse(names & {'ask_user', 'finish', 'show', 'fill_form', 'remember', 'propose_changes',
                                  'delete_event', 'get_component', 'approve_event_claim'})
        # Editing (owner, Nov 26, 2026): writes run; sending and publishing come back as a confirmation link.
        self.assertTrue({'add_location', 'edit_location', 'add_schedule_item', 'edit_schedule_item',
                         'send_notification', 'publish_changes', 'draft_prospect_pitch', 'show_event_usage',
                         'show_event_billing'} <= names, names)
        app = next(t for t in service.tools(self.staff) if t['name'] == 'show_event_overview')
        self.assertEqual(app['_meta'], {'ui': {'resourceUri': service.CARD_URI}})
        cards = next(t for t in service.tools(self.staff) if t['name'] == 'show_component')
        self.assertEqual(cards['_meta'], {'ui': {'resourceUri': service.CARD_URI}})
        self.assertIn('event_tile', cards['inputSchema']['properties']['component']['enum'])

    def test_a_read_runs_as_the_person_and_is_logged_as_an_mcp_run(self):
        out = service.call(self.principal, 'list_events', {})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('Prairie Fest', out['text'])
        run = AgentRun.objects.get(source=AgentRun.SOURCE_MCP)
        self.assertEqual((run.status, run.client, run.goal), (AgentRun.DONE, 'Claude', 'list_events'))
        self.assertEqual(run.session_key, self.principal.grant.session_key)
        # The chat's own lists leave it out
        client = TwoFactorClient()
        client.force_login(self.staff)
        runs = client.get(reverse('agent:runs'), secure=True).json()['runs']
        self.assertEqual(runs, [])

    def test_unknown_tools_are_refused(self):
        out = service.call(self.principal, 'no_such_tool', {'event_id': self.event.pk})
        self.assertTrue(out['is_error'])
        self.assertIn('find_actions', out['text'])
        # a catalog capability keeps its name (tool names stay stable): it runs, and delete always asks first
        out = service.call(self.principal, 'delete_event', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())

    def test_a_test_event_import_runs_directly(self):
        # Owner, Nov 30, 2026: testing-only AI imports (a few cents) don't ask.
        from prospects.models import Prospect
        from scrape.models import IngestJob
        prospect = Prospect.objects.create(name='Art Walk', urls=['https://art.example/'])
        with mock.patch('scrape.jobs._start_background'), self.captureOnCommitCallbacks(execute=True):
            out = service.call(self.principal, 'create_test_event', {'prospect_id': prospect.pk, 'pk': prospect.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertNotEqual((out['structured'] or {}).get('status'), 'waiting_for_confirmation')
        self.assertFalse(AgentStep.objects.filter(confirm_state=AgentStep.CONFIRM_PENDING).exists())
        self.assertTrue(IngestJob.objects.filter(testing_only=True).exists())

    def test_an_always_ask_action_waits_for_the_browser(self):
        out = mcp_testing.call(self.principal, 'archive_event', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        step = AgentStep.objects.get(confirm_state=AgentStep.CONFIRM_PENDING)
        self.assertEqual(step.kind, AgentStep.KIND_BUTTON)
        self.assertIn(reverse('mcp:confirm', args=[step.pk]), out['structured']['confirm_url'])
        browser = TwoFactorClient()
        browser.force_login(self.staff)
        page = browser.get(reverse('mcp:confirm', args=[step.pk]), secure=True)
        self.assertContains(page, 'Nothing happens until you press Confirm')
        wrong = browser.post(reverse('mcp:confirm', args=[step.pk]), {'decision': 'confirm', 'hash': 'x'}, secure=True)
        self.assertContains(wrong, 'doesn')
        with mock.patch('agent.loop._run_button') as runs:
            browser.post(reverse('mcp:confirm', args=[step.pk]), {'decision': 'confirm', 'hash': step.confirm_hash},
                         secure=True)
        runs.assert_called_once()
        self.assertEqual(runs.call_args.args[0].session_key, browser.session.session_key)  # as the browser
        # Someone else can't see it
        other = TwoFactorClient()
        other.force_login(User.objects.create_user('s2', 's2@example.com', 'pw-long-enough-4', is_staff=True))
        self.assertEqual(other.get(reverse('mcp:confirm', args=[step.pk]), secure=True).status_code, 404)

    def test_event_overview_app(self):
        out = service.call(self.principal, 'show_event_overview', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('Prairie Fest', out['structured']['html'])
        self.assertIn('component--event_overview', out['structured']['html'])
        self.assertNotIn('<', out['text'])  # the text is the component's JSON
        theirs = Event.objects.create(name='Theirs', event_code='THEIRS', user=self.organizer,
                                      start_time=timezone.now())
        self.assertTrue(service.call(self.principal, 'show_event_overview', {'event_id': theirs.pk})['is_error'])
        html = service.read_resource(service.OVERVIEW_URI)
        self.assertEqual(html['mimeType'], 'text/html;profile=mcp-app')
        self.assertIn('ui/initialize', html['text'])
        self.assertIn('https://tile.openstreetmap.org', service.read_resource(service.CARD_URI)['_meta']['ui']['csp']
                      ['resourceDomains'])

    def test_cards_work_inside_a_sandboxed_iframe(self):
        # Nov 25, 2026 (tested from a Claude chat on dev): the QR images and links were relative console addresses
        # (no Attnd origin and no cookies in the client's iframe), the map stayed blank and times were in UTC.
        import re
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from events.models import Location
        chicago = ZoneInfo('America/Chicago')
        Event.objects.filter(pk=self.event.pk).update(
            timezone='America/Chicago', start_time=datetime(2026, 11, 25, 19, 15, tzinfo=chicago),
            end_time=datetime(2026, 11, 25, 23, 0, tzinfo=chicago), latitude=32.75, longitude=-97.33)
        Location.objects.create(event=self.event, name='Main Stage', latitude=32.751, longitude=-97.331)
        Location.objects.create(event=self.event, name='Taco Row', latitude=32.752, longitude=-97.329)
        html = service.call(self.principal, 'show_event_overview', {'event_id': self.event.pk})['structured']['html']
        self.assertNotRegex(html, r'(src|href|action)="/(?!/)')  # every address absolute
        self.assertNotIn('qr.png"', html.replace('qr.png?download', ''))  # the QR is inline…
        self.assertIn('src="data:image/png;base64,', html)
        self.assertIn('target="_blank"', html)
        self.assertNotIn('data-event-map', html)  # …and the map a static picture with its two pins
        self.assertEqual(len(re.findall(r'<title>(Main Stage|Taco Row)</title>', html)), 2)
        self.assertIn('tile.openstreetmap.org/', html)
        self.assertNotIn('Thu Nov 26', html)  # 7:15 PM Central, not 1:15 AM UTC
        out = service.call(self.principal, 'show_component', {'component': 'event_tile', 'items': [{}]})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('component--event_tile', out['structured']['html'])
        self.assertIn('Wed Nov 25, 2026', out['structured']['html'])
        self.assertTrue(service.call(self.principal, 'show_component', {'component': 'nope', 'items': [{}]})['is_error'])

    def test_connected_apps_page(self):
        client = TwoFactorClient()
        client.force_login(self.staff)
        page = client.get(reverse('platform:connected_apps'), secure=True)
        self.assertContains(page, 'Claude')
        self.assertContains(page, settings.MCP_RESOURCE_URL)
        grant = McpGrant.objects.get()
        self.assertContains(page, 'component--connected_app_row')  # each connection is a component with Revoke
        self.assertContains(page, f'name="grant_id" value="{grant.pk}"')
        from console import components as C
        row = C.load(self.staff, 'connected_app_row', {'grant_id': grant.pk})
        self.assertEqual([(a['name'], a['confirm']) for a in row['actions']], [('revoke_connected_app', True)])
        self.assertEqual(len(C.load(self.staff, 'connected_apps', {})['parts']), 1)
        client.post(reverse('platform:connected_app_revoke'), {'grant_id': grant.pk}, secure=True)
        grant.refresh_from_db()
        self.assertIsNotNone(grant.revoked_at)
        self.assertIsNone(grants.principal(self.tokens['access_token']))
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.get(reverse('platform:connected_apps'), secure=True).status_code, 404)


class AnnotationTests(ServiceTests):
    def test_reads_are_marked_read_only_and_writes_are_not(self):
        """Clients allow read-only tools by default (owner, Dec 1, 2026); only the registry's writes may ask."""
        from agent import registry
        defs = {t['name']: t for t in service.tools(self.staff)}
        writes = {a.name: a for a in registry.writes_for(self.staff).values() if a.mcp}
        writes['run_action'] = registry.Action('run_action', 'the gateway')  # never destructive: Attnd's gate asks
        self.assertTrue(writes)
        for name, tool in defs.items():
            hints = tool['annotations']
            if name == 'card_action':  # a card's button or form (app-only): a write; always-ask ones still wait
                self.assertFalse(hints['readOnlyHint'], name)
                self.assertEqual(tool['_meta']['ui']['visibility'], ['app'])
            elif name in writes:
                self.assertFalse(hints['readOnlyHint'], name)
                self.assertEqual(hints['destructiveHint'], bool(writes[name].confirm), name)
                if name.startswith('edit_'):
                    self.assertTrue(hints['idempotentHint'], name)
                if name.startswith(('create_', 'send_', 'add_')):
                    self.assertFalse(hints['idempotentHint'], name)
            else:
                self.assertTrue(hints['readOnlyHint'], name)
                self.assertFalse(hints['destructiveHint'], name)
        for read in ('list_events', 'list_prospects', 'show_event_overview', 'show_component', 'search_logs',
                     'sales_playbook', 'task_status'):
            if read in defs:
                self.assertTrue(defs[read]['annotations']['readOnlyHint'], read)

    def test_the_protocol_carries_the_annotations(self):
        from mcp import types as t
        result = t.ListToolsResult.model_validate({'tools': service.tools(self.staff)})
        wire = result.model_dump(by_alias=True, exclude_none=True)
        tool = next(x for x in wire['tools'] if x['name'] == 'list_events')
        self.assertTrue(tool['annotations']['readOnlyHint'])


class ProtocolTests(McpTestCase):
    """The ASGI app at /mcp, as Claude talks to it."""

    def setUp(self):
        super().setUp()
        self.token = self.connect()['access_token']

    def exchange(self, *messages, token=None):
        import httpx

        from mcp_server.server import McpApp, Router

        async def fallback(scope, receive, send):
            raise AssertionError('only /mcp in these tests')

        async def go():
            app = McpApp()
            transport = httpx.ASGITransport(app=Router(fallback, app))
            headers = {'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-11-25'}
            if token is not False:
                headers['Authorization'] = f'Bearer {token or self.token}'
            out = []
            async with httpx.AsyncClient(transport=transport, base_url='http://testserver') as http:
                for message in messages:
                    out.append(await http.post('/mcp', json=message, headers=headers))
            if getattr(app, '_task', None):
                app._task.cancel()
            return out
        return async_to_sync(go)()

    def test_without_a_token_the_client_is_told_where_to_sign_in(self):
        (response,) = self.exchange({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, token=False)
        self.assertEqual(response.status_code, 401)
        challenge = response.headers['www-authenticate']
        self.assertIn(f'resource_metadata="{settings.SITE_URL}/.well-known/oauth-protected-resource/mcp"', challenge)
        self.assertIn('scope="mcp"', challenge)
        (response,) = self.exchange({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, token='nope')
        self.assertEqual(response.status_code, 401)
        self.assertIn('error="invalid_token"', response.headers['www-authenticate'])

    def test_initialize_list_call_and_the_app_resource(self):
        init = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
            'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}}}
        listing = {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}}
        call = {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                'params': {'name': 'list_events', 'arguments': {}}}
        read = {'jsonrpc': '2.0', 'id': 4, 'method': 'resources/read', 'params': {'uri': service.OVERVIEW_URI}}
        responses = self.exchange(init, listing, call, read)
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text[:500])
        first, tools, called, resource = (r.json() for r in responses)
        self.assertEqual(first['result']['serverInfo']['name'], 'attnd')
        self.assertIn('tools', first['result']['capabilities'])
        names = {t['name'] for t in tools['result']['tools']}
        self.assertIn('show_event_overview', names)
        self.assertIn('Prairie Fest', json.dumps(called['result']))
        self.assertFalse(called['result'].get('isError'))
        self.assertEqual(resource['result']['contents'][0]['mimeType'], 'text/html;profile=mcp-app')

    def test_the_gateway_over_the_protocol(self):
        init = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
            'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}}}
        listing = {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}}
        qr = {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {
            'name': 'run_read', 'arguments': {'name': 'page:event_qr_code', 'args': {'event_id': self.event.pk}}}}
        first, tools, called = (r.json() for r in self.exchange(init, listing, qr))
        self.assertIn('find_actions', first['result']['instructions'])
        listed = {t['name']: t for t in tools['result']['tools']}
        self.assertLessEqual(len(listed), 60)
        self.assertTrue({'find_actions', 'describe_action', 'run_read', 'run_action'} <= set(listed))
        self.assertTrue(listed['run_read']['annotations']['readOnlyHint'])
        self.assertFalse(listed['run_action']['annotations']['destructiveHint'])
        self.assertFalse(called['result'].get('isError'), called)
        image = next(c for c in called['result']['content'] if c['type'] == 'image')
        self.assertEqual(image['mimeType'], 'image/png')


class McpToolsRoundTwoTests(McpTestCase):
    """Owner, Nov 26, 2026: editing, usage, billing and prospect pitch drafts over MCP."""

    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])

    def test_editing_runs_and_sending_waits_for_a_confirmation(self):
        from events.models import Location
        out = service.call(self.principal, 'add_location', {'event_id': self.event.pk, 'name': 'Taco Row'})
        self.assertFalse(out['is_error'], out['text'])
        self.assertTrue(Location.objects.filter(event=self.event, name='Taco Row').exists())
        out = service.call(self.principal, 'send_notification',
                           {'event_id': self.event.pk, 'title': 'Gates open', 'body': 'Come on in', 'when': 'now'})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertIn('/console/mcp/confirm/', out['structured']['confirm_url'])
        self.assertFalse(self.event.notification_set.filter(sent=True).exists())

    def test_usage_and_billing_cards(self):
        usage = service.call(self.principal, 'show_event_usage', {'event_id': self.event.pk})
        self.assertFalse(usage['is_error'], usage['text'])
        self.assertIn('component--event_metrics', usage['structured']['html'])
        self.assertIn('component--usage_answer', usage['structured']['html'])
        billing = service.call(self.principal, 'show_event_billing', {'event_id': self.event.pk})
        self.assertFalse(billing['is_error'], billing['text'])
        self.assertIn('component--event_billing', billing['structured']['html'])
        from mcp_server import gateway
        self.assertNotIn('show_billing_queue', gateway.reachable(self.staff))  # platform admins only
        self.staff.is_superuser = True
        self.staff.save()
        self.assertIn('show_billing_queue', gateway.reachable(self.staff))  # (through run_read)
        queue = mcp_testing.call(grants.principal(self.connect()['access_token']), 'show_billing_queue')
        self.assertFalse(queue['is_error'], queue['text'])
        self.assertIn('component--', queue['structured']['html'])

    def test_pitch_drafts_follow_can_spam_and_never_reach_do_not_contact(self):
        from prospects.models import PitchDraft, Prospect, ProspectContact
        prospect = Prospect.objects.create(name='Riverside Fest', organizer='River Org', urls=['https://river.example/'])
        blocked = ProspectContact.objects.create(prospect=prospect, name='Dee', email='dee@river.example',
                                                 source_url='https://river.example/contact', do_not_contact=True)
        out = service.call(self.principal, 'draft_prospect_pitch', {'pk': prospect.pk})
        self.assertIn('test event first', out['text'])  # no event yet
        prospect.event = self.event
        prospect.save()
        out = service.call(self.principal, 'draft_prospect_pitch', {'pk': prospect.pk})
        self.assertIn('do not contact', out['text'])
        out = service.call(self.principal, 'draft_prospect_pitch', {'pk': prospect.pk, 'contact': blocked.pk})
        self.assertIn('do not contact', out['text'])
        self.assertFalse(PitchDraft.objects.exists())
        ok = ProspectContact.objects.create(prospect=prospect, name='Sam Lee', email='sam@river.example',
                                            source_url='https://river.example/team')
        out = service.call(self.principal, 'draft_prospect_pitch', {'pk': prospect.pk, 'sender_name': 'Andrew'})
        self.assertFalse(out['is_error'], out['text'])
        pitch = PitchDraft.objects.get()
        self.assertEqual((pitch.contact, pitch.to), (ok, 'sam@river.example'))
        for needed in ('Hi Sam,', f'/join/{self.event.event_code}/qr.svg', 'Andrew', 'promotional message',
                       'unsubscribe', 'https://river.example/team'):
            self.assertIn(needed, pitch.body)
        self.assertIn('not sent', prospect.activity.first().text)


class McpToolsRoundThreeTests(McpTestCase):
    """Owner, Nov 26, 2026: prospects listed with their pk; deleting asks for a confirmation."""

    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])

    def test_list_prospects_gives_pks_and_hides_do_not_contact_details(self):
        from prospects.models import Prospect, ProspectContact
        p = Prospect.objects.create(name='Riverside Fest', status='new', event=self.event)
        ProspectContact.objects.create(prospect=p, name='Dee', email='dee@river.example',
                                       source_url='https://river.example/', do_not_contact=True)
        ProspectContact.objects.create(prospect=p, name='Sam', email='sam@river.example',
                                       source_url='https://river.example/')
        self.assertIn('list_prospects', {t['name'] for t in service.tools(self.staff)})
        out = service.call(self.principal, 'list_prospects', {'q': 'river'})
        row = out['structured']['prospects'][0]
        self.assertEqual((row['pk'], row['can_pitch']), (p.pk, True))
        dee = next(c for c in row['contacts'] if c['name'] == 'Dee')
        self.assertTrue(dee['do_not_contact'])
        self.assertNotIn('email', dee)
        self.assertNotIn('dee@river.example', out['text'])

    def test_deleting_a_schedule_item_runs_directly_and_undo_brings_it_back(self):
        # Owner, Nov 30, 2026: Undo restores it, so MCP doesn't ask.
        from console.models import UndoEntry
        from events.models import ScheduledItem
        item = ScheduledItem.objects.create(event=self.event, name='Test item', start_time=self.event.start_time)
        out = service.call(self.principal, 'delete_schedule_item', {'event_id': self.event.pk, 'item_id': item.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertNotEqual((out['structured'] or {}).get('status'), 'waiting_for_confirmation')
        self.assertFalse(ScheduledItem.objects.filter(pk=item.pk).exists())
        step = AgentStep.objects.get(tool='delete_schedule_item')
        self.assertTrue(UndoEntry.objects.filter(pk=step.undo_id).exists())


class McpBusinessToolsTests(McpTestCase):
    """Owner, Nov 26, 2026: running the business from chat."""

    def setUp(self):
        super().setUp()
        self.staff.is_superuser = True
        self.staff.save()
        self.principal = grants.principal(self.connect()['access_token'])

    def call(self, name, args=None):
        out = mcp_testing.call(self.principal, name, args or {})
        self.assertFalse(out['is_error'], out['text'])
        return out

    def test_tool_list(self):
        names = {t['name'] for t in service.tools(self.staff)}
        self.assertTrue({'whats_new', 'list_organizers', 'list_ai_reviews', 'list_do_not_contact', 'task_status',
                         'approve_upgrade_request', 'decline_upgrade_request', 'record_payment', 'send_invoice',
                         'apply_ai_changes', 'discard_ai_changes', 'unpublish_event', 'design_website',
                         'mark_email_do_not_contact', 'log_pitch'} <= names, names)
        # The rest are reached through the gateway (unified capabilities, phase 3)
        from mcp_server import gateway
        reachable = gateway.reachable(self.staff)
        self.assertTrue({'list_support_messages', 'save_event_overrides', 'assign_event_owner', 'archive_event',
                         'start_website_from_scratch', 'run_prospect_discovery', 'toggle_prospect_contact_dnc'}
                        <= set(reachable))

    def test_feed_organizers_and_support_messages(self):
        from agent.models import SupportMessage
        from django.contrib.auth.models import User
        from events.models import Event
        from platform_admin.models import UpgradeRequest
        org = User.objects.create_user('org1', 'org1@example.com', 'pw-long-enough-9')
        theirs = Event.objects.create(name='Org Fest', event_code='ORGFEST', user=org, start_time=timezone.now())
        Event.objects.create(name='Nobody', event_code='NOBODY', start_time=timezone.now())
        UpgradeRequest.objects.create(event=theirs, requested_by=org, kind='standard', price_usd=299)
        SupportMessage.objects.create(user=org, email=org.email, message='Help with my map')
        feed = self.call('whats_new')['structured']
        self.assertIn('org1@example.com', [u['email'] for u in feed['new_organizers']])
        self.assertEqual(feed['upgrade_requests'][0]['event'], 'Org Fest')
        orgs = self.call('list_organizers', {'q': 'org1'})['structured']
        self.assertEqual(orgs['organizers'][0]['events'][0]['code'], 'ORGFEST')
        self.assertIn('NOBODY', [e['code'] for e in orgs['unassigned_events']])
        self.assertEqual(self.call('list_support_messages')['structured']['messages'][0]['message'],
                         'Help with my map')

    def test_ai_reviews_and_confirmed_actions(self):
        from scrape.models import Change, ChangeSet
        cs = ChangeSet.objects.create(event=self.event, summary='1 new place')
        Change.objects.create(changeset=cs, entity='location', op='create', label='Taco Row', data={'name': 'Taco Row'})
        reviews = self.call('list_ai_reviews')['structured']['reviews']
        self.assertEqual((reviews[0]['changeset_id'], reviews[0]['changes'][0]['label']), (cs.pk, 'Taco Row'))
        for name, args in (('send_invoice', {'event_id': self.event.pk, 'plan': 'standard', 'to': 'a@b.example'}),
                           ('archive_event', {'event_id': self.event.pk})):
            out = self.call(name, args)
            self.assertEqual(out['structured']['status'], 'waiting_for_confirmation', name)

    def test_opt_outs_and_pitch_log(self):
        from prospects.models import PitchDraft, Prospect, ProspectContact
        p = Prospect.objects.create(name='Riverside Fest', event=self.event)
        c = ProspectContact.objects.create(prospect=p, name='Sam', email='Sam@river.example',
                                           source_url='https://river.example/')
        self.assertFalse(self.call('list_do_not_contact', {'email': 'sam@river.example'})['structured']['do_not_contact'])
        self.call('mark_email_do_not_contact', {'email': 'sam@river.example'})
        c.refresh_from_db()
        self.assertTrue(c.do_not_contact)
        self.assertTrue(self.call('list_do_not_contact', {'email': 'SAM@river.example'})['structured']['do_not_contact'])
        self.assertEqual(self.call('list_do_not_contact')['structured']['emails'], ['sam@river.example'])
        self.call('toggle_prospect_contact_dnc', {'pk': p.pk, 'contact': c.pk, 'value': 'on'})
        c.refresh_from_db()
        self.assertTrue(c.do_not_contact)  # "on" sets, never flips
        draft = PitchDraft.objects.create(prospect=p, to='x@river.example', subject='s', body='b')
        self.call('log_pitch', {'pitch_id': draft.pk, 'status': 'sent', 'date': '2026-11-20'})
        draft.refresh_from_db()
        p.refresh_from_db()
        self.assertEqual((draft.status, draft.status_at.date().isoformat(), p.status),
                         ('sent', '2026-11-20', 'contacted'))

    def test_task_status(self):
        from scrape.models import IngestJob
        job = IngestJob.objects.create(event=self.event, created_by=self.staff, kind=IngestJob.KIND_DETAILS)
        self.assertIn('task', self.call('task_status', {'task_id': str(job.pk)})['structured'])
        self.assertTrue(service.call(self.principal, 'task_status', {'task_id': 'nope'})['is_error'])


class Wire:
    """Drives the /mcp ASGI app directly (httpx's ASGI transport waits for the whole body), so a streamed (SSE)
    answer can be read while its call is still open, as Claude reads it."""

    def __init__(self, app, token):
        self.app, self.token, self.tasks = app, token, []

    async def post(self, message, session=None, version='2025-11-25'):
        import asyncio
        headers = {'accept': 'application/json, text/event-stream', 'content-type': 'application/json',
                   'mcp-protocol-version': version, 'authorization': f'Bearer {self.token}', 'host': 'testserver'}
        if session:
            headers['mcp-session-id'] = session
        if version >= '2026' and message.get('method'):  # the single-exchange form's routing headers
            headers['mcp-method'] = message['method']
            if (message.get('params') or {}).get('name'):
                headers['mcp-name'] = message['params']['name']
        body, queue, given = json.dumps(message).encode(), asyncio.Queue(), []

        async def receive():
            if not given:
                given.append(1)
                return {'type': 'http.request', 'body': body, 'more_body': False}
            await asyncio.Event().wait()  # the client stays connected

        async def send(event):
            await queue.put(event)
        scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1', 'method': 'POST',
                 'scheme': 'http', 'path': '/mcp', 'raw_path': b'/mcp', 'query_string': b'', 'root_path': '',
                 'headers': [(k.encode(), v.encode()) for k, v in headers.items()],
                 'client': ('127.0.0.1', 5000), 'server': ('testserver', 80)}
        self.tasks.append(asyncio.ensure_future(self.app(scope, receive, send)))
        start = await asyncio.wait_for(queue.get(), 20)
        return Answer(start, queue)

    def close(self):
        for task in self.tasks:
            task.cancel()
        if getattr(self.app, '_task', None):
            self.app._task.cancel()


class Answer:
    def __init__(self, start, queue):
        self.status = start['status']
        self.headers = {k.decode().lower(): v.decode() for k, v in start.get('headers', [])}
        self.queue, self.buffer = queue, b''

    async def message(self):
        """The next JSON-RPC message: the JSON body, or the next SSE event with data."""
        import asyncio
        sse = self.headers.get('content-type', '').startswith('text/event-stream')
        while True:
            if sse and b'\n\n' in self.buffer.replace(b'\r\n', b'\n'):
                text = self.buffer.replace(b'\r\n', b'\n').decode()
                event, rest = text.split('\n\n', 1)
                self.buffer = rest.encode()
                data = [line[5:].strip() for line in event.split('\n') if line.startswith('data:')]
                if data and data[0]:
                    return json.loads(''.join(data))
                continue
            chunk = await asyncio.wait_for(self.queue.get(), 20)
            self.buffer += chunk.get('body', b'')
            if not sse and not chunk.get('more_body'):
                return json.loads(self.buffer) if self.buffer else None


class ApprovalInChatTests(McpTestCase):
    """Owner, Nov 30, 2026: an always-ask action can be approved in the chat (MCP elicitation) by the person; the
    link stays the fallback and nothing the model sends can approve."""

    def setUp(self):
        super().setUp()
        from agent import registry
        from events.models import ScheduledItem
        # delete_schedule_item stands in for any always-ask action (one row to check, an Undo entry to find); in
        # real life it runs directly (Undo brings it back: the always-ask-pin rule in docs/arch.toml).
        from agent import capabilities
        patcher = mock.patch.object(registry.registry()['writes']['delete_schedule_item'], 'ask', 'always')
        patcher.start()
        capabilities.capabilities.cache_clear()  # never cache the stand-in (the capability inventory test reads it)
        self.addCleanup(capabilities.capabilities.cache_clear)
        self.addCleanup(patcher.stop)
        self.token = self.connect()['access_token']
        self.principal = grants.principal(self.token)
        self.item = ScheduledItem.objects.create(event=self.event, name='Test item', start_time=self.event.start_time)
        self.args = {'event_id': self.event.pk, 'item_id': self.item.pk}

    def call_message(self, id_=3, version=None, capabilities=None, **params):
        params = {'name': 'delete_schedule_item', 'arguments': self.args, **params}
        if version:
            params['_meta'] = {'io.modelcontextprotocol/protocolVersion': version,
                               'io.modelcontextprotocol/clientCapabilities': capabilities or {},
                               'io.modelcontextprotocol/clientInfo': {'name': 'test', 'version': '1'}}
        return {'jsonrpc': '2.0', 'id': id_, 'method': 'tools/call', 'params': params}

    def handshake(self, answer, elicit_error=None):
        """A 2025-11-25 client that declared elicitation: initialize, call, then answer the prompt with `answer`
        (an ElicitResult dict). Returns (the elicitation request, the tool result)."""
        from mcp_server.server import McpApp

        async def go():
            wire = Wire(McpApp(), self.token)
            try:
                init = await wire.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
                    'protocolVersion': '2025-11-25', 'capabilities': {'elicitation': {'form': {}}},
                    'clientInfo': {'name': 'test', 'version': '1'}}})
                self.assertEqual(init.status, 200)
                session = init.headers['mcp-session-id']
                await init.message()
                done = await wire.post({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, session)
                self.assertEqual(done.status, 202)
                call = await wire.post(self.call_message(), session)
                first = await call.message()
                if first.get('method') != 'elicitation/create':
                    return None, first
                reply = await wire.post({'jsonrpc': '2.0', 'id': first['id'], 'result': answer}, session)
                self.assertEqual(reply.status, 202)
                return first, await call.message()
            finally:
                wire.close()
        if elicit_error:
            with mock.patch('mcp.server.session.ServerSession.elicit_form', side_effect=elicit_error):
                return async_to_sync(go)()
        return async_to_sync(go)()

    def step(self):
        return AgentStep.objects.get(tool='delete_schedule_item')

    def test_accepting_in_the_chat_runs_it_once_as_the_confirm_page_would(self):
        from console.models import UndoEntry
        from events.models import ScheduledItem
        asked, result = self.handshake({'action': 'accept', 'content': {'confirm': True}})
        self.assertEqual(asked['params']['requestedSchema']['properties']['confirm']['type'], 'boolean')
        self.assertIn('Test item', asked['params']['message'])
        self.assertNotIn('http', asked['params']['message'])  # no clickable links in a form prompt (spec)
        self.assertFalse(result['result']['isError'], result)
        self.assertEqual(result['result']['structuredContent']['status'], 'done')
        self.assertFalse(ScheduledItem.objects.filter(pk=self.item.pk).exists())
        step = self.step()
        self.assertEqual((step.confirm_state, step.ok), (AgentStep.CONFIRM_EXECUTED, True))
        self.assertTrue(UndoEntry.objects.filter(pk=step.undo_id).exists())  # History / Undo, as from the page
        self.assertEqual(step.run.status, AgentRun.DONE)
        self.assertEqual(step.run.session_key, self.principal.grant.session_key)  # as the person's connection
        # Used: the link now says it's done, and a second approval can't run it again
        again = service.answer_from_chat(self.principal, step.pk, 'accept', {'confirm': True})
        self.assertEqual(again['structured']['status'], 'done')
        self.assertEqual(AgentStep.objects.filter(tool='delete_schedule_item').count(), 1)

    def test_declining_in_the_chat_cancels_it(self):
        from events.models import ScheduledItem
        _, result = self.handshake({'action': 'decline'})
        self.assertIn('declined in chat', result['result']['content'][0]['text'])
        self.assertTrue(ScheduledItem.objects.filter(pk=self.item.pk).exists())
        self.assertEqual(self.step().confirm_state, AgentStep.CONFIRM_CANCELLED)

    def test_dismissing_the_prompt_keeps_the_link(self):
        from events.models import ScheduledItem
        _, result = self.handshake({'action': 'cancel'})
        self.assertIn('/console/mcp/confirm/', result['result']['structuredContent']['confirm_url'])
        self.assertTrue(ScheduledItem.objects.filter(pk=self.item.pk).exists())
        self.assertEqual(self.step().confirm_state, AgentStep.CONFIRM_PENDING)

    def test_a_failed_prompt_falls_back_to_the_link(self):
        from mcp.shared.exceptions import MCPError
        asked, result = self.handshake(None, elicit_error=MCPError(code=-32603, message='client broke'))
        self.assertIsNone(asked)
        self.assertEqual(result['result']['structuredContent']['status'], 'waiting_for_confirmation')
        self.assertEqual(self.step().confirm_state, AgentStep.CONFIRM_PENDING)
        asked, result = self.handshake(None, elicit_error=TimeoutError())
        self.assertEqual(result['result']['structuredContent']['status'], 'waiting_for_confirmation')

    def test_clients_without_elicitation_get_the_link_as_before(self):
        from mcp_server.server import McpApp

        async def go():
            wire = Wire(McpApp(), self.token)
            try:
                init = await wire.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
                    'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}})
                self.assertNotIn('mcp-session-id', init.headers)  # stateless JSON, as before
                call = await wire.post(self.call_message())
                self.assertEqual(call.headers['content-type'], 'application/json')
                return await call.message()
            finally:
                wire.close()
        with self.assertLogs('attnd.log', 'INFO') as logs:
            result = async_to_sync(go)()
        self.assertIn('/console/mcp/confirm/', result['result']['structuredContent']['confirm_url'])
        self.assertEqual(self.step().confirm_state, AgentStep.CONFIRM_PENDING)
        self.assertTrue(any('server.mcp.confirm' in line and 'no_capability' in line for line in logs.output),
                        logs.output)

    def modern(self, *messages):
        from mcp_server.server import McpApp

        async def go():
            wire = Wire(McpApp(), self.token)
            try:
                out = []
                for message in messages:
                    if callable(message):
                        message = message(out)
                    answer = await wire.post(message, version='2026-07-28')
                    out.append(await answer.message())
                return out
            finally:
                wire.close()
        return async_to_sync(go)()

    def test_2026_clients_answer_with_input_required_and_a_retry(self):
        from events.models import ScheduledItem
        caps = {'elicitation': {'form': {}}}

        def retry(answer):
            def build(out):
                state = out[0]['result']['requestState']
                return self.call_message(id_=4, version='2026-07-28', capabilities=caps, requestState=state,
                                         inputResponses={service.APPROVAL_KEY: answer})
            return build
        first, done, replay = self.modern(
            self.call_message(version='2026-07-28', capabilities=caps),
            retry({'action': 'accept', 'content': {'confirm': True}}),
            retry({'action': 'accept', 'content': {'confirm': True}}))
        asked = first['result']
        self.assertEqual(asked['resultType'], 'input_required', asked)
        self.assertEqual(asked['inputRequests'][service.APPROVAL_KEY]['method'], 'elicitation/create')
        self.assertEqual(done['result']['structuredContent']['status'], 'done', done)
        self.assertFalse(ScheduledItem.objects.filter(pk=self.item.pk).exists())
        self.assertEqual(replay['result']['structuredContent']['status'], 'done')  # reported, not run again
        self.assertEqual(self.step().confirm_state, AgentStep.CONFIRM_EXECUTED)

    def test_2026_state_is_bound_to_the_connection_tool_and_arguments(self):
        from events.models import ScheduledItem
        caps = {'elicitation': {}}
        out = self.modern(self.call_message(version='2026-07-28', capabilities=caps))
        state = out[0]['result']['requestState']
        accept = {service.APPROVAL_KEY: {'action': 'accept', 'content': {'confirm': True}}}
        other = dict(self.args, item_id=self.item.pk + 999)
        forged = [
            self.call_message(id_=5, version='2026-07-28', capabilities=caps, requestState='forged',
                              inputResponses=accept),
            self.call_message(id_=6, version='2026-07-28', capabilities=caps, requestState=state,
                              inputResponses=accept, arguments=other),
        ]
        for result in self.modern(*forged):
            self.assertTrue(result['result']['isError'], result)
        # Another connection of the same person can't use it either
        token = self.connect()['access_token']
        self.token = token
        (result,) = self.modern(self.call_message(id_=7, version='2026-07-28', capabilities=caps, requestState=state,
                                                  inputResponses=accept))
        self.assertTrue(result['result']['isError'], result)
        self.assertTrue(ScheduledItem.objects.filter(pk=self.item.pk).exists())
        self.assertEqual(self.step().confirm_state, AgentStep.CONFIRM_PENDING)

    def test_2026_clients_without_elicitation_get_the_link(self):
        (result,) = self.modern(self.call_message(version='2026-07-28', capabilities={}))
        self.assertEqual(result['result']['structuredContent']['status'], 'waiting_for_confirmation')

    def test_actions_that_need_a_recent_sign_in_keep_the_link(self):
        from agent import registry
        out = service.call(self.principal, 'delete_schedule_item', self.args)
        with mock.patch.object(registry.registry()['writes']['delete_schedule_item'], 'reauth', True):
            self.assertIsNone(service.approval_prompt(self.principal, out['step']))

    def test_no_tool_can_approve_a_waiting_confirmation(self):
        """Only the person's answer to the client's prompt (or the page) approves: no MCP tool, no argument."""
        out = service.call(self.principal, 'delete_schedule_item', self.args)
        step = AgentStep.objects.get(pk=out['step'])
        self.assertNotIn('step', out['structured'])
        defs = service.tools(self.staff)
        names = {d['name'] for d in defs}
        self.assertFalse({n for n in names if 'confirmation' in n or n in ('confirm', 'approve', 'approve_action')})
        sneaky = {'confirmed', 'confirm', 'confirm_hash', 'hash', 'step', 'step_id', 'confirmation_id',
                  'request_state', 'requestState', 'approve', 'approved'}
        for d in defs:
            props = set((d.get('inputSchema') or {}).get('properties') or {})
            self.assertFalse(props & sneaky, (d['name'], props & sneaky))
        # Every tool, called with everything a model might try, leaves it waiting
        attempt = {'step_id': step.pk, 'id': step.pk, 'pk': step.pk, 'confirmed': True, 'confirm': True,
                   'hash': step.confirm_hash, 'confirm_hash': step.confirm_hash, 'decision': 'confirm',
                   'url': out['structured']['confirm_url'], 'path': out['structured']['confirm_url'],
                   'event_id': self.event.pk, 'item_id': self.item.pk}
        with mock.patch('agent.loop.confirm', side_effect=AssertionError('a tool confirmed')) as confirm, \
                mock.patch('agent.internal.execute', return_value={
                    'ok': True, 'changed': False, 'url': '', 'result': 'stub', 'changes': [], 'messages': []}):
            for name in sorted(names):
                try:
                    service.call(self.principal, name, dict(attempt))
                except AssertionError:
                    raise
                except Exception:  # Not logged: a tool refusing junk arguments is fine here
                    pass
        confirm.assert_not_called()
        step.refresh_from_db()
        self.assertEqual(step.confirm_state, AgentStep.CONFIRM_PENDING)
        # read_page / the confirm URL isn't reachable through the runner either (mcp:confirm is EXCLUDED)
        from agent.registry import EXCLUDED
        self.assertIn('mcp:confirm', EXCLUDED)
