---
kind: shared-spec
summary: What's open when Ask Attnd starts (API-037): the open context, the focus, subject-less questions, the chip, the OPEN prompt line, reports, logging, eval.
read-when: changing how the in-app assistant uses what the attendee had open, in either app
owns:
---
# Ask Attnd: what's open (shared rules, API-037)

Part of [the in-app assistant](assistant.md); both apps implement it the same way, iOS is the reference.

Owner, Dec 14, 2026: "The chatbot needs to be tied to the context of what's open when the user hits the AI … if they
have a selection clicked then hit the chatbot, it should know that that's what they may ask about for questions like
'when does it start'."

- **The open context.** When the floating button opens the chat, the app records what was on screen as
  `{"type": "schedule_item" | "location" | "update" | "tab", "id": <bundle id>, "tab": "<tab>"}`: the item detail →
  `schedule_item`; the place detail → `location`; an update's detail → `update`; otherwise `tab` with the selected
  tab (`home`, `map`, `locations`, `schedule`, `notifications`, `flyer`, `options`). On a wide window (iPhone Duo
  unfolded, an unfolded foldable) the detail shown beside the list counts, and so does a map pin whose card is open.
  An id that is no longer in the bundle is ignored (as `tab`). The same object goes with a reported answer
  (`context`, API-033 / API-037, `API_V2.md`); the server checks it and drops what doesn't belong to the event.
- **The focus.** Opening the chat with an item, place or update makes it the conversation memory's focus ([`assistant.md`](assistant.md) §7) and
  puts it first in `shown`, replacing an older focus; nothing else in the memory changes. So "when does it start",
  "where is it", "how long is it", "is it free", "who's playing", "add it / this", "remind me", "take me there" are
  about it. A `tab` context sets no focus.
- **Subject-less questions** (no entity named, no reference word: "when does it start" with "it" counts, "what time",
  "how much", "where") resolve to the focus before any other router rule when the chat was opened with one and no
  later turn showed another entity; with a focus from a later turn, that one ([`assistant.md`](assistant.md) §7 as before).
- **The chip.** While the open focus is current, a small chip above the composer says **Asking about Juniper
  Lane** (the item or place name; for an update its title) with a close button (accessibility "Stop asking about
  Juniper Lane"); closing it drops the open focus (the memory falls back to what earlier turns showed). It goes
  away by itself after a turn whose answer shows another entity. Not shown for `tab`.
- **The model path** ([`assistant.md`](assistant.md) §8): one more prompt line after NOW, **OPEN**, ≤ 160 characters: `OPEN: Juniper Lane (s1001),
  Sat 7:00 PM–8:00 PM, Panther Island Pavilion. Questions without a subject are about it.` (a place: `OPEN: Taco Row
  (l5), Food. …`; an update: its title and time; a tab: `OPEN: the Schedule tab.`); the item also leads ITEMS and is
  marked "(it)" in SHOWN. Kept when the budget trims (like the header).
- **Router answers** reuse the existing intents with the focus as the target: "when does it start" → the item's
  start ("Juniper Lane starts at 7:00 PM on Saturday at Panther Island Pavilion." with its card), "where is it" → the
  place card ("Juniper Lane is at Panther Island Pavilion."), "add this" → `schedule_add`.
- **Router details** (Android 302da2d; iOS to match): the rule runs only while the open entity is still the focus.
  "When" forms: `when` / `what time` [+ is / does / do / will / 's] [+ it / this / that / they / this one / that one]
  [+ start / begin / play / on / open / happen], but not "what time is it"; an item that already started says
  "started" ("Juniper Lane started at 2:00 PM on Saturday at Main Stage."), no place → the sentence ends after the day;
  a place or update falls through to the other rules. "Where" forms: `where` [+ is / 's / are / does / do] [+ the
  same pronouns] [+ at / located / playing / happening / on]; an item → "<item> is at <place>." + the place card and
  its chips; a place → its card and chips. Everything else uses the focus through the memory's references.
- Logged as `assistant.turn` fields `opened: schedule_item|location|update|tab` (no ids in production logs).
- Eval: the `open.*` questions (`opened_from`, [the assistant eval](../assistant_eval/README.md)).
