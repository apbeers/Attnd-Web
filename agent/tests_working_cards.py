"""Working cards (Dec 2, 2026): an editable component in the Ask Attnd chat is one framed card (a region named
"Editing <name>" with a status pill, a collapse button, the form and its actions in the card's footer); read-only
cards and pages are drawn as before. Also the one composer (agent/_panel.html): the text on top, a row of round
buttons below, Send and Stop as one button, and no second composer anywhere."""

import json
import re
from pathlib import Path

from django.conf import settings
from django.urls import reverse

import console.components as C
from agent.tests import AgentTestCase
from console.templatetags.console_tags import icon

ROOT = Path(settings.BASE_DIR)


class WorkingCardTests(AgentTestCase):
    def render(self, name, items):
        response = self.client.get(reverse('agent:component_render'), {'component': name, 'items': json.dumps(items)},
                                   secure=True)
        self.assertEqual(response.status_code, 200, response.content[:500])
        return response.json()['items'][0]['html']

    def test_an_edit_form_is_a_named_region_with_header_status_and_footer(self):
        html = self.render('location_form', [{'event_id': self.event.pk, 'location_id': self.booth.pk}])
        self.assertIn('data-working-card', html)
        region = re.search(r'<section class="working-card"[^>]*>', html).group(0)
        self.assertIn('role="region"', region)
        title_id = re.search(r'aria-labelledby="([^"]+)"', region).group(1)
        self.assertRegex(html, rf'<h3 class="working-card__title" id="{title_id}">Editing Taco Booth</h3>')
        self.assertIn('data-working-status>Editing<', html)
        self.assertRegex(html, r'<button type="button" class="working-card__toggle" data-working-toggle aria-expanded="true"')
        self.assertIn('data-working-reopen', html)
        self.assertIn('role="status" aria-live="polite"', html)
        # the Save row is the card's footer, inside the form; the actions follow it (Delete keeps its confirm)
        footer = re.search(r'<div class="cluster form-actions">(.*?)</div>', html, re.S).group(1)
        self.assertIn('>Save<', footer)
        self.assertIn('Save &amp; add another', footer)
        self.assertLess(html.index('form-actions'), html.index('Delete'))
        self.assertIn('data-confirm="Delete this location?"', html)
        # the frame wraps the component once, and the form still posts to its view
        self.assertEqual(html.count('data-working-card'), 1)
        self.assertIn('data-component-form', html)

    def test_a_new_one_says_new(self):
        html = self.render('location_form', [{'event_id': self.event.pk}])
        self.assertIn('>New location</h3>', html)
        self.assertIn('data-working-new', html)
        html = self.render('schedule_item_form', [{'event_id': self.event.pk}])
        self.assertIn('>New schedule item</h3>', html)
        html = self.render('notification_form', [{'event_id': self.event.pk}])
        self.assertIn('>New notification</h3>', html)

    def test_read_only_cards_and_pages_are_not_framed(self):
        self.assertNotIn('data-working-card', self.render('location_row', [{'event_id': self.event.pk}]))
        data = C.load(self.owner, 'location_form', {'event_id': self.event.pk, 'location_id': self.booth.pk})
        self.assertNotIn('data-working-card', C.render('location_form', data, surface='page'))
        self.assertIn('data-working-card', C.render('location_form', data, surface='chat', uid='c1-'))
        self.assertIsNone(C.working_card('location_row', {'title': 'x'}))

    def test_every_chat_form_component_gets_the_frame(self):
        for name in ('location_form', 'schedule_item_form', 'event_form', 'notification_form'):
            comp = C.get(name)
            ids = {'event_id': self.event.pk}
            data = comp.data(self.owner, **ids)
            frame = C.working_card(name, data)
            self.assertIsNotNone(frame, name)
            self.assertTrue(frame['label'])
        self.assertEqual(C.working_card('event_form', C.get('event_form').data(self.owner, event_id=self.event.pk))['label'],
                         'Editing Prairie Fest')

    def test_invalid_save_redraws_inside_the_frame(self):
        url = reverse('console:location_edit', args=[self.event.pk, self.booth.pk])
        response = self.client.post(url, {'name': '', 'category': 'Food'}, secure=True,
                                    HTTP_X_ATTND_COMPONENT='location_form')
        self.assertEqual(response.status_code, 200)
        self.assertIn('data-working-card', response.json()['html'])

    def test_an_opened_form_in_a_card_stack_names_the_item_once(self):
        # Dec 11, 2026 (owner): Edit on a row opened the form under a stack bar that named the place, and the working
        # card's header named it again. The chat and the MCP App share the stack (card-actions.js): with a working card
        # in the panel the bar holds only ← Back and the frame is labelled by the card's header (an id the chat
        # rendering gives every working card title); any other opened card keeps the name in the bar.
        html = self.render('location_form', [{'event_id': self.event.pk, 'location_id': self.booth.pk}])
        self.assertRegex(html, r'<h3 class="working-card__title" id="[^"]+wc-title">Editing Taco Booth</h3>')
        js = (ROOT / 'agent/static/agent/card-actions.js').read_text()
        self.assertIn("function ownHeading(nodes)", js)
        self.assertIn('name.hidden = !!heading;', js)
        self.assertIn("view.setAttribute('aria-labelledby', heading ? heading.id : name.id);", js)
        chat = (ROOT / 'agent/static/agent/agent.js').read_text()
        self.assertIn('window.attndCardActions.stack(r.card, items.map(makeCard),', chat)  # the chat uses that stack

    def test_the_location_map_is_one_script_for_the_chat_and_claude(self):
        # The chat's location form draws its map through console.js → pin-map.js (window.attndPinMap); the MCP App
        # inlines the same file (mcp_server/tests_cards.py → test_a_form_map_draws_in_the_card).
        console_js = (ROOT / 'console/static/console/console.js').read_text()
        pin_map = (ROOT / 'console/static/console/pin-map.js').read_text()
        self.assertIn('window.attndPinMap(form,', console_js)
        self.assertIn('window.pinPicker = function', pin_map)
        self.assertNotIn('window.pinPicker = function', console_js)
        html = self.render('location_form', [{'event_id': self.event.pk, 'location_id': self.booth.pk}])
        self.assertIn('data-pin-map', html)

    def test_the_icons_exist(self):
        for name in ('arrow-up', 'plus', 'mic', 'stop-fill', 'chevron-up', 'edit'):
            self.assertNotEqual(str(icon(name)), str(icon('no-such-icon')), name)


class OneComposerTests(AgentTestCase):
    def test_one_composer_template(self):
        """The floating panel, the full-screen chat and phones share agent/_panel.html's composer: no second copy."""
        found = []
        for path in ROOT.glob('*/templates/**/*.html'):
            text = path.read_text()
            if 'data-agent-form' in text or 'data-agent-input' in text or 'data-agent-send' in text:
                found.append(str(path.relative_to(ROOT)))
        self.assertEqual(found, ['agent/templates/agent/_panel.html'])
        for path in list(ROOT.glob('agent/static/**/*.js')) + list(ROOT.glob('console/static/**/*.js')):
            text = path.read_text()
            # JavaScript only looks the composer up ([data-agent-form]); it never draws another one
            self.assertIsNone(re.search(r'data-agent-(form|input|send)(?!\])', text), path)

    def test_the_composer_shape(self):
        html = self.client.get(reverse('console:assistant') + f'?event={self.event.pk}', secure=True).content.decode()
        form = re.search(r'<form class="agent__form" data-agent-form>(.*?)</form>', html, re.S).group(1)
        self.assertLess(form.index('<textarea'), form.index('class="agent__bar"'))  # the text on top, buttons below
        self.assertIn('agent__round agent__attach', form)
        self.assertIn('Add a file', form)
        self.assertIn('data-agent-mic', form)
        self.assertEqual(form.count('data-agent-send'), 1)
        self.assertNotIn('data-agent-stop', html)  # Send turns into Stop: one button, never both
        self.assertIn('agent__send-icon', form)
        self.assertIn('agent__stop-icon', form)
        self.assertIn('data-agent-working-hint', html)

    def test_send_and_stop_are_one_button_in_the_script(self):
        js = (ROOT / 'agent/static/agent/agent.js').read_text()
        self.assertIn('function setSendMode(stop)', js)
        self.assertNotIn('stopButton', js)
        self.assertNotIn('sendButton.hidden', js)
