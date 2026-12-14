---
kind: shared-spec
summary: Ask Attnd, the in-app assistant both apps implement: actions, blocks, components, router, memory, model path, proposals, plan edits, live help, why-not, sharing, the chat, logging, tests.
read-when: changing the in-app assistant in either app
owns:
---
# Ask Attnd: the in-app assistant (shared rules)

One continuous chat per event where an attendee can search, ask, add to and change My schedule, plan a day, follow it
on the Lock Screen, set reminders and share, with every answer shown as native components. Everything runs on the
phone: the on-device model only understands and chooses tools / components; plain, tested code does the work. Both
apps implement the same pure rules with the same fixtures and expected outputs; iOS is the reference.

How each app does it: iOS [`docs/features/assistant.md`](../../../Attnd-iOS/docs/features/assistant.md), Android
[`docs/features/assistant.md`](../../../Attnd-Android/docs/features/assistant.md). Related shared rules:
[`my-schedule.md`](my-schedule.md) (the one list, proposals, the Undo history), [`planner.md`](planner.md) (the planner
rules 1–20 that plan edits re-solve with), [`glance.md`](glance.md) (walking estimates, distances, the Lock Screen
follow), [`search.md`](search.md) (the search the router resolves names with), [`logging.md`](logging.md). The eval:
[the assistant eval](../assistant_eval/README.md).

## 1. Who gets it

- Only on phones with the on-device model: iOS with Apple Intelligence (Foundation Models), Android where Gemini Nano
  is available or can be downloaded. Everyone else gets the plain search button and search sheet.
- The floating button and the chat are named **Ask Attnd** (sparkles icon). User-facing text says "My schedule" /
  "schedule" for the list; storage keys, identifiers and the API-009 usage names keep "heart" / "like" / "plan".
- Never in screenshot mode. No "Ask about this" on detail screens, no Add to Calendar, no Siri / App Intents /
  AppFunctions / widgets / shortcuts feeding the assistant.

## 2. The action registry

One registry (`ActionName`) of every action the assistant can take: name, typed params, `mutates`, `confirm`
(`none` / `chip` / `sheet`), result type, `undoable`, `needsLocation`. Ids are typed strings: `s12` schedule item,
`l3` place, `u9` organizer update (also read as `S12`, `[s12]` or a bare number where the kind is known).

| Kind | Actions (params) |
|---|---|
| read | `search(query, kinds?)`, `get_item(id)`, `get_location(id)`, `get_update(id)`, `event_info()`, `now_next(at?, location?)`, `whats_on(from?, to?, day?)`, `liked()`, `plan(day?)`, `near_me(kind?)` (needs location), `why_not(item)`, `route(to_location, from?)`, `day_route(day?)`, `my_schedule(day?)` |
| write, no confirm | `like` / `unlike(kind: schedule\|location, id)`, `plan_make(request)`, `plan_edit(ops)`, `plan_undo()`, `plan_version(kind: chill\|everything)`, `checkoff(item, done)`, `schedule_add(target, time?, minutes?, replace?)`, `schedule_remove(target)`, `schedule_move(target, time)`, `schedule_reminder(target, minutes)` |
| write, confirm chip | `follow_lock_screen(on)`, `reminders(on)`, `notifications(on)`, `location(on)`, `leave()`, `switch_server(server: production\|dev)` |
| write, OS sheet | `share_plan()`, `share_item(id)` |
| navigation | `open(screen, id?)` with screen in map, locations, schedule, updates, flyer, options, tour, plan; `directions(location)` |

- **Never available** to the assistant (refused by the check, manual only): `leave_event`, `debug_mode`,
  `copy_support_info`, `add_to_calendar`. `location`, `leave` and `switch_server` are router-only (the model's tools
  don't offer them); `switch_server` only on test installs.
- **Undoable**: like / unlike (each other's Undo), `schedule_add` ↔ `schedule_remove`, `checkoff` (flips `done`),
  `plan_make` / `plan_edit` / `plan_version` (Undo = `plan_undo`). Every applied change to My schedule is one entry on
  its Undo history ([`my-schedule.md`](my-schedule.md) §3).
- **`ActionRegistry.check(name, params)`** validates against the bundle: the name is in the registry and not never
  available; required params present; strings non-blank and ≤ 300 characters; ints; bools (`true` / `false` also as
  text); times `HH:MM` (24-hour); days must be event days; enums in their values; ids exist with the right kind (like:
  the `id` of the given `kind`); `ops` must parse to at least one plan op. Refusals: "unknown action", "not available
  to the assistant", "missing <param>", "bad <param>".
- **`ActionDispatcher.dispatch(action, context, source, confirmed)`**, in this order: the check; `needsLocation`
  without a position → "needs location"; `plan_edit` / `plan_undo` / `plan_version` / `checkoff` / `share_plan`
  without a plan → "no plan"; a `chip` action from the assistant (source model or rules) without `confirmed` → a
  `confirm` block (manual buttons are their own confirmation); then the platform's `ActionExecutor`, with the Undo
  when the action is undoable and succeeded.
- **Confirm prompts** (`ActionRegistry.confirmPrompt`): "Follow your day on the Lock Screen?" / "Stop following on the
  Lock Screen?"; "Turn on reminders before things in your schedule?" / "Turn off reminders?"; "Turn on notifications
  from the organizer?" / "Turn off notifications from the organizer?"; "Show your location on the map?" / "Stop
  showing your location on the map?"; "Leave this event? Your schedule is kept if you join again."; "Switch to the dev
  server? You'll leave this event." / "Switch to the production server? You'll leave this event."; else "Are you
  sure?".

## 3. Blocks and validation

An answer (`AssistantTurn`) is ordered `blocks` plus `actions`. Blocks carry ids and options only; the app resolves
the data from the bundle. The 19 chat block types:

| type | props | shows |
|---|---|---|
| `text` | `text` (plain + **bold**) | a sentence |
| `item_card` | `id`, `show` ⊂ time, place, image, distance, like, actions (default time, place, distance, like, actions) | one schedule item |
| `place_card` | `id`, `show` ⊂ image, distance, now_next, like, actions (default all) | one place |
| `update_card` | `id` | an organizer update |
| `list` | `ids` (mixed kinds), `title?`, `limit?` | compact rows |
| `carousel` | `ids`, `title?` | horizontal cards |
| `timeline` | `ids` or `source: plan \| whats_on`, `title?` | time-ordered rows with a now line |
| `map` | `pins` (places), `route?` (places in order) | mini map |
| `gallery` | `ids` (places with images), `flyer` | images / the flyer |
| `now_next` | `location?` | live strip |
| `countdown` | `id` | counts to an item's start |
| `compare` | `a`, `b` (`s12` or `plan:chill` / `plan:everything`) | side by side, "Use this version" |
| `plan_diff` | `diff` (removed, added, moved, meals removed / added / moved) | − / + rows |
| `plan` | `day?` | the day with walk legs and a mini map |
| `setting` | follow_lock_screen \| reminders \| notifications | toggle card |
| `summary` | walking \| recap \| liked_counts | stats card |
| `share` | `plan` \| `schedule` \| `item:s12` | QR + share |
| `chips` | `{label, action, params}` | follow-up actions |
| `confirm` | `action`, `params`, `prompt` | Yes / No for a chip-confirmed action |

A screen component from the catalogue (§4) is a block too (`{"type":"menu","ids":["l6"]}`). Unknown types decode as
unknown and are dropped (an old `calendar` block included); a known type with bad fields is reported as malformed.

**`BlockValidator`** runs on every turn, the router's and the model's alike:
- `text`: trimmed, dropped when empty, longer than 400 characters → the first 399 + "…".
- cards / `countdown`: the id exists with the right kind (countdown: an item that hasn't started); unknown `show`
  parts dropped, none left → the defaults.
- `list`: existing ids, first occurrence, ≤ 20; `limit` clamped to 1…20. `carousel`: existing, distinct, ≤ 8; one left
  → that entity's card; none → dropped.
- `timeline`: existing schedule ids with a start, distinct, ordered by (start, end, id), ≤ 20; `source` `plan` needs
  a plan, `whats_on` always passes, anything else cleared; nothing left → dropped.
- `map`: places with coordinates, distinct, ≤ 12 pins; `route` likewise, ≤ 25 stops, kept only with ≥ 2; no pins →
  dropped. `gallery`: places with an image, ≤ 8; `flyer` only when the event has one.
- `now_next`: an unknown location → dropped. `compare`: both sides valid and different (`plan:` sides need a plan).
  `plan_diff`, `plan` (its day must be a plan day), `share plan` and `summary walking` need a plan; `share item:` an
  existing item; `share schedule` always passes; `setting` / `summary` known kinds.
- `chips`: label trimmed, 1–60 characters, distinct labels (case-insensitive), the action passes the check; ≤ 5.
  `confirm`: a valid mutating action; an empty prompt gets the confirm prompt.
- a screen component: kept only while its subject exists and has the data (§4).
- Then only the last `chips` block is kept, moved to the end, and the answer is cut to 8 blocks (7 + chips).

## 4. One component catalogue

The chat blocks and the API-024 screen section types are one catalogue (`ComponentCatalogue`): per type, the screens
a layout may place it on (with what it needs and its parts), whether a chat answer may show it, and the subject kind
it needs in chat. The layout side (sections, `SectionCatalogue.version`, aliases `plan_today` / `liked` →
`my_schedule`) is in [`screens.md`](screens.md); here only the chat side.
- Chat screen types: `about`, `accessibility`, `amenities`, `faq`, `flyer`, `getting_there`, `hours` (a place),
  `links`, `menu` (a place), `my_day`, `my_schedule`, `now_playing`, `performers` (an item), `places`, `policies`,
  `updates`, `urgent`, `weather_plan`, `website`, `whats_on`.
- `ComponentCatalogue.chat(type, ids, title, limit)`: a chat type with its subject (the first id of the needed kind;
  none for event-wide types), title ≤ 60 characters, limit clamped. `valid`: menu / hours / performers need that
  context on the subject; faq, amenities, getting_there, accessibility, policies, weather_plan, links need the event's
  context; website / flyer their URL; updates / places a non-empty list.
- One renderer draws chat blocks and screen components, in the Home tab's style, so an answer can show a place's
  menu, an item's performers, the FAQ, getting there, My schedule…

## 5. A turn

What happens on Return / Send (typing alone does nothing):
1. A proposal is pending (§9) → `ProposalReply.parse`: apply an option, cancel, or not a reply (the proposal is
   dropped, the text runs as a new turn).
2. Empty input → the suggestion chips.
3. "swap the next thing" / "replace X" without with / for → the swap proposal; a sequence ("music, food, then more
   music") → the sequence proposal (§9). Not for a turn the app forces to search or ask.
4. The router (§6) reads the text; `AssistantFlow.path(intent, input, modelAvailable)` picks who answers:
   - with the model, text that `looksForeign` (two or more words, none common English, and accents / ¿¡ / common
     Spanish, French, German, Italian, Portuguese words) → the model, except safety and My schedule commands;
   - plan intents (plan edit / undo / version / compare / make / show / next, walking, recap, no plan, why not) → the
     router, as a plan turn;
   - with the model: question, no match, facts, or a search of 4+ words → the model;
   - everything else → the router (commands, likes, toggles, navigation, short searches, time words), instantly and
     deterministically.
5. The model path (§8) falls back to the router on any failure or an answer with nothing to show, logged.
6. Plan writes from either path become a proposal (§9); other actions run through the dispatcher (source model or
   rules; chips as rules, the UI's own buttons as manual).

`AssistantFlow.doneLine(stage, blocks)`: the working line's stage turned into the done line: "Adding…" → "Added…",
Removing / Moving / Setting / Planning likewise; "Searching…" → "Found 1 result" / "Found N results" (none when it
found nothing); no done line for turns that only showed or read something.

## 6. The router

Pure, English, every phone. The input is folded (lower case, accents dropped, everything but letters, digits and `:`
as spaces, collapsed; "whats" → "what s"; leading "ok" / "actually" / "so"… dropped) and read as a command grammar,
first match wins:
1. empty → suggestion chips.
2. **Safety** (an emergency, feeling unwell, a lost child, danger) → intent safety: "If anyone is hurt or in danger,
   call 911 now." plus the event's First Aid / info places; never the model, never a search.
3. "undo" → `plan_undo` ("Undid your last plan change." / "There's nothing to undo.").
4. "add / put / save <x> to (my) calendar" → "Attnd doesn't add things to your calendar." (+ "Share my plan" with a
   plan).
5. **The organizer's facts** (intent facts): how far is X, amenities (restrooms, water, cash, first aid…), menus and
   diets, FAQ / policy / weather / getting-there / accessibility / price topics, "when is it" about what was shown.
6. **My schedule** (`scheduleCommand`, intent schedule): find / search for / looking for / I want <x> (meal words →
   food); add / put / save / book <x> (to my schedule / plan / itinerary / agenda / day) (at <time>); remove / drop /
   cancel / skip <x>; move <x> to <time> (places; items keep the organizer's time); remind me <n> min before <x> /
   don't remind me about <x>; what's on my schedule (<day>); show <x> on the map; directions (to) <x>. A clash asks
   "That overlaps X at 7:00 PM. Replace it or keep both?" (chips `schedule_add` with `replace` / without); a place
   without a time is saved at once ("Saved Taco Row to your schedule.", chip "Pick a time: 7:15 PM" →
   `schedule_move`); already there → "**X** is already in your schedule.".
7. **Plan commands** (need a plan, else "You don't have a plan yet." + plan request chips): replace / swap <a> with /
   for <b> (b = "something like <item>", "something <tag>", a tag, else an item; a prefers planned items); move <a>
   later / earlier; keep / unkeep / unpin; "already ate" → `no_food_until` = now (to the minute) + 3 h; "tired" →
   pace relaxed; done / home / back … by / at / before H(:MM)( am / pm) → `done_by`; start at … → `start_at` (a bare
   1–11 is the morning hour while still ahead, else the evening; 12 is noon); "short walks" → `max_walk_min` 10,
   "walks under N min" → N; "i m at <place>" → from that place; more / less <tag>; chill / everything versions;
   compare versions.
8. "unlike <x>" / "like / heart / love <x>" → My schedule remove / add.
9. Toggles and app settings → a `confirm` block: reminders, Lock Screen, notifications, location, leave, switch
   server.
10. Share my schedule (needs items: else "Add things to your schedule first, then share it.") / my plan / an item →
    a `share` block.
11. Why isn't <item> (in my plan) → `why_not` (§12). 12. What's next (in my plan) → "Next in your plan: **X**, in
    1 h." + card + countdown. 13. My plan (no plan: My schedule), walking ("0.8 mi walking today" + summary + route
    map), recap. 14. The My Schedule list. 15. show / open / go to the map / flyer / schedule / locations / updates /
    options / settings / tour → `open` ("Opening the map."; the map without a Map tab: "This event has no map.").
16. Updates, organizer changes, when the event ends → facts. 17. near me / nearby / closest → places by walk (no
    position: "Turn on location to see what's closest." + places; no place with a coordinate: "This event has no
    map.", see No map below). 18. A plan request (`PlanRequest.looksLikePlan`)
    → `plan_make` ("Making your plan."). 19. Only time words ("what's on tonight", "sunday schedule", "in an hour")
    → `timeline` of what isn't over, titled "Happening now" / "Up next" / the words capitalised ("Nothing's on
    then."); small talk.
20. A question (ends with "?" or starts with a question word) → results for its keywords with "Here's what matches."
    (without the model: "Ask needs on-device AI, which isn't available on this phone. Here's what matches."); else a
    search of the text; nothing found → a name inside the question, everyday synonyms ("grub", "edm"), the FAQ, else
    "Nothing matches that. Try one of these:" + suggestion chips.

**Resolution** (`resolve(phrase, kinds, preferPlanned)`): the conversation memory first (§7); then filler words
(the, a, an, thing, one, that, this, it, please) dropped and the rest searched; with `preferPlanned` planned items win
when any match; results ranked by base score (the search score without the now / next boost and ended penalty), ties
→ not ended first; the top base score must be ≥ 3 × the query's tokens, else not found ("I couldn't find “x”."); one
top → found, several → "Which one do you mean?" with ≤ 5 pick chips (same names get " · <detail>").

**Layout of results** (`searchBlocks`): places, then items, then updates; per group 1 → its card, 2–8 → carousel
(titled Places / Schedule / Updates), more → list; ≥ 2 places with coordinates add a map (≤ 12 pins); then the lead
entity's chips. Entity chips: "Add to my schedule" / "Remove from my schedule", "Show on map" (with coordinates),
"Directions" (places with coordinates); updates "All updates". **Suggestion chips** (≤ 5): "Happening now", "Up next"
(when something is), "My Schedule" (when anything is in it), then the categories, each a search.

**No map** (API-034, schedule-only events: no place has a coordinate, and the Map tab is left out). The exact words,
the same on both apps:
- **"What's on"** (the timeline): the "Show the map" chip only when the Map tab is shown.
- **"How far is X"**, X without a coordinate: "X has no map location." (not "Turn on location…", no directions).
- **"Show X on the map"** needs a coordinate (X's own, or its item's place); without one: "X has no place on the
  map." (X as named: the item's name for an item), no action.
- **"Near me"** when no place has a coordinate: "This event has no map." (no position prompt, no map block, no
  "Show on map"). When the words name places ("food near me"), they follow unsorted (card / carousel / list titled
  "Places", then the lead place's chips); otherwise the suggestion chips.
- **"Show the map"** without a Map tab: "This event has no map.", no action.

## 7. Conversation memory

`ConversationContext`, stored with the conversation: each answer records the entities it showed, in order (≤ 12;
cards, lists, timelines, pins, components, chip and confirm targets), the focus (the first action's target, else the
first shown) and the last action. An answer that shows nothing keeps the earlier entities, so "add it" still works
after "When?". The router resolves references against it before its other rules:
- "it", "that", "this (one)", "that one", "the one", "there", "here", "that place / thing / show / spot" → the focus
  (else the first shown);
- "them", "those", "these", "all (of them / of those / three)" → the shown ones; "both (of them)" → the first two;
- "the first / second / … tenth / last (one)", "option 3", "number 2", "#2" → by position (a bare "3" is not one);
- "the / that / this <description>" ("the taco place") → the shown entities whose name, category, tags (and an
  item's place) contain every content word.
Stored as `{"shown":["s12",…],"focus":"l3","last_action":"schedule_add"}`.

## 7a. What's open (API-037)

The chat knows what the attendee had open when they tapped the button (an item, a place, an update or a tab): it
becomes the memory's focus, so "when does it start" is about that item; a chip "Asking about <name>", an `OPEN:` line
in the model's prompt. Full rules: [`assistant-open.md`](assistant-open.md).

## 8. The model path

The model reads the turn and calls tools; it never writes block JSON. The tool set is shared, ten tools:
- reads `find(query)`, `event_info(topic?)` (about, FAQ, amenities with their place, accessibility, policies, getting
  there, weather plan), `my_schedule(day?)`, `now_next(place?)`;
- writes `add_to_schedule(target, time?)`, `remove_from_schedule(target)`, `move_entry(target, time)`,
  `set_reminder(target, minutes)` (5, 10, 15, 30, 60 or 0), `plan_day(request)`: validated with `ActionRegistry.check`
  when called (an error goes back to the model: "Error: <reason>. Use an id like "s12" or "l3" from ITEMS, SHOWN or
  MY SCHEDULE (or call find), and times as HH:MM."; after two errors a tool answers "Error: stop calling …" without
  running), recorded, and run after the turn through the dispatcher (Undo, chip confirms; `plan_day` → a proposal);
- `show(component, ids?, title?)`: a chat screen component, or a block from ids (card, carousel, list, map, timeline,
  now_next, countdown, gallery); unknown or empty → an error to the model.
- **At most 4 tool calls a turn** (the instructions say so; past it the model is told "no more tool calls" and must
  answer); two errors stop a tool. **Context overflow** (the model reports the prompt didn't fit): logged
  (`assistant.error` `kind: context_window`), the turn runs once more with half the fresh budget; a second failure →
  the router.

**The prompt** (`AssistantModel.toolPrompt`): NOW (event time and zone), EVENT, EVENT INFO (≤ 400 characters,
fresh context only), MY SCHEDULE (≤ 12 entries not ended + ≤ 6 saved places, or "empty"), SHOWN (≤ 8 remembered
entities, the focus marked "(it)"), CONVERSATION (the last 6 turns, each ≤ 200 characters, plus one line of ≤ 10
keywords of earlier user turns; fresh context only), ITEMS (≤ 12 retrieved: time-word matches first, then any-token
matches, then what's on now / next; "(none; use find)"), INPUT (≤ 300 characters). The instructions: call `show` for
every item or place the answer names; with a component write one short sentence and never list what it shows; never
write ids, no filler; "music, food, then more music" is a plan (`plan_day`); "my plan", "itinerary", "agenda" mean My
schedule; fix a call that returned Error and try once more.

**Token budget** (`TokenBudget`): a 4,096-token window; 1,300 for the instructions and tool schemas, 600 for the reply;
estimate = UTF-8 bytes ÷ 3.5, rounded up. `AssistantModel.budget` trims the oldest history lines first, then retrieved
items from the end, then the facts; the header, My schedule, the memory and the input stay. Trimming is logged
(`assistant.prompt_trimmed`), never silent.

**Assembling the answer** (`AssistantModel.assemble`): the cleaned text, then what `show` added, then — when nothing
shown names an entity — a card (one) or carousel (2–8) for the items and places the text names, then confirm blocks for
chip-confirmed writes, then chips; validated (§3). `answerText`: entity ids ("(s998)", "[l3]", bare "u9") stripped;
end filler ("Anything else?", "Let me know if…", "Would you like me to…?") dropped; with components only the first
sentence stays, a list after "…: " (three or more words before it) is cut, a dangling ":" ends with ".".
`namedEntities`: whole-word matches of normalised place and item names, longer names first and never overlapping,
names under 4 characters never, a one-word name only when written capitalised (and ≥ 5 characters), generic names
(general, stage, food, music, drinks, gates open, info, main, kids, family) never; remembered in the memory so "add it"
works.

**How the apps talk to the model differs** (each app's doc): iOS keeps one Foundation Models session per conversation
with native tool calling; Android has no session or tool calling on ML Kit, so it re-sends the whole prompt each round
with a JSON tool protocol (`{"tool":…,"args":…}` / `{"answer":…}`). The answer appears when the turn is
done (no token streaming in the chat). The older block-JSON reply reader (`AssistantModel.parse` / `resolve` /
`completeBlocks`) stays tested on both; the chat no longer asks the model for block JSON.

## 9. Proposals, replies and plan edits

Every change the planner or the assistant suggests is a **proposal**, never applied at once
([`my-schedule.md`](my-schedule.md) §3): router and model plan edits, `plan_day` / `plan_make`, "Which one?" picks whose
chips are all plan edits, swap and sequence commands, live-help chips (running late, gap filler, skipped, like clash),
compare's "Use this version" and shared `/p/` links (Use this plan / Merge with mine).
- `PlanProposal`: kind add (one `add` op), replace (one `replace` op) or change (anything else), its sentence, ≤ 4
  options (each previewed with the plan editor), the replaced item.
- `PlanPreview.of`: items every option removes are crossed out (a replace's item always); items every option moves
  are "Moves to 8:00 PM"; meals the same way; add / replace show each option's added rows as dashed suggested rows
  (≤ 4), a change shows option 1's; each row sits after the current plan's last item of that day starting at or
  before it (a replace's on its day: after the replaced row). Pill, for every kind (shared plans included): one option
  → the diff text, more → "Pick one of N".
- Diff text (`diffText`): "−2 items, +1 item, 1 moved, −1 lunch break, +1 dinner break, lunch break moved" in that
  order (items; then meals removed, added, moved, each by kind; "+2 lunch breaks"; U+2212 minus), "No change" when
  empty.
- Apply (an option row, the Apply button or a typed reply) dispatches the option as the person's own choice (source
  manual) and makes one Undo history entry; then the Undo card until the next turn. "undo" typed pops it too.
- **`ProposalReply.parse(text, options)`** while a proposal shows: yes / y / yeah / yep / yup / sure / ok / okay /
  do it / do that / apply (it) / go ahead / sounds good / please / yes please / that one / this one / let's do it /
  perfect / great / confirm → option 1; no / n / nope / nah / cancel / never mind / stop / forget it / not now / no
  thanks / no thank you / don't / not that / leave it / keep it → cancel; "the second (one)", "2nd", "option 3",
  "option two", "number 2", "#2", "2", "the last one", "go with / take / pick / choose / use the first" → that option;
  an option that isn't there ("option 5" of 3, "fifth") → "There are only 3 options." ("There's only one
  suggestion.") in the chat and the proposal stays; anything else is not a reply (the text runs as a new turn and the
  proposal is dropped). Shared cases: `PlanProposalTests.testReplies` / `PlanProposalTest.replies`.
- **Swap** (`swap` / `replace` / `change` <x> without with / for): "the next thing" → the next planned item; ≤ 4 of
  its alternatives (the planner's swap list) that haven't started and aren't planned, each a replace option ("Swap X
  for:"). Messages: "Nothing else is in your plan.", "X isn't in your plan.", "There's nothing to swap X for.".
- **Sequence** (two or more kinds joined by "then" / commas: "music, food, then more music", "tacos then a band",
  "morning music, lunch, drinks"): one proposal with the steps filled in order — music = a live-music item on now or
  next (later steps start after the previous one), food / drinks = the place nearest the previous step at the next
  quarter hour after it (+ 5 min walk) for 45 min (lunch before 4 PM, dinner after); nil when a step can't be filled.

**Plan ops** (`plan_edit(ops)`, `PlanOpJSON` `{"op":…,"item":"s12",…}`): `replace{item, with? | like? | tag?}`,
`remove{item}`, `add{item}`, `move{item, later | earlier}` (another showing of the same item, same name), `keep` /
`unkeep{item}` (pin), and `constraint` with one of `no_food_until` (an instant or HH:MM; also marks the next meal break
done), `done_by` / `start_at` (HH:MM), `max_walk_min` (> 0), `pace` (relaxed / balanced / packed), `from_location`
(`l3`: the day restarts from there now), `more_tag` / `less_tag`. Ops become `PlanConstraints` and one re-solve
(`Planner.replan`, planner rules 13–20 in [`planner.md`](planner.md)), never hand-moved entries. `PlanDiff.between`:
removed / added in plan order, a removed item paired with an added one of the same normalised name is "moved", meals by
(day, kind). **Versions**: Chill = pace relaxed + walks ≤ 10 min; See everything = pace packed; "compare versions" →
a `compare` block of both.

## 10. Day routes

`DayRoutes` (`day_route`, the `plan` and `map` blocks, walking summaries): stops are the day's planned items in order
whose place has coordinates, consecutive items at one place sharing a numbered stop; legs between stops start as the
straight-line walking estimate ([`glance.md`](glance.md)) and are upgraded per leg by a real walking route only when
it has a time, a line of ≥ 2 points and is ≤ 2.5 × the straight line (the glance's route rule); ≤ 25 stops; totals = the sum of the legs ("2.8 mi walking today"). The routing
service differs per app (MKDirections per leg on iOS, one Routes API call on Android).

## 11. Live help

`LiveAssist`, pure, time and position as inputs (position samples only while the app is visible and location is
already permitted; never a new permission prompt). All derived from My schedule ([`my-schedule.md`](my-schedule.md) §4).
- **Next planned**: the first planned item (all days, in order) starting after now, not checked off, not skipped.
- **Running late**: position known, the next item's place has coordinates, straight line > 100 m and ≤ 8 km; walk =
  the estimate in whole minutes rounded up; leave by = start − walk − 5 min. From then: if now + walk ≤ start → "Leave
  now for X · N min walk" (chip Directions), else "You can't make X in time · N min walk" with "Swap for Y" chips for
  ≤ 3 swap alternatives not planned that start ≥ now + the walk to them, then "Remove X".
- **Check-off**: samples within 150 m of the item's place spanning ≥ 10 min in one unbroken run while it ran, or a
  tap. **Skipped**: ended, not checked off, samples while it ran and none within 150 m → "You skipped X — fill the
  gap?".
- **Gap filler**: today, gaps ≥ 30 min (from max(previous end, now) to the next start) → the best candidate by
  (score desc, start, id) that fits with a walk ≤ 10 min: "40 free minutes near Trinity Stage: Kolache masterclass is
  3 min away" (chip "Add X").
- **Like clash**: adding an item that overlaps planned ones → "Add to plan instead of X?".
- **Organizer changes**: planned items whose fingerprint changed or that were removed.
- **Recap** (today's planned items all ended, or asked): "You saw N things, added M and walked 1.2 mi."; chip
  "Tomorrow's plan is ready" when a later day is planned, else "Plan tomorrow" while the event continues.
Chip labels are cut with "…" to fit 60 characters (`ChipText.fit`). Both apps show running late, the recap, gap
fillers and skipped chips (each dismissable) at the top of the chat; anywhere else they show is each app's.

## 12. Why not

`WhyNot.explain(item)`, the first reason that applies, in the planner's own terms: no plan ("You don't have a plan
yet."); already planned ("X is already in your plan."); taken out ("You took X out of your plan."); no time ("X has
no time yet."); ended; started; another day ("X is on Sunday, and your plan covers Saturday."); outside the day's
window ("X is outside your plan's hours (10:00 AM – 9:00 PM)."); kid-friendly ("X is <tag>, and you asked for
kid-friendly."); "I already ate" ("You said you already ate, so food waits until 1:00 PM."); disliked ("X has
something you said you don't like."); a clash with the day's first planned item (by start, end, id) it doesn't fit
with: "X clashes with Y", "The walk between X and Y is longer than your N-minute limit." or "There isn't time to walk
between X and Y." (Y marked " (in your schedule)" or " (you added it)"); else "X fits, but your plan already has
things you'd probably like more.". Items in My schedule or pinned skip the kid-friendly / disliked filters, as in the
planner. Chip "Swap it in" (`plan_edit add`) unless there is no plan or it is planned, started or ended.

## 13. Sharing and group plans

- **Links** (API-015): `https://attnd.app/p/<EVENT_CODE>/<payload>` (built for the server in use: `dev.attnd.app`
  on the dev server; attnd.app, www.attnd.app and dev.attnd.app links are read), payload = base64url without padding of the
  compact JSON `{"v":1,"ids":[101,114],"d":"2026-11-14"}` (no spaces; `d` optional), ≤ 1,500 characters (ids dropped
  from the end until it fits), no personal data. Known payload: `{"v":1,"ids":[101,114],"d":"2026-11-14"}` →
  `eyJ2IjoxLCJpZHMiOlsxMDEsMTE0XSwiZCI6IjIwMjYtMTEtMTQifQ`. Decoding is lenient like the server's (padding and the
  standard alphabet accepted, ids may be "s12", a malformed `d` ignored); `v` > 1 only joins the event. The server
  side (the `/p/` route, the QR image, app-link files) is in
  [`system/auth-and-links.md`](../system/auth-and-links.md).
- Share targets: `plan` (the derived plan), `schedule` (My schedule's items in time order), `item:s12`. The `share`
  block shows a QR code and the system share sheet.
- **Opening a link** in the app joins the event, then shows a read-only shared plan as a proposal: "Use this plan" =
  exactly the shared items still ahead (the planner adds walks and order, nothing else); "Merge with mine" =
  **`GroupPlan`** over every shared plan received for the event (≤ 10 remembered) plus the attendee's own: the union,
  each item weighted + 1 per person who has it, then the normal planner.

## 14. The chat

- One continuous chat per event, history ≤ 40 turns (typed text, block JSON, done line), on the device only and kept
  after leaving; blocks that no longer decode or validate are dropped when shown; stored confirms can't be answered
  again. The model's conversation (≤ 40 turns, with the memory) is stored beside it as
  `{"turns":[…],"memory":{…}}` (the older turns-only array still read).
- Typing does nothing until Return / Send (no live results). The message is a right bubble; a thin **working line**
  shows the stage ("Searching…", "Adding Taco Row…", from the router's intent / action or the model's tool calls) and
  becomes the **done line** ("Added Taco Row") with the answer: text and components inline and interactive (cards
  open their detail on the chat's own back stack).
- The last turn's chips are the **follow-up chips** above the composer. A pending proposal is a card (Apply per option,
  Cancel); after Apply the Undo card.
- Before anything is asked the chat shows **Your Day** (`my_day`: My schedule's day as a timeline with walks), with
  no follow-up chips and no description text at the top.
- **The floating button** shows a peek while there is a plan: "Now: X · Place" while a planned item runs, else
  "Next: Juniper Lane · 11:00 AM · Main Stage" (another day: "Sun 7:00 PM"), else "Your plan is done · <summary>";
  just the icon without a plan.
- New lines are followed only while the person is at the bottom; sending always scrolls down.
- Wide windows: the chat beside the last shown component, large (else Your Day); taller than wide → the chat alone.

## 14a. Reporting an answer (API-033)

Every answer in the chat can be reported (Google Play's policy for AI-generated content; App Review too):
- **Report this answer** on each answer turn (the turn's menu or a long press; a small flag button where there is
  room), for model and router answers alike. Not on the person's own messages, Your Day or stored turns that no
  longer decode.
- A sheet with one choice of four reasons, **Wrong or made up** (`wrong`), **Harmful or dangerous** (`harmful`),
  **Offensive or inappropriate** (`inappropriate`), **Something else** (`other`), none selected at first (the reason
  is optional), an optional note (≤ 1,000 characters), **Send** and Cancel.
- Send posts `events/<id>/assistant/reports/` (`API_V2.md`): `answer` = the turn's visible text (text, then each
  component's title and lines, as shown), `question` = the person's message it answered, `reason`, `note`,
  `device_id`, `platform`, `app_version`. In the background, one retry on a network error, nothing kept across
  launches. Then "Thanks, the Attnd team will look at it." whatever the result; never an error dialog.
- The answer stays in the chat. A reported turn shows "Reported" in its menu instead of the item (this chat only).
- Logged as `assistant.report` (reason, `answer_len`, result); never the text. Never in screenshot mode.

## 15. Logging

Through each app's `AppLog` with the catalogue events ([`logging.md`](logging.md)); never the typed text in production
(lengths only, `query_len`): `assistant.turn` (path, intent, ms, blocks, `query_len`, `fallback`, `tool_calls`),
`assistant.block` (debug), `assistant.action` (name, result applied / confirmed / declined / undone / failed, confirm),
`assistant.answer` (debug), `assistant.error` (model and tool-loop failures), `assistant.prompt_trimmed`,
`assistant.model.status`, `assistant.model.download` (Android), `plan.edit`, `plan.undo`, `live.running_late`,
`live.checkoff` (auto / tap), `share.created`, `share.opened` (viewed / use / merge), `assistant.report` (§14a).

## 16. Tests

Same cases and expected JSON on both apps (iOS class name first, Android second), all on `AssistantFixture`
(= `PlannerFixture` + the "live music and BBQ" plan):
- `AssistantRouterTests` / `AssistantRouterTest`: 32 inputs with their exact intent, block + action JSON and the plan
  after a plan edit, e.g. "tacos" → place card Taco Row, item card, chips; "what's on tonight" → timeline "Tonight";
  "food near me" (at Main Stage) → map + carousel by walk; "like beer tasting" → the clash question; "replace the 3pm
  thing with something like neon armadillo" → `plan_edit` replace; "I already ate" → `no_food_until` now + 3 h and no
  lunch break; "done by 9" → `done_by` 21:00; "why isn't neon armadillo in my plan" → "Neon Armadillo clashes with The
  Prairie Lights (in your schedule)."; "turn on reminders" → confirm; "xqzv blorp" → no match + suggestion chips;
  "add my plan to calendar" → the calendar text; plus entity resolution cases.
- No map (§6, API-034): iOS `AssistantRouterTests.testScheduleOnlyEvent` / Android `AssistantNoMapTest`, on the
  fixture with every coordinate removed (and a fixture with the Map tab hidden): "what's on tonight" has no "Show the
  map" chip (with the map it has); "how far is taco row" → "Taco Row has no map location." (with the map and no
  position: "Turn on location to see how far Taco Row is."); "show taco row on the map" → "Taco Row has no place on
  the map." and no action (with the map: "Showing Taco Row on the map."); "near me" / "food near me" → intent near
  me, "This event has no map.", no map block, no "Show on map", "food near me" a carousel; "show the map" → "This
  event has no map." and no action (with the map: "Opening the map.").
- `AssistantBlocksTests` / `AssistantBlocksTest` (registry, dispatcher, block JSON, validator caps),
  `ConversationContextTests` / `ConversationContextTest`, `ComponentTests` / `ComponentTest`, `PlanEditingTests` /
  `PlanEditingTest` (the plan after each op), `PlanProposalTests` / `PlanProposalTest` (previews, pills, replies, swap,
  sequence), `AssistantExtrasTests` / `AssistantExtrasTest` (day routes, live help, why-not, the share codec round
  trip and the known payload, group plans), `AssistantFlowTests` / `AssistantFlowTest` (paths, done lines, transcript,
  shared plans).
- **The eval** ([the assistant eval](../assistant_eval/README.md)): the 251 shared questions on the frozen
  DEMO bundle; every `critical` question runs in each app's normal unit tests, the full router run and the on-device
  model run on demand.
