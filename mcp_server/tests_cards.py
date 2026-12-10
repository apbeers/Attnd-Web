"""Cards that work (Dec 10, 2026): every button and form a component draws maps to a registered action through the one
mapping the chat's working cards and the MCP App cards share (agent/card_actions.py); the MCP card_action tool runs
them as the person, and always-ask actions still only wait for the person (docs/web/mcp.md → Cards that work)."""

import json
from datetime import timedelta
from html.parser import HTMLParser
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail, signing
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agent import card_actions as A
from agent import registry
from agent.models import AgentRun, AgentStep, McpCall
from console import components as C
from console import parity
from console.testing import TwoFactorClient
from events.models import Event, Location, Notification, ScheduledItem
from mcp_server import cards, grants, service
from mcp_server.tests import McpTestCase


class Controls(HTMLParser):
    """The component forms (action, hidden values, gated action) and always-ask buttons in a card's HTML."""

    def __init__(self):
        super().__init__()
        self.forms, self.buttons, self._form = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'form' and 'data-component-form' in a:
            self._form = {'action': a.get('action') or '', 'confirm': a.get('data-confirm-action') or '', 'hidden': {}}
            self.forms.append(self._form)
        elif tag == 'form':
            self._form = None
        elif tag == 'input' and self._form is not None and a.get('type') == 'hidden' and a.get('name'):
            self._form['hidden'][a['name']] = a.get('value') or ''
        elif tag == 'button' and 'data-component-act' in a:
            self.buttons.append((a['data-component-act'], json.loads(a.get('data-component-fields') or '{}')))

    def handle_endtag(self, tag):
        if tag == 'form':
            self._form = None


class EveryCardControlMaps(TestCase):
    """Walks every registered component the owner (a superuser, so Platform ones too) may see, with sample ids, and
    checks that each form and always-ask button it draws maps to a registered write with valid arguments."""

    def setUp(self):
        from platform_admin import billing
        self.owner = User.objects.create_superuser('owner', 'owner@example.com', 'pw-long-enough-1')
        now = timezone.now()
        self.event = Event.objects.create(name='Fest', event_code='FEST', user=self.owner, timezone='UTC',
                                          status=Event.STATUS_PUBLISHED, paid=True, start_time=now + timedelta(days=1),
                                          end_time=now + timedelta(days=1, hours=6))
        stage = Location.objects.create(event=self.event, name='Stage', latitude=32.7, longitude=-97.3)
        ScheduledItem.objects.create(event=self.event, name='Set', location=stage, start_time=now + timedelta(days=1))
        Notification.objects.create(event=self.event, title='Hi', body='Welcome', send_time=now + timedelta(hours=2))
        Notification.objects.create(event=self.event, title='Sent', body='Earlier', send_time=now - timedelta(hours=2),
                                    sent=True)
        billing.issue(self.event, 'standard', self.owner)
        from prospects.models import Prospect
        Prospect.objects.create(name='Art Walk', urls=['https://art.example/'])

    def test_every_form_and_button_maps_to_a_registered_action(self):
        writes = registry.registry()['writes']
        samples = parity.sample_ids(self.event)
        checked = {'form': 0, 'button': 0}
        problems = []
        for name, comp in sorted(C.for_user(self.owner).items()):
            found = []
            for items in parity._samples(comp, samples):
                try:
                    found += C.instances(self.owner, name, items, limit=2)
                except Exception:  # Not logged: needs other ids or data (the parity walk does the same)
                    continue
            for ids, data in found:
                html = C.render(name, data, None, surface='chat', uid='t-')
                controls = Controls()
                controls.feed(html)
                for form in controls.forms:
                    where = f'{name} {ids}: form {form["action"]}'
                    try:
                        if form['confirm']:
                            sub = A.offered(self.owner, name, ids, action=form['confirm'])
                        else:
                            sub = A.offered(self.owner, name, ids, url=form['action'], posted=form['hidden'])
                    except A.Refused as exc:
                        # The chat's own controls (the tour's Skip: registry EXCLUDED, a person's choice) run no
                        # action: refused here, so a card can't post them for the person.
                        if parity._url_name(form['action']) not in registry.EXCLUDED:
                            problems.append(f'{where}: {exc}')
                        continue
                    self.assertIn(sub.action.name, writes, where)
                    self.assertEqual(sub.gated, bool(form['confirm']) or sub.action.confirm, where)
                    if sub.gated:
                        self._valid_args(sub, form['hidden'], where)
                    checked['form'] += 1
                for action, params in controls.buttons:
                    where = f'{name} {ids}: button {action}'
                    try:
                        sub = A.offered(self.owner, name, ids, action=action, params=params)
                    except A.Refused as exc:
                        problems.append(f'{where}: {exc}')
                        continue
                    self.assertTrue(sub.gated and sub.action.confirm, where)
                    self._valid_args(sub, {}, where)
                    checked['button'] += 1
        self.assertEqual(problems, [])
        self.assertGreater(checked['form'], 30, checked)
        self.assertGreater(checked['button'], 8, checked)

    def _valid_args(self, sub, posted, where):
        from django.http import QueryDict
        q = QueryDict(mutable=True)
        q.update(posted)
        args = A.tool_args(sub, q)
        schema = registry.tool_schema(sub.action)['properties']
        self.assertLessEqual(set(args), set(schema), where)
        for name, _ in sub.action.kwargs:
            self.assertIsNotNone(args.get(name), f'{where}: {name}')

    def test_what_the_card_does_not_offer_is_refused(self):
        other = Event.objects.create(name='Other', event_code='OTHER', user=self.owner, start_time=timezone.now())
        spot = Location.objects.create(event=other, name='Elsewhere')
        ids = {'event_id': self.event.pk, 'location_id': self.event.location_set.first().pk}
        url = reverse('console:location_action', args=[other.pk, spot.pk])
        with self.assertRaises(A.Refused):
            A.offered(self.owner, 'location_row', ids, url=url, posted={'action': 'delete'})
        with self.assertRaises(A.Refused):  # not a button this card draws
            A.offered(self.owner, 'location_row', ids, action='delete_event')
        stranger = User.objects.create_user('stranger', 'x@example.com', 'pw-long-enough-3')
        with self.assertRaises(A.Refused) as caught:
            A.offered(stranger, 'location_row', ids, url=reverse('console:location_action', args=ids.values()),
                      posted={'action': 'delete'})
        self.assertEqual(caught.exception.status, 404)

    def test_a_confirm_action_is_gated_even_posted_as_a_plain_form(self):
        url = reverse('console:event_send_receipt', args=[self.event.pk])
        sub = A.offered(self.owner, 'event_billing', {'event_id': self.event.pk}, url=url, posted={})
        self.assertEqual(sub.action.name, 'send_receipt')
        self.assertTrue(sub.gated)

    def test_the_chat_sends_a_receipt_through_the_confirm_card(self):
        """The billing card's Send a receipt form (its submit always asks) waits for Confirm in the chat too."""
        client = TwoFactorClient()
        client.force_login(self.owner)
        invoice = self.event.invoices.first()
        resp = client.post(reverse('agent:component_act'), {
            'run': '', 'component': 'event_billing', 'action': 'send_receipt',
            'ids': json.dumps({'event_id': self.event.pk}), 'email': 'books@example.com', 'invoice': invoice.number},
            secure=True)
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        step = AgentStep.objects.get(pk=resp.json()['step']['id'])
        self.assertEqual((step.tool, step.confirm_state), ('send_receipt', AgentStep.CONFIRM_PENDING))
        self.assertEqual(step.arguments['email'], 'books@example.com')
        self.assertEqual(step.arguments['invoice'], invoice.number)
        self.assertEqual(mail.outbox, [])


class CardActionToolTests(McpTestCase):
    """The MCP App's buttons and forms: card_action through the host bridge, as the person's grant."""

    def setUp(self):
        super().setUp()
        from platform_admin import billing
        self.principal = grants.principal(self.connect()['access_token'])
        self.stage = Location.objects.create(event=self.event, name='Main Stage', latitude=32.7, longitude=-97.3)
        self.invoice = billing.issue(self.event, 'standard', self.staff)

    def card(self, name, ids):
        out = service.call(self.principal, 'show_component', {'component': name, 'items': [ids]})
        self.assertFalse(out['is_error'], out['text'])
        html = out['structured']['html']
        ref = html.split('data-card="', 1)[1].split('"', 1)[0]
        return ref, html

    def test_cards_name_themselves_and_the_app_binds_their_controls(self):
        ref, html = self.card('location_row', {'event_id': self.event.pk, 'location_id': self.stage.pk})
        self.assertIn('class="attnd-card" data-component="location_row"', html)
        self.assertEqual(cards.card_from_ref(self.principal, ref),
                         ('location_row', {'event_id': self.event.pk, 'location_id': self.stage.pk}))
        app = service.overview_app_html()
        self.assertIn('window.attndCardActions = { bind, fieldsOf }', app)  # the chat's own script, inlined
        self.assertIn("'tools/call', { name: 'card_action'", app)
        self.assertIn('hostCapabilities.serverTools', app)
        self.assertIn('clientInfo', app)
        tool = next(t for t in service.tools(self.staff) if t['name'] == 'card_action')
        self.assertEqual(tool['_meta']['ui']['visibility'], ['app'])  # never offered to the model

    def test_a_plain_form_runs_as_the_person_and_redraws_the_card(self):
        ref, _ = self.card('location_row', {'event_id': self.event.pk, 'location_id': self.stage.pk})
        url = reverse('console:location_action', args=[self.event.pk, self.stage.pk])
        out = service.call(self.principal, 'card_action', {'card': ref, 'url': url, 'fields': {'action': 'toggle_hidden'}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['status'], 'done')
        self.stage.refresh_from_db()
        self.assertTrue(self.stage.hidden)
        self.assertIn('data-card="', out['structured']['html'])
        call = McpCall.objects.latest('pk')
        self.assertEqual((call.tool, call.kind, call.outcome), ('toggle_location_hidden', McpCall.WRITE, McpCall.OK))
        run = AgentRun.objects.get(pk=call.run_id)
        self.assertEqual((run.source, run.session_key), (AgentRun.SOURCE_MCP, self.principal.grant.session_key))

    def test_an_undoable_delete_runs_and_the_card_says_it_is_gone(self):
        ref, _ = self.card('location_row', {'event_id': self.event.pk, 'location_id': self.stage.pk})
        url = reverse('console:location_action', args=[self.event.pk, self.stage.pk])
        out = service.call(self.principal, 'card_action', {'card': ref, 'url': url, 'fields': {'action': 'delete'}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertFalse(Location.objects.filter(pk=self.stage.pk).exists())
        self.assertIn('No longer there', out['structured']['html'])

    def test_always_ask_forms_and_buttons_only_wait_for_the_person(self):
        ref, html = self.card('event_billing', {'event_id': self.event.pk})
        self.assertIn('data-confirm-action="send_receipt"', html)
        for args in ({'action': 'send_receipt', 'fields': {'email': 'books@example.com',
                                                           'invoice': self.invoice.number}},
                     # the same form posted as if it were a plain one: still gated
                     {'url': reverse('console:event_send_receipt', args=[self.event.pk]),
                      'fields': {'email': 'books@example.com', 'invoice': self.invoice.number}}):
            out = service.call(self.principal, 'card_action', {'card': ref, **args})
            self.assertFalse(out['is_error'], out['text'])
            self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
            self.assertIn('/console/mcp/confirm/', out['structured']['confirm_url'])
            self.assertNotIn('step', out)  # never an approval prompt the host would hand to the card
            AgentStep.objects.filter(confirm_state=AgentStep.CONFIRM_PENDING).update(
                confirm_state=AgentStep.CONFIRM_CANCELLED)
        self.assertEqual(mail.outbox, [])
        call = McpCall.objects.latest('pk')
        self.assertEqual((call.tool, call.outcome), ('send_receipt', McpCall.WAITING))
        # The confirm page is the person's: confirming there sends it.
        step = AgentStep.objects.get(pk=call.step_id)
        AgentStep.objects.filter(pk=step.pk).update(confirm_state=AgentStep.CONFIRM_PENDING)
        client = TwoFactorClient()
        client.force_login(self.staff)
        page = client.post(reverse('mcp:confirm', args=[step.pk]), {'decision': 'confirm', 'hash': step.confirm_hash},
                           secure=True)
        self.assertIn(page.status_code, (200, 302))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['books@example.com'])

    def test_a_gated_button_waits(self):
        self.event.status = Event.STATUS_DRAFT
        self.event.save()
        ref, html = self.card('event_header', {'event_id': self.event.pk})
        controls = Controls()
        controls.feed(html)
        gated = [(a, p) for a, p in controls.buttons if registry.registry()['writes'][a].confirm]
        self.assertTrue(gated, html[:500])
        action, params = gated[0]
        before = Event.objects.values().get(pk=self.event.pk)
        out = service.call(self.principal, 'card_action', {'card': ref, 'action': action, 'params': params})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation', out['text'])
        self.assertEqual(Event.objects.values().get(pk=self.event.pk)['status'], before['status'])

    def test_the_card_reference_is_this_connections_and_recent(self):
        ref, _ = self.card('location_row', {'event_id': self.event.pk, 'location_id': self.stage.pk})
        url = reverse('console:location_action', args=[self.event.pk, self.stage.pk])
        other = grants.principal(self.connect(user=self.staff)['access_token'])
        out = service.call(other, 'card_action', {'card': ref, 'url': url, 'fields': {'action': 'delete'}})
        self.assertEqual(out['structured']['status'], 'refused')
        forged = signing.dumps({'g': self.principal.grant.pk, 'c': 'location_row',
                                'i': {'event_id': self.event.pk, 'location_id': self.stage.pk}}, salt='other')
        out = service.call(self.principal, 'card_action', {'card': forged, 'url': url, 'fields': {'action': 'delete'}})
        self.assertEqual(out['structured']['status'], 'refused')
        with mock.patch('django.core.signing.time.time', return_value=timezone.now().timestamp() + 2 * 86400):
            out = service.call(self.principal, 'card_action', {'card': ref, 'url': url, 'fields': {'action': 'delete'}})
        self.assertIn('out of date', out['text'])
        self.assertTrue(Location.objects.filter(pk=self.stage.pk).exists())

    def test_a_form_another_card_offers_is_refused(self):
        other = Event.objects.create(name='Other', event_code='OTHER2', user=self.staff, start_time=timezone.now())
        spot = Location.objects.create(event=other, name='Elsewhere')
        ref, _ = self.card('location_row', {'event_id': self.event.pk, 'location_id': self.stage.pk})
        out = service.call(self.principal, 'card_action', {
            'card': ref, 'url': reverse('console:location_action', args=[other.pk, spot.pk]),
            'fields': {'action': 'delete'}})
        self.assertTrue(out['is_error'])
        self.assertTrue(Location.objects.filter(pk=spot.pk).exists())

    def test_pay_now_opens_stripe_checkout_through_the_host(self):
        with mock.patch('platform_admin.billing.stripe_enabled', return_value=True), \
                mock.patch('platform_admin.billing.reconcile'), \
                mock.patch('platform_admin.billing.checkout_url', return_value='https://checkout.stripe.com/c/x'):
            ref, html = self.card('event_billing', {'event_id': self.event.pk})
            url = reverse('console:event_pay', args=[self.event.pk])
            self.assertIn(url, html)
            out = service.call(self.principal, 'card_action', {'card': ref, 'url': url, 'fields': {'plan': 'standard'}})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['open'], 'https://checkout.stripe.com/c/x')
