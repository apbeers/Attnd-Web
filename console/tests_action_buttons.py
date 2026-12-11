"""The action button component (console/action_buttons.py): {% action_button %}, {% action_form %}, {% submit_button %}."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.template import Context, Template, TemplateSyntaxError
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from console.models import ConsolePreference


def render(source, **context):
    request = RequestFactory().get('/console/account/')
    from django.middleware.csrf import get_token
    token = get_token(request)
    html = Template('{% load console_tags %}' + source).render(Context({'csrf_token': token, 'request': request,
                                                                         **context}))
    return html, token


class ActionButtonTests(TestCase):
    def test_a_plain_post_form_with_csrf_and_one_button(self):
        html, token = render('{% action_button "Sign out" "logout" variant="ghost" button_class="muted" %}')
        self.assertEqual(html, f'<form method="post" action="{reverse("logout")}" data-action-form>'
                               f'<input type="hidden" name="csrfmiddlewaretoken" value="{token}">'
                               '<button class="button button--ghost button--small muted">Sign out</button></form>')

    def test_no_url_posts_to_the_current_page(self):
        html, _ = render('{% action_button "Not now" hidden_action="email_cancel" %}')
        self.assertTrue(html.startswith('<form method="post" data-action-form>'))
        self.assertNotIn('action="', html.split('>')[0])

    def test_route_arguments_and_url(self):
        html, _ = render('{% action_button "Delete" "diagnostics:session_delete" code %}', code='D-ABCDE')
        self.assertIn(f'action="{reverse("diagnostics:session_delete", args=["D-ABCDE"])}"', html)
        html, _ = render('{% action_button "Go" url=u %}', u='/console/x/?a=1&b=2')
        self.assertIn('action="/console/x/?a=1&amp;b=2"', html)

    def test_hidden_fields_next_first_then_dict_then_named(self):
        html, _ = render('{% action_button "Go" next=n hidden=h hidden_action="x" hidden_id=7 %}',
                         n='/console/', h={'a': '1 "q"'})
        names = re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
        self.assertEqual(names, [('csrfmiddlewaretoken', names[0][1]), ('next', '/console/'), ('a', '1 &quot;q&quot;'),
                                 ('action', 'x'), ('id', '7')])

    def test_confirm_uses_the_in_page_dialog(self):
        html, _ = render('{% action_button "Remove" variant="danger" confirm="Remove “"|add:name|add:"”?" '
                         'confirm_label="Remove" %}', name='<b>Key</b>')
        self.assertIn('data-confirm="Remove “&lt;b&gt;Key&lt;/b&gt;”?"', html)
        self.assertIn('data-confirm-label="Remove"', html)
        self.assertIn('button--danger', html)
        self.assertNotIn('onclick', html)

    def test_icon_label_and_accessible_name(self):
        html, _ = render('{% action_button "Retrace again" icon="refresh" aria_label="Retrace the stack again" %}')
        self.assertRegex(html, r'<button class="button button--secondary button--small" '
                               r'aria-label="Retrace the stack again"><svg class="icon [^"]*"[^>]*>.*</svg> Retrace again</button>')

    def test_disabled_with_a_reason(self):
        html, _ = render('{% action_button "Run now" variant="primary" disabled=True reason="A run is going now" %}')
        self.assertIn(' disabled', html)
        self.assertIn('title="A run is going now"', html)
        why = re.search(r'aria-describedby="(why-[0-9a-f]+)"', html).group(1)
        self.assertIn(f'<span class="visually-hidden" id="{why}">A run is going now</span>', html)
        # A disabled button never asks.
        html, _ = render('{% action_button "X" disabled=True confirm="Sure?" %}')
        self.assertNotIn('data-confirm', html)

    def test_button_name_and_value(self):
        html, _ = render('{% action_button "Delete" name="action" value="delete" %}')
        self.assertIn('name="action" value="delete"', html)

    def test_no_csrf_where_the_view_is_exempt(self):
        html, _ = render('{% action_button "Unsubscribe" variant="primary" small=False csrf=False hidden_action="u" %}')
        self.assertNotIn('csrfmiddlewaretoken', html)
        self.assertIn('class="button button--primary"', html)

    def test_inside_the_chat_the_panel_posts_it(self):
        html, _ = render('{% action_button "Hide" url="/x/" component_form=True %}')
        self.assertIn('data-component-form', html)
        self.assertNotIn('data-action-form', html)

    def test_bad_options_fail_loudly(self):
        with self.assertRaises(TypeError):
            render('{% action_button "X" colour="red" %}')
        with self.assertRaises(ValueError):
            render('{% action_button "X" variant="neon" %}')


class CapabilityTests(TestCase):
    """capability= names the registry write: its URL, fixed values and whether the page asks come from the registry."""

    def test_the_url_and_fixed_values_come_from_the_registry(self):
        html, _ = render('{% action_button "Hide" 7 capability="hide_event" %}')
        self.assertIn(f'action="{reverse("console:event_status", args=[7])}"', html)
        self.assertIn('data-capability="hide_event"', html)
        self.assertIn('<input type="hidden" name="action" value="hide">', html)
        # hide_event always asks: the page's confirm dialog, worded by the template or else by the registry.
        self.assertIn('data-confirm="Hide event?"', html)
        html, _ = render('{% action_button "Hide" 7 capability="hide_event" confirm="Hide it?" %}')
        self.assertIn('data-confirm="Hide it?"', html)

    def test_a_write_that_never_asks_has_no_dialog(self):
        html, _ = render('{% action_button "Show" 7 capability="unhide_event" %}')
        self.assertNotIn('data-confirm', html)
        from console.action_buttons import CapabilityError
        with self.assertRaises(CapabilityError):
            render('{% action_button "Show" 7 capability="unhide_event" confirm="Sure?" %}')

    def test_unknown_or_disagreeing_capabilities_fail_loudly(self):
        from console.action_buttons import CapabilityError
        with self.assertRaises(CapabilityError):
            render('{% action_button "X" capability="no_such_write" %}')
        with self.assertRaises(CapabilityError):  # its URL needs the event
            render('{% action_button "X" capability="hide_event" %}')
        with self.assertRaises(CapabilityError):  # url= must be its view
            render('{% action_button "X" url="/console/" capability="hide_event" %}')
        with self.assertRaises(CapabilityError):  # a fixed value can't be overridden
            render('{% action_button "X" 7 capability="hide_event" hidden_action="publish" %}')

    def test_an_action_form_and_its_submit(self):
        html, _ = render('{% action_form 7 capability="delete_event" %}<input name="confirm_code">'
                         '{% submit_button "Delete" %}{% endaction_form %}')
        self.assertIn(f'action="{reverse("console:event_delete", args=[7])}"', html)
        self.assertIn('data-confirm="Delete event?"', html)

    def test_a_bulk_form_names_a_capability_per_submit(self):
        html, _ = render('{% action_form class="stack" %}{% submit_button "Dismiss" capability="dismiss_prospect" %}'
                         '{% submit_button "Feature" capability="feature_on_home" name="featured" value="yes" %}'
                         '{% endaction_form %}')
        self.assertIn(f'name="action" value="dismiss" formaction="{reverse("prospects:list")}"', html)
        self.assertIn(f'name="featured" value="yes" formaction="{reverse("prospects:feature_on_home")}" '
                      'data-confirm="Feature on home?"', html)


class ActionFormTests(TestCase):
    def test_post_form_around_fields(self):
        html, token = render('{% action_form "logout" class="cluster" hidden_action="a" data_bulk=True %}'
                             '<input name="code">{% submit_button "Turn off" variant="danger" small=True '
                             'confirm="Turn off?" %}{% endaction_form %}')
        self.assertTrue(html.startswith(f'<form method="post" action="{reverse("logout")}" class="cluster" '
                                        'data-action-form data-bulk>'))
        self.assertIn(f'value="{token}"', html)
        self.assertIn('<input type="hidden" name="action" value="a"><input name="code">', html)
        self.assertIn('<button class="button button--danger button--small" data-confirm="Turn off?">Turn off</button>',
                      html)
        self.assertTrue(html.endswith('</form>'))

    def test_get_filter_form_has_no_csrf_or_busy_state(self):
        html, _ = render('{% action_form method="get" class="panel" %}<input name="q">{% endaction_form %}')
        self.assertEqual(html, '<form method="get" class="panel"><input name="q"></form>')

    def test_formaction_on_a_submit_button(self):
        html, _ = render('{% submit_button "Show" formaction="/f/" name="featured" value="yes" %}')
        self.assertIn('name="featured" value="yes" formaction="/f/"', html)

    def test_unknown_option(self):
        with self.assertRaises(TemplateSyntaxError):
            render('{% action_form colour="red" %}{% endaction_form %}')


class NoJavaScriptPostTests(TestCase):
    """The forms are plain HTML: posting their fields (with the CSRF cookie, like a browser without JavaScript)
    runs the view."""

    def test_account_remove_note_posts_without_javascript(self):
        user = User.objects.create_user('a', 'a@example.com', 'pw')
        ConsolePreference.remember(user, 'Always call it Main Stage')
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        page = client.get(reverse('console:account'), secure=True).content.decode()
        form = next(f for f in re.findall(r'<form\b.*?</form>', page, re.S) if 'forget_note' in f)
        self.assertIn('data-action-form', form)
        fields = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form))
        self.assertEqual(fields['action'], 'forget_note')
        response = client.post(reverse('console:account'), fields, secure=True,
                               HTTP_REFERER='https://testserver' + reverse('console:account'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ConsolePreference.objects.get(user=user).agent_notes, [])

    def test_without_the_token_it_is_refused(self):
        user = User.objects.create_user('b', 'b@example.com', 'pw')
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        client.get(reverse('console:account'), secure=True)
        response = client.post(reverse('console:account'), {'action': 'forget_note', 'note': 'x'}, secure=True,
                               HTTP_REFERER='https://testserver' + reverse('console:account'))
        self.assertEqual(response.status_code, 403)


class ConsoleJsTests(TestCase):
    def test_busy_state_for_action_forms(self):
        js = (Path(settings.BASE_DIR) / 'console/static/console/console.js').read_text()
        self.assertIn("form[data-action-form]", js)
        self.assertIn("setAttribute('aria-busy', 'true')", js)
        css = (Path(settings.BASE_DIR) / 'design/static/design/components.css').read_text()
        self.assertIn('.button[aria-busy="true"]', css)
