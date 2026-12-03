---
kind: reference
summary: The platform connection graph: one graph of the server, the API and both apps (traced on the DEMO fixture + the apps scanned), how CI builds and ships it, node ids, annotations, screen elements and the captured screenshots, the Trace / iOS / Android / Screens / Roots 3D / Changes views, the stored releases and their diff, the deprecation link and the MCP trace tool.
read-when: changing the graph builder, its scanners, layout or views, annotating an app screen or element, capturing the screens, comparing releases, checking whether an API field can go, or reading a trace
owns:
  - "platform_admin/graph*.py"
  - "platform_admin/views_graph.py"
  - "platform_admin/tests_graph*.py"
  - "platform_admin/screens.json"
  - "scripts/story/console_screens.*"
  - "scripts/ci/screens_artifacts.sh"
  - "platform_admin/management/commands/build_graph.py"
  - "platform_admin/management/commands/store_graph.py"
  - "platform_admin/static/platform_admin/roots.js"
  - "platform_admin/templates/platform_admin/graph_*.html"
  - "platform_admin/templates/platform_admin/_graph_source.html"
  - "platform_admin/templates/platform_admin/_arch_tabs.html"
---
# The platform connection graph

One graph of how the platform connects: an app screen → the model property it reads → the API field → the column it
comes from → the console view, page, Ask Attnd action and MCP tool that write that column, and everything in between
(endpoints, components, jobs, scheduler steps, outside services, docs). **One source, two views**: CI builds the graph
(`platform-graph.json`, with the captured screenshots in `platform-screens/` and its 3D layout), the Platform pages draw
it (Trace, iOS, Android, Screens: real screenshots whose elements show what feeds them, Roots 3D: the whole graph as a
root system, Changes: what changed between two deploys), and each deploy's graph is kept for the diffs and the
deprecation link.

## What is in it

`platform_admin/graph.py` is the graph: nodes with a stable id `<kind>:<name>`, a `label`, `repo` (`web`, `ios`,
`android`), `path` / `line` (the code on GitHub develop), `doc` (the doc that owns the file) and `layer` (app, api,
web, data, external, docs), and typed edges.

| Kind | Id example | From |
|---|---|---|
| `web:page` | `web:page:/console/events/{id}/locations/{location_id}/` | every console URL GET on the DEMO event |
| `web:view` | `web:view:console:location_edit` | the URL's view (the console URL name) |
| `web:component` | `web:component:location_row` | the components registry |
| `agent:action` | `agent:action:edit_location` | the Ask Attnd registry (reads and writes) |
| `mcp:tool` | `mcp:tool:edit_location` | the MCP tool list |
| `api:endpoint` | `api:endpoint:GET /api/v2/events/{id}/bundle/` | the URLconf under `api/` |
| `api:field` | `api:field:locations[].context.hours`, `api:field:nearby:results[].distance_miles` | `contract/v2.json`; bundle keys have no prefix, other responses `<route>:` |
| `api:push`, `api:section`, `api:block` | `api:push:apns:content_updated`, `api:section:hours`, `api:block:timeline` | the contract's push payloads, the layout catalogue, docs/shared/assistant.md §3 |
| `db:table`, `db:column` | `db:column:events_location.name` | the models (Django's own tables only as seen in SQL) |
| `job`, `sched:step` | `job:ingest`, `job:content_push`, `sched:step:watch` | threads, `background.enqueue`, the scheduler's `step(…)` |
| `ext` | `ext:google_places`, `ext:anthropic`, `ext:event_websites` | `docs/system/architecture.toml`'s outside services (by host) |
| `doc` | `doc:docs/web/console.md`, `doc:ios:docs/api-notes.md` | each repo's `docs/**/*.md` |
| `ios:page`, `android:page` | `ios:page:locations` | the pages of `platform_admin/screens.json` (a main screen; captured or a navigation target) |
| `ios:element`, `android:element` | `ios:element:schedule.row`, `android:element:home.countdown` | the element ids in the app code ([Screens](#screens-elements-and-screenshots)) |
| `ios:*`, `android:*` | `ios:screen:PlaceHoursLine`, `ios:field:LocationContext.hours`, `android:field:LocationDto.name`, `ios:file:Attnd/Models.swift`, `android:storage:<key>` | the app scanners |

Edges: `renders` (page → component, renderer → section type), `calls` (page / action / MCP tool → view, app file →
endpoint, code → outside service), `reads` / `writes` (code → column or table; app screen → model field),
`triggers` (→ job or scheduler step), `pushes_to` (→ push type → APNs / FCM → the app file handling it), `maps_to`
(app field → API field → column; Android domain field → DTO field), `described_by` (→ doc), `contains` (table →
column, endpoint → field, field → sub-field, file → screen, screen or page → element), `navigates` (element or page →
the page it opens; not followed by a trace: a tap, not data). An edge may carry `via` (`trace`, `bundle-trace`,
`scan`, `annotation`, `registry`) and `detail` (`filters` / `orders` for a column that filters or orders a list).

The file also holds `repos` (the three commit shas), `generated`, `schema` (1), `counts` per kind, `apps` (each app's
layers, layer edges, architecture rule results, stored keys, dependencies, files with their files.md text, `version`:
iOS the project's most common `MARKETING_VERSION`, Android `1.0.<VERSION_CODE>` from version.properties, best effort
since CI may pass another code), `production_commits` (`git rev-list origin/main`, newest 500), `roots` (the 3D layout,
[below](#roots-3d)), `matrix`
(section and block types × server / iOS / Android), `coverage` (what was skipped and why, app types not matched,
elements with no box, boxes with no element) and `screens` (the export below).

## How the server part is traced (`graph_server.py`, `graph_recorder.py`)

`manage.py build_graph` makes a throwaway test database (Django's test runner), loads the DEMO event
(`load_demo_event`), and runs everything under a recorder: `connection.execute_wrapper` parses each statement Django
compiled back into tables and columns read and written (aliases, INSERT columns, UPDATE's SET, DELETE); every outgoing
connection is refused and its host recorded (socket, httpx, urllib, http.client); the push senders, `content_changed`,
`background.enqueue`, `transaction.on_commit` and `Thread.start` are recorded (thread targets and on_commit callbacks
then run inline as their own `job:` node, queue workers excepted); emails are counted. Dummy keys
(`ANTHROPIC_API_KEY`, `GOOGLE_PLACES_API_KEY`…) make the code try its outside calls. Every step runs in a savepoint
that is rolled back, so the fixture stays the same.

- **Console pages**: every console URL with the DEMO's sample ids (`console.parity.sample_ids`); a URL needing other
  state (a job, a session, a prospect) is skipped with that reason; POST-only URLs are views, not pages. The page's
  HTML gives the components it draws (`component--<name>`) and the forms it holds.
- **Writes**: every Ask Attnd write POSTs the form its page holds (or its fixed data), with sample values for the
  required fields an add form leaves empty; what it wrote is the view's `writes`. A 4xx or a POST that wrote nothing
  is listed in `coverage.skipped`.
- **API**: every v2 endpoint called like an app (the contract test's bodies, a fake device); **bundle provenance**:
  each column of the event's rows is changed in turn (strings get a suffix, numbers +1, booleans flip, JSON leaves
  change), the bundle is rebuilt, and the keys that changed map to that column (`api:field` → `db:column`); a list that
  grows or shrinks is `filters`, the same items in another order `orders`.
- **Components** (their data functions), **Ask Attnd** and **MCP** (registry writes link to their action; the
  business tools are run read-only), the **scheduler** (`run_scheduled_tasks` once, each `step(name, …)` its own
  node) and the `events/tasks.py` tasks.

## How the apps are scanned (`graph_apps.py`, standard library)

- **Model fields**: iOS `CodingKeys` (raw values; the `prop = c.lenient(…, .key)` lines give the property), Android
  `@Serializable` DTOs (`@SerialName` or the name) and ApiMapper / ContextMapper (domain argument ← `dto.x` or
  `o.text("key")`). Each type is matched to the contract object with the most keys in common (≥ 60 %); unmatched
  types (request bodies, stored types) are listed in coverage.
- **Screens**: SwiftUI `View` structs; top-level `@Composable` functions under `ui/`. A screen reads a model property
  when its code says `.prop` and its file names the model or a type that holds it (Location → LocationContext); `id`
  is ignored.
- **API client** paths → `calls` endpoints; push type strings → `pushes_to`; the renderers (`ScreenComponentView`,
  `ComponentView`, `AssistantBlockView`) → section and block types from the `same_set` sources of `docs/arch.toml`;
  stored keys (UserDefaults / DataStore); frameworks / `libs.versions.toml`; layers (iOS: views, logic (the Linux
  harness files), state, api, system, widgets; Android: packages) with their references; the app's own
  `scripts/arch/check.py --json`.

**Annotations**: where a scan can't see a field (a view is handed the value), one comment in the app says it:

```swift
struct PlaceHoursLine: View {
    // graph: reads locations[].context.hours
```

`// graph: <reads|writes|calls|renders|maps_to|navigates> <target>[, <target>…]`; a target is a contract key path or
a full node id (`db:column:…`), for `navigates` a page of `screens.json`. It applies to the screen it sits in (else the
file), or to an element (below). The `graph-annotations` rule (warn, cross-repo, `attnd/arch_rules.py`) reports one
that points at nothing, a `navigates` to no page and a malformed element id.

## Screens: elements and screenshots

**Elements** (`graph_apps.py`): the ids screenshot mode reports boxes for are the graph's elements, `<screen>.<element>`
(`schedule.row`, `assistant.answer`; [see-it-work-story.md](../web/see-it-work-story.md) → element boxes). iOS:
`.storyElement("id")` (or `.storyElement("id", when: …)` to tag one instance, e.g. the first row); Android:
`testTag("id")`. An interpolated id (`"home.\(section.type)"`, `"home.${section.type}"`) is a template: each captured
`home.<type>` becomes an element that `renders` `api:section:<type>`. `// graph: element <id>` declares one with no
tag (the tab bar `tabs`, Android's notification `live.activity`). The `// graph:` lines right above a tag, on its line,
or right below an `element` line belong to the element (`reads` its fields, `renders` its view, `navigates <page>`);
the View it sits in `contains` it. Every element also sits on the page its id starts with (`tabs` on every tab page),
and a page `navigates` wherever its elements do.

```swift
// graph: reads schedule[].name, schedule[].start_time
// graph: navigates item
.storyElement("schedule.row", when: item.id == first?.id)
```

**The plan**, `platform_admin/screens.json`: `pages` (id, title, `tab`, and per app the screenshot-mode state:
`screen`, `clock`, `opens`, `location`, `lock`; a page without one is a navigation target only; `hide`: element id
prefixes whose boxes are dropped, the screen under a sheet such as Home under Ask Attnd) and `console` (id,
title, console URL name).

**Capture** (manual, occasional; light only):
- the apps' `store-screenshots.yml` run by hand with `screens: true` (and `upload: false`): fetches `screens.json`
  from attnd-web develop, captures each page through the story runner (`STORY_PLAN`, `STORY_DARK=0`,
  `STORY_VIDEO=0`, `STORY_OUT`), and uploads the PNGs with their .elements.json and a capture.json ({app, sha,
  run, captured}) as **screens-ios** / **screens-android** (90 days);
- web.yml run by hand with `screens: true`: job **Console screens** runs `scripts/story/console_screens.py` (the
  story server on the DEMO fixture, writing the URL plan) and `console_screens.cjs` (Playwright, 1440 px, at most
  2400 px of each page, a first-visit dialog closed; one box per console component, `component:<name>`) →
  **screens-web**, before the tests.

**Join** (`graph_screens.py`, `build_graph --screens <dir>`): `scripts/ci/screens_artifacts.sh` puts the newest
successful capture of each into `<dir>/<app>/` (this run's console capture when there is one). Each captured page's
boxes join their element nodes (console: `web:component:<name>`, the page node found by its URL name); a box with no
element is listed in coverage. The screenshots are written as WebP (640 px wide for the apps, 1440 for the console)
to `platform-screens/<app>/<page>.webp` next to the graph, which the deploy ships with it. The export, in the graph
file under `screens` and at `platform:architecture_elements_json`:

```json
{"ios": {"source": {"app": "ios", "sha": "…", "run": 1, "captured": "…"}, "not_captured": [{"id", "title", "reason"}],
  "screens": [{"id": "schedule", "title": "Schedule", "node": "ios:page:schedule", "image": "ios/schedule.webp",
    "width": 640, "height": 1391, "elements": [{"id": "schedule.row", "x": 4.1, "y": 30.2, "w": 91.8, "h": 7.5,
      "node": "ios:element:schedule.row", "target": "item"}]}]}, "android": {…}, "web": {…}}
```

Boxes are percent of the image; larger boxes first. `PLATFORM_SCREENS_DIR` (setting) points the views elsewhere.

## Pipeline

web.yml's **Checks & tests** job, after cloning both apps' develop: step **Platform graph**
(`screens_artifacts.sh captures`, then `manage.py build_graph --apps ../Attnd-iOS ../Attnd-Android --screens captures`,
≈ 1 min; the summary goes to the step log and the step summary; `continue-on-error`; `actions: read` for the
downloads) and the artifact **platform-graph** (the file and `platform-screens/`, 14 days). The deploy jobs download it and
`scripts/ci/heroku_deploy.sh` adds it to the deployed tree with a throwaway commit on top of HEAD that exists only in
the CI checkout and on Heroku, so the generated file ships with exactly the code it describes and never enters git
(`.gitignore` lists it). A run without a graph deploys without one (the pages say so). The builder fails on dangling
edges or unknown kinds.

Locally: `uv run python manage.py build_graph --apps ../Attnd-iOS ../Attnd-Android` writes `platform-graph.json` in
the repo root (`--out`, `--keepdb` to reuse the fixture). `PLATFORM_GRAPH_FILE` (setting) points the pages elsewhere.

## The views (Platform → Architecture, `platform_admin.view_architecture`)

- **Trace** (`platform:architecture_trace`, read action `platform_graph_trace`): search or pick a node (`?node=`,
  `?q=`, `&depth=`, `&kinds=`); the upstream levels (where its data comes from) left, downstream right, as a
  server-drawn SVG with the typed edges; boxes link to their own trace, the table below to the code and the doc.
  Data flows forward along `writes`, `calls`, `triggers`, `pushes_to`, `contains` and backward along `reads`,
  `maps_to`, `renders`; past a node that writes (upstream) or reads (downstream) the traced data only `calls`,
  `triggers`, `renders` and `pushes_to` are followed (who runs it), not everything else it touches.
- **iOS** / **Android** (`platform:architecture_ios` / `_android`, read actions `platform_graph_ios` / `_android`):
  layers diagram with reference counts, the app's architecture rules, screens and the API fields they read, the section
  and block matrix, data flow (endpoints → tables; bundle fields → columns per table), stored keys, dependencies,
  files by layer with their files.md text, what wasn't matched. Labelled with the source commits.
- **Screens** (`platform:architecture_screens`, `?app=ios|android|web&screen=<id>`, read action
  `platform_graph_screens`): the captured screens of one app (or the console) with the capture's commit; the picked
  screen's screenshot with each element boxed. Hover, tap or tab to a box (CSS only: `:hover`, `:focus-within`,
  `:target`) for a card: what it is (its code), the API fields that feed it (its own `reads`, what it renders, else
  its View's; columns for a console component), the graph nodes they come through, the screen it opens and a link to
  its trace; the same as a table below. The iOS and Android tabs show the captured screens as thumbnails. Images:
  `platform:architecture_screen_image` (EXCLUDED: an image).
- **Slices**: `platform:architecture_trace_json` (`?node=&depth=&kinds=`) returns one node's paths as JSON (in
  `agent/registry.py` EXCLUDED: the page and the MCP tool give the same); `platform:architecture_elements_json` the
  screens export (EXCLUDED: the Screens page reads the same).
- **MCP** `trace(node or search, depth?, kinds?, mode?, from?, to?)` (read-only, `platform_admin.view_architecture`,
  [`mcp.md`](../web/mcp.md)): the same paths as data, or the matching nodes for a search; a node boxed on a captured
  screenshot carries `screen` (app, screen, element, box in percent, the Screens URL) and the answer lists them under
  `screens`. `mode: diff`: for a node, its status (added, removed, changed, unchanged), the edges touching it added and
  removed, its flags and, for an app node, the API fields it read before and after; without a node, the whole diff's
  counts, flags and the first 25 of each group; `from` / `to` are release ids (listed in `releases`), the default as
  on the Changes page.

- **Roots 3D** and **Changes**, below.

The file is read once per process and kept in memory until it changes (`graph.load`).

## Roots 3D

`platform:architecture_roots` (read action `platform_graph_roots`; `#node=<id>` links to a node, `#diff=` turns the
changes on): the whole graph as a root system, WebGL 1 in `static/platform_admin/roots.js` with no libraries. The apps'
screens, pages and elements are the canopy, the API the trunk (the vertical axis), views, Ask Attnd actions, MCP
tools, jobs and scheduler steps the main roots, tables and columns the deep root tips; outside services stand in a
ring to one side, the docs in a ball to the other.

- **Layout at build time** (`graph_roots.layout`, ≈ 0.1 s, deterministic, standard library): API nodes evenly round
  the axis (one resource's fields together); every other node hangs from a parent placed before it (`GROUPS`: an app
  model field from the API field it maps to, a screen from the model field it reads, a page from the view it calls, a
  component from its page, an MCP tool from its action, a table from the code that writes most of its columns, a
  column from its table…), its children fanned round the parent's angle; its kind's band (`BANDS`) gives the height
  and distance from the trunk, `birth` (0-100) when it grows in. A node with no parent takes the mean angle of the
  API nodes within two steps. Stored as `roots` in the graph file (`xyz` ints, `birth`, `parent` index, node order);
  a graph without it is laid out on first load.
- **Data**: `platform:architecture_roots_json` (EXCLUDED: the page and the MCP tool give the same): nodes as parallel
  arrays (id, label, kind, repo, path, line, doc, summary, xyz, birth, parent), edges as a flat `[from, to, kind, …]`
  index list, the kind / filter / edge kind tables, FLOW and CONTROL (the Trace's walk) and where each node has a
  screenshot box. ≈ 770 KB, 145 KB gzipped once per loaded graph and sent gzipped.
- **Drawing**: parent → child strands as curves (7 segments each) and every edge as a faint line (docs edges fainter),
  in three big buffers rebuilt only when a filter, the theme, the diff or the picked node changes; points sized by
  kind. The still picture is drawn into a texture and reused while only the sap moves. The roots grow in on load
  (2.6 s; "Grow again"). Picking a node (click, tap, search, the side panel's neighbours, the hash) walks its upstream
  and downstream like the 2D Trace (4 levels, the same FLOW and CONTROL rules, the edge filters) and draws those edges
  as arcs whose brightness flows the way the data does; hover shows a tooltip. Picking is by colour id (an offscreen
  framebuffer, one pixel read).
- **Controls**: drag to orbit, right-drag / Shift-drag / two fingers to pan, wheel / pinch to zoom; on the focused
  canvas the arrow keys orbit (Shift: pan), + and − zoom, 0 resets, F flies to the picked node, Escape clears; search
  (every word in the id or label) flies to the node; filters by kind group (server, API, database, iOS, Android, docs,
  outside services) and by edge kind; the side panel: the node's kind, id, summary, links to its Trace, its code on
  GitHub, its doc and its screenshot hotspot (Screens `#hs-<element>`), its first neighbours each way, and for an API
  field, endpoint or push type who still reads it (below; `platform:architecture_usage_json`, EXCLUDED, people with
  `events.view_all_usage` only).
- **Colours** come from the theme tokens (`--roots-*` in architecture.css map to `--color-*`); the script reads them
  and redraws when the colour scheme or `data-theme` changes.
- **Reduced motion**: no growth, no sap, no camera flights, no frames unless something changes. **No WebGL** (or the
  data fails to load): a notice with the 2D Trace and example nodes; **no JavaScript**: a `<noscript>` link to the
  Trace. **Phones**: a shorter canvas, the side panel below it, the filters as a sheet.
- **Changes overlay** ("Changes since" + a release): `platform:architecture_changes_json` (EXCLUDED) against the
  current graph; added nodes and edges in the success colour, flagged nodes and removed edges in the danger colour,
  removed nodes as ghosts beside a surviving neighbour, the rest dimmed.

Measured on the real graph (3,149 nodes, 25,767 edges; Dec 3, 2026, local, headless Chromium with SwiftShader, i.e. no
GPU): the data arrives in ≈ 240 ms and the view is ready ≈ 290 ms after the script starts; 13-14 frames a second at
1440 × 1400 while growing or with the sap flowing in software rendering (a real GPU draws this at the display's rate).

## Releases: the stored graphs and the Changes view

- **Stored at deploy time**: the release phase runs `manage.py store_graph` (Procfile; [release-and-ci.md](release-and-ci.md))
  on the graph the deploy ships: one `platform_admin.GraphSnapshot` per server (`site` = SITE_URL's host) and web +
  iOS + Android commits (a redeploy of the same commits refreshes its row), with `data` = the nodes (id, kind, label,
  repo, path) and edges as gzipped JSON (≈ 160 KB), `counts`, the app `versions`, `reads` (per app the API field,
  endpoint and push ids its code reads, maps to or calls) and `production` (the web commit was in the graph's
  `production_commits`). The last 30 (`KEEP`) per server are kept. It never fails a release; a deploy without a graph
  stores nothing. Dev and production each keep their own (separate databases).
- **The diff** (`graph_history.diff`): nodes and edges added and removed, by kind, and the **red flags**: an API field,
  endpoint or push type removed, or renamed (a new field that maps to exactly the same columns), and an app screen,
  page, element or file that still exists but no longer reads an API field it read (directly, through its model fields,
  or through the elements it contains).
- **Changes** (`platform:architecture_changes`, read action `platform_graph_changes`, `?from=<id>&to=<id|current>`):
  the default compares the current graph with the **previous production release**: the newest stored snapshot of
  another web commit that was production (or whose commit is in the current graph's `production_commits`), else the
  previous snapshot. The flags first, then the added and removed nodes and edges by kind (the first 400 of each).

## Deprecation: who still reads an API field

`graph_usage.usage(g, node)` for an `api:field`, `api:endpoint` or `api:push` node, over the last 30 days, per app:

- **Readers now**: the app nodes whose code reads, maps to or calls the node or a field inside it (the graph).
- **Versions**: an app that reads it now: every version in use (since at least the oldest stored release that read
  it). One that no longer does: the versions below the first stored release whose code stopped (`stopped` →
  `min_version`). Never read in the stored history: none, but devices older than the oldest stored release are
  "unknown".
- **Usage**: those versions' active devices (`Device.last_seen`, CI devices left out) and their requests to the node's
  endpoint (`ApiRequestDay` by route and method; a field's endpoint comes from its `endpoint` attribute or the
  `contains` edges).
- **Verdict**: not safe while any app's current code reads it or a device on a reading version was active or called
  its endpoint; unknown when only devices older than the history remain; else safe for the apps. Every answer adds
  that API v2's contract still forbids removing it (`events/tests_contract.py`: a new `/api/v3/`).

Shown on the Trace page (a node's panel "Who still reads it") and in the Roots side panel, both for people with
`events.view_all_usage`; the MCP `deprecation_check(node=…)` returns the same (and the version check too when
`platform` and `min_version` are given). The app version of a stored release is the version its scanned code builds
as, which may be ahead of what was in the stores at the time.

