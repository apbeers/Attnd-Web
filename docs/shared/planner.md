---
kind: shared-spec
summary: The planner both apps implement (preferences, plan requests, TF-IDF similarity, scheduling rules 1–20, reasons, swap, summary, change detection) and the onboarding cards.
read-when: changing the planner, plan requests, the planner's example requests or onboarding in either app
owns:
---
# Planner and onboarding (shared by iOS and Android)

The planner turns a request ("Plan my Saturday around live music and BBQ") plus what is already in My schedule into a
day of items. The on-device model only **extracts preferences**; everything else is deterministic code, identical on
both apps, so the same bundle and request give the same plan. A plan is never stored: it is shown as a proposal of
edits to My schedule and applied there ([my-schedule](my-schedule.md) → One list). Plan edits, sharing and live help
are in [assistant](assistant.md); the walk estimate is [glance](glance.md) §3.

**Tests**, the same fixture and expected scores, items and times on both apps: a DEMO-like festival in
America/Chicago (CST, UTC−6), Sat Nov 14 – Sun Nov 15, 2026, gates 10:00 AM Saturday, now **Sat 10:00 AM**, DEMO
coordinates (the Info Booth has none), hearted 101 The Prairie Lights (7–8:30 PM) and 114 Neon Armadillo (8–9 PM),
which clash. iOS `AttndTests/PlannerFixture.swift`, `PlannerTests`, `PlanRequestTests`; Android
`unit/PlannerFixture.kt`, `PlannerTest`, `PlanRequestTest`. Expected summary of the default plan: "8 items, 10:00 AM –
11:00 PM, with a lunch break".

## 1. When the planner is offered

Only with the on-device model (Apple Intelligence / Gemini Nano) and never in screenshot mode. Without it there is no
planner, no plan card in onboarding and no plan requests; search and hearts work as always. When the model fails on a
request, the plain rules (§3) alone make the preferences.

## 2. Preferences

`PlanPreferences`: liked / disliked tags, liked / disliked categories, `similarTo` (schedule item ids named as
examples), days, earliest / latest (clock times), duration (minutes, "I've got 3 hours"), pace (relaxed / balanced /
packed), include meals, kid-friendly. Defaults: nothing set, pace balanced, both booleans false.

**The model prompt** (`PlanRequest.prompt`) asks for one JSON-shaped reply with the keys `liked_tags`,
`disliked_tags`, `liked_categories`, `disliked_categories`, `similar_to`, `days`, `earliest`, `latest`, `hours`,
`pace`, `include_meals`, `kid_friendly` and lists:
- NOW (weekday, date, `HH:MM` in the event's zone), DAYS (event days from today, with weekday names),
- TAGS (schedule and place tags, lower case, by use, ties alphabetical, at most **40**), CATEGORIES,
- HEARTED ("id name", when any), ITEMS (at most **60** upcoming items by start, "id name (tags)"), REQUEST.
- Temperature 0.

**Validation** (`PlanRequest.parse` for a JSON reply, the same checks for a structured reply): tags lower case and
only ones in the vocabulary; categories matched case-insensitively and given the event's spelling; `similar_to` only
schedule item ids (also "S103" / "[103]"); days only event days (`YYYY-MM-DD`), distinct, ascending; times `HH:MM`;
0 < hours ≤ 24 → minutes; pace one of the three, else balanced; booleans also as the string "true". Text that isn't
one JSON object (first `{` … last `}`) is no reply.

## 3. Plan requests

- **Recognised** (`PlanRequest.looksLikePlan`, on normalised text): plan / planner / planning / itinerary /
  highlights / "schedule me" / "build me" / "my" + a part of the day, "weekend" or a weekday; a number of hours
  ("3 hours", "2.5 hrs", "a couple of hours", not after "in"); "kid / kids / family friendly" + morning / afternoon /
  evening / day. Such a request makes a plan in place (action `plan_make`); anything else is a question. The search
  sheet never plans.
- **Plain rules** (`PlanRequest.heuristic`, normalised text, whole-phrase matches):
  - event tags and categories mentioned (plural "s" too) → liked; with "no", "not", "without", "avoid", "skip",
    "except", "hate" or "dislike" among the two words before → disliked;
  - schedule item names of 4+ characters → `similarTo`;
  - "today" / "tonight" (today), "tomorrow", weekday names (the first such event day from today); only event days;
  - "after / from 3pm" → earliest, "before / until / till / til / by 9" → latest (an hour 1–7 without am/pm is pm);
    without them "morning" → latest 12:00, "afternoon" → 12:00–17:00, "evening" / "tonight" / "night" → earliest
    17:00;
  - "3 hours" / "2.5 hrs" (0 < h ≤ 24), "an / one hour" 60, "a couple of / two hours" 120, "a few / three" 180, four
    240, five 300, six 360;
  - relaxed words (relaxed, relax, relaxing, chill, easy, slow, laid back, lazy) → relaxed, else packed words (packed,
    busy, everything, as much as, lots, full day, nonstop, non stop) → packed;
  - meal words (lunch, dinner, eat, eating, meal(s), food break(s), snack, brunch) → meals; kid words (kid(s), child,
    children, family, toddler(s)) → kid-friendly.
- **Merge** (`PlanRequest.merge(model, rules)`): tag, category and `similarTo` sets are unions, and a tag or category
  that is both liked and disliked stays disliked only; days, times and duration from the model when it gave them,
  else the rules'; the model's pace unless it is balanced, else the rules'; booleans OR. No model reply → the rules.
- **Example requests** (`PlanRequest.examples`, onboarding and the empty plan card), in order:
  1. "Plan my <weekday> around <tag 1> and <tag 2>": the two most used schedule tags (count per item, ties
     alphabetical), skipping general / free / music / demo and the family tags; "around <tag>" with one, "Plan my
     <weekday>" with none; the weekday of the first event day from today;
  2. "I've got 3 hours, show me the highlights";
  3. "Kid-friendly afternoon", only when an item has a family tag;
  4. the question "What's on near me right now?" (asked, not planned).

## 4. Similarity

TF-IDF cosine, the same on both apps (not a platform embedding, so plans match):
- document = item name + tags + its place's category + description + place name (else the item's location name);
- terms = words of the normalised text (NFD, marks dropped, lower case, letters and digits), ≥ 2 characters, minus
  the search stop words;
- idf = ln((1 + N) / (1 + df)) + 1 over the whole schedule; weight = count × idf; cosine with sums in sorted term
  order.

## 5. Scheduling rules

Rules 1–12 make a plan from preferences; 13–20 add the constraints of plan edits (`PlanConstraints`: pinned,
excluded, "I already ate", start at / done by, walk limit, pace, origin, more / less tags, group likes; [assistant](assistant.md)
§4). With no constraints, rules 13–20 change nothing. Android's `domain/Planner.kt` KDoc and iOS `Planner.swift`
carry the same list.

1. **Times**: an item's end is its end, or start + 1 h when missing / not after the start; its booked length is the
   whole minutes between (rounded down). `from` (now, or the re-plan time) is truncated to the minute. All dates and
   clock times are in the event's zone.
2. **Days**: the preference days that are event days on or after `from`'s date, ascending. With none, the first event
   day on or after `from`'s date that has a candidate.
3. **Window per day**: start = max(`from`, the day at `earliest` or 00:00). End = the day at `latest`, on the next day
   when `latest` < 06:00 or (`earliest` is set and `latest` ≤ `earliest`); without `latest` the next midnight. With a
   duration, end = min(end, start + duration). An empty window → no day.
4. **Candidates**: items starting that day (local date), start ≥ window start and end ≤ window end; with kid-friendly,
   items tagged with an adult tag (21+, 18+, adults, adults only, adult) are dropped unless hearted; items whose score
   is ≤ 0 are dropped unless hearted. Ordered by (start, end, id).
5. **Score**, integer milli-points `floor(x × 1000 + 0.5)`: x = 0.5 (a base, so a request with no likes still gets a
   plan) + 3·hearted + 2·S + M + K − 2·D. S = the highest similarity to a liked item (the hearted items and
   `similarTo`, never the item itself; 0 without any); M = 1 when a tag is liked, its place's category is liked
   (case-insensitive) or its place is hearted; K = 1 with kid-friendly and a family tag (kid-friendly, kids, family,
   all ages, family-friendly); D = 1 when a tag or the category is disliked. Each indicator counts once.
6. **Gap**: b may follow a when a.end + walk(a, b) + 5 min ≤ b.start. walk = 0 at the same place or when either has
   no coordinates, else the straight-line walk estimate in whole seconds, then whole minutes rounded up (≥ 1).
7. **Hearted items are must-include**: hearted candidates by (score desc, start, end, id); each is kept when it fits
   with every one kept before it (the gap rule both ways); otherwise it becomes an **"or instead"** of the
   earliest-starting kept item it clashes with (ties: lower id) and is left out.
8. **Pace**: span = max(window start, earliest candidate start) … min(window end, latest candidate end), in whole
   minutes; cap = max(floor(span × 50 / 70 / 90 % for relaxed / balanced / packed), booked minutes of the kept hearted
   items).
9. **Choice**: among the chains of candidates (in candidate order, each pair passing the gap rule) that contain every
   kept hearted item and book ≤ cap minutes, the highest total score; ties: fewer booked minutes, then fewer items,
   then the lexicographically smallest list of candidate positions (dynamic programming over (last item, booked
   minutes)).
10. **Meals** (include meals): for lunch 12:00–13:30 and dinner 18:00–19:30, clipped to the window and only on a day
    with planned items, a **45-minute** break at the earliest of {the clipped start, each planned end inside it},
    each rounded up to a 5-minute clock time, that ends by the clipped end and overlaps no planned item. It suggests
    the food place (category or a tag containing "food" after normalising) nearest the planned item that ended last
    before the break (ties: sort order, id), else the first food place by (sort order, id).
11. **Reasons**, the first that applies: "Picked by <n> of you" (group plans, n ≥ 2); "In your schedule" (hearted);
    "You added this" (pinned); "Because <name> is in your schedule" (S ≥ 0.2 from a hearted item); "Because you
    asked for <tag>" (the first liked tag in the item's tag order); "Because you asked for <category, lower case>";
    "At <place>, in your schedule" (hearted place); "Kid-friendly"; "Similar to <name>" (S ≥ 0.2 from a `similarTo`
    item); "Fits your day". The most similar item: highest S, then lower id.
12. **Swap alternatives** (≤ 3): the item's "or instead" items first, then other candidates of the day (not planned,
    not a left-out hearted item) that fit between the previous and next planned items by the gap rule, by (score
    desc, start, id). Swapping ignores the pace cap. Entries that start before the day's window start (frozen by a
    re-solve) stay as they are.
13. **Window and score with constraints**: window start = max(rule 3 start, the day at `startAt`); end = min(rule 3
    end, the day at `doneBy`, on the next day when `doneBy` < 06:00). With a duration the end is capped at anchor +
    duration (anchor = the window start, or in a re-solve the day's previous window start). x adds + 1 for a tag in
    `moreTags`, − 2 for a tag in `lessTags`, + `groupLikes[id]`; each once.
14. **Candidates with constraints**: excluded items are never candidates (even hearted or pinned); pinned items pass
    the kid-friendly and score ≤ 0 filters like hearted ones; with `noFoodUntil`, food items (the place's category or
    a place tag, or an item tag, contains "food") starting before it are dropped unless pinned.
15. **Origin** ("I'm at X"): on the day of `origin.at`, when every frozen item of that day started before it, a
    candidate b is kept only when origin.at (minute) + walk(X, b) ≤ b.start (no 5-minute buffer; walk 0 when
    unknown) and, with a walk limit, walk(X, b) ≤ it; the first item after the frozen ones shows walk(X, b) (none
    when unknown).
16. **Pinned items are must-includes first**: rule 7 on pinned candidates by (start, end, id), then on the other
    hearted ones by (score desc, start, end, id). In a re-solve the frozen items count as already kept.
17. **Walk limit**: with `maxWalkMinutes`, b may follow a only when walk(a, b) ≤ the limit; unknown walks pass.
18. **Pace**: the constraint's pace replaces the preferences' in rule 8.
19. **Meals with constraints**: a meal whose slot (date + kind) is done, or that a frozen meal of the day covers, is
    not planned; with `noFoodUntil` its time rounded up is an extra start candidate and earlier starts are skipped.
    Frozen meals stay.
20. **Re-solve** (`replan`, every plan edit): `from` = now (minute). Days before `from`'s date stay. Re-solved days =
    the plan's days on or after that date plus the event days of pinned items on or after it (ascending; none → rule
    2). On each day, **frozen** = its planned items that started before `from` or are checked off (still in the
    bundle, not excluded) and its meal breaks that started before `from`: kept verbatim, not candidates, and new
    candidates must fit them (rule 6 both ways). Then rules 3–19. A day whose window is empty keeps only its frozen
    entries. The plan keeps its request, preferences, creation time and check-offs and takes the new constraints and
    fingerprints.

## 6. Summary and change detection

- **Summary** (`Planner.summary`): "8 items, 10:00 AM – 11:00 PM, with a lunch break" (one day: first start – last
  end; ", with a lunch break", ", with lunch and dinner breaks"); "5 items over 2 days"; "Nothing fits" when empty.
  "1 item" in the singular.
- **Changed** (`Planner.changed`): a planned item is gone from the bundle, or its name, start, end or place differs
  from its fingerprint taken when it was planned (`Planner.fingerprint`).
- No usage metrics for the planner.

## 7. Onboarding

Shown the first time an event is joined on the device, skippable on every card, reopened from Options → Tour; never in
screenshot mode.

- **Cards** (built in, in order): what you can do (map, schedule, live updates, the search button, the heart → My
  schedule; the map only when the event has one); location (walk times, the compass, what's near) → the location
  permission prompt, **only when the event has a map** (API-034, [screens](screens.md) §7); notifications
  (set-time changes from the organizers, a reminder before what is in My schedule) → the notification permission
  prompt; "Plan your day", only when the planner is offered (§1), with the example requests of §3 as chips.
- **The organizer's layout** (API-027 `onboarding`) replaces the built-in list: which cards and in which order, from
  `intro`, `welcome` (the organizer's own card, `welcomeTitle`), `location` (needs the `pins` fact: skipped without
  a map), `notifications`, `lock_screen` ("Follow
  on your Lock Screen", a switch for the event's Follow on Lock Screen) and `plan` (still only when the planner is
  offered). A layout left with no card shows the intro alone.
- **Chips**: a plan example makes the plan and opens the assistant with it as a proposal; the question opens the
  assistant and asks it.
