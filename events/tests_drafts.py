"""§4: the draft (rows, preview phones) and the published copy (attendees), Publish / Discard, bypasses, autosave."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from console.testing import TwoFactorClient
from events import drafts, preview
from events.models import Device, Event, Location, Notification

AUTH = {'HTTP_AUTHORIZATION': 'Bearer test-key'}


@override_settings(API_KEY='test-key')
class DraftTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('o', 'o@example.com', 'pw')
        self.event = Event.objects.create(name='Fair', event_code='FAIRD', user=self.owner, timezone='UTC',
                                          start_time=timezone.now() + timedelta(hours=3), paid=True)
        self.stage = Location.objects.create(event=self.event, user=self.owner, name='Main Stage')
        self.api = Client()
        self.url = f'/api/v2/events/{self.event.pk}/bundle/'
        drafts.publish(self.event, push=False)
        self.api.post(f'/api/v2/events/{self.event.pk}/join/', json.dumps({
            'device_id': 'phone-p', 'platform': 'ios', 'preview_token': preview.make_token(self.owner, self.event)}),
            content_type='application/json', secure=True, **AUTH)

    def bundle(self, device='attendee', **kw):
        return self.api.get(self.url, secure=True, HTTP_X_DEVICE_ID=device, **AUTH, **kw)

    def names(self, device='attendee'):
        return [loc['name'] for loc in self.bundle(device).json()['locations']]


class DraftTests(DraftTestCase):
    def test_attendees_see_the_last_publish_preview_phones_the_draft(self):
        etag = self.bundle()['ETag']
        self.stage.name = 'Big Stage'
        self.stage.save()
        self.assertEqual(self.names(), ['Main Stage'])
        self.assertEqual(self.names('phone-p'), ['Big Stage'])
        self.assertTrue(self.bundle('phone-p')['ETag'].endswith('d"'))
        self.assertEqual(self.bundle(HTTP_IF_NONE_MATCH=etag).status_code, 304)  # no build for attendees
        self.assertEqual([r['field'] for r in drafts.changes(self.event)], ['Name'])
        drafts.publish(self.event)
        self.assertEqual(self.names(), ['Big Stage'])
        self.assertEqual(self.bundle(HTTP_IF_NONE_MATCH=etag).status_code, 200)
        self.assertEqual(drafts.changes(self.event), [])

    def test_notifications_and_status_never_wait(self):
        self.stage.name = 'Draft name'
        self.stage.save()
        Notification.objects.create(event=self.event, title='Gates open', body='Now', send_time=timezone.now(),
                                    sent=True, sent_at=timezone.now())
        data = self.bundle().json()
        self.assertEqual([n['title'] for n in data['notifications']], ['Gates open'])
        self.assertEqual([loc['name'] for loc in data['locations']], ['Main Stage'])
        self.assertEqual(data['content_version'], Event.objects.get(pk=self.event.pk).content_version)
        event = Event.objects.get(pk=self.event.pk)
        event.status = Event.STATUS_ARCHIVED
        event.save()
        self.assertEqual(self.bundle().json()['event']['status'], 'archived')

    def test_discard_and_a_new_event_published_gets_its_first_copy(self):
        self.stage.name = 'Oops'
        self.stage.save()
        drafts.discard(self.event, self.owner)
        self.assertEqual(Location.objects.get(pk=self.stage.pk).name, 'Main Stage')
        self.assertEqual(drafts.changes(self.event), [])
        draft = Event.objects.create(name='New', event_code='NEWD', user=self.owner, timezone='UTC',
                                     start_time=timezone.now(), status=Event.STATUS_DRAFT)
        self.assertIsNone(drafts.published(draft))
        draft.status = Event.STATUS_PUBLISHED
        draft.save()
        self.assertIsNotNone(drafts.published(draft))

    def test_a_field_added_after_the_publish_is_not_a_change(self):
        pb = drafts.published(self.event)
        for row in pb.source['locations']:
            row.pop('google_photo', None)  # an older copy, from before the field existed
        pb.save()
        self.assertEqual(drafts.changes(self.event), [])

    def test_a_draft_change_pushes_only_the_preview_phones(self):
        from events import push
        self.stage.name = 'Draft'
        self.stage.save()
        with patch('events.push.notify_previews') as previews, patch('events.push.notify_content_updated') as everyone, \
                patch('django.db.close_old_connections'), patch('events.plan_suggestions.schedule'):
            push._send_content_push(self.event.pk)
        previews.assert_called_once()
        everyone.assert_not_called()
        drafts.publish(self.event, push=False)
        with patch('events.push.notify_previews') as previews, patch('events.push.notify_content_updated') as everyone, \
                patch('django.db.close_old_connections'), patch('events.plan_suggestions.schedule'):
            push._send_content_push(self.event.pk)
        everyone.assert_called_once()

    def test_preview_phone_may_join_a_draft_event(self):
        draft = Event.objects.create(name='Soon', event_code='SOOND', user=self.owner, timezone='UTC',
                                     start_time=timezone.now(), status=Event.STATUS_DRAFT)
        join = lambda **extra: self.api.post(f'/api/v2/events/{draft.pk}/join/', json.dumps(  # noqa: E731
            {'device_id': 'p2', 'platform': 'ios', **extra}), content_type='application/json', secure=True, **AUTH)
        self.assertEqual(join().status_code, 404)
        self.assertEqual(join(preview_token=preview.make_token(self.owner, draft)).status_code, 200)
        r = self.api.get(f'/api/v2/events/{draft.pk}/bundle/', secure=True, HTTP_X_DEVICE_ID='p2', **AUTH)
        self.assertEqual(r.json()['event']['name'], 'Soon')


class ConsoleTests(DraftTestCase):
    def setUp(self):
        super().setUp()
        self.console = TwoFactorClient()
        self.console.force_login(self.owner)

    def test_bar_review_publish_discard(self):
        bar = reverse('console:event_changes', args=[self.event.pk]) + '?bar=1'
        self.assertEqual(self.console.get(bar, secure=True).content, b'')
        self.stage.name = 'Big Stage'
        self.stage.save()
        html = self.console.get(bar, secure=True).content.decode()
        self.assertIn('1 unpublished change', html)
        self.assertIn('data-confirm="Publish 1 change to 0 phones?"', html)
        page = self.console.get(reverse('console:event_changes', args=[self.event.pk]), secure=True)
        self.assertContains(page, 'Big Stage')
        self.console.post(reverse('console:event_publish_changes', args=[self.event.pk]), secure=True)
        self.assertEqual(drafts.changes(self.event), [])
        from agent import registry
        writes = registry.registry()['writes']
        self.assertTrue(writes['publish_changes'].confirm)
        self.assertTrue(writes['discard_changes'].page_confirm and not writes['discard_changes'].confirm)  # undoable

    def test_autosave_edits_are_one_undo_step_and_one_history_entry(self):
        url = reverse('console:location_edit', args=[self.event.pk, self.stage.pk])
        page = self.console.get(url, secure=True).content.decode()
        self.assertIn('data-autosave-edit', page)
        base = {'name': 'Main Stage', 'category': '', 'snippet': '', 'description': '', 'address': '',
                'latitude': '', 'longitude': '', 'tags_text': '', 'image_url': '', 'website': ''}
        for name in ('M', 'Ma', 'Market'):
            r = self.console.post(url, {**base, 'name': name}, secure=True, HTTP_X_ATTND_COMPONENT='location_form',
                                  HTTP_ACCEPT='application/json')
            self.assertTrue(r.json().get('saved'), r.content[:300])
        from console.models import UndoEntry
        self.assertEqual(UndoEntry.objects.filter(user=self.owner).count(), 1)
        entry = UndoEntry.objects.get(user=self.owner)
        self.assertEqual(entry.operations[0]['before']['fields']['name'], 'Main Stage')
        self.assertEqual(entry.operations[0]['after']['name'], 'Market')
        self.assertEqual(LogEntry.objects.filter(object_id=str(self.stage.pk)).count(), 1)
        invalid = self.console.post(url, {**base, 'name': ''}, secure=True, HTTP_X_ATTND_COMPONENT='location_form',
                                    HTTP_ACCEPT='application/json').json()
        self.assertTrue(invalid.get('invalid'))
        self.assertEqual(Location.objects.get(pk=self.stage.pk).name, 'Market')


class HomeStaysTests(DraftTestCase):
    """P0 #3 (App Clip's Home came and went): every path gives an app that draws sections the same tabs, Home first
    and the default; the ETag carries the catalogue version, so a 304 never answers for a body without Home."""

    def test_old_published_copy_still_leads_with_home(self):
        pb = self.event.published
        for key, body in pb.bundles.items():  # a copy published before Home was always on
            body['display']['tabs'] = ['map', 'schedule']
            body['display']['default_tab'] = 'map'
        pb.save(update_fields=['bundles'])
        for v in ('1', '2'):
            display = self.bundle(HTTP_X_ATTND_SECTIONS=v).json()['display']
            self.assertEqual((display['tabs'][0], display['default_tab']), ('home', 'home'), v)
        self.assertNotIn('home', self.bundle().json()['display']['tabs'])  # apps without sections never see it

    def test_a_304_only_for_the_same_catalogue_version(self):
        plain = self.bundle()
        with_sections = self.bundle(HTTP_X_ATTND_SECTIONS='2')
        self.assertNotEqual(plain['ETag'], with_sections['ETag'])
        # The offline copy from a request without the header: its ETag never gets a 304 with the header.
        self.assertEqual(self.bundle(HTTP_X_ATTND_SECTIONS='2', HTTP_IF_NONE_MATCH=plain['ETag']).status_code, 200)
        again = self.bundle(HTTP_X_ATTND_SECTIONS='2', HTTP_IF_NONE_MATCH=with_sections['ETag'])
        self.assertEqual(again.status_code, 304)
        self.assertEqual(again['ETag'], with_sections['ETag'])
        self.assertEqual(with_sections.json()['display']['tabs'][0], 'home')

    @patch('events.display.empty_tabs', return_value=set())  # these rules, not batch 7 Q2's empty tabs
    def test_saved_tab_lists_lose_home(self, _empty):
        import importlib

        from django.apps import apps
        migration = importlib.import_module('events.migrations.0052_home_always_on')
        Event.objects.filter(pk=self.event.pk).update(display_config={'tabs': ['schedule', 'home', 'map'],
                                                                      'default_tab': 'home'})
        migration.normalise(apps, None)
        self.event.refresh_from_db()
        self.assertEqual(self.event.display_config, {'tabs': ['schedule', 'map']})
        drafts.publish(self.event, push=False)
        display = self.bundle(HTTP_X_ATTND_SECTIONS='2').json()['display']
        self.assertEqual((display['tabs'], display['default_tab']), (['home', 'schedule', 'map'], 'home'))


class PreviewTabsTests(DraftTestCase):
    """Owner bug (iOS 2.0.173 as a preview phone): removing the Schedule tab in App layout reached the phone at once,
    re-adding it did not. Remove → re-add, within the push grouping window and after, as the console's autosave
    posts it; the preview phone's bundle (draft, ETag …d), its changes/ long-poll and the push must all follow."""

    def setUp(self):
        super().setUp()
        from events.models import ScheduledItem
        ScheduledItem.objects.create(event=self.event, user=self.owner, name='Set', location=self.stage,
                                     start_time=timezone.now() + timedelta(hours=4))
        self.console = TwoFactorClient()
        self.console.force_login(self.owner)
        self.url_display = reverse('console:display', args=[self.event.pk])

    def save_tabs(self, tabs):
        return self.console.post(self.url_display, {
            'preset': 'auto', 'customize_tabs': 'on', 'tabs': tabs,
            'tab_order': 'map,locations,schedule,flyer,notifications', 'accent_default': 'on'},
            HTTP_ACCEPT='application/json', HTTP_X_REQUESTED_WITH='fetch', secure=True)

    def preview_tabs(self, etag=None):
        extra = {'HTTP_X_ATTND_SECTIONS': '2'}
        if etag:
            extra['HTTP_IF_NONE_MATCH'] = etag
        response = self.bundle('phone-p', **extra)
        return response, (response.json()['display']['tabs'] if response.status_code == 200 else None)

    def test_remove_then_re_add_reaches_the_preview_phone(self):
        with patch('events.push._schedule'):
            first, tabs = self.preview_tabs()
            self.assertIn('schedule', tabs)
            self.assertIn(self.save_tabs(['map', 'locations', 'notifications']).status_code, (200, 302))
            removed, tabs = self.preview_tabs(first['ETag'])
            self.assertEqual(removed.status_code, 200)
            self.assertNotIn('schedule', tabs)
            self.assertIn(self.save_tabs(['map', 'locations', 'schedule', 'notifications']).status_code, (200, 302))
            again, tabs = self.preview_tabs(removed['ETag'])
            self.assertEqual(again.status_code, 200, 'the re-add must not answer 304')
            self.assertIn('schedule', tabs)
            self.assertEqual(tabs[0], 'home')
            # The long-poll sees the newer version at once.
            since = int(removed['ETag'].split('-v')[1].split('d')[0].split('-')[0])
            changes = self.api.get(f'/api/v2/events/{self.event.pk}/changes/?since={since}', secure=True,
                                   HTTP_X_DEVICE_ID='phone-p', **AUTH)
            self.assertEqual(changes.status_code, 200)
            self.assertGreater(changes.json().get('content_version', 0), since)

    def test_an_empty_flyer_tab_never_blocks_a_re_add(self):
        """IFICCK70 on dev: the saved list was [map, locations, flyer, notifications] with no flyer uploaded, so
        re-adding Schedule made five besides Home and the form refused it. Empty tabs don't count (batch 7 Q2)."""
        with patch('events.push._schedule'):
            Event.objects.filter(pk=self.event.pk).update(display_config={
                'tabs': ['map', 'locations', 'flyer', 'notifications']})
            response = self.save_tabs(['map', 'locations', 'schedule', 'flyer', 'notifications'])
            self.assertEqual(response.status_code, 200, response.content)
            self.event.refresh_from_db()
            self.assertIn('schedule', self.event.display_config['tabs'])
            self.assertIn('flyer', self.event.display_config['tabs'])  # kept: shown again once a flyer is uploaded
            _, tabs = self.preview_tabs()
            self.assertEqual(tabs[0], 'home')
            self.assertIn('schedule', tabs)
            self.assertNotIn('flyer', tabs)  # nothing to show
        from console import components as C
        html = C.render('app_layout', C.load(self.owner, 'app_layout', {'event_id': self.event.pk}))
        self.assertIn('left out automatically, shown again once there is something in it', html)
        self.assertIn('<input type="hidden" name="tabs" value="flyer">', html)


class UpdatesTabTests(DraftTestCase):
    """Owner bug (journey, Dec 8, 2026): the Updates tab reached attendees 2–5 min after the first update, with a
    later Publish. The published copy left it out while nothing was sent; a sent update bypasses the draft, so the
    attendees' bundle adds the tab back from live data, without a Publish."""

    def send(self, title='Gates open'):
        Notification.objects.create(event=self.event, title=title, body='Now', send_time=timezone.now(),
                                    sent=True, sent_at=timezone.now())
        drafts.sync(self.event.pk)

    def tabs(self, **kw):
        return self.bundle(**kw).json()['display']['tabs']

    def test_the_first_update_brings_the_tab_without_a_publish(self):
        self.assertNotIn('notifications', self.tabs(HTTP_X_ATTND_SECTIONS='2'))
        self.assertNotIn('notifications', self.tabs())
        self.send()
        self.assertEqual(self.tabs(HTTP_X_ATTND_SECTIONS='2'), ['home', 'locations', 'notifications'])
        self.assertEqual(self.tabs(), ['locations', 'notifications'])  # apps without sections: no Home

    def test_an_organizer_list_keeps_its_order_and_its_choice(self):
        Event.objects.filter(pk=self.event.pk).update(display_config={'tabs': ['notifications', 'locations']})
        self.event.refresh_from_db()
        drafts.publish(self.event, push=False)
        self.send()
        self.assertEqual(self.tabs(HTTP_X_ATTND_SECTIONS='2'), ['home', 'notifications', 'locations'])
        Event.objects.filter(pk=self.event.pk).update(display_config={'tabs': ['locations']})
        self.event.refresh_from_db()
        drafts.publish(self.event, push=False)
        self.send('Second')
        self.assertNotIn('notifications', self.tabs(HTTP_X_ATTND_SECTIONS='2'))  # the organizer left it out

    def test_the_tab_never_pushes_past_five(self):
        from events.display import restore_updates_tab
        display = {'tabs': ['home', 'map', 'locations', 'schedule', 'flyer'], 'default_tab': 'flyer',
                   'resolved_preset': 'standard'}
        restore_updates_tab(display, {}, True)
        # Five at most (fit_tabs): the flyer goes first, Updates stays; the default follows.
        self.assertEqual(display['tabs'], ['home', 'map', 'locations', 'schedule', 'notifications'])
        self.assertEqual(display['default_tab'], 'home')

    def test_app_layout_lets_the_organizer_keep_updates_before_the_first(self):
        from console import components as C
        html = C.render('app_layout', C.load(self.owner, 'app_layout', {'event_id': self.event.pk}))
        box = next(line for line in html.split('<li') if 'value="notifications"' in line)
        self.assertNotIn('disabled', box)
        self.assertIn('checked', box)
        self.assertIn('the apps show it after the first one', box)


class VersionNamesOneBundleTests(DraftTestCase):
    """Journey bug (run 48458673887, Dec 10, 2026): a sent update (or a status change) synced the draft's number to
    attendees with the old content, then Publish reused that number for the new content: the phones holding it got
    304 and never saw the Publish. A Publish always takes a new number, past every number attendees were served."""

    def served(self, **kw):
        r = self.bundle(**kw)
        return r, r['ETag']

    def edit(self, name):
        self.stage.name = name
        self.stage.save()

    def send(self, title='Gates open'):
        Notification.objects.create(event=self.event, title=title, body='Now', send_time=timezone.now(),
                                    sent=True, sent_at=timezone.now())  # the signal bumps and syncs

    def set_status(self, status):
        event = Event.objects.get(pk=self.event.pk)
        event.status = status
        event.save()

    def assert_publish_reaches(self, etag, versions, name):
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
        r = self.bundle(HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(r.status_code, 200)  # not 304: the phone holding the synced copy gets the Publish
        self.assertEqual([loc['name'] for loc in r.json()['locations']], [name])
        self.assertGreater(r.json()['content_version'], max(versions))
        self.assertNotEqual(r['ETag'], etag)
        return r.json()['content_version']

    def test_edit_then_sent_update_then_publish(self):
        self.edit('Big Stage')
        self.send()
        r, etag = self.served()  # the app fetches the synced copy: old content, the update, the draft's number
        self.assertEqual([loc['name'] for loc in r.json()['locations']], ['Main Stage'])
        self.assertEqual([n['title'] for n in r.json()['notifications']], ['Gates open'])
        synced = r.json()['content_version']
        self.assertEqual(synced, Event.objects.get(pk=self.event.pk).content_version)
        self.assertEqual(self.bundle(HTTP_IF_NONE_MATCH=etag).status_code, 304)  # nothing new yet
        self.assert_publish_reaches(etag, [synced], 'Big Stage')
        self.assertEqual(drafts.changes(self.event), [])

    def test_the_events_number_is_the_bundles_after_a_sync(self):
        self.edit('Big Stage')
        self.send()
        for sections in ('0', '2'):
            data = self.bundle(HTTP_X_ATTND_SECTIONS=sections).json()
            self.assertEqual(data['event']['content_version'], data['content_version'])
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
        data = self.bundle(HTTP_X_ATTND_SECTIONS='2').json()
        self.assertEqual(data['event']['content_version'], data['content_version'])

    def test_with_sections_too(self):
        self.edit('Big Stage')
        self.send()
        r, etag = self.served(HTTP_X_ATTND_SECTIONS='2')
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
        r = self.bundle(HTTP_IF_NONE_MATCH=etag, HTTP_X_ATTND_SECTIONS='2')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([loc['name'] for loc in r.json()['locations']], ['Big Stage'])

    def test_edit_then_status_change_then_publish(self):
        self.edit('Big Stage')
        self.set_status(Event.STATUS_ARCHIVED)
        r, etag = self.served()
        self.assertEqual(r.json()['event']['status'], 'archived')
        self.assertEqual([loc['name'] for loc in r.json()['locations']], ['Main Stage'])
        self.assert_publish_reaches(etag, [r.json()['content_version']], 'Big Stage')

    def test_paid_and_listing_changes_sync_too(self):
        self.edit('Big Stage')
        event = Event.objects.get(pk=self.event.pk)
        event.public = not event.public
        event.save()
        r, etag = self.served()
        self.assertEqual([loc['name'] for loc in r.json()['locations']], ['Main Stage'])
        self.assert_publish_reaches(etag, [r.json()['content_version']], 'Big Stage')

    def test_sync_without_a_draft_edit_then_publish(self):
        self.send()
        r, etag = self.served()
        self.edit('Big Stage')  # the edit comes after the sync this time
        self.assert_publish_reaches(etag, [r.json()['content_version']], 'Big Stage')

    def test_versions_only_go_up_and_each_names_one_bundle(self):
        seen = {}  # version -> the attendee body (without the live overlay's notifications)
        last = 0

        def look():
            nonlocal last
            data = self.bundle().json()
            v = data['content_version']
            self.assertGreaterEqual(v, last)
            last = v
            body = json.dumps({k: data[k] for k in ('locations', 'schedule', 'event')}, sort_keys=True)
            self.assertEqual(seen.setdefault(v, body), body, f'version {v} named two bundles')
            pb = drafts.published(self.event)
            self.assertLessEqual(pb.version, Event.objects.get(pk=self.event.pk).content_version)

        look()
        for step in range(3):
            self.edit(f'Stage {step}')
            look()
            self.send(f'Update {step}')
            look()
            self.set_status(Event.STATUS_ARCHIVED if step % 2 == 0 else Event.STATUS_PUBLISHED)
            look()
            before = last
            drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
            look()
            self.assertGreater(last, before)
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)  # a Publish with nothing new still moves on
        before = last
        look()
        self.assertGreater(last, before)

    def test_publish_updates_the_callers_copy(self):
        self.send()  # synced: the Publish takes the next number
        event = Event.objects.get(pk=self.event.pk)
        self.edit('Big Stage')
        self.send('Again')
        event.refresh_from_db()
        drafts.publish(event, push=False)
        self.assertEqual(event.content_version, drafts.published(event).version)
        event.save()  # the caller's later save keeps the new number
        self.assertGreaterEqual(Event.objects.get(pk=self.event.pk).content_version, drafts.published(event).version)

    def test_a_publish_without_a_sync_keeps_the_drafts_number(self):
        self.edit('Big Stage')
        draft = Event.objects.get(pk=self.event.pk).content_version
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
        self.assertEqual(drafts.published(self.event).version, draft)
        self.assertEqual(Event.objects.get(pk=self.event.pk).content_version, draft)

    def test_plan_suggestions_made_for_the_synced_number_stay_current(self):
        self.send()
        version = Event.objects.get(pk=self.event.pk).content_version
        Event.objects.filter(pk=self.event.pk).update(plan_suggestions={'version': version, 'items': [], 'source': 'ai'})
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
        event = Event.objects.get(pk=self.event.pk)
        self.assertEqual(event.content_version, version + 1)
        self.assertEqual(event.plan_suggestions['version'], event.content_version)  # no AI rewrite for a renumber

    def test_the_publish_push_goes_to_attendees(self):
        from events import push
        self.edit('Big Stage')
        self.send()
        drafts.publish(Event.objects.get(pk=self.event.pk), push=False)
        event = Event.objects.get(pk=self.event.pk)
        self.assertEqual(event.content_version, drafts.published(event).version)
        with patch('events.push.notify_previews') as previews, patch('events.push.notify_content_updated') as everyone, \
                patch('django.db.close_old_connections'), patch('events.plan_suggestions.schedule'):
            push._send_content_push(self.event.pk)
        everyone.assert_called_once()
        previews.assert_not_called()
        self.assertEqual(everyone.call_args[0][0].content_version, drafts.published(event).version)
