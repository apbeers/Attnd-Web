---
kind: shared-spec
summary: In-app search both apps implement: the sheet, matching, weights, time words, ranking, results, the My Schedule list, jumps, usage.
read-when: changing search in either app
owns:
---
# In-app search (shared by iOS and Android)

One search across the joined event, reachable from every tab. It runs **on the device** over the bundle already on
disk: it works offline, makes no server call and needs no API change. The query text never leaves the device.

How each app builds it: iOS [`docs/features/search-and-ask.md`](../../../Attnd-iOS/docs/features/search-and-ask.md),
Android [`docs/features/search.md`](../../../Attnd-Android/docs/features/search.md). iOS is the reference; each
app doc lists where it differs.

## Entry: search button or Ask Attnd

- Every tab has one floating button in the bottom-trailing corner. With the on-device model it is the **Ask Attnd**
  button and opens the assistant ([`assistant.md`](assistant.md)); without it, it is the **search button**
  (magnifying glass, accessibility label "Search") and opens the search sheet. Screenshot mode always shows the
  search button.
- The search sheet has **no AI**. With the model, questions go to Ask Attnd; the sheet is then only used to show
  items of tabs the organizer hid (see Jumps).
- The sheet is one search over everything, independent of `display.enable_search`, which only controls the per-tab
  search fields (Schedule, Places).

## The sheet

- Full height, its own back stack, a Close button, titled "Search". On open the field is focused with the keyboard
  up, except when a link or notification opened the sheet straight onto an item.
- **Empty query → no results**; the sheet shows suggestions instead: a **My Schedule** entry once anything is
  liked (it opens the list below; it is not a query word), then **Happening now** (query `now`) while a schedule
  item is in progress and **Up next** (query `next`) while one starts within 2 h, then one per location category
  the locations use (in the bundle's `categories` order, then any others; the query is the category name). A
  suggestion never leads to an empty list.
- A query that matches nothing as typed is retried with its **keywords** (stop words such as "when", "is", "the"
  dropped, time words kept: "When is the mariachi?" → "mariachi"). The search itself never drops stop words.
- No results: the platform's "no results for …" empty state.

## What is indexed

From the current bundle only. Field weights: **3** high, **2** middle, **1** low.

| Kind | 3 | 2 | 1 |
|---|---|---|---|
| Schedule item | name | tags; location name (the item's `location_name`, else its location's name, else **"General"**); performer names and genres (`context`) | description; `context.about` and performer bios |
| Location | name | tags; category; snippet; address | description |
| Notification (organizer update) | title | | body |
| Event | name; event code | address | description |

## Matching

- **Normalising** both sides: lower case, diacritics folded (é → e), every character that isn't a letter or digit
  (punctuation, `&`, `-`, symbols) is a word break. "Café Lumière" → `cafe lumiere`.
- The query splits into time words (below) and text tokens. **Every** text token must match somewhere in the item
  (AND across fields).
- A token's quality against one word: **exact** word 4, word **starts with** it 3, word **contains** it 2, and for
  tokens of **5+ characters** a word within Levenshtein distance 1 (one insertion, deletion or substitution; a
  transposition is two edits) 1. Otherwise no match.
- A token's score is its best `field weight × quality` over all fields; an item's score is the sum over its tokens.

## Time words

Evaluated in the **event's time zone**, never the device's. They filter **schedule items** only; a query of only
time words lists schedule items only (no locations, updates or the event, even if their text contains "now"). A
query may mix words and time words: "music tonight", "food 3pm". Items without an end time last 1 hour; items
without a start never match a time word.

| Word | Matches |
|---|---|
| `now`, `happening now` | in progress (start ≤ now < end) |
| `next`, `up next`, `soon` | starts after now and within the next 2 h |
| `today` | starts today |
| `tonight` | starts today at 17:00 or later |
| `tomorrow` | starts tomorrow |
| weekdays: `saturday`, `sat` (`sun`, `mon`, `tue`/`tues`, `wed`, `thu`/`thur`/`thurs`, `fri`) | starts on that weekday |
| clock times: `3pm`, `3 pm`, `3p`, `3 p.m.`, `3:30pm`, `12am`, `15:00`, `3:30`, `noon`, `midnight` | in progress at that time (start ≤ t < end), or starting in `[t, t + 30 min)`, on any of the event's days |

- Day words look at the day an item **starts** on (a set from 23:30 to 00:45 is Saturday's, not Sunday's).
- Weekday **abbreviations** are time words only when no indexed text (any field of any item) has them as a word,
  so "sun stage" still finds the Sun Stage. Full weekday names always are.
- An hour of 1–12 written with a colon and no am/pm means both halves of the day (`3:30` = 03:30 and 15:30,
  `12:30` = 00:30 and 12:30). A bare number (`7`) is not a time; `7 pm`, `7p` and `7 p.m.` are.
- **Combining**: time words of one kind are alternatives: `now` / `next` (either), the day words `today`,
  `tomorrow` and weekdays (any), clock times (any). Every kind present must hold, and `tonight` is a kind of its
  own: "now next" lists both, "saturday sunday" both days, "saturday 11:30pm" an item starting on Saturday that is
  on at 11:30 PM.
- Event days: every day from the event's start date to its end date (at most 31), plus every day a schedule item
  starts on, in the event's zone.
- Time words are recognised before punctuation is stripped (so `3:30` stays one time) and edge punctuation is
  ignored (`tonight?`).

## Ranking

- Score + **8** for an item happening now, + **4** for next (starts within 2 h), **− 1000** for ended (end ≤ now):
  ended items still show, always last.
- Ties: kind order **schedule item, location, update, event**, then title (normalised: "Éclair" before "Eclipse"),
  then id (as a number).
- Each schedule item gets a label: **Now**, **Next** or **Ended** (none for later items).

## Result rows

Kind icon; the title with the matched parts in bold (a prefix or substring match emphasises the matched letters, a
typo the whole word); one line of inline info with absolute times in the event's zone, never relative:

| Kind | Line | Example |
|---|---|---|
| Schedule item | weekday + time range · location ("Time TBA" without a start; "General" without a location) | `Sat 7:30–8:30 PM · Main Stage` |
| Location | category · snippet (the address when both are empty) | `Food · Tacos & more` |
| Update | time sent · first 80 characters of the body on one line, `…` when cut | `Sat 8:00 AM · The north entrance is open now.` |
| Event | dates · address | `Nov 14–15 · 100 Main St, Chicago` |

Schedule items and locations carry a like (heart) button. Locations also show their distance badge
([`glance.md`](glance.md)). A schedule item's Now / Next / Ended label is a trailing caption (Now / Next in the
accent colour, Ended secondary), not part of the line.

## My Schedule list

Opened from the empty-state entry: the liked schedule items in time order (with their Now / Next / Ended labels),
then the liked locations in the organizer's order; ids no longer in the bundle are skipped. Its rows are the
same result rows, without highlights. The rules for what is in My schedule are in
[`my-schedule.md`](my-schedule.md).

## Jumps

- A tapped result pushes its detail on the **sheet's own back stack**: Back returns to the results, and items of
  tabs the organizer hid open too. A location ↔ schedule item link inside a detail pushes further. An update opens
  the updates list scrolled to it and highlighted; the event opens the event info.
- Links, notification taps and Live Activity / Live Update links open the item on **its own tab** (Schedule,
  Places, Map, Updates) when the layout shows that tab (updates scroll to the item and highlight it briefly),
  otherwise the search sheet with the item pushed.

## Usage

- The existing `search` usage metric only ([`API_V2.md`](../../API_V2.md)), counted like the per-tab search fields:
  on submit, or once a non-empty query has settled for **1.5 s**; the same trimmed query counts once. Never the
  text. Opening a detail counts its `location_view` / `schedule_item_view` as anywhere else.
- The debug log event `search.query` carries the source (`sheet` / `tab`), the result count and the time taken; the
  query text only in dev builds ([`logging.md`](logging.md)).

## Unit tests (both apps)

Same cases on both sides with a fixed `now` and an event in America/Chicago over a Saturday–Sunday weekend
(iOS `AttndTests/EventSearchTests.swift` `EventSearchTests`, Android
`app/src/test/java/com/arcu/attnd/unit/EventSearchTest.kt` `EventSearchTest`; each app has its own fixture data):

| Case | iOS | Android |
|---|---|---|
| Accent folding ("cafe" finds "Café …") | `testAccentFolding_CafeFindsCafe` | `accentFolding_cafeFindsCafe` |
| Punctuation and `&` as spaces | `testPunctuationAndAmpersandAreSpaces` | `normalize_foldsAccentsCaseAndPunctuation` |
| Prefix ("mari" → Roaming Mariachi) | `testPrefix_MariFindsRoamingMariachi` | `prefix_mariFindsRoamingMariachi` |
| AND across fields ("taco food") | `testAndAcrossFields_TacoFood` | `andAcrossFields_tacoFood` |
| Typo ("mariachy"), edit distance | `testTypo_Mariachy`, `testEditDistance` | `typo_mariachyFindsMariachi`, `withinOneEdit` |
| `now`, `next` | `testNow_OnlyItemsInProgress`, `testNext_StartingWithinTwoHours` | `timeWords_now`, `timeWords_upNext` |
| `tonight`, `today`, `tomorrow` | `testTonight`, `testTodayAndTomorrow` | `timeWords_tonight` |
| Clock times ("7pm", "3:30", "noon") | `testClockTimes`, `testClockMinutes` | `timeWords_clock7pm`, `parse_splitsTimeWordsFromText` |
| Weekdays ("saturday", "sat") | `testWeekdays` | `timeWords_weekday` |
| Time words only exclude other kinds | `testTimeWordsOnly_ExcludeOtherKinds` | `timeWordsOnly_excludeOtherKinds` |
| Mixed ("music tonight") | `testMixed_MusicTonight` | `mixed_musicTonight` |
| Ranking now > next > later > ended | `testRanking_NowNextLaterEnded` | `ranking_nowThenNextThenLaterThenEnded`, `ranking_endedItemsComeLastEvenWithBetterMatches` |
| Weights and quality | `testRanking_ExactNameBeforeDescriptionMatch` | `scores_weightsQualityAndBoosts` |
| Tie-break by kind | `testTieBreak_KindOrderThenTitle` | (covered by the ranking cases and `sharedTieBreak…`) |
| Empty query | `testEmptyQuery_NoResults` | `emptyQuery_noResults` |
| Item without location ("General") | `testItemWithoutLocation_General` | `itemsWithoutLocation_areSearchableAsGeneral`, `itemsWithoutLocation_showGeneral` |
| Location without coordinates | `testLocationWithoutCoordinates_IsFound` | `locationsWithoutCoordinates_areSearchable` |
| Update body match | `testNotificationBodyMatch` | `notifications_matchBody` |
| Event by code | `testEventByCode` | `event_matchesNameCodeAndShowsDates` |
| Inline info lines | `testSubtitles` | `detail_scheduleInEventTimeZone` |
| Performers and genres | `testPerformerNamesAndGenresAreSearched` | `performerNamesAndGenresAreSearched` |
| Location tags weigh 2 | `testLocationTagsWeighTwo` | `locationTags_matchWithWeight2_api010` |
| Keywords of a question | `testKeywordsFromQuestion` | `parse_splitsTimeWordsFromText` |
| Suggestions | `testSharedSuggestions` | `suggestions_forEmptyQuery`, `sharedSuggestions` |

The `shared…` cases use **one fixture and the same assertions on both sides** ("Night Fest", Sat Nov 14 10:00 –
Sun Nov 15 22:00 in America/Chicago, now Sat 1:00 PM): copy a new case to both when you add one.

| Case | iOS | Android |
|---|---|---|
| A weekday abbreviation that is a word ("sun stage") | `testSharedWeekdayAbbreviationThatIsAWord` | `sharedWeekdayAbbreviationThatIsAWord` |
| Day words match the start day; `tonight`; day + clock | `testSharedDayWordsMatchTheStartDay` | `sharedDayWordsMatchTheStartDay` |
| Time words of one kind are alternatives | `testSharedTimeWordsOfOneKindAreAlternatives` | `sharedTimeWordsOfOneKindAreAlternatives` |
| `midnight`, `12:30`, `2p`, `2 p.m.`, window end, item days | `testSharedClockTimes` | `sharedClockTimes` |
| Ties: normalised title, then numeric id | `testSharedTieBreakKindThenNormalisedTitleThenId` | `sharedTieBreakKindThenNormalisedTitleThenId` |
| Event code weighs 3 | `testSharedEventCodeWeighsLikeTheName` | `sharedEventCodeWeighsLikeTheName` |
| Suggestions only while something is on; used categories | `testSharedSuggestions` | `sharedSuggestions` |
