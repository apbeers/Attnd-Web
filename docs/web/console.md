---
kind: reference
summary: Components, history, undo, drafts and Publish, theme, screens editor, maps, forms, toasts, overview, parity, widths and breakpoints.
read-when: changing console pages, components, forms, undo/history, drafts, the theme or the console JavaScript
owns:
  - "console/**"
shared:
  - system/overview.md
---
# Organizer console

## Console UX

- **Components** (`console/components/`: `__init__.py` = registry, rendering, the generic form component; `catalog.py`
  and `catalog_<area>.py` = the data functions; templates `console/templates/components/`): the most-used pieces are drawn once and used by the
  pages **and** rendered, interactive, in the Ask Attnd chat. Each has a **data function** `(user, **ids or objects) →
  JSON` (permission checks like the views: `Http404` for someone else's event; pages pass objects their view already
  loaded), a **template** that reads only that JSON (`d`; `surface` = `page` / `chat`; `uid` prefixes ids in the chat;
  container queries in console.css, `.component` is `container: component / inline-size`; template partials let a page
  place parts apart: `{% component "event_stats" … part="numbers" %}`) and **actions** = registered Ask Attnd
  actions (`resolve_actions` adds url, fixed values and `confirm` from the registry; `actions` = its
  buttons, `renders` = the writes its forms post to: the registry's `offered_by`, all a card of it may run). `page` /
  `opens`: its pages ([mcp](mcp.md) → Links in cards). Each
  declares its own ids (`ids` / `optional_ids`, named `<entity>_id`; `id_names()` is their union for the chat's show
  tool). The set: the gallery (Platform → Components); e.g. `event_tile` (tap → `event_overview`), `event_overview` (a
  composite; an unread import says so, `_import_unread`, estimated dates too, `import_dates`), `event_new_form` (no
  ids: the AI import, or an empty draft). The **generic form
  component** (`form_json` + `_form.html` and its partials) turns a bound Django form into JSON (fields, labels, help, values, choices, errors, required, the
  widget's exact attributes, a layout of rows) and draws it with the same names and ids as Django, so the agent's
  prefill and `maps.js` see the same form (its map and autocomplete: Maps and addresses, below). `data-show-if="when:later"` (console.js) replaces
  per-page toggle scripts. Rules: a component's actions / renders are registered writes, its `detail` / `parts`
  registered components (`console/tests_components.py`, `agent/tests_capabilities.py`); bespoke screens
  (`console/parity.py` `BESPOKE_AREAS`) stay plain pages. With the header
  `X-Attnd-Component: <name>` a page POST whose form has errors answers with just that component's chat rendering
  (`console.middleware.ComponentFragmentMiddleware`). `form_json` output may carry `hidden` (extra hidden inputs) and
  `background` (the form submits as a background task, `data-background`, instead of a chat form).
- **Action buttons** (`console/action_buttons.py`, tags in `console_tags`): every console button that POSTs is
  `{% action_button "Label" [args…] capability="<write>" %}`, a whole one-button form: a plain POST that works without
  JavaScript (CSRF token; `csrf=False` only where the view is exempt, the email unsubscribe page). `capability=` names
  the registry write it runs and the registry gives the rest: the URL (its view's, with the positional arguments as
  the URL's in order; none = the current page's when it is that view; `url=` is checked against it), its fixed POST
  values as hidden fields and whether the page asks: a write with `ask="always"` / `"page"` gets the in-page confirm
  dialog (`data-confirm`; `confirm="…"` words it, `confirm_label=` its button, else "<Its name>?"), one that never asks
  can't have one (a `CapabilityError` when it renders). Every POST to a console URL names its capability
  (`console-buttons-declare-capability`, an error; exempt: GET forms, a sign-out, the sign-in and account pages). Without
  a capability: a named route, `url=`, or neither = the current page. `next=` (first), `hidden={…}` and
  `hidden_<name>=value` hidden fields; `variant=` primary / secondary (default) / outline / ghost / danger / success /
  ai, `small=True` (default), `icon=`, `button_class=`, `form_class=`, `name=` / `value=`, `aria_label=`, `title=`;
  `disabled=True reason="…"` = greyed, the reason as tooltip and a visually hidden description, never asks. Fields a
  person fills in go in `{% action_form [args…] capability=… class=… hidden_…=… data_<name>=… %}…{% endaction_form %}`
  (or `method="get"` without one), the same shell, with `{% submit_button "Label" … %}` (same options, default
  variant primary, full size), whose confirm follows the form's capability; a bulk form whose submits run different
  writes names one per `submit_button` (`capability=` sets its `formaction` and fixed value). A form built from a
  Django form uses the generic form component instead (`form_json` + `_form.html`: Save asks through
  `confirm_action`). POST action forms carry `data-action-form`: console.js marks the pressed button `aria-busy` and
  ignores a second press. Components' actions (`_actions.html`) draw the same button with `capability=` the action's
  name (`component_form=True` in the chat, where the panel posts it). Raw `<form>` in console page templates is
  reported by `console-raw-markup`. Tests: `console/tests_action_buttons.py`.
- **Tables and lists** (`console/data_tables.py`, tags in `console_tags`): a console page never writes `<table>` or
  loops out its own `<tr>` / `<li>`. Which to use: rows that also show in the Ask Attnd chat → a component with a row
  template (`location_row`, `prospect_row`, …); a page-only table (diagnostics, Platform, prospects, usage) →
  `{% data_table "Label" "Count:num" "Actions:hidden" … %}{% for … %}{% row %}<td>…</td>{% endrow %}{% endfor %}{% enddata_table %}`;
  a list whose items carry markup (links, badges, buttons) → `{% item_list class="list …" %}{% for … %}{% item class=… %}…{% enditem %}{% endfor %}{% enditem_list %}`;
  plain strings (recovery codes, brand rules, model fields) → `{% text_list items class=… %}` ((term, text) pairs
  draw `<strong>term</strong>: text`). `data_table` draws the shell once: a `scroll-x` wrapper (a wide table scrolls
  inside its panel on a phone, `scroll=False` for none), `table.data-table` (`compact=True`, `class=` for `small`,
  `log-table`, `diag-table`), an optional `caption=` (`caption_hidden=True`), the header row (`<th scope="col">`;
  column modifiers `num`, `nowrap`, `hidden` = a visually hidden label for an actions column, `select` = the
  select-all checkbox `data-select-all`; an empty string skips a column, `flag|yesno:"Person,"`; a list from the view
  adds its columns; no columns = a key / value table without a header) and the empty state, one muted row across
  every column when no `{% row %}` was drawn (`empty=`, `empty_class=`). `data_<name>=` sets attributes on the table,
  `body_<name>=` on the tbody (`body_data_diag_rows=True`: rows a script draws). `row` / `item` take `class=`, `id=`,
  `data_<name>=`, `aria_<name>=`; cells stay plain `<td>` / `<th scope="row">` in the template, with `class="num"`
  where the header has `num`. `item_list` takes `ordered=True`, `empty=` (`empty_class=` default `muted`, the
  boxed lists use `list__empty`). Raw `<table>` and row loops in console pages are errors (`console-raw-markup`,
  `console-lists-without-components`); components' own templates (`console/templates/components/`) may draw their
  tables directly. Tests: `console/tests_data_tables.py`.
- **History of everything, the Django way** (`console/history.py`): every create / update /
  delete the Undo capture sees (console POSTs, Ask Attnd's internal requests, the chat's cards, undos; Event,
  Location, ScheduledItem, Notification, EventMember, EventInvite; also whole-event deletions, which Undo can't
  reverse) becomes a `django.contrib.admin.models.LogEntry` (ADDITION / CHANGE / DELETION, `change_message` in
  Django's JSON format with the changed fields' verbose names; deletions have none, like the admin), attributed to the
  signed-in person. `undo.finalize` writes them from the same operations as the UndoEntry, so both stay in sync. A
  `console.HistoryRecord` next to each LogEntry keeps `event_id` (also after the row or event is gone), `via` (console
  / `ask_attnd` / `chat` / `mcp` / `mcp_card` / `undo`), values before → after (trimmed; long JSON only named) and the
  UndoEntry. The admin's History pages (EventAdmin, LocationAdmin, ScheduledItemAdmin, NotificationAdmin,
  EventMemberAdmin, EventInviteAdmin; `object_history_template = admin/attnd_object_history.html`) show Django's
  message plus "(Ask Attnd)" / "(MCP)", old → new. The console's event **History** page starts with the `object_history`
  timeline (who, when, how, field old → new, **Undo** while possible) above the `EventRevision` snapshots (rollback,
  unchanged); location and schedule item pages and their details on the full-screen canvas show the item's own
  history. Not recorded: `QuerySet.update()` writes (drag-to-reorder) and background jobs outside a request (website
  watching). Entries written inside a background job (an Ask Attnd run's internal requests) are also listed on its
  job run (`background.runs.note_changes`; Platform → Jobs shows them with Undo). Tests: `console/tests_history.py`.
- **Undo for every change** (`console/undo.py`): per change, never a whole-event rollback.
  `UndoMiddleware` (after MessageMiddleware) wraps every console POST (also Ask Attnd's internal requests and the
  chat's component forms; not `/console/undo/` or `/console/agent/`) in a `Recorder` (context variable) that the
  `pre_save` / `post_save` / `pre_delete` signals fill for `Event`, `Location`, `ScheduledItem`, `Notification`,
  `EventMember`, `EventInvite`: the serialized row before, create / update / delete (a deleted location remembers its
  items). At the end the changed fields (bookkeeping like `content_version` ignored) become one `console.UndoEntry`
  (user, event, label = the success message, operations, 24 h, single use, `reverses` = the entry it undid). The
  success message gets `extra_tags` `undo-<id>` → base.html draws an **Undo** button (a POST form; after undoing,
  "Undone: The Nobleman Hotel: name “The Nobleman Hotel” again." with **Redo**); the response carries
 `X-Attnd-Undo: <id>`. `POST /console/undo/<id>/` (the owner of the entry only; JSON for fetch) checks every
  operation first and refuses cleanly: a sent update ("This update was already sent — it can’t be unsent."), a field
  changed again since (names who, from the newer entry), something deleted since or a row already back; then restores
  in one transaction with `save()` / `delete()` (signals: `content_version` bumps, pushes) and records the redo.
  Saves of the same rows within 2 minutes merge into one step (autosave), except a request marked `undo.own_step()`
  (`events.content.restore` sends `events.hooks.wholesale_change`: restoring a version, discarding unpublished changes), so Undo after a quick edit and a
  discard brings the draft back instead of cancelling out.
  `POST /console/undo/last/` undoes the person's latest. Both are agent writes (`undo_change`, `undo_last_change`: "undo
  that"). Ask Attnd steps store `AgentStep.undo_id` (from the header) and the chat shows **Undo** next to every changing
  step, component form save (the next page's `data-undo-id`) and confirmed chat button (`step_json.undo` = id + state
  available / used / expired). The run-level "Undo all" (History snapshot) stays. Not covered: `QuerySet.update()`
  writes (drag-to-reorder) and deleting a whole event. Expired entries are purged by `run_scheduled_tasks`. Tests:
  `console/tests_undo.py`.
- **Live editing:** every attendee-visible change bumps `content_version` and schedules a silent push (`events.push.content_changed`: the first change at once, later ones within 15 s grouped into one follow-up; API-026); it goes to every joined device with a push token, `subscribed` or not (API-007), attendees with `jitter_ms` scaled to the event (< 100 phones 1 s, < 1,000 5 s, else 10 s), preview phones with 0. The push waits in a timer thread of the process that made the change; at exit (the scheduler's one-off dyno, a restart) `push.flush` sends whatever still waits, and a follow-up whose thread never ran is replaced by the next change. **Reading it** (`python manage.py logs search --event <code> --name push.content`, `--name server.preview.poll`): `push.content.scheduled` (each change: `delay_ms`, `joined`), `push.content.sent` (`kind` draft / published, `content_version`, attendees / previews targeted, delivered / failed / skipped, `reasons` such as `BadDeviceToken`, `preview_results` = `<device_ref>:<platform>:<result>` per preview phone; warning on a failure), `push.content.timer_lost`, and `server.preview.poll` (each `changes/` answer: `changed` / `changed_waiting` / `timeout` / `busy` / `not_preview`, since / version, `path` asgi / thread, `wait_ms`; timeouts summarised once per 5 min per phone with their count). `device_ref` = the first 8 hex of SHA-256 of the device id (`preview.device_ref`; never the id or support code). **Preview phones** (API-026, `events/preview.py`): the QR card's **Preview on my phone** QR / Open as preview = the join link + a signed token (person + event, 7 days); `join/` with `preview_token` marks `Device.preview_until` / `preview_by` (not an attendee: `Device.objects.attendees()` for every count, no free spot; ≤ 3 live per event); `GET events/<id>/changes/?since=` long-polls ≤ 25 s for them only (the card is a guided flow: 1 scan · 2 your phone shows changes as you make them, drafts too · 3 attendees see them when you Publish, and each preview phone says "Live · seen 10 s ago") (on the event loop under ASGI, `attnd/longpoll_asgi.py`, ≤ 500 per process; under WSGI in a thread, DB connection released while sleeping, ≤ 2 per process shared with Ask Attnd's long-poll in `events/longpoll.py`; over a cap `retry_after: 15`); Remove on the card (`remove_preview_phone`). `bundle/` records `Device.last_version`, so the card's live line says "Updated on 31 of 37 phones" (attendee phones seen in the last day, `console:event_phones`, polled every 10 s). Attendee live connections: ROADMAP (the ASGI server is in place). Open apps refresh on that push, on resume and pull-to-refresh, and poll every 60 s only without a push token (5 min safety poll with one). App layout autosaves. The "Live on your phone" panel (QR) replaced the phone mock-up; `_phone_preview.html` (`console.views_events._preview_html`) is only Studio's app-look preview.
- **Draft and Publish** (`events/drafts.py`): the database rows are the **draft**
  (every console save, Ask Attnd change, chat card, AI review); the organizer's preview phones (API-026) see it live
  (draft-only pushes reach only them, `push.notify_previews`; they may even join a draft event). Attendees
  get the **published copy** (`PublishedBundle`: version, `source` = `content.snapshot` + the app look, `bundles` per
  catalogue version built at Publish on `SITE_URL`'s origin) until **Publish changes** (`publish_changes`, always asks:
  "Publish 5 changes to 214 phones?"), then the `content_updated` push. **Bypass** (never wait): sent
  notifications, the event's status / paid / listing, the Studio website's address (`drafts.sync` moves the attendees'
  version to the draft's; `attendee_bundle` overlays them live, and the Updates tab once one is sent: `restore_updates_tab`).
  A Publish after a sync takes the next `content_version` (one number, one bundle). An event that becomes published gets its first copy; `bundle/` makes
  one lazily for an event without it, and the release phase runs `publish_snapshots`. **Bar** "N unpublished changes ·
  Review · Discard · Publish" sticky on every event page and the canvas (`console:event_changes?bar=1`, fetched by
  console.js, refreshed on `attnd:saved` and every 30 s), **Review** = the field rows (`unpublished_changes`
  component), **Discard** restores the published copy (`discard_changes`: the bar's dialog asks the person; Ask Attnd and MCP
  run it at once, it is undoable). Website watching in
  **auto** mode publishes straight only while nobody has unpublished changes, else its changes join the draft (the
  task's step says so). The apps' contract is unchanged; ETags: attendees as before, preview phones end in `d`.
  **Autosave**: edit forms of places, schedule items and the event's details (`data-autosave-edit`) save ~1.5 s after
  typing or on leaving a field through the same view (JSON via `X-Attnd-Component`), "Saving… · ✓ Saved · Undo",
  errors under their field and nothing invalid saved, Cmd/Ctrl+S saves now, leaving with a save pending asks; saves of
  the same rows within 2 minutes are one Undo step and one History entry (`undo._grouped`, `history.regroup`).
  Creating stays explicit (Add / Save & add another), as do always-ask actions. Tests: `events/tests_drafts.py`.
- **Event details and the map pin** (`console.views_events.event_edit`): a new address without different coordinates
  is looked up on the map (`_geocode_event`; latitude / longitude count as changed only beyond 1e-6°, so the
  6-decimal copy the form shows, or Ask Attnd / MCP prefilling it, never pins the old place; unchanged ones keep their
  stored precision); setting the start or end clears `dates_unknown`. `event_geocode` (`geocode_event_address`, JSON
  only, no page button) looks the current address up again. Tests: `prospects/tests_imports.py`.
- **Theme**: a soft lavender tint on a light base, large rounded cards (`--radius-lg`
  18px, soft violet shadows), pill buttons, badges and chips (`.chip`), bold section titles (system font stack, no web
  fonts), tabs as text with an underline indicator, breadcrumbs with a back arrow on event pages (`.crumbs` in
  base.html; detail pages fill `{% block crumbs_more %}` / `{% block crumb_back %}`), a sticky bottom **action bar** on
  detail forms (`.action-bar` + `.action-bar__summary`; the generic form component uses it on pages; in the chat
  its Save row is `.form-actions`, the footer of the working card, ask-attnd-chat.md). Brand purple `#431f86` is the accent (`--color-brand` for fills, `--color-brand-text` for text and links).
  **Dark mode** follows `prefers-color-scheme` (tokens redefined under `:root:not([data-theme="light"])` and
  `:root[data-theme="dark"]`); use tokens, never literal colours (`--color-on-brand`, `--color-surface-2`,
  `--color-overlay`, `--color-strong`, `--color-*-text`, `--select-arrow`). **Full width**: `.page` has no max width,
  only side padding (`--gutter`); long text and forms keep `--read-width` (46rem: `.prose`, `.field`, paragraphs in
  panels and stacks; fields in grids and clusters are free). Phones: the event sections are one scrolling row of pills.
- **Design system** (one centralised system, the whole screen at every width; full guide
  `docs/web/design-system.md`): pages load CSS only through `{% load design %}{% stylesheets "console" %}` (or `"site"`,
  plus the extras `"agent"`, `"onboarding"`, `"architecture"`): one bundle = the shared layers in `design/static/design/`
  (`tokens.css` (every colour light + dark, spacing, radius, type, shadow, `--read-width`, `--density`), `base.css`,
  `layout.css`, `components.css`, `motion.css`) + the area file (`console/console.css`, `home/site.css`; built by
  `design.finders.BundleFinder`, read in tests with `design.bundles.text('console')`). **Layout**: pages use the full
  width; extra width becomes more columns, never wider lines: `page` / `gutter`, `page--centered` (one card), `region`
  (an event page's content, a canvas pane: `@container region`), `stack`, `cluster`, `grid` (`--cols × --density`:
  1.5 from 1920px, 2 from 2560px; 1 inside a component), `dashboard` (tiles, `span-2`, `span-all`), `lanes` (a
  schedule's days), `flow` (long lists in columns), `split`, `form-fields` / `form-columns`, `measure` / `prose`
  (running text only), `narrow` (a short form inside a page). Components: `button`, `panel`, `list`, `notice`, `badge`
  (`--live` + `live-dot`), `chip`, `field`, `tabs`, `data-table`, `meter` (`style="--value: 40%"`), `segmented`
  (`segmented__option`, `aria-pressed`), `swatch` / `swatch-dot` (`--swatch`), `spinner`, `brand`. Text: `muted`,
  `eyebrow`, `small`, `strong`, `mono`, `title-2…4`, `tone-*`, `visually-hidden`. Form controls are styled by element.
  JS hooks are `data-*` attributes. **Rules** (architecture check, `css-*` and `style-attributes` rules in `docs/arch.toml`): colours only as tokens (no `#hex` / `rgb()` outside
  tokens.css; app mock-ups use `--mock-*`), every `var()` defined, `style=""` only sets custom properties (emails
  exempt), shared components defined once (an area adjusts them only inside its own scope, e.g. `.site .button`), no
  fixed page widths (`.wrap`, `.column`), dark mode follows the system everywhere.
- **Background tasks:** forms with `data-background` (AI import, Check for updates) submit with fetch; `/console/tasks/` is the feed (each task drawn by `scrape.tasks.task_json` / `studio.tasks.run_task`, which the MCP `task_status` tool shares); `console/static/console/sw.js` (served at `/console/sw.js`, scope `/console/`) watches running tasks and notifies; a corner tray and button spinners show progress. The tray is a button (`aria-expanded`) that opens a panel of running and recent tasks; each task expands to its **friendly steps** (`IngestJob.steps`, written by `scrape.jobs.Steps`: "Read 3 web pages", "Understood the event", "Found 12 locations and 34 schedule items", "Checked addresses on the map", "Found 4 changes: waiting for your review"; states running / done / failed / waiting, with status marks and a spinner), updated live from the same feed (`task_json.steps`, `result_label`); a finished task links to its result ("Open the event" / "Review the changes"). On the full-screen chat the tray sits at the canvas's top-right (away from the composer) and opens downward, and result links open on the canvas (`window.attndCanvasOpen`); Esc closes it. Web app manifest at `/console/manifest.webmanifest`.
- **Colour theme** (API-023; component `event_theme` in `catalog_more.py`, on the Overview page
  after the map, inside the `event_overview` composite (so the canvas Overview tab), and its own page
  `console:event_theme`): the six colours as exact hex fields (`EventThemeForm`; console.js puts a colour picker next
  to each `input[data-hex]` and keeps both in sync), a contrast note under each (`theme.checks`), a live preview per
  mode (`--pv-*` properties on the preview), **Save colours** (`update_event_theme`, prefill; locks the theme, Undo),
  **Generate with AI** (`generate_event_theme`: an `IngestJob` of kind `theme`, a background task with its step in the
  tray, "See the colours"; it uses what the event already has without asking: the import's website colours, else its
  `source_urls` and published Studio site read now through the SSRF-guarded fetcher (`attnd/fetch.py`), plus up to three images: flyer,
  logo, location photos; only an event with none of these gets a note inviting a link or image; Add with AI on the
  card and the agent call it instead of asking), **Reset to Attnd's colours** (`reset_event_theme`) and two autosaving switches "Use custom
  theme on the website" / "Use custom theme in the apps" (`set_event_theme_switches`). Applying it:
  `{% event_theme_style %}` in base.html emits a nonce'd `<style data-event-theme>` overriding the tokens in the
  three places console.css defines them (`:root`, the dark media query, `:root[data-theme="dark"]`) on the event's own
  pages (`event` + `section`, not Studio) and the full-screen chat with `?event=` (`agent_event`; another event's
  tile reloads the page, so the block follows); Your events, Account, Studio, Diagnostics, Prospects keep the purple.
  `--color-secondary` / `--color-tertiary` are new tokens (decorative; `--color-brand-mid` is the readable highlight).
  The join and shared-plan pages (`join/landing.html`; light and dark like every page) get `theme.site_css` (brand, `--brand-gradient` primary → tertiary, the QR panel from secondary).
- **Screens** (API-024; component `app_screens` in `console/components/catalog_screens.py`, on the
  App layout page under `#screens`): per app screen (Home tab, event info, schedule item, place, map, Options) the
  sections from `events/layout.py`'s catalogue in order, with on / off switches, the header's parts, an own heading and
  a list size (`limit`), drag or ↑ / ↓ to reorder (console.js `enhanceSectionLists`, hidden `order`), autosave (the
  status line gets an **Undo** from `X-Attnd-Undo`), orders of their own for a category or tag on the detail screens
  (add / remove), **Reset to automatic**, and a phone-shaped preview beside each order drawn by one small template per
  section type (`components/screen/<type>.html`, `_screen_preview.html`) from a sample subject (the place / item with
  the most data; the apps' visibility rules in Python: `layout.visible`). The view is `console:event_screens`
  (`event_screens`; JSON answers carry the new preview); Ask Attnd: `update_screen_layout` (screen, match, sections as
  JSON), `reset_screen_layout`, `add_screen_override`, `remove_screen_override`. A screen saved once stores its whole
  spec (with the automatic per-category orders of that moment) in `Event.layout_config`; untouched screens follow the
 automatic layout. The Home tab is first and the default tab automatically for apps that send `X-Attnd-Sections`, and automatic tabs leave out tabs with nothing to show (`events.display.empty_tabs`: Schedule without visible items (ended ones count), Places without visible locations, Map without pins, Flyer without a flyer, Updates without a sent notification); an organizer's own tab list wins and App layout notes tabs that would be empty (Updates stays a normal checkbox that counts). **At most 5 tabs, Home included** (iOS shows five): the tabs editor counts "5 of 5 tabs" and disables the rest ("The apps show at most 5 tabs. Turn one off first.", also `DisplayForm.clean`, so Ask Attnd gets it); an older saved list over five is cut by `events.display.fit_tabs` (Flyer first, then Places when the Map is there, never Home or Updates) and App layout says "Not shown in the apps: Flyer (5-tab limit)" (`events/tests_display_tabs.py`). Tests: `console/tests_screens.py`. **Catalogue 2** (API-027, Nov 21, 2026): new screens `schedule_tab`, `places_tab`, `updates_tab`, `onboarding`, banner sections (`status`, `update_banner`) on Home, the map and the tabs, `my_schedule` (v1 apps get `plan_today` + `liked` instead, `layout.for_version`), the tabs' defaults from `schedule_style` / `locations_style`, `featured` / `pinned` picks (`ids`) and the welcome card's `text` / `image` in the editor; `ask_about` is valid but in no default. **Live Activity** card under Screens (`live_activity_settings`, `console:event_live_activity`, Ask Attnd `update_live_activity`): `Event.live_activity` → bundle `live_activity` (`events/live_activity.py`; urgent always on).
- **Likes** (API-009 hearts; the apps say "like", the heart icon stays): net likes (hearts − unhearts, ≥ 0) from the anonymous usage counts, `events.usage_summary.net_hearts` / `most_hearted` (code and metric names keep "heart"; labels say "likes" / "liked"): Usage page, counts on the Locations and Schedule lists, "Most liked" on the overview. **Urgent** notifications: a checkbox with a warning on the Notifications form, red rows in the list.
- **Journey flow** (`_journey_flow.html`, included by `journey_timeline`; console.css → Journey flow): a visitor
  session as boxes and arrows in HTML / CSS, rows that wrap, top to bottom under a 34rem container, no script
  ([platform-and-billing.md](platform-and-billing.md) → Flow).
- **Status badges** (`_status_badges.html`): draft/live/archived, **Paid** on paid events (no "Demo" badge anywhere in
  the console since Nov 21, 2026: unpaid events keep their "14 of 20 free spots" line), happening now
  (`Event.timing`), ended, watching, unassigned, **Hidden** (event-content.md → `hidden_at`).
- **Your events in sections** (`catalog.sectioned` / `event_section`): **Happening now**
  (started, not ended, soonest first), **Upcoming** (soonest first; drafts by their dates), **Past** (most recent first,
  6 then "Show all past events") and, for staff only, **Showcase & demo** (showcase events + DEMO); counts in
  the headings, empty sections hidden; hidden events only with Show hidden (a last **Hidden** section). The same rules everywhere: the dashboard, the canvas Events tab and chat answers
  (`event_tile` carries `group` / `section`; `agent/canvas.py` and agent.js `appendGrouped` draw one block per section,
  `.agent__groupsec`: its heading spanning the width, then its own cards in the grid's columns). **Every section starts
 open**; the heading's toggle folds one by hand and nothing remembers it. Also the agent's
  `list_events` / `events_json` (each event's `section`).
- **Maps and addresses** (`console/static/console/maps.js` with `GOOGLE_MAPS_BROWSER_KEY`, else the OpenStreetMap
  `pinPicker` in `console/static/console/pin-map.js`, inlined in MCP App cards too; both wired by
  `window.attndEnhance(scope)` for every form on a page and every chat / canvas card; a map whose tiles can't load
  says so): every form with address + latitude + longitude gets Places autocomplete, or a **Find on the map** button
  that searches on the server (`console:place_search` → `console/places.py`: Google Places with the server key, else
  Nominatim, one search per click, cached a day). The location form's map shows this place as the main pin and the
  event's other locations as small muted pins (names on hover / focus), framed to fit, rounded and themed (map tokens
  `--map-*`, dark tiles dimmed, Google `colorScheme`). The **event map** (`event_map` component, on the Overview page
  and in `event_overview`) shows every pinned location; a tap opens a small themed popup with View location.
  **Fill from this website?** (`console:location_fill`, new or empty locations): the SSRF-guarded fetcher (`attnd/fetch.py`) + Claude
  Haiku structured output (`attnd/claude.py`) → suggestions for the empty fields only, including the Details for the
  assistant (API-018, through `events/context.normalize`); nothing saves, the fill has its own Undo.
- **Add with AI** (every form component): `console.components.finish()` stamps every form JSON
  with its component, ids and an Add with AI / Edit with AI offer; `_form.html` draws the sparkle button and
  `data-form-component` / `data-form-ids`. The button opens Ask Attnd with a prompt for that thing and remembers the
  form (`AgentRun.target`, "FORM ON SCREEN" in the context); the agent's `fill_form(component, ids, values, submit)`
  tool (agent/components.py: validated against the form's fields, ctx_ details only when empty and not hand-edited)
  is applied by the panel to that form in a chat or canvas card (never a page's own form): highlighted, one after
  another; nothing saves until they press Save or say "save it" (`submit`), and forms that always ask (sending a
  notification, team invites) are never submitted by the agent: the person presses Send and gets the confirm card. New form components get it
  for free (`agent/tests_round3.py` checks every one).
- **One confirm, floating toasts**: no `window.confirm` / `alert` / `prompt` anywhere
  (the `no-system-dialogs` architecture rule); `window.attndConfirm(message, {confirm, danger})` → Promise<boolean> is a native
  `<dialog>` (focus on the primary button, Esc = Cancel, focus back, a pulse on open; delete / remove / unpublish /
  leave / transfer wording makes it a danger button) and every `data-confirm` button goes through it
  (`data-confirm-label` names the primary). The chat's always-ask card has the same look (summary in bold, "Nothing
  happens until you press Confirm", pulse + focus on Confirm). Messages are **toasts** (`[data-toasts]` in base.html:
  top-right on desktop, bottom on phones; info / success hide after 6 s, 10 s with Undo, errors stay; hover / focus
  pauses) and `window.attndToast(text, {level})` adds one from JS; the markup is still `.notice`, so Undo / Redo and
  Ask Attnd's page reading are unchanged.
- **Overview by importance**: `event_status_line` first (status, plan,
  "14 of 20 free phones · Remove the limit ($299)" for unpaid events, the one next step = the first problem of
  `catalog_chat.checks`, Publish for a ready draft), then Live on your phone, AI updates to review, timing, numbers,
  the map, colours, Visibility (lifecycle) beside Share it; website watching, most liked, recent AI updates and App
  layout fold into "Settings and recent activity". The canvas Overview composite (`event_overview`) has the same
  order. `free_limit.status` is kept on the event object for the request.
- **Page ↔ chat parity** (`console/parity.py`, `docs/web/parity.md`, the `console-parity` architecture rule): the table is
  generated from the code: every console URL with its read action, the components its page really draws (their
  `component--<name>` classes in the page's HTML, fetched as a superuser on the DEMO event) and, per write tool, how the
  chat reaches it (a component's declared action, or a button / form URL in a component's JSON). The rule reports a
  write has no way in from a component and isn't in `TOOL_ONLY` (Ask Attnd calls it; e.g. the top bar's chat switch,
  Undo in toasts) or `SHOWN_WHEN` (a button a component draws only in some states), when a page is drawn by no
  component and isn't `BESPOKE` / in `BESPOKE_AREAS` (diagnostics, Platform screens other than billing, Prospects, Studio's code editor), or when
  `docs/web/parity.md` is stale (`UPDATE_PARITY=1 uv run python scripts/arch/check.py --rule console-parity`; it runs
  on a throwaway test database). A new feature =
  a registered action + a component that offers it, or an entry there with its reason.
- **Width and phones**: every component's root is `component component--<name>` (a container; container
  queries decide its layout, so the 26rem chat, a phone and a wide canvas use one template; `console/tests_phone.py`
  fails a root without it). Phones (≤ 600px, the block at the end of console.css): tap targets ≥ 44 × 44 px (buttons,
  fields, tabs, chips, summaries, checkbox labels; table checkboxes 24px per WCAG 2.5.8), fields 16px (no iOS zoom),
  map controls 44px, wide tables in `.table-scroll`. **Platform → Components** (`platform:components`, staff) draws
  every component of one event at 360 px (chat) and 768 / 1280 px (page) side by side. **Browser check**:
  `scripts/ci/phone_check.cjs` (Chrome + the `playwright` npm package) reports page-wide horizontal scroll, components
  sticking out of their gallery frame, small tap targets and small fields; `ATTND_BROWSER_CHECKS=1 uv run python
  manage.py test console.tests_phone` runs it on the console's pages (skipped otherwise, so not in CI).
- **One responsive codebase**: layouts follow the width, never the device. **Three breakpoints**,
  written once in design/static/design/layout.css: **phone** ≤ 600px `(max-width: 600px)`, **medium** 601–1023px,
  **wide** ≥ 1024px `(min-width: 1024px)`, plus **ultra** ≥ 1920px / ≥ 2560px (the `--density` steps) (the only
  `@media` widths in any of our stylesheets; `@media` can't read custom properties); components use container
  queries. JavaScript asks `window.attndScreen.is('phone' | 'medium' | 'wide' | 'ultra')` (`console/static/console/screen.js`, loaded first in `<head>`),
  the only width check in JS. One preference opens the console in the chat (`ConsolePreference.chat_default`; the
  phones' own `phone_chat`, picked by user agent, was merged into it by migration 0016 and `is_phone` removed). The
  floating launcher's clearance is one set of tokens in console.css (`--fab-x` for wide sticky bars, `--fab-bar-y` for
  phone sticky bars and toasts, `--fab-y` for the task tray), set only on pages with the launcher. Ask Attnd decides
  where a card, detail or form goes in one function (`placement()` in agent.js: the canvas while the full-screen
  page shows it (docked from 601px unless the person chose the chat alone; agent.js asks the canvas, not the width), inline everywhere else; cards render the same either way). **Guard**: the architecture rules `css-breakpoints`,
  `js-width-checks` and `user-agent-checks` report any other breakpoint, a `matchMedia` width check outside screen.js, or a user-agent check outside the OS-capability
  allowlist (Open in Attnd, the home page's app buttons, passkey names, sign-in session labels, join redirects, the
  retired API's update link).
- **Draw the eye** (`window.attndReveal(el, kind)` in console.js: `slide`, `in`, `pulse`, `glow`, `collapse`, `scroll`,
  `flip`; ~200–320 ms, nothing with reduced motion): canvas tab switches slide in from their side of the tab order,
  changed cards pulse, new rows fade in, deleted ones collapse, re-sorted lists glide (Scheduled → Sent), AI-filled
  fields glow in sequence, chat lines and cards fade up, task tray items appear and pulse when they finish.
- **Live numbers**: `[data-live]` blocks (the Overview's numbers, Metrics) refresh every 60 s while visible (paused
  when hidden; pages re-fetch themselves, cards in agent.js), changed numbers pulse, "Updated 3:41 PM".
- **Brand colour** purple `#431f86` (from the app icon) across console, site and apps.
- **Site icons** (every page includes `home/_icons.html`): `uv run python scripts/make_icons.py` regenerates them from `brand/app-icon-1024.png` (copy of the iOS 1024 app icon; iOS itself went back from the Icon Composer icon to a PNG app icon set on Nov 19, 2026 because `Assets.car` was ~5 MB, and the website's icons stay as they are) into `public/` — `favicon.ico` (16–256), `icon-32/96/192/512.png` (rounded corners, transparent, so Safari and other tabs show the tile without a plate), `apple-touch-icon.png` 180 (full bleed, opaque; iOS/macOS round it), `icon-maskable-512.png`, `site.webmanifest` — and the console manifest's icons. `home/tests.py` checks the sizes and links.
- **Homepage screenshots** (`home/static/home/img/demo-map.webp`, `demo-locations.webp`, 768×1670): the raw 6.3" captures `raw/iphone-63/1-map.png` and `4-locations.png` from Attnd-iOS's `store-screenshots` artifact, resized with Pillow (WebP, quality 82). Refresh them after a new screenshot run.
- **Demo data:** `python manage.py load_demo_event [--owner email]` builds the DEMO event (happening now, every feature populated).
- **Assistant eval** (`docs/assistant_eval/`, Nov 22, 2026): `questions.json` (247 platform-neutral questions attendees
  ask, silly and risky ones included, with checks) and `demo_bundle.json` (the DEMO bundle at a fixed moment, from
  `manage.py export_assistant_eval_bundle`; nothing is saved). The apps run it (iOS: router mode in its unit tests'
  critical gate and opt-in, model mode on a Mac / iPhone with Apple Intelligence; Android: router mode, the same critical gate and opt-in, model mode ROADMAP). DEMO changes the
  questions rely on are pinned by `events/tests_demo_facts.py → test_assistant_eval_facts`; after a DEMO change
  re-export the bundle and sync the apps. How to run, grading, adding questions: its README.
- **Assistant eval** (`docs/assistant_eval/`, Nov 22, 2026): `questions.json` (247 platform-neutral questions attendees
  ask, silly and risky ones included, with checks) and `demo_bundle.json` (the DEMO bundle at a fixed moment, from
  `manage.py export_assistant_eval_bundle`; nothing is saved). The apps run it (iOS: router mode in its unit tests'
  critical gate and opt-in, model mode on a Mac / iPhone with Apple Intelligence; Android: router mode, the same critical gate and opt-in, model mode ROADMAP). DEMO changes the
  questions rely on are pinned by `events/tests_demo_facts.py → test_assistant_eval_facts`; after a DEMO change
  re-export the bundle and sync the apps. How to run, grading, adding questions: its README.
