---
kind: reference
summary: The public home page, the composer, showcase events, the gallery, claims, covers.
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
  words): a greeting with the Attnd mark, the **composer** (`_composer.html`: typed placeholder examples, attach a
  flyer / PDF / spreadsheet checked by its first bytes, speak (Web Speech), **Build my event**), the chips (Import from a
  website · Start from a flyer · Just looking: the website and the flyer are the main way in; they fill the composer and switch the
  **live phone preview** beside the hero, `_phone.html`: HTML/CSS drawn from the showcase looks with their themes,
  crossfades only without reduced motion), **See it live** (`_gallery.html`, `_card.html`: kind pills over a grid (no
  map view), cards with cover or theme colours, dates, swatches and a join QR top right beside the name on every screen size; phones also get Open in Attnd), feature
  sections, a second composer, SEO (`schema.org` JSON-LD with the nonce, Open Graph + Twitter card, `og.png` from
  `scripts/make_og_image.py`) and anonymous counts of its own taps (`home.HomeMetric` per day: chip, submit, qr_view,
  open_app, claim, gallery_filter; `POST /home/m/` by sendBeacon, no identifier). Works without JS. Light and dark mode follow
  the system (the shared tokens).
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
  prospect test event's import finishes (`scrape.jobs` → `covers.schedule`), catches up in `run_scheduled_tasks`
  (`covers.refresh_due`), backfill `manage.py find_event_covers [--event CODE] [--no-ai] [--force]`;
  `EVENT_COVERS_DAILY_CAP_USD` (2) caps every look per UTC day (`Event.cover_cost_usd`). Not in the API, no
  `content_version` bump. **Event website ↗** (`target=_blank rel="noopener nofollow"`): the published Studio site, else
  `source_urls[0]`, https only; none for showcase events.
- The old home page's anonymous trial import (`POST /scrape/`, `scrape:job_status`, sign-up `?claim=` for `trialuser`
  events, `TRIAL_IMPORT_OPEN`) is gone; `expire_trial_events` still clears leftover trial events.
  Tests: `home/tests_onboarding.py` (incl. `GalleryFeedbackTests`, `EventCoverTests`), `events/tests_free_limit.py`.
