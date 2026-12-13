---
kind: shared-spec
summary: Follow on Lock Screen both apps implement (iOS Live Activity, Android Live Update): what it follows, content, start, wake-ups, links and buttons, urgent announcements, reminders.
read-when: changing the Live Activity / Live Update, what it follows or shows, reminders or urgent announcements on the Lock Screen in either app
owns:
---
# Follow on Lock Screen and reminders (shared by iOS and Android)

"Follow on Lock Screen" keeps the event's day on the Lock Screen: what is on now, what is next and when, with a
countdown. iOS draws it as a **Live Activity** (ActivityKit), Android as a **Live Update** (a promoted ongoing
notification). It is computed on the device from the bundle and My schedule; the server only takes part for urgent
announcements (API-011) and the organizer's settings (API-027 `live_activity`). Never in screenshot mode. Times are in
the event's zone.

Related shared docs: [glance](glance.md) (relative times, walk estimate, urgent display in the app),
[my-schedule](my-schedule.md) (what is followed), [assistant](assistant.md) §6 (running late, the live hints).

**Tests**, the same cases on both apps on the planner fixture ([planner](planner.md): now Sat Nov 14, 2026, 10:00 AM,
America/Chicago, gates 10:00 AM): iOS `AttndTests/LiveFollowTests.swift` (`LiveFollowTests`), Android
`unit/LiveFollowTest.kt` (the same cases plus Android's notification texts). The pure rules are iOS
`LiveActivityPlanner` / `ReminderPlanner` in `LiveFollowLogic.swift` and Android `LiveFollow` in `domain/LiveFollow.kt`.

## 1. The setting

**Follow on Lock Screen** per event in Options, **on by default** (on from join; it appears from `startAt`, §2). Leaving the event ends it.
**Reminders** (§8) are their own per-event setting: the user's choice (the assistant's `reminders(on)` and its setting
card), else the same as Follow on Lock Screen. The organizer's notifications are a separate switch.

## 2. What it follows

- **Inputs** (API-027 `live_activity.follows`): `my_schedule` (default, and for unknown values) → My schedule's items
  and timed places; `everything` → every item of the day, no My schedule; `location` → only the items at
  `location_id` (an id the bundle doesn't have → `my_schedule`).
- **The day** (`followDay`): today while one of its items (or My schedule's timed places) hasn't ended, items still
  running from an earlier day counting for today; else the next event day with something left. Nothing left → no
  follow.
- **The source** that day: My schedule's items and timed places when one of them hasn't ended ("mine"), else every
  item of the day. The day's every item is kept as well for the "At the event" fallback below.
- **Start time** `startAt` = **3 h** before the first followed entry or the gates (the event's start when it falls on
  that day), whichever is first; `endAt` = the last followed end.
- **Decision**: nothing when there is no day or now ≥ `endAt`; **start now** from `startAt` on; else **schedule** at
  `startAt` when it is ≤ **36 h** ahead, else nothing yet (a later app open schedules it). **Nothing starts by itself
  before `startAt`**, in the foreground too: opening the app a day (or an hour) early schedules it, it doesn't show it.
  One already up stays for its day (the start can move later when My schedule changes).
- **Asked by the user** (`forced`): an explicit request starts it at once before `startAt`, but only when the followed
  day is today (the user's choice that day); a day ahead it stays scheduled. iOS has Options' Start Now (shown only
  then) and the "tap to follow" notification; Android has neither (no explicit start, see its doc).
  Tests: 3 h 1 min before the first entry → scheduled; exactly 3 h before → starts; a day ahead → scheduled, forced too.
  (See the app docs for how each app starts from the background.)

## 3. Content

Now and Next are always filled while anything is on (`content`):
- **Now** = My schedule's entry in progress (the one that started last; ties lowest id), else what's on at the event
  (`now_source` "event", shown as **"At the event"**): the item in progress nearest the user's position, else the
  earliest started.
- **Next / after** = My schedule's next two entries not started yet (minus the items skipped with **Skip**, and never
  Now's item), else the event's own next two (`next_source`).
- **Free until**: Next's start while following mine and nothing of mine is in progress ("Free until 3:00 · Next: X at
  Y").
- **Gates**: `opens_at` while the event's start is still ahead today ("Gates open 10:00 · First: X").
- **Day complete**: no Now and no Next → `day_complete` plus the count of the day's followed entries that ended (the
  end-of-day summary, "That's a wrap for today"); it stays **30 min** after the day's last end, then the follow ends.
- **Empty hint** while nothing is in My schedule and the day isn't complete: "Tap ♥ on anything and it shows here".
- **No direction, distance or walk from the user's position**: the apps pass no position (it would freeze between app
  visits). The fields stay decodable for older content.
- **Running late** ([assistant](assistant.md) §6, from My schedule's day view and the user's last position): while
  following My schedule and Next is the late item, `leave_by` and `late_state` (`leave_now` / `cant_make_it`) with
  the walk minutes: "Leave now" / "Running late". Both apps.
- **Organizer settings** (API-027): `buttons` (from `add`, `skip`, `map`; neither app draws `add`), `stale_text`
  (≤ 60 characters; null = "Open Attnd to update"), `urgent` (always true).
- **Stale** (`staleDate` / `staleAt`): 1 min after the next change (Now ends, Next starts, gates open), else 1 h on.
- **Theme** (API-023): the event's theme roles, else its accent; urgent stays red.
- Ordering of entries: by start, an item before a place at the same start, then id.

## 4. Updates

Recomputed on every applied bundle (so the silent `content_updated` push), My schedule / heart changes, Skip and the
other buttons, the setting, and when the app comes to the foreground; identical content is not re-sent. Countdowns and
progress tick by themselves (system timers / the chronometer). Neither app uses background location or a venue
geofence.

## 5. Links and buttons

- **Tap**: the urgent announcement → Updates at it; else Now's (else Next's) item → its detail, a timed place → the
  place's detail.
- **Map** → the Map tab on Next's (else Now's) place, with its walking route ([glance](glance.md) §3). Never shown
  when the event has no map (API-034, [screens](screens.md) §7): the server leaves `map` out of `buttons` then, and
  the apps drop it too for a bundle that still lists it.
- **Skip** → Next's item is skipped for the follow (stored per event); **Dismiss** on the urgent block.
- **No Heart / Add button** on the Lock Screen.
- Links for another event are ignored. The `…/plan` target opens the assistant.

## 6. Urgent announcements (API-011)

- An organizer marks a notification Urgent: the server sends it to every device of the event with a token (regardless
  of `subscribed`), high priority. iOS also gets an ActivityKit push to each registered `live_activity_token`
  (content state `{"urgent": {...}}` only, with an alert); Android gets the FCM data message `type=notification` +
  `priority=urgent` on its urgent channel ([`API_V2.md`](../../API_V2.md) → Push notifications).
- **The urgent block** (`urgent`): the bundle's newest urgent announcement sent within **12 h** and not dismissed,
  else the pushed one while it is within 12 h and not dismissed. It replaces the rest front and centre (title and
  body), shows even outside the followed day, and stays until **Dismiss** or 12 h. A send time slightly in the future
  (clock skew) still counts. A new urgent block alerts.

## 7. Options

"Follow on Lock Screen" (§1) and, where the app has it, a way to start it now. No "Tell me when I arrive".

## 8. Reminders

`reminders` (pure; the apps schedule them):
- One per **schedule item in My schedule** (minus the items skipped with **Skip**) at its own lead (`reminderMinutes`, default **15**, 0 = none) whose time is
  still ahead: title "Prairie Lights in 15 min · 8 min walk" (the walk from the last known position when it is ≥ 20 m
  and ≤ 8 km away, [glance](glance.md) §3), body "Main Stage · 7:30 PM" (just the time without a place).
- One per **timed place** of My schedule: "Taco Row in 15 min · 3 min walk", body "In your schedule · 7:00 PM"; a tap
  opens the place.
- Ids `attnd.reminder.<event>.<item>` / `attnd.reminder.<event>.p<place>`; soonest first (then item id, place id), at
  most **40**; recomputed whenever My schedule, the content or the setting change; none outside an event.
- Only while reminders are on (§1) and with the notification permission.
- **Delivered at its time** when it was waiting for it; one whose time had already passed when it appeared (an item
  added 10 min before its start with a 15 min lead) is never shown. How exactly the time is kept is per app (iOS
  schedules a local notification; Android shows it from an inexact alarm, up to 5 min early or, while its entry hasn't
  started, up to 15 min late).
