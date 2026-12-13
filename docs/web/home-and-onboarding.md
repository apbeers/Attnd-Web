---
kind: reference
summary: The public home page, the composer, showcase events, the gallery, claims, covers; See it work (the story manifest, the remote-control sandbox, the embed widget), the clickable prototype and per-prospect pitch pages.
read-when: changing the public site, sign-up onboarding, showcase events or gallery covers
owns:
  - "home/**"
  - "public/**"
  - "brand/**"
  - "scripts/make_icons.py"
  - "scripts/make_og_image.py"
  - "events/showcase.py"
  - "events/covers.py"
---
# Home page and onboarding

## Onboarding: the home page and "Try it on your event" (`home/`)
- **Home page** (`home/views.home`, `home/templates/home/home.html` + `onboarding.css` + `home.js`; our own design and
  words): a greeting with the Attnd mark, the **composer** (`_composer.html`, the same on the home page, See it work's #build and the console's first screen:
  typed placeholder examples, the short set `PLACEHOLDERS_SHORT` on phones so a whole one fits; attach and mic are
  matching 44 px icon buttons with 20 px icons, the Build my event pill never shrinks below its label and the bar wraps
  rather than clip; attach a
  flyer / PDF / spreadsheet checked by its first bytes, speak (Web Speech), **Build my event**), the chips (Import from a
  website · Start from a flyer · Just looking: the website and the flyer are the main way in; they fill the composer and switch the
  **live phone preview** beside the hero, `_phone.html`: HTML/CSS drawn from the showcase looks with their themes,
  crossfades only without reduced motion), **See it live** (`_gallery.html`, `_card.html`: kind pills over a grid (no
  map view), cards with cover or theme colours, dates, swatches and a join QR top right beside the name on every screen size; phones also get Open in Attnd), feature
  sections (three rows with real app screenshots in a phone frame: Places, Map and Home, uncropped, see
  Homepage screenshots below), a second composer, SEO (`schema.org` JSON-LD with the nonce, Open Graph + Twitter card, `og.png` from
  `scripts/make_og_image.py`) and anonymous counts of its own taps (`home.HomeMetric` per day: chip, submit, qr_view,
  open_app, claim, gallery_filter; `POST /home/m/` by sendBeacon, no identifier). The visitor's journey
  ([platform-and-billing.md](platform-and-billing.md) → Visitor journeys) gets the same taps and the sections scrolled
  into view from `home/static/home/journey.js` (home, see it work, pitch and prototype pages; `POST /home/j/`,
  `home.views.journey_beacon`, `home_metric_ip`, always 204; nothing when the browser sends DNT / GPC; the top section
  reports within a moment of loading, and a journey whose pages never report counts toward its bot score); the composer
  marks `request.journey_marks` in `home.views.start`. Works without JS. Light and dark mode follow
  the system (the shared tokens).
- **Homepage screenshots** (`home/static/home/img/demo-locations.webp`, `demo-map.webp`, `demo-home.webp`, 768×1670): whole raw 6.3" captures (1206×2622, status bar kept) from Attnd-iOS, resized with Pillow (LANCZOS, WebP quality 82, method 6): raw/iphone-63/7-locations.png and 2-map.png from the `store-screenshots` artifact, and the Home tab from the `story-ios` artifact (ios/attendee/home.png, story clock 9:30: countdown, Up Next, map pins, FAQ). Never crop them: the phone frame (`.phone` in `home/static/home/site.css`) takes the captures' aspect ratio (`aspect-ratio: 1206 / 2622`, `object-fit: contain`, screen corners 13.7 % of its width, a drawn Dynamic Island) and grows around it; a capture of another device needs that ratio changed too. `home/tests.py` `DeviceRenderTests` checks the sizes and ratio. Refresh them after a new screenshot run.
- **The composer** (`POST /start/`, `home.onboarding.save_pending`, `pending_import_ip` 10/h): the text and file wait in
  a `home.PendingImport` (its id in the session; purged after a day by `run_scheduled_tasks`); signed out → sign-up
  (`?building=1`) or sign-in; once the account’s email is confirmed (only when confirmation is required does a new account enter the emailed code first,
  `console/email_confirm.py`; `consume` waits until then) the console's dashboard `consume`s it: an `IngestJob` (`trigger='home'`, a demo event
  they own) → the job page (steps) → the event in the full-screen chat with its QR. New accounts (< 7 days) start at most
  `NEW_ACCOUNT_DAILY_IMPORTS` (3) AI imports a day.
- **Signed in with no events**: the dashboard shows the same hero, composer and gallery (`console/onboarding.html`, "Try
  one on your phone first") instead of the chat; staff get **Preview onboarding** on the Platform page (`?onboarding=1`,
  nothing of theirs changes). **Chat as the default view**: `ConsolePreference.chat_default` is on for new accounts and
  saved preferences that never touched it (`CHAT_DEFAULT_ON`, off in tests; migration `0014`).
- **Showcase events** (`events/showcase.py`, `manage.py load_showcase_events [--if-enabled] [--images]`): eight demo
  events (festival, farmers market, tech conference, 5K, art walk, food truck rally, holiday market, county fair) with
  places, schedule, details, a theme and two updates, `Event.showcase` (no free limit, never nearby, no usage counts),
  kept happening now by `run_scheduled_tasks` in their own local hours (open 9:00–22:00 local, sets 10:00–21:00, at
  least 12 h left after a load; `_times`); the release phase loads them where `SHOWCASE_EVENTS` is on (default:
  dev.attnd.app and DEBUG only). `--images` asks Studio's image model for covers (stored as the flyer). DEMO is
  unchanged and is one more card.
- **Happening near <place>** (`home.onboarding.gallery`, `gallery_events`): published prospect test events
  (`testing_only`, linked to a prospect, not yet claimed, with known dates: never `dates_unknown`, not over, with a map
  pin): those starting within 120 days (`WINDOW_DAYS`), the 8 nearest (`NEAR_OTHERS`), plus **every featured one**
  (`Event.home_featured`, staff only: `feature_on_home` in `docs/web/prospects.md`) whatever its start date, which
  doesn't count against the 8. At most 40 cards (`GALLERY_MAX`; up to 120 candidates, featured first), sorted by
  distance then name (alphabetical without a location). `gallery_status(event)` says whether one can show and why not
  (the tool's result, `list_prospects`, the prospect card). Which events qualify and the card's city are Prospects'
  rules (`prospects/gallery.py`: `gallery_events`, `gallery_status`, `card_city`, `city_label`, `WINDOW_DAYS`,
  `NEAR_OTHERS`, `NEAR_MILES`); `home/onboarding.py` draws the cards from them. The page's own gallery is cached per
  process for 2 min (`cached_gallery`, `home:gallery`); `feature_on_home` and `set_home_card_cities` drop it
  (`prospects.gallery.forget_gallery`) so a
  change shows at once. **The card's city** (`card_city`, also "Happening near <city>" via `near_place`): the staff
  override `Event.home_city` (`set_home_card_cities`, `docs/web/prospects.md`) → source `override`; else the linked
  prospect's city (discovery's own data; Attnd stores no geocoder locality: Google's terms keep only coordinates and
  place ids) → `locality`; else `city_label(address)` → `address`; nothing rather than a wrong city. `city_label`:
  split on commas (parentheses dropped), drop a trailing country (USA, US, United States, U.S.A.), then a trailing
  state and / or ZIP part ("TX", "Texas", "TX 76107", "Texas 76010", "76107") and a ZIP / "TX 76107" left at the end
  of the last part; the city is the last part left without "Downtown" / "Historic" in front, unless it looks like a
  street (a digit, a street word at the end: St, Dr, Ave, Drive, …) or a venue / area (Center, Park, Square,
  District, …): then ''. Tests: `home/tests_onboarding.py` `CityLabelTests` (every production test event's address).
  With `GOOGLE_MAPS_BROWSER_KEY` set, `home.js` asks Google's **Geolocation API from the
  browser** (`POST https://www.googleapis.com/geolocation/v1/geolocate?key=…`, `{"considerIp": true}`; the browser, so
  Google sees the visitor's IP and not Heroku's) at most once a day per browser (`localStorage attnd.home.geo`, rounded), no permission
  prompt, rounded to 0.1° before `GET /home/near/?lat&lng` (`home_near_ip` 30 / 10 min; never stored or logged) picks the
  cards within 150 miles and names the nearest card's city ("Happening near Fort Worth"). No key, a failed call or
  nothing near → every card with the prospects region as the label (`clean_region`: first line, empty parts dropped).
  CSP `connect-src` has `https://*.googleapis.com` only with the key. No "Use my location" / `navigator.geolocation`.
  Owner task: enable the Geolocation API on the browser key (SETUP.md). Each card says **Is this your event? Claim it**
  (`/claim/<code>/`, sign-in and a confirmed email required): email, role, note → `prospects.ClaimRequest` with a domain hint (the email's
  domain is the event's website or a contact's); staff decide in **Prospects → Claims** (`approve_event_claim` always
 asks, `decline_event_claim`): approving hands the event over (owner = them, no longer testing-only, still unpaid),
  the prospect → Claimed, History records it. Never automatic.
- **Layout**: a tight hero (small phone preview that never makes it taller) so the gallery
  ("See it live" / the console's "Try one on your phone first") starts within a 1440×900 screen; its header carries the
  **instant App Clip** in three steps (Scan → App Clip opens → You're in) and the accurate Android line (the code opens
  Google Play; once installed Attnd opens on the event through the install referrer; no Instant App promise).
- **Cards** (`_card.html`, `onboarding.card`): every card has a cover: the event's flyer (not a PDF) or a place photo,
  else `Event.cover` from **`events/covers.py`**: a licensed Wikimedia Commons photo near the event's pin (1 km) or named
  like its venue / event in its city, landscape, ≥ 600 px, confirmed by Claude Haiku's vision, credit ("author · licence
  · Wikimedia Commons") shown small on the cover; else an AI picture (Studio's image model, "AI-generated image";
  showcase events always AI, they're made up). **Never** an image from the organizer's own website. Runs 2 min after a
  prospect test event's import finishes (`scrape.jobs` → `covers.schedule`; in a one-off or scheduler dyno the
  thread isn't a daemon, so the process waits for it: `covers.short_lived`), catches up (also an AI picture the
  image model refused, after 6 hours: `cover_source` "retry") in `run_scheduled_tasks`
  (`covers.refresh_due`), backfill `manage.py find_event_covers [--event CODE] [--no-ai] [--force]`;
  `EVENT_COVERS_DAILY_CAP_USD` (2) caps every look per UTC day (`Event.cover_cost_usd`). Not in the API, no
  `content_version` bump. **Event website ↗** (`target=_blank rel="noopener nofollow"`): the published Studio site, else
  `source_urls[0]`, https only; none for showcase events.
## See it work (`/see-it-work/`, Dec 2, 2026)

Linked as **See it work** from the home page's nav while `SEE_IT_WORK` is on (below; the home page itself is unchanged; the owner decides later how to
merge them). `home/views_story.py`, `home/templates/home/see_it_work.html` (+ `_story_screen.html` phone mocks,
`_story_console.html` console mocks), `home/static/home/story.css` (the `story` extra), `story.js`, `home/story_page.py`,
`home/sandbox.py`. Public, SEO (title, description, canonical, Open Graph with `og.png`), in the sitemap, the legal line.

- **Two tracks** behind a switch, **Going to an event** | **Running an event** (`#going` / `#running`; phones start on
  Going, wider screens on Running, by `attndScreen`). Going opens with **A day at the festival in 20 seconds**: one
  phone through five frames (10:00 Home, 11:30 lock screen, 13:00 walking, 15:00 "Gates moved", 21:00 "That's a
  wrap") with a clock in its corner, played while on screen (4 s a frame; Pause; the frame labels pick one). Both
  tracks are **scroll steps**: a sticky stage (Going: a phone; Running: the console beside a phone, with a moving
  dot from Save to the phone on the step marked `connect`), a progress rail, the step in the middle of the screen
  drives a cross-fade, and a soft **highlight ring** (plus a tap ripple on `tap` steps) sits at the step's `focus`.
  iPhone frames for iPhones, Android frames for Android (`navigator.userAgent`, allow-listed in `user-agent-checks`),
  everyone else an iPhone with **Also on Android**. Without JavaScript, or with reduced motion, the same steps are a
  plain numbered list, each with its own screen (nothing moves by itself); screenshots load lazily, in the image sizes the manifest gives.
- **The story** comes from the capture pipeline's manifest (docs/web/see-it-work-story.md: `story.json`, schema 1,
  the current `home.StorySet` through `home.story_manifest.current()`); `home/story_page.py` `load()` maps it to the
  page: `attendee` → Going, `organizer` → Running, each step's caption (or an added `title` / `text`), `time` (the
  time-lapse = the attendee steps with a time, 20 s shared between them), the ios / android images in the phone frames
  (`image` + `image_2x` as srcset; `image_dark` / `image_dark_2x`, when the set has them, as a `<picture>` source under
  prefers-color-scheme: dark), the `web` image in the console (the same), the `highlight` box as the ring (its centre,
  half its larger side), `videos.attendee` instead of the time-lapse's frames. Until a set is published the page reads
  the placeholder `home/static/home/story/story.json` in the same schema (`"placeholder": true`): HTML mock screens
  (the added `screen` key) with hand-set `focus` rings and the home page's map screenshot. Lenient: a bad step is
  skipped, a missing image draws its mock, image URLs are our https storage URLs or our static files only.
- **Watch us build yours** (`#build`): the home composer (`_composer.html` with `next=story`) posting to `home:start`
  with the same rules (sign up or sign in first, `pending_import_ip`, the new-account cap, the AI limits in
  `consume`); `onboarding.after_consume_url` then sends the visitor back to `/see-it-work/?build=<job>#build` instead
  of the job page, where the import's steps and what it found ("Found 18 places · 51 sets · 17 on your map") are polled
  every 2 s from `home:story_build` (the signed-in owner of that job only; 404 otherwise), ending with their event's
  QR, Open in Attnd and a link to the console.
- **The remote-control demo** (`#remote`, `home/sandbox.py`): **Give me the remote control** makes the visitor's own
  copy of DEMO (`home.Sandbox`: places, schedule and sent updates with `bulk_create`, so no photo / music lookups;
  published; `testing_only`, unlisted, unpaid, website watching off; owned by the `attnd-sandbox` account with no
  password) and remembers it in a signed, HttpOnly cookie for an hour (no account, no session row). Its QR (and, on a
  phone, Open in Attnd) is the **preview** join link (API-026), so the visitor's phone joins as a preview phone and
  gets each change through the `changes/` long-poll within a second or two. Four fixed buttons, toggles except the
  update: **Add a food truck**, **Move the Main Stage set to 4 pm** (its next set, 16:00 in the event's zone; Put the
  set back restores it), **Send an urgent update** ("Gates moved", to the copy's own devices only; two per sandbox) and
  **Switch to the night theme**; each change is one version bump and a Publish. The page polls
  `home:sandbox_state` (has a phone joined, does it have the latest version: "Your phone has the latest change ✓").
  Limits: one sandbox per visitor, **deleted after an hour** (`purge`: the scheduler and before each new one; the
  phones leave the event first, their device rows stay; an event with kept billing is never deleted:
  platform_admin.models.protect_billing), **at most 50 live** (`SANDBOX_MAX_LIVE`), `sandbox_ip`
  4 / hour, `sandbox_action_ip` 60 / 10 min, 40 presses per sandbox, no text from the visitor anywhere, no AI (plan
  suggestions skip sandboxes), never in nearby search, the gallery, the sitemap or IndexNow, `noindex` on its
  endpoints. Refused (cap, rate limit, no DEMO, an error) → DEMO's own join QR. Logged: `server.sandbox.created`,
  `server.sandbox.expired`, `server.sandbox.refused`. Works without JavaScript (plain forms).
- **Embed widget** `/embed/<code>/` (`home/embed.html`): a card for organizers' own websites: the event's name and
  dates, three steps (Scan, You're in, Map / schedule / updates), its join QR, Open in Attnd (new tab) and the legal
  line. Only published, listed (`public`), non-test, non-showcase events with dates; 404 otherwise. The only page
  that may be framed (`frame-ancestors *`, docs/web/security.md). The snippet, shown in the console's **Sharing kit**
  under "Add this to your website" (`story.embed_snippet`; otherwise why not yet):
  `<iframe src="https://attnd.app/embed/<CODE>/" title="<name> in the Attnd app" width="360" height="620" style="border:0;max-width:100%" loading="lazy"></iframe>`.
- **Counts** (`HomeMetric`, no identifiers): `story_view` (server), `story_track` (going / running), `story_step`
  (`<track>-<step>`, once per visit), `story_qr` (sandbox / demo / build), `story_open` (sandbox / demo / build /
  embed), `sandbox_created`, `sandbox_action` (the button), `embed_view` (the event code), `submit` with detail
  `story`. Tests: `home/tests_see_it_work.py`.

### See it work behind `SEE_IT_WORK`

The owner keeps the page off production until it is ready: `SEE_IT_WORK` (env, default **off**; `1` on attnd-dev
only). `home.story_page.enabled()` reads it at request time. Off: `/see-it-work/`, `/see-it-work/try/`, the
story-build polling (`home:story_build`) and the sandbox endpoints (`sandbox_start`, `sandbox_action`,
`sandbox_state`, `sandbox_qr`) answer 404 (`views_story.see_it_work_only`; `try_prototype` checks it itself); the home
page's two nav links don't render (`see_it_work` in its context); the sitemap leaves it out; `run_scheduled_tasks`
skips the `sandboxes` step; the composer's `next=story` falls back to the usual flow (`views.start`,
`onboarding.after_consume_url`). **Stay on either way**: the embed widget `/embed/<code>/` and its Sharing kit snippet
("Made with Attnd" links the home page instead of See it work), the pitch pages `/for/<token>/` with the prototype
inside them and its images (`home:try_image`, which every pitch page uses; only the prototype's own page is hidden),
and the ended-link page (its See it work button goes; Attnd home stays). On, everything is as above.
Tests: `home/tests_see_it_work.py` `SeeItWorkOffTests`, `home/tests_pitch.py` `SeeItWorkOffTests`.

## The clickable prototype and pitch pages

`home/prototype.py`, `home/views_pitch.py`, `home/templates/home/_prototype.html` (+ `try.html`, `pitch.html`,
`pitch_gone.html`), `home/static/home/prototype.css` (the `prototype` extra), `prototype.js`, `pitch.js`. Public
(`attnd/tests_public.py`); tests: `home/tests_pitch.py`.

- **The prototype** (`/see-it-work/try/`, linked from See it work's Going track, and on every pitch page): the app in a
  phone frame made of the real screenshots of the latest screens capture the deploy ships
  ([platform-graph.md](../system/platform-graph.md) → Screens: the graph file's `screens` export and
  `platform-screens/<app>/*.webp`, read as files with the same settings, `PLATFORM_GRAPH_FILE` /
  `PLATFORM_SCREENS_DIR`; only the export is cached, until the file changes). `prototype.data()` per app (iPhone,
  Android; never the console capture): the captured pages in `screens.json` order, each with its **taps**: element
  boxes (% of the image) whose `navigates` target is a page; an element with none whose name after the dot is a
  captured page goes there (`home.map` → `map`); a `tabs` box is split between the tab pages; boxes that go nowhere
  aren't drawn. It opens on Home (Launch → Home is in the list). A target with no screenshot (`item`) shows a plain screen with its
  title and Back. The tab pages are
  also a tab row under the phone; **Back** (a history), a **screen list**, the **iPhone / Android** switch (the
  visitor's own phone first, `navigator.userAgent`, allow-listed). Taps are real buttons with labels ("Open Map"),
  focus moves to the screen's title; hints **pulse** on the taps, and under reduced motion only a still outline
  shows. Without JavaScript: a plain gallery of the screens. No capture shipped: "The app's screens aren't on this
  server yet" and a link to See it work. Images: `home:try_image` (`/see-it-work/try/<ios|android>/<screen>.webp`,
  public, a day's cache; 404 for anything else). Light screenshots only (the capture has no dark ones). Counts:
  `HomeMetric` `try_view`, `try_tap` (the target screen).
- **Pitch pages** (`/for/<token>/`, `home.views_pitch.pitch_page`; the link and its counts are Prospects',
  `prospects/pitch_page.py`, [prospects.md](prospects.md) → Pitch pages): one page per prospect with a test event:
  "We already built <name>'s app", its dates and city (`card_city`) and cover (`onboarding._cover`), **Open <name>
  on your phone**: the home page's live phone preview (`_phone.html`) drawn from their event (its places, first
  items and theme) beside the test event's own join QR (inline SVG of `join_url`; a phone gets Open in Attnd), so a
  scan counts as "the organizer looked"; the See it work attendee steps with their event's name in the captions
  (`STEP_TEXT`); the prototype; **What it costs** (Free up to `FREE_DEVICE_LIMIT` phones, Standard and Studio from
  the Platform pricing settings through `events.hooks.platform_settings`); **It's yours if you want it**: Claim it
  (the existing `/claim/<code>/` flow, while the event is claimable) and Write to us (`CONTACT_EMAIL`, a mailto: Attnd
  sends nothing); the legal line. `noindex` (header and meta), `Referrer-Policy: no-referrer`, `no-store`; never in
  the sitemap, nearby, the gallery or IndexNow (making a link changes nothing on the event). An unknown, revoked or
  expired link answers a friendly 404 (`pitch_gone.html`, "This link has ended"). Counts (`pitch.js` → POST
  `/for/<token>/m/` `{what: tap|qr|cta}`, always 204, `home_metric_ip`): views on the server (not bots, not signed-in
  staff), the QR shown (once a visit; Open in Attnd on a phone), a CTA clicked, each prototype tap. No identifier,
  IP or text is kept.

## The AttndBot page (`/bot/`, Dec 4, 2026)
- `home.views.bot` (public, `home/templates/home/bot.html`): who reads event websites for Attnd (the AI import and
  website watching, `attnd/fetch.py`), its user agent (`AttndBot/1.0` with this page's URL), that it keeps
  `robots.txt` rules for `AttndBot` and `*`, reads public pages only and never gets round a bot check, how to keep
  it out, and the legal name and contact address. Not in the sitemap.

## Older
- The old home page's anonymous trial import (`POST /scrape/`, `scrape:job_status`, sign-up `?claim=` for `trialuser`
  events, `TRIAL_IMPORT_OPEN`) is gone; `expire_trial_events` still clears leftover trial events.
  Tests: `home/tests_onboarding.py` (incl. `GalleryFeedbackTests`, `EventCoverTests`), `events/tests_free_limit.py`.
