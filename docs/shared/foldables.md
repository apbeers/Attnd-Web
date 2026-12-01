---
kind: shared-spec
summary: Two panes and fold postures both apps implement: PanePair, the primary pane per screen, posture rules, detail and Home columns, the tabletop glance and split, the Undo toast pane, keeping state across fold / unfold.
read-when: changing layouts, panes, the map arrangement, tabletop or anything posture-related in either app
owns:
---
# Foldables and two panes (shared by iOS and Android)

iPhone Duo (iOS) and Android foldables run the same layout rules. How each app builds them: iOS
[`docs/features/iphone-duo.md`](../../../Attnd-iOS/docs/features/iphone-duo.md) (which also has the iOS-only Duo
screens), Android [`docs/features/foldables.md`](../../../Attnd-Android/docs/features/foldables.md). What `display`
and the layouts say is in [screens](screens.md). iOS is the reference.

**Tests**, the same cases on both apps:

| Rule | iOS (`AttndTests/`) | Android (`unit/`) |
|---|---|---|
| `FoldPosture.of` | `DisplayLogicTests.testFoldPosture` | `FoldRulesTest.foldPosture_iosCases` (+ `foldPosture_android`) |
| `UndoToastPane` | `DuoFeaturesTests.testUndoToastStaysInOnePane` | `FoldRulesTest.undoToastStaysInOnePane` |
| `TabletopGlance` | `DuoFeaturesTests.testTabletopGlancePrefersMySchedule`, `testTabletopOfferOnlyOnceWhileLive` | `FoldRulesTest.tabletopGlancePrefersMySchedule`, `tabletopOfferOnlyOnceWhileLive`, `tabletopCountdown` |
| `DetailColumns`, `HomeColumns`, `TabletopSplit`, `FoldRules` | `ScreenLayoutTests.testDetailColumnsFromTheContainerWidth`, `testHomeColumns_BalancedAndInOrder`, `testHomeTabletopHalves`, `testFoldRules` | `ScreenLayoutTest.detailColumnsFromTheContainerWidth`, `homeColumnsBalancedAndInOrder`, `homeTabletopHalves`, `foldRules` |
| `PanePairRule` | `DuoFeaturesTests.testPanePairSplitsAlongItsAxes` | (none: the scaffold decides) |

## 1. Principles

- **Folding is a resize, not a rebuild.** A fold, unfold or rotation changes the size (and size class / window
  posture); state is never rebuilt on a size change. Sheets, pushed details, the chat, composer text and search
  text survive.
- **Layouts follow their container and the fold, never the device**: no screen bounds, device idiom, orientation or
  size / orientation resource qualifiers decide a layout; container width, size class and the reported fold do.
- **The platform places panes.** Two-pane screens use one container (`PanePair`) that hands the split to the
  system's own two-pane layout, which keeps panes off the fold. Only a few custom pieces read the fold themselves:
  the tabletop glance, the Undo toast and floating overlays.
- No tablet-only layouts; everything wide also simply works on any wide container.

## 2. PanePair

- The app's one two-pane container: a **primary** (main) pane and an optional **secondary** (supporting) pane. A
  screen says whether it wants the secondary right now; the container decides whether it fits.
- It sits only at the top of a tab or a full-screen cover, never inside a list, a list-detail container or a scroll
  view; each pane brings its own navigation.
- The **primary is always the same view in the same place**, so it keeps its identity and state when the secondary
  comes and goes (one map view, one chat list, Home's first column's scroll). It is told whether the secondary is on
  screen, so alone it can show what the other pane would (Home's first column then holds every section; the Map's
  floating button moves).
- The system puts the primary **leading / top** and the secondary trailing / below; on a compact container the
  primary is alone.
- Used by: **the Map** (the map + `display.secondary_pane`: `locations` (default), `schedule`, `now_next`; `none` =
  the map alone), **Home** (two columns, §5) and **Ask Attnd / My plan** (the chat + the last answer's component).
  Places and Schedule keep the platform's list-detail container; item and place details use `DetailColumns` (§4).
- **Linked panes** (the Map): tapping a place in the secondary pane makes it the map's selected pin (card and walking
  route), the same selection as tapping the pin.

## 3. Primary panes and the fold (`FoldRules`)

What each screen is when folded (`FoldRules.primary`) and what the folded layout shows for an unfolded state
(`FoldRules.folded`):

| Screen | Primary | Folded |
|---|---|---|
| Map | `map` | the map, with the pane's pick as the selected pin |
| Schedule, Places | `list` | a selected detail pushed over the list (Back returns to it); none selected → the list |
| Home | `sections` | the same (one ordering of sections) |
| Ask Attnd / My plan | `chat` | the same |
| Item / place detail | `detail` | the same |

**`FoldPosture.of(container, folds)`**: each fold rectangle in the container's own coordinates is clipped to the
container (one that doesn't touch it is skipped); the first that qualifies wins:

- **tabletop** (`foldMinY`, `foldMaxY`): wider than tall, at least **half** the container's width, its middle
  between **25 %** and **75 %** of the height;
- **book** (`foldMinX`, `foldMaxX`): taller than wide, at least half the height, its middle between 25 % and 75 % of
  the width;
- else **flat**.

## 4. Detail columns (`DetailColumns`)

- Item and place details go **two columns from a container width of 700** (pt / dp), never a device check.
- Leading: place detail `header`, `walk_map`, `directions`, `now_next`; item detail `header`, `place_link`,
  `countdown`. Trailing: every other section. Each keeps layout order.
- Two columns only with a non-empty leading side and **at least 3** trailing sections; else one readable column, at
  most **680** wide and centred (on containers of 700 and more).
- Both columns start at the same top, with equal margins from the edges and the fold.

## 5. Home columns (`HomeColumns`)

- On a wide container Home is two **independent** scroll columns (a `PanePair`), split on the fold by the system.
- `header`, `urgent`, `countdown`, `now_next` lead the first column; the rest are balanced: each section goes to
  the column whose weight so far is lower (equal → the first), keeping order within each column. Weights: `map`,
  `my_schedule`, `my_day`, `faq`, `whats_on`, `places` = 3; `updates`, `getting_there`, `amenities`, `about` = 2;
  anything else = 1.
- Every section stays inside its column (carousels size their cards from their own column and clip there).

## 6. Tabletop

When Home's container reports a tabletop fold (and not in screenshot mode):

- **The top half is a glance that never scrolls** (it ends at the fold's top; nothing sits on the fold): the event,
  the time, the urgent announcement in solid red, **Now** with its progress and **Next** with a live countdown, in big
  type that scales to the half.
- **The bottom half** is the rest of Home as one list: the Home sections minus what the glance shows
  (`TabletopSplit.glanceTypes`: `header`, `urgent`, `countdown`, `now_next`, `now_playing`; the map stays in the list).
- **`TabletopGlance.of`**: Now and Next from My schedule first, else the event's own. Timed items only, ordered by
  start then id. Now: My schedule's item on now that **started last**, else the event's **earliest started**; Next:
  the first upcoming item of My schedule, else the event's first. `nowIsMine` / `nextIsMine` say which.
- The countdown to Next is [screens](screens.md) §5's `CountdownText`: "1:05:09" over an hour, "12:05", "0:09",
  "3d 4h 12m" from a day; never negative.
- `TabletopGlance.isLive`: between the event's start and end when both are set (end after start), else while an
  item is on or one starts within **2 h**; `shouldOffer` = live, not offered before and the mode not on (for iOS's At
  the Event offer, §8).
- `TabletopSplit.home` (top: `header`, `urgent`, `countdown`, `now_next`, `map`; nil when either half would be empty)
  is the plain split kept for tests; the screens use the glance.
- The Map in tabletop follows its pane container (the pane below the map).

## 7. The Undo toast pane (`UndoToastPane`)

The Undo toast (from My schedule's history, [my-schedule](my-schedule.md)) stays in **one pane**, never across the
fold: `span(containerWidth, fold, windowMidX, touchX)`:

- The split is the reported vertical fold, else the middle of a wide window without one (a flat-open inner display),
  else none → the full width.
- A split within **120** of either edge → the full width.
- The pane where the action was tapped (`touchX` left of the split → leading, right of it → trailing); otherwise the
  **leading** pane (the primary, which `PanePair` always places leading). The toast is centred there, above the
  floating buttons.
- `touchX` is where the action was tapped: iOS records the heart's tap, Android the last pointer down anywhere.
  Every other Undo source (Home's urgent card, the chat's proposals) sits in the primary pane, so both land in the
  same pane.

## 8. Keeping state across fold / unfold

- **One map** for every posture: the map is `PanePair`'s primary, so the platform map view, its camera and tiles
  survive. The selection and chips live in the Map tab's own UI state, not in the map view.
- **Home** keeps the section at the top **by its key** across one column ↔ two columns ↔ tabletop (indices differ
  between layouts).
- **Schedule / Places** keep the list and the selected detail (§3); **the chat** keeps its transcript, scroll and
  composer (controller state); sheets and pushed stacks are app state.
- iOS-only Duo screens (time-travel map, stage vs stage, the flyer + map, drag between panes, the planning board, and
  the tabletop At the Event mode with its one-time offer) are in the iOS doc.

## Differences between the apps

- When the panes split: iOS asks `ArrangementView` (Home and the chat side by side only on regular width when wider
  than tall; the Map on regular width, beside or below); Android asks Material3 adaptive's supporting-pane scaffold
  (Home and the chat from expanded width; the Map from medium width).
- Android reports hinges also while flat open, so a horizontal hinge means tabletop only when the window is
  half-opened, and a zero-width hinge counts; on iOS the fold region exists only while partly folded.
- Only iOS has the tabletop At the Event mode and its one-time offer; Android draws the glance and the list.
