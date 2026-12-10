"""What Claude did in Attnd (docs/web/mcp.md → Sessions and history): every MCP call recorded lightly, grouped into
sessions per connection, shown read only in the chat's history and on Platform → Connected apps."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from agent import mcp_history, retention
from agent.models import AgentStep, McpCall, McpSession
from console.testing import TwoFactorClient
from events.models import Event, ScheduledItem
from mcp_server import grants, service
from mcp_server import testing as mcp_testing
from mcp_server.tests import McpTestCase


class HistoryTestCase(McpTestCase):
    def setUp(self):
        super().setUp()
        self.token = self.connect()['access_token']
        self.principal = grants.principal(self.token)

    def browser(self, user=None):
        client = TwoFactorClient()
        client.force_login(user or self.staff)
        return client


class RecordingTests(HistoryTestCase):
    def test_reads_are_recorded_with_a_safe_summary(self):
        out = service.call(self.principal, 'list_events', {'query': 'prairie', 'access_token': self.token})
        self.assertFalse(out['is_error'], out['text'])
        call = McpCall.objects.get()
        self.assertEqual((call.tool, call.kind, call.outcome), ('list_events', McpCall.READ, McpCall.OK))
        self.assertEqual(call.summary, 'query “prairie”')
        self.assertNotIn(self.token, call.summary)
        self.assertEqual(call.result_size, len(out['text']))
        session = call.session
        self.assertEqual((session.user, session.grant_id, session.client, session.calls, session.changes),
                         (self.staff, self.principal.grant.pk, 'Claude', 1, 0))
        # Business tools (no Ask Attnd run) are recorded too
        service.call(self.principal, 'whats_new', {})
        self.assertEqual(McpCall.objects.filter(tool='whats_new').count(), 1)
        self.assertEqual(McpSession.objects.get().calls, 2)

    def test_the_summary_keeps_ids_and_names_and_drops_secrets_and_free_text(self):
        line = mcp_history.summarize({
            'event_id': 3, 'location_id': 12, 'item_ids': [1, 2], 'name': 'Taco Row', 'q': 'ann@example.com',
            'description': 'A long private note', 'email': 'ann@example.com', 'refresh_token': 'abc', 'password': 'x',
            'api_key': 'k', 'featured': True, 'limit': 50})
        self.assertIn('location_id 12', line)
        self.assertIn('item_ids 1, 2', line)
        self.assertIn('name “Taco Row”', line)
        self.assertIn('featured true', line)
        self.assertIn('fields: description, email', line)
        for secret in ('abc', 'example.com', 'private', 'token', 'password', 'api_key'):
            self.assertNotIn(secret, line)
        self.assertNotIn('event_id', line)  # the event has its own column

    def test_errors_and_unknown_tools_are_recorded(self):
        service.call(self.principal, 'delete_event', {'event_id': self.event.pk})
        call = McpCall.objects.get()
        self.assertEqual((call.outcome, call.event_id), (McpCall.ERROR, self.event.pk))
        self.assertEqual(McpSession.objects.get().errors, 1)

    def test_a_failure_to_record_never_fails_the_call(self):
        with mock.patch('agent.mcp_history.McpSession.objects.create', side_effect=RuntimeError('db')):
            out = service.call(self.principal, 'list_events', {})
        self.assertFalse(out['is_error'])
        self.assertFalse(McpCall.objects.exists())


class SessionGroupingTests(HistoryTestCase):
    def test_a_call_within_30_minutes_joins_the_session_and_one_after_starts_a_new_one(self):
        service.call(self.principal, 'list_events', {})
        session = McpSession.objects.get()
        McpSession.objects.filter(pk=session.pk).update(last_at=timezone.now() - timedelta(minutes=29))
        service.call(self.principal, 'list_events', {})
        self.assertEqual(McpSession.objects.count(), 1)
        McpSession.objects.filter(pk=session.pk).update(last_at=timezone.now() - timedelta(minutes=31))
        service.call(self.principal, 'list_events', {})
        self.assertEqual(McpSession.objects.count(), 2)
        newest = McpSession.objects.order_by('-last_at').first()
        self.assertEqual((newest.calls, McpSession.objects.get(pk=session.pk).calls), (1, 2))

    def test_each_connection_has_its_own_sessions(self):
        service.call(self.principal, 'list_events', {})
        other = grants.principal(self.connect()['access_token'])
        self.assertNotEqual(other.grant.pk, self.principal.grant.pk)
        service.call(other, 'list_events', {})
        service.call(self.principal, 'list_events', {})
        self.assertEqual(sorted(McpSession.objects.values_list('calls', flat=True)), [1, 2])

    def test_events_touched_are_kept_on_the_session(self):
        service.call(self.principal, 'show_event_overview', {'event_id': self.event.pk})
        self.assertEqual(McpSession.objects.get().event_ids, [self.event.pk])
        self.assertEqual(mcp_history.session_rows(McpSession.objects.all())[0]['events'], ['Prairie Fest'])

    def test_old_sessions_are_purged(self):
        service.call(self.principal, 'list_events', {})
        McpSession.objects.update(last_at=timezone.now() - timedelta(days=91))
        McpCall.objects.update(created_at=timezone.now() - timedelta(days=91))
        service.call(self.principal, 'list_events', {})  # a new session (long after the old one)
        self.assertEqual(retention.purge(), {'sessions': 1, 'calls': 1})  # the old session and its call
        self.assertEqual(McpSession.objects.count(), 1)
        self.assertEqual(McpCall.objects.count(), 1)


class ApprovalOutcomeTests(HistoryTestCase):
    def test_an_always_ask_call_waits_then_records_how_it_was_answered(self):
        out = mcp_testing.call(self.principal, 'archive_event', {'event_id': self.event.pk})
        call = McpCall.objects.get(gateway='run_action')
        self.assertEqual((call.kind, call.outcome, call.step_id), (McpCall.WRITE, McpCall.WAITING, out['step']))
        self.assertEqual(mcp_history.session_rows(McpSession.objects.all())[0]['waiting'], 1)
        step = AgentStep.objects.get(pk=out['step'])
        with mock.patch('agent.loop._run_button'):
            self.browser().post(reverse('mcp:confirm', args=[step.pk]),
                                {'decision': 'confirm', 'hash': step.confirm_hash}, secure=True)
        call.refresh_from_db()
        self.assertEqual(call.outcome, McpCall.APPROVED_LINK)

    def test_approved_or_declined_in_the_chat(self):
        out = mcp_testing.call(self.principal, 'archive_event', {'event_id': self.event.pk})
        service.answer_from_chat(self.principal, out['step'], 'decline', None)
        self.assertEqual(McpCall.objects.get(step_id=out['step']).outcome, McpCall.DECLINED)
        other = Event.objects.create(name='Gallery Night', event_code='GALLERY', user=self.staff,
                                     start_time=timezone.now() + timedelta(days=2))
        out = mcp_testing.call(self.principal, 'archive_event', {'event_id': other.pk})
        with mock.patch('agent.loop._run_button'):
            service.answer_from_chat(self.principal, out['step'], 'accept', {'confirm': True})
        self.assertEqual(McpCall.objects.get(step_id=out['step']).outcome, McpCall.APPROVED_CHAT)
        # A dismissed prompt keeps it waiting
        third = Event.objects.create(name='Third', event_code='THIRD', user=self.staff, start_time=timezone.now())
        out = mcp_testing.call(self.principal, 'archive_event', {'event_id': third.pk})
        service.answer_from_chat(self.principal, out['step'], 'cancel', None)
        self.assertEqual(McpCall.objects.get(step_id=out['step']).outcome, McpCall.WAITING)


class ChatHistoryTests(HistoryTestCase):
    def test_the_toggle_shows_only_for_people_who_use_mcp(self):
        page = self.browser().get(reverse('console:assistant'), secure=True)
        self.assertContains(page, 'data-agent-recent-tabs hidden')
        self.assertContains(page, 'Claude (MCP)')
        self.assertTrue(self.browser().get(reverse('agent:runs'), secure=True).json()['mcp'])  # an active grant
        self.assertFalse(self.browser(self.organizer).get(reverse('agent:runs'), secure=True).json()['mcp'])
        # Revoked, no sessions: no toggle; sessions from before: the toggle again
        self.principal.grant.revoked_at = timezone.now()
        self.principal.grant.save()
        self.assertFalse(self.browser().get(reverse('agent:runs'), secure=True).json()['mcp'])
        McpSession.objects.create(user=self.staff, grant_id=self.principal.grant.pk, client='Claude')
        self.assertTrue(self.browser().get(reverse('agent:runs'), secure=True).json()['mcp'])
        # The restore (?chat=) doesn't pay for it
        self.assertNotIn('mcp', self.browser().get(reverse('agent:runs') + '?chat=', secure=True).json())

    def test_the_session_list_and_one_session_read_only(self):
        service.call(self.principal, 'list_events', {'query': 'prairie'})
        mcp_testing.call(self.principal, 'archive_event', {'event_id': self.event.pk})
        data = self.browser().get(reverse('agent:mcp_sessions'), secure=True).json()
        [s] = data['sessions']
        self.assertEqual((s['client'], s['changes'], s['reads'], s['waiting'], s['events']),
                         ('Claude', 1, 2, 1, ['Prairie Fest']))  # (archive_event is looked up first: a read)
        one = self.browser().get(reverse('agent:mcp_session', args=[s['id']]), secure=True).json()
        read, described, write = one['calls']
        self.assertEqual(described['kind'], 'read')
        self.assertEqual((read['title'], read['kind'], read['summary']), ('List events', 'read', 'query “prairie”'))
        self.assertEqual((write['kind'], write['outcome'], write['event']), ('write', 'waiting', 'Prairie Fest'))
        self.assertIn('Prairie Fest', write['text'])  # the confirm summary

    def test_someone_elses_sessions_are_not_visible(self):
        service.call(self.principal, 'list_events', {})
        session = McpSession.objects.get()
        other = User.objects.create_user('s2', 's2@example.com', 'pw-long-enough-4', is_staff=True)
        self.assertEqual(self.browser(other).get(reverse('agent:mcp_sessions'), secure=True).json()['sessions'], [])
        self.assertEqual(self.browser(other).get(reverse('agent:mcp_session', args=[session.pk]),
                                                 secure=True).status_code, 404)
        self.assertEqual(self.browser(other).get(reverse('platform:connected_app_session', args=[session.pk]),
                                                 secure=True).status_code, 404)

    def test_undo_from_a_session_card(self):
        item = ScheduledItem.objects.create(event=self.event, name='Late set', start_time=self.event.start_time)
        out = service.call(self.principal, 'delete_schedule_item', {'event_id': self.event.pk, 'item_id': item.pk})
        self.assertFalse(out['is_error'], out['text'])
        self.assertFalse(ScheduledItem.objects.filter(pk=item.pk).exists())
        session = McpSession.objects.get()
        browser = self.browser()
        [call] = browser.get(reverse('agent:mcp_session', args=[session.pk]), secure=True).json()['calls']
        self.assertEqual((call['kind'], call['outcome'], call['undo']['state']), ('write', 'ok', 'available'))
        undone = browser.post(reverse('console:undo', args=[call['undo']['id']]), HTTP_ACCEPT='application/json',
                              secure=True)
        self.assertIn(undone.status_code, (200, 302))
        self.assertTrue(ScheduledItem.objects.filter(name='Late set').exists())
        [call] = browser.get(reverse('agent:mcp_session', args=[session.pk]), secure=True).json()['calls']
        self.assertEqual(call['undo']['state'], 'used')


class ConnectedAppsTests(HistoryTestCase):
    def test_activity_is_grouped_by_session(self):
        service.call(self.principal, 'list_events', {})
        service.call(self.principal, 'show_event_overview', {'event_id': self.event.pk})
        session = McpSession.objects.get()
        page = self.browser().get(reverse('platform:connected_apps'), secure=True)
        self.assertContains(page, 'Recent sessions')
        self.assertContains(page, reverse('platform:connected_app_session', args=[session.pk]))
        self.assertContains(page, 'Prairie Fest')
        detail = self.browser().get(reverse('platform:connected_app_session', args=[session.pk]), secure=True)
        self.assertContains(detail, 'What Claude did in Attnd')
        self.assertContains(detail, 'Show event overview')
        self.assertContains(detail, f'?mcp={session.pk}')  # own: open it in the chat

    def test_admins_see_everyones_others_their_own(self):
        service.call(self.principal, 'list_events', {})
        session = McpSession.objects.get()
        admin = User.objects.create_superuser('boss', 'boss@example.com', 'pw-long-enough-5')
        page = self.browser(admin).get(reverse('platform:connected_apps'), secure=True)
        self.assertContains(page, reverse('platform:connected_app_session', args=[session.pk]))
        detail = self.browser(admin).get(reverse('platform:connected_app_session', args=[session.pk]), secure=True)
        self.assertContains(detail, 'staff@example.com')
        self.assertNotContains(detail, f'?mcp={session.pk}')  # not theirs: no Undo from the chat
        other = User.objects.create_user('s3', 's3@example.com', 'pw-long-enough-6', is_staff=True)
        page = self.browser(other).get(reverse('platform:connected_apps'), secure=True)
        self.assertNotContains(page, reverse('platform:connected_app_session', args=[session.pk]))
