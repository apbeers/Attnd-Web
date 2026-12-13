---
kind: shared-spec
summary: Glance rules both apps implement: relative times, distance units, the compass arrow, walking estimates and routes, map glanceables, peek, the updates badge and banner, hearts in the UI, tags and urgent display, screenshot mode, events without a map.
read-when: changing glanceables, distances, the compass, walking, map pins, the updates badge or hearts in either app
owns:
---
# Glance (shared by iOS and Android)

Small, always-visible facts about the event: when things start, how far away they are and which way, how long the
walk is, what is on now, what is new. Everything here runs on the device from the bundle; the only server parts are
the API-009 heart metrics, API-010 tags and API-011 urgent announcements. Times are in the **event's** time zone,
never the device's; coordinates may be missing and `0,0` is unknown.

Related shared docs: [planner](planner.md) (the planner, plan requests, onboarding), [live-follow](live-follow.md)
(the Lock Screen follow and reminders), [my-schedule](my-schedule.md) (what a heart adds to), [search](search.md).

**Tests**, same cases on both apps (fixed now **Sat Nov 14, 2026, 2:00 PM, America/Chicago**, locale `en_US`; event
Sat Nov 14 – Sun Nov 15): iOS `AttndTests/GlanceTests.swift` (`GlanceTests`, plus `DisplayLogicTests` for the place
disclosure and walk map); Android `RelativeTimeTest`, `GeoTest`, `WalkingTest`, `GlanceTest`, `HeartsTest` on
`unit/GlanceFixture.kt`.

## 1. Relative start time

`relativeStart(start, end?, now, eventTimeZone)` → text. A missing end, or one not after the start, means
start + 1 h. Minutes always round down.

| When | Text |
|---|---|
| end ≤ now (ending exactly now is ended) | "Ended" |
| started < 1 min ago | "Started just now" |
| started < 1 h ago | "Started 20 min ago" |
| started ≥ 1 h ago | "Now" |
| starts in < 1 min | "Starting now" |
| < 60 min | "in 12 min" |
| < 6 h | "in 3 h 20 min", "in 3 h" (" 0 min" dropped) |
| same calendar day | "today 7:30 PM" |
| next calendar day | "tomorrow 7:30 PM" |
| < 7 calendar days | "in 3 days" |
| < 35 days | "in 1 week" / "in 2 weeks" (days ÷ 7) |
| < 12 calendar months | "in 1 month" / "in 4 months" (at least 1) |
| else | "in 1 year" / "in 2 years" |

Calendar days, months and years are counted in the event's zone. Never hours ≥ 6. The long form (details, peek)
adds " · ends 8:30 PM" to the started texts (" · ends Sun 1:00 AM" when the end is on another day).

Used by schedule rows (refreshed every 30 s), schedule details (long form), a place's schedule, the peek and the launch
screen's nearby events: the event's start, else the server's `starts_in_hours` turned into a date (never printed as
hours); a nearby event without an end lasts until the end of its first day. Search subtitles keep absolute times
("Sat 7:30 – 8:30 PM", [search](search.md)).

## 2. Distance and the compass arrow

- **Units** from the phone's region: US, GB, LR, MM → imperial, everywhere else metric.
  - imperial: feet under 0.1 mi, to the nearest 10 ft, at least 10 ("500 ft"); miles with one decimal under 10
    ("0.6 mi"; 9.96 → "10 mi"); whole miles above ("12 mi").
  - metric: metres under 1 km, nearest 10 m, at least 10 ("350 m"); km with one decimal under 10 ("1.2 km"); whole
    km above.
  - The locale's decimal separator, and its grouping for whole numbers ("1,200 km", "1.200 km" in German). Spoken forms for accessibility: "500 feet", "1 mile", "0.6 miles", "350 meters",
    "1.2 kilometers".
- **Distance**: haversine, R = 6,371,000 m. Under **20 m** the text is "Here" and there is no arrow.
- **Arrow**: rotation = bearing (user → target, initial great-circle bearing, true north) − device heading (true
  north), animated the short way round (359° → 1° turns +2°). Hidden without a heading, with a heading accuracy < 0
  (invalid), with approximate location only, or with a position fix worse than **100 m** (an unknown accuracy doesn't
  hide it). Heading updates at most about 5 per second.
- **Accessibility**: "Northeast, 0.6 miles": the 8-point compass point (each covers 45°, centred on 0°, 45°, …; north
  = 337.5° ..< 22.5°) and the spoken distance.
- **Where**: nearby events on the launch screen, place rows, cards and details, the map's selected-place card, place
  search results, the schedule detail's place row.
- **Battery**: position and heading run only while a screen that shows them is visible and the app is in the
  foreground; heading only for views that draw an arrow. Neither app asks for the permission from these views.

## 3. Walking

- **Estimate**: straight line × 1.2 at 1.3 m/s; whole minutes rounded up, at least 1 ("8 min", "1 h", "1 h 6 min").
- **Range**: walk times and routes only when the user is within **8 km** (≈ 5 mi) of the target.
- **Rows** (schedule rows, details, peek; always the estimate): "8 min walk", or "You're here" under 20 m.
- **Route on the map** (selected pin, with permission, within 8 km): the platform's walking route (never starts
  navigation; the Directions button opens the maps app for that) → the route line and "12 min walk · 0.6 mi". No
  route, offline, an error, or a route longer than **2.5 ×** the straight line (paths inside festival grounds aren't
  mapped) → a dashed straight line and "about 8 min walk". A route of length 0, without a time or with fewer than 2
  points counts as no route; the straight line counts as at least 1 m.
- **Cache**: one route per place, reused while the user is within **50 m** of where it was computed; failures aren't
  cached.
- **A place's detail** shows a small non-interactive walking map (route or dashed line, the user, the place's pin,
  framed to fit, the same card text and a Directions button) when the user is ≥ 20 m and ≤ 8 km away, not in
  screenshot mode (`PlaceWalkMap.shows`); a tap opens the Map tab on the place. Otherwise the plain directions button.
- The same estimate feeds the planner's gaps ([planner](planner.md) rule 6) and reminders
  ([live-follow](live-follow.md)).

## 4. Glanceables

- **Pins**: a live marker when an item is in progress at the place; "Next 7:30" (clock without AM/PM) when the next
  item there starts within **3 h**.
- **Now playing** strip under the map's chips: one chip per item in progress at a place with coordinates, "Main Stage ·
  Prairie Lights", ordered by start, then the organizer's place order, then item id; a tap selects the place. Hidden
  when nothing is on.
- **Place line** (rows, cards, detail): "Now: X · Next 8:30 Y", "Now: X" or "Next 8:30 Y" ("Next Sun 10:00 Y" when
  not today); Now = the earliest-starting item in progress there (ties: lower id), Next = the earliest not yet
  started; nothing when neither.
- **Place disclosure** (Places rows with schedule items): "1 event" / "3 events" listing the place's items that
  haven't ended inline (time, name, Now / "in 12 min", heart); "2 ended", greyed, when every one has ended; none
  without items.
- **Schedule rows**: the relative time (§1, every 30 s), a thin progress bar while in progress (elapsed ÷ length,
  0…1), the walk time (§3).
- **Peek**: a long press on a place or schedule row → a preview card with the key facts and Heart, Show on map, Open.

## 5. Updates badge and banner

- **Badge** on the Updates tab: updates with a send time after the tab was last seen; every dated update when it was
  never seen; an update without a send time never counts. While the tab is visible, seen = max(now, newest send time)
  (a server clock ahead of the device doesn't leave updates unread). Stored per event.
- **Banner**: the newest unread update (by send time, then id) sent less than **24 h** ago (exactly 24 h is over) shows as a dismissible card
  above every other tab; dismissing stores its id per event.
- **Urgent** announcements (API-011, `priority: urgent`; unknown priority = normal) are highlighted in the Updates
  list, the banner and the search detail (error colours, "Urgent", a warning icon). The newest urgent one sent within
  **12 h** and not dismissed (a send time less than **5 min** in the future, clock skew, still counts) takes the
  banner's place above every tab except Updates, in the error colours with its whole text (title 2 lines, body 4), and
  is Home's urgent card where Home's layout has one (swiped away with Undo). Dismissing either hides both; dismissals
  are stored per event by id, and the announcement stays in Updates. The Lock Screen side is in [live-follow](live-follow.md).

## 6. Hearts in the UI

A heart is the button that adds something to **My schedule** or opens its entry ([my-schedule](my-schedule.md) has
what an entry is). The UI says "My schedule", never "like"; identifiers, storage keys and metric names keep "heart".

- **Where**: schedule items and places in rows, cards, details, the map card, search results and the peek.
- **My Schedule chip**: on Places and the Map it filters to the places in My schedule (saved and timed places, plus
  the places of its items); the Schedule tab has its My Schedule section instead of a chip; the search sheet has a
  My Schedule suggestion.
- **Stored** on the device per event, in the platform backup, kept after leaving so a rejoin keeps them.
- **Usage** (API-009): `location_heart` / `location_unheart` (detail = location id), `schedule_item_heart` /
  `schedule_item_unheart` (detail = item id), through the usage reporter (same buckets, no device id).

## 7. Tags

Tags (API-010, `tags` on places and items) arrive lower case: filter and search them as sent, capitalise only the
first letter to show them ("Live music · Free").

## 8. Screenshot mode

No position or heading (no distances, arrows, walk times, routes or walk maps), no map glanceables (live markers,
"Next" labels, Now playing), no unread badge or update banner. Onboarding, the planner and the Lock Screen follow are
off too ([planner](planner.md), [live-follow](live-follow.md)).

Neither app has Siri / App Intents (beyond the Live Activity buttons), AppFunctions, Spotlight, home-screen widgets or
a venue arrival geofence.

## 9. Events without a map (API-034)

When the event has no map (`display.map` false, or missing with no place that has a valid coordinate;
[screens](screens.md) §7), every place glanceable that needs a coordinate is off: no distance, compass arrow, walk
time, route or walk map, no live markers or "Next" pin labels, no Now playing strip (it needs a place with a
coordinate), no "Show on map" in the peek and no "near you" order. Position and heading are never started, so the
location permission is never asked. Times, the updates badge and banner, hearts and tags are unchanged. The nearby
events on the launch screen still work: they use the event's own coordinate, which a schedule-only event keeps.
