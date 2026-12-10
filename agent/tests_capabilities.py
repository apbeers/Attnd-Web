"""The capability contract (agent/capabilities.py, docs/web/capabilities.md): every capability is declared once,
listed by one rule, offered by real components and reachable from every surface, or its gap is in ``KNOWN_GAPS``.

``KNOWN_GAPS`` only shrinks: a new gap fails (declare the capability properly), and so does a fixed gap that is still
listed (take it off the list). The phases of the unified capabilities design close them (docs/web/capabilities.md).
"""

import tomllib
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.test import SimpleTestCase, TestCase

from agent import capabilities as K
from agent import registry

# Console URLs the owner wants readable by Claude (Dec 10, 2026: exports, QR codes, posters); EXCLUDED until they are
# registered as reads.
EXCLUDED_READS = {'console:export', 'console:event_qr', 'console:event_poster', 'console:event_preview_qr',
                  'console:event_phones', 'credit:export', 'prospects:export', 'platform:customers_csv',
                  'diagnostics:session_export'}

# mcp_off: capabilities no MCP tool reaches (phase 3: the gateway and default catalog exposure).
# chat_off: capabilities the in-console chat can't reach (phase 2: function reads; phase 4: the chat's tiers).
# long_description: over the 130 characters a tool description may take in every model call.
KNOWN_GAPS = {'chat_off': ['deprecation_check', 'event_data', 'event_timeline', 'find_prospect_duplicates', 'get_error_group',
              'get_request', 'jobs', 'list_ai_reviews', 'list_do_not_contact', 'list_error_groups', 'list_organizers',
              'list_prospects', 'list_support_messages', 'log_stats', 'preview_home_page', 'prospect_follow_ups',
              'prospect_funnel', 'sales_playbook', 'search_logs', 'show_billing_queue', 'show_event_billing',
              'show_event_overview', 'show_event_usage', 'slow_endpoints', 'task_status', 'trace', 'whats_new'],
 'long_description': ['add_screen_override', 'align_test_event_dates', 'apply_ai_changes', 'bring_into_studio',
                      'check_for_updates', 'create_event', 'create_event_for_owner', 'create_event_with_ai',
                      'create_prospect', 'create_test_event', 'create_test_events', 'delete_event', 'delete_prospect',
                      'design_website', 'dismiss_prospect', 'draft_event_recap', 'draft_prospect_pitch',
                      'duplicate_event', 'edit_event', 'edit_prospect', 'feature_on_home', 'fill_in_details',
                      'find_location_image', 'find_music_links', 'fix_website_issues', 'generate_event_theme',
                      'geocode_event_address', 'hand_over_test_event', 'hide_event', 'import_into_event',
                      'list_prospects', 'log_pitch', 'mark_email_do_not_contact', 'page:app_usage_page',
                      'page:logs_event_timeline', 'page:logs_request', 'page:logs_search', 'page:platform_admin',
                      'page:platform_app_options', 'page:platform_architecture', 'page:platform_brand',
                      'page:platform_components', 'page:platform_connected_app_session',
                      'page:platform_connected_apps', 'page:platform_emails', 'page:platform_graph_android',
                      'page:platform_graph_changes', 'page:platform_graph_ios', 'page:platform_graph_roots',
                      'page:platform_graph_screens', 'page:platform_graph_trace', 'page:platform_job',
                      'page:platform_jobs', 'page:platform_site_styles', 'page:prospect_pipeline',
                      'page:sales_playbook', 'page:studio_editor', 'pitch_page_link', 'publish_changes',
                      'publish_website', 'refund_invoice', 'remove_preview_phone', 'request_limit_removal',
                      'request_upgrade', 'restart_import', 'retry_job', 'revoke_pitch_page_link', 'save_ai_limits',
                      'save_event_overrides', 'send_invoice', 'send_notification', 'set_error_group_status',
                      'set_event_price', 'set_event_theme_switches', 'set_home_card_cities',
                      'show:ai_limit_overrides', 'show:ai_limits_form', 'show:ai_spend_summary', 'show:app_layout',
                      'show:app_screens', 'show:attention', 'show:billing_queue', 'show:changeset_review',
                      'show:event_billing', 'show:event_context_form', 'show:event_form', 'show:event_lifecycle',
                      'show:event_metrics', 'show:event_new_form', 'show:event_overview', 'show:event_readiness',
                      'show:event_rollover', 'show:event_stats', 'show:event_status_line', 'show:event_team',
                      'show:event_theme', 'show:event_theme_editor', 'show:event_versions', 'show:first_run',
                      'show:live_activity_settings', 'show:live_on_phone', 'show:location_form', 'show:location_row',
                      'show:notification_form', 'show:notification_row', 'show:object_history',
                      'show:platform_health', 'show:prospect_detail', 'show:prospect_funnel', 'show:prospect_row',
                      'show:schedule_item_form', 'show:schedule_item_row', 'show:sharing_kit',
                      'show:unpublished_changes', 'show:usage_answer', 'show:website_analytics', 'show:website_forms',
                      'show:website_overview', 'show:website_versions', 'show:website_watching', 'show_billing_queue',
                      'show_event_overview', 'show_event_usage', 'start_website_from_scratch', 'stop_import',
                      'stop_job', 'translate_website', 'undo_change', 'undo_last_change', 'update_event_theme',
                      'update_live_activity', 'update_screen_layout', 'update_website_from_check'],
 'mcp_off': ['add_screen_override', 'approve_held_site', 'billing_portal', 'cancel_team_invite', 'change_team_role',
             'check_for_updates', 'create_blank_event', 'create_event_with_ai', 'create_studio_preview_link',
             'delete_diagnostics_report', 'delete_diagnostics_session', 'delete_event',
             'delete_scheduled_notification', 'delete_studio_asset', 'delete_studio_form_entry',
             'delete_symbol_mapping', 'describe_studio_asset', 'discard_changes', 'duplicate_event',
             'edit_website_text', 'find_location_image', 'fix_website_issues', 'generate_event_theme',
             'import_into_event', 'invite_team_member', 'leave_event', 'list_event_nearby', 'pay_invoice',
             'publish_website', 'publish_website_version', 'reinstate_studio_site', 'reject_held_site',
             'remove_ai_limit_override', 'remove_location_image', 'remove_preview_phone', 'remove_screen_override',
             'remove_team_member', 'reorder_locations', 'request_limit_removal', 'request_upgrade',
             'reset_event_theme', 'reset_screen_layout', 'reset_studio_preview_links', 'resolve_studio_reports',
             'restore_version', 'restore_website_version', 'retrace_report', 'retrace_stack', 'retry_background_task',
             'retry_job', 'revoke_connected_app', 'save_ai_limits', 'save_platform_pricing', 'save_prospect_settings',
             'save_snapshot', 'save_studio_code', 'send_scheduled_notification', 'set_ai_limit_override',
             'set_chat_default', 'set_error_group_status', 'set_event_theme_switches', 'set_studio_flyer', 'stop_job',
             'studio_site_settings', 'symbolicate_report', 'take_down_studio_site', 'transfer_event_ownership',
             'translate_website', 'undo_change', 'undo_last_change', 'undo_studio', 'unlist_event', 'unlock_location',
             'unlock_schedule_item', 'unpublish_website', 'update_app_layout', 'update_event_theme',
             'update_live_activity', 'update_screen_layout', 'update_website_from_check', 'update_website_settings',
             'upload_studio_assets']}


def _raw_description(cap):
    target = cap.target
    text = target.get('description', '') if isinstance(target, dict) else getattr(target, 'description', '')
    return ' '.join(str(text).split())


def gaps():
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
        from mcp_server import business, service
        self.assertTrue({t[0] for t in business.TOOLS} | {service.PROSPECTS_TOOL['name']} | set(service.NAMED)
                        <= set(caps))

    def test_known_gaps_only_shrink(self):
        found = gaps()
        for kind, names in KNOWN_GAPS.items():
            with self.subTest(kind):
                new = sorted(set(found[kind]) - set(names))
                fixed = sorted(set(names) - set(found[kind]))
                self.assertEqual(new, [], f'new {kind} gaps: declare them properly (docs/web/capabilities.md)')
                self.assertEqual(fixed, [], f'fixed {kind} gaps: take them off KNOWN_GAPS')

    def test_excluded_reads_are_still_excluded(self):
        self.assertEqual(sorted(EXCLUDED_READS - set(registry.EXCLUDED)), [],
                         'registered as a read now: take it off EXCLUDED_READS')

    def test_harness_tools_off_mcp_say_why(self):
        for name, cap in K.capabilities().items():
            if cap.source == 'harness' and cap.exposure['mcp'] == 'off':
                self.assertGreater(len(cap.off_reason), 15, name)

    def test_components_offer_only_real_writes(self):
        from console import components as C
        caps = K.capabilities()
        for comp in C.registry().values():
            for entry in comp.actions:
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
        doc = Path(settings.BASE_DIR) / K.DOC
        self.assertEqual(doc.read_text(), K.markdown(), 'uv run python manage.py docs_capabilities')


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


class DeclarationTests(SimpleTestCase):
    def test_ask_and_its_aliases_are_one_declaration(self):
        from agent.registry import Action
        self.assertEqual(Action('x_one', 'd', confirm=True).ask, 'always')
        self.assertEqual(Action('x_one', 'd', page_confirm=True).ask, 'page')
        self.assertEqual(Action('x_one', 'd').ask, 'never')
        a = Action('x_one', 'd', ask='always')
        self.assertTrue(a.confirm)
        self.assertFalse(a.page_confirm)
        self.assertTrue(Action('x_one', 'd', ask='page').page_confirm)
        for bad in ({'ask': 'never', 'confirm': True}, {'ask': 'sometimes'}, {'confirm': True, 'page_confirm': True},
                    {'reauth': True}, {'reauth': True, 'ask': 'page'}, {'kind': 'read', 'ask': 'always'},
                    {'exposure': 'everywhere'}, {'mcp': True, 'exposure': 'off'}):
            with self.subTest(bad), self.assertRaises(ValueError):
                Action('x_one', 'd', **bad)

    def test_idempotent_and_exposure_defaults(self):
        from agent.registry import Action
        self.assertTrue(Action('edit_thing', 'd').idempotent)
        self.assertFalse(Action('add_thing', 'd').idempotent)
        self.assertTrue(Action('add_thing', 'd', idempotent=True).idempotent)
        self.assertTrue(Action('thing_page', 'd', kind='read').idempotent)
        self.assertEqual(Action('add_thing', 'd').exposure, {'mcp': 'off'})
        core = Action('add_thing', 'd', mcp=True)
        self.assertEqual((core.exposure, core.mcp), ({'mcp': 'core'}, True))
        self.assertTrue(Action('add_thing', 'd', exposure='core').mcp)
        self.assertEqual(Action('add_thing', 'd', exposure={'mcp': 'off', 'chat': 'catalog'}).exposure['chat'],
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
