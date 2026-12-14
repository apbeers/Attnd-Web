---
kind: shared-spec
summary: My schedule, the one stored list both apps keep: entries, sources and reasons, reminders, organizer changes, migration, the heart, sections, proposals and Undo, the derived day view, sharing.
read-when: changing My schedule, the heart, reminders, the planner's proposals or the Undo history in either app
owns:
---
# My schedule (shared rules)

My schedule is the attendee's one personal list per event, on the device only. It replaces likes (hearts) and any
stored plan: the planner, the assistant, shared plans and the heart all change My schedule, and everything that
shows a plan (the day timeline, live hints, the Lock Screen follow) is derived from it. No server or API change is
involved beyond the usage metrics (API-009) and share links (API-015). Each app's doc says how it implements this:
iOS `docs/features/my-schedule.md`, Android `docs/features/my-schedule.md`. The planner's own rules (scores,
reasons, meals, pace) are in [`glance.md`](glance.md); the chat, proposal cards and plan editing in
[`assistant.md`](assistant.md).

## 1. Entries

My schedule is a list of entries, unique by (kind, id), first kept, at most **300**.

| Field | Meaning |
|---|---|
| `kind` | `item` (a schedule item: its time is the organizer's) or `place` (a location) |
| `id` | the item's or location's id |
| `at` | places only: the chosen start; none = a **saved place** without a time |
| `minutes` | places only: how long; none = **45**; decoded clamped to 5…720 |
| `reminder` | minutes before the start; none = the default **15**, `0` = off; choices `5, 10, 15, 30, 60, 0` (a decoded value outside them → none) |
| `fingerprint` | items only: `Planner.fingerprint` when added or last kept: `name|start|effective end|location id` (ISO times) |
| `source` | who added it: `you` (default, also for unknown or missing values), `planner`, `assistant`, `shared`; written only when not `you` |
| `reason` | why ("Because Jazz Trio is in your schedule", "Lunch break", "In a shared plan"): trimmed, blank → none, cut to **80** characters |

Decoding is lenient: unknown keys are ignored, an entry without a valid `kind` or `id` is dropped (the rest kept),
unreadable text is an empty schedule. Stored next to it, per event: the **planner preferences**
(`SchedulePreferences`: `pace` relaxed / balanced / packed, `kid_friendly`, `max_walk_minutes` (> 0), `liked_tags` /
`disliked_tags` (lowercased), `meals` (lunch / dinner wanted), `earliest` / `latest` (HH:MM); all optional, lenient),
the **check-offs** (a set of item ids, outside the Undo history) and the **Undo history** (§6). Kept after leaving the
event; never stored in screenshot mode.

**Hearts mirror My schedule**: the hearted item set = the item entries, the hearted location set = the place entries.
Everything that read hearts (search's My Schedule list, the Places / Map chip, the planner's must-includes, the
assistant, the Lock Screen follow, reminders) follows My schedule. Storage keys, identifiers and the API-009 metric
names keep "heart" / "plan"; user-facing text never says "like" or "plan" for the list ("My Schedule", "schedule").

## 2. Changes and metrics

- **Add** an item: nothing if it is already there. **Add** a place: at a time or saved without one; a place already
  there gets the new time and/or length (no metric).
- **Remove** an entry. **Move** a place to a new time, or to none ("Just Save It"); items can't be moved.
- **Reminder**: a typed value that isn't a choice goes to the nearest choice ("20 min" → 15; ties go to the smaller);
  zero or negative → off.
- **API-009**: `schedule_item_heart` / `location_heart` on a real add, `schedule_item_unheart` / `location_unheart` on
  a real remove (detail = the id), and only then: never for a time, length or reminder change, the migration, a
  rejoin or restoring the stored state. An Undo counts the adds and removes it reverses (items before places, ids
  ascending). Never counted in screenshot mode.
- A new item entry gets its fingerprint from the current bundle (or from the next one when there is none).

## 3. Organizer changes

For each item entry with a fingerprint (entries without one are taken as they are):
- the item left the bundle → **cancelled**: "X was cancelled." (the name from the fingerprint, else "An item");
- the fingerprint differs and the start changed → **moved**: "X moved to 8:00 PM." (event time zone);
- otherwise → **changed**: "X changed.".

They show at the top of the Schedule tab's My Schedule section with **Keep** (not for cancelled: stores the new
fingerprint), **Remove** (cancelled: drops the entry without a metric; otherwise a normal remove) and **Find Another**
(a swap proposal in Ask Attnd, §6, when the on-device model is there and the item isn't cancelled; else the search
sheet with the item's name).

## 4. The heart

Everywhere an item or place appears (rows, cards, detail toolbars, search results, the map card, peeks, chat cards,
Home):
- **Outline heart** = not in My schedule (accessibility "Add to my schedule"): a tap adds it at once with a haptic and
  an Undo toast "X added to My Schedule"; a place is saved **without a time** (no "When?").
- **Filled heart** in the accent colour = in it ("In my schedule"): a tap opens the entry's menu:
  **Set a Time…** / **Change Time…** (places only), **Remind Me** (5 min / 10 min / 15 min / 30 min / 1 hour / Off;
  "N min before", "1 hour before"; default 15), **Remove from My Schedule** (with an Undo toast "X removed from My
  Schedule").
- **"When?"** (only when asked for: the menu, a place detail), message "Pick a time for it in your schedule, or keep
  it saved without one.": today's times from now + the walk (only within walking range) + 5 min, rounded up to the
  quarter hour, then every 30 min until midnight in the event's zone, at most **8**; the first that overlaps no
  timed entry still running (45 min long, the place itself excluded) is marked "7:15 PM (Suggested)", else the first.
  Then **Just Save It** (no time yet) / **No Time, Just Save It** (it has one), and Cancel.
- A time is only ever set when asked (that dialog, the chat: "add Taco Row at 7"; a clock time is on the moved
  entry's day, else today in the event's zone, or tomorrow when that is more than 30 min past) or by a proposal's meal
  break.

## 5. Where it shows

- **Rows**: item entries with a start and places with a time, by start, then name, then id; an item ends at its
  effective end (else start + 1 h), a place at `at + minutes`; a row has ended when its end ≤ now.
- **Schedule tab**: first a **My Schedule** section (organizer changes, then the timed rows, upcoming and in progress
  first, ended ones dimmed at the end), then **Saved Places** (places without a time); each hidden while empty and
  while searching (while My schedule is entirely empty and not searching, one row with the same heart hint as Home's
  empty state takes its place, API-038), only when the `schedule_tab` layout's `my_schedule` is on (no layout: on), never in the map's
  side pane. Then the event's schedule in its style. No Liked chip.
- **Places / Map**: a **My Schedule** chip showing saved and timed places plus the places of My schedule's items
  (`MySchedule.placeIds`).
- **Home** `my_schedule` ("Up Next in My Schedule", also the chat's `my_schedule` block): the next rows that haven't
  ended, **3–5** (the component's limit clamped), as cards with time, place and walk; empty state **"Tap the heart
  on any item or place to add it to your schedule."** with a heart icon (outline, accent colour; iOS `heart`,
  Android `Icons.Outlined.FavoriteBorder`) (API-038; before: "Add things to your schedule to see them here"); a small "1 saved place" / "3 saved places" row that opens the saved places. The old
  `plan_today` and `liked` components draw it.
- **Clash check** before an add: timed rows not ended that overlap the new span (the entry itself excluded).
- **Reminders** per entry still ahead whose reminder isn't off: items "Prairie Lights in 15 min · 8 min walk", body
  "Main Stage · 7:30 PM"; timed places "Taco Row in 15 min · 3 min walk", body "In your schedule · 7:00 PM"; the walk
  only within walking range and more than 20 m away; soonest first (then item id, location id), at most **40**.
- The **Lock Screen follow** (Live Activity / Live Update) follows My schedule's items and timed places
  ([`glance.md`](glance.md)).

## 6. Proposals, Apply and one Undo history

**The planner is a function**: `propose(schedule, preferences, request?, bundle, now) → (plan, ScheduleProposal)`.
It plans with My schedule's items as the must-includes and its timed food places covering their meal breaks (a
place whose category or tags contain "food", timed in lunch 11:30–13:30 or dinner 17:30–19:30 of that day; the
`mealsCovered` slots go into `constraints.mealsDone`), the stored max walk when the request gives none; the planner's
rules and fixture numbers are unchanged. The result is diffed against My schedule (`MySchedule.proposal(plan,
explicit)`):
- **adds**: the plan's items not in My schedule, with the planner's reason; each meal break with a place that isn't
  already in My schedule at the break's start, as a timed place (the break's start, its length ≥ 5 min, reason
  "Lunch break" / "Dinner break"), at most once per place (a saved place gets the time, a timed one moves to it);
- **removes**, only on the plan's days: item entries with `source: planner` the plan no longer has, timed place
  entries with `source: planner` that are no meal break of the plan, and anything in `explicit` (what the request asked
  to drop: "drop the BBQ", an edit's excluded items). Never what the person added unasked.
- **pill text** "+5 items, +1 lunch break, −2 items" (U+2212 minus; meals by kind, lunch before dinner; "No change"
  when empty); **title** "Add 6 things to your schedule" / "Add 1 thing to your schedule", "Remove 2 things from your
  schedule", or "Change your schedule: <pill>"; **summary** `Planner.summary` of the plan.

**One flow**: new plans, edits (add / remove / move / constraints), versions, "swap the next thing", sequences,
shared plans ("Use this plan" / "Merge with mine": `source: shared`, reason "In a shared plan") and the like-clash /
running-late chips all produce a proposal → a **preview** (the proposal card; marks on the day timeline) → **Apply**
→ adds get the source (default `planner`) and their reason (an entry already there keeps who added it; a place gets
the new time), removes leave, fingerprints are filled, the plan's preferences are kept for later plans → **one
snapshot** on the Undo history. Cancel, "no" or any other turn drops a pending proposal. An empty plan says "Nothing
on the schedule fits that. Try another day or fewer limits."; a plan with nothing new "Everything that fits is
already in your schedule.".

**Undo history** per event: at most **20** snapshots of My schedule, newest last, unreadable text = empty. Applied
proposals, heart adds, removes and place time changes push one; reminders, check-offs, Keep and fingerprint fills
don't. "undo" typed, the Undo card and the Undo toast pop it (metrics as in §2).

## 7. The derived day view (never stored)

`MySchedule.dayPlan(bundle, preferences, checkedOff)` is the `Plan` the chat (Your Day / `my_day`, previews, plan
edits), live hints, running late, WhyNot, sharing and the Lock Screen follow read. Per event day (event zone) with a
timed item: My schedule's items laid out by `Planner.dayView` (walks, swap alternatives), the window widened to the
preferences' earliest / latest; its timed food places at lunch / dinner as meal breaks (first per kind per day, only on
days with an item); each item's own reason replaces the planner's; fingerprints from the current bundle; check-offs
limited to its items. Its constraints' `mealsDone` include the slots its timed food places cover (`mealsCovered`), and
an edit of it (`PlanEdit.keepingScheduleMeals`, in the plan editor's preview) keeps such a meal break when the re-solve
has none of that kind that day, so editing the day never plans another lunch over the person's own, drops it or moves
it. None without a timed item. Recomputed after every change, new bundle and load.

## 8. Migration (once per event, idempotent, no metrics)

On the first load of an event without a stored My schedule: hearted items → item entries, hearted places → saved
places (each sorted by id). Then, on any load while it exists, an older build's stored plan (the plan, else the
newest of its plan history; only for this event) is absorbed: planned items not in My schedule → `source: planner`
with the plan's reason; each meal break with a place → a timed place (`source: planner`, "Lunch break" / "Dinner
break"), or, for a saved place without a time, the break's time; the plan's preferences and constraints → the planner
preferences when none are stored; its check-offs added to the check-offs. My schedule is saved first, then the old
keys and files are deleted, so a crash in between re-runs it and a second run changes nothing. Fingerprints come from
the bundle.

## 9. Sharing My schedule

The Schedule tab's My Schedule header has a Share (QR) button while My schedule has an item: a sheet with the QR of
the API-015 `/p/<EVENT_CODE>/<payload>` link of every item in My schedule in time order (start, then id; no day;
places aren't in the payload), titled "Share My Schedule", the card "My schedule at <event>" with "5 items, read-only.
Friends can use it or merge it with theirs.", Share and Copy link; `share.created` is logged with target `plan`. A
shared day plan (the chat's Share) is titled "My schedule for Saturday" (its first day with an item).

## 10. Shared tests

The same cases on both apps over `PlannerFixture` / `AssistantFixture`: iOS `MyScheduleTests`, Android
`MyScheduleTest` (and `MyScheduleTextTest` for the words):

| Case | iOS | Android |
|---|---|---|
| Migration from likes and a plan | `testMigrationFromLikesAndPlan` | `migrationFromLikesAndPlan` |
| Legacy plan absorbed once, keys deleted | `testLegacyPlanMigrationIsIdempotent` | `migrationAbsorbsAnOlderBuildsPlanOnceAndDeletesIt` |
| Source / reason codec, lenient | `testSourceAndReasonCodecIsLenient` | `sourceAndReasonCodec`, `preferencesCodec` |
| Metrics only on membership changes | `testAddRemoveMetricsOnlyOnRealChanges` | `addRemoveMetricsOnlyOnRealChanges` |
| Times, reminders, rows | `testTimesRemindersAndRows` | `timesRemindersAndRows` |
| Clashes and "When?" times | `testClashesAndSuggestedTimes` | `clashesAndSuggestedTimes` |
| Propose: reasons, meals, must-includes, removals | `testProposeAddsWithReasonsAndMyScheduleItemsAreMustIncludes` | `proposeKeepsThePlannersNumbersAndProposesEdits`, `proposalsRemoveOnlyThePlannersEntriesUnlessAsked` |
| Undo history ≤ 20, hearts included | `testUndoHistoryKeepsTwentySnapshots` | `undoHistoryKeepsTwentySnapshotsHeartsIncluded` |
| Derived day view | `testDerivedDayPlanFromMySchedule` | `dayPlanIsDerivedFromMySchedule` |
| Reminders per entry | `testRemindersPerEntry` | `remindersPerEntry` |
| Organizer changes | `testOrganizerChanges` | `organizerChanges` |
| Map places include the items' places | `testMapPlaces_IncludeTheItemsPlaces` | `mapPlaces_includeTheItemsPlaces` |
| Meals covered by a timed food place | (in the propose case) | `mealsCoveredByATimedFoodPlace` |
| A meal break moves a timed food place | `testProposalMovesATimedFoodPlaceToItsMealBreak` | `proposalMovesATimedFoodPlaceToItsMealBreak` |
| Edits of the day view keep its food places | `testEditsOfMyScheduleKeepItsFoodPlaces` | `editsOfMyScheduleKeepItsFoodPlaces` (`PlanEditingTest`) |
| Remove's Undo toast, share titles | `testRemoveUndoToastText` | `undoAndOrganizerTexts`, `shareTitles` (`MyScheduleTextTest`) |

Proposal kinds previewing then applying as one Undo step: iOS `PlanProposalTests`, Android `PlanProposalTest`
(`everyProposalKindPreviewsThenAppliesAsOneUndoStep`).
