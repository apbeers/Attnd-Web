"""
Tests for AI import / refresh. Claude (attnd.testing.fake_claude), httpx and Google Places are mocked — no network calls.
"""

import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone as django_timezone

from attnd.testing import fake_claude
from events.content import restore
from events.models import Event, EventRevision, Location, ScheduledItem
from scrape import diff, jobs
from scrape.models import Change, ChangeSet, IngestJob
from scrape.service import _normalize, scrape_event


def _sample_data(**overrides):
    base = {
        "name": "Test County Fair",
        "description": "The best fair in the county.",
        "address": "123 Fair Ln, Testville, TX 75001",
        "latitude": 32.7767,
        "longitude": -96.7970,
        "timezone": "America/Chicago",
        "start_time": "2026-07-04T18:00:00",
        "end_time": "2026-07-04T23:00:00",
        "locations": [
            {"existing_id": None, "name": "Main Stage", "snippet": "Live music all day long.",
             "description": "The main performance area.", "category": "Stage",
             "website": "https://example.com/stage", "image_url": "https://example.com/stage.jpg",
             "address": "123 Fair Ln", "latitude": 32.7768, "longitude": -96.7971},
            {"existing_id": None, "name": "Food Court", "snippet": "All your favourite fair foods.",
             "description": "Over 30 vendors.", "category": "Food", "website": None, "image_url": None,
             "address": "", "latitude": None, "longitude": None},
        ],
        "schedule": [
            {"existing_id": None, "name": "Opening Act", "description": "Kick off the fair.",
             "start_time": "2026-07-04T18:00:00", "end_time": "2026-07-04T19:00:00",
             "location_name": "Main Stage", "tags": ["Music"]},
            {"existing_id": None, "name": "Welcome", "description": "",
             "start_time": "2026-07-04T17:30:00", "end_time": None, "location_name": None, "tags": []},
        ],
        "removed_location_ids": [],
        "removed_item_ids": [],
        "notes": "",
    }
    base.update(overrides)
    return base


class RunJobsInline:
    """Mixin: run queued jobs synchronously when the transaction commits."""

    def run_queued(self, fn, *args, **kwargs):
        with patch("scrape.jobs._start_background", side_effect=lambda jid: jobs.run_job(jid)):
            with self.captureOnCommitCallbacks(execute=True):
                return fn(*args, **kwargs)


# ---------------------------------------------------------------------------
# Create jobs (the console's AI import; the old homepage trial endpoints are gone)
# ---------------------------------------------------------------------------

class CreateJobTests(RunJobsInline, TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", "owner@example.com", "pw")

    def _run(self, tz="America/Chicago", data=None, side_effect=None):
        kwargs = {"side_effect": side_effect} if side_effect else {"return_value": data or _sample_data()}

        def create():
            job = IngestJob.objects.create(kind=IngestJob.KIND_CREATE, trigger=IngestJob.TRIGGER_CONSOLE,
                                           created_by=self.owner, urls=["https://example.com"], timezone=tz)
            jobs.enqueue(job)
            return job

        with patch("scrape.jobs.scrape_event", **kwargs):
            job = self.run_queued(create)
        job.refresh_from_db()
        return job

    def test_happy_path_creates_a_draft_event_for_its_owner(self):
        job = self._run()
        self.assertEqual(job.status, IngestJob.DONE)
        event = job.event
        self.assertEqual(event.user, self.owner)
        self.assertEqual(event.status, Event.STATUS_DRAFT)
        self.assertFalse(event.public)
        self.assertFalse(event.paid)
        self.assertEqual(event.timezone, "America/Chicago")
        self.assertEqual(event.location_set.count(), 2)
        self.assertEqual(event.scheduleditem_set.count(), 2)
        self.assertEqual(EventRevision.objects.filter(event=event).count(), 1)

    def test_naive_times_are_event_local(self):
        event = self._run(tz="UTC").event
        # 18:00 in Chicago (CDT, UTC-5) == 23:00 UTC
        self.assertEqual(event.start_time.astimezone(django_timezone.UTC).hour, 23)

    def test_unknown_coordinates_stay_null(self):
        self.assertIsNone(self._run().event.location_set.get(name="Food Court").latitude)

    def test_item_without_location_is_kept(self):
        event = self._run().event
        self.assertIsNone(event.scheduleditem_set.get(name="Welcome").location)
        self.assertEqual(event.scheduleditem_set.get(name="Opening Act").location.name, "Main Stage")

    def test_missing_start_time_falls_back_to_first_item_and_notes_it(self):
        job = self._run(data=_sample_data(start_time=None))
        self.assertIn("start time", job.result["notes"])
        self.assertEqual(job.event.start_time, job.event.scheduleditem_set.order_by("start_time").first().start_time)

    def test_value_error_marks_job_failed(self):
        job = self._run(side_effect=ValueError("No content found."))
        self.assertEqual(job.status, IngestJob.FAILED)
        self.assertIn("No content", job.error)

    def test_unexpected_error_marks_job_failed(self):
        self.assertEqual(self._run(side_effect=RuntimeError("boom")).status, IngestJob.FAILED)

    def test_the_old_trial_endpoint_is_gone(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post("/scrape/", data="{}", content_type="application/json",
                                          secure=True).status_code, 404)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class ServiceTests(TestCase):
    @patch("scrape.service.gather_sources", return_value="Some event page text")
    def test_scrape_event_returns_normalized_dict(self, _crawl):
        with fake_claude(_sample_data()):
            data = scrape_event("https://example.com")
        self.assertEqual(data["name"], "Test County Fair")
        self.assertEqual(len(data["schedule"]), 2)

    @patch("scrape.service.gather_sources", return_value="text")
    @patch("scrape.detail_fill.targets", return_value=[])  # the detail-fill pass has its own tests (tests_crawler)
    def test_refresh_sends_current_state(self, _targets, _crawl):
        with fake_claude(_sample_data()) as claude:
            scrape_event(urls=["https://example.com"], current={"event": {"name": "X"}, "locations": [], "schedule": []})
        self.assertIn("REFRESHING", claude.last["system"][0]["text"])
        self.assertIn("CURRENT DATA", claude.last["messages"][0]["content"][0]["text"])
        self.assertEqual(claude.last["model"], "claude-haiku-5-5")

    def test_attachments_are_sent_as_image_and_document_blocks(self):
        with fake_claude(_sample_data()) as claude:
            scrape_event(attachments=[{"name": "a.png", "mime": "image/png", "data": b"x"},
                                      {"name": "b.pdf", "mime": "application/pdf", "data": b"y"}])
        types = [p["type"] for p in claude.last["messages"][0]["content"]]
        self.assertEqual(types, ["text", "image", "document"])  # the image's file name goes before it
        self.assertEqual(claude.last["messages"][0]["content"][0]["text"], "[image: a.png]")

    @patch("scrape.service.gather_sources", return_value="")
    def test_empty_crawl_raises_value_error(self, _crawl):
        with self.assertRaises(ValueError):
            scrape_event("https://example.com")

    @patch("scrape.service.gather_sources", return_value="text")
    def test_bad_json_raises_value_error(self, _crawl):
        with fake_claude("not json"), self.assertRaises(ValueError):
            scrape_event("https://example.com")

    def test_normalize_accepts_legacy_nested_items_and_zero_coords(self):
        data = _normalize({"name": "X", "latitude": 0, "longitude": 0, "locations": [
            {"name": "Stage", "latitude": 0, "longitude": 0,
             "scheduled_items": [{"name": "Act", "description": "", "start_time": ""}]}]})
        self.assertIsNone(data["latitude"])
        self.assertIsNone(data["locations"][0]["latitude"])
        self.assertEqual(data["schedule"][0]["location_name"], "Stage")
        self.assertIsNone(data["schedule"][0]["start_time"])

    def test_a_schema_the_api_refuses_falls_back_to_a_submit_tool(self):
        """Batch 5: Third Thursday's refresh failed with "Claude returned no JSON." The event schema is too large a
        grammar for structured output, and the old fallback (JSON in the prompt) depended on the model's text."""
        import anthropic
        import httpx

        from attnd import claude as C
        from attnd.testing import tool_reply
        C._TOO_LARGE.clear()
        refused = anthropic.BadRequestError('the compiled grammar is too large', response=httpx.Response(
            400, request=httpx.Request('POST', 'https://api.anthropic.com/v1/messages')), body=None)
        with fake_claude(refused, tool_reply(_sample_data())) as claude:
            data = scrape_event(text="Fair on Saturday", details=False)
        self.assertEqual(data["name"], "Test County Fair")
        self.assertNotIn("format", claude.last["output_config"])
        self.assertEqual(claude.last["tools"][0]["name"], "submit")
        self.assertEqual(claude.last["tool_choice"], {"type": "auto"})  # (forced tool use isn't allowed with thinking)
        # Remembered: the next call goes straight to the tool.
        with fake_claude(tool_reply(_sample_data())) as claude:
            scrape_event(text="Fair on Saturday")
        self.assertEqual(len(claude.calls), 1)
        self.assertIn("tools", claude.calls[0])
        C._TOO_LARGE.clear()


# ---------------------------------------------------------------------------
# Diff / apply / rollback
# ---------------------------------------------------------------------------

class DiffTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("org", "org@example.com", "pw")
        self.event, _ = diff.create_event_from_extraction(
            _sample_data(), self.user, status=Event.STATUS_PUBLISHED, public=True)
        self.stage = self.event.location_set.get(name="Main Stage")
        self.food = self.event.location_set.get(name="Food Court")
        self.act = self.event.scheduleditem_set.get(name="Opening Act")

    def _refreshed(self, **overrides):
        data = _sample_data(**overrides)
        for loc in data["locations"]:
            loc["existing_id"] = {"Main Stage": self.stage.id, "Food Court": self.food.id}.get(loc["name"])
        return data

    def test_identical_extraction_produces_no_changes(self):
        self.assertEqual(diff.compute_changes(self.event, self._refreshed()), [])

    def test_time_change_is_proposed_and_not_minor(self):
        data = self._refreshed()
        data["schedule"][0]["existing_id"] = self.act.id
        data["schedule"][0]["start_time"] = "2026-07-04T18:30:00"
        changes = diff.compute_changes(self.event, data)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["op"], "update")
        self.assertIn("start_time", changes[0]["data"])
        self.assertFalse(changes[0]["minor"])

    def test_description_change_is_minor(self):
        data = self._refreshed()
        data["locations"][0]["description"] = "Now with more seating."
        (change,) = diff.compute_changes(self.event, data)
        self.assertTrue(change["minor"])

    def test_empty_values_never_blank_existing_data(self):
        data = self._refreshed()
        data["locations"][0]["website"] = None
        data["locations"][0]["description"] = ""
        self.assertEqual(diff.compute_changes(self.event, data), [])

    def test_locked_field_is_a_conflict(self):
        self.stage.description = "Hand-written"
        self.stage.locked_fields = ["description"]
        self.stage.save()
        (change,) = diff.compute_changes(self.event, self._refreshed())
        self.assertEqual(change["conflict_fields"], ["description"])

    def test_new_location_and_item_linked_by_ref(self):
        data = self._refreshed()
        data["locations"].append({"existing_id": None, "name": "Kids Zone", "snippet": "", "description": "",
                                  "category": "Kids", "website": None, "image_url": None, "address": "",
                                  "latitude": None, "longitude": None})
        data["schedule"].append({"existing_id": None, "name": "Face painting", "description": "",
                                 "start_time": "2026-07-04T19:00:00", "end_time": None,
                                 "location_name": "Kids Zone", "tags": []})
        changes = diff.compute_changes(self.event, data)
        cs = diff.save_changeset(self.event, None, changes)
        self.assertEqual(cs.summary, "1 new location, 1 new schedule item")
        applied = diff.apply_changeset(cs, diff.default_decisions(cs), user=self.user)
        self.assertEqual(applied, 2)
        item = self.event.scheduleditem_set.get(name="Face painting")
        self.assertEqual(item.location.name, "Kids Zone")
        cs.refresh_from_db()
        self.assertEqual(cs.status, ChangeSet.APPLIED)

    def test_rejecting_new_location_leaves_item_unlinked(self):
        data = self._refreshed()
        data["locations"].append({"existing_id": None, "name": "Kids Zone", "snippet": "", "description": "",
                                  "category": None, "website": None, "image_url": None, "address": "",
                                  "latitude": None, "longitude": None})
        data["schedule"].append({"existing_id": None, "name": "Face painting", "description": "",
                                 "start_time": "2026-07-04T19:00:00", "end_time": None,
                                 "location_name": "Kids Zone", "tags": []})
        cs = diff.save_changeset(self.event, None, diff.compute_changes(self.event, data))
        item_change = cs.changes.get(entity="item")
        diff.apply_changeset(cs, {item_change.id: {"accept": True, "fields": None}})
        self.assertIsNone(self.event.scheduleditem_set.get(name="Face painting").location)
        self.assertFalse(self.event.location_set.filter(name="Kids Zone").exists())

    def test_removal_requires_evidence_and_applies(self):
        data = self._refreshed(removed_location_ids=[{"id": self.food.id, "reason": "Listed as cancelled"}])
        data["locations"] = [data["locations"][0]]
        changes = diff.compute_changes(self.event, data)
        (change,) = changes
        self.assertEqual(change["op"], "delete")
        cs = diff.save_changeset(self.event, None, changes)
        diff.apply_changeset(cs, diff.default_decisions(cs))
        self.assertFalse(Location.objects.filter(pk=self.food.pk).exists())

    def test_field_level_accept(self):
        data = self._refreshed()
        data["locations"][0]["description"] = "New description"
        data["locations"][0]["snippet"] = "New snippet"
        cs = diff.save_changeset(self.event, None, diff.compute_changes(self.event, data))
        ch = cs.changes.get()
        diff.apply_changeset(cs, {ch.id: {"accept": True, "fields": ["snippet"]}})
        self.stage.refresh_from_db()
        self.assertEqual(self.stage.snippet, "New snippet")
        self.assertEqual(self.stage.description, "The main performance area.")

    def test_apply_bumps_version_once_and_saves_revision(self):
        before = self.event.content_version
        data = self._refreshed()
        data["locations"][0]["description"] = "A"
        data["locations"][1]["description"] = "B"
        cs = diff.save_changeset(self.event, None, diff.compute_changes(self.event, data))
        diff.apply_changeset(cs, diff.default_decisions(cs))
        self.event.refresh_from_db()
        self.assertEqual(self.event.content_version, before + 1)
        self.assertEqual(self.event.revisions.count(), 2)

    def test_restore_revision(self):
        revision = self.event.revisions.get()
        self.stage.delete()
        self.event.scheduleditem_set.all().delete()
        restore(revision)
        self.assertEqual(self.event.location_set.count(), 2)
        self.assertEqual(self.event.scheduleditem_set.count(), 2)
        self.assertEqual(self.event.scheduleditem_set.get(name="Opening Act").location.name, "Main Stage")


class RefreshJobTests(RunJobsInline, TestCase):
    def setUp(self):
        self.user = User.objects.create_user("org", "org@example.com", "pw")
        self.event, _ = diff.create_event_from_extraction(
            _sample_data(), self.user, status=Event.STATUS_PUBLISHED, public=True,
            source_urls=["https://example.com"])
        self.stage = self.event.location_set.get(name="Main Stage")

    def _run_refresh(self, data):
        job = IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event)
        with patch("scrape.jobs.scrape_event", return_value=data):
            self.run_queued(jobs.enqueue, job)
        job.refresh_from_db()
        return job

    def test_refresh_creates_changeset(self):
        data = _sample_data()
        data["locations"][0]["existing_id"] = self.stage.id
        data["locations"][0]["description"] = "Updated"
        Event.objects.filter(pk=self.event.pk).update(update_mode=Event.UPDATE_REVIEW)
        self.event.refresh_from_db()
        job = self._run_refresh(data)
        self.assertEqual(job.status, IngestJob.DONE)
        cs = ChangeSet.objects.get(pk=job.result["changeset_id"])
        self.assertEqual(cs.status, ChangeSet.PENDING)
        self.assertEqual(job.result["pending"], 1)

    def test_new_events_watch_and_apply_automatically_by_default(self):
        event = Event.objects.create(name="New", event_code="DEFLT1", start_time=django_timezone.now(), user=self.event.user)
        self.assertEqual((event.refresh_schedule, event.update_mode), (Event.REFRESH_WATCH, Event.UPDATE_AUTO))

    def test_auto_accept_minor(self):
        self.event.update_mode = Event.UPDATE_MINOR
        self.event.save()
        data = _sample_data()
        data["locations"][0]["existing_id"] = self.stage.id
        data["locations"][0]["description"] = "Updated"
        data["schedule"][0]["start_time"] = "2026-07-04T20:00:00"  # not minor → stays pending
        job = self._run_refresh(data)
        self.stage.refresh_from_db()
        self.assertEqual(self.stage.description, "Updated")
        self.assertEqual(job.result["auto_applied"], 1)
        self.assertEqual(job.result["pending"], 1)

    def test_automatic_mode_keeps_locked_fields_waiting_in_review(self):
        """Batch 5 (dev's Third Thursday): the organizer set the dates by hand; the website says another day. In
        automatic mode the rest of the event update applies, and the dates wait in Review instead of vanishing."""
        Event.objects.filter(pk=self.event.pk).update(locked_fields=["start_time", "end_time"])
        self.event.refresh_from_db()
        data = _sample_data(description="New words", start_time="2026-07-02T18:00:00", end_time="2026-07-02T23:00:00")
        data["locations"][0]["existing_id"] = self.stage.id
        data["locations"][1]["existing_id"] = self.event.location_set.get(name="Food Court").id
        job = self._run_refresh(data)
        self.event.refresh_from_db()
        self.assertEqual(self.event.description, "New words")
        self.assertEqual(self.event.start_time.day, 4)  # the hand-set date stays
        waiting = Change.objects.filter(changeset_id=job.result["changeset_id"], status=Change.PENDING,
                                        entity=Change.ENTITY_EVENT).get()
        self.assertEqual(set(waiting.data), {"start_time", "end_time"})
        self.assertEqual(set(waiting.conflict_fields), {"start_time", "end_time"})
        self.assertEqual(job.result["pending"], 1)

    def test_refresh_without_sources_fails_cleanly(self):
        self.event.source_urls = []
        self.event.save()
        job = IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event)
        jobs.run_job(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, IngestJob.FAILED)

    def test_stale_jobs_are_requeued_then_failed(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event, status=IngestJob.RUNNING,
                                       started_at=django_timezone.now() - timedelta(hours=1))
        with patch("scrape.jobs._start_background"):
            jobs.recover_stale()
            job.refresh_from_db()
            self.assertEqual(job.status, IngestJob.QUEUED)
            IngestJob.objects.filter(pk=job.pk).update(status=IngestJob.RUNNING,
                                                       started_at=django_timezone.now() - timedelta(hours=1))
            jobs.recover_stale()
            job.refresh_from_db()
            self.assertEqual(job.status, IngestJob.FAILED)


# ---------------------------------------------------------------------------
# expire_trial_events management command
# ---------------------------------------------------------------------------

class ExpireTrialEventsCommandTests(TestCase):

    def _make_trial_user(self):
        user, _ = User.objects.get_or_create(
            username="trialuser",
            defaults={"email": "trial@attnd.app"},
        )
        user.set_unusable_password()
        user.save()
        return user

    def _make_event(self, user, name, days_old):
        event = Event.objects.create(
            name=name,
            event_code=f"CODE{name[:8].upper().replace(' ', '')}",
            description="desc",
            latitude=0, longitude=0,
            start_time=django_timezone.now(),
            address="123 Main St",
            user=user,
        )
        # Back-date created_at to simulate age
        Event.objects.filter(pk=event.pk).update(
            created_at=django_timezone.now() - timedelta(days=days_old)
        )
        return event

    def test_deletes_expired_trial_events(self):
        trial_user = self._make_trial_user()
        old_event = self._make_event(trial_user, "Old Fair", days_old=8)
        call_command("expire_trial_events", verbosity=0)
        self.assertFalse(Event.objects.filter(pk=old_event.pk).exists())

    def test_keeps_recent_trial_events(self):
        trial_user = self._make_trial_user()
        new_event = self._make_event(trial_user, "New Fair", days_old=3)
        call_command("expire_trial_events", verbosity=0)
        self.assertTrue(Event.objects.filter(pk=new_event.pk).exists())

    def test_does_not_delete_non_trial_events(self):
        other_user = User.objects.create_user("organizer2", "org2@test.com", "pass")
        event = self._make_event(other_user, "Organizer Old Fair", days_old=10)
        call_command("expire_trial_events", verbosity=0)
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())

    def test_no_trialuser_exits_gracefully(self):
        # Should not raise even if trialuser doesn't exist
        call_command("expire_trial_events", verbosity=0)

    def test_outputs_success_message(self):
        import io
        trial_user = self._make_trial_user()
        self._make_event(trial_user, "Old Output Fair", days_old=8)
        out = io.StringIO()
        call_command("expire_trial_events", stdout=out)
        self.assertIn("Deleted", out.getvalue())


class WatchTests(TestCase):
    """The website watcher: cheap fingerprints, AI only on change, rate limits."""

    def setUp(self):
        from django.contrib.auth.models import User
        self.user = User.objects.create_user("w", "w@example.com", "pw")
        now = django_timezone.now()
        self.event = Event.objects.create(
            name="Fest", event_code="WATCH1", start_time=now + timedelta(hours=2), user=self.user,
            source_urls=["https://fest.example/"], refresh_schedule=Event.REFRESH_WATCH)
        self.pages = {"https://fest.example/": '<html><body><h1>Fest</h1><p>Main stage 7pm</p>'
                                              '<script>var t=12345</script></body></html>'}
        self.requests = []

    def http(self):
        import httpx

        def handler(request):
            self.requests.append(request)
            body = self.pages.get(str(request.url))
            if body is None:
                return httpx.Response(404)
            etag = '"' + str(abs(hash(body))) + '"'
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304, headers={"etag": etag})
            return httpx.Response(200, text=body, headers={"content-type": "text/html", "etag": etag})
        return httpx.Client(transport=httpx.MockTransport(handler))

    def check(self, minutes=0):
        from scrape import watch
        return watch.check_event(self.event, django_timezone.now() + timedelta(minutes=minutes), client=self.http())

    def test_first_check_baselines_without_ai(self):
        with patch("scrape.jobs._start_background"):
            result = self.check()
        self.assertEqual(result["changed"], [])
        self.assertFalse(IngestJob.objects.exists())

    def test_unchanged_pages_use_304_and_volatile_bits_are_ignored(self):
        with patch("scrape.jobs._start_background"):
            self.check()
            self.check(10)
            self.assertEqual(self.requests[-1].headers.get("if-none-match") is not None, True)
            # Only a script changed: what readers see is the same, so no AI.
            self.pages["https://fest.example/"] = self.pages["https://fest.example/"].replace("12345", "99999")
            self.assertEqual(self.check(20)["changed"], [])
        self.assertFalse(IngestJob.objects.exists())

    def test_a_real_change_queues_one_ai_update_for_that_page_only(self):
        with patch("scrape.jobs._start_background"):
            self.check()
            self.pages["https://fest.example/"] = self.pages["https://fest.example/"].replace("7pm", "8pm")
            result = self.check(10)
            self.assertTrue(result["queued"])
            job = IngestJob.objects.get()
            self.assertEqual((job.trigger, job.urls), (IngestJob.TRIGGER_WATCH, ["https://fest.example/"]))
            # Still unread and a job is queued: no second job.
            self.assertFalse(self.check(20)["queued"])
        self.assertEqual(IngestJob.objects.count(), 1)

    def test_rate_limits(self):
        from scrape import watch
        now = django_timezone.now()
        IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event, trigger=IngestJob.TRIGGER_WATCH,
                                 status=IngestJob.DONE, created_at=now - timedelta(minutes=5))
        self.assertEqual(watch._may_run_ai(self.event, now)[0], False)  # minimum gap
        self.assertEqual(watch._may_run_ai(self.event, now + timedelta(minutes=20))[0], True)
        with self.settings(WATCH_MAX_AI_RUNS_PER_DAY=1):
            self.assertEqual(watch._may_run_ai(self.event, now + timedelta(minutes=20))[0], False)

    def test_watch_job_reads_only_changed_pages_and_marks_them_read(self):
        from scrape import watch
        with patch("scrape.jobs._start_background"):
            self.check()
            self.pages["https://fest.example/"] = self.pages["https://fest.example/"].replace("7pm", "8pm")
            self.check(10)
        job = IngestJob.objects.get()
        data = {"name": "Fest", "locations": [], "schedule": [], "notes": "", "source_pages": []}
        with patch("scrape.jobs.scrape_event", return_value=data) as scrape:
            jobs.run_job(job.id)
        self.assertEqual(scrape.call_args.kwargs["crawl"], False)
        page = self.event.source_pages.get()
        self.assertFalse(page.has_pending_change)
        with patch("scrape.jobs._start_background"):
            self.assertEqual(watch.check_event(self.event, django_timezone.now() + timedelta(minutes=40),
                                               client=self.http())["changed"], [])

    def test_check_interval_follows_the_event(self):
        from scrape import watch
        start = self.event.start_time
        self.assertEqual(watch.check_interval(self.event, start - timedelta(days=30)), timedelta(hours=6))
        self.assertEqual(watch.check_interval(self.event, start - timedelta(days=3)), timedelta(hours=1))
        self.assertEqual(watch.check_interval(self.event, start), timedelta(minutes=10))
        self.assertIsNone(watch.check_interval(self.event, start + timedelta(days=3)))


@override_settings(GOOGLE_PLACES_API_KEY='test-key')
class RoomsTests(TestCase):
    """API-034: rooms inside the event's venue are never looked up on Google; a single venue pins none of them."""

    HYATT = '300 Reunion Blvd E, Dallas, TX 75207'

    def setUp(self):
        cache.clear()

    def summit(self, *rooms):
        return {'name': 'Product Summit', 'address': self.HYATT,
                'locations': [{'name': n, 'address': a} for n, a in rooms]}

    def enrich(self, data, rooms=False):
        from prospects import import_eval
        from scrape import service
        geo = import_eval.Geo({'geo': [{'q': ['300 reunion'], 'pin': [32.7745, -96.8085]},
                                       {'q': ['salon'], 'only': 'places', 'pin': [40.0, -75.0]},
                                       {'q': ['ballroom'], 'only': 'places', 'pin': [40.0, -75.0]},
                                       {'q': ['art museum'], 'only': 'places', 'pin': [32.7752, -96.8079]}]})
        with patch('httpx.request', geo.request):
            return service._enrich_with_places(service._normalize(data), 'test-key', area='Dallas, TX',
                                               rooms=rooms), geo

    def test_looks_like_room(self):
        from scrape.service import looks_like_room, single_venue
        for name in ('Grand Ballroom', 'Salon A', 'Room 204', 'Level 2', 'Track B', 'Main Stage', '204', 'B', '2B',
                     'Hall C', 'Executive Suite'):
            self.assertTrue(looks_like_room({'name': name}, self.HYATT), name)
        for name in ('Dallas Museum of Art', 'Klyde Warren Park', 'Food Truck Alley', 'Campus Theatre', ''):
            self.assertFalse(looks_like_room({'name': name}, self.HYATT), name)
        self.assertTrue(looks_like_room({'name': 'Salon A', 'address': '300 Reunion Blvd E, Dallas'}, self.HYATT))
        self.assertFalse(looks_like_room({'name': 'Music Hall', 'address': '909 1st Ave, Dallas'}, self.HYATT),
                         'a hall with its own address is its own building')
        self.assertTrue(single_venue(self.summit(('Salon A', ''), ('Ballroom B', self.HYATT))))
        self.assertFalse(single_venue(self.summit(('Salon A', ''), ('Dallas Museum of Art', ''))))
        self.assertFalse(single_venue(self.summit(('Salon A', ''))), 'one place says little')

    def test_rooms_are_not_searched_on_google(self):
        out, geo = self.enrich(self.summit(('Salon A', ''), ('Grand Ballroom', self.HYATT), ('Art Museum', '')))
        self.assertEqual((out['latitude'], out['longitude']), (32.7745, -96.8085))
        pins = {loc['name']: (loc['latitude'], loc['longitude']) for loc in out['locations']}
        self.assertNotEqual(pins['Salon A'], (40.0, -75.0))
        self.assertNotEqual(pins['Grand Ballroom'], (40.0, -75.0))
        self.assertEqual(pins['Art Museum'], (32.7752, -96.8079))

    def test_a_single_venue_pins_only_the_event(self):
        out, geo = self.enrich(self.summit(('Salon A', ''), ('Art Museum', '')), rooms=True)
        self.assertEqual((out['latitude'], out['longitude']), (32.7745, -96.8085))
        self.assertTrue(all(loc['latitude'] is None for loc in out['locations']))
        self.assertNotIn('places_text', geo.http_calls)

    def test_the_import_option_reaches_the_job_and_switches_the_map_off(self):
        user = User.objects.create_user('sv', 'sv@example.com', 'pw')
        client = Client()
        client.force_login(user)
        with patch('scrape.jobs.enqueue') as enqueue:
            client.post(reverse('console:event_new'), {'mode': 'ai', 'ai-text': 'Summit in Salon A and Salon B',
                                                  'ai-single_venue': 'on'})
        job = enqueue.call_args.args[0]
        self.assertEqual(job.result['hints'], {'single_venue': True})

    def test_a_schedule_only_event_never_geocodes_new_places(self):
        user = User.objects.create_user('sv2', 'sv2@example.com', 'pw')
        event = Event.objects.create(name='S', event_code='SVX', user=user, start_time=django_timezone.now(),
                                     display_config={'map': False})
        changes = [{'entity': 'location', 'op': 'create', 'data': {'name': 'Hall Z', 'address': '1 Main St'}}]
        with patch('scrape.service._enrich_with_places') as enrich:
            jobs._geocode_new_locations(event, changes)
        enrich.assert_not_called()


class ExtractionWithoutNameTests(TestCase):
    """Journey #53 on dev (Dec 14, 2026): the import's submit-tool answer had no event name, while the same sources read
    fine a minute later. The generator unwraps a wrapped answer and reads once more before giving up."""

    EVENT = {'name': 'Lantern Nights', 'locations': [], 'schedule': []}

    def test_unwrap_extraction(self):
        from scrape import service
        self.assertEqual(service.unwrap_extraction(self.EVENT)['name'], 'Lantern Nights')
        self.assertEqual(service.unwrap_extraction({'event': self.EVENT})['name'], 'Lantern Nights')
        self.assertEqual(service.unwrap_extraction({'input': json.dumps(self.EVENT)})['name'], 'Lantern Nights')
        self.assertEqual(service.unwrap_extraction(json.dumps({'event': self.EVENT}))['name'], 'Lantern Nights')
        self.assertIsNone(service.unwrap_extraction({'locations': [], 'schedule': []}))
        self.assertIsNone(service.unwrap_extraction({'name': ''}))
        self.assertIsNone(service.unwrap_extraction({'a': self.EVENT, 'b': self.EVENT}))
        self.assertIsNone(service.unwrap_extraction('not json'))
        self.assertIsNone(service.unwrap_extraction(None))

    def test_a_nameless_answer_is_read_once_more(self):
        from scrape import service
        answers = [({'locations': [], 'schedule': [{'name': 'x'}]}, 0), (dict(self.EVENT), 0)]
        with patch.object(service, 'structured_dropping_images', side_effect=answers) as call:
            data = service._extract('Lantern Nights on the square, Dec 18.')
        self.assertEqual(call.call_count, 2)
        self.assertEqual(data['name'], 'Lantern Nights')

    def test_two_nameless_answers_still_say_no_event(self):
        from scrape import service
        answers = [({'locations': []}, 0), ({'schedule': []}, 0)]
        with patch.object(service, 'structured_dropping_images', side_effect=answers) as call:
            with self.assertRaisesMessage(ValueError, 'could not find an event'):
                service._extract('Nothing here.')
        self.assertEqual(call.call_count, 2)

    def test_a_wrapped_answer_needs_no_second_read(self):
        from scrape import service
        with patch.object(service, 'structured_dropping_images', return_value=({'event': dict(self.EVENT)}, 0)) as call:
            self.assertEqual(service._extract('Lantern Nights.')['name'], 'Lantern Nights')
        self.assertEqual(call.call_count, 1)


class PastEditionRefreshTests(TestCase):
    """Third Thursday (production event 238, Dec 15, 2026): its website still showed the November 19, 2026 edition
    ("Stay tuned for 2027 schedule") while the event was on its next edition, January 21, 2027. The refresh proposed
    moving the event and its art-crawl item back onto that past evening, with "This edition took place on November
    19, 2026." in the description. An upcoming event keeps its dates; the notes say why."""

    def setUp(self):
        from zoneinfo import ZoneInfo
        self.tz = ZoneInfo("America/Chicago")
        self.user = User.objects.create_user("org", "org@example.com", "pw")
        self.event, _ = diff.create_event_from_extraction(
            _sample_data(), self.user, status=Event.STATUS_PUBLISHED, public=True)
        today = django_timezone.localdate()
        self.upcoming = (today + timedelta(days=37)).isoformat()
        self.past = today - timedelta(days=26)
        start = django_timezone.make_aware(django_timezone.datetime.fromisoformat(f"{self.upcoming}T17:00:00"), self.tz)
        self.event.start_time, self.event.end_time = start, start + timedelta(hours=3)
        self.event.description = "A free art crawl, every other month. 2027 dates aren't announced yet."
        self.event.save()
        self.event.scheduleditem_set.all().delete()
        self.crawl = ScheduledItem.objects.create(event=self.event, name="Art crawl", start_time=start,
                                                  end_time=start + timedelta(hours=3))

    def _site_shows_past_edition(self):
        day = f"{self.past:%B} {self.past.day}, {self.past.year}"
        return _sample_data(
            description=f"A free art crawl, every other month. This edition took place on {day}.",
            start_time=f"{self.past.isoformat()}T17:00:00", end_time=f"{self.past.isoformat()}T20:00:00",
            locations=[],
            schedule=[{"existing_id": self.crawl.id, "name": "Art crawl", "description": "Pop in and out of venues.",
                       "start_time": f"{self.past.isoformat()}T17:00:00",
                       "end_time": f"{self.past.isoformat()}T20:00:00", "location_name": None, "tags": []}],
            notes="The sources show the past edition.")

    def test_upcoming_event_is_not_moved_back_onto_the_past_edition(self):
        data = self._site_shows_past_edition()
        changes = diff.compute_changes(self.event, data)
        event_change = next((c for c in changes if c["entity"] == "event"), None)
        if event_change:
            self.assertNotIn("start_time", event_change["data"])
            self.assertNotIn("end_time", event_change["data"])
            # The description written about the past edition's date isn't proposed; the estimated-dates line is said
            # afresh from the rhythm (EstimatedDatesRefreshTests).
            self.assertEqual(event_change["data"]["description"]["new"],
                             "A free art crawl, every other month. 2027 dates aren't announced yet; it runs every "
                             "other month.".replace("2027", str(self.event.start_time.year)))
        (item,) = [c for c in changes if c["entity"] == "item"]
        self.assertNotIn("start_time", item["data"])
        self.assertNotIn("end_time", item["data"])
        self.assertEqual(item["data"]["description"]["new"], "Pop in and out of venues.")  # the rest still comes
        self.assertIn(f"Kept the event on ", data["notes"])
        self.assertIn(f"{self.past:%B} {self.past.day}, {self.past.year} edition", data["notes"])
        self.assertTrue(data["notes"].startswith("The sources show the past edition."))

    def test_description_without_the_past_date_is_still_proposed(self):
        data = self._site_shows_past_edition()
        data["description"] = "A free community art crawl in South Main Village, every other month."
        (event_change,) = [c for c in diff.compute_changes(self.event, data) if c["entity"] == "event"]
        self.assertEqual(set(event_change["data"]), {"description"})

    def test_a_newer_edition_still_moves_the_event(self):
        later = (django_timezone.localdate() + timedelta(days=100)).isoformat()
        data = self._site_shows_past_edition()
        data.update(start_time=f"{later}T17:00:00", end_time=f"{later}T20:00:00")
        (event_change,) = [c for c in diff.compute_changes(self.event, data) if c["entity"] == "event"]
        self.assertIn("start_time", event_change["data"])
        self.assertTrue(data["notes"].startswith("The sources show the past edition. The sources now give the next "
                                                 "edition's dates"), data["notes"])
        self.assertNotIn("aren't announced", event_change["data"]["description"]["new"])  # the estimate is over

    def test_a_past_event_still_takes_its_sources_dates(self):
        self.event.start_time -= timedelta(days=120)
        self.event.end_time -= timedelta(days=120)
        self.event.save()
        (event_change,) = [c for c in diff.compute_changes(self.event, self._site_shows_past_edition())
                           if c["entity"] == "event"]
        self.assertIn("start_time", event_change["data"])


def _third_thursday_after(day):
    """The first third Thursday of an every-other-month rhythm at least 10 days after `day` (a date)."""
    from scrape import edition
    return edition.next_after(edition.Rule("every_other_month", 3, 3), None, day + timedelta(days=10)) or \
        edition.next_after(edition.Rule("monthly", 3, 3), None, day + timedelta(days=10))


class ThirdThursdayRefreshBase(RunJobsInline, TestCase):
    """Production event 238 (Third Thursday, thirdthursdayftw.org, Dec 15, 2026) as its refresh found it: on an
    estimated next edition, with the pre-round-6 line "… dates aren't announced yet; usually mid-November" in its
    about text and in every venue's details, and The Bearded Lady describing Amphibian Stage's artist and address."""

    def setUp(self):
        from zoneinfo import ZoneInfo
        self.tz = ZoneInfo("America/Chicago")
        self.user = User.objects.create_user("org", "org@example.com", "pw")
        day = _third_thursday_after(django_timezone.localdate())
        self.year = day.year
        self.stale = f"{self.year} dates aren't announced yet; usually mid-November."
        self.line = f"{self.year} dates aren't announced yet; it runs every other month, on the third Thursday."
        start = django_timezone.make_aware(django_timezone.datetime(day.year, day.month, day.day, 17), self.tz)
        self.event = Event.objects.create(
            name="Third Thursday", event_code="TTREF1", user=self.user, status=Event.STATUS_PUBLISHED,
            timezone="America/Chicago", start_time=start, end_time=start + timedelta(hours=3),
            address="South Main Village, S Main St, Fort Worth, TX 76104", update_mode=Event.UPDATE_REVIEW,
            source_urls=["https://thirdthursdayftw.org"],
            description=f"Third Thursday is a free community art crawl held every other month in South Main Village. "
                        f"{self.stale}",
            context={"about": f"Organized by volunteers. {self.stale}"})
        self.amphibian = Location.objects.create(
            event=self.event, name="Amphibian Stage", category="Venue", address="120 S Main St., Fort Worth, TX, 76104",
            snippet="Theatre on S Main St.", description=f"Amphibian Stage is a Third Thursday venue on S Main St. "
                                                         f"{self.stale}",
            context={"about": "Hosted at the November 19, 2026 edition: artist Pam Powell."})
        self.bearded = Location.objects.create(
            event=self.event, name="The Bearded Lady", category="Venue", address="300 Bryan Ave, Fort Worth, TX",
            snippet="Gastropub on Bryan Ave.",
            description="The Bearded Lady is a gastropub on Bryan Ave. Listed as the venue for artist Pam Powell at 120 "
                        f"S Main St. {self.stale}",
            context={"about": "Hosted at the November 19, 2026 edition: artist Pam Powell, artist Jo Lee."})
        self.kelly = Location.objects.create(
            event=self.event, name="Robert Kelly, Artist", category="Venue",
            address="120 St Louis Ave., STE 112 Fort Worth, TX", snippet="Artist studio on St Louis Ave.",
            description="Robert Kelly, Artist, is a venue at 120 St Louis Ave, Suite 112, showing his work.")

    def refreshed(self, **edition):
        """What the refresh's model gave: the site still on the November edition (kept off by the past-edition
        fix), the stale line copied back into the venue it rewrote."""
        return _normalize({
            "name": "Third Thursday",
            "description": "Third Thursday is a free community art crawl held every other month in South Main Village.",
            "address": self.event.address, "timezone": "America/Chicago",
            "start_time": None, "end_time": None,
            "edition": {"year_shown": 2026, "recurrence": {"frequency": "every_other_month", "weekday": "thursday",
                                                           "ordinal": "third", "evidence": "every-other-month"},
                        **edition},
            "locations": [{"existing_id": self.bearded.id, "name": "The Bearded Lady", "snippet": "Gastropub on Bryan Ave.",
                           "description": "The Bearded Lady is a gastropub on Bryan Ave. Listed as the venue for artist "
                                          f"Pam Powell at 120 S Main St. {self.stale}",
                           "category": "Venue", "address": "300 Bryan Ave, Fort Worth, TX", "tags": []}],
            "schedule": [], "notes": "The site says to stay tuned for the next schedule.",
        })

    def by_target(self, changes):
        """Update changes by their row: "event", or a place's id."""
        return {"event" if c["entity"] == "event" else c["target_id"]: c for c in changes if c["op"] == "update"}


class EstimatedDatesRefreshTests(ThirdThursdayRefreshBase):
    """The refresh says the estimated-dates line afresh (scrape.estimated.for_refresh), as the import does."""

    def test_the_stale_line_is_rewritten_from_the_rhythm(self):
        data = self.refreshed()
        changes = self.by_target(diff.compute_changes(self.event, data))
        event = changes["event"]["data"]
        self.assertEqual(event["description"]["new"], "Third Thursday is a free community art crawl held every other "
                                                      f"month in South Main Village. {self.line}")
        self.assertEqual(event["context"]["new"]["about"], f"Organized by volunteers. {self.line}")
        # The line is the event's: no venue says it (production had the stale one in every venue's details).
        self.assertEqual(changes[self.amphibian.id]["data"]["description"]["new"],
                         "Amphibian Stage is a Third Thursday venue on S Main St.")
        self.assertNotIn("announced", changes[self.bearded.id]["data"]["description"]["new"])
        self.assertIn("still on estimated dates", data["notes"])

    def test_a_locked_description_is_a_conflict(self):
        Event.objects.filter(pk=self.event.pk).update(locked_fields=["description"])
        Location.objects.filter(pk=self.amphibian.pk).update(locked_fields=["description"])
        self.event.refresh_from_db()
        changes = self.by_target(diff.compute_changes(self.event, self.refreshed()))
        self.assertIn("description", changes["event"]["conflict_fields"])
        self.assertIn("description", changes[self.amphibian.id]["conflict_fields"])
        self.assertNotIn("context", changes["event"]["conflict_fields"])

    def test_an_announced_edition_ends_the_estimate(self):
        later = (self.event.start_time + timedelta(days=7)).date().isoformat()
        changes = self.by_target(diff.compute_changes(self.event, self.refreshed(
            next_status="announced", next_start_date=later, evidence=f"Next Third Thursday: {later}")))
        self.assertEqual(changes["event"]["data"]["description"]["new"],
                         "Third Thursday is a free community art crawl held every other month in South Main Village.")
        self.assertNotIn("announced", json.dumps(changes["event"]["data"]["context"]["new"]))

    def test_an_event_without_the_line_is_left_alone(self):
        for row in [self.event, self.amphibian, self.bearded]:
            row.description = row.description.replace(f" {self.stale}", "")
            row.save()
        self.event.context = {"about": "Organized by volunteers."}
        self.event.save()
        data = self.refreshed()
        data["locations"] = []
        changes = diff.compute_changes(self.event, data)
        self.assertEqual([c["label"] for c in changes], ["The Bearded Lady"])  # only the other fix
        self.assertNotIn("estimated", data["notes"])

    def test_the_review_has_the_rewrite_and_its_note(self):
        job = IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, event=self.event)
        with patch("scrape.jobs.scrape_event", return_value=self.refreshed()):
            self.run_queued(jobs.enqueue, job)
        job.refresh_from_db()
        cs = ChangeSet.objects.get(pk=job.result["changeset_id"])
        event_change = cs.changes.get(entity="event")
        self.assertTrue(event_change.data["description"]["new"].endswith(self.line))
        self.assertIn("still on estimated dates", cs.notes)
        decisions = diff.default_decisions(cs)
        diff.apply_changeset(cs, decisions, user=self.user)
        self.event.refresh_from_db()
        self.assertTrue(self.event.description.endswith(self.line))
        self.assertNotIn("usually", json.dumps([self.event.description, self.event.context] + [
            [loc.description, loc.snippet, loc.context] for loc in self.event.location_set.all()]))


class ForeignVenueRefreshTests(ThirdThursdayRefreshBase):
    """A venue's details about another venue's artist and address are proposed for removal."""

    def test_the_bearded_ladys_sentence_about_amphibian_stage_goes(self):
        data = self.refreshed()
        changes = self.by_target(diff.compute_changes(self.event, data))
        bearded = changes[self.bearded.id]["data"]
        self.assertEqual(bearded["description"]["new"], "The Bearded Lady is a gastropub on Bryan Ave.")
        # The artist it named leaves its edition label too; its own artist stays.
        self.assertEqual(bearded["context"]["new"]["about"], "Hosted at the November 19, 2026 edition: artist Jo Lee.")
        self.assertIn("gave another place's address", data["notes"])

    def test_a_venue_giving_its_own_address_keeps_it(self):
        changes = self.by_target(diff.compute_changes(self.event, self.refreshed()))
        self.assertNotIn(self.kelly.id, changes)
        self.assertNotIn("context", changes[self.amphibian.id]["data"])  # Pam Powell is Amphibian Stage's

    def test_an_address_no_place_has_but_not_the_venues_own_goes(self):
        self.amphibian.description = "Amphibian Stage is a theatre. Artist Sam Ng shows at 500 W Magnolia Ave."
        self.amphibian.save()
        changes = self.by_target(diff.compute_changes(self.event, self.refreshed()))
        self.assertEqual(changes[self.amphibian.id]["data"]["description"]["new"], "Amphibian Stage is a theatre.")

    def test_a_locked_place_is_a_conflict(self):
        Location.objects.filter(pk=self.bearded.pk).update(locked_fields=["description", "context"])
        self.event.refresh_from_db()
        changes = self.by_target(diff.compute_changes(self.event, self.refreshed()))
        self.assertEqual(sorted(changes[self.bearded.id]["conflict_fields"]), ["context", "description"])
