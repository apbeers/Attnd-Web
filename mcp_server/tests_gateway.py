"""The gateway (mcp_server/gateway.py): find_actions, describe_action, run_read and run_action reach every capability
that isn't a tool of its own, with the same permissions and the same gate as a direct call."""

import base64
from io import StringIO

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from agent.models import AgentStep, McpCall
from events.models import Event, Location
from mcp_server import gateway, grants, service
from mcp_server import testing as mcp_testing
from mcp_server.tests import McpTestCase


class GatewayTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])

    def call(self, name, args=None):
        return service.call(self.principal, name, args or {})

    def test_find_lists_areas_and_matches_words(self):
        out = self.call('find_actions', {'query': ''})
        self.assertFalse(out['is_error'])
        self.assertIn('console', out['structured']['areas'])
        out = self.call('find_actions', {'query': 'archive event'})
        names = [r['name'] for r in out['structured']['results']]
        self.assertIn('archive_event', names)
        row = next(r for r in out['structured']['results'] if r['name'] == 'archive_event')
        self.assertEqual((row['run_with'], row.get('asks_first')), ('run_action', True))
        out = self.call('find_actions', {'query': 'qr code', 'area': 'console'})
        self.assertIn('page:event_qr_code', [r['name'] for r in out['structured']['results']])

    def test_find_only_lists_what_the_person_may_run(self):
        from agent import capabilities as K
        out = self.call('find_actions', {'query': 'report usage export'})
        self.assertTrue(all(K.allowed(K.get(r['name']), self.staff) for r in out['structured']['results']))
        hidden = next(c for c in K.capabilities().values()
                      if not K.allowed(c, self.staff) and c.exposure['mcp'] == 'catalog')
        self.assertTrue(self.call('describe_action', {'name': hidden.name})['is_error'])
        how = 'run_read' if hidden.kind == 'read' else 'run_action'
        self.assertTrue(self.call(how, {'name': hidden.name, 'args': {}})['is_error'])

    def superuser(self):
        self.staff.is_superuser = True
        self.staff.save()
        self.principal = grants.principal(self.connect()['access_token'])

    def test_describe_gives_the_schema_and_whether_attnd_asks(self):
        out = self.call('describe_action', {'name': 'archive_event'})
        data = out['structured']
        self.assertEqual((data['ask'], data['kind']), ('always', 'write'))
        self.assertIn('event_id', data['arguments']['properties'])
        self.assertEqual(McpCall.objects.get().tool, 'archive_event')
        self.assertEqual(McpCall.objects.get().gateway, 'describe_action')
        self.assertTrue(self.call('describe_action', {'name': 'nope'})['is_error'])

    def test_run_read_refuses_writes_and_run_action_refuses_reads(self):
        out = self.call('run_read', {'name': 'archive_event', 'args': {'event_id': self.event.pk}})
        self.assertTrue(out['is_error'])
        self.assertIn('run_action', out['text'])
        out = self.call('run_action', {'name': 'page:event_phones', 'args': {'event_id': self.event.pk}})
        self.assertTrue(out['is_error'])
        self.assertFalse(AgentStep.objects.filter(confirm_state=AgentStep.CONFIRM_PENDING).exists())

    def test_run_action_answers_with_the_schema_until_described(self):
        args = {'name': 'toggle_location_hidden', 'args': {'event_id': self.event.pk}}
        loc = Location.objects.create(event=self.event, name='Taco Row')
        args['args']['location_id'] = loc.pk
        out = self.call('run_action', args)
        self.assertTrue(out['is_error'])
        self.assertEqual(out['structured']['status'], 'describe_first')
        self.assertIn('location_id', out['structured']['arguments']['properties'])
        loc.refresh_from_db()
        self.assertFalse(loc.hidden)
        out = self.call('run_action', args)  # the refusal answered with the schema: now it runs
        self.assertFalse(out['is_error'], out['text'])
        loc.refresh_from_db()
        self.assertTrue(loc.hidden)
        row = McpCall.objects.filter(gateway='run_action').latest('pk')
        self.assertEqual((row.tool, row.kind, row.outcome), ('toggle_location_hidden', McpCall.WRITE, McpCall.OK))
        # core tools need no describe
        out = self.call('run_action', {'name': 'add_location', 'args': {'event_id': self.event.pk, 'name': 'Bar'}})
        self.assertFalse(out['is_error'], out['text'])

    def test_an_always_ask_capability_waits_exactly_as_a_direct_call(self):
        out = mcp_testing.call(self.principal, 'archive_event', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        step = AgentStep.objects.get(confirm_state=AgentStep.CONFIRM_PENDING)
        self.assertEqual(step.tool, 'archive_event')
        self.assertIn(reverse('mcp:confirm', args=[step.pk]), out['structured']['confirm_url'])
        self.event.refresh_from_db()
        self.assertNotEqual(self.event.status, Event.STATUS_ARCHIVED)
        call = McpCall.objects.get(gateway='run_action')
        self.assertEqual((call.tool, call.outcome, call.step_id), ('archive_event', McpCall.WAITING, step.pk))

    def test_an_approval_prompt_state_names_the_capability(self):
        from django.core import signing
        mcp_testing.call(self.principal, 'archive_event', {'event_id': self.event.pk})
        step = AgentStep.objects.get(confirm_state=AgentStep.CONFIRM_PENDING)
        state = signing.dumps({'g': self.principal.grant.pk, 'n': 'run_action', 's': step.pk},
                              salt=service.APPROVAL_SALT)
        args = {'name': 'archive_event', 'args': {'event_id': self.event.pk}}
        self.assertEqual(service.step_from_state(self.principal, 'run_action', args, state), step)
        other = {'name': 'archive_event', 'args': {'event_id': self.event.pk + 1}}
        self.assertIsNone(service.step_from_state(self.principal, 'run_action', other, state))

    def test_pages_and_cards_by_their_prefix(self):
        out = self.call('run_read', {'name': 'page:event_overview', 'args': {'event_id': self.event.pk}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('Prairie Fest', out['text'])
        out = self.call('run_read', {'name': 'show:event_tile', 'args': {'event_id': self.event.pk}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('component--event_tile', out['structured']['html'])
        self.assertEqual(McpCall.objects.filter(gateway='run_read').values_list('tool', flat=True).first(),
                         'page:event_overview')

    def test_exports_come_back_as_rows_and_qr_codes_as_images(self):
        Location.objects.create(event=self.event, name='Taco Row')
        out = self.call('run_read', {'name': 'page:event_export', 'args': {'event_id': self.event.pk,
                                                                          'kind': 'locations'}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('Taco Row', str(out['structured']['rows']))
        out = self.call('run_read', {'name': 'page:event_qr_code', 'args': {'event_id': self.event.pk}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['image']['mimeType'], 'image/png')
        self.assertTrue(base64.b64decode(out['image']['data']).startswith(b'\x89PNG'))
        out = self.call('run_read', {'name': 'page:event_poster', 'args': {'event_id': self.event.pk}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('/poster', out['structured']['url'])

    def test_function_reads_through_run_read(self):
        self.superuser()
        out = self.call('run_read', {'name': 'jobs', 'args': {}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(McpCall.objects.get(gateway='run_read').tool, 'jobs')

    def test_the_monthly_report(self):
        from agent import mcp_history
        self.call('describe_action', {'name': 'archive_event'})
        self.call('run_read', {'name': 'page:event_overview', 'args': {'event_id': self.event.pk}})
        self.call('run_read', {'name': 'page:event_overview', 'args': {'event_id': self.event.pk}})
        month = timezone.localdate().strftime('%Y-%m')
        report = mcp_history.gateway_usage(month)
        top = report['capabilities'][0]
        self.assertEqual((top['capability'], top['calls']), ('page:event_overview', 2))
        out = StringIO()
        call_command('gateway_report', '--month', month, stdout=out)
        self.assertIn('page:event_overview', out.getvalue())
        self.superuser()
        read = self.call('run_read', {'name': 'gateway_usage', 'args': {'month': month}})
        self.assertFalse(read['is_error'], read['text'])
        self.assertIn('page:event_overview', read['text'])

    def test_gateway_names_are_not_capabilities_it_reaches(self):
        self.assertFalse(set(gateway.NAMES) & set(gateway.reachable(self.staff)))
        self.assertNotIn('card_action', gateway.reachable(self.staff))


class DirectCatalogCallTests(McpTestCase):
    """Tool names stay stable: a capability that left the tool list (catalog) still runs when called by its own name,
    exactly as through run_read / run_action, and is recorded as a call of its own (no gateway)."""

    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])

    def call(self, name, args=None):
        return service.call(self.principal, name, args or {})

    def test_a_catalog_write_runs_by_its_name_without_describe(self):
        from agent import capabilities as K
        self.assertEqual(K.get('toggle_location_hidden').exposure['mcp'], 'catalog')
        self.assertNotIn('toggle_location_hidden', {t['name'] for t in service.tools(self.staff)})
        loc = Location.objects.create(event=self.event, name='Taco Row')
        out = self.call('toggle_location_hidden', {'event_id': self.event.pk, 'location_id': loc.pk})
        self.assertFalse(out['is_error'], out['text'])
        loc.refresh_from_db()
        self.assertTrue(loc.hidden)
        row = McpCall.objects.get()
        self.assertEqual((row.tool, row.gateway, row.kind, row.outcome),
                         ('toggle_location_hidden', '', McpCall.WRITE, McpCall.OK))

    def test_a_catalog_read_runs_by_its_name(self):
        from agent import capabilities as K
        self.assertEqual(K.get('page:event_overview').exposure['mcp'], 'catalog')
        out = self.call('page:event_overview', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertIn('Prairie Fest', out['text'])
        row = McpCall.objects.get()
        self.assertEqual((row.tool, row.gateway), ('page:event_overview', ''))

    def test_an_always_ask_catalog_action_waits_the_same_way(self):
        out = self.call('archive_event', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        step = AgentStep.objects.get(confirm_state=AgentStep.CONFIRM_PENDING)
        self.assertEqual((step.tool, out['step']), ('archive_event', step.pk))
        self.event.refresh_from_db()
        self.assertNotEqual(self.event.status, Event.STATUS_ARCHIVED)
        row = McpCall.objects.get()
        self.assertEqual((row.tool, row.gateway, row.outcome, row.step_id), ('archive_event', '', McpCall.WAITING,
                                                                             step.pk))
        # the in-chat approval round names the tool it was called by
        state = service.approval_state(self.principal, step.pk, 'archive_event')
        self.assertEqual(service.step_from_state(self.principal, 'archive_event', {'event_id': self.event.pk}, state),
                         step)

    def test_a_capability_the_person_may_not_use_is_refused(self):
        from agent import capabilities as K
        hidden = next(c for c in K.capabilities().values()
                      if not K.allowed(c, self.staff) and c.exposure['mcp'] == 'catalog')
        out = self.call(hidden.name, {})
        self.assertTrue(out['is_error'])
        self.assertIn('Unknown tool', out['text'])
        self.assertFalse(AgentStep.objects.exists())

    def test_an_off_capability_is_refused(self):
        from agent import capabilities as K
        off = [c for c in K.capabilities().values() if c.exposure['mcp'] == 'off' and K.allowed(c, self.staff)]
        self.assertTrue(off)
        for cap in off:
            out = self.call(cap.name, {})
            self.assertTrue(out['is_error'], cap.name)
            self.assertIn('Unknown tool', out['text'])
