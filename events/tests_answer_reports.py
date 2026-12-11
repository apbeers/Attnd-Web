"""API-033: "Report this answer" for Ask Attnd (`POST events/<id>/assistant/reports/`) and the staff pages."""
import json
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from diagnostics.models import AnswerReport
from events.models import Event

KEY = 'answer-report-key'
CI_KEY = 'ci-key-for-tests-0123456789abcdefghijklmn'


@override_settings(API_KEY=KEY, CI_API_KEYS=[CI_KEY], STATIC_API_KEY_ENABLED=True)
class AnswerReportApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.event = Event.objects.create(name='River Fest', event_code='RIVRF', start_time=timezone.now(),
                                          timezone='America/Chicago', status=Event.STATUS_PUBLISHED)
        self.client = Client()

    def post(self, body, event_id=None, key=KEY, raw=None):
        return self.client.post(f'/api/v2/events/{event_id or self.event.id}/assistant/reports/',
                                raw if raw is not None else json.dumps(body), content_type='application/json',
                                secure=True, HTTP_AUTHORIZATION=f'Bearer {key}')

    def body(self, **extra):
        return {'answer': 'Taco Row is at the north gate.', 'question': 'where are the tacos', 'reason': 'wrong',
                'note': 'It is by the stage', 'device_id': 'dev-1', 'platform': 'ios', 'app_version': '2.0.190',
                **extra}

    def test_a_report_is_stored_with_every_field(self):
        with mock.patch('diagnostics.answer_reports.alert') as alert:
            resp = self.post(self.body())
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json(), {'status': 'ok'})
        report = AnswerReport.objects.get()
        self.assertEqual((report.event_id, report.event_name, report.reason, report.platform, report.app_version,
                          report.device_id, report.question, report.note, report.status),
                         (self.event.id, 'River Fest', 'wrong', 'ios', '2.0.190', 'dev-1', 'where are the tacos',
                          'It is by the stage', AnswerReport.NEW))
        alert.assert_called_once_with(report)

    def test_lenient_fields_and_caps(self):
        with mock.patch('diagnostics.answer_reports.alert'):
            self.post({'answer': 'x' * 20000, 'question': 'q' * 5000, 'note': 'n' * 3000, 'reason': 'Spam',
                       'platform': 'web', 'extra': {'ignored': True}})
            self.post({'answer': 'ok', 'reason': 'HARMFUL'})
            self.post({'answer': 'ok', 'reason': 7, 'question': None})
        first, second, third = AnswerReport.objects.order_by('pk')
        self.assertEqual((len(first.answer), len(first.question), len(first.note)), (8000, 2000, 1000))
        self.assertEqual((first.reason, first.platform), ('other', ''))
        self.assertEqual(second.reason, 'harmful')
        self.assertEqual((third.reason, third.question), ('', ''))

    def test_refusals(self):
        self.assertEqual(self.post({'question': 'no answer'}).status_code, 400)
        self.assertEqual(self.post({'answer': '   '}).status_code, 400)
        self.assertEqual(self.post(None, raw='not json').status_code, 400)
        self.assertEqual(self.post(self.body(), event_id=999999).status_code, 404)
        self.assertEqual(self.post(self.body(), key='wrong').status_code, 401)
        draft = Event.objects.create(name='Draft', event_code='DRAFT1', start_time=timezone.now(),
                                     status=Event.STATUS_DRAFT)
        self.assertEqual(self.post(self.body(), event_id=draft.id).status_code, 404)
        self.assertFalse(AnswerReport.objects.exists())

    @override_settings(RATE_LIMITS={'answer_report_ip': (100, 3600), 'answer_report_device': (2, 3600)})
    def test_rate_limited_per_device(self):
        with mock.patch('diagnostics.answer_reports.alert'):
            codes = [self.post(self.body()).status_code for _ in range(3)]
            other = self.post(self.body(device_id='dev-2')).status_code
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(other, 200)
        self.assertEqual(AnswerReport.objects.count(), 3)

    @override_settings(RATE_LIMITS={'answer_report_ip': (2, 3600), 'answer_report_device': (100, 3600)})
    def test_rate_limited_per_network(self):
        with mock.patch('diagnostics.answer_reports.alert'):
            codes = [self.post(self.body(device_id=f'd{i}')).status_code for i in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        resp = self.post(self.body())
        self.assertEqual(resp['Retry-After'], '3600')

    def test_ci_key_and_ci_devices_store_nothing(self):
        from django.core.management import call_command
        from io import StringIO
        call_command('load_demo_event', '--devices', '0', stdout=StringIO())
        demo = Event.objects.get(event_code='DEMO')
        self.assertEqual(self.post(self.body(), event_id=demo.id, key=CI_KEY).status_code, 200)
        self.assertEqual(self.post(self.body(), key=CI_KEY).status_code, 404)  # CI keys: DEMO only
        self.assertEqual(self.post(self.body(device_id='ci-web-1')).status_code, 200)
        self.assertFalse(AnswerReport.objects.exists())


class AnswerReportStaffPageTests(TestCase):
    def setUp(self):
        from attnd.permissions import STAFF_GROUP, sync_roles
        from django.contrib.auth.models import Group
        from console.testing import TwoFactorClient
        sync_roles()
        self.staff = User.objects.create_user('staff', 'staff@attnd.app', 'pw', is_staff=True)
        self.staff.groups.add(Group.objects.get(name=STAFF_GROUP))
        self.organizer = User.objects.create_user('org', 'org@riverfest.org', 'pw')
        self.report = AnswerReport.objects.create(event_id=1, event_name='River Fest', answer='A <b>bold</b> answer',
                                                  question='Where?', reason='harmful', note='bad')
        self.client = TwoFactorClient()

    def test_staff_list_review_and_reopen(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('diagnostics:answer_reports'), secure=True)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'River Fest')
        self.assertNotContains(page, '<b>bold</b>')  # app text is escaped
        detail = self.client.get(reverse('diagnostics:answer_report', args=[self.report.pk]), secure=True)
        self.assertContains(detail, 'Mark reviewed')
        self.client.post(reverse('diagnostics:answer_report', args=[self.report.pk]), {'action': 'reviewed'},
                         secure=True)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, AnswerReport.REVIEWED)
        self.assertIsNotNone(self.report.reviewed_at)
        self.assertNotContains(self.client.get(reverse('diagnostics:answer_reports'), secure=True), 'River Fest')
        self.assertContains(self.client.get(reverse('diagnostics:answer_reports') + '?status=all', secure=True),
                            'River Fest')
        self.client.post(reverse('diagnostics:answer_report', args=[self.report.pk]), {'action': 'new'}, secure=True)
        self.report.refresh_from_db()
        self.assertEqual((self.report.status, self.report.reviewed_at), (AnswerReport.NEW, None))

    def test_organizers_get_404(self):
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(reverse('diagnostics:answer_reports'), secure=True).status_code, 404)
        self.assertEqual(self.client.get(reverse('diagnostics:answer_report', args=[self.report.pk]),
                                         secure=True).status_code, 404)

    def test_purged_after_180_days(self):
        from datetime import timedelta

        from diagnostics import purge
        AnswerReport.objects.filter(pk=self.report.pk).update(received_at=timezone.now() - timedelta(days=181))
        fresh = AnswerReport.objects.create(answer='fresh')
        self.assertEqual(purge.purge()['answer_reports'], 1)
        self.assertEqual(list(AnswerReport.objects.values_list('pk', flat=True)), [fresh.pk])
