---
kind: reference
summary: What an event, place and item hold beyond the basic fields: context, music links, plan suggestions, place images, themes, screen layouts, tags.
read-when: changing event / location / schedule item fields, context, themes, layouts or place images
owns:
  - "events/**"
shared:
  - system/overview.md
---
# Event content and its rules

## What the core asks of the apps above it (`events/hooks.py`)

`events` never imports Studio, the Platform admin, Prospects or the console (the layering graph,
[`architecture-checks.md`](../system/architecture-checks.md#the-layering-graph)). Where it needs them it declares an
extension point (`attnd/hooks.py`) and they plug in from their `AppConfig.ready`:

| Hook | Kind | Provided / received by | Used by |
|---|---|---|---|
| `website_url(event)` | provider | `studio/apps.py` → `studio.publishing.website_url` | the bundle's `event.website_url` (API-016), the theme's sources |
| `published_site_files(event)` | provider | `studio/apps.py` → `studio.publishing.published_files` | the theme's colours (`events/theme_ai.py`) |
| `event_override(event)`, `platform_settings()` | providers | `platform_admin/apps.py` → `EventOverride.of`, `PlatformSettings.load` | the free limit (`events/free_limit.py`) |
| `event_opened` (event, request / device) | signal | `prospects/apps.py` → `prospects.looked.note_open` | `join/views._count_open`, `events.apis.register_device` |
| `wholesale_change` (event) | signal | `console/undo.py` → `undo.own_step` | `events.content.restore` (a revision, a discarded draft) |
| `record_history(user, operations, via)` | provider | `console/apps.py` → `console.history.record` | Studio's rights confirmation (`studio.safety.confirm_rights`) |
| `email_confirmed(user)` | provider | `console/apps.py` → `console.email_confirm.is_confirmed` | `prospects.handover`, `prospects.claims.request_claim`, `home.onboarding.consume` |

The core provides the kit's hooks the same way (`events/apps.py`): `attnd.permissions.event_of` (the event behind an
object permission, `events.models.event_of`) and the staff diagnostics pages' reads (`diagnostics/hooks.py`). After a
save or a publish, `Event.index_changed(before)` queues the join page for IndexNow (`attnd/indexnow.py`).

A provider called before its app registered raises `ImproperlyConfigured` (never a silent default).

## Data Models (`events/models.py`)

| Model | Key fields |
|-------|------------|
| `Event` | name, event_code (unique), status, timezone, start/end_time, lat/lng (nullable), paid, public, flyer, address, display_config, layout_config (API-024), accent_color, theme + theme_web / theme_apps (API-023), content_version, source_urls, refresh_schedule (off/watch), update_mode, sources_checked_at, context (API-018), locked_fields; `user` = owner, null = unassigned (owner deleted; admins reassign from Team) |
| `Location` | name, snippet, description, category, tags, context (API-018), sort_order, hidden, image/image_url, lat/lng (nullable), address, locked_fields — FK to Event |
| `ScheduledItem` | name, description, start/end_time, tags, context (API-018), hidden, locked_fields — FK to Event, optional FK to Location |
| `Notification` | title, body, send_time, priority (normal/urgent, API-011), sent, sent_at, delivered/failed counts — FK to Event |
| `Device` | id (UUID string PK), platform (ios/android), app_clip (iOS App Clip, API-019), subscribed, push_token, live_activity_token (iOS, API-011; cleared on leave/switch), app_version, build (iOS from the User-Agent), sections (X-Attnd-Sections), last_seen, event FK (versions: [`platform-and-billing.md`](platform-and-billing.md) → App usage) |
| `EventMember` / `EventInvite` | team: admin or contributor; pending invites by email, claimed only by an account that confirmed that email when confirmation is required (`console/email_confirm.py`; an `owner` invite is a prospect handover: the event becomes theirs, `prospects/handover.py`) |
| `scrape.SourcePage` | a watched page: etag/last-modified, content hash, pending hash |
| `EventRevision` | full content snapshot for rollback |
| `scrape.IngestJob` / `ChangeSet` / `Change` | AI runs and the reviewable edits they propose |

- `status`: `draft` (invisible to every API) → `published` → `archived` (still viewable, apps show "ended").
- `hidden_at`: hidden by its organizer, event admins or staff (console `event_status` hide / unhide; Ask Attnd and MCP
  `hide_event`, always asks since a live event ends, and `unhide_event`; logged `server.event.hidden`). Hiding a
  published event also archives it, so attendees see it as ended; a draft stays a draft; showing it again leaves the
  status alone. Not in the API. A hidden event is off Your events, the canvas Events tab, the chat's `list_events` and
  context, the chat briefing (`attention`), the staff Studio pickers and website watching; Your events shows **Show
  hidden events (N)** (`?hidden=1`, a last Hidden section) and `search_events` still finds it. Its own pages,
  Billing, invoice PDFs, receipts and the staff billing queue keep working. The way to tidy away an event whose
  invoices are kept: it can't be deleted (docs/web/platform-and-billing.md → Billing); `events.hooks.delete_refusal`
  says why (provided by `platform_admin`), and the Details page's Delete panel then shows a Hide button.
- `paid=False` means demo/trial — mobile clients must show a "Demo Event" banner.
- `public` = listed in nearby search. Prospect test events and showcase events are published but unlisted, reachable by code/QR.
- Coordinates are nullable; `null` means unknown (never `0,0`). The console forms show them at 6 decimals and
  count them as changed only beyond 1e-6° (`console.forms.event_forms.CoordinateField`), so a re-submitted form
  keeps the stored pin and a new address alone is looked up on the map.
- `dates_unknown`: an AI import found no date; `start_time` is a placeholder, so the event is never in nearby search
  or the home page gallery until its dates are set (`docs/web/content-pipeline.md`). Not in the API. A prospect's
  test event on the prospect's guessed dates has no field either: its import's `result.dates_estimated` and the
  description's "2027 dates aren't announced yet" say so (content-pipeline → Since round 5).
- Times are stored in UTC; `Event.timezone` is the IANA zone used for entry and display.
- **Context** (API-018): `context` JSON on events, locations and items holds what the on-device assistants answer from
  offline (about, FAQ, amenities, policies, getting there, weather plan; menus, hours, age limits; performers with bios
  and genres; links). One normaliser, `events/context.py` (limits, word-boundary cuts, https links, empties dropped,
  the ~150 KB bundle budget), used on save, in the bundle (`bundle/` only, `null` when empty), by the AI diff (one
  `context` field per entity, merged key by key, lockable) and the console's "Details for the assistant" section
  (`console/forms/assistant_context.py`: text fields + validated line formats). Contract: `API_V2.md` → Context.
  **People involved** (API-036): `context.involved` (≤ 20 `{name, role: organizer|sponsor|partner|presenter|vendor|other,
  note, links}`) and `performers[].links` (≤ 5); the console writes them as `role | name | note | urls` lines and
  trailing https cells after a performer's bio. Links store `{title, url}`; `context.with_kinds` adds a derived `kind`
  (`API_V2.md` → Links for everyone involved; unknown hosts → website) in the bundle only. **Link taps**: the apps report a tap as usage metric `link_tap` with detail
  `<target>.<sha256(url)[:8]>`, e.g. `l42.1a2b3c4d` (`e` event / involved, `l<id>` place, `s<id>` item; `usage.link_detail`);
  `usage.event_links` is the allow-list (unknown details are dropped), each accepted bucket logs `usage.link_tap`
  (event, target, kind, host, count; never a device id: usage stays anonymous, API-005). The owner's Usage page has a
  **Link taps** panel (chart, by place / performer / sponsor, by link; `usage_summary.link_taps`), a "Link taps"
  number on the event metrics card and CSV rows. Tests: `events/tests_links.py`.
- **Open-in-chat context** (API-037, `events/assistant_context.py`): an answer report may say what the attendee had
  open when the chat started (`{type: schedule_item|location|update|tab, id, tab}`); `clean(event, raw)` keeps it only
  for this event's visible, sent rows and replaces the name with the server's own; stored on `AnswerReport.context`.
  The assistant itself runs on the phone: [Ask Attnd open context](../shared/assistant-open.md).
- **Apple Music links** (API-030, `events/music.py`): performers in schedule items' context get
  `apple_music_url` in the bundle when the Apple Music catalog search (storefront `us`, ES256 developer token from the
  MusicKit key) gives a confident match (equal normalised names, overlapping genres when known; ties only when the
  genres decide) or the organizer set one (the performers line ends `| https://music.apple.com/…` or `| no link`;
  locked). `ScheduledItem.music` keyed by normalised name; looked up once per name in a background thread after a
  save, or by **Find music links** (`console:event_music_links`, Ask Attnd `find_music_links`, a readiness check);
  cached (30 / 7 days), counted per UTC day on Diagnostics → Endpoints, a 429 pauses an hour; off without
  `APPLE_MUSIC_KEY_ID` / `APPLE_MUSIC_PRIVATE_KEY`. No Spotify (ROADMAP). Tests: `events/tests_music.py`.
- **Plan suggestions** (API-021, `events/plan_suggestions.py`): `Event.plan_suggestions` holds the "Plan your day"
  examples written for the event (≤ 4 `{text, kind: plan|question}`, the content version they were made for, source
  `ai` / `fallback`, cost). Claude Haiku 5.5 (`PLAN_SUGGESTIONS_MODEL`, default `claude-haiku-5-5`; official SDK,
  JSON-schema structured output, cached system prompt, effort `low`) writes them in the background ~90 s after a
  content push (`schedule()`, at most once per event per 10 min; `run_scheduled_tasks` → `refresh_due()`), never in the
  bundle request; `clean()` drops weekdays the event doesn't have, kid texts without family-tagged items, long or
  duplicate texts. Each record keeps `facts`, a digest of what they are built from (`facts_key(facts())`: days, parts
  of the day, categories, tags, item names): an edit that leaves them the same (a description, an address) keeps the
  stored AI ones for the new version with no AI call, no bump and no push (event 238 on production, Dec 15, 2026: a
  reworded answer bumped the version and sent a draft push with nothing real changed). New AI ones bump `content_version` once and, when attendees have the draft's content (a published
  copy and no unpublished edits, `_attendees_current`), are published with it at once (Attnd's own update: before
  Dec 2, 2026 every such bump stranded published events one version ahead of their published copy, so attendees never
  got the suggestions); with unpublished edits they wait for the organizer's Publish. The bundle's `plan_suggestions` = the stored ones while
  they all still fit, else `fallback()` from the event's real days, parts of the day, categories and tags.
- **About summaries** (API-035, `events/about_summary.py`): `Event.about_summary` caches a ≤ 280-character AI summary
  of the About text (`merged()`: description + the context's about, as the apps merge them) with the text's hash, the
  time, source and cost. Claude's fast model writes it in the background ~90 s after a content push (`schedule()`, at
  most once per event per 10 min, setting `ABOUT_SUMMARY_AUTO`; `run_scheduled_tasks` → `refresh_due()`), ledger
  feature `about_summary`; `clean()` refuses links, over-long text and numbers that aren't in the source. A new AI
  summary bumps `content_version` once and is published with the attendees' copy like plan suggestions. The bundle's
  `event.about_summary` = the stored text while its hash still matches, else `fallback()` (whole first sentences ≤ 280
  characters), `null` without About text; the description itself is never changed. Tests: `events/tests_about_summary.py`.
- **Place images** (API-022, `events/place_images.py`): a new location without an image gets a photo found in the
  background (one worker thread, after commit, `events/signals.py`): the event's own pages (images whose alt / caption /
  file name name the place), the place's website (og:image; the site from `Location.website` or Google Places'
  `websiteUri`, never Places photos), Wikimedia Commons (near the pin or by name, author + licence). ≥ 600 px, no logos /
  maps / icons, no duplicate of another place's picture, Claude Haiku's vision must confirm it (≥ 0.75); the kit's
  SSRF-guarded `fetch` (`attnd/fetch.py`); Pillow re-encode (`attnd.images.reencode`: JPEG ≤ 2000 px, no EXIF / GPS) into `Location.image` with `image_auto`,
  `image_source_url`, `image_credit` (in the bundle), `image_license`. Never touches organizer or locked images; the
  location form shows "Found automatically · credit" with **Replace photo** / **Remove photo** (`image_never_refetch`)
  / **Find a photo** (agent actions `find_location_image`, `remove_location_image`; undoable). Every look is a
  `PlaceImageAttempt` (cost); `PLACE_IMAGES_DAILY_CAP_USD` (default 1) caps all of them per UTC day. Showcase events'
  made-up places are never looked for (each reload recreates them; on dev that was $17 of $22 in Anthropic spend in
  30 days).
  `manage.py find_place_images [--event CODE]` backfills and drops old Google Places photo links. **Live Google
  photos** (API-031, owner: OK): when nothing free is found, `Location.google_photo` is set (only the flag and the
  place id are kept) and `resolved_image_url` becomes `/img/places/<id>/` (`events/views_photos.py`: Place Details
  `photos` + the media URL on every request, never cached server-side; a `302` with `max-age=3600` for the
  browser / app cache; `?format=json` = the authors for the credit; `GOOGLE_PLACE_PHOTOS`, `GOOGLE_PHOTOS_DAILY_MAX`,
  `place_photo_ip`). Tests: `events/tests_place_photos.py`.
- **Colour themes** (API-023, `events/theme.py`, `events/theme_ai.py`): `Event.theme` = `{light, dark}` × `primary`
  (fills, links) / `secondary` (soft tints) / `tertiary` (highlights) as `#RRGGBB`, plus `source` (ai / site / manual /
  default), `reason`, `page_colors`; `{}` = Attnd's purple. `normalize` validates it (a missing mode derived from the
  other); `tokens` maps a mode to the console / site tokens with contrast guaranteed (WCAG 2.2 maths: the fill nudged in
  lightness until white or near-black text on it is ≥ 4.5:1, link text ≥ 4.5:1 on the page and the soft tint,
  highlights ≥ 3:1; never refused); `checks` gives the form's notes. The AI import's crawl counts its pages' colours
  (`attnd/colors.py`, shared with Studio's importer) and the job's last step "Picked colours for the event" asks Claude
  Haiku (structured output, the logo / flyer as an image), falling back to the website's main colour, else Attnd's;
  a theme a person edited (`'theme'` in `locked_fields`) is kept. `theme_web` / `theme_apps` switch it on for the website
  and the bundle (`event.theme`, adjusted colours or `null`); `theme_web` is bookkeeping (no `content_version` bump).
  Backfill: `manage.py generate_themes [--event CODE] [--force]`; DEMO has a fixed one.
- **Screen layouts** (API-024, `events/layout.py`): `bundle.layout` for apps that send `X-Attnd-Sections: <catalogue
  version>` (none → `null`, and `display.tabs` drops `home`; the ETag and the cached bundle are per version, `-s1`).
  `CATALOGUE` (screens × section types: label, `since` version, needed facts, parts) mirrors iOS `SectionCatalogue`;
  `DEFAULTS` are the apps' built-in screens; `automatic()` leaves out sections nothing in the event could fill, leads
  food places with menus with the menu and tags with performers with the performers, and picks Home by preset;
  `clean_config` validates `Event.layout_config`; `resolve_layout` puts organizer screens over automatic ones and
  filters by version. A new section type = a new catalogue version (`since`), an app release, and `API_V2.md` →
  Layout. `place_link` leaves the automatic item detail when no item has a place. Tests: `events/tests_layout.py`.
- **Schedule-only events** (API-034, `events/display.py` `map_switch` / `has_map`): `display_config` `map: false`
  (App layout → "This event has no map (schedule only)", Ask Attnd `update_app_layout` `no_map`). `event_stats`
  then counts no coordinate (`mappable_count` 0, `spread_km` 0), `resolve_display` sends `display.map` (the switch
  and a pinned place) and falls back to `schedule`, `notifications` (never `map`) for an app that would get no tab,
  `content.bundle` sends every place's coordinates as `null`, `layout.data_facts` has no `pins` / place `coordinate`
  (no Home `map`, `nearby`, `walk_map`, `directions`, no onboarding `location` card: it needs `pins` now), and
  `live_activity.for_bundle` drops the `map` button. The event's own `latitude` / `longitude` stay (nearby search in
  `events/apis.py`, the Studio venue pin). Sample: `LSPS2026` (`seed_test_data`: a one-day conference in one hotel,
  seven rooms without pins (an all-day sponsor expo keeps something on), the map off, three updates; started 3 hours before the seed and re-seeded by the scheduler
  when it ends within 2 hours, `keep_schedule_only_current`, rows updated by name so ids stay). Tests:
  `events/tests_layout.py` `ScheduleOnlyTests`, `events/tests_demo_facts.py`. Console: the readiness check, the
  Overview's map card and the location form say "Schedule-only event: no map in the apps" instead of asking for pins
  (no "No pin" badges; "No locations yet" is only a note when there is a schedule, so Publish stays), and App layout
  (`DisplayForm.no_map`) hides the map-only settings (kept as hidden fields) and notes the Map tab as off
  (`console/tests_components.py` `ScheduleOnlyReadinessTests`); with an effective `display.map` false (`has_map`) Screens has no
  Map tab and the Live Activity card no Map button ("No Map button: this event has no map in the apps."); a stored
  Map screen order or Map button is kept for when the event gets a map (`console/tests_screens.py`
  `ScheduleOnlyScreensTests`).
- **Tags** (API-010) on locations and schedule items are always normalised by `events.models.normalize_tags` (lower case, ≤ 8 × 32 chars; `save()` and the bundle apply it). The AI keeps one small vocabulary per event (`scrape/tags.py` folds spelling variants); `manage.py backfill_tags` tags old events (only things with < 2 tags, never locked ones).
