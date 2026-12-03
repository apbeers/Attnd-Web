"""Chat and MCP history kept 90 days after their last activity (agent/retention.py; owner, Dec 2, 2026)."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from agent import retention
from agent.models import (AgentAttachment, AgentRun, AgentStep, AgentUsage, ChangeProposal, McpCall, McpSession,
                          SupportMessage)
from console.models import ConsolePreference, HistoryRecord
from credit.models import AiSpend
from diagnostics import log
from events.models import Event


def ago(days):
    return timezone.now() - timedelta(days=days)


class RetentionTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ana', 'ana@example.com', 'pw')

    def run_at(self, days, thread='', steps=1, **fields):
        when = ago(days)
        run = AgentRun.objects.create(user=self.user, goal='Rename the stage', thread=thread, created_at=when,
                                      finished_at=when, status=AgentRun.DONE, **fields)
        for seq in range(steps):
            AgentStep.objects.create(run=run, seq=seq, tool='edit_location', created_at=when)
        return run

    def session_at(self, days, run=None):
        session = McpSession.objects.create(user=self.user, grant_id=1, client='Claude', started_at=ago(days),
                                            last_at=ago(days), calls=1)
        McpCall.objects.create(session=session, tool='list_events', run=run, created_at=ago(days))
        return session


class ChatHistoryTests(RetentionTestCase):
    def test_old_runs_go_with_their_steps_proposals_and_files_and_new_ones_stay(self):
        old = self.run_at(91, steps=3)
        new = self.run_at(89)
        event = Event.objects.create(name='Prairie Fest', event_code='PRAIRIE', user=self.user,
                                     start_time=timezone.now())
        ChangeProposal.objects.create(run=old, event=event, title='Move sets')
        AgentAttachment.objects.create(user=self.user, run=old, name='flyer.pdf', content_type='application/pdf',
                                       size=3, data=b'pdf')
        AgentStep.objects.create(run=old, seq=9, kind=AgentStep.KIND_BUTTON, created_at=ago(91),
                                 confirm_state=AgentStep.CONFIRM_PENDING)
        result = retention.purge()
        self.assertEqual(result, {'runs': 1, 'steps': 4, 'attachments': 1})
        self.assertEqual(list(AgentRun.objects.values_list('pk', flat=True)), [new.pk])
        self.assertEqual(AgentStep.objects.count(), 1)
        self.assertFalse(ChangeProposal.objects.exists())
        self.assertFalse(AgentAttachment.objects.exists())

    def test_any_recent_activity_keeps_a_run(self):
        late_step = self.run_at(120)
        AgentStep.objects.create(run=late_step, seq=5, created_at=ago(10))
        finished = self.run_at(120)
        AgentRun.objects.filter(pk=finished.pk).update(finished_at=ago(5))
        rated = self.run_at(120, feedback=1, feedback_at=ago(1))
        self.assertEqual(retention.purge(), {})
        self.assertEqual(AgentRun.objects.count(), 3)
        self.assertTrue(rated.pk)

    def test_a_conversation_with_recent_activity_is_kept_whole(self):
        first = self.run_at(200, thread='a' * 32)
        self.run_at(3, thread='a' * 32)
        other = self.run_at(200, thread='b' * 32)
        loose = self.run_at(200)  # no thread: on its own
        self.assertEqual(retention.purge(), {'runs': 2, 'steps': 2})
        self.assertTrue(AgentRun.objects.filter(pk=first.pk).exists())
        self.assertFalse(AgentRun.objects.filter(pk__in=[other.pk, loose.pk]).exists())

    def test_another_persons_thread_does_not_keep_it(self):
        self.run_at(200, thread='a' * 32)
        bea = User.objects.create_user('bea', 'bea@example.com', 'pw')
        AgentRun.objects.create(user=bea, goal='Hi', thread='a' * 32)
        self.assertEqual(retention.purge()['runs'], 1)

    def test_files_that_never_reached_a_run_go_after_90_days(self):
        AgentAttachment.objects.create(user=self.user, name='old.png', content_type='image/png', size=1, data=b'x',
                                       created_at=ago(91))
        AgentAttachment.objects.create(user=self.user, name='new.png', content_type='image/png', size=1, data=b'x')
        self.assertEqual(retention.purge(), {'attachments': 1})
        self.assertEqual(AgentAttachment.objects.get().name, 'new.png')

    def test_notes_ledger_history_and_support_messages_stay_with_the_run_link_nulled(self):
        old = self.run_at(91)
        ConsolePreference.remember(self.user, 'Always call it Main Stage')
        usage = AgentUsage.objects.create(user=self.user, run=old, provider='anthropic', model='m',
                                          cost_usd=Decimal('0.12'))
        AiSpend.objects.create(user=self.user, feature='agent', cost_usd=Decimal('0.12'), created_at=ago(91))
        message = SupportMessage.objects.create(user=self.user, email='ana@example.com', message='Help', run=old)
        entry = LogEntry.objects.create(user=self.user, object_repr='Main Stage', action_flag=ADDITION,
                                        action_time=ago(91))
        HistoryRecord.objects.create(log_entry=entry, via=HistoryRecord.VIA_AGENT)
        self.assertEqual(retention.purge()['runs'], 1)
        self.assertEqual([n['text'] for n in ConsolePreference.notes_for(self.user)], ['Always call it Main Stage'])
        usage.refresh_from_db()
        message.refresh_from_db()
        self.assertIsNone(usage.run_id)
        self.assertIsNone(message.run_id)
        self.assertEqual(AiSpend.objects.count(), 1)
        self.assertEqual(HistoryRecord.objects.count(), 1)

    @override_settings(CHAT_HISTORY_DAYS=30)
    def test_the_days_are_one_setting(self):
        self.run_at(31)
        self.assertEqual(retention.purge()['runs'], 1)


class McpHistoryTests(RetentionTestCase):
    def test_old_sessions_go_with_their_calls_and_the_runs_of_their_writes(self):
        write = self.run_at(95, source=AgentRun.SOURCE_MCP, client='Claude')
        self.session_at(95, run=write)
        kept = self.session_at(10)
        self.assertEqual(retention.purge(), {'runs': 1, 'steps': 1, 'sessions': 1, 'calls': 1})
        self.assertEqual(list(McpSession.objects.values_list('pk', flat=True)), [kept.pk])
        self.assertFalse(AgentRun.objects.exists())

    def test_a_run_a_kept_session_points_at_stays(self):
        write = self.run_at(95, source=AgentRun.SOURCE_MCP)
        self.session_at(10, run=write)  # a long session: its first call is older than the cutoff
        self.assertEqual(retention.purge(), {})
        self.assertTrue(AgentRun.objects.filter(pk=write.pk).exists())


class BatchingTests(RetentionTestCase):
    def test_deletes_in_batches_and_stops_at_the_cap(self):
        for _ in range(5):
            self.run_at(100, steps=0)
            self.session_at(100)
        with mock.patch('agent.retention.log.info') as info:
            self.assertEqual(retention.purge(batch=2, max_batches=2), {'runs': 4, 'sessions': 4, 'calls': 4})
        fields = info.call_args.kwargs
        self.assertEqual(info.call_args.args[0], 'task.scheduler.history_purge')
        self.assertEqual((fields['runs'], fields['sessions'], fields['days'], fields['more']), (4, 4, 90, True))
        with mock.patch('agent.retention.log.info') as info:
            self.assertEqual(retention.purge(batch=2, max_batches=2), {'runs': 1, 'sessions': 1, 'calls': 1})
        self.assertFalse(info.call_args.kwargs['more'])
        self.assertFalse(AgentRun.objects.exists() or McpSession.objects.exists())

    def test_nothing_to_delete_logs_nothing(self):
        self.run_at(1)
        with mock.patch('agent.retention.log.info') as info:
            self.assertEqual(retention.purge(), {})
        info.assert_not_called()

    def test_counts_match_what_a_purge_deletes(self):
        self.run_at(100, steps=2)
        self.session_at(100)
        self.run_at(1)
        expected = retention.counts()
        self.assertEqual(expected, {'runs': 1, 'steps': 2, 'attachments': 0, 'sessions': 1, 'calls': 1})
        result = retention.purge()
        self.assertEqual({k: v for k, v in expected.items() if v}, result)

    def test_the_summary_record_matches_the_catalogue(self):
        self.run_at(100)
        with mock.patch('agent.retention.log.info', wraps=log.info) as info:
            retention.purge()
        record = log.build(info.call_args.args[0], fields=info.call_args.kwargs)
        self.assertEqual(record['cat'], 'task')
        self.assertNotIn('flags', record)  # no missing or unknown fields


class CopyTests(TestCase):
    @override_settings(CHAT_HISTORY_DAYS=45)
    def test_the_sentence_follows_the_setting(self):
        from console.templatetags.console_tags import history_kept
        self.assertEqual(history_kept(),
                         'Kept for 45 days; Ask Attnd’s notes about how you work stay until you remove them.')
