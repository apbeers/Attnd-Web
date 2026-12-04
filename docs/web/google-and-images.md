---
kind: reference
summary: The one Google helper and its caching rules and quotas; the image pipeline and self-hosting.
read-when: calling a Google API or drawing / storing an image
owns:
  - "attnd/google.py"
  - "attnd/images.py"
  - "attnd/fetch.py"
  - "events/self_host.py"
  - "console/templatetags/attnd_images.py"
  - "console/places.py"
---
# Google APIs, caching and images

## Google APIs and caching (`attnd/google.py`)

- **One helper for every server-side Google call**: `google.text_search(query, near, radius, limit, website)` (Places
  API (New) Text Search, field mask `places.id,displayName,formattedAddress,location` + `websiteUri` when asked),
  `google.place_website(place_id)` (Place Details, `websiteUri` only), `google.geocode(address)` (Geocoding API; each answer carries a `precision` from its types and location type, `google.precision_of`: venue, corner, street or city, cached with it). Server
  key `GOOGLE_PLACES_API_KEY`, 8 s timeout, one log line per call, no retries. Users: `scrape.service._geocode` /
  `_places_text_search` (imports, refreshes, paste imports, new locations from website changes), `console.places.search`
  (the location form's Find), `console.views_events._geocode_event` (an event's new address without
  different coordinates: `edit_event` and the details form; `console.views_events.event_geocode`:
  `geocode_event_address`, the current address looked up again, the pin left as it is when not found), `events.place_images.venue_website`. Play Integrity, FCM and the browser's Maps JS /
  Geolocation are separate.
- **Caching per the Maps Platform terms** (Service Specific Terms + Places / Geocoding policies, checked Nov 21, 2026):
  place ids may be kept indefinitely (`Location.google_place_id`, with `google_place_key` = the name + address it was
  looked up for; a changed name or address looks it up again; '' = nothing found); latitude / longitude (and the place
  id) cached ≤ 30 days; other Places content (labels, formatted addresses, websites) a day; "nothing found" 30 days.
  Database cache keys = hash of the normalised query + the bias area rounded to 0.01°. Venue websites: one Text Search
  per place, then only Place Details by id; `place_images.find_for` skips places already looked at in the last 30 days
  unless a person presses Find a photo (`force`), so backfills and retries never repeat searches.
- **Quotas** (Google Cloud daily quotas, SETUP.md: Places Text Search is 400 a day for the whole project, dev and
  production together; `GOOGLE_PLACES_TEXT_DAILY`): a 429 / `RESOURCE_EXHAUSTED` / `OVER_QUERY_LIMIT` is logged once,
  then that API answers "nothing" without calling Google: until midnight Pacific when Google's answer names a per-day
  quota (`google.per_day`), else for `QUOTA_PAUSE` (2 min). A refused lookup is never remembered as "nothing found"
  and is counted in the thread (`google.refused()`), so an import says how many it lost
  ([content-pipeline.md](content-pipeline.md) → Since round 4). `text_search(keep=n)` answers "nothing" (a refusal)
  when fewer than `n` searches would be left today (`google.searches_left()`): place images keep the last 150 for
  imports (`place_images.IMPORT_SEARCHES`; round 4: ~170 place-image searches and ~230 import searches spent the day's
  400 by 10:53 Pacific, and every later import pinned nothing, unsaid). **Counters** per Pacific day and API (calls,
  cache hits, errors, quota refusals; `google.usage()`; kept 3 days: `cache.incr` re-saves with the cache's 5-minute
  default, so each count is touched) on the staff **Diagnostics → Endpoints** page. The `httpx` / `httpcore` loggers
  are at WARNING: their INFO line carries the request URL, and the Geocoding URL has the key in it.
- **Browser**: `console/static/console/maps.js` loads Google's Maps JS only when a map or address field is on screen
  (IntersectionObserver, 200 px margin) or focused; `PlaceAutocompleteElement` bills per session (its own session
  tokens; it has no minimum-characters option). The home page's Geolocation result is kept a day in `localStorage`.
  The Android app's walking routes are cached in the app (no change). Tests: `attnd/tests_google.py`.

## Images (`attnd/images.py`, `{% img %}` in `console/templatetags/attnd_images.py`)

- **One pipeline** for every image the platform draws or ships: `images.variant(url, w, h=None, crop=False)` →
  Cloudinary delivery transforms (`f_auto,q_auto` + `c_limit`, or `c_fill,g_auto` where a card crops) at exact pixels.
  Our media files on Cloudinary have **no file extension**, so everything under `image/upload` is transformed except
  `.pdf` / `.gif` / `.svg` and already-transformed URLs (before Nov 21 the extension check skipped them all: the API and
  the console served originals). Without Cloudinary (local dev, `IMAGE_LOCAL_VARIANTS`) Pillow makes resized copies of
  our media files once (`variants/` in the media storage); static files, SVG QR codes and other hosts pass through.
  `events.content.app_image_url` (API: locations 1200, logo 512, flyer 2000; console thumb / preview) uses it.
- **`{% load attnd_images %}{% img url width height alt=… crop=True sizes=… priority=True cls=… %}`**: `src` at 1x,
  a width-descriptor `srcset` for 1x / 2x / 3x, `sizes` (default `<width>px`), `width` / `height` always (no layout
  shift), `loading=lazy` unless `priority` (`fetchpriority=high`, the first cover on the home page), `decoding=async`.
  Used by the home page cards (384×216 crop), location rows (48×48), found place photos (96×64), the flyer preview.
  The `img-dimensions` architecture rule reports any `<img>` in our templates without width and height;
  `attnd/tests_images.py` checks the content images go through the tag; a budget test checks the home page covers' sizes and that no Google Places photo appears.
- **The SSRF-guarded fetcher** (`attnd/fetch.py`, `fetch(url, limit)` → bytes, type, final URL; `FetchError`, which
  Studio's importer calls `SiteImportError`): http(s), ports 80 / 443, public addresses only (checked again on every
  redirect), 15 s, a size cap. Every fetch of an outside URL goes through it: Studio's site import, the AI import's
  crawler, place images and self-hosting, the theme's colours, prospect discovery, the location form's Fill.
- **Self-hosting** (`images.self_host`: the SSRF-guarded fetcher, `images.reencode` to JPEG ≤ 2000 px, no EXIF /
  GPS; `events/self_host.py` applies it to the event's rows): a location's outside `image_url` becomes `Location.image` (`image_source_url` keeps where it came from) and an
  outside `Event.logo_url` becomes `Event.logo_image` (`logo_source_url` = the `logo_url` it was made from; the API's
  `logo_url` and `display.logo_url` ship our copy, `images.event_logo_url`). Google Places photo links
  (`googleusercontent` / Places media, `images.is_google_places_photo`) are never copied: dropped, and the place-image finder looks for another. After
  every save (`events/signals.py`, background thread, `IMAGE_SELF_HOST_ON_SAVE`) and by `manage.py self_host_images
  [--dry-run] [--event CODE]`. Studio assets stay on Cloudinary *raw* storage (no transforms; Studio pages only).
- **Paint cost** (home page): the sticky nav keeps its `backdrop-filter` blur; shadows use small blur radii; the phone
  mock-up and cards get `contain: layout paint` (no blanket `will-change`); sections below the fold
  `content-visibility: auto` + `contain-intrinsic-size`; `home.js` has no scroll handlers. `/join/<code>/qr.svg` and
  shared-plan QR codes: `max-age=86400, stale-while-revalidate=604800` (`join.views.QR_CACHE`).
