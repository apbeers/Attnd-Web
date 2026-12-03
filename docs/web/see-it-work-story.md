---
kind: reference
summary: The "See it work" story: the story files, the captures (app story states, console capture), the videos, the story.json manifest the page reads, publish_story and the CI that makes a set.
read-when: changing the See it work story, its captures, videos, manifest or publish_story, or adding a story step
owns:
  - "home/story/**"
  - "home/story_files.py"
  - "home/story_manifest.py"
  - "home/management/commands/publish_story.py"
  - "home/tests_story.py"
  - "home/migrations/0002_storyset.py"
  - "scripts/story/**"
  - ".github/workflows/story.yml"
---
# See it work: the story capture pipeline

The `/see-it-work/` page (and the home page's hero clip) tells two stories with real captures of the product: the
**attendee** track (a day at the DEMO festival, on both phones, as a time-lapse) and the **organizer** track (paste a
website → the import → review → the chat adds a place → Publish → it shows up on phones). This doc is the contract
between the capture pipeline (story files → captures → videos → `publish_story`) and the page, which only reads the
published manifest.

```
home/story/*.toml ──► iOS store-screenshots.yml (story: true)      ─┐  app PNGs, element boxes, clips
                  ├─► Android store-screenshots.yml (story: true)  ─┤
                  └─► web story.yml: console_capture.cjs (Playwright) ─┤  console PNGs + a WebM
                                                                       ▼
                     scripts/story/stitch.py (ffmpeg) ─► videos ─► manage.py publish_story <dir>  (dev only)
                                                                       ▼
                     media storage story/<set>/…  +  home.StorySet row (current) ─► /see-it-work/ page
```

## The story files (`home/story/<track>.toml`)

One TOML file per track; the apps' capture scripts read the same files (fetched from attnd-web `develop`, see CI).
`home/story_files.py` parses and validates them (`load_tracks()`; errors name the file and step).

```toml
track = "attendee"                 # id; the file name without .toml
title = "A day at the festival"
summary = "One attendee's day at the DEMO festival."
event = "DEMO"                     # the event the app captures join (dev server)
opens = "10:30"                    # story clock: the first day's gates open at this local time (attendee track)
order = 1                          # the page's track order

[[steps]]
id = "home"                        # unique in the track: [a-z0-9-]
time = "10:00"                     # the story clock (event-local HH:MM; required on the attendee track)
caption = "Before the gates open: the countdown and your plan."   # <= 90 characters, one sentence
platforms = ["ios", "android"]     # ios | android | web (console)
seconds = 4.0                      # this step's length in the clips (2-8 s)
app = { screen = "home" }          # app story state (below), for ios / android
highlight = { element = "home.countdown", box = [4, 18, 92, 16] }  # element id and/or x, y, w, h in % of the image
```

- **`app.screen`** is a story state both apps' screenshot modes know (next section); `app.location` names a place
  (the `walk` target), `app.lock = true` asks for the Lock Screen capture.
- **`console`** (organizer track): `{ page = "<capture id>" }`, one of the captures `scripts/story/console_capture.cjs`
  makes (below); `phones = "<attendee step id>"` on a step reuses that step's phone captures (the before/after pair).
- **`highlight`**: `element` is an accessibility identifier (iOS), test tag (Android) or `data-story` attribute
  (console); the capture exports its box, which wins. `box = [x, y, w, h]` (percent of the image) is the hand-set
  fallback while an element has no exported box. Both may be omitted (no highlight).
- **Adding a step**: add it to the file (an existing `app.screen` / `console.page`, or add the state in both apps /
  the capture script first), run `uv run python manage.py test home.tests_story`, then regenerate (below).

## App story states (screenshot mode, both apps)

The apps' screenshot modes (iOS `ScreenshotMode`, `docs/store.md`; Android `ScreenshotRequest`, `docs/ci-and-store.md`)
take a **story clock** besides the screen: iOS `-AttndStoryClock 13:00 -AttndStoryOpens 10:30`, Android
`--es attnd_story_clock 13:00 --es attnd_story_opens 10:30`. With a clock the app rebases the DEMO bundle in memory
(`StoryClock`, pure, the same test cases on both apps): every time moves so the first day's opening reads `opens`
and "now" reads the clock in the event's time zone; updates not yet sent at that time are dropped. Nothing is stored.

| `app.screen` | What it shows |
|---|---|
| `launch` | The launch screen, no event joined: scan the code, events nearby, the code field (the join step; the scripts grant location and place the device so the nearby list loads without a prompt) |
| `home` | Home with My schedule seeded (screenshot mode's seed at the story time) |
| `map` | The Map tab (all the places), no position |
| `location` | The place `app.location` names, its detail page (the organizer's `phones` step: DEMO's Taco Row, the place the console's chat adds) |
| `live` | The Live Activity / Live Update on the Lock Screen (iOS: the app's rendered Lock Screen, `live-activity-preview`; Android: the real lock screen with the device clock at the story time) |
| `walk` | The Map tab on `app.location` (default "Panther Island Pavilion") with the walk from a spot ~300 m away (simulator / emulator location set by the script) |
| `urgent` | Home with an urgent update "Gates moved to Lot B" sent 2 minutes before the story time |
| `wrap` | The Lock Screen follow after the day: My schedule = the day's last sets, "That's a wrap for today" |
| `heart` | The Schedule tab's My Schedule with the next set just added (♥ filled) |
| `ask` | Ask Attnd over Home answering "tacos near the main stage" (rule-based router, never the on-device model) |
| `clip` | iOS only, skipped: the simulator can't show an App Clip card (it needs an App Clip Code / NFC / Safari banner on a device) |

Every app capture is made twice: light (<step>.png) and, right after, the same screen in **dark mode**
(<step>.dark.png: iOS `simctl ui appearance dark`, Android `cmd uimode night yes`; `STORY_DARK=0` skips it).
`STORY_VIDEO=0` skips the screen recordings and `STORY_OUT` sets the output folder (the platform graph's screens
capture uses both, [`platform-graph.md`](../system/platform-graph.md) → Screens).

Each capture also writes its **element boxes**: <image>.elements.json beside the PNG, a list of
`{"id": "home.countdown", "x": 4.1, "y": 18.0, "w": 91.8, "h": 15.6}` (percent of the screenshot, origin top
left). iOS: the views tagged with `storyElement(_:)` (or `storyElement(_:when:)` for one instance of a list) report
their frames from the app (Documents/attnd-story-elements.json); Android: `uiautomator dump` of the `testTag`s
(exposed as resource ids in screenshot mode; any `<screen>.<element>` tag). The platform graph joins the same ids and
format to its element nodes ([`platform-graph.md`](../system/platform-graph.md) → Screens).

## Console captures (`scripts/story/console_capture.cjs`)

Playwright (Chromium, 1440×900 at 2x, light, and each page again under prefers-color-scheme: dark → <step>.dark.png) against a local dev server started by `scripts/story/console_server.py`:
its own database and a story account, and **recorded AI responses** (`scripts/story/recorded_ai.json`, hand-written
from the DEMO festival: the crawler "reads" the recorded pages, the extraction returns the recorded festival, Ask
Attnd's model is a scripted provider that calls the real `add_location` tool, and every other Claude call raises: no AI
call, no credit spent). Captures (`page` ids): `poster` (the attendee track's first step: the live event's printable
poster, its print links hidden; light only, it's paper), `paste` (the new-event form with the website), `import` (the import
job's progress), `review` (the new event's overview), `chat` (Ask Attnd's run adding "Taco Row", the DEMO place the recorded website leaves out, so the apps' `location`
capture of DEMO's Taco Row is the same place), `publish` (the
unpublished-changes bar with Publish), `phones` (the before / after
pair: the attendees' bundle from the API before and after Publish, drawn as the app's Places list by the script). Before
the chat the script publishes the event, so the chat's change is a draft until the Publish step. Each PNG gets its
.elements.json from the selectors in `ELEMENTS`. No screen video: Chromium's recorder stalls screenshots once the chat
has run, so the organizer clip is made from the stills.

## Videos (`scripts/story/stitch.py`, ffmpeg)

From the stills (a frame per step drawn with Pillow: the brand gradient, the capture(s) with the highlight box, the
caption and the story clock; a slow zoom and 0.4 s cross-fades; the apps' short `.mov` / `.mp4` screen recordings stay
in the artifacts for hand editing): `hero` (both tracks, 1920×1080, ≤ 30 s, steps shortened to fit), `attendee`
(1080×1920, the iPhone and the Android phone side by side) and `organizer` (1920×1080), each as **MP4** (H.264 High
4.0, yuv420p, CRF 23, faststart, no audio) and **WebM** (VP9) plus a poster JPEG; videos.json and segments.json
(each step's start / end in its clip) for the manifest. **Store preview files** (artifacts only, never uploaded):
`videos/store/app-store-preview-886x1920.mp4` (Apple's app preview spec, checked Dec 2026: 886×1920 portrait for the
6.9", 6.3" and 6.5" iPhones, 15–30 s, ≤ 30 fps, H.264 High ≤ 4.0 at 10–12 Mbps, stereo AAC 256 kbps 48 kHz: a silent
track) and `videos/store/play-preview-1080x1920.mp4` (Play takes a YouTube link, not a file: upload it to YouTube by
hand; Google's current spec page couldn't be read from the build session). `stitch.py --check` validates sizes,
lengths, codec, frame rate and the App Store audio track.

## The manifest (story.json)

`home/story_manifest.py` builds it from an artifact directory; `publish_story` uploads it with the files.

```json
{
  "schema": 1,
  "set": "20261202-1804-a1b2c3d",
  "generated_at": "2026-12-02T18:04:11Z",
  "sources": {"web": "a1b2c3d…", "ios": "e4f5a6b…", "android": "c7d8e9f…"},
  "videos": {
    "hero":      {"mp4": "https://…/story/20261202-1804-a1b2c3d/hero.mp4", "webm": "https://…/hero.webm",
                  "poster": "https://…/hero.jpg", "width": 1920, "height": 1080, "seconds": 28.0},
    "attendee":  {"mp4": "…", "webm": "…", "poster": "…", "width": 1080, "height": 1920, "seconds": 32.0},
    "organizer": {"mp4": "…", "webm": "…", "poster": "…", "width": 1920, "height": 1080, "seconds": 30.0}
  },
  "tracks": [
    {"id": "attendee", "title": "A day at the festival", "summary": "…", "order": 1,
     "steps": [
       {"id": "home", "caption": "Before the gates open: the countdown and your plan.", "time": "10:00",
        "platforms": {
          "ios": {"image": "https://…/attendee/home/ios.png?w=430", "image_2x": "https://…?w=860",
                  "original": "https://…/attendee/home/ios.png", "image_dark": "…", "image_dark_2x": "…",
                  "original_dark": "…", "width": 1206, "height": 2622,
                  "highlight": {"id": "home.countdown", "x": 4.1, "y": 18.0, "w": 91.8, "h": 15.6}},
          "android": {"image": "…", "image_2x": "…", "original": "…", "width": 1344, "height": 2992,
                      "highlight": null}
        },
        "video": {"clip": "attendee", "start": 0.0, "end": 4.0}}
     ]}
  ]
}
```

- `image_dark` / `image_dark_2x` / `original_dark`: the same from <step>.dark.png, only when the set has it (the
  page puts them in a `<picture>` source under prefers-color-scheme: dark; without them the light image is used).
- `image` is 430 px wide for phones and 1440 for the console, `image_2x` twice that (Cloudinary transforms through
  `attnd.images.variant`; local dev gets Pillow copies). `highlight` is null when the step has none or no box was found;
  `time` is null on the organizer track; `video` is null when the step isn't in a clip.
- A step whose capture is missing for a platform omits that platform; a step with no platform left is dropped (the
  page shows what exists). Unknown keys may be added later: readers ignore them.
- **The page** (`home/story_page.py`, docs/web/home-and-onboarding.md → See it work) maps it to its two tracks and,
  until a set is published, reads a placeholder in this schema (`home/static/home/story/story.json`, `"placeholder": true`,
  plus the page-only keys `title`, `text`, `screen`, `focus`, `tap`, `connect`).
- **Where it lives**: `home.StorySet` (one row per published set: `set`, `manifest`, `created_at`, `current`); the
  page calls `home.story_manifest.current()` (the current row's manifest or None, cached 5 min). Files are under
  `story/<set>/` in the media storage (images: default storage; videos: Cloudinary video storage; nothing is
  deleted, the last 5 rows are kept).

## Publishing (`manage.py publish_story <artifact dir> [--dry-run] [--keep 5]`)

Validates the directory against the story files (every step's captures, the clips), uploads everything under
`story/<set>/`, builds the manifest with the storage URLs, saves a `StorySet` row and makes it current only when
everything uploaded (a failed run leaves the last good set current). `--dry-run` prints the manifest with local
paths. Dev only for now: the web `story.yml` workflow runs it against attnd-dev.

## Regenerating a set

1. iOS: Actions → "Store screenshots" → `story: true` (never uploads to App Store Connect) → artifact `story-ios`.
2. Android: Actions → "Store screenshots" → `story: true` (never uploads to Play) → artifact `story-android`.
3. Web: Actions → "Story" (`story.yml`, ref `develop`; a manual workflow can only be started once its file is on
   `main`, so it becomes available with the next release; until then the same steps run locally, below): downloads the newest `story-ios` / `story-android` artifacts
   (or the runs named by the `ios_run` / `android_run` inputs), runs the console capture against a local server with a
   Postgres service, stitches the videos (artifact `story-set`), then (input `publish`, default on) `publish_story`
   against **attnd-dev** only: the job (environment dev) reads attnd-dev's config vars through the Heroku Platform API
   (masked; refused for any other app) and runs the command on the runner against dev's database and Cloudinary.

Locally: `uv run python scripts/story/console_server.py &` (its own database `attnd_story_capture`, port 8791, story
account `story@example.org`), `node scripts/story/console_capture.cjs out` (Playwright on the `NODE_PATH`), copy the
app artifacts' `ios/` and `android/` folders into `out`, `uv run python scripts/story/stitch.py out`, then
`uv run python manage.py publish_story out --dry-run`.
