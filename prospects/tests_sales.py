"""Sales tools for the sales agent (owner, Nov 30, 2026): pitch address line, follow-ups, "the organizer looked",
handover, funnel, recap drafts, organizations and the sales playbook. Over MCP (the way Claude uses them) and the
console views."""

from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from console.testing import TwoFactorClient
from events.models import Event, EventInvite, Location
from mcp_server import grants, service
from mcp_server import testing as mcp_testing
from mcp_server.tests import McpTestCase
from prospects import followups
from prospects.models import PitchDraft, Prospect, ProspectContact, RecapDraft


class SalesBase(McpTestCase):
    def setUp(self):
        super().setUp()
        self.principal = grants.principal(self.connect()['access_token'])
        self.event.testing_only = True
        self.event.status = Event.STATUS_PUBLISHED
        self.event.save()
        self.prospect = Prospect.objects.create(name='Riverside Fest', organizer='River Org', event=self.event,
                                                status=Prospect.TEST_EVENT, urls=['https://river.example/'])
        self.contact = ProspectContact.objects.create(prospect=self.prospect, name='Sam Lee', email='sam@river.example',
                                                      source_url='https://river.example/team')

    def call(self, name, args=None, ok=True):
        out = mcp_testing.call(self.principal, name, args or {})
        if ok:
            self.assertFalse(out['is_error'], out['text'])
        return out

    def staff_client(self):
        client = TwoFactorClient()
        client.force_login(self.staff)
        return client


class PitchAddressTests(SalesBase):
    def test_no_address_line_unless_legal_address_is_set(self):
        with override_settings(LEGAL_ADDRESS=''):
            body = self.call('draft_prospect_pitch', {'pk': self.prospect.pk})
            draft = PitchDraft.objects.get()
        self.assertNotIn('mailing address', draft.body.lower())
        self.assertNotIn('[', draft.body)  # no placeholder of any kind
        for needed in ('promotional message', 'unsubscribe', 'I found your address at https://river.example/team'):
            self.assertIn(needed, draft.body)
        self.assertIn('log_pitch', body['text'])
        with override_settings(LEGAL_ADDRESS='PO Box 1, Fort Worth, TX 76102'):
            self.call('draft_prospect_pitch', {'pk': self.prospect.pk})
        self.assertIn('PO Box 1, Fort Worth, TX 76102', PitchDraft.objects.first().body)

    def test_do_not_contact_is_still_refused(self):
        self.contact.do_not_contact = True
        self.contact.save()
        out = self.call('draft_prospect_pitch', {'pk': self.prospect.pk})
        self.assertIn('do not contact', out['text'])
        self.assertFalse(PitchDraft.objects.exists())


class FollowUpTests(SalesBase):
    def pitch(self):
        return PitchDraft.objects.create(prospect=self.prospect, to='sam@river.example', subject='s', body='b')

    def test_log_pitch_sets_and_clears_the_follow_up(self):
        first = self.pitch()
        self.call('log_pitch', {'pitch_id': first.pk, 'status': 'sent', 'date': '2026-11-20'})
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.next_follow_up.isoformat(), '2026-11-24')  # + 4 days
        second = self.pitch()
        self.call('log_pitch', {'pitch_id': second.pk, 'status': 'sent', 'date': '2026-11-25'})
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.next_follow_up.isoformat(), '2026-12-05')  # + 10 after a second
        self.call('log_pitch', {'pitch_id': self.pitch().pk, 'status': 'sent', 'date': '2026-12-06'})
        self.prospect.refresh_from_db()
        self.assertIsNone(self.prospect.next_follow_up)  # none after a third
        PitchDraft.objects.filter(pk=first.pk).update(status='draft')
        self.call('log_pitch', {'pitch_id': second.pk, 'status': 'sent', 'date': '2026-11-25'})
        self.prospect.refresh_from_db()
        self.assertIsNotNone(self.prospect.next_follow_up)
        self.call('log_pitch', {'pitch_id': second.pk, 'status': 'replied'})
        self.prospect.refresh_from_db()
        self.assertIsNone(self.prospect.next_follow_up)

    def test_declined_bounced_and_do_not_contact_clear_it(self):
        for status in ('declined', 'bounced'):
            draft = self.pitch()
            self.call('log_pitch', {'pitch_id': draft.pk, 'status': 'sent'})
            self.prospect.refresh_from_db()
            self.assertIsNotNone(self.prospect.next_follow_up)
            self.call('log_pitch', {'pitch_id': draft.pk, 'status': status})
            self.prospect.refresh_from_db()
            self.assertIsNone(self.prospect.next_follow_up, status)
            PitchDraft.objects.all().delete()
        self.call('log_pitch', {'pitch_id': self.pitch().pk, 'status': 'sent'})
        self.call('mark_email_do_not_contact', {'email': 'SAM@river.example'})
        self.prospect.refresh_from_db()
        self.assertIsNone(self.prospect.next_follow_up)

    def test_set_by_hand_and_listed_when_due(self):
        today = followups.today()
        self.call('set_prospect_follow_up', {'pk': self.prospect.pk, 'date': (today - timedelta(days=2)).isoformat(),
                                             'note': 'Call about the vendor map'})
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.follow_up_note, 'Call about the vendor map')
        later = Prospect.objects.create(name='Later Fest', next_follow_up=today + timedelta(days=3))
        due = self.call('prospect_follow_ups')['structured']
        self.assertEqual([p['pk'] for p in due['due']], [self.prospect.pk])
        self.assertEqual(due['due'][0]['days_overdue'], 2)
        self.assertNotIn(later.pk, [p['pk'] for p in self.call('list_prospects', {'due': True})['structured']['prospects']])
        self.assertEqual(self.call('whats_new')['structured']['follow_ups_due'][0]['pk'], self.prospect.pk)
        self.call('set_prospect_follow_up', {'pk': self.prospect.pk, 'date': ''})
        self.prospect.refresh_from_db()
        self.assertEqual((self.prospect.next_follow_up, self.prospect.follow_up_note), (None, ''))
        self.assertIn('Follow-up cleared', self.prospect.activity.first().text)

    def test_a_bad_date_is_refused(self):
        out = self.call('set_prospect_follow_up', {'pk': self.prospect.pk, 'date': 'next tuesday'}, ok=False)
        self.assertIn('YYYY-MM-DD', out['text'])


class LookedTests(SalesBase):
    def test_join_page_opens_count_but_not_staff_bots_or_other_events(self):
        url = f'/join/{self.event.event_code}/'
        iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)'
        Client().get(url, HTTP_USER_AGENT=iphone, secure=True)
        Client().get(url, HTTP_USER_AGENT=iphone, secure=True)
        Client().get(url, HTTP_USER_AGENT='Slackbot-LinkExpanding', secure=True)
        Client().get(url, HTTP_USER_AGENT='attnd-ci live tests', secure=True)
        self.staff_client().get(url, HTTP_USER_AGENT=iphone, secure=True)
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.view_count, 2)
        self.assertIsNotNone(self.prospect.first_viewed_at)
        self.assertGreaterEqual(self.prospect.last_viewed_at, self.prospect.first_viewed_at)
        real = Event.objects.create(name='Real', event_code='REALEV', status=Event.STATUS_PUBLISHED,
                                    start_time=timezone.now())
        Prospect.objects.create(name='Real one', event=real)
        Client().get('/join/REALEV/', HTTP_USER_AGENT=iphone, secure=True)
        self.assertEqual(Prospect.objects.get(event=real).view_count, 0)  # not a test event: not looked up

    def test_app_joins_count_but_not_ci_or_preview_phones(self):
        from events.apis import register_device
        from prospects.looked import note_open
        register_device('dev-1', event=self.event, platform='ios', app_clip=True)
        register_device('dev-1', event=self.event, platform='ios')  # (already in it: not a new join)
        register_device('ci-1', event=self.event, platform='ios')
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.view_count, 1)
        device = register_device('dev-2', platform='ios')
        device.preview_by = self.staff
        self.assertEqual(note_open(self.event, device=device), 0)

    def test_shown_in_list_detail_and_whats_new(self):
        from prospects.looked import note_open
        note_open(self.event)
        row = self.call('list_prospects', {'q': 'riverside'})['structured']['prospects'][0]
        self.assertEqual(row['test_event_views']['count'], 1)
        feed = self.call('whats_new')['structured']
        self.assertEqual(feed['test_events_opened'][0]['text'], 'The organizer of Riverside Fest opened their test event.')
        page = self.staff_client().get(reverse('prospects:detail', args=[self.prospect.pk]), secure=True)
        self.assertContains(page, 'Opened 1×')


class HandoverTests(SalesBase):
    def test_always_asks_over_mcp(self):
        out = self.call('hand_over_test_event', {'pk': self.prospect.pk, 'email': 'sam@river.example'})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertIn('sam@river.example', out['structured']['summary'])
        self.event.refresh_from_db()
        self.assertTrue(self.event.testing_only)
        self.assertFalse(EventInvite.objects.exists())

    def test_hand_over_then_sign_up(self):
        client = self.staff_client()
        response = client.post(reverse('prospects:detail', args=[self.prospect.pk]),
                               {'action': 'handover', 'email': 'Sam@River.example'}, secure=True)
        self.assertEqual(response.status_code, 302)
        self.event.refresh_from_db()
        self.prospect.refresh_from_db()
        self.assertFalse(self.event.testing_only)
        self.assertFalse(self.event.paid)
        self.assertEqual(self.event.user, self.staff)  # until they sign up
        invite = EventInvite.objects.get(event=self.event)
        self.assertEqual((invite.email, invite.role), ('sam@river.example', 'owner'))
        self.assertEqual((self.prospect.status, self.prospect.handover_email), ('claimed', 'sam@river.example'))
        self.assertIsNone(self.prospect.handover_accepted_at)
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.event.pk), content_type__model='event').exists())
        from console.signups import is_invited
        self.assertTrue(is_invited('sam@river.example'))  # may sign up while sign-ups are closed
        sam = User.objects.create_user('sam', 'sam@river.example', 'pw-long-enough-7')
        Client().force_login(sam)  # signing in claims the invitation (console.signals)
        self.event.refresh_from_db()
        self.prospect.refresh_from_db()
        self.assertEqual(self.event.user, sam)
        self.assertFalse(EventInvite.objects.exists())
        self.assertIsNotNone(self.prospect.handover_accepted_at)
        self.assertEqual(self.call('whats_new')['structured']['handovers_accepted'][0]['email'], 'sam@river.example')

    def test_existing_account_gets_it_at_once_and_refusals(self):
        from prospects import handover
        sam = User.objects.create_user('sam', 'sam@river.example', 'pw-long-enough-7')
        moved, text = handover.hand_over(self.prospect, 'sam@river.example', self.staff)
        self.event.refresh_from_db()
        self.assertTrue(moved)
        self.assertEqual(self.event.user, sam)
        self.assertIn('free phone limit', text)
        with self.assertRaisesMessage(handover.CannotHandOver, 'already handed over'):
            handover.hand_over(self.prospect, 'sam@river.example', self.staff)
        other = Prospect.objects.create(name='Other', event=Event.objects.create(
            name='Other', event_code='OTHER1', user=self.staff, testing_only=True, start_time=timezone.now()))
        ProspectContact.objects.create(prospect=other, email='no@other.example', source_url='https://o.example/',
                                       do_not_contact=True)
        with self.assertRaisesMessage(handover.CannotHandOver, 'do-not-contact'):
            handover.hand_over(other, 'no@other.example', self.staff)
        with self.assertRaisesMessage(handover.CannotHandOver, 'email'):
            handover.hand_over(other, 'not an email', self.staff)

    def test_the_detail_card_offers_it_with_a_confirmation(self):
        page = self.staff_client().get(reverse('prospects:detail', args=[self.prospect.pk]), secure=True)
        self.assertContains(page, 'Hand over to sam@river.example')
        self.assertContains(page, 'data-confirm="Hand this event to sam@river.example')


class FunnelTests(SalesBase):
    def test_counts_and_conversion(self):
        old = Prospect.objects.create(name='Old', status='won', handed_over_at=timezone.now())
        Prospect.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=120))
        Prospect.objects.create(name='Fresh')
        PitchDraft.objects.create(prospect=self.prospect, to='sam@river.example', subject='s', body='b', status='replied')
        self.event.paid = True
        self.event.save()
        data = self.call('prospect_funnel')['structured']['windows']
        stages = {s['key']: s for s in data['last_30_days']['stages']}
        self.assertEqual([stages[k]['count'] for k in ('found', 'test_event', 'pitched', 'replied', 'handed_over',
                                                         'paid')], [2, 1, 1, 1, 0, 1])
        self.assertEqual((stages['test_event']['of_found'], stages['pitched']['of_previous']), (50, 100))
        self.assertEqual({s['key']: s['count'] for s in data['all_time']['stages']}['handed_over'], 1)
        self.assertEqual(sum(s['count'] for s in data['all_time']['statuses']), 3)

    def test_the_component_and_the_page(self):
        page = self.staff_client().get(reverse('prospects:pipeline'), secure=True)
        self.assertContains(page, 'component--prospect_funnel')
        out = self.call('show_component', {'component': 'prospect_funnel', 'items': [{}]})
        self.assertIn('Last 90 days', out['structured']['html'])
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.get(reverse('prospects:pipeline'), secure=True).status_code, 404)


class RecapTests(SalesBase):
    def ended(self, **kw):
        org = User.objects.create_user('owner', 'owner@fest.example', 'pw-long-enough-8', first_name='Jo')
        event = Event.objects.create(name='Fall Fest', event_code='FALLFS', user=org, status=Event.STATUS_PUBLISHED,
                                     start_time=timezone.now() - timedelta(days=2),
                                     end_time=timezone.now() - timedelta(days=1), **kw)
        return event

    def test_draft_with_real_numbers(self):
        from events import usage
        from events.models import Notification
        event = self.ended()
        loc = Location.objects.create(event=event, name='Main Stage')
        usage.record(event, 'join', platform='ios', count=42)
        usage.record(event, 'app_open', platform='ios', count=300)
        usage.record(event, 'location_heart', detail=str(loc.pk), platform='ios', count=7)
        Notification.objects.create(event=event, title='Gates open', body='Come in', send_time=timezone.now(),
                                    sent=True, delivered_count=40, priority='urgent')
        self.staff.is_superuser = True  # (any event Andrew can see)
        self.staff.save()
        out = self.call('draft_event_recap', {'event_id': event.pk})
        recap = RecapDraft.objects.get()
        self.assertEqual(recap.to, 'owner@fest.example')
        for needed in ('Hi Jo,', '42 phones joined', '“Main Stage”', '1 notification (1 urgent), delivered 40 times',
                       'next year', 'Attnd Studio', 'promotional message', 'unsubscribe'):
            self.assertIn(needed, recap.body)
        self.assertEqual(recap.numbers['phones_joined'], 42)
        self.assertIn('Fall Fest', out['text'])

    def test_refusals(self):
        self.staff.is_superuser = True
        self.staff.save()
        out = self.call('draft_event_recap', {'event_id': self.event.pk}, ok=False)  # starts in 3 days
        self.assertIn('hasn’t ended', out['text'])
        event = self.ended()
        ProspectContact.objects.create(prospect=self.prospect, email='owner@fest.example',
                                       source_url='https://river.example/', do_not_contact=True)
        out = self.call('draft_event_recap', {'event_id': event.pk}, ok=False)
        self.assertIn('do-not-contact', out['text'])
        self.staff.is_superuser = False
        self.staff.save()
        out = self.call('draft_event_recap', {'event_id': event.pk}, ok=False)  # not an event they can see
        self.assertIn('Not found', out['text'])
        self.assertFalse(RecapDraft.objects.exists())

    def test_a_test_event_goes_to_the_prospect_contact(self):
        Event.objects.filter(pk=self.event.pk).update(start_time=timezone.now() - timedelta(days=2),
                                                      end_time=timezone.now() - timedelta(days=1))
        self.call('draft_event_recap', {'event_id': self.event.pk})
        recap = RecapDraft.objects.get()
        self.assertEqual(recap.to, 'sam@river.example')
        self.assertIn('Hi Sam,', recap.body)


class OrganizationTests(SalesBase):
    def test_set_and_filter_by_organizer(self):
        self.call('save_prospect', {'pk': self.prospect.pk, 'organization': 'Downtown Dallas Inc.'})
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.organization, 'Downtown Dallas Inc.')
        self.assertEqual(self.prospect.status, 'test_event_created')  # status and notes kept
        Prospect.objects.create(name='Holiday Lights', organization='Downtown Dallas Inc.')
        Prospect.objects.create(name='Elsewhere', organizer='Someone else')
        rows = self.call('list_prospects', {'organizer': 'downtown dallas'})['structured']['prospects']
        self.assertEqual({r['name'] for r in rows}, {'Riverside Fest', 'Holiday Lights'})
        self.assertEqual(rows[0]['organization'], 'Downtown Dallas Inc.')
        page = self.staff_client().get(reverse('prospects:list') + '?org=downtown', secure=True)
        self.assertContains(page, 'Holiday Lights')
        self.assertNotContains(page, 'Elsewhere')


class PlaybookTests(SalesBase):
    def test_the_tool_serves_the_doc_without_front_matter(self):
        from pathlib import Path

        from django.conf import settings
        out = self.call('sales_playbook')['structured']
        doc = (Path(settings.BASE_DIR) / 'docs' / 'ops' / 'go-to-market.md').read_text()
        self.assertTrue(out['text'].startswith('# Go to market'))
        self.assertNotIn('read-when:', out['text'])
        self.assertIn(out['text'].strip(), doc)
        self.assertIn('sales_playbook', service.instructions())
        page = self.staff_client().get(reverse('prospects:playbook'), secure=True)
        self.assertContains(page, 'Go to market')

    def test_not_for_organizers(self):
        names = {t['name'] for t in service.tools(self.organizer)}
        for name in ('sales_playbook', 'prospect_funnel', 'prospect_follow_ups', 'list_prospects',
                     'hand_over_test_event', 'draft_event_recap', 'set_prospect_follow_up'):
            self.assertNotIn(name, names)
        client = TwoFactorClient()
        client.force_login(self.organizer)
        self.assertEqual(client.get(reverse('prospects:playbook'), secure=True).status_code, 404)

    def test_the_doc_ships(self):
        from pathlib import Path

        from django.conf import settings
        ignore = Path(settings.BASE_DIR) / '.slugignore'
        rules = ignore.read_text().split() if ignore.exists() else []
        self.assertFalse(any(r.strip('/') in ('docs', 'docs/ops', 'docs/ops/go-to-market.md', '*.md') for r in rules))


class ByHandTests(SalesBase):
    """Prospects added and managed by hand (prospects/manual.py): create_prospect with its duplicate check,
    find_prospect_duplicates, edit_prospect, the contact tools, dismiss_prospect and delete_prospect."""

    def create(self, ok=True, **args):
        base = {'name': 'Bishop Arts Holiday Stroll', 'website': 'https://www.bishoparts.example/stroll/',
                'city': 'Dallas', 'venue': 'Bishop Arts District', 'start_date': '2027-03-06',
                'end_date': '2027-03-07', 'fit_score': 85, 'walkable': True, 'organizer': 'Bishop Arts Assoc.',
                'summary': 'A walk between 40 shops.', 'notes': 'Met at a mixer.', 'status': 'reviewing'}
        return self.call('create_prospect', {**base, **args}, ok=ok)

    def test_create_sets_keys_traits_contacts_and_activity(self):
        from prospects import discover
        out = self.create(contacts=[{'name': 'Ana Ruiz', 'role': 'Director', 'email': 'ana@bishoparts.example',
                                     'organization': None, 'phone': None, 'website': None, 'profile_url': None,
                                     'source_url': None}])
        p = Prospect.objects.get(name='Bishop Arts Holiday Stroll')
        self.assertIn(f'pk {p.pk}', out['text'])
        self.assertEqual(p.urls, ['https://www.bishoparts.example/stroll/'])
        self.assertEqual(p.url_key, discover.url_key('https://bishoparts.example/stroll'))
        self.assertEqual(p.name_key, discover.name_key('The Bishop Arts Holiday Stroll', 2027))
        self.assertEqual((p.fit_score, p.status, p.city, p.end_date.isoformat()), (85, 'reviewing', 'Dallas', '2027-03-07'))
        self.assertEqual(p.traits, ['multiple_stops', 'walking'])
        contact = p.contacts.get()
        self.assertEqual((contact.email, contact.source_url, contact.do_not_contact),
                         ('ana@bishoparts.example', p.urls[0], False))
        self.assertTrue(p.activity.filter(text='Added by hand').exists())
        self.assertIn(p.pk, [r['pk'] for r in self.call('list_prospects', {'q': 'stroll'})['structured']['prospects']])

    def test_duplicates_by_website_and_by_name(self):
        self.create()
        before = Prospect.objects.count()
        by_url = self.create(ok=False, name='Something else', website='http://bishoparts.example/stroll')
        self.assertIn('\"error\"', by_url['text'])  # refused (a write's refusal is its result text)
        self.assertIn('Already a prospect', by_url['text'])
        self.assertIn('website', by_url['text'])
        by_name = self.create(ok=False, name='The Bishop Arts Holiday Stroll 2027', website='https://other.example/')
        self.assertIn('\"error\"', by_name['text'])
        self.assertIn('same name', by_name['text'])
        self.assertEqual(Prospect.objects.count(), before)
        self.create(name='Something else', website='https://bishoparts.example/stroll/', allow_duplicate=True)
        self.assertEqual(Prospect.objects.count(), before + 1)
        found = self.call('find_prospect_duplicates', {'name': 'Bishop Arts Holiday Stroll'})['structured']
        self.assertEqual([d['matched_by'] for d in found['duplicates']], ['name'])
        found = self.call('find_prospect_duplicates', {'website': 'bishoparts.example/stroll'})['structured']
        self.assertEqual(len(found['duplicates']), 2)
        none = self.call('find_prospect_duplicates', {'name': 'Nothing Like It'})['structured']
        self.assertEqual(none['duplicates'], [])
        # The same name another year is another event
        self.create(name='Bishop Arts Holiday Stroll', website='https://x.example/', start_date='2028-03-04',
                    end_date=None)

    def test_do_not_contact_carries_over(self):
        self.contact.do_not_contact = True
        self.contact.save()
        out = self.create(contacts=[{'name': 'Sam Lee', 'email': 'SAM@river.example'}])
        self.assertIn('do-not-contact list', out['text'])
        p = Prospect.objects.get(name='Bishop Arts Holiday Stroll')
        self.assertTrue(p.contacts.get().do_not_contact)
        added = self.call('add_prospect_contact', {'pk': p.pk, 'name': 'Bo', 'email': 'bo@b.example'})
        bo = p.contacts.get(name='Bo')
        self.assertFalse(bo.do_not_contact)
        self.assertIn(str(bo.pk), added['text'])
        out = self.call('edit_prospect_contact', {'pk': p.pk, 'contact': bo.pk, 'email': 'sam@river.example'})
        bo.refresh_from_db()
        self.assertTrue(bo.do_not_contact)
        self.assertIn('do-not-contact list', out['text'])

    def test_edit_recomputes_keys_and_checks_duplicates(self):
        from prospects import discover
        self.create()
        p = Prospect.objects.get(name='Bishop Arts Holiday Stroll')
        self.call('edit_prospect', {'pk': p.pk, 'name': 'Bishop Arts Winter Walk', 'website': 'winterwalk.example',
                                    'walkable': False, 'fit_score': 40})
        p.refresh_from_db()
        self.assertEqual(p.name_key, discover.name_key('Bishop Arts Winter Walk', 2027))
        self.assertEqual((p.url_key, p.urls[0]), ('winterwalk.example', 'https://winterwalk.example'))
        self.assertIn('https://www.bishoparts.example/stroll/', p.urls)  # the old link stays as a link
        self.assertEqual((p.traits, p.fit_score, p.city), (['single_site'], 40, 'Dallas'))
        self.assertTrue(p.activity.filter(text__startswith='Edited by hand').exists())
        clash = self.call('edit_prospect', {'pk': p.pk, 'name': 'Riverside Fest', 'start_date': ''}, ok=False)
        self.assertIn('\"error\"', clash['text'])
        p.refresh_from_db()
        self.assertEqual(p.name, 'Bishop Arts Winter Walk')
        # save_prospect keeps working as before
        self.call('save_prospect', {'pk': p.pk, 'status': 'contacted', 'notes': 'n'})
        p.refresh_from_db()
        self.assertEqual((p.status, p.notes), ('contacted', 'n'))

    def test_contacts_add_edit_remove(self):
        self.call('add_prospect_contact', {'pk': self.prospect.pk, 'name': 'Kim', 'role': 'Vendors',
                                           'email': 'kim@river.example', 'phone': '214-555-0101'})
        kim = self.prospect.contacts.get(name='Kim')
        self.assertEqual(kim.source_url, 'https://river.example/')
        dup = self.call('add_prospect_contact', {'pk': self.prospect.pk, 'name': 'K', 'email': 'KIM@river.example'},
                        ok=False)
        self.assertIn('\"error\"', dup['text'])
        bad = self.call('add_prospect_contact', {'pk': self.prospect.pk, 'name': 'X', 'email': 'nope'}, ok=False)
        self.assertIn('\"error\"', bad['text'])
        self.call('edit_prospect_contact', {'pk': self.prospect.pk, 'contact': kim.pk, 'role': 'Director'})
        kim.refresh_from_db()
        self.assertEqual((kim.role, kim.email), ('Director', 'kim@river.example'))
        out = self.call('remove_prospect_contact', {'pk': self.prospect.pk, 'contact': kim.pk})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')  # always asks
        client = self.staff_client()
        client.post(reverse('prospects:detail', args=[self.prospect.pk]),
                    {'action': 'delete_contact', 'contact': kim.pk}, secure=True)
        self.assertFalse(ProspectContact.objects.filter(pk=kim.pk).exists())
        self.contact.do_not_contact = True
        self.contact.save()
        client.post(reverse('prospects:detail', args=[self.prospect.pk]),
                    {'action': 'delete_contact', 'contact': self.contact.pk}, secure=True)
        self.assertTrue(ProspectContact.objects.filter(pk=self.contact.pk).exists())  # keeps the address blocked

    def test_dismiss_and_delete(self):
        self.call('dismiss_prospect', {'ids': [self.prospect.pk]})
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.status, 'dismissed')
        out = self.call('delete_prospect', {'pk': self.prospect.pk})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertIn('PRAIRIE', out['structured']['summary'])
        self.assertTrue(Prospect.objects.filter(pk=self.prospect.pk).exists())
        client = self.staff_client()
        PitchDraft.objects.create(prospect=self.prospect, to='sam@river.example', subject='s', body='b', status='sent')
        client.post(reverse('prospects:delete', args=[self.prospect.pk]), secure=True)
        self.assertTrue(Prospect.objects.filter(pk=self.prospect.pk).exists())  # pitched: dismiss instead
        PitchDraft.objects.all().delete()
        response = client.post(reverse('prospects:delete', args=[self.prospect.pk]), secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Prospect.objects.filter(pk=self.prospect.pk).exists())
        self.assertFalse(ProspectContact.objects.exists())
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())  # the test event stays

    def test_pages(self):
        client = self.staff_client()
        self.assertContains(client.get(reverse('prospects:list'), secure=True), reverse('prospects:new'))
        self.assertContains(client.get(reverse('prospects:new'), secure=True), 'Add prospect')
        response = client.post(reverse('prospects:new'), {'name': 'Oak Cliff Art Walk', 'website': 'oakcliff.example',
                                                          'walkable': 'yes', 'status': 'new', 'fit_score': ''},
                               secure=True)
        p = Prospect.objects.get(name='Oak Cliff Art Walk')
        self.assertRedirects(response, reverse('prospects:detail', args=[p.pk]), fetch_redirect_response=False)
        page = client.get(reverse('prospects:edit', args=[p.pk]), secure=True)
        self.assertContains(page, 'Delete prospect')
        self.assertContains(client.get(reverse('prospects:detail', args=[p.pk]), secure=True),
                            reverse('prospects:edit', args=[p.pk]))
        client.post(reverse('prospects:contact', args=[p.pk]), {'action': 'add', 'name': 'Lee', 'email': ''},
                    secure=True)
        self.assertTrue(p.contacts.filter(name='Lee', source_url='https://oakcliff.example').exists())

    def test_staff_only(self):
        from mcp_server import gateway
        names = {t['name'] for t in service.tools(self.staff)} | set(gateway.reachable(self.staff))
        tools = {'create_prospect', 'edit_prospect', 'add_prospect_contact', 'edit_prospect_contact',
                 'remove_prospect_contact', 'dismiss_prospect', 'delete_prospect', 'find_prospect_duplicates'}
        self.assertTrue(tools <= names, tools - names)
        self.assertFalse(tools & ({t['name'] for t in service.tools(self.organizer)}
                                  | set(gateway.reachable(self.organizer))))
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        for url in (reverse('prospects:new'), reverse('prospects:edit', args=[self.prospect.pk])):
            self.assertEqual(organizer.get(url, secure=True).status_code, 404)
        for url in (reverse('prospects:new'), reverse('prospects:delete', args=[self.prospect.pk]),
                    reverse('prospects:contact', args=[self.prospect.pk])):
            self.assertEqual(organizer.post(url, {'name': 'X', 'action': 'add'}, secure=True).status_code, 404)
        self.assertTrue(Prospect.objects.filter(pk=self.prospect.pk).exists())
        self.assertFalse(Prospect.objects.filter(name='X').exists())
        self.assertIn('create_prospect', service.instructions())


class HomeFeaturedTests(SalesBase):
    """feature_on_home (owner, Dec 1, 2026): staff show chosen prospect test events on the attnd.app home page's
    "Happening near …" whatever their start date; one approval for the batch."""

    def setUp(self):
        super().setUp()
        from django.core.cache import caches
        caches['local'].clear()
        self.n = 0

    def make_event(self, days=300, lat=32.75, lng=-97.33, featured=False, prospect=True, **extra):
        self.n += 1
        start = timezone.now() + timedelta(days=days)
        event = Event.objects.create(
            name=f'Fort Worth Fest {self.n:02d}', event_code=f'FWF{self.n:03d}', user=self.staff,
            status=Event.STATUS_PUBLISHED, testing_only=True, timezone='America/Chicago', start_time=start,
            end_time=start + timedelta(hours=8), latitude=lat, longitude=lng,
            **{'address': 'Main St, Fort Worth, TX 76102', 'home_featured': featured, **extra})
        if prospect:
            Prospect.objects.create(name=event.name, event=event, status=Prospect.TEST_EVENT)
        return event

    def names(self, near=None):
        from home.onboarding import gallery
        return [c['name'] for c in gallery(near)[0]]

    def post(self, data):
        return self.staff_client().post(reverse('prospects:feature_on_home'), data, secure=True,
                                         HTTP_ACCEPT='application/json')

    def test_a_featured_event_300_days_out_shows_an_unfeatured_one_does_not(self):
        far = self.make_event(300)
        self.assertNotIn(far.name, self.names())
        far.home_featured = True
        far.save()
        self.assertIn(far.name, self.names())
        from home.onboarding import gallery_status
        self.assertEqual(gallery_status(far), {'featured': True, 'qualifies': True, 'why_not': []})
        far.home_featured = False
        self.assertIn('starts more than 120 days out', gallery_status(far)['why_not'][0])

    def test_21_featured_all_show_beyond_the_8_and_others_stay_capped(self):
        featured = [self.make_event(200 + i, featured=True) for i in range(21)]
        others = [self.make_event(10 + i) for i in range(10)]
        names = self.names((32.7, -97.3))
        self.assertEqual(len(names), 29)  # every featured one + the 8 nearest others
        self.assertTrue({e.name for e in featured} <= set(names))
        self.assertEqual(len([e for e in others if e.name in names]), 8)
        self.assertEqual(len(self.names()), 29)

    def test_the_distance_filter_and_other_conditions_still_apply(self):
        near = self.make_event(300, featured=True)
        far = self.make_event(300, lat=40.7, lng=-74.0, featured=True)  # New York
        unknown = self.make_event(300, featured=True, dates_unknown=True)
        nopin = self.make_event(300, featured=True, lat=None, lng=None)
        names = self.names((32.7, -97.3))
        self.assertIn(near.name, names)
        for e in (far, unknown, nopin):
            self.assertNotIn(e.name, names)
        self.assertIn(far.name, self.names())  # no visitor location: every qualifying card
        out = self.post({'event_ids': [unknown.pk, nopin.pk], 'featured': 'yes'}).json()
        why = {r['event_id']: ' '.join(r['why_not']) for r in out['events']}
        self.assertIn('dates unknown', why[unknown.pk])
        self.assertIn('no map pin', why[nopin.pk])

    def test_preview_home_page_lists_the_cards_in_order(self):
        from agent import registry
        a = self.make_event(300, featured=True)
        b = self.make_event(20, lat=32.9, lng=-97.0)
        self.make_event(300)  # not featured, too far out: not on the page
        far = self.make_event(300, featured=True, lat=40.7, lng=-74.0)
        out = registry.call_function(self.staff, 'preview_home_page', {'latitude': 32.75, 'longitude': -97.33})
        self.assertEqual([r['name'] for r in out['near']], [a.name, b.name])
        self.assertEqual([r['position'] for r in out['near']], [1, 2])
        self.assertTrue(out['near'][0]['featured'])
        self.assertFalse(out['near'][1]['featured'])
        self.assertTrue(out['near_title'].startswith('Happening near'))
        anywhere = registry.call_function(self.staff, 'preview_home_page', {})
        self.assertIn(far.name, [r['name'] for r in anywhere['near']])
        self.assertIn('error', registry.call_function(self.staff, 'preview_home_page', {'latitude': 100, 'longitude': 0}))
        self.assertIn('preview_home_page', {t['name'] for t in registry.function_definitions(self.staff)})

    def test_refuses_events_that_are_not_prospect_test_events(self):
        good = self.make_event(300)
        plain = self.make_event(300, prospect=False)
        response = self.post({'event_ids': [good.pk, plain.pk, 999999], 'featured': 'yes'})
        self.assertEqual(response.status_code, 200)
        out = response.json()
        self.assertEqual([r['event_id'] for r in out['events']], [good.pk])
        self.assertTrue(out['events'][0]['on_home_page'])
        refused = {r['event_id']: r['reason'] for r in out['refused']}
        self.assertIn('not a prospect test event', refused[plain.pk])
        self.assertEqual(refused[999999], 'no such event')
        plain.refresh_from_db()
        good.refresh_from_db()
        self.assertFalse(plain.home_featured)
        self.assertTrue(good.home_featured)
        self.assertIn('Refused', out['text'])
        self.assertTrue(good.prospects.get().activity.filter(text__contains='home page').exists())
        # Organizers can't reach it at all
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.post(reverse('prospects:feature_on_home'), {'event_ids': good.pk}, secure=True)
                         .status_code, 404)

    def test_always_asks_over_mcp_with_one_summary_for_the_batch(self):
        events = [self.make_event(300 + i) for i in range(21)]
        ids = [e.pk for e in events]
        out = self.call('feature_on_home', {'event_ids': ids, 'featured': True})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertIn('Show 21 test events on the attnd.app home page', out['structured']['summary'])
        self.assertFalse(Event.objects.filter(home_featured=True).exists())
        from agent import registry
        action = registry.registry()['writes']['feature_on_home']
        self.assertTrue(action.confirm and action.exposure['mcp'] != 'off')
        self.assertNotIn('feature_on_home', {t['name'] for t in service.tools(self.organizer)})
        from agent import summaries as S
        self.assertEqual(S.build_feature_on_home({'event_ids': ids, 'featured': False}, None),
                         {'event_ids': ids, 'featured': 'no'})
        self.assertEqual(S.build_feature_on_home({'event_ids': str(ids[0]), 'featured': 'yes'}, None),
                         {'event_ids': [ids[0]], 'featured': 'yes'})

    def test_the_cached_gallery_is_refreshed_and_the_console_shows_it(self):
        from home.onboarding import cached_gallery
        far = self.make_event(300)
        self.assertNotIn(far.name, [c['name'] for c in cached_gallery()[0][0]])
        self.post({'event_ids': far.pk, 'featured': 'yes'})
        self.assertIn(far.name, [c['name'] for c in cached_gallery()[0][0]])
        self.assertContains(self.client.get('/home/', secure=True), far.name)
        prospect = far.prospects.get()
        row = self.call('list_prospects', {'q': far.name})['structured']['prospects'][0]
        self.assertEqual((row['test_event_id'], row['home_page']['featured'], row['home_page']['qualifies']),
                         (far.pk, True, True))
        page = self.staff_client().get(reverse('prospects:detail', args=[prospect.pk]), secure=True)
        self.assertContains(page, 'Featured, showing')
        self.assertContains(page, 'Take off the home page')
        # The list's bulk buttons take prospect ids; unfeaturing drops it from the page again
        client = self.staff_client()
        response = client.post(reverse('prospects:feature_on_home'), {'ids': [prospect.pk], 'featured': 'no'},
                               secure=True, HTTP_REFERER='https://testserver/console/prospects/?status=open')
        self.assertRedirects(response, '/console/prospects/?status=open', fetch_redirect_response=False)
        far.refresh_from_db()
        self.assertFalse(far.home_featured)
        self.assertNotIn(far.name, [c['name'] for c in cached_gallery()[0][0]])
        self.assertContains(client.get(reverse('prospects:list'), secure=True), 'Show on home page')


class UnpublishEventsTests(SalesBase):
    """unpublish_events (owner, Dec 14, 2026): "take the 21 Fort Worth test events off the prod home page with one card
    instead of 21": unpublish_event for a list, one approval for the whole batch naming every event."""

    def setUp(self):
        super().setUp()
        from django.core.cache import caches
        caches['local'].clear()
        self.n = 0

    def make_event(self, days, featured=False, prospect=True, **fields):
        """A published Fort Worth prospect test event (fields override any of it)."""
        self.n += 1
        start = timezone.now() + timedelta(days=days)
        values = {'name': f'Fort Worth Test {self.n:02d}', 'event_code': f'FWT{self.n:03d}', 'user': self.staff,
                  'status': Event.STATUS_PUBLISHED, 'testing_only': True, 'timezone': 'America/Chicago',
                  'start_time': start, 'end_time': start + timedelta(hours=8), 'latitude': 32.75,
                  'longitude': -97.33, 'address': 'Main St, Fort Worth, TX 76102', 'home_featured': featured}
        event = Event.objects.create(**{**values, **fields})
        if prospect:
            Prospect.objects.create(name=event.name, event=event, status=Prospect.TEST_EVENT)
        return event

    def approve(self, out):
        """The person approves the waiting step in the browser (the confirmation link), as they would in the chat."""
        from agent.models import AgentStep
        step = AgentStep.objects.get(pk=out['structured']['confirm_url'].rstrip('/').split('/')[-1])
        browser = self.staff_client()
        browser.post(reverse('mcp:confirm', args=[step.pk]), {'decision': 'confirm', 'hash': step.confirm_hash},
                     secure=True)
        step.refresh_from_db()
        return step

    def test_one_approval_for_21_events_names_each_and_unpublishes_them_all(self):
        from agent.models import AgentStep
        from platform_admin.models import Invoice
        events = [self.make_event(200 + i, featured=True) for i in range(21)]
        keep = self.make_event(30, name='Third Thursday', event_code='OITQU9VP')
        Invoice.objects.create(event=events[0], number='INV-TEST-1', plan='standard', description='Standard',
                               amount_usd=10)
        from home.onboarding import cached_gallery, gallery
        self.assertEqual(len(gallery()[0]), 22)
        out = self.call('unpublish_events', {'event_ids': [e.pk for e in events]})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertEqual(AgentStep.objects.filter(confirm_state=AgentStep.CONFIRM_PENDING).count(), 1)
        summary = out['structured']['summary']
        self.assertIn('Move 21 events back to draft', summary)
        for e in events:
            self.assertIn(f'{e.name} ({e.event_code}, {e.pk})', summary)
        self.assertNotIn('Third Thursday', summary)
        self.assertEqual(Event.objects.filter(pk__in=[e.pk for e in events], status=Event.STATUS_PUBLISHED).count(), 21)
        step = self.approve(out)
        self.assertTrue(step.ok, step.result)
        self.assertEqual(set(Event.objects.filter(pk__in=[e.pk for e in events]).values_list('status', flat=True)),
                         {Event.STATUS_DRAFT})
        keep.refresh_from_db()
        self.assertEqual(keep.status, Event.STATUS_PUBLISHED)
        # Nothing deleted: the events, their prospects, invoice and home_featured flag stay
        self.assertEqual(Event.objects.filter(pk__in=[e.pk for e in events], home_featured=True).count(), 21)
        self.assertEqual(Prospect.objects.filter(event__in=events).count(), 21)
        self.assertTrue(Invoice.objects.filter(number='INV-TEST-1').exists())
        self.assertEqual([c['name'] for c in cached_gallery()[0][0]], ['Third Thursday'])

    def test_refusals_are_named_and_the_rest_is_unpublished(self):
        from django.contrib.auth.models import User
        good = self.make_event(20)
        draft = self.make_event(20, status=Event.STATUS_DRAFT)
        archived = self.make_event(20, status=Event.STATUS_ARCHIVED)
        stranger = User.objects.create_user('other', 'other@example.com', 'pw-long-enough-7')
        theirs = self.make_event(20, user=stranger)
        demo = self.make_event(20, event_code='DEMO', name='Demo Fest', testing_only=False, prospect=False)
        ids = [good.pk, draft.pk, archived.pk, theirs.pk, demo.pk, 999999]
        out = self.call('unpublish_events', {'event_ids': ids})
        summary = out['structured']['summary']
        self.assertIn('Move 1 event back to draft', summary)
        self.assertIn('not published (it is draft)', summary)
        self.assertIn('not published (it is archived)', summary)
        self.assertIn('not yours', summary)
        self.assertIn('the DEMO event', summary)
        self.assertIn('no such event', summary)
        response = self.staff_client().post(reverse('prospects:unpublish_events'), {'event_ids': ids}, secure=True,
                                            HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual([r['event_id'] for r in result['unpublished']], [good.pk])
        self.assertEqual([r['event_id'] for r in result['refused']], ids[1:])
        for event, status in ((good, 'draft'), (draft, 'draft'), (archived, 'archived'), (theirs, 'published'),
                              (demo, 'published')):
            event.refresh_from_db()
            self.assertEqual(event.status, status, event.name)

    def test_refused_before_asking_when_nothing_qualifies_or_too_many(self):
        from agent.models import AgentStep
        draft = self.make_event(20, status=Event.STATUS_DRAFT)
        out = self.call('unpublish_events', {'event_ids': [draft.pk, 999999]}, ok=False)
        self.assertTrue(out['is_error'])
        self.assertIn('Nothing to unpublish', out['text'])
        out = self.call('unpublish_events', {'event_ids': list(range(1, 52))}, ok=False)
        self.assertIn('At most 50 events', out['text'])
        out = self.call('unpublish_events', {'event_ids': []}, ok=False)
        self.assertIn('Give event_ids', out['text'])
        self.assertFalse(AgentStep.objects.filter(confirm_state=AgentStep.CONFIRM_PENDING).exists())
        self.assertEqual(self.staff_client().post(reverse('prospects:unpublish_events'),
                                                  {'event_ids': list(range(1, 52))}, secure=True,
                                                  HTTP_ACCEPT='application/json').status_code, 400)

    def test_always_asks_staff_only(self):
        from agent import registry
        action = registry.registry()['writes']['unpublish_events']
        self.assertTrue(action.confirm and action.check is not None and action.exposure['mcp'] == 'catalog')
        good = self.make_event(20)
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.post(reverse('prospects:unpublish_events'), {'event_ids': good.pk}, secure=True)
                         .status_code, 404)
        good.refresh_from_db()
        self.assertEqual(good.status, Event.STATUS_PUBLISHED)


class HomeCardCityTests(SalesBase):
    """set_home_card_cities (owner, Dec 1, 2026): staff override the city a home page card shows; one approval for
    the batch; an empty city clears it."""

    make_event = HomeFeaturedTests.make_event

    def setUp(self):
        super().setUp()
        from django.core.cache import caches
        caches['local'].clear()
        self.n = 0

    def post_cities(self, labels):
        import json
        return self.staff_client().post(reverse('prospects:set_home_card_cities'), {'labels': json.dumps(labels)},
                                        secure=True, HTTP_ACCEPT='application/json')

    def test_sets_and_clears_the_override_and_says_the_label(self):
        event = self.make_event(20, address='2401 University Drive')
        plain = self.make_event(20, prospect=False)
        out = self.post_cities([{'event_id': event.pk, 'city': '  Fort   Worth '}, {'event_id': plain.pk, 'city': 'X'},
                                {'event_id': 999999, 'city': 'Y'}]).json()
        self.assertEqual(out['events'], [{'event_id': event.pk, 'code': event.event_code, 'name': event.name,
                                          'override': 'Fort Worth', 'city': 'Fort Worth', 'city_source': 'override'}])
        self.assertEqual({r['event_id'] for r in out['refused']}, {plain.pk, 999999})
        event.refresh_from_db()
        self.assertEqual(event.home_city, 'Fort Worth')
        self.assertTrue(event.prospects.get().activity.filter(text__contains='card city').exists())
        out = self.post_cities([{'event_id': event.pk, 'city': ''}]).json()
        self.assertEqual((out['events'][0]['city'], out['events'][0]['city_source']), ('', ''))
        event.refresh_from_db()
        self.assertEqual(event.home_city, '')
        organizer = TwoFactorClient()
        organizer.force_login(self.organizer)
        self.assertEqual(organizer.post(reverse('prospects:set_home_card_cities'),
                                        {'event_id': event.pk, 'city': 'Z'}, secure=True).status_code, 404)

    def test_always_asks_over_mcp_with_one_summary_for_the_batch(self):
        events = [self.make_event(20 + i) for i in range(3)]
        labels = [{'event_id': e.pk, 'city': 'Arlington'} for e in events]
        out = self.call('set_home_card_cities', {'labels': labels})
        self.assertEqual(out['structured']['status'], 'waiting_for_confirmation')
        self.assertIn('Change the city on 3 attnd.app home page cards', out['structured']['summary'])
        self.assertFalse(Event.objects.exclude(home_city='').exists())
        from agent import registry
        action = registry.registry()['writes']['set_home_card_cities']
        self.assertTrue(action.confirm and action.exposure['mcp'] != 'off')
        self.assertNotIn('set_home_card_cities', {t['name'] for t in service.tools(self.organizer)})
        from agent import summaries as S
        import json
        self.assertEqual(json.loads(S.build_set_home_card_cities({'labels': labels}, None)['labels']), labels)

    def test_the_cached_gallery_and_preview_show_the_new_label_and_its_source(self):
        from home.onboarding import cached_gallery
        from agent import registry
        event = self.make_event(20, address='Texas 76010')
        prospect = event.prospects.get()
        cards = {c['id']: c for c in cached_gallery()[0][0]}
        self.assertEqual(cards[event.pk]['city'], '')
        self.post_cities([{'event_id': event.pk, 'city': 'Arlington'}])
        cards = {c['id']: c for c in cached_gallery()[0][0]}
        self.assertEqual(cards[event.pk]['city'], 'Arlington')  # the cache was dropped
        self.assertContains(self.client.get('/home/', secure=True), 'Arlington')
        row = next(r for r in registry.call_function(self.staff, 'preview_home_page', {})['near'] if r['event_id'] == event.pk)
        self.assertEqual((row['city'], row['city_source']), ('Arlington', 'override'))
        near = registry.call_function(self.staff, 'preview_home_page', {'latitude': 32.75, 'longitude': -97.33})
        self.assertEqual(near['near_title'], 'Happening near Arlington')
        prospect.city = 'Arlington'
        prospect.save()
        self.post_cities([{'event_id': event.pk, 'city': ''}])
        row = next(r for r in registry.call_function(self.staff, 'preview_home_page', {})['near'] if r['event_id'] == event.pk)
        self.assertEqual((row['city'], row['city_source']), ('Arlington', 'locality'))
        listed = self.call('list_prospects', {'q': event.name})['structured']['prospects'][0]['home_page']
        self.assertEqual((listed['card_city'], listed['city_source']), ('Arlington', 'locality'))
        page = self.staff_client().get(reverse('prospects:detail', args=[prospect.pk]), secure=True)
        self.assertContains(page, 'Card city override')
        self.assertContains(page, 'the prospect’s city')
        # The detail page's form (event_id + city) goes back to the prospect
        response = self.staff_client().post(reverse('prospects:set_home_card_cities'),
                                            {'event_id': event.pk, 'city': 'Pantego', 'prospect': prospect.pk},
                                            secure=True)
        self.assertRedirects(response, reverse('prospects:detail', args=[prospect.pk]), fetch_redirect_response=False)
        event.refresh_from_db()
        self.assertEqual(event.home_city, 'Pantego')
