"""The capability contract (agent/capabilities.py, docs/web/capabilities.md): every capability is declared once,
listed by one rule, offered by real components and reachable from every surface. There are no known gaps (the
phases of the unified capabilities design closed them, docs/web/capabilities.md): a new one fails ``test_no_gaps``.
"""

import tomllib
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.test import SimpleTestCase, TestCase

from agent import capabilities as K
from agent import registry

# Console URLs the owner wants readable by Claude (Dec 10, 2026): exports, QR codes and posters, as data reads.
DATA_READS = {'event_export': 'csv', 'event_qr_code': 'image', 'event_poster': 'link', 'event_preview_qr_code': 'image',
              'event_phones': 'json', 'ai_calls_export': 'csv', 'prospects_export': 'csv',
              'customers_export': 'csv', 'diagnostics_session_export': 'jsonl'}

# The core MCP tool list (owner, Dec 10, 2026: about 60 tools and 25K tokens), measured like agent/tests_limits.py.
CORE_TOOLS = 60
CORE_TOKENS = 25_000
# The chat's loaded tools (its harness tools + the core capabilities; phase 4): the rest is deferred behind tool search.
CHAT_CORE_TOOLS = 70
CHAT_CORE_TOKENS = 25_000


def _raw_description(cap):
    target = cap.target
    text = target.get('description', '') if isinstance(target, dict) else getattr(target, 'description', '')
    return ' '.join(str(text).split())


def gaps():
    """mcp_off: no MCP tool reaches it (closed in phase 3: the gateway and default catalog exposure); chat_off: the
    in-console chat can't reach it (closed in phase 2: function reads); long_description: over the 130 characters a
    tool description may take in every model call (closed in phase 3: a short description and the rest as help)."""
    caps = K.capabilities()
    return {
        'mcp_off': sorted(n for n, c in caps.items() if c.exposure['mcp'] == 'off' and c.source != 'harness'),
        'chat_off': sorted(n for n, c in caps.items() if c.exposure['chat'] == 'off' and c.source != 'harness'),
        'long_description': sorted(n for n, c in caps.items()
                                   if c.source != 'harness' and len(_raw_description(c)) > 130),
    }


class InventoryTests(SimpleTestCase):
    def test_every_capability_is_well_formed(self):
        caps = K.capabilities()
        self.assertGreater(len(caps), 250)
        for name, cap in caps.items():
            with self.subTest(name):
                self.assertRegex(name, K.NAME_RE)
                self.assertIn(cap.kind, K.KINDS)
                self.assertIn(cap.source, K.SOURCES)
                self.assertIn(cap.ask, K.ASK)
                self.assertTrue(cap.permission and cap.permission != 'public', 'a capability needs a permission')
                self.assertTrue(cap.description)
                self.assertEqual(set(cap.exposure), set(K.SURFACES))
                for surface in K.SURFACES:
                    self.assertIn(cap.exposure[surface], K.TIERS)
                    self.assertEqual(bool(cap.reach[surface]), cap.exposure[surface] != 'off')
                if cap.kind == 'read':
                    self.assertEqual(cap.ask, 'never', 'reads never ask')
                    self.assertTrue(cap.idempotent)
                if cap.reauth:
                    self.assertEqual(cap.ask, 'always', 'a recent sign-in is checked when the person confirms')
                self.assertIsInstance(cap.schema(), dict)

    def test_every_source_is_in(self):
        caps = K.capabilities()
        reg = registry.registry()
        self.assertTrue(set(reg['writes']) <= set(caps))
        self.assertTrue({f'page:{a.name}' for a in reg['reads'].values()} <= set(caps))
        from console import components as C
        self.assertTrue({f'show:{n}' for n in C.registry()} <= set(caps))
        self.assertTrue(set(registry.function_reads()) <= set(caps))
        self.assertTrue({'list_prospects', 'search_logs', 'whats_new', 'event_data', 'show_event_overview',
                         'preview_home_page'} <= set(registry.function_reads()))

    def test_no_gaps(self):
        for kind, names in gaps().items():
            with self.subTest(kind):
                self.assertEqual(names, [], f'{kind} gaps: declare them properly (docs/web/capabilities.md)')

    def test_exports_qr_codes_and_posters_are_data_reads(self):
        reads = {a.name: a for a in registry.registry()['reads'].values()}
        for name, kind in DATA_READS.items():
            with self.subTest(name):
                self.assertEqual(reads[name].data, kind)
        self.assertFalse({'console:export', 'console:event_qr', 'console:event_poster', 'credit:export',
                          'prospects:export', 'platform:customers_csv'} & set(registry.EXCLUDED))

    def test_harness_tools_off_mcp_say_why(self):
        for name, cap in K.capabilities().items():
            if cap.source == 'harness' and cap.exposure['mcp'] == 'off':
                self.assertGreater(len(cap.off_reason), 15, name)

    def test_components_offer_only_real_writes(self):
        from console import components as C
        caps = K.capabilities()
        for comp in C.registry().values():
            for entry in tuple(comp.actions) + tuple(comp.renders):
                name = entry[0] if isinstance(entry, (tuple, list)) else entry
                with self.subTest(component=comp.name, action=name):
                    self.assertIn(name, caps)
                    self.assertEqual(caps[name].kind, 'write')
                    self.assertIn(comp.name, caps[name].offered_by)

    def test_the_always_ask_set_is_the_pinned_one(self):
        rules = tomllib.loads((Path(settings.BASE_DIR) / 'docs' / 'arch.toml').read_text())['rule']
        pinned = next(r for r in rules if r['id'] == 'always-ask-pin')['actions']
        always = {n for n, c in K.capabilities().items() if c.ask == 'always'}
        self.assertEqual(always, set(pinned))

    def test_the_matrix_is_current(self):
        for rel, text in K.pages().items():
            doc = Path(settings.BASE_DIR) / rel
            self.assertEqual(doc.read_text() if doc.exists() else '', text, 'uv run python manage.py docs_capabilities')
            self.assertLessEqual(len(text), 40_000, f'{rel}: over the docs budget: move an area to another page')


class SurfaceTests(TestCase):
    def setUp(self):
        from attnd.permissions import PLATFORM_ADMIN_GROUP, STAFF_GROUP, sync_roles
        sync_roles()
        self.people = {
            'organizer': User.objects.create_user('org', 'org@example.com', 'pw'),
            'staff': User.objects.create_user('staff', 'staff@example.com', 'pw', is_staff=True),
            'admin': User.objects.create_user('admin', 'admin@example.com', 'pw', is_staff=True),
            'superuser': User.objects.create_user('root', 'root@example.com', 'pw', is_staff=True,
                                                  is_superuser=True),
        }
        self.people['staff'].groups.add(Group.objects.get(name=STAFF_GROUP))
        self.people['admin'].groups.add(Group.objects.get(name=PLATFORM_ADMIN_GROUP))

    def test_mcp_lists_exactly_the_core_capabilities_each_person_may_list(self):
        from mcp_server import service
        caps = K.capabilities()
        for who, user in self.people.items():
            with self.subTest(who):
                tools = {t['name'] for t in service.tools(user)}
                core = {c.reach['mcp'] for c in caps.values() if c.exposure['mcp'] == 'core' and K.allowed(c, user)}
                self.assertEqual(tools, core)

    def test_the_chat_offers_its_core_capabilities(self):
        from agent.tools import tools_for
        caps = K.capabilities()
        for who, user in self.people.items():
            with self.subTest(who):
                tools = {t['name'] for t in tools_for(user)}
                core = {c.reach['chat'] for c in caps.values() if c.exposure['chat'] == 'core' and K.allowed(c, user)}
                self.assertEqual(core - tools, set())

    def test_the_chat_loads_its_core_within_budget_and_defers_the_catalog(self):
        import json

        from agent.tools import tools_for
        caps = K.capabilities()
        for who, user in self.people.items():
            tools = tools_for(user)
            loaded = [t for t in tools if not t.get('defer')]
            tokens = len(json.dumps(loaded)) // 4
            with self.subTest(who, tools=len(loaded), tokens=tokens):
                self.assertLessEqual(len(loaded), CHAT_CORE_TOOLS)
                self.assertLessEqual(tokens, CHAT_CORE_TOKENS)
                deferred = {t['name'] for t in tools if t.get('defer')}
                catalog = {c.name for c in caps.values() if c.exposure['chat'] == 'catalog' and K.allowed(c, user)
                           and c.reach['chat'] == c.name}
                self.assertEqual(deferred, catalog)
                self.assertEqual(len({t['name'] for t in tools}), len(tools))

    def test_mcp_annotations_follow_the_capabilities(self):
        from mcp_server import service
        caps = K.capabilities()
        for tool in service.tools(self.people['superuser']):
            cap = caps[tool['name']]
            hints = tool['annotations']
            with self.subTest(tool['name']):
                self.assertEqual(hints['readOnlyHint'], cap.kind == 'read')
                self.assertEqual(hints['destructiveHint'], cap.ask == 'always')
                if cap.source != 'harness':
                    self.assertEqual(hints['idempotentHint'], cap.idempotent)
                self.assertFalse(hints['openWorldHint'])

    def test_listing_follows_the_permission(self):
        caps = K.capabilities()
        anonymous = __import__('django.contrib.auth.models', fromlist=['x']).AnonymousUser()
        self.assertFalse(any(K.allowed(c, anonymous) for c in caps.values()))
        superuser = self.people['superuser']
        self.assertTrue(all(K.allowed(c, superuser) for c in caps.values()))
        organizer = self.people['organizer']
        from attnd.permissions import PLATFORM_PERMS
        for cap in caps.values():
            if cap.permission in PLATFORM_PERMS:
                self.assertFalse(K.allowed(cap, organizer), cap.name)


    def test_the_core_list_fits_its_budget(self):
        import json
        from mcp_server import service
        for who, user in self.people.items():
            defs = service.tools(user)
            tokens = len(json.dumps(defs)) // 4
            with self.subTest(who, tools=len(defs), tokens=tokens):
                self.assertLessEqual(len(defs), CORE_TOOLS)
                self.assertLessEqual(tokens, CORE_TOKENS)
                for d in defs:
                    self.assertLessEqual(len(d['name']), 64)

    def test_every_capability_is_reachable_on_mcp(self):
        from mcp_server import gateway, service
        user = self.people['superuser']
        tools = {t['name'] for t in service.tools(user)}
        through = gateway.reachable(user)
        for name, cap in K.capabilities().items():
            if cap.exposure['mcp'] == 'off':
                self.assertTrue(cap.off_reason, name)
                continue
            with self.subTest(name):
                self.assertTrue(name in tools or name in through)


class OfferedByTests(TestCase):
    """A card runs only what the registry says its component offers (``offered_by``: its ``actions`` and
    ``renders``, agent/card_actions.py): every console address a component draws on the DEMO event resolves to one of
    those writes."""

    def test_every_address_a_component_draws_is_declared(self):
        import io

        from django.core.management import call_command

        from console import components as C
        from console.parity import _samples, _url_name, _walk, sample_ids
        from events.models import Event
        owner = User.objects.create_user('o', 'o@example.com', 'pw', is_staff=True, is_superuser=True)
        call_command('load_demo_event', '--owner', 'o@example.com', '--seed', '7', stdout=io.StringIO())
        event = Event.objects.get(user=owner)
        by_url = {}
        for name, action in registry.registry()['writes'].items():
            by_url.setdefault(action.url_name, set()).add(name)
        samples = sample_ids(event)
        for name, comp in sorted(C.registry().items()):
            found = set()
            for items in _samples(comp, samples):
                try:
                    drawn = C.instances(owner, name, items, limit=3)
                except Exception:  # Not logged: needs other ids or data than the DEMO event has
                    continue
                for _ids, data in drawn:
                    _walk({k: v for k, v in data.items() if k != 'parts'}, found)
            writes = set().union(*[by_url.get(_url_name(v), set()) for kind, v in found if kind == 'form'] or [set()])
            declared = {a[0] if isinstance(a, (tuple, list)) else a for a in comp.actions} | set(comp.renders)
            with self.subTest(component=name):
                self.assertEqual(writes - declared, set(), 'declare them in renders= (or actions=)')

    def test_a_card_refuses_a_write_its_component_does_not_offer(self):
        from unittest import mock

        from agent import card_actions as A
        owner = User.objects.create_user('p', 'p@example.com', 'pw')
        from events.models import Event
        event = Event.objects.create(user=owner, name='Fair', event_code='FAIR01', start_time='2026-06-01T10:00Z',
                                     timezone='UTC')
        path = f'/console/events/{event.pk}/edit/'
        with mock.patch.object(K, 'offered_by', return_value=()):
            with self.assertRaises(A.Refused) as refused:
                A.offered(owner, 'event_form', {'event_id': event.pk}, url=path, posted={})
        self.assertEqual(refused.exception.status, 409)
        sub = A.offered(owner, 'event_form', {'event_id': event.pk}, url=path, posted={})
        self.assertEqual(sub.action.name, 'edit_event')


class DeclarationTests(SimpleTestCase):
    def test_ask_is_one_declaration(self):
        from agent.registry import Action
        self.assertEqual(Action('x_one', 'd').ask, 'never')
        a = Action('x_one', 'd', ask='always')
        self.assertTrue(a.confirm)
        self.assertFalse(a.page_confirm)
        self.assertTrue(Action('x_one', 'd', ask='page').page_confirm)
        for bad in ({'ask': 'sometimes'}, {'reauth': True}, {'reauth': True, 'ask': 'page'},
                    {'kind': 'read', 'ask': 'always'}, {'exposure': 'everywhere'}, {'exposure': 'off'}):
            with self.subTest(bad), self.assertRaises(ValueError):
                Action('x_one', 'd', **bad)

    def test_idempotent_and_exposure_defaults(self):
        from agent.registry import Action
        self.assertTrue(Action('edit_thing', 'd').idempotent)
        self.assertFalse(Action('add_thing', 'd').idempotent)
        self.assertTrue(Action('add_thing', 'd', idempotent=True).idempotent)
        self.assertTrue(Action('thing_page', 'd', kind='read').idempotent)
        self.assertEqual(Action('add_thing', 'd').exposure, {'mcp': 'catalog'})  # the gateway reaches it
        core = Action('add_thing', 'd', exposure='core')
        self.assertEqual((core.exposure, core.mcp), ({'mcp': 'core'}, True))
        self.assertEqual(Action('add_thing', 'd', exposure={'mcp': 'off', 'chat': 'catalog'},
                                off_reason='a test of the off tier').exposure['chat'],
                         'catalog')

    def test_the_risky_set_is_declared_on_the_actions(self):
        from agent import gate
        writes = registry.registry()['writes']
        self.assertEqual({n for n, a in writes.items() if a.reauth},
                         {'delete_event', 'remove_team_member', 'transfer_event_ownership'})
        self.assertTrue(all(gate.needs_reauth(n) for n in ('delete_event', 'remove_team_member')))
        self.assertFalse(gate.needs_reauth('send_notification'))
        self.assertFalse(gate.needs_reauth('no_such_tool'))
        for name in ('feature_on_home', 'archive_event', 'list_event_nearby', 'hide_event', 'unhide_event'):
            self.assertTrue(writes[name].idempotent, name)


from agent.tests import AgentTestCase  # noqa: E402


class GateTests(AgentTestCase):
    """agent/gate.py: whether to ask depends on the action alone; every origin waits the same way, the confirmation
    works once and only with its hash; History says where the change came from."""

    def args(self, location):
        from agent import loop
        action = registry.registry()['writes']['delete_location']
        return action, loop._clean_args(action, {'event_id': self.event.pk, 'location_id': location.pk})

    def run_for(self, origin):
        from agent.models import AgentRun
        run = self.make_run()
        if origin.startswith('mcp'):
            run.source = AgentRun.SOURCE_MCP
            run.state = {'origin': 'mcp_card'} if origin == 'mcp_card' else {}
            run.save(update_fields=['source', 'state'])
        return run

    def test_an_action_that_never_asks_is_not_held(self):
        from agent import gate
        action, args = self.args(self.booth)
        for origin in gate.ORIGINS:
            self.assertIsNone(gate.submit(self.run_for(origin), action, args, origin))

    def test_every_origin_waits_and_the_confirmation_works_once(self):
        from agent import gate, loop
        from agent.models import AgentStep
        from console.models import HistoryRecord
        from events.models import Location
        self.always_ask('delete_location')
        with self.assertRaises(ValueError):
            gate.submit(self.make_run(), *self.args(self.booth), 'somewhere')
        expected_via = {'chat_card': HistoryRecord.VIA_AGENT, 'mcp': HistoryRecord.VIA_MCP,
                        'mcp_card': HistoryRecord.VIA_MCP_CARD}
        for origin in gate.ORIGINS:
            with self.subTest(origin):
                place = Location.objects.create(event=self.event, name=f'Booth {origin}', category='Food')
                run = self.run_for(origin)
                action, args = self.args(place)
                step = gate.submit(run, action, args, origin, call_id='call_1')
                self.assertEqual(step.confirm_state, AgentStep.CONFIRM_PENDING)
                self.assertIn(f'Booth {origin}', step.confirm_summary)
                self.assertEqual(step.kind, AgentStep.KIND_TOOL if origin == 'chat' else AgentStep.KIND_BUTTON)
                self.assertTrue(Location.objects.filter(pk=place.pk).exists())  # nothing ran
                with self.assertRaises(loop.GateError):
                    gate.answer(run, step.pk, 'confirm', 'not-the-hash')
                self.assertTrue(Location.objects.filter(pk=place.pk).exists())
                if origin == 'chat':  # the model's run resumes on Confirm (agent.tests covers the loop)
                    gate.answer(run, step.pk, 'cancel')
                    self.assertTrue(Location.objects.filter(pk=place.pk).exists())
                    continue
                done = gate.answer(run, step.pk, 'confirm', step.confirm_hash)
                self.assertTrue(done.ok, done.text)
                self.assertFalse(Location.objects.filter(pk=place.pk).exists())
                with self.assertRaises(loop.GateError):
                    gate.answer(run, step.pk, 'confirm', step.confirm_hash)
                record = HistoryRecord.objects.filter(event_id=self.event.pk).order_by('-pk').first()
                self.assertEqual(record.via, expected_via[origin])

    def test_origin_of_a_run(self):
        from agent import gate
        self.assertEqual(gate.origin_of(self.run_for('chat')), 'chat')
        self.assertEqual(gate.origin_of(self.run_for('mcp')), 'mcp')
        self.assertEqual(gate.origin_of(self.run_for('mcp'), component='location_row'), 'mcp_card')
        self.assertEqual(gate.origin_of(self.run_for('mcp_card')), 'mcp_card')


class ExampleTests(TestCase):
    """Every write's example (agent/examples.py) runs on the DEMO event from every origin of the gate (agent/gate.py),
    each in its own savepoint: the model in the chat, a chat card, an MCP client and an MCP App card.

    ``outside()``: the outside services some examples need (Google, Apple Music, Stripe, GitHub, the photo finder)
    are mocked at their edge, so those examples run their views fully and succeed too."""

    @staticmethod
    def outside():
        """The mocks: each service answers as it would when set up (find_location_image, find_music_links,
        geocode_event_address, pay_invoice, symbolicate_report, sync_stripe_books)."""
        import contextlib
        from unittest import mock

        from django.test import override_settings

        class Dispatched:  # GitHub's 204 to a workflow dispatch
            status = 204

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        stack = contextlib.ExitStack()
        for target, value in (('events.place_images.enabled', True), ('events.place_images.find_for', 'found'),
                              ('events.music.enabled', True), ('attnd.google.key_configured', True),
                              ('console.views_events._geocode', {'lat': 30.2672, 'lng': -97.7431,
                                                                 'address': '500 E Cesar Chavez St, Austin, TX'}),
                              ('platform_admin.billing.stripe_enabled', True),
                              ('platform_admin.billing.reconcile', None),
                              ('platform_admin.billing.checkout_url', 'https://checkout.stripe.com/c/pay/cs_test_x'),
                              ('diagnostics.symbolicate.urllib.request.urlopen', Dispatched()),
                              ('platform_admin.books_stripe.configured', True),
                              ('platform_admin.books_stripe.key_mode', 'test'),
                              ('platform_admin.books_stripe.fetch', [])):
            stack.enter_context(mock.patch(target, return_value=value))
        stack.enter_context(override_settings(GITHUB_SYMBOLICATE_TOKEN='ghp_test', GITHUB_SYMBOLICATE_REPO='o/r'))
        return stack

    @classmethod
    def setUpClass(cls):
        import shutil
        import tempfile

        from django.test import override_settings
        media = tempfile.mkdtemp(prefix='attnd-examples-')  # the website's photo (studio/assets.py)
        cls._media = override_settings(MEDIA_ROOT=media)
        cls._media.enable()
        cls.addClassCleanup(shutil.rmtree, media, ignore_errors=True)
        cls.addClassCleanup(cls._media.disable)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from agent import examples
        cls.owner = User.objects.create_user('owner', 'owner@example.com', 'pw', is_staff=True, is_superuser=True)
        cls.event = examples.build(cls.owner)

    def setUp(self):
        from console.testing import TwoFactorClient
        self.client = TwoFactorClient()
        self.client.force_login(self.owner)

    def test_every_write_has_an_example_or_the_reason(self):
        from agent import examples
        for name, action in sorted(registry.registry()['writes'].items()):
            with self.subTest(name):
                if action.example is None:
                    self.assertGreater(len(action.no_example), 15, 'example= or no_example= with the reason')
                    continue
                keys = set(registry.tool_schema(action)['properties'])
                self.assertEqual(set(action.example) - keys, set())
                for ref in examples.references(action.example):
                    examples.resolve(ref)

    def run_for(self, origin):
        from agent.models import AgentRun
        mcp = origin.startswith('mcp')
        return AgentRun.objects.create(
            user=self.owner, goal='Run the example', session_key=self.client.session.session_key, host='testserver',
            secure=True, event=self.event, source=AgentRun.SOURCE_MCP if mcp else AgentRun.SOURCE_CHAT,
            state={'origin': 'mcp_card'} if origin == 'mcp_card' else {})

    def run_example(self, action, origin):
        """The example from `origin` through the gate: an always-ask one waits and runs once the person confirms."""
        from unittest import mock

        from agent import examples, gate, loop
        from agent.models import AgentRun
        args = loop._clean_args(action, examples.resolve(action.example))
        run = self.run_for(origin)
        step = gate.submit(run, action, args, origin, call_id='call_example')
        if step is None:
            step = loop.add_step(run, tool=action.name, call_id='call_example', arguments=args,
                                 event_id=args.get('event_id'), text=f'{action.label()}…')
            loop._run_write(run, action, args, step)
        elif origin == 'chat':
            run.status = AgentRun.WAITING_CONFIRMATION
            run.state = {**(run.state or {}), 'pending_call': 'call_example'}
            run.save(update_fields=['status', 'state'])
            with mock.patch('agent.loop.spawn'):
                gate.answer(run, step.pk, 'confirm', step.confirm_hash)
            loop._run_write(run, action, args, step)
        else:
            step = gate.answer(run, step.pk, 'confirm', step.confirm_hash)
        step.refresh_from_db()
        return step

    def test_every_example_runs_from_every_origin(self):
        from django.core.cache import cache
        from django.db import transaction

        from agent import gate
        only = set(filter(None, __import__('os').environ.get('EXAMPLES_ONLY', '').split(',')))
        stack = self.outside()
        self.addCleanup(stack.close)
        for name, action in sorted(registry.registry()['writes'].items()):
            if action.example is None or (only and name not in only):
                continue
            for origin in gate.ORIGINS:
                with self.subTest(name, origin=origin):
                    cache.clear()
                    with transaction.atomic():
                        step = self.run_example(action, origin)
                        transaction.set_rollback(True)
                    self.assertTrue(step.ok, f'{name} from {origin}: {step.result[:600]}')
