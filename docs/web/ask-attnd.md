---
kind: reference
summary: Registry of console views as tools, internal requests, the run loop, confirms, the chat and full-screen canvas, components in the chat.
read-when: changing Ask Attnd, its tools, the chat panel, the full-screen canvas or agent.js
owns:
  - "agent/**"
---
# Ask Attnd (the console agent)

## Ask Attnd (console agent; `agent/`)

An AI agent in the bottom-right corner of every signed-in console page (`agent/templates/agent/_panel.html`, included
by `console/base.html` through `{% agent_panel %}`; never on the public site, Studio sites, `/accounts/`, the Account
page or the admin). For every console user. **Every tool runs the real console view on the server as the signed-in
person**, so permissions, validation, History, `content_version` bumps, pushes and signals are exactly what a click
on Save does; there is no second copy of any business logic.
- **Registry** (`agent/registry.py`): `@agent_action(name, description, kind='write'|'read', confirm=False,
  page_confirm=False, summary=callable, form=FormClass, prefix=, fixed={'action': 'delete'}, params={…}, build=callable, url_name=,
  prefill=True|'url:name', json=True, file_params=, returns_page=, audience=)` stacked on the view (outermost). A
  write is a tool: its strict schema = URL kwargs + the form's fields (from an unbound instance, so fields added in
  `__init__` count; types, choices ≤ 40 as enums, help text; null = keep / leave empty) + hand-written `params`.
  A read is a page `read_page` may open (and `list_pages` lists). Who sees a tool is its view's declared permission
  (`Action.permission`, see Declaring permissions; `audience` is only a label): platform tools (Prospects,
  Diagnostics, AI spend, Studio reports, the Platform admin, `admin_usage`, `assign_event_owner`) aren't even in the
  tool list for anyone without that permission.
- **The rule: every new console URL must be registered (read and/or write) or listed in `registry.EXCLUDED` with a
  reason, and every view that handles POST needs a write action (or `POST_EXCLUDED`)**, else the
  architecture check reports it (`console-urls-ask-attnd`). A new `data-confirm` button is reported by
  `data-confirm-declared` (its buttons are listed in `docs/arch.toml`) until its action declares either `confirm=True`
  (always ask, below) or `page_confirm=True`: the button's dialog asks the person who clicks it (pages and chat cards
  alike), but Ask Attnd and MCP run it directly because it stays inside Attnd and Undo / History takes it back
  (never both; components' `confirm_text` buttons are held to the same rule in `console.tests_components`).
- **Internal requests** (`agent/internal.py`): a `RequestFactory` request through the full middleware stack
  (`BaseHandler`) with the person's own session loaded read-only (`agent.middleware.SessionMiddleware` replaces
  Django's: an in-process `agent_session` is used and never saved; signing out or a new 2FA step stops the run).
  CSRF is waived (`_dont_enforce_csrf_checks`, server-side only). Writes with `prefill` first GET the page and post
  the form's current values like a browser, with the model's arguments on top; results: redirect + messages, form
  errors by field (`agent/pages.py` reads `.field__error`, `errorlist`, error notices), or the endpoint's JSON.
  Requests carry `X-Attnd-Agent: <run>/<step>`, log one line on `attnd.agent`, and History revisions made meanwhile
  get "(Ask Attnd)" (`agent.context`). `agent/pages.py` turns pages into compact text (headings, `key: value`,
  table rows, form fields with values, buttons, console links as `(→ /console/…)`), trimmed with an offset cursor.
- **Run loop** (`agent/loop.py`): `AgentRun` / `AgentStep` / `AgentUsage` / `AgentAttachment`; a daemon thread per
  run (after commit), the panel polls `GET /console/agent/runs/<id>/?after=<seq>` every 1.5 s. Tools: the
  registered writes allowed for the person + `read_page`, `list_pages`, `list_events`, `search_events`, `ask_user`,
  `finish`; strict schemas, no parallel tool calls, **one** reasoning effort `AGENT_EFFORT` (default `medium`) for
  every call of a run and across the conversation (Nov 21, 2026: switching effort between calls missed the prompt
  cache each time; `tests_claude` checks every request's parameters are identical apart from the messages; the old
  `AGENT_PLANNING_EFFORT` is still read as a fallback, `AGENT_STEP_EFFORT` is ignored). **Provider** (`agent/providers.py`, separate from Studio's
  `STUDIO_AI_PROVIDER`): `AGENT_PROVIDER` = `anthropic` (default when `ANTHROPIC_API_KEY` is set) → `ClaudeProvider`,
  the official `anthropic` SDK, Messages API with our own tool loop, `AGENT_ANTHROPIC_MODEL` `claude-haiku-5-5`
: no `thinking` (adaptive is the default), `output_config.effort` = `AGENT_EFFORT`, no
  temperature/top_p/top_k, no prefill, `strict` only on Ask Attnd's own small tools (`STRICT_TOOLS`, not show / get_component / fill_form: found on dev, the API
  takes ≤ 20 strict tools, ≤ 24 optional and ≤ 16 union-typed parameters across strict schemas, and the ~80 form-derived write schemas are a "compiled grammar too large"; the views validate
  writes; a 400 about strict → resent without, remembered per process), tool schemas sent through `tool_input_schema`
  ("null = keep" becomes an optional plain-typed property, so no union types; `agent/tests_limits.py` checks every
  audience and area stays ≤ 8 unions and ≤ 24 strict optionals) and `claude_schema` (min/max/length/pattern dropped); API errors reach the chat
  only as a friendly line (`providers.FRIENDLY_ERROR`; status, type and request id logged on `attnd.agent`, kept in
  `AgentRun.error_details` and shown to staff under a folded Details), `tool_choice` auto + `disable_parallel_tool_use`, cache breakpoints on the stable system prompt
  (tools + system) and on the newest message, every assistant block (thinking included) passed back unchanged,
  append-only history; `stop_reason` checked first: `refusal` → the run continues on Claude Sonnet
  (`AGENT_REFUSAL_MODEL` claude-sonnet-5-5, `loop._refusal_fallback`, from the same context block + what was done),
  `max_tokens` → one retry at 32K, `pause_turn` → continued; the SDK's typed errors become messages. No OpenAI
  provider since stage C (paused runs from before continue on Claude). A paused
  run stores `provider_name` so it resumes on the same provider. Every call's cost via `studio.ai.token_cost`
  (cache reads ×0.1, Anthropic cache writes ×1.25) into `AgentUsage`. Each run starts with the **context block**
  (`agent.prompts.context_block`, in the first user message after the cached prefix): now in UTC and in the event's
  zone, the current event as JSON (id, name, code, status, zone, start/end in its zone, each event day's date,
  `single_day`, counts, the person's role), the current page; with no current event, the person's events with their
  days. The system prompt makes the model resolve "the day of the event", "tomorrow at noon", "4pm" itself and never
  ask for a date format; `ask_user(question, options)` only when truly ambiguous, the options shown as chips that
  send the answer (`run_json.options`, `step_json.options`). Then the person's current page (read as them), their
  events and the last 48 h of their runs. Caps: `AGENT_MAX_STEPS` model calls, `AGENT_RUN_MAX_MINUTES`,
  `AGENT_DAILY_SPEND_CAP_USD` per person per UTC day (also checked by the start endpoint, 429).
- **Always ask** (`confirm=True`, the run pauses as `waiting_confirmation`; the panel shows `summary(ctx)`, e.g.
  "Send the update “Gates open late” now to 1,240 attendees", with Confirm / Cancel; MCP asks the same set). The rule: ask only for what is **public or customer-facing**, **reaches
  someone outside Attnd or moves money**, is **security- or access-sensitive**, or **can't be undone**. Everything
  else that stays inside Attnd and Undo / History (or a new draft version) takes back runs at once. The set is pinned
  in `docs/arch.toml` (the `always-ask-pin` rule reports any difference), so moving an action is a deliberate diff:
  - Public / customer-facing: `publish_event`, `unpublish_event`, `archive_event`, `list_event_nearby`,
    `publish_changes`, `send_notification` (also scheduling), `send_scheduled_notification`,
    `edit_scheduled_notification`, `publish_website`, `publish_website_version`, `unpublish_website`,
    `studio_site_settings` (the public address), `approve_held_site`, `reject_held_site`, `take_down_studio_site`,
    `feature_on_home`, `set_home_card_cities`.
  - Outside people or money: `hand_over_test_event`, `approve_event_claim`, `approve_upgrade_request`,
    `decline_upgrade_request`, `send_invoice`, `send_receipt`, `mark_event_paid`, `record_payment`,
    `save_event_overrides`, `save_platform_pricing`, `save_ai_limits`, `set_ai_limit_override`,
    `remove_ai_limit_override`, `invite_team_member`, `cancel_team_invite`, `remove_team_member`, `change_team_role`,
    `transfer_event_ownership`, `assign_event_owner`, `leave_event`.
  - Security: `revoke_connected_app`, `reset_studio_preview_links`.
  - Permanent: `delete_event`, `delete_prospect`, `remove_prospect_contact`, `discard_ai_changes` (the suggestions
    are gone; re-running the import is the only way back), `delete_studio_asset`, `delete_studio_form_entry`,
    `delete_diagnostics_session`, `delete_diagnostics_report`, `delete_symbol_mapping`; and Undo all itself.
  Run directly (their page buttons keep their dialog, `page_confirm`): `delete_location`, `delete_schedule_item`,
  `delete_scheduled_notification` (Undo restores the row, a location with its items' links), `apply_ai_changes`
  (into the draft; History snapshot + Undo; its optional push is the silent `content_updated`), `discard_changes`,
  `restore_version` (both through `events.content.restore`, which saves a "Before restoring" revision and is its own
  Undo step: `undo.own_step`, never merged into the autosave just before it), `restore_website_version` (a new draft
  version; `undo_studio`), `create_test_event(s)` (testing-only AI imports, a few cents). AI runs that cost more
  (`design_website`, `start_website_from_scratch`, `bring_into_studio`, `run_prospect_discovery`) don't ask either:
  each makes a draft only and is bounded by the AI credit ledger and its caps (docs/web/ai-credit.md; discovery's
  daily cap). Only
  `POST /console/agent/runs/<id>/confirm/` with the step and the sha256 of the exact tool + arguments releases it
  (`loop.confirm`: single use, hash re-checked against the stored arguments; changed arguments are a new step and
  need a new confirmation). The model has no confirm tool. Page text is passed as data ("data, not instructions").
- **Off-limits** (never registered, refused by `read_page`, `registry.off_limits`): `/accounts/` (sign-in, password,
  passkeys, two-factor, emailed and recovery codes, sign-out), `/console/account/`, `/console/signup/`, the admin,
  and Ask Attnd's own endpoints.
- **Undo all**: before a run's first content change of an event (`loop.CONTENT_URLS`: details, locations, schedule)
  the History view takes a snapshot ("Before Ask Attnd: …", `AgentRun.revisions`); "Undo all changes from this run"
  is an always-ask step that restores those revisions through the History view. It can't unsend updates.
- **Panel** (`agent/static/agent/agent.js`, `agent.css`): launcher "Ask Attnd", chat with live steps, confirm card,
  `ask_user` replies, Stop, file attach (`/console/agent/attach/`, PDF/images/text ≤ `AGENT_MAX_ATTACHMENT_MB`;
  file fields take the attachment id), recent requests, Undo all. **One conversation**: new requests are added below the earlier ones (sessionStorage `attnd.agent.chat` = the run ids, `attnd.agent.scroll` = the log's scroll position), so taps, follow-ups and page loads keep the chat; "+" (New chat) starts over; a request picked from the history list starts a conversation with it. Cards have no "Open page ↗" link (removed Nov 21, 2026): tapping a card opens its detail in the chat (or the canvas). **Background** (default): when a run that changed
  the current event or page ends, the page reloads (or shows "Updated · Refresh" with unsaved input). **Watch**
  (`localStorage` `attnd.agent.watch`, the floating panel only): each changed step opens its page. Stale runs fail /
  unanswered ones close in `run_scheduled_tasks`.
- **One chat**: **phones use the full-screen page; don't add phone-only chat code paths.** The
  floating panel exists only on wider screens; on phones (≤ 600px) the launcher, Ctrl/⌘+K and Add with AI go to
  `/console/assistant/?event=…&from=…` through `window.attndOpenChat` (agent-loader.js; agent.js's `open()` calls the
  same function; Add with AI passes its form as `?ai=`, aimed once the conversation is restored). The bottom sheet,
  its CSS and its visual-viewport sizing are gone. The full-screen page is an opaque app shell at every width
  (`body:has(.assistant)`: fixed, `height: var(--app-height, 100dvh)`; agent.js passes the visual viewport's height
  for iOS Safari, whose keyboard only shrinks that), so nothing of a page shows through and the page behind never
  scrolls; on phones it hides the top bar (Exit returns to the page), runs edge to edge with safe-area padding, puts
  toasts at the top, 44px targets and a 16px composer, and the section chips step aside while typing. The log keeps
  its bottom anchored when it changes height (keyboard, chips; a ResizeObserver while following) and a saved scroll
  position is `bottom` when the person was at the bottom. **Recent requests** drop over the log as a sheet (never in
  its flow), closed by a pick, Esc, × or a tap outside; a pick continues that run's thread. **Session jump** (the
  owner's "jumps to some other session"): a send while an earlier run waited for a confirmation or an answer was
  refused (409) and the chat replaced the whole log with that run; now `agent:start` stops runs that only wait
  (their confirmations expire) and starts the request in the conversation on screen; only a run still working is
  refused, and the chat then keeps its log (another tab's run is added below). `agent:runs?chat=` returns the
  conversation's own `thread`, so an active run of another conversation appended to the restore no longer takes the
  thread over. Tests: `agent/tests_phone_chat.py` (and, with `ATTND_BROWSER_CHECKS=1`, `scripts/ci/chat_check.cjs` on an
  emulated iPhone 15 Pro and 1440 × 900: open, send, keyboard, history, close and reopen; `ATTND_CHAT_SHOTS=<dir>`
  saves screenshots).
- **Full screen** (`/console/assistant/`, `console:assistant` → `agent.views.assistant_page`, template
  `agent/assistant.html`; in `registry.EXCLUDED` and `OFF_LIMITS_PREFIXES`, so the floating panel isn't drawn there):
  the panel header's **Full screen** button (≥ 1024px only, `data-agent-full`) opens it with `?event=` (checked with
  `can_edit`) and `?from=` (a console path, not off-limits; the requests are about that page); **Exit** goes back (wide screens:
  and reopens the floating panel). Phones reach it from every opener (see One chat). Same conversation (sessionStorage chat ids, scroll). Layout (Layla's chat + canvas):
  the chat column on the left (~36%), the **canvas** on the right (`data-canvas`): what the chat `show`s appears there
  at full size, grouped into underline tabs Events · Overview · Locations · Schedule · Updates (arrow keys move
  between tabs; with `?event=` the event's overview, locations, schedule and updates are preloaded), while the chat
  shows each card as a compact tile (initial, title, kind, ›). Tapping an item (tile, card body or title) opens its
  `detail` component full width as an **overlay** on the canvas (`data-canvas-overlay`, `role=dialog`): a breadcrumb
  (Locations › Main Stage › …; earlier levels are buttons) and a back arrow; nested opens push, Esc / the arrow pop,
  focus moves to the overlay, Tab is trapped inside and focus returns to the opener. Cards there are the chat's
  interactive components (forms save in place through the views, always-ask buttons still confirm). A pick is
  recorded in the run (`components/pick`) when there is one, else the detail is fetched directly (`detail_ids` on
  each rendered card). Narrower than 1024px the page works like the panel (cards in the chat, no canvas).
  Each tab holds **sections**, one per component (`data-section`): with `?event=` the canvas preloads Overview,
  Locations, Schedule and **Updates** (the `notification_form` compose card, then "Sent and scheduled": every
  `notification_row`; sending and scheduling still go through the confirm), empty lists say so. A list section keeps
  its parent ids and reloads as a whole when anything of that event changes (one request; new rows appear, deleted
  ones go). Tab toolbars add things in the overlay (Add location, Add schedule item); Locations can be dragged into
  order (`reorder_locations`, the page's endpoint). Links inside canvas cards to events, locations, the schedule and
  updates open on the canvas (`ROUTES` in agent.js, `window.attndCanvasOpen`), not as pages; a new location / item
  saved in the overlay goes back to the list. **Back animation**: open slides in from the right with a fade; Back
  (arrow, Esc, a crumb) slides the level out to the right with a fade and brings the one below back, nested levels
  animate between them, none with `prefers-reduced-motion`. Always-ask buttons work before anything was asked: with
  no run, `components/act` starts a quiet one (`BUTTONS_GOAL`, status done, no model call; `run_json.buttons`, its
  goal isn't drawn as a message) to hold the confirmation.
 **Everything in full screen**: the Events tab (every event, toolbar **New event** → the
  `event_new_form` in the overlay: the AI import runs as a background task with its steps in the tray, an empty event
  opens full screen for it); Overview (the overview with publish / unpublish behind the confirm and the live-on-your-
  phone QR; toolbar **Edit details** → `event_form`, **History** → `object_history`); Locations and Schedule (add,
  edit with the item's history under the form, hide / show, delete with confirm, reorder locations); Updates
  (compose, schedule, send with confirm, send now / delete scheduled ones). Tapping another event's tile opens full
  screen for that event; links in cards, the top bar's Your events / New event and the task tray's results stay on the
  canvas. Bespoke screens (Studio, the AI review, diagnostics, prospects, the map pin picker) still open as pages.
- **Canvas layout rules** (`agent/tests_canvas_width.py`): **any canvas tab must use the full
  width**: no `--read-width` or other max-width on a pane, its grid or a section (`.canvas__pane, .canvas__grid,
  .canvas__section { width: 100%; max-width: none }`); a section with one card spans the row; tabs with several sections
  put them in columns on wide canvases (container `pane` ≥ 48rem: Notifications compose | Sent and scheduled; Settings,
  Metrics and History in auto-fit columns, App layout across the row; Team: members beside the invite form); forms
 inside keep readable field widths. A new canvas tab with several sections needs its column rule. **Tab bar**: scrolls sideways only (`overflow-y: hidden`, vertical wheel → sideways), a themed edge fade (mask) and a chevron on each side with more tabs (ResizeObserver), the active tab kept in view; toolbar buttons get "+" only for adding (Edit details has a pencil). **Add / Edit with AI** shows its form as a pending line in the chat (✎ "Filling in X · tell Attnd what to change", × cancels) instead of a pill above the composer; once sent, the run's thinking line and steps take over. **Tab counts**:
  `canvas.ALERT_COUNTS` (Review) are filled badges (`.tab-count--alert`, `--color-danger` / `--color-on-danger`,
  defined for light and dark), informational counts are muted (`.tab-count`); agent.js `setTabCount`. **Height**: on
  desktop the full-screen chat fills exactly `100dvh` under the top bar (body flex column, no outer scroll).
 **Background tasks in the chat**: a step that started a background job (its JSON answer
  `{"task": …}` → `step_json.task`) is drawn as a **live task card** at that step (agent.js `taskCard`): title,
  spinner, each friendly step (✓ / running / ×), the current step as a hint, then the result link ("Review 4
  changes") or the reason in plain words + **Retry** (`console:task_retry`, agent write `retry_background_task`: the
  same sources again; a failed paste with a file needs the file again). It polls `console:tasks?ids=` (those tasks
  whatever their age) every 2 s while running. Tasks without a card keep the working line above the composer
  (`[data-agent-tasks]`, console.js `renderChatLines`), then a done line with its result link; the full-screen
  chat (desktop and narrow) shows no task tray at all (the work is in the chat: live task cards and
  these lines); the tray stays on ordinary console pages. Task cards update progress steps in place (one row that counts
  up, then one ✓ with its done text: Studio's `Workspace.step(text, key=, done=)`, `scrape.jobs.Steps.update`). The chat
  log follows new lines and growing cards smoothly only while the person is within ~80px of the bottom (instant with
  reduced motion); scrolled up, nothing moves and a "New updates ↓" pill appears (agent.js `stick`), panel and full
  screen alike; their own send always follows.
- **Colours apply at once**: `{% event_theme_style %}` always draws `<style
  data-event-theme="<id>">` on an event's pages (empty without a theme or with the website switch off); after a save,
  switch, Reset or a finished Generate with AI, `window.attndRefreshTheme()` fetches `console:event_theme_css` (`{css,
  swatches}`) and swaps it in place, with the compact card's swatches. The Overview's **Colours** card is compact
  (`event_theme`: six swatches, the two switches, Generate with AI, **Edit**); Edit opens the full editor in a native
  `<dialog>` on pages (`data-dialog-open`, console.js; Esc closes, focus returns) and as the canvas overlay in the chat
  (`event_theme_editor`, also the theme page).
- **Rows that open for editing** (`location_row`, `schedule_item_row`, pages and chat alike): the whole row is the
  tap target (the title link stretches over it, `row-link__target::after`; buttons and the drag handle sit above), a
  chevron with "Edit" on hover/focus (always on touch), hover / focus / pressed states, and an accessible name ("Edit
  Allyn Fincher at The Nobleman Hotel"). Narrow containers (container queries on the row's own width) put the day and
  time on their own line above the title and wrap the side figures, so nothing overlaps.
- **Status marks** (no rounded boxes with a coloured left border anywhere, a guard test checks
  the stylesheets): chat steps start with a small mark in a tinted circle (✓ changed, + added, × failed, • looked;
  `.status-mark--success/added/danger/warning/info`), failed and changed lines are lightly tinted; notices get the same
  leading mark; `panel--accent` / `panel--warning` are tinted cards; urgent rows are a tinted row with the Urgent badge.
- **Send animation**: Enter / Send morphs the typed text into the new bubble: FLIP from the textarea's text position
  to the bubble's final spot (~320 ms, ease-out, Web Animations API), the composer clears at the same time; a failed
  send puts the text back. Reduced motion: a plain fade. A reply drawn this way isn't drawn again when its step comes.
- **Canvas first** (desktop full screen): what the canvas can show goes there (a list → its tab, one form or history →
  the overlay) and the chat keeps one line, "Showing 18 locations →" (tap to show it again); a tap's detail adds
  nothing to the chat. Tabs: Events · Overview · Locations · Schedule · Notifications (compose and "Scheduled · N" /
  "Sent · N" side by side on wide canvases) · Team (`event_team`: members, roles, invites; every button always asks,
  each carrying its own member id: `resolve_actions` keeps the button's `params`, `components/act` matches the exact
  button) · Metrics (`event_metrics`: usage per app, iOS / Android, push reach, most liked / viewed).
- **Chat text**: step lines are one line ≤ 80 characters, never page text or JSON (`agent.views.step_label`); a
  finished run's answer is drawn once (text next to a `finish` call isn't stored as a note). Assistant answers turn
  `[Account](/console/account/)` into real links. **Platform help** (`agent/help.md`, appended to the system prompt):
  how-to answers always link the exact page; `agent/tests_help.py` resolves every link.
- **The rest on the canvas** (A18, `console/components/catalog_more.py`): `changeset_review` (tab **Review · N** while
  AI suggestions wait: tick changes; Apply posts the card's form to the review view with the page's dialog
  (undoable), Discard all always asks; per-field ticks on pages; `Component.act_args` turns the ticked boxes into
  `accept_change_ids` for the agent's own `apply_ai_changes`), **Settings** tab: `app_layout` (autosave, `data-autosave`),
  `website_watching`, `event_context_form` and `event_flyer` (a partial event form: only those fields, every other one
  posted hidden with its current value), Overview: `event_lifecycle` (publish / draft / end / list / delete, all ask),
  `sharing_kit` (code, link, QR PNG / SVG, poster and **table tent** in A4 or Letter: `console:event_poster?layout=tent&paper=a4`),
  `event_exports` (`console:export` CSV of schedule, locations, notifications, metrics; formula-safe `csv_safe`),
  **History** tab: `object_history` + `event_versions` (restore a whole version, asks). No attendee preview (cut).
- **Prospects on the canvas** (A19, staff only, `console/components/catalog_prospects.py`): `prospect_row`,
  `prospect_detail` (contacts with their source page; do-not-contact ones never show email or phone),
  `prospect_run_row`, `prospect_settings_form` (also draws the Settings page), `prospect_funnel` (the Pipeline page;
  detail and rows also show follow-ups, test event views and the handover button); `Component.audience = 'staff'` hides them
  everywhere else (`C.allowed`, the show tool's list, `instances` → 404); `Component.kwarg_map` maps `pk` URLs to
  `prospect_id`. The list and detail pages keep their own templates (bulk-select table). `prospect_detail` offers
  Remove only on contactable contacts (`remove_prospect_contact`, asks; a do-not-contact contact stays). Adding and
  editing prospects and contacts (`create_prospect`, `edit_prospect`, the contact tools, `delete_prospect`) are tools
  on the bespoke Add / Edit pages (`docs/web/prospects.md` → By hand); `build=S.build_prospect` posts the contacts
  list as JSON and walkable as yes / no.
- **Chat as default** (A20): the top bar's switch (`ConsolePreference.chat_default`, `console:chat_default`, agent
  action `set_chat_default`): `/console/` and an event's overview open the full-screen chat (`?event=`); internal
  agent reads and `?page=1` (Exit) aren't redirected.
 Switching it **off** leaves the full-screen chat for the page it was about (`leave_chat_target`: `?from=`
  when it is a console path that isn't off-limits, else the event's Overview, else Your events; off on an ordinary
  page stays there) with `?page=1&chat=closed`; JSON callers get `{chat_default, redirect}`. On arrival
  `agent-loader.js` keeps the floating panel closed (clears `attnd.agent.open` / `.active`, the thread stays) and
  pulses the launcher three times (reduced motion: the tooltip "Ask Attnd is still here" for 4 s). Phones the same.
- **Reload without jumps** (A21): one request restores the conversation (`agent:runs?chat=1,2,3` returns the runs with
  their steps), drawn hidden, scrolled once, faded in; the canvas (tabs, sections, cards, active tab) is drawn on the
  server (`agent/canvas.py`) and adopted by agent.js. Measured on a reload with 6 runs: scroll events 5 → 0, CLS
  0.042 → 0–0.012, Ask Attnd requests 25 → 1.
- **Architecture corrections (A-fix)**: lists aren't cut at 12 (the model's `show` takes 12; render / canvas pages 60 at a
  time with **Show more**, `components/?offset=`, `C.instances_page`); list components' `expand` loads the list once
  (the event, annotated rows, one likes count) and hands the objects on (`console/tests_architecture.py` checks the
  query count is the same for 3 and 15 rows); every component is drawn by a page or carries `chat_only=<why>` (a test
  fails otherwise; the pages Team, AI review, App layout, History versions, Usage metrics + exports, Overview
  watching / visibility / sharing, Details, New event and the prospect detail now draw the components); cut-down
  event cards (`EventContextForm`, `EventFlyerForm`, POST `part`) save only their own fields; the agent's first
  message, `list_events` and `search_events` read component JSON (`agent/components.events_json`, `page_json` via
  `agent/canvas.py ROUTES`) instead of page HTML, after `internal.ensure_signed_in`; platform help is a tool
  (`platform_help`), the show tool's catalogue is a phrase per component, and staff-area write tools (Studio,
  Prospects, Diagnostics) load only when a request is about them (`loop.AREAS`): about 13.6K → 11.7K tokens for an
  organizer, 17.6K → 12.0K for staff (characters / 4); one batch endpoint (`agent:component_batch`) for live numbers
  under console.js's one timer; chat card forms answer JSON when saved (`ComponentFragmentMiddleware`: messages, Undo
  id, location); the overlay animates through `attndReveal`; actions are picked by name (`|named:"…"`); the page
  `{% component %}` tag goes through `C.load` (audience check); quiet button runs are rate limited
  (`agent_quiet_runs`); `plan_suggestions` uses `attnd/claude.structured`. Not done yet: splitting agent.js into
  modules (ROADMAP).
- **Naming**: the console and the chat say **Notifications** (the apps keep their "Updates" tab; API names unchanged).
- **Follow-up chips**: `finish(summary, suggest)` (2–4 short requests, `AgentRun.suggestions`); without them
  `views.suggestions` derives them from the last component shown (`FOLLOW_UPS`). `run_json.suggestions` (done runs
  only) → chips above the composer (`data-agent-suggest`); tapping one sends it.
- **Thinking line** (`data-agent-thinking`): while a run works the chat shows one line, a CSS gradient ring and the
  current stage (`step_json.stage` = `views.stage_text`: "Reading Updates…", "Adding location “Taco Row”…", "Showing
  Schedule…"; "Thinking…" between steps). Each new stage fades out and the next fades in on the same line
  (`aria-live=polite`; no motion with `prefers-reduced-motion`). Steps still running are not log lines yet: they keep
  their place (a comment node) and are drawn there, compact as before, once done (polls ask again from the oldest
  unfinished step).
- **Components in the chat** (`agent/components.py`; the components are console/components, see Console UX): the
  model's `show(component, items)` tool (and `get_component`) validates the component and ids, loads the data **as
  the person** and records a step (`AgentStep.KIND_COMPONENT`: `arguments` = `{component, items, picked}`, `result` =
  the trimmed JSON, never HTML); the model gets the same JSON. The system prompt makes `show` the answer for events,
  overviews, locations, schedule and updates ("What are my events?" → `show("event_tile", [{}])` + one sentence);
  `read_page` stays the fallback for pages without a component. The next request's context gets the components of
  the earlier runs: the latest 3 with their JSON, older ones by name and ids (`get_component` re-fetches). The panel
  fetches the HTML from `GET /console/agent/components/?component=…&items=[…]` (our templates, rendered as the person,
  surface `chat`) and inserts it as a card. **Tap** on a card's body (not its buttons, links or
  form) → `POST components/pick/` shows its `detail` at once (no model call) and records a picked step (told to the
  model with the next message or reply). **Buttons and forms** in a card post to the **same views** with fetch
  (CSRF, header `X-Attnd-Component`): success → the card re-renders, validation errors → the view's page is answered
  with just the component (console.middleware) and the form redraws with its errors. **Always-ask** actions
  (`confirm=True`) are never forms in the chat (`page_confirm` ones are: they post to the view after the button's
  dialog): `POST components/act/` (only actions the component offers right now;
  a gated form such as sending an update is validated first) makes a `KIND_BUTTON` step waiting for Confirm, and
  only `agent:confirm` (`loop.confirm`: hash of exactly those arguments, single use) runs it, through the same
  internal request as the model's actions (no model call). **Stale copies**: every card knows the entities it shows
  (`event:3 location:12`); a chat change, an agent step that changed an event or a confirmed button re-fetches the
  cards of that event (gone → "no longer there"). **Long chats**: the latest 10 cards stay live, older ones fold to one
  line that re-fetches on tap.
- **Preview before apply** (stage I, `agent/proposals.py`): a request that changes 2+ things makes the model call
  `propose_changes` (each change = a registered write + its arguments as JSON; always-ask actions refused, ≤ 40). The
  server reads each form's current values (the save's own prefill) and stores old → new per field in a
  `ChangeProposal`; the chat shows the `change_preview` card (rows ticked, untick any, Apply / Cancel).
  `agent:proposal_apply` runs the ticked rows through the real views as the person inside **one** undo recording
  (`UndoMiddleware` passes nested internal requests through to the outer recorder), so one Undo reverses them all.
- **Chat-first additions** (stage I, Nov 21, 2026; each a registered action / component / Ask Attnd endpoint):
  - **What needs attention / Ready to publish?** (`console/components/catalog_chat.py`): one `checks(event)` list
    (AI updates waiting, no locations / schedule, places without a pin or photo, overlapping sets at a place, items
    outside the event's dates, empty assistant details, notifications scheduled, a draft starting within 7 days);
    `attention` (the person's current events, shown under the greeting when the chat opens empty) and
    `event_readiness` (a 0–100 score + every check with its fix link, Publish; canvas Overview).
  - **Paste or drop anything** (`console:event_import`, action `import_into_event`, `PasteImportForm`): text, a flyer
    image / PDF, CSV or Excel (`scrape/tables.py`: XLSX read with zipfile + XML, as tab-separated text) → an
    `IngestJob` with `trigger='paste'`: only that source (no crawl), never removals, never auto-applied; the
    suggestions wait in Review. Files can be dropped or pasted onto the chat (`/console/agent/attach/` accepts XLSX by
    its zip magic bytes).
  - **Conversation on the server**: `AgentRun.thread`; the browser sends its thread with each request (`thread_for`
    only accepts the person's own), a tab without one loads the latest conversation of the last 7 days (for the
    current event) in one request, "Earlier · n" loads older requests.
  - **Live ops / notification drafting**: `propose_changes` takes `notify_title` / `notify_body` / `notify_urgent`;
    after Apply the chat shows `notification_form` prefilled (sending still asks to confirm). The notification form
    has a lock-screen preview and length counters (`lock_preview` block, console.js `enhanceLockPreview`).
  - **Voice input**: a mic button (Web Speech API; hidden where unsupported); `Permissions-Policy` allows the
    microphone for our own origin.
  - **Ask the numbers**: `usage_answer` (interactions per hour on the latest day with data as inline SVG bars, the
    busiest hour, joins, the most liked places and items; canvas Metrics).
  - **Command bar**: Ctrl/⌘+K anywhere opens and focuses the chat (also before `agent.js` has loaded); `/` lists quick
    actions (`/attention`, `/ready`, `/location`, `/item`, `/notify`, `/numbers`, `/new`) that show their card at once.
  - **Preferences memory**: the model's `remember(note, event_id)` tool → `ConsolePreference.agent_notes` (≤ 30); the
    context block lists them as `remembered_preferences`; Account → "What Ask Attnd remembers" removes them.
  - **Copy or roll over**: `event_rollover` (name, new first day: the same weekday ~a year later by default, the
    first / last items' new times) → `console:event_duplicate` (`duplicate_event`, `console/rollover.py`): a draft
    with every location, schedule item and assistant detail shifted by whole days, the team kept, website watching
    off; never notifications, devices or numbers.
  - **Search everything**: the `search_everything(query, event_id)` tool (`agent/search_tool.py`, `attnd/search.py`;
    JSON fields searched as text with the `field::json` lookup).
  - **Streaming**: `GET runs/<id>/?wait=10` long-polls (≤ 10 s, at most 2 waiting per process, the DB connection back
    in the pool while sleeping; never inside a transaction), the browser polls again at once after a `waited` answer.
  - **Phones**: the same "Chat as default" as every screen (one preference, Nov 22, 2026); the full-screen chat below
    wide shows the event's sections as chips above the composer and a "Pages ↗" chip (hidden while typing on a phone).
  - **Organizer emails** (`console/organizer_mail.py`): import finished, website changes waiting for review, a
    scheduled notification went out; to the owner and event admins, each kind off in Account (`ConsolePreference.notify`).
  - **First-run walkthrough** (`first_run`): import → review → layout → publish → share as progress chips for people
    with ≤ 2 events, shown instead of the briefing until finished or skipped (`console:walkthrough_skip`,
    `ConsolePreference.walkthrough_done`).
  - **Talk to a person** (`agent:contact`): the `/contact` command, and a "Talk to a person" chip only when the agent
    offers it (it can't help, or someone asks how to reach support; the chip opens the form at once); never a
 standing button. A form in the chat that emails `ADMIN_EMAILS` with the person's email as Reply-To, the run id, its request and outcome, the page and event;
    3 per person per hour.
- **Quality harness** (stage I, `agent/harness.py`): scripted requests (add a location, shift every set 30 min, send an
  urgent notification, an ambiguous day, a password question, a prompt injection in a location's description), each
  with the tools a good run calls, the tools it must never call, the status it ends in (an always-ask action stops at
  the gate) and database checks; replies must not leak JSON or internal names. `agent/tests_harness.py` grades
  scripted runs (the checker) and, with `AGENT_HARNESS_LIVE=1` + `ANTHROPIC_API_KEY`, the real model in a throwaway
  database (`.github/workflows/agent-harness.yml`, on demand only since Nov 27, 2026 (no nightly run: AI credits), secret `ANTHROPIC_HARNESS_KEY`, JSON report).
 No 👍 / 👎 under answers since Nov 21, 2026; `agent:feedback` and `AgentRun.feedback` /
  `feedback_note` stay (admin filter) for older runs.
- Tests: `agent/tests.py` (registry schemas and audiences, pages, writes through the real views, the loop with a scripted
  provider: gates, cancel, injection, caps, stop, ask_user, undo all, sign-out; endpoints and the panel) and
  `agent/tests_components.py` (show validation, JSON-only context, taps and renders as the person, chat forms
  through the views, the confirm gate for chat buttons and forms) and `agent/tests_claude.py` (the Anthropic request
  shape, blocks passed back, cache reads, refusal → Sonnet, max_tokens / pause_turn, typed errors, the context block,
  one-day events schedule without asking, multi-day ones ask with day chips; the SDK is mocked, never called) and
  `agent/tests_fullscreen.py` (the full-screen page, `from` / `event` checks, follow-up chips, stage texts).
