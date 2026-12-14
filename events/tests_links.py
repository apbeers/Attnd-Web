"""API-036: links for everyone involved (places, performers, the organizer and sponsors), link taps, and API-037's open
context on answer reports."""
import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from diagnostics.models import AnswerReport
from events import context as ctx
from events import usage
from events.models import Event, Location, Notification, ScheduledItem, UsageCount

KEY = 'links-test-key'


class LinkShapeTests(TestCase):
    def test_kind_comes_from_the_host(self):
        self.assertEqual(ctx.link_kind('https://www.instagram.com/prairielights/'), 'instagram')
        self.assertEqual(ctx.link_kind('https://m.facebook.com/fwfair'), 'facebook')
        self.assertEqual(ctx.link_kind('https://twitter.com/x'), 'x')
        self.assertEqual(ctx.link_kind('https://prairielights.bandcamp.com/'), 'bandcamp')
        self.assertEqual(ctx.link_kind('https://www.eventbrite.com/e/123'), 'tickets')
        self.assertEqual(ctx.link_kind('https://notinstagram.com/a'), 'website')
        self.assertEqual(ctx.link_kind('https://prairielights.com'), 'website')

    def test_performer_links_and_involved_are_normalised_and_kinds_only_in_the_bundle(self):
        raw = {'performers': [{'name': 'Prairie Lights', 'links': [
            {'url': 'https://instagram.com/prairielights'}, {'title': 'x', 'url': 'http://insecure.example'},
            {'title': 'Site', 'url': 'https://prairielights.com'}]}]}
        stored = ctx.normalize(ctx.ITEM, raw)
        self.assertEqual(stored['performers'][0]['links'], [
            {'title': 'Instagram', 'url': 'https://instagram.com/prairielights'},
            {'title': 'Site', 'url': 'https://prairielights.com'}])
        sent = ctx.for_bundle(ctx.ITEM, raw)
        self.assertEqual([link['kind'] for link in sent['performers'][0]['links']], ['instagram', 'website'])
        event = ctx.for_bundle(ctx.EVENT, {'involved': [
            {'name': 'Near Southside, Inc.', 'role': 'Organizer', 'links': [{'url': 'https://nearsouthsidefw.org'}]},
            {'name': 'PNC Bank', 'role': 'presenting sponsor', 'note': 'Presenting sponsor'},
            {'name': 'pnc bank', 'role': 'sponsor'}, {'role': 'sponsor'}]})
        self.assertEqual(event['involved'], [
            {'name': 'Near Southside, Inc.', 'role': 'organizer',
             'links': [{'title': 'nearsouthsidefw.org', 'url': 'https://nearsouthsidefw.org', 'kind': 'website'}]},
            {'name': 'PNC Bank', 'role': 'other', 'note': 'Presenting sponsor'}])


class ConsoleLinksFormTests(TestCase):
    def test_performer_links_and_involved_lines(self):
        from console.forms import assistant_context as F
        rows = F.parse_performers('Prairie Lights | folk | Fort Worth trio | https://instagram.com/pl | '
                                  'https://prairielights.com')
        self.assertEqual(rows[0]['bio'], 'Fort Worth trio')
        self.assertEqual([link['url'] for link in rows[0]['links']],
                         ['https://instagram.com/pl', 'https://prairielights.com'])
        self.assertEqual(F.parse_performers('Solo | jazz | bio')[0]['links'], [])
        people = F.parse_involved('organizer | Near Southside, Inc. | https://nearsouthsidefw.org\n'
                                  'sponsor | PNC Bank | Presenting sponsor | https://pnc.com')
        self.assertEqual(people[1], {'role': 'sponsor', 'name': 'PNC Bank', 'note': 'Presenting sponsor',
                                     'links': [{'title': '', 'url': 'https://pnc.com'}]})
        with self.assertRaises(F.forms.ValidationError):
            F.parse_involved('boss | Someone')
        normalised = ctx.normalize(ctx.ITEM, {'performers': rows})
        text = F.to_text('performers', normalised['performers'])
        self.assertEqual(text, 'Prairie Lights | folk | Fort Worth trio | https://instagram.com/pl | '
                               'https://prairielights.com')
        self.assertEqual(F.to_text('involved', ctx.normalize(ctx.EVENT, {'involved': people})['involved']),
                         'organizer | Near Southside, Inc. | https://nearsouthsidefw.org\n'
                         'sponsor | PNC Bank | Presenting sponsor | https://pnc.com')


@override_settings(API_KEY=KEY, STATIC_API_KEY_ENABLED=True)
class LinkTapTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('org', 'org@example.com', 'pw-long-enough-1')
        start = timezone.now() - timedelta(hours=1)
        self.event = Event.objects.create(
            name='Third Thursday', event_code='TTLINK', start_time=start, end_time=start + timedelta(hours=4),
            timezone='America/Chicago', status=Event.STATUS_PUBLISHED, user=self.user,
            context={'links': [{'title': 'Tickets', 'url': 'https://www.eventbrite.com/e/1'}],
                     'involved': [{'name': 'Near Southside, Inc.', 'role': 'organizer',
                                   'links': [{'url': 'https://www.instagram.com/nearsouthside/'}]}]})
        self.gallery = Location.objects.create(event=self.event, name='Gallery 440', website='https://gallery440.com',
                                               context={'links': [{'url': 'https://instagram.com/gallery440'}]})
        self.hidden = Location.objects.create(event=self.event, name='Back room', hidden=True,
                                              website='https://hidden.example')
        self.set = ScheduledItem.objects.create(
            event=self.event, name='Live set', start_time=start, location=self.gallery,
            context={'performers': [{'name': 'Enchanted Cottage',
                                     'links': [{'url': 'https://enchantedcottage.bandcamp.com'}]}]})
        self.other = Event.objects.create(name='Other', event_code='OTHERL', start_time=start,
                                          status=Event.STATUS_PUBLISHED)
        self.foreign = Location.objects.create(event=self.other, name='Elsewhere', website='https://elsewhere.example')

    def post(self, entries):
        return Client().post(f'/api/v2/events/{self.event.id}/usage/', json.dumps({'platform': 'ios', 'events': entries}),
                             content_type='application/json', secure=True, HTTP_AUTHORIZATION=f'Bearer {KEY}')

    def test_every_link_the_bundle_shows_can_be_tapped(self):
        links = usage.event_links(self.event)
        self.assertEqual({(v['owner'], v['kind']) for v in links.values()}, {
            ('Third Thursday', 'tickets'), ('Near Southside, Inc.', 'instagram'), ('Gallery 440', 'website'),
            ('Gallery 440', 'instagram'), ('Enchanted Cottage', 'bandcamp')})
        self.assertIn(f'l{self.gallery.pk}.{usage.url_hash("https://gallery440.com")}', links)
        self.assertIn(f's{self.set.pk}.{usage.url_hash("https://enchantedcottage.bandcamp.com")}', links)
        self.assertIn(f'e.{usage.url_hash("https://www.instagram.com/nearsouthside/")}', links)

    def test_taps_are_counted_logged_and_foreign_ones_dropped(self):
        band = usage.link_detail(f's{self.set.pk}', 'https://enchantedcottage.bandcamp.com')
        org = usage.link_detail('e', 'https://www.instagram.com/nearsouthside/')
        with mock.patch('diagnostics.log.info') as log_info:
            resp = self.post([
                {'name': 'link_tap', 'detail': band, 'count': 2}, {'name': 'link_tap', 'detail': org},
                {'name': 'link_tap', 'detail': band.upper()},  # case-insensitive like every detail
                {'name': 'link_tap', 'detail': usage.link_detail(f'l{self.foreign.pk}', 'https://elsewhere.example')},
                {'name': 'link_tap', 'detail': usage.link_detail(f'l{self.hidden.pk}', 'https://hidden.example')},
                {'name': 'link_tap', 'detail': f's{self.set.pk}.deadbeef'}, {'name': 'link_tap'},
                {'name': 'link_tap', 'detail': 'https://enchantedcottage.bandcamp.com'}])
        self.assertEqual(resp.json()['accepted'], 3)
        counts = dict(UsageCount.objects.filter(event=self.event, metric='link_tap').values_list('detail', 'count'))
        self.assertEqual(counts, {band: 3, org: 1})
        logged = {c.kwargs['kind']: c.kwargs for c in log_info.call_args_list if c.args[0] == 'usage.link_tap'}
        self.assertEqual(logged['bandcamp']['count'], 3)
        self.assertEqual(logged['bandcamp']['host'], 'enchantedcottage.bandcamp.com')
        self.assertEqual(logged['instagram']['target'], 'event')
        self.assertNotIn('device_id', logged['bandcamp'])
        self.assertEqual(UsageCount.objects.filter(event=self.other).count(), 0)

    def test_the_organizer_sees_taps_on_the_usage_page_and_metrics(self):
        from events.usage_summary import event_usage
        band = usage.link_detail(f's{self.set.pk}', 'https://enchantedcottage.bandcamp.com')
        site = usage.link_detail(f'l{self.gallery.pk}', 'https://gallery440.com')
        usage.record(self.event, 'link_tap', detail=band, platform='ios', count=4)
        usage.record(self.event, 'link_tap', detail=site, platform='android', count=1)
        u = event_usage(self.event, timezone.get_current_timezone())
        self.assertEqual(u['link_taps']['total'], 5)
        self.assertEqual(u['link_taps']['owners'], [{'name': 'Enchanted Cottage', 'count': 4},
                                                    {'name': 'Gallery 440', 'count': 1}])
        self.assertEqual(u['link_taps']['links'][0]['kind'], 'Bandcamp')
        self.assertIsNotNone(u['link_taps']['chart'])
        self.client.force_login(self.user)
        page = self.client.get(reverse('console:usage', args=[self.event.pk]), secure=True)
        self.assertContains(page, 'Link taps')
        self.assertContains(page, 'Enchanted Cottage')


@override_settings(API_KEY=KEY, STATIC_API_KEY_ENABLED=True)
class OpenContextTests(TestCase):
    """API-037: what the attendee had open, on a reported answer."""

    def setUp(self):
        cache.clear()
        start = timezone.now()
        self.event = Event.objects.create(name='River Fest', event_code='RIVCTX', start_time=start,
                                          timezone='America/Chicago', status=Event.STATUS_PUBLISHED)
        self.place = Location.objects.create(event=self.event, name='Main Stage')
        self.item = ScheduledItem.objects.create(event=self.event, name='Juniper Lane', start_time=start,
                                                 location=self.place)
        self.update = Notification.objects.create(event=self.event, title='Gates open', body='Now',
                                                  send_time=start, sent=True)
        other = Event.objects.create(name='Other', event_code='OTHCTX', start_time=start,
                                     status=Event.STATUS_PUBLISHED)
        self.foreign = ScheduledItem.objects.create(event=other, name='Elsewhere', start_time=start)

    def report(self, context):
        with mock.patch('diagnostics.answer_reports.alert'):
            resp = Client().post(f'/api/v2/events/{self.event.id}/assistant/reports/',
                                 json.dumps({'answer': 'It starts at 7.', 'question': 'when does it start',
                                             'context': context}),
                                 content_type='application/json', secure=True, HTTP_AUTHORIZATION=f'Bearer {KEY}')
        self.assertEqual(resp.status_code, 200, resp.content)
        return AnswerReport.objects.order_by('-pk').first().context

    def test_the_open_item_is_kept_and_named_by_the_server(self):
        self.assertEqual(self.report({'type': 'schedule_item', 'id': self.item.pk, 'tab': 'schedule',
                                      'name': 'spoofed'}),
                         {'type': 'schedule_item', 'id': self.item.pk, 'name': 'Juniper Lane', 'tab': 'schedule'})
        self.assertEqual(self.report({'type': 'location', 'id': str(self.place.pk)})['name'], 'Main Stage')
        self.assertEqual(self.report({'type': 'update', 'id': self.update.pk})['name'], 'Gates open')
        self.assertEqual(self.report({'type': 'tab', 'tab': 'map'}), {'type': 'tab', 'tab': 'map'})

    def test_anything_else_is_dropped_never_refused(self):
        for bad in ({'type': 'schedule_item', 'id': self.foreign.pk}, {'type': 'schedule_item', 'id': 999999},
                    {'type': 'schedule_item'}, {'type': 'location', 'id': True}, {'type': 'tab', 'tab': 'settings'},
                    {'type': 'ticket', 'id': 1}, 'schedule_item', None, [1]):
            self.assertEqual(self.report(bad), {}, bad)
        self.item.hidden = True
        self.item.save()
        self.assertEqual(self.report({'type': 'schedule_item', 'id': self.item.pk}), {})

    def test_staff_see_where_the_chat_was_opened(self):
        from diagnostics.answer_reports import describe
        self.assertEqual(describe({'type': 'schedule_item', 'id': 7, 'name': 'Juniper Lane', 'tab': 'schedule'}),
                         'Schedule item “Juniper Lane” (7), from the schedule tab')
        self.assertEqual(describe({}), '')
        from django.contrib.auth.models import Group

        from attnd.permissions import STAFF_GROUP, sync_roles
        from console.testing import TwoFactorClient
        sync_roles()
        staff = User.objects.create_user('staff', 'staff@attnd.app', 'pw', is_staff=True)
        staff.groups.add(Group.objects.get(name=STAFF_GROUP))
        self.report({'type': 'schedule_item', 'id': self.item.pk})
        report = AnswerReport.objects.order_by('-pk').first()
        client = TwoFactorClient()
        client.force_login(staff)
        page = client.get(reverse('diagnostics:answer_report', args=[report.pk]), secure=True)
        self.assertContains(page, 'Chat opened from: Schedule item “Juniper Lane”')
