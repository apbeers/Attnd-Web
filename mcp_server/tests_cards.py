"""Cards that work (Dec 10, 2026): every button and form a component draws maps to a registered action through the one
mapping the chat's working cards and the MCP App cards share (agent/card_actions.py); the MCP card_action tool runs
them as the person, and always-ask actions still only wait for the person (docs/web/mcp.md → Cards that work)."""

import json
import re
from datetime import timedelta
from pathlib import Path
from html.parser import HTMLParser
from unittest import mock

from django.conf import settings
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
        self.assertIn('window.attndCardActions = { bind, fieldsOf, stack }', app)  # the chat's own script, inlined
        self.assertIn("'tools/call', { name: 'card_action'", app)
        self.assertIn('hostCapabilities.serverTools', app)
        self.assertIn("request('ui/initialize', { appInfo: {", app)  # the spec's name (hosts validate it)
        self.assertNotIn('clientInfo', app)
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


class Links(HTMLParser):
    """Every link in a card: (data-card-open, its ids, href, target, text)."""

    def __init__(self):
        super().__init__()
        self.links, self._open = [], None

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            a = dict(attrs)
            self._open = [a.get('data-card-open') or '', json.loads(a.get('data-card-ids') or '{}'), a.get('href') or '',
                          a.get('target') or '', '']
            self.links.append(self._open)

    def handle_data(self, data):
        if self._open is not None:
            self._open[4] += data.strip()

    def handle_endtag(self, tag):
        if tag == 'a':
            self._open = None


class FormValues(HTMLParser):
    """The values a card's first component form would post (inputs, checked boxes, textareas, selected options)."""

    def __init__(self):
        super().__init__()
        self.values, self.action, self._in, self._textarea, self._select = {}, None, False, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'form' and 'data-component-form' in a and self.action is None:
            self.action, self._in = a.get('action') or '', True
        elif not self._in:
            return
        elif tag == 'input' and a.get('name') and a.get('type') not in ('file', 'submit', 'button'):
            if a.get('type') in ('checkbox', 'radio') and 'checked' not in a:
                return
            self.values[a['name']] = a.get('value') or ('on' if a.get('type') == 'checkbox' else '')
        elif tag == 'textarea' and a.get('name'):
            self._textarea = a['name']
            self.values[a['name']] = ''
        elif tag == 'select' and a.get('name'):
            self._select = a['name']
            self.values.setdefault(a['name'], '')
        elif tag == 'option' and self._select and 'selected' in a:
            self.values[self._select] = a.get('value') or ''

    def handle_data(self, data):
        if self._textarea:
            self.values[self._textarea] += data

    def handle_endtag(self, tag):
        if tag == 'form' and self._in:
            self._in = False
        elif tag == 'textarea':
            self._textarea = None
        elif tag == 'select':
            self._select = None


class InCardLinkTests(McpTestCase):
    """Links in cards (Dec 11, 2026): a link to a page a component draws opens that component's card in place (the
    app calls show_component, a read as the person); its forms save through card_action like any card's; pages that
    aren't a component's (the poster, the QR download) stay links (docs/web/mcp.md → Links in cards)."""

    def setUp(self):
        super().setUp()
        from events.models import UsageCount
        from scrape.models import Change, ChangeSet
        self.principal = grants.principal(self.connect()['access_token'])
        self.event.status, self.event.paid = Event.STATUS_PUBLISHED, True
        self.event.save()
        self.stage = Location.objects.create(event=self.event, name='Main Stage', latitude=32.7, longitude=-97.3)
        Location.objects.create(event=self.event, name='Somewhere')  # no pin: "1 without a pin"
        self.set = ScheduledItem.objects.create(event=self.event, name='Opening Set', location=self.stage,
                                                start_time=self.event.start_time)
        for metric, detail in (('location_heart', self.stage.pk), ('schedule_item_heart', self.set.pk)):
            UsageCount.objects.create(event=self.event, bucket=timezone.now(), metric=metric, detail=str(detail), count=3)
        self.review = ChangeSet.objects.create(event=self.event, summary='Lemonade Stand', status=ChangeSet.PENDING)
        Change.objects.create(changeset=self.review, entity='location', op='create', label='Lemonade Stand',
                              data={'name': 'Lemonade Stand'})

    def overview_links(self):
        out = service.call(self.principal, 'show_event_overview', {'event_id': self.event.pk})
        self.assertFalse(out['is_error'], out['text'])
        parser = Links()
        parser.feed(out['structured']['html'])
        return parser.links

    def test_the_overview_links_open_their_cards_in_place(self):
        links = self.overview_links()
        opens = {(name, json.dumps(ids, sort_keys=True)) for name, ids, *_ in links if name}
        e = self.event.pk

        def has(name, **ids):
            self.assertIn((name, json.dumps({'event_id': e, **ids}, sort_keys=True)), opens, sorted(opens))
        has('location_form', location_id=self.stage.pk)  # most liked: a place and a schedule item
        has('schedule_item_form', item_id=self.set.pk)
        has('event_metrics')  # Usage
        has('changeset_review')  # Review: every pending AI review
        has('changeset_review', changeset_id=self.review.pk)  # the pending change itself (its id + the card's event)
        has('event_theme_editor')  # the colours' Edit
        has('location_row')  # "1 without a pin": the locations
        by_text = {text: (name, href, target) for name, _, href, target, text in links}
        self.assertEqual(by_text['Lemonade Stand'][0], 'changeset_review')
        self.assertEqual(by_text['1 without a pin'][0], 'location_row')
        # Website-only: the poster (a printable page) and the QR download stay links to the website.
        poster = [link for link in links if '/poster/' in link[2]]
        qr = [link for link in links if 'qr.png' in link[2]]
        self.assertTrue(poster and qr, links)
        self.assertEqual({link[0] for link in poster + qr}, {''})
        self.assertTrue(all(link[3] == '_blank' for link in poster + qr))
        # every link is still a real address (a new tab, or a host without tool calls, opens the website)
        self.assertTrue(all(link[2].startswith('http') for link in links if link[0]))

    def test_following_a_link_shows_the_edit_card_and_its_save_edits_the_draft(self):
        from events import drafts
        name, ids = next((n, i) for n, i, *_ in self.overview_links() if n == 'location_form')
        out = service.call(self.principal, 'show_component', {'component': name, 'items': [ids]})
        self.assertFalse(out['is_error'], out['text'])
        html = out['structured']['html']
        self.assertIn('data-component="location_form"', html)
        ref = html.split('data-card="', 1)[1].split('"', 1)[0]
        self.assertEqual(cards.card_from_ref(self.principal, ref), ('location_form', ids))
        form = FormValues()
        form.feed(html)
        self.assertEqual(form.values.get('name'), 'Main Stage')
        drafts.publish(self.event, self.staff)  # what attendees have now
        self.assertEqual(drafts.changes(self.event), [])
        fields = {**form.values, 'name': 'Main Stage North'}
        saved = service.call(self.principal, 'card_action', {'card': ref, 'url': form.action, 'fields': fields})
        self.assertFalse(saved['is_error'], saved['text'])
        self.assertEqual(saved['structured']['status'], 'done')
        self.stage.refresh_from_db()
        self.assertEqual(self.stage.name, 'Main Stage North')
        self.assertEqual(McpCall.objects.latest('pk').tool, 'edit_location')
        # A draft: attendees still have the last Publish until the person publishes, and Publish still asks.
        self.assertIn('Main Stage North', json.dumps(drafts.changes(self.event), default=str))
        ref, html = self._card('unpublished_changes', {'event_id': self.event.pk})
        controls = Controls()
        controls.feed(html)
        self.assertIn('publish_changes', [a for a, _ in controls.buttons])
        out = service.call(self.principal, 'card_action', {'card': ref, 'action': 'publish_changes', 'params': {}})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation', out['text'])
        self.assertTrue(drafts.changes(self.event))

    def _card(self, name, ids):
        out = service.call(self.principal, 'show_component', {'component': name, 'items': [ids]})
        self.assertFalse(out['is_error'], out['text'])
        html = out['structured']['html']
        return html.split('data-card="', 1)[1].split('"', 1)[0], html

    def test_review_shows_the_change_with_apply_and_discard(self):
        name, ids = next((n, i) for n, i, *_, text in self.overview_links() if text == 'Lemonade Stand')
        ref, html = self._card(name, ids)
        self.assertIn('Lemonade Stand', html)
        controls = Controls()
        controls.feed(html)
        self.assertIn('discard_ai_changes', [a for a, _ in controls.buttons])
        apply = A.offered(self.staff, name, ids, url=controls.forms[0]['action'], posted=controls.forms[0]['hidden'])
        self.assertEqual((apply.action.name, apply.gated), ('apply_ai_changes', False))  # asks on the page, as before
        out = service.call(self.principal, 'card_action', {'card': ref, 'action': 'discard_ai_changes', 'params': {}})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation', out['text'])  # always asks
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, 'pending')

    def test_a_link_opens_only_what_the_person_may_see(self):
        stranger = grants.principal(self.connect(user=User.objects.create_user(
            'stranger', 'stranger@example.com', 'pw-long-enough-9', is_staff=True))['access_token'])
        ids = {'event_id': self.event.pk, 'location_id': self.stage.pk}
        out = service.call(stranger, 'show_component', {'component': 'location_form', 'items': [ids]})
        self.assertTrue(out['is_error'])
        self.assertNotIn('Main Stage', out['text'])

    def test_the_app_opens_marked_links_in_place_with_back(self):
        app = service.overview_app_html()
        self.assertIn('window.attndCardActions = { bind, fieldsOf, stack }', app)
        self.assertIn("'tools/call', { name: 'show_component'", app)
        self.assertIn('a[data-card-open]', app)
        self.assertIn(':not([data-card-back])', app)  # Back stays visible among the page-only buttons it hides
        # The console's chat takes the same request from the same binding (no second copy of the link handling).
        from django.contrib.staticfiles import finders
        with open(finders.find('agent/agent.js'), encoding='utf-8') as f:
            chat = f.read()
        self.assertIn("r.kind === 'open' ? openInCard(r)", chat)
        self.assertIn('window.attndCardActions.stack(r.card, items.map(makeCard),', chat)

    def test_an_opened_card_stays_inside_the_card_it_came_from(self):
        # Dec 11, 2026 (owner): the opened form looks like the website chat's working cards, framed inside the card it
        # came from under a bar with ← Back and the item's name, sliding in and back. One pattern for both surfaces:
        # the frame's CSS is the console bundle's (inlined in the app), the push / back stack is card-actions.js.
        from django.contrib.staticfiles import finders

        from design.bundles import text
        app = service.overview_app_html()
        console_css = text('console')
        for rule in ('.card-stack {', '.card-stack__bar {', '.card-stack__back {', '.card-stack__panel {',
                     '.working-card {', '.working-card__head {', '@keyframes card-push', '@keyframes card-back'):
            self.assertIn(rule, console_css)
            self.assertIn(rule, app)  # the same stylesheet, inlined
        self.assertRegex(console_css, r'prefers-reduced-motion: reduce\) \{[^\n]*\[data-card-motion\] \{ animation: none; \}')
        # No second copy: the app's own template and the chat's own stylesheet don't define the shared frames.
        with open(finders.find('agent/agent.css'), encoding='utf-8') as f:
            chat_css = f.read()
        template = (Path(settings.BASE_DIR) / 'mcp_server/templates/mcp_server/event_overview_app.html').read_text()
        for own in (chat_css, template):
            self.assertNotRegex(own, r'(^|\n)\.(working-card|card-stack)( |__[a-z-]+ )\{')
        with open(finders.find('agent/card-actions.js'), encoding='utf-8') as f:
            js = f.read()
        for part in ("view.className = 'card-stack'", "back.dataset.cardBack = ''", "panel.dataset.cardPanel = ''",
                     'open.attndLevels.push(', 'function unstack(view)', "motion(panel, 'push')", "motion(card, 'back')"):
            self.assertIn(part, js)
        # The app passes the item's name and the link (focus goes back to it on Back).
        self.assertIn('{ title: data.title, from: r.link }', app)
        # A card that got shorter asks for a shorter frame (the body's box, not the document's height).
        self.assertIn('height: Math.ceil(document.body.getBoundingClientRect().height)', app)

    def test_an_opened_form_is_titled_with_the_item(self):
        out = service.call(self.principal, 'show_component',
                           {'component': 'location_form', 'items': [{'event_id': self.event.pk, 'location_id': self.stage.pk}]})
        self.assertFalse(out['is_error'], out['text'])
        self.assertEqual(out['structured']['title'], 'Main Stage')  # the bar over the opened card names it
        self.assertIn('data-working-card', out['structured']['html'])  # framed as the chat's working card

    def test_an_opened_form_names_the_item_once(self):
        # Dec 11, 2026 (owner): the opened location form said "Food Truck Alley" in the stack's bar and again in the
        # working card's header. One name, the same way in both surfaces (card-actions.js stack): an opened card with
        # its own header (the working card: name + Editing pill) keeps it, the bar holds only ← Back, and the frame is
        # labelled by that header for screen readers; any other opened card gets the name in the bar.
        from django.contrib.staticfiles import finders
        out = service.call(self.principal, 'show_component',
                           {'component': 'location_form', 'items': [{'event_id': self.event.pk, 'location_id': self.stage.pk}]})
        html = out['structured']['html']
        self.assertRegex(html, r'<section class="working-card" data-working-card[^>]* aria-labelledby="([^"]+wc-title)"')
        title_id = re.search(r'aria-labelledby="([^"]+wc-title)"', html).group(1)
        self.assertIn(f'<h3 class="working-card__title" id="{title_id}">Editing Main Stage</h3>', html)
        with open(finders.find('agent/card-actions.js'), encoding='utf-8') as f:
            js = f.read()
        for part in ("w.querySelector('.working-card__title[id]')", 'name.hidden = !!heading;',
                     "name.textContent = heading ? '' : title;",
                     "view.setAttribute('aria-labelledby', heading ? heading.id : name.id);",
                     'label(open, nodes, title);', 'label(view, level.nodes, level.title);'):
            self.assertIn(part, js)
        self.assertNotIn('name.textContent = title;', js)  # never the name in the bar unconditionally
        self.assertIn(js, service.overview_app_html())  # the app runs this very script

    def test_a_form_map_draws_in_the_card(self):
        # Dec 11, 2026: the location form's map was an empty grey box in Claude. The map is drawn by script
        # (console.js's OpenStreetMap pinPicker, or maps.js with the Google key), and the app inlined neither. Now the
        # OSM map is its own file (console/pin-map.js) that the console loads and the app inlines: tiles from the host
        # the resource's CSP lists, no key, no fetch, drawn after the form is in the page (it redraws on resize).
        from django.contrib.staticfiles import finders
        app = service.overview_app_html()
        with open(finders.find('console/pin-map.js'), encoding='utf-8') as f:
            pin_map = f.read()
        self.assertIn(pin_map, app)
        self.assertIn('window.pinPicker = function', pin_map)
        self.assertIn('window.attndPinMap = function', pin_map)
        self.assertIn('https://tile.openstreetmap.org/', pin_map)
        self.assertIn(cards.TILE_HOST, cards.resource_domains())
        self.assertNotIn('maps.googleapis.com', pin_map)  # no Google script or key in the iframe
        # Where tiles can't load (a host or network that blocks the tile host), no empty box: the map says so.
        self.assertIn("blank.className = 'pin-map__blank'", pin_map)
        self.assertIn('if (!shown) blank.hidden = false;', pin_map)
        self.assertIn('.pin-map__blank {', app)  # its style is the console bundle's, inlined
        self.assertEqual(service._ui_meta()['ui']['csp']['connectDomains'], [])  # still no fetches
        for call in ('maps(root);', 'maps(view);', 'maps(fresh);'):  # first draw, an opened card, a redrawn card
            self.assertIn(call, app)
        self.assertIn('window.attndPinMap(f)', app)
        # The map's own buttons (zoom, the other locations' pins) stay among the page-only buttons the app hides.
        self.assertIn('form[data-component-form] button[type="button"]:not(.pin-map button)', app)
        # One copy: the console draws it from the same file (loaded before console.js, which wires it).
        with open(finders.find('console/console.js'), encoding='utf-8') as f:
            console_js = f.read()
        self.assertNotIn('window.pinPicker = function', console_js)
        self.assertIn('window.attndPinMap(form,', console_js)
        base = (Path(settings.BASE_DIR) / 'console/templates/console/base.html').read_text()
        self.assertLess(base.index("static 'console/pin-map.js'"), base.index("static 'console/console.js'"))
        # The location form a card opens carries the map with its latitude / longitude fields inside the saved form.
        out = service.call(self.principal, 'show_component',
                           {'component': 'location_form', 'items': [{'event_id': self.event.pk, 'location_id': self.stage.pk}]})
        form = re.search(r'<form[^>]*data-component-form.*?</form>', out['structured']['html'], re.S).group(0)
        for part in ('data-pin-map', 'name="latitude"', 'name="longitude"', 'data-center="[32.7, -97.3]"'):
            self.assertIn(part, form)

    def test_the_handshake_names_the_app_as_the_spec_says(self):
        # Dec 11, 2026: the app said `clientInfo`, a host that validates ui/initialize (ext-apps' AppBridge requires
        # `appInfo`) answered with an error, the card stayed read only and Edit opened the console instead.
        import re
        app = service.overview_app_html()
        call = re.search(r"request\('ui/initialize', \{(.*?)\}\)\.then", app, re.S).group(1)
        for key in ('appInfo: { name:', 'appCapabilities:', "protocolVersion: '2026-01-26'"):
            self.assertIn(key, call)
        self.assertNotIn('clientInfo', call)

    def test_a_marked_link_never_jumps_to_the_website_by_itself(self):
        app = service.overview_app_html()
        # Every click on a card's control is the app's, interactive or not (the binding prevents the default).
        self.assertIn("card: function (el) { return el.closest('.attnd-card[data-card]'); }", app)
        self.assertNotIn('interactive ? el.closest', app)
        # A failed or impossible open keeps the card and says so, with an explicit link; it never calls ui/open-link.
        self.assertNotIn('openLink(r.url)', app)
        self.assertIn("link: { url: url, label: 'Open in console' }", app)
        self.assertIn('can’t run Attnd’s tools from the card', app)
        self.assertIn("cantOpen(card, r.url, (result && result.isError && why) ? why : 'That didn’t open here.')", app)
        # A marked link the binding left alone (malformed) is still not followed.
        self.assertIn("if (card) { cantOpen(card, a.href, 'That didn’t open here.'); return; }", app)
        # A host that never answers doesn't leave the card busy for good.
        self.assertIn('setTimeout(function () { if (pending[id]) { delete pending[id]; resolve(null); } }, TIMEOUT)', app)

    def test_the_console_page_keeps_plain_links(self):
        client = TwoFactorClient()
        client.force_login(self.staff)
        page = client.get(reverse('console:event', args=[self.event.pk]), secure=True)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b'data-card-open', page.content)
        self.assertContains(page, reverse('console:usage', args=[self.event.pk]))
