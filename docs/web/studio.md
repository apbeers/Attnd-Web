---
kind: reference
summary: AI-designed event websites: access, hosting and security, the data library, AI runs, import, publishing, quality and safety.
read-when: changing Studio, hosted sites or website publishing
owns:
  - "studio/**"
---
# Attnd Studio

## Attnd Studio (every organizer designs, publishing needs the Studio plan; `studio/`, spec `docs/web/studio-spec.md`)

A second tier (`Event.plan`: `standard` = import/manage, `studio` = Studio; no checkout yet, Stripe later): an AI
writes the event's **website** (raw multi-page HTML/CSS/JS), makes **flyer art** and sets the **app's look**; Attnd
hosts the site.
- **Inside Ask Attnd**: Studio's own chat UI, its editor page and its
  JavaScript (studio.js / studio.css, editor.html, enable.html, the `chat` / `state` / `app_preview` /
  `runs/<id>/` endpoints) are gone. The engine stays (agent loop, file tools, set_app_look, generate_image, set_flyer,
  importer, versions, publishing) behind registered Ask Attnd actions: **`design_website(instruction)`**
  (`studio:design`: a `StudioRun` in the background → `{"task": studio.tasks.run_task(run)}`, the chat's live task card;
  always offered to Studio users, `loop.ALWAYS_LOADED`, and the system prompt routes website requests to it),
  **`publish_website`** / **`unpublish_website`** / **`publish_website_version`** (always ask; versions by POST
  `version`), **`restore_website_version`** (runs at once: a new draft version, `undo_studio` takes it back), **`bring_into_studio`** (JSON task), `delete_studio_asset` (POST `asset`),
  `delete_studio_form_entry` (POST `entry`), plus the existing code / settings / flyer / undo actions. The console task
  feed lists Studio runs as tasks `studio-<id>` (`_studio_tasks`, `?ids=`); Retry = `studio:run_retry` (JSON task).
  **Components** (`console/components/catalog_website.py`, audience `studio` = `studio.access.has_studio_access`):
  `website_overview` (sandboxed signed preview iframe of the draft only when the draft has a home page, live / draft
  versions, the address only once published (never the raw sites host of a draft), Publish / Unpublish above the preview, **Full screen preview** (a native `<dialog>` over the viewport with the same signed draft, Desktop | Mobile 390×844 frame, Publish inside too; Esc closes; in the chat Publish closes it so the confirm card shows); no design box:
  changes are asked for in the chat; without a built version a **"No website yet"** empty state with **Build from your
  current website** (`bring_into_studio` with the event's source URL, shown only when it has one) and **Start from
  scratch** (`start_website_from_scratch`, `studio:start`: `design` with `studio.views.starter_instruction(event)`), both
  background forms whose task becomes the chat's live card (console.js `attnd:task-started` → agent.js `taskCard`); the
  tab refreshes when the first version lands; or Use Studio for this event), `website_versions` (Preview ↗, Restore as the draft, Publish this one), `website_forms`
  (entries per form, CSV, Delete), `website_assets` (files, Delete). They make the canvas **Website** tab (Studio users
  only; `?tab=website` opens on it) and the **Website** page (`studio:editor`, sidenav "Website").
- **Access** (`studio/access.py`, D1): **every signed-in organizer** builds, edits and previews
  their event's website (`has_studio_access` = signed in; the team's roles decide which events; AI spend counts toward
  the person's monthly credit and Studio's per-event daily cap still applies). There is no "Use Studio for this
  event" step: every Website tab opens on `website_overview` (its empty state for a new site). **Publishing** needs the
  **Studio plan** (`studio.access.can_go_live`: `Event.plan == studio`, or the Platform admin's per-event
  "allow site publishing" override) and the owner or an event admin (`can_publish`). Without it Publish is **Upgrade
  to publish · $499** (`request_upgrade`, `console:event_upgrade_request`: an `UpgradeRequest` + an email to `ADMINS`;
  "Upgrade requested · we'll email you" while it waits); the API's `website_url`, the sites host and its sitemap only
  serve sites of events that can go live. Only staff switch plans by hand. Staff: `/console/studio/reports/` (abuse
  reports, take down/restore; Platform sub-tab "Studio reports").
- **Models** (`studio/models.py`): `Site` (1:1 event, slug, `draft`/`published` → `SiteVersion`, suspended,
  preview secret), `SiteVersion` (files `{path: text}`, app look, flyer asset; every AI run, code save and restore makes
  one), `StudioAsset` (UUID, Cloudinary *raw* storage when configured), `StudioRun` (one AI turn, working copy),
  `StudioMessage`, `StudioUsage` (cost per call), `FormSubmission`, `SiteReport`.
- **Hosting/security** (`studio/middleware.py`, first in `MIDDLEWARE`; `studio/hosting.py`): sites live on a separate
  registrable domain, path-based `https://<SITES_HOST>/<slug>/` (the bare root `/` → 301 to `SITE_URL` + `/home/`, unknown slugs 404; default: the Heroku app's herokuapp.com hostname, on
  the Public Suffix List; `127.0.0.1:8000` with `DEBUG`, so use localhost:8000 for the console). On that host only
  `studio/urls_sites.py` exists (console/admin/API/static → 404), no cookies, no X-Frame-Options, the sites CSP (inline
  scripts allowed, `connect-src 'self'`, `worker-src 'none'`, `frame-ancestors` = console origins), no service workers
  (`Service-Worker: script` → 404). attnd.app never routes site paths. Pages get `<base href>` + an Attnd footer with
  "Report this site". Drafts: `/<slug>/_preview/<signed token>/` (2 h in the editor's sandboxed iframe, 7-day private
  links, "Reset preview links" revokes), with the selection bridge (`site_static/bridge.js`, postMessage).
- **Data library** (`site_static/attnd.js`, `/<slug>/_attnd/data.json` from the bundle serializers, draft events leak
  nothing): `<attnd-schedule|lineup|locations|map|updates|countdown|app-badge|event>` (light DOM, `attnd-*__*` classes,
  `--attnd-*` custom properties, OpenStreetMap tiles, no Google key) and `<form data-attnd-form>` → `/<slug>/_attnd/forms/<name>`
 (honeypot, 2 s time trap, `studio_form_ip`/`studio_form_site` rate limits, email to owner+admins, CSV export).
- **AI** (`studio/ai.py`, `agent.py`, `prompts.py`): provider layer (OpenAI SDK **Responses API**: function tools +
  reasoning, chained with `previous_response_id`; Chat Completions refuses tools with reasoning on gpt-5.5. Anthropic
  Messages API through the official SDK (streamed) when `ANTHROPIC_API_KEY` is set, with a prompt-cache breakpoint), agent loop with tools
  write/edit/delete/read file, set_app_look, generate_image, set_flyer, in a background thread (like AI import); the
 chat's task card follows it through the console task feed, a failed run offers **Retry** (`runs/<id>/retry/`). Defaults: `gpt-5.5` → `gpt-5` fallback (only when the model is unavailable), `claude-sonnet-5-5` (`STUDIO_AI_PROVIDER` auto/anthropic),
  images `gpt-image-2` → `gpt-image-1`. Daily spend cap per event (`STUDIO_DAILY_SPEND_CAP_USD`, $10: a full import
  costs ~$2–4) over `StudioUsage` (cached input at a tenth); vision describes uploads. Asset descriptions (vision) run on Claude Haiku (`attnd/claude.py`); images stay on OpenAI.
- **Import** (`importer.py`, spec §9): an AI import that creates an event brings its website into Studio
  automatically for staff and superusers only (opt-out checkbox shown only to them, `IngestJob.studio_import`,
  checked again when the job runs, `bring_in_import` on `scrape.hooks.studio_import_requested`; not refreshes); the Studio page's
  "Bring into Studio" does the same. Crawls ≤ 25 same-host pages, copies every image (srcset, picture, lazy, CSS
  backgrounds, og:image, icons, logo, sponsors), self-hosted font and PDF as assets (deduped by SHA-256, library
  budget), per-run caps `STUDIO_IMPORT_SECONDS`/`STUDIO_IMPORT_MAX_MB`, SSRF guard on every fetch and redirect; the AI
  rebuilds the whole site with the local copies (hotlinks to the old site are refused) and the data library. Failures
  keep the copies; Retry reuses them.
- **Publishing** (`publishing.py`): publish = site serves that version + its app look (accent, logo, display) and flyer
  are copied onto the event + `content_version` bump; the bundle's `event.website_url` (API-016) is the live URL.
- **Quality, SEO, analytics, safeguards**: the pre-publish check (`studio/quality.py`: links,
  images, alt, headings, contrast, weight, mobile, SEO, drift, stale translations; errors = outside forms / password or
  card fields / outside scripts block Publish) above Publish with **Fix automatically** and **Update the site**;
  translations under `<code>/` kept in sync by `attnd-source` hashes; served pages get Event JSON-LD, Open Graph,
  hreflang, `/<slug>/sitemap.xml` + `robots.txt`, the **Get the app** card with the join QR and a cookie-free beacon
  (`SiteHit`, `website_analytics` on Metrics); **Edit text** in the full screen preview (no AI, a version with Undo);
  `studio/safety.py`: the Claude Haiku content scan at Publish (hold → Platform → Studio reports → Held for review),
  links `rel="noopener nofollow ugc"`, forms / fields / scripts refused at save and neutralised at serve, a draft
  event's site preview-only, unpaid events' sites with a Demo ribbon, staff email at 2 open reports, EXIF stripped,
  rights confirmed (and logged in History, through `events.hooks.record_history`) before an imported site's first
  publish.
- **Site styles**: five documented looks (Festival poster, Program,
  Market day, Course & countdown, One page: layout with the `attnd.js` elements, type scale, theme colour use, do /
  don't). A from-scratch design always names one (`starter_instruction` + `styles.pick(event)`); **Platform → Site
  styles** (`platform:site_styles`, staff) shows each in sandboxed, script-free previews (phone + laptop) in an event's
  colours and which style that event gets. Tests: `studio/tests_styles.py`.
- Custom domains are designed (spec §13), not built.
