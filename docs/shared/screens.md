---
kind: shared-spec
summary: Server-driven screens and display both apps implement: the sections header and saved ETag, the refresh retry backoff, layout rules and facts, the one renderer, catalogue 2 screens, display defaults, tabs, schedule-only events (no map), theme colours, status pills, swipe to dismiss, the in-app banner.
read-when: changing server-driven screens, Home, the details, tabs, display config, the theme, status pills or banners in either app
owns:
---
# Server-driven screens and display (shared by iOS and Android)

What the server sends is in [`API_V2.md`](../../API_V2.md) → Display, Theme (API-023), Layout (API-024, catalogue 2 =
API-027) and how organizers set it up in [`web/event-content.md`](../web/event-content.md). This doc is what **the
apps** do with it. How each app builds it: iOS [`docs/api-notes.md`](../../../Attnd-iOS/docs/api-notes.md), Android
[`docs/features/screens.md`](../../../Attnd-Android/docs/features/screens.md). Two panes and fold postures are in
[foldables](foldables.md); the newest-update banner, the urgent banner and the unread badge in [glance](glance.md);
the assistant's chat blocks in [assistant](assistant.md).

Everything here is pure logic with unit tests on both apps (the same cases):

| Area | iOS (`AttndTests/`) | Android (`unit/`) |
|---|---|---|
| Layout rules, facts (`within_walk`: `testWithinWalkFromTheDistance` / `withinWalkFromTheDistance`), catalogue 2 screens, columns | `ScreenLayoutTests` | `ScreenLayoutTest` (iOS's in-scope cases), `ScreenPartsTest` |
| The one component catalogue | `ComponentTests` | `ComponentTest` |
| Tabs | `TabLayoutTests` | `TabLayoutTest`, `DisplayConfigTest` |
| Theme | `ComponentTests.testThemeDecoding`, `testThemeOnColorFollowsTheWCAGRule`, `LiveFollowTests` (Live Activity theme) | `ThemeTest` |
| Swipe to dismiss, status pills, in-app banner | `DisplayLogicTests.testSwipeDismissRule` | `BannersTest` |
| Countdowns (§5) | `CountdownTextTests` | `CountdownTextTest` |

The server's side of the same rules: `events/tests_layout.py`.

## 1. The sections header and the saved copy

- Every `bundle/` request sends `X-Attnd-Sections: 2`, the catalogue version this build draws (iOS
  `SectionCatalogue.version`, Android `SectionCatalogue.VERSION`). With it the server sends `layout` and may list
  `home` in `display.tabs`; without it neither.
- The server's ETag carries the catalogue (`…-s2`). The saved offline copy records the catalogue it was fetched with,
  and its ETag is sent as `If-None-Match` **only for a body of this build's catalogue**; otherwise the app asks without
  it and gets a full `200`. So a `304` never keeps a body made for another catalogue (one saved before the header, or
  by an older build, has no `layout` and no Home).
- A new section type is a new catalogue version (and the server's `since` for it).

### Retrying a failed refresh (both apps)

When an automatic `bundle/` refresh fails (network error, timeout, `5xx`, `429`), the app retries with one backoff
rule, the same on iOS and Android:

- the first retry after **15 s**, then doubling (30 s, 60 s, …), **capped at 5 minutes**;
- each wait gets **±20 % random jitter**, so the phones at one event don't retry together;
- a successful refresh (`200` or `304`) **resets** the backoff to 15 s;
- **manual refresh** (pull-to-refresh), a **`content_updated` push** and a **join** fetch at once, whatever the
  backoff (a push keeps its own `jitter_ms` delay, `API_V2.md`); a success among them resets the backoff too.

The safety poll's own interval (`API_V2.md` → when to fetch) is unchanged; the backoff only replaces it while refreshes
are failing. The status pill in §9 shows the refresh problem meanwhile.

## 2. Decoding (lenient)

`layout` decodes on its own, never failing the bundle: unknown keys are ignored; `null`, a missing key or a
non-object `layout` = no layout (the built-in screens); a non-number `catalogue` = 0; unknown screen names are dropped;
each screen, section and override decodes on its own and a bad one is dropped without losing the others; a section
without a non-empty `type` or an override without a non-empty `match` is dropped; a type mismatch reads as missing.
`when` may be one string or a list. `ids` keeps only integer entries. `show` keeps only strings.

## 3. Layout rules

The screens: `home`, `event_info`, `item_detail`, `place_detail`, `map_overlay`, `options_event` (catalogue 1) and
`schedule_tab`, `places_tab`, `updates_tab`, `onboarding` (catalogue 2).

1. **Validation**, per screen: the type name is trimmed and lower-cased and older names map across (`plan_today`
   and `liked` → `my_schedule`); a type not in this build's catalogue **for that screen** is dropped; a type appears
   once (the first wins); `show` parts are lower-cased, unknown parts for the type dropped, duplicates dropped, none
   left → the type's default parts (all of them); `title` trimmed, empty → none, over **60** characters → the first 59
   plus "…"; `limit` clamped to **1…20**; `when` entries trimmed, empty ones dropped; `ids` deduplicated in order, at
   most **20**; `text` trimmed, over **300** → 299 plus "…"; `image` kept only as an absolute `https` URL with a host
   of at most **500** characters; at most **24** sections (the rest dropped).
2. **Fallback**: no layout, no entry for the screen, or nothing left after validation → the built-in layout
   (`ScreenLayout.defaults` / `DEFAULTS`, today's fixed screens, below). The catalogue 2 screens have **no** built-in
   layout: nothing = today's tab (from `display`) or the built-in first-join cards.
3. **Overrides** (any screen with a subject; the server sends them for `item_detail` and `place_detail`): the first
   of at most **8** whose `match` fits the subject replaces the sections; an override with no valid section left is
   skipped (the next one is tried, then the screen's own sections). `category:<name>` compares trimmed and
   case-insensitively with the place's category (a schedule item: its place's); `tag:<tag>` with the subject's tags,
   case-insensitively. Anything else (no colon, an empty value, another kind) never matches.
4. **Home always ends with `website`**: when the Home sections don't list it, it is appended (it shows only when the
   event has a website).
5. **Visibility**: a section shows when the data it draws is there (any one of its type's `needs` facts; no needs =
   always) **and** every `when` condition holds. Conditions are a closed set, trimmed and lower-cased:
   `has:<fact>` (a known fact that is present), `has_plan` (= the `plan` fact), the states `model_available`,
   `now_playing`, `within_walk`, `before_start`, `during`, `after_end`, `day:YYYY-MM-DD` (today in the event's zone;
   must be a well-formed date) and `not:<condition>` (nests). **An unknown condition is false, and stays false when
   negated** (fail closed).
6. **Screenshot mode** never uses the bundle's layout: every screen is the built-in one, no Home tab, and the
   catalogue 2 screens are today's tabs. The store screenshots never change with a layout.

Built-in layouts (in order):

| Screen | Sections |
|---|---|
| `item_detail` | `header` (`time`, `status`, `tags`), `about`, `performers`, `good_to_know`, `links`, `place_link` |
| `place_detail` | `header` (`image`, `category`, `tags`, `address`, `distance`, `now_next`), `walk_map`, `about`, `hours`, `good_to_know`, `menu`, `links`, `at_this_location` |
| `event_info` | `header` (`website`), `about`, `faq`, `amenities`, `getting_there`, `accessibility`, `policies`, `weather_plan`, `links` |
| `options_event` | `header`, `website`, `event_info_link` |
| `map_overlay` | `now_playing`, `selected_place` |
| `home` | `header`, `urgent`, `countdown`, `my_schedule`, `map`, `updates` (limit 3), `faq` (limit 3), `getting_there`, `about` (+ `website`, rule 4) |

No `now_next` on the built-in Home (My schedule and the schedule show it); organizers can add it. `ask_about` stays
in the catalogue so older layouts validate, and draws nothing.

### The catalogue (what each type needs, per screen)

One component catalogue serves both the layouts and the assistant's chat answers (iOS `ComponentCatalogue` in
`Component.swift`, Android `ComponentCatalogue` in `Component.kt`); the layout side is built from it, so a type
added for a screen is a layout type. Needs are facts (§4); "always" = no needs.

| Screen | Type: needs |
|---|---|
| `item_detail` | `header`, `place_link`: always; `about`: `description` or `context.about`; `performers`: `context.performers`; `good_to_know`: `context.price`, `context.age_limit` or `context.accessibility`; `links`: `context.links`; `countdown`: `upcoming`; `ask_about`: `model_available` |
| `place_detail` | `header`: always; `walk_map`, `directions`: `coordinate`; `about`: as above; `hours`: `context.hours`; `menu`: `context.menu`; `good_to_know`: `context.age_limit` or `context.accessibility`; `links`: `context.links` or `website`; `at_this_location`, `now_next`: `items_here`; `ask_about` |
| `event_info` | `header` (part `website`): always; `about`; `faq`, `amenities`, `getting_there`, `accessibility`, `policies`, `weather_plan`, `links`: the matching `context.*` |
| `options_event` | `header`: always; `website`: `website`; `event_info_link`: `context` |
| `map_overlay` | `now_playing`: `now_playing`; `selected_place`, `status`: always; `update_banner`: `updates` |
| `home` | `header`, `my_schedule`, `status`: always; `urgent`: `urgent`; `countdown`: `before_start`; `now_next`, `whats_on`: `schedule`; `map`: `pins`; `places`: `locations`; `updates`, `update_banner`: `updates`; `faq`, `getting_there`, `links`: the matching `context.*`; `about`; `flyer`: `flyer`; `website`: `website` |
| `schedule_tab` | `status`, `featured`, `my_schedule`: always; `update_banner`: `updates`; `happening_now`, `up_next`, `timeline`, `by_day`, `by_place`: `schedule`. List types take the parts `time`, `place`, `tags`, `walk`, `progress`, `add` |
| `places_tab` | `status`, `featured`: always; `update_banner`: `updates`; `nearby`: `pins`; `by_category`, `all_places`: `locations`. Parts `image`, `category`, `now_next`, `distance`, `events` |
| `updates_tab` | `status`, `urgent`: always; `pinned`, `latest`, `earlier`: `updates`; `faq`, `getting_there`: the matching `context.*` |
| `onboarding` | `intro`, `welcome`, `notifications`, `lock_screen`, `plan`: always; `location`: `pins` (API-034) |

## 4. Facts

`ScreenFacts` computes what the rules read, from the bundle and a little app state.

- **Every screen** (`common`): `before_start` (now < the event's start); `after_end` (now ≥ its end), else `during`
  (now ≥ its start); `day:YYYY-MM-DD` (today in the event's zone); `now_playing` (an item is on now at a place with
  a coordinate); and from app state `model_available` (the on-device model), `plan` and `likes` (both: My schedule
  is not empty), `within_walk` (the subject is within walking range, **8 km** from the attendee, "here" included; no
  position or no coordinate = false). Only the place detail has a subject at a distance, so only it sets
  `within_walk` (`ScreenFacts.withinWalk`); elsewhere it is false.
- **A schedule item**: `description`, `tags`, `upcoming` (it starts after now); from its place `coordinate` and
  `category`; `context` plus `context.about|performers|price|age_limit|accessibility|links` for each non-empty part.
- **A place**: `description`, `tags`, `category`, `image`, `coordinate`, `website`, `items_here` (any item at it);
  `context` plus `context.about|menu|hours|age_limit|accessibility|links`.
- **The event** (Home, event info, Options, the tabs): `description`, `website`, `flyer`, `logo` (the event's or
  `display.logo_url`), `coordinate`, `schedule`, `locations`, `pins` (a place with a coordinate; never when
  `display.map` is false, §7), `updates`, `urgent`
  (an urgent update sent less than **12 h** ago); `context` plus
  `context.about|faq|amenities|getting_there|accessibility|policies|weather_plan|links`.
- The override subject: a place's category and tags; a schedule item's place's category and its own tags.
- Every fact name a `has:` may use: `description`, `image`, `coordinate`, `website`, `tags`, `category`, `flyer`,
  `logo`, `context`, the `context.*` names above (plus `context.age_limit`, `context.price`), `items_here`, `likes`,
  `plan`, `updates`, `urgent`, `locations`, `pins`, `schedule`, `upcoming`.

## 5. The one renderer and the screens drawn from layouts

- One renderer draws every component, whether it comes from a layout section or a chat answer (iOS `ComponentView`
  / `ScreenComponentView`, Android `ComponentView` / `ScreenComponentView`). A section's `title` replaces its heading;
  `limit` caps its list. A chat answer's screen component goes to the same view. The detail screens, the event's info
  page and Options' event rows hand their sections to it too, with their screen (`Component.screen`, none = Home's
  style) and subject, so each app has one switch over section types (arch rule `one-renderer`); where a screen draws
  a type its own way, that is a branch there.
- **Drawn from layouts**: Home (nothing but the `home` sections; taps open the item or place), the item detail, the
  place detail, the event's info page (search's event result, Options → About this event), Options' event rows, the
  map overlay (the Now playing strip and the selected place's card show only while `map_overlay` lists them), and
  the catalogue 2 screens (§6). With the built-in layouts each screen looks as it did before layouts.
- **About** merges the description and `context.about` once (`AboutText.merged`): both trimmed; one empty → the
  other; compared lower-case on letters and digits only, if one contains the other the longer one alone; else the
  context's about, a blank line, the description.
- **Home's About is collapsed first** (API-035): the card shows `event.about_summary` (the server's short summary of
  that merged text, `API_V2.md` → Event) and a **Show more** button (accessibility "Show the full About text"); tapped,
  the card shows the full merged text exactly as written and **Show less**. No button when the summary equals the
  merged text (compared trimmed, whitespace collapsed). Missing / `null` summary (older servers): the merged text cut
  to 4 lines with the same Show more / Show less. Expanded state is per event and per launch (not stored). Only Home's
  `about`: the event info page, the item and place details keep the full text.
- **Links for everyone involved** (API-036): wherever a `links` list or a website is drawn (place detail, item detail,
  the event info page, Home's `links`), each link is a row with an icon by `kind` (globe for `website`, the network's
  glyph or a generic one) and its title; the item detail shows each performer's `links` (and Apple Music, API-030)
  under that performer; the event info page and Home's `about` card end with **Organizer & sponsors** from
  `context.involved` (name, role in small text: Organizer / Sponsor / Partner / Presenter / Vendor, the note, then
  their links), hidden when empty. A tap opens the browser, counts usage `link_tap` (`<target>.<sha256 8>`) and logs
  `ui.link_tap` (target, kind, id, host).
- **Home's header line**: the event's day in its own zone ("Sat Nov 21"), then the address's first two
  comma-separated parts, joined with " · " (`HomeHeaderText.line`).
- **Home's urgent card** (`urgent`): the newest urgent update sent less than 12 h ago (and at most 5 min in the
  future) that wasn't dismissed; compact; swiped sideways (or the accessibility Dismiss action) it is **dismissed
  everywhere** for this event: one dismissed set per event shared by Home's card, the urgent banner and the Lock
  Screen's urgent block (either one's dismissal hides it in the others), and the newest-update banner leaves it too.
  It stays in Updates, and an Undo toast brings all of them back.
- **Countdowns** (`CountdownText`): every countdown the apps draw themselves (Home's `countdown` to the event's
  start, the item `countdown` on the item detail and in chat answers, Next on the tabletop glance) uses one format,
  so a rodeo 45 days away reads "45 days", not "1082:19:04". The line under it already gives the start in the
  event's zone. The time left is rounded **up** to whole seconds (`seconds(from:to:)`); 0 or less → no countdown
  (the view hides it).

  | Time left | Text (`format`) | Spoken (`accessibilityLabel`) | Changes |
  |---|---|---|---|
  | under 1 hour | `M:SS`: "14:05", "0:59" | "14 minutes 5 seconds", "59 seconds" | each second |
  | 1 hour to under 1 day | `H:MM:SS`: "2:14:05" | "2 hours 14 minutes 5 seconds" | each second |
  | 1 day to under 7 days | "3d 4h 12m" (seconds dropped, never rounded up) | "3 days 4 hours 12 minutes" | each minute |
  | 7 days or more | whole days: "45 days" | "45 days" | each day |

  Spoken units leave out zeros and say "1 day", "1 hour", "1 minute", "1 second" in the singular (86 400 s →
  "1d 0h 0m", spoken "1 day"). The clock under a day is what iOS's system timer showed before (and what the
  tabletop glance always showed). **`nextTick(from:to:)`**: when the text next changes, so views redraw only then:
  with `s` the rounded-up seconds, the next value is `s − 1` under a day, `⌊s / 60⌋ · 60 − 1` from 1 day, and
  `⌊s / 86 400⌋ · 86 400 − 1` from 7 days; the tick is at `to − next` (none once `s ≤ 0`). Shared test cases
  (seconds → text / spoken): 0 and −5 → none; 1 → "0:01" / "1 second"; 59 → "0:59" / "59 seconds"; 845 → "14:05" /
  "14 minutes 5 seconds"; 3 600 → "1:00:00" / "1 hour"; 8 045 → "2:14:05" / "2 hours 14 minutes 5 seconds";
  86 399 → "23:59:59" / "23 hours 59 minutes 59 seconds"; 86 400 → "1d 0h 0m" / "1 day"; 86 460 → "1d 0h 1m" /
  "1 day 1 minute"; 274 350 → "3d 4h 12m" / "3 days 4 hours 12 minutes"; 604 740 → "6d 23h 59m" / "6 days 23 hours
  59 minutes"; 604 800 → "7 days"; 3 896 340 (45 d 2 h 19 m) → "45 days"; 34 560 000 → "400 days". Rounding:
  0.3 s → 1, 10 s → 10, −0.5 s → 0. Ticks (from 0): to 8 045.5 s → 0.5 s; to 274 350 s → 31 s; to 3 896 340 s →
  8 341 s; to 86 400 s → 1 s; to 0 → none. The Live Activity / Live Update keep the system's own ticking timer
  (a widget or notification can't redraw custom text each second).
- **`update_banner`** draws the newest unread update ([glance](glance.md)) where the organizer placed it; while Home's
  layout has one, the fixed banner above Home stays away. **`status`** draws nothing: the fixed status pills (§9) stay
  where they are whatever the layout says. Safety rules stay on the device: urgent shows for 12 h, the offline notice
  is fixed.

## 6. Catalogue 2 screens

Read from the sections before the facts (`layoutSections` / `rememberLayoutSections`); none = today's screen.

- **Schedule tab** (`TabListLayout.schedule`): My schedule shows only when `my_schedule` is listed; the list style is
  the first of `timeline` → timeline, `by_day` → by day, `by_place` → by location, `happening_now` / `up_next` → now
  and next (the `display.schedule_style` values); `featured` ids (unknown ids skipped) lead in their own section
  titled by the section's `title`, else "Featured", not while searching or filtered to one place. Without a list
  type the style stays `display`'s.
- **Places tab** (`TabListLayout.places`): `by_category` → grouped; `all_places` / `nearby` → cards when the section
  shows `image`, else the list; the first list type wins; `featured` ids lead ("Featured" or the `title`), among the
  places the filter leaves, not while searching.
- Beside the map (the unfolded secondary pane) both lists keep `display`'s styles.
- **Updates tab** (`UpdatesLayout.groups`): updates newest first (ties: higher id first); each section takes the
  updates no earlier section took: `urgent` ("Urgent": urgent and sent less than 12 h ago), `pinned` ("Pinned": its
  `ids` in order, unknown ids skipped), `latest` ("Latest": sent less than 24 h ago, or with no send time),
  `earlier` ("Earlier": the rest); `limit` caps a group; an empty group is left out; the section's `title` replaces
  the heading; `faq` and `getting_there` are cards ("FAQ", "Getting There") drawn only with that context. Nothing
  gets lost: when the layout lists any of urgent / pinned / latest / earlier, the updates no section took go last as
  "Earlier". A jump to an update scrolls to its row in its group.
- **First-join cards** (`OnboardingLayout.of`): the cards in the organizer's order from `intro`, `welcome`,
  `location`, `notifications`, `lock_screen`, `plan`; `welcome` (its `title`, `text` and https `image`) is skipped
  when it has neither title nor text; `plan` only with the on-device planner; no card listed → the built-in cards.
- Row parts (`show` on list types) are validated but not drawn yet.
- `live_activity` (catalogue 2's Lock Screen settings) is in [live-follow](live-follow.md).

## 7. Display and tabs

`display` resolves with the client defaults when it or a key is missing or unknown: `locations_style` `list`,
`schedule_style` `by_day`, `map_clustering` false, `map_fit_all` true, `show_location_images` true, `enable_search`
true, `group_by_category` false, `secondary_pane` `locations`, `accent_color` only as a valid hex colour (else none),
`logo_url` only when non-blank, `map` (below).

**Schedule-only events (API-034).** `display.map` false = the event has no map. A missing key (an older server or
cached bundle) = the event has a map when any location has a valid coordinate (not null, not `0,0`); a schedule-only
event's bundle sends every place coordinate as null, so an app that doesn't read the key still finds no pin. Without a
map, both apps:

- show no Map tab (even when `display.tabs` lists it; it doesn't count toward the five) and no map pane beside the
  list on an unfolded foldable or iPhone Duo (`secondary_pane` falls back to `schedule`), and draw no Home `map`
  section, no `nearby`, `walk_map` or `directions` (their facts are absent);
- leave out "Show on map", map navigation and the Map Lock Screen button ([live-follow](live-follow.md) §5);
- show no distances, compass arrows, walk times or routes for places, and never ask for the location: no onboarding
  `location` card, no permission prompt from Home or Places ([glance](glance.md) §9, [planner](planner.md) §7);
- keep places as names: the item's place row ("Salon A"), the Places tab, search and the assistant all work; a place
  detail has no map or directions.

Shared test cases (`TabLayout` / `DisplayConfig`): `map: false` with tabs `[home, map, schedule, notifications]` →
`[home, schedule, notifications]`, default `home`; `map` missing with a place at `32.7, -97.3` → has a map; missing
with only null and `0,0` coordinates → no map; `map: true` → has a map.

The tabs (`TabLayout.resolve`):

- The tabs `display.tabs` lists, in its order, unknown values and duplicates dropped, `map` dropped without a map
  (above); none listed → Map (only with a map), Places
  (`locations`), Schedule, Flyer (only when the event has a flyer), Updates (`notifications`). Flyer shows only when
  listed (or by default with a flyer).
- **Home is always on, first and the default tab** (`withHome`), whatever the bundle lists, so a cached or older
  bundle can't make it come and go. **At most 5 tabs**, never a More tab: over five, Flyer is dropped first, then
  Places when the Map is there, then the last tab that isn't Updates. The cut sees the whole listed list, so it never
  just drops whatever is listed sixth.
- In screenshot mode Home is removed (and a `home` default ignored): the listed tabs, at most five, default
  `default_tab` when listed, else Map, else the first.
- The Locations tab is titled **"Places"**; screenshot mode keeps "Locations".
- **Options** (the gear) sits on one tab's root only: Home's header row, else Updates, else the first tab
  (`optionsTab`).
- **Map navigation** (`MapNavigation`): a pin's card pushes the place's detail over the map; "Show on map" from any
  detail (one pushed over the map included) pops back to the map and focuses the pin, so its card and walking route
  show; the focus is consumed once.
- `tab_view` usage counts use the tab's key (`home` included).

## 8. Theme and colour slots (API-023)

`event.theme` (light and dark, each `primary` / `secondary` / `tertiary` as `#RRGGBB`) **wins over `accent_color`**.
Decoding is lenient: a value that isn't `#RRGGBB`, a missing role or a missing mode means the fallback for it.

- The mode follows the system appearance. Per role and mode: **primary** = this mode's, else `accent_color`, else
  the other mode's, else the brand; **secondary** and **tertiary** = this mode's, else the other mode's, else none.
- **primary** → the tint: buttons, selected tabs and items, links, prominent controls.
- **secondary** → soft surfaces: a light wash of it on the cards, **14 %** of it over the card's surface in light
  mode, **24 %** in dark (the server's `--color-brand-soft`).
- **tertiary** → highlights: progress bars.
- Text on a filled colour (prominent buttons, the selected chip, badges on the tint) follows the server's WCAG rule
  on both apps, per mode: white when it reaches **4.5:1**, else the ink `#120F22` when that does, else whichever
  contrasts more (`ThemeContrast.onColor`; the brand's dark `#9D7BEA` gets ink). Never left to the platform's
  default white.
- Without a theme, `accent_color` tints the app (primary only); without either, the brand purple **`#431F86`**
  (light) / **`#9D7BEA`** (dark), never the platform's blue or dynamic colour.
- **Screenshot mode** keeps the brand purple: no theme, no accent.
- The Lock Screen's accent (Live Activity / Live Update) is the theme's **light** primary, else `accent_color`, else
  the brand; urgent stays red.

## 9. Status pills, swipe to dismiss and the in-app banner

- **Status pills**, small floating capsules at the top of the tab content, top to bottom: **Event ended**
  (`status == "archived"`), the refresh problem while the last refresh failed ("Offline · Updated 3:41 PM ·
  everything still works" offline, else "Can't update · Updated 3:41 PM"; the last successful refresh in the
  **device's** time zone, with the date when it wasn't today; just "Offline" / "Can't update" without one), and
  **Instant updates on** (green, a preview phone, API-026). No Demo pill (the free limit is the server's, API-025).
  None in screenshot mode. Options → **Status** keeps the same information.
- On Home and the list tabs the pills **take their height** at the top (the content starts below them, so they never
  cover its first row); over the map they float.
- **Swipe up to dismiss** (`SwipeUpToDismiss`, rule `SwipeDismissRule`), for every pill and banner (the status pills,
  the newest-update banner, the urgent banner, the in-app banner, the update-available banner): dragged up it follows
  the finger 1:1; pulled down it rubber-bands at a fifth of the pull, at most **24** pt / dp; released past **30 %**
  of its height up, or flicked so that the predicted end is a full height up, it slides off the top and is dismissed;
  otherwise it springs back. With Reduce Motion: a shorter slide, no spring. A Dismiss accessibility action does the
  same.
- A dismissed pill stays away **for the session** (by id `ended` / `refresh` / `instant`); a new refresh problem (the
  refresh text changes) shows the refresh pill again.
- **In-app banner**: an organizer update pushed while the app is in the foreground shows as the app's own top card
  for **6 s** (urgent **10 s**, red), not the system banner (the notification list keeps it, posted silently, urgent
  ones too); tap → Updates at that update; swipe up dismisses it. Never in screenshot mode.

## Differences between the apps

Each app doc lists its own with the reason; the ones that change behaviour:

- Containers: Android also fills Material's container colours (navigation indicators, selected chips) from the
  theme, with readable text on them; SwiftUI has no such roles, so iOS has nothing to fill.
