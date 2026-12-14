---
kind: reference
summary: OAuth, grants, the /mcp endpoint, which tools are offered, MCP Apps cards.
read-when: changing MCP tools, OAuth or the MCP cards
owns:
  - "mcp_server/**"
---
# MCP server

## MCP server (staff; `mcp_server/`, docs/web/mcp-design.md)

Claude (web, Desktop, mobile, Cowork, Claude Code) and other assistants run Attnd's tools as a staff member over
MCP. Dev (`https://dev.attnd.app/mcp`) and production (`https://attnd.app/mcp`; `MCP_ENABLED=1` on both, owner
Nov 26, 2026: production serves it once `mcp_server/` is merged to main) are separate servers with separate clients, tokens and data; everything derives from `SITE_URL`.
- **Layers (no duplicated logic)**: the chat and MCP are parallel entry points over the same pieces. The tool list is
  generated from the capabilities ([capabilities](capabilities.md)): `service.tools(user)` = the
  **core** capabilities the person may list (`exposure='core'`: the harness reads, the everyday
  event, sales and business tools, the named card sets, `show_component`, the app-only `card_action`), then the four
  **gateway** tools; every other capability is **catalog** (the default) and reached through the gateway, or off with
  a reason (the chat-only harness tools, `get_component`). Every MCP call runs through the chat's own dispatcher
  (`service.dispatch` → `agent.tools.run_tool` → `agent.loop._call` → `agent/internal.py` → the real views), as an Ask
  Attnd run with `source='mcp'` (left out of the chat's own requests; its call is in the session history below). A
  new capability is on MCP with nothing else to do (through the gateway); making it a tool of its own is
  `exposure='core'`, within the core budget (60 tools, 25K tokens; the `capability-exposure` rule). The protocol
  layer (`mcp_server/server.py`) only translates between the SDK's types and `mcp_server/service.py` (plain sync
  Django). `tools/list` is the core tools only, but **tool names stay stable**: any capability the person may use
  (core or catalog, not off) is called by its own name with its own arguments, and a catalog one runs exactly as
  through `run_read` / `run_action` (the same `service.dispatch`, permission check and gate; a write needs no
  `describe_action` first, the name being explicit), so a client's per-tool "Always allow" and Duet's saved names keep
  working after a tool leaves the list. Its `McpCall` row is a call of its own (no `gateway`). An off capability, or
  one the person may not use, answers "Unknown tool" (find_actions lists what they can run). The server
  instructions say every name from `find_actions` can be called directly.
- **Gateway** (`mcp_server/gateway.py`): `find_actions(query, area?)` (the person's
  capabilities by words, at most 12, with each one's area, kind, whether Attnd asks first and how to run it; an
  empty query lists the areas), `describe_action(name)` (its arguments as JSON Schema, help, whether it asks or needs
  a recent sign-in, its example and the cards that offer it), `run_read(name, args)` (any read: `page:<name>` pages
  with their URL ids and query parameters, `show:<name>` cards with their ids or `items`, function reads, card sets;
  annotated read-only, so a host can always allow it; a write is refused) and `run_action(name, args)` (a write;
  not marked destructive: Attnd's own gate asks for always-ask ones, exactly as when called directly, the approval
  prompt or the link). `run_action` on a catalog write that wasn't described in this MCP session answers with its
  schema instead (`status: describe_first`) and runs on the next call (kept for the gateway only: a name found by
  search is a guess at its arguments; a direct call by name skips it). Names are the capability names, so the
  prefixes `page:` and `show:` work as listed. Its `McpCall` row names the capability (`tool`) and the gateway tool
  (`gateway`); find and describe count as reads. **Data reads**: pages that declare `data=` return data, not page
  text: CSV exports as rows (`event_export`, `customers_export`, `ai_calls_export`, `prospects_export`, up to 500
  rows with `truncated`), JSON (`event_phones`), JSON lines (`diagnostics_session_export`), the join and preview QR
  codes as MCP image content (`event_qr_code`, `event_preview_qr_code`: a PNG the client shows, plus its URL) and the
  poster as a link (`event_poster`, opened signed in). **What to promote**: `gateway_usage` (platform staff, through
  `run_read`) and `uv run python manage.py gateway_report [--month YYYY-MM] [--json]` list the month's most-run
  gateway capabilities with their people, errors and approvals waited for. Tests: `mcp_server/tests_gateway.py`
  (`mcp_server/testing.py` calls a capability the way a client would, by its tool or through the gateway).
- **Sessions and history** (Dec 2, 2026; `agent/mcp_history.py`, models `agent.McpSession` / `agent.McpCall`):
  Attnd sees only tool calls and their results over MCP, never the conversation in the client, so this is "what
  Claude did in Attnd", not a transcript. `service.call` records **every** call, reads included (business tools,
  `list_prospects`, cards and refused or unknown tools too): one light `McpCall` (tool; read or write = a registry
  write offered over MCP, as in the annotations; a short argument summary; outcome `ok` / `error` / `waiting` /
  `approved_chat` / `approved_link` / `declined`; result count when the result has one, result size in characters,
  duration, event; the write's `AgentRun` and the waiting step when there is one) in the connection's
  `McpSession` (grant id, person, client name, started / last call, calls, changes, errors, events touched). A call
  joins the grant's latest session when that session's last call was less than 30 minutes before it
  (`SESSION_GAP`), else it starts a new one; each grant has its own sessions. Cost per call: one select, one update
  or insert, one insert, in a savepoint; a failure is logged (`error.caught`, warning) and never fails the call.
  **The summary** (`summarize`) keeps ids (`*_id`, `*_ids`), numbers and booleans, and the text of a few naming keys
  (`q`, `query`, `name`, `title`, `component`, `status`, … ≤ 60 characters, email addresses masked); keys that look
  like credentials (`token`, `secret`, `password`, `key`, `auth`, `session`, `hash`, …) are dropped, and any other
  string (descriptions, bodies, emails, notes) appears only as a field name (`fields: address, email`). Writes keep
  their full Ask Attnd run as before (steps, History / Undo). **Approval**: a waiting call is `waiting`; `settle`
  marks it `approved_chat` / `approved_link` / `declined` by the path that answered (the chat's approval prompt or the
  confirm page); a dismissed prompt leaves it waiting, and one that expired shows as expired. **Retention**:
  a session goes `CHAT_HISTORY_DAYS` (90) days after its last call with its calls, and the run
  of a write with it once no kept call points at it (`agent/retention.py`, run by `run_scheduled_tasks`; the same
  purge as the chat's history, [`ask-attnd-chat.md`](ask-attnd-chat.md) → How long the history is kept), and with the
  account (cascade). The pages say so ("Kept for 90 days; …", the `history_kept` tag). **Shown** in the chat's history ("Claude
  (MCP)", [`ask-attnd-chat.md`](ask-attnd-chat.md)) for the person's own sessions and on Platform → Connected apps
  ([`platform-and-billing.md`](platform-and-billing.md)). The chat learns whether the person has an active connection
  through `agent/hooks.py` (`has_mcp_connection`, provided by `mcp_server/apps.py`). Tests:
  `mcp_server/tests_history.py`.
- **OAuth** (django-oauth-toolkit, `OAUTH2_PROVIDER` in settings): authorization code + PKCE S256 only, Client ID
  Metadata Documents from `MCP_CIMD_HOSTS` (claude.ai, claude.com; no open registration), Claude's callback
  `https://claude.ai/api/mcp/auth_callback` and Claude Code's loopback on any port, `resource` = `MCP_RESOURCE_URL`
  only (RFC 8707), every RFC 9700 flag on (tokens stored as checksums, `iss` in the redirect). Access tokens 1 h;
  refresh tokens rotate on every use with reuse protection (30 s grace) and expire after `MCP_GRANT_IDLE_DAYS` idle.
  Endpoints: `/oauth/authorize/` (consent, staff only, 404 for others), `/oauth/token/` (rate limited),
  `/oauth/revoke/`, `/.well-known/oauth-authorization-server`, `/.well-known/oauth-protected-resource[/mcp]`.
- **Grants** (`McpGrant`, `mcp_server/grants.py`): the code exchange (`oauth.Validator._create_refresh_token`) starts
  one per connection with **its own Django session** signed in as the person (two-factor done when the consent's
  session was, which staff's always is: see mcp-design.md → Two-factor; no recent sign-in),
 so it outlives the browser (connect once). Checked on every call and refresh: active, `mcp_server.use_mcp`
  (Staff role), the session still theirs (a password change or sign-out everywhere ends it), younger than
  `MCP_GRANT_MAX_DAYS`; otherwise revoked. Platform admins have `mcp_server.manage_mcp` (everyone's connections).
- **Standing rule**: anything the chat (Duet / MCP) can't do without opening the platform UI is
  a gap: add it to the MCP server.
- **`/mcp`** (`attnd/asgi.py` → `mcp_server.server.Router`, before Django's middleware; not served under WSGI): auth
  first (401 + `WWW-Authenticate: Bearer resource_metadata=…, scope="mcp"`), then the SDK's stateless Streamable HTTP
  handler with JSON responses (every protocol version the SDK serves), host / origin checks, Django work in worker
  threads that give their connection back. The person reaches the handlers through a context variable and the ASGI
  scope. One exception: a handshake-era client (≤ 2025-11-25) whose `initialize` declares `elicitation` gets a
  **stateful session with SSE responses** (a second SDK manager, sessions in this process's memory, each tied to the
  grant that opened it) so the server can ask it something mid-call; its later requests carry `Mcp-Session-Id`.
- **Always-ask actions** never run on the model's say-so. They are exactly Ask Attnd's always-ask set (registry
  `ask='always'`, listed and pinned in docs/web/ask-attnd.md → Always ask; the same over MCP and in the chat): public
  or customer-facing changes, anything reaching an outside person or moving money, access / security, permanent
  deletes. Everything else (edits, undoable deletes of places, schedule items and scheduled notifications, applying AI
  suggestions, restoring a version, test events, prospects and contacts, follow-ups) runs at once and returns its
  result. For an always-ask action the call makes a waiting step (as before), then:
  - **Approval in the chat** (MCP elicitation, form mode) when the client declared `elicitation`
    (`form`, or a bare `{}`): the prompt is the confirm page's summary ("… wants Attnd to do this as you") and one
    boolean `confirm` field (default false: only a ticked box runs it, so a client that auto-accepts defaults approves nothing). 2026-07-28 clients get an `InputRequiredResult`
    (`inputRequests.attnd_confirm` + a signed `requestState` naming the step, the grant and the tool, 1 h) and retry
    with the answer; stateless, any dyno. Handshake clients in a stateful session get `elicitation/create` on the
    call's SSE stream and have 45 s (Heroku cuts a silent response at 55 s). **accept** with `confirm` true runs it
    through `service.settle` (the confirm page's own path: `agent.loop.confirm` → the registry action, History /
    Undo, the step marked done, the run done) as the grant's session, and returns the real result; **decline** (or
    `confirm` false) cancels the step ("Not done: declined in chat"); **cancel** (dismissed) leaves the link valid and
    returns it. A retry is checked against the signed state, this connection, the tool and the same arguments; a
    used step only reports what happened. Actions that need a recent sign-in (`reauth=True`, `gate.needs_reauth`) always use the link.
  - **The link** otherwise (no capability, a stateless handshake call that can't send requests, a timeout or any
    error), unchanged: `/console/mcp/confirm/<step>/`, where the person confirms or cancels in the browser (the same
    `settle`, as the browser's session, so guarded actions get their recent sign-in there).
  - The answer comes only from the client's prompt (an `ElicitResult`), never from tool arguments: no tool or
    argument approves, and the confirm URL is EXCLUDED from the runner (`ApprovalInChatTests`). Each answer logs
    `server.mcp.confirm` (`path` chat / link, `outcome` why).
  - **Caveat**: handshake-era sessions live in one process. Dev and production run one web dyno with one worker, so
    that holds; with more processes a session's requests could reach another one (the SDK answers 404, the client
    starts a new session, and a prompt whose answer lands elsewhere times out into the link). 2026-07-28 clients
    have no such limit. A restart ends the sessions the same way.
- **MCP Apps**: `show_event_overview` (event_id) and `show_component` (any chat component the person may see, e.g.
  `event_tile`, `location_row`; ≤ 12 id sets) return the component's JSON as text and its HTML (the same template;
  a test event whose import couldn't read its site carries that line in its status line, `import_unread`, and one still on the prospect's guessed dates "Dates not announced yet (estimated)", `import_dates`)
  for the `ui://attnd/card.html` app (`text/html;profile=mcp-app`, console.css inline; the old
  `ui://attnd/event-overview.html` still reads; links open through the host in a new tab, except links to a page a
  component draws, which open that card in place; buttons and forms work where the host can call tools, below).
  `mcp_server/cards.py` makes the HTML work in the client's sandboxed iframe (no cookies, no Attnd origin, Nov 25,
  2026): the event's time zone is active while loading and drawing, the join / preview QR codes are inline `data:`
  PNGs, every address is absolute (`SITE_URL`), and the event map is a static SVG of OpenStreetMap tiles with the
  pins; the resource's `_meta.ui.csp.resourceDomains` lists the image hosts. The server advertises
  `io.modelcontextprotocol/ui`.
- **Cards that work** (Dec 10, 2026; `mcp_server/card_tool.py`, `agent/card_actions.py`): every card's buttons and
  forms work in the client, with no per-component wiring, through the **MCP Apps host bridge** (spec 2026-01-26:
  the app sends `tools/call` over postMessage and the host proxies it to this server as the connection; Claude runs a
  view's own server tools without a prompt of its own). Each card is wrapped (`cards.wrap`: `.attnd-card` with
  `data-component`, `data-ids` and `data-card`, a reference signed for this grant, 24 h, `cards.card_ref`; not a
  credential: the call still needs the OAuth token). The app inlines the chat's own binding
  (`agent/static/agent/card-actions.js`) and, only when `ui/initialize` answers `hostCapabilities.serverTools`, shows
  the cards' `[data-component-act]` buttons and `form[data-component-form]` forms (page-only controls stay hidden;
  without the capability the card stays read only, as before) and calls **`card_action`** (`card`, plus `action` +
  `params` for an always-ask button or gated form, or `url` + `fields` for a form). The tool is app-only
  (`_meta.ui.visibility: ["app"]`, never in the model's list) and annotated as a write. The server loads the
  component again as the person (`card_actions.offered`, the same mapping as the chat's `components/act`): only an
  address or button the card draws now, resolved to its registry write and offered by that component (the registry's
  `offered_by`: its `actions` and `renders`; any write the person may run, whatever its MCP tier: the person tapped
  it in Attnd's own card). **Always-ask** (`ask='always'`, or a form whose submit
  always asks) → a waiting step and the confirmation link only (no approval prompt: the host hands the result to the
  card, not to the person); the card shows "Confirm in Attnd". **Everything else** posts the form to its view as the
  person through the grant's session (`agent.internal.request` with `X-Attnd-Component`), so the view's checks,
  validation, History and Undo apply; the card is drawn again from the result (form errors in place, a deleted row
  says so), a link the view answers (Stripe Checkout for Pay now, the billing portal) opens through `ui/open-link`, a
  sensitive action asks for "Confirm it's you" in the browser, and the app tells the model what happened
  (`ui/update-model-context`). A page's own "are you sure" (`data-confirm`, undoable deletes) is a second tap. The
  call is recorded under the action's name as a write (waiting until confirmed). **No token fallback**: every host
  that renders these cards (Claude on the web, Desktop and mobile) proxies tool calls; one that can't gets the
  read-only card with "Open in the Attnd console", so no credential ever goes into the HTML. **The location form's
  map** is the console's OpenStreetMap map (`console/static/console/pin-map.js`, inlined beside `card-actions.js`):
  the app draws it (`attndPinMap`) once a form is in the page (first draw, an opened card, a card drawn again after a
  save), so it has its size; a tap sets the latitude / longitude fields the form saves, and its zoom and other-pin
  buttons stay visible among the page-only buttons the app hides. No CSP change: the tile host was already in
  `resourceDomains`, and Google's map (`maps.js`, a script host and a browser key) never runs in the iframe. Where
  tiles still can't load, the map says so with a short note (never an empty box). Before Dec 11, 2026 the app
  inlined no map script, so the form's map was an empty grey box. Tests: `mcp_server/tests_cards.py`.
- **Links in cards** (`console.components` → Links in cards, `card-actions.js`): a link in a card to
  a console page a component draws opens that component's card **inside the card it came from**, with **← Back**,
  instead of the website: a location or schedule item opens its edit form (`location_form`, `schedule_item_form`), Review and an AI
  change the review with Apply / Discard (`changeset_review`), Usage `event_metrics`, "1 without a pin" the locations
  (`location_row`), the colours' Edit `event_theme_editor`. Nothing per link: the components' own `page` (and
  `opens`, below) give the table, and the chat rendering marks those links (`data-card-open`, `data-card-ids`). The
  app opens one by calling **`show_component`** through the host (a read: loaded as the person, so only what they may
  see; the new card is wrapped with its own reference like any card), and its buttons and forms then go through
  `card_action` as above (the same 409 for writes it doesn't offer, the same always-ask gate: Publish still asks;
  saves are drafts until Publish; History and Undo as before). A marked link never sends the person to the website by
  itself: if the call fails, or the host can't call tools (no `serverTools`), the card stays and says so with an
  explicit **Open in console** link (their tap opens it through `ui/open-link`). The handshake names the app with
  `appInfo` (spec 2026-01-26); until Dec 11, 2026 it said `clientInfo`, a host that validates `ui/initialize` (as
  ext-apps' AppBridge does) answered with an error, and every card stayed read only.
  **How it looks**: like the website chat's working cards, plainly still the same card. The
  website chat's own card stack (`attndCardActions.stack`, one push / back stack for both surfaces): a frame with a
  bar with **← Back**, and the opened card as a nested panel under it. The item's name shows **once**: a form opened
  that way is the chat's **working card** (icon, "Editing Food Truck Alley", the Editing pill, the Save row as its
  footer; the collapse toggle and summary line are the chat's and stay hidden here), whose header names it, so the
  bar holds only ← Back and the frame is labelled by that header (`aria-labelledby`); any other opened card gets the
  name in the bar (`show_component`'s `title`: the item's `name`, or a form's `title`). A card opened from an opened card is one more level in the same frame; Back goes up one level,
  then puts the card back. The panel slides in (~220 ms) and back on Back, none with `prefers-reduced-motion`. The
  styles are the console bundle's (`console.css` → Cards in a chat, `motion.css`), which the app already inlines:
  the template adds no card styles of its own. The app reports the body's height to the host (`size-changed`), so the
  frame shrinks again after Back. Screenshots with a stub host: a cross-origin iframe whose parent answers
  `ui/initialize` with `serverTools` and `tools/call` `show_component` with a dumped result.
  **Website-only** stay links: links that say `target` / `download` (the Poster, the QR download), file addresses
  (CSV, PDF, PNG), `PAGE_ONLY` pages (the Studio editor, the poster), join links and anything no component draws.
  **Reconnecting**: not needed. No tool or resource changed shape (`show_component` was already listed; the app is
  the same `ui://attnd/card.html`, read through `resources/read` and drawn per call); a deploy restarts the dynos, so
  the server's cached copy of the app HTML (`overview_app_html`) is fresh. A card already drawn in an older reply keeps
  the HTML it was drawn with: ask Claude to show the overview again. Tests: `mcp_server.tests_cards.InCardLinkTests`,
  `console.tests_components.LinksInCardsTests`.
- **Annotations** (`service.annotate`): every read tool says `readOnlyHint: true` (and not destructive, idempotent, closed world), so clients allow reads by default (Claude: "Always allow") and ask only about writes. Hints come from the capabilities (`agent/capabilities.py`): writes are the registry's core actions, `card_action` and `run_action` (never destructive: the gate asks): `readOnlyHint: false`, `destructiveHint` = `ask='always'`, `idempotentHint` = the action's `idempotent` (default: a set-a-value name, `IDEMPOTENT_PREFIXES` in agent/registry.py; never creates or sends). History names MCP changes `mcp` (the model) and `mcp_card` (a card's button). Claude reads the hints when the connector is added or reconnected. Tests: `mcp_server.tests.AnnotationTests`.
- **Tools**: editing (`edit_event`: name, description, start / end, time zone, address with the map pin looked up
  for a new address unless different coordinates are given (the old pin sent back counts as none),
  `geocode_event_address` (`event_id`: the current address looked up again, the pin moved, the place found or "not
  found" reported; History / Undo, no confirmation), flyer, colours, assistant details; History / Undo, no confirmation;
  `add_location`, `edit_location`, `add_schedule_item`, `edit_schedule_item`
  with performers / prices / links in the item's details, hide / show, `fill_in_details` (optional `source_url`, `source_text`; a test event
  falls back to its prospect's details), `find_music_links`), and
  `send_notification`, `edit_scheduled_notification`, `publish_changes`, `publish_event`, which always ask (approval
  prompt or the confirmation link; that is the notification draft). Named card sets (`cards()` in `agent/reads.py`, also drawn by the chat's `show`):
  `show_event_usage` (`event_metrics` + `usage_answer`), `show_event_billing` (`event_billing`) and
  `show_billing_queue` (`billing_queue`: pending upgrade / remove-the-limit requests and the latest payments; platform
  admins). No Stripe reads or writes over MCP (Stripe reads wait for the LLC's live account).
  `list_prospects` (staff: each prospect's pk, status, fit, test event (`test_event_id`, `home_page`: featured on
  the attnd.app home page, whether it can show and why not), contacts with their do-not-contact flag and no
  details for those, `can_pitch`, organization, next follow-up, test event views, handover; filters `q`, `status`,
  `organizer`, `due`; `prospects/summary.py`); `delete_location` / `delete_schedule_item` run at once (Undo brings
  them back).
- **Running the business** (function reads, `@capability` in `platform_admin/reads.py`, `agent/reads.py`,
  `prospects/reads.py`, `home/reads.py`; read-only, per permission; the chat has them too,
  [capabilities](capabilities.md)): `whats_new`
  (since a time: new organizers, upgrade / remove-the-limit requests, joins per event, claims, failed AI jobs; for
  staff with Prospects also `test_events_opened`, `handovers_accepted` and `follow_ups_due`), `sales_playbook`
  (`docs/ops/go-to-market.md` as deployed, staff), `prospect_follow_ups` (due today or overdue) and
  `prospect_funnel` (the funnel; card: `show_component` `prospect_funnel`), all in `docs/web/prospects.md`,
  `list_organizers` (accounts + events, unassigned events), `list_support_messages` ("Talk to a person" messages,
  now stored as `agent.SupportMessage` as well as emailed), `list_ai_reviews` (pending change sets with change ids),
  `list_do_not_contact` (the one list to check before any send, or `email` → blocked?), `deprecation_check` (also `node`: an API field, endpoint or push type id from the platform graph → which app versions still read it, their devices and requests over 30 days and a verdict; [platform-graph](../system/platform-graph.md) → Deprecation), `trace` (a node's paths in the platform connection graph, with where it is boxed on a captured screenshot; `mode: diff` with `from` / `to` releases: what changed for that node or overall between two stored deploys, with the red flags; superusers; [platform-graph](../system/platform-graph.md)), `jobs` (background jobs: running and recent, totals per kind, scheduler health, the month's AI cost forecast, database connections, or one job's timeline, changes, AI calls, log lines and error group, and for an AI import `unread` first when its site gave nothing ("Couldn’t read <host>: <reason>; built from …"), `dates_estimated` when it kept the prospect's guessed dates ("Dates not announced yet (estimated): …"), and `fetch`: every page it asked for with its HTTP status, ms, bytes and used or why not, the one-hop follow, another public page read when the site refused (`alternate`; `alternates_rejected`: pages turned down for not naming this edition) and whether it fell back to the prospect's details, and for a failed one `failure`: its exception's type, message, our own frames and error-group code; superusers, `background.view_jobrun`; [platform-and-billing](platform-and-billing.md) → Jobs), `event_data` (one event's whole data in one call for checking an import: dates, daily hours, address and pin; every place with its pin and `km_from_event`; every item with its place, times in the event's zone and `time_tbc`; FAQ, getting there, counts; the events the person may view, `Event.objects.for_user(…, 'events.view_event')`)
  (site admins, `events.view_all_usage`: `platform`, `min_version`, optional `route` and `days`; the active devices
  below that version, their events and the requests below it to the route, `events/versions.py`,
  [`platform-and-billing.md`](platform-and-billing.md) → App usage), `task_status` (an AI job or
  `studio-<n>` build; prospect imports for any staff member with Prospects; a job whose worker is gone is recovered
  on sight). AI jobs: `restart_import` (`job_id`; prospect imports also `source_url`, `source_text`,
  `from_prospect_fields`) and `stop_import` (`job_id`) for stuck or failed imports (`docs/web/background-work.md`). Writes over MCP (core or through `run_action`; the always-ask ones wait for the approval prompt or the link):
  approve / decline upgrade requests, `save_event_overrides` (remove the phone limit), `record_payment`,
  `send_invoice` (new: `platform:send_invoice`, the open invoice or a new one, emailed with its PDF), `send_receipt`,
  `refund_invoice` (an event's paid invoice: through Stripe for a card payment, recorded for a manual one; full =
  what Stripe charged, tax included, or `amount`; `back_to_free` optional; always asks), `mark_event_paid`, `assign_event_owner`, `set_event_price` (one event's own Standard / Studio price, ≥ $0.50, no
  price = the platform's; always asks), `create_event` (a regular draft event you own: name, start, end, time zone,
  address; runs at once) and `create_event_for_owner` (the same owned by an organizer's confirmed account; always
  asks), so Duet can set up and price a customer's event without a prospect ([platform-and-billing](platform-and-billing.md)
  → Per-event prices), apply AI changes (direct) / discard them (asks), unpublish / archive, `design_website`,
  `start_website_from_scratch`, `bring_into_studio`, `retry_studio_run`, `run_prospect_discovery`,
  `mark_email_do_not_contact` (every contact with that address), `toggle_prospect_contact_dnc` (`value` on / off) and
  `log_pitch` (a `PitchDraft`'s status draft / sent / replied / declined / bounced with its date; sent moves the
  prospect to Contacted and sets the next follow-up), `set_prospect_follow_up`, `hand_over_test_event` (always asks)
  and `draft_event_recap`. Prospects by hand (`prospects/manual.py`, `docs/web/prospects.md`): `create_prospect`
  (refuses a duplicate by website or name and returns it; `allow_duplicate` overrides), `edit_prospect`,
  `add_prospect_contact`, `edit_prospect_contact`, `remove_prospect_contact` and `delete_prospect` (both always ask),
  `dismiss_prospect`, and the read `find_prospect_duplicates` (`prospects/reads.py`) to check first.
- **Pitch drafts** (`prospects/pitch.py`, `draft_prospect_pitch` = `prospects:pitch`, also Ask Attnd): an email to a
  prospect's organizer offering its test event with the join link and its public QR (`/join/<code>/qr.svg`), signed
  by the person, marked promotional, with an opt-out line and where the address was found; the postal address only
  when `LEGAL_ADDRESS` is set. Stored as `PitchDraft` (shown on the prospect, "not sent") and an activity line;
  refused for do-not-contact contacts, prospects without a test event or dismissed / lost ones. Attnd never sends it.
  Recaps (`draft_event_recap`) work the same way for ended events.
- **Instructions** (`service.instructions()`, sent at initialize; generated: the intro, the core tools by area and
  the catalog areas with their counts, then the sales rules): use the gateway for anything without a tool of its own
  (find, describe, run); changes inside Attnd that Undo takes back run at once; always-ask actions show an approval prompt in the
  chat where the client supports it, else a link the person opens (the assistant can't approve); a gap that needs the
  console is worth telling the owner; for prospecting and sales, read `sales_playbook` first
  and follow it, draft and ask before every email (the owner sends from his own Gmail), check `list_do_not_contact`
  before drafting, and record pipeline state (follow-ups, pitch logs, handovers) with the tools; for an event
  discovery missed: `find_prospect_duplicates` → `create_prospect` → `create_test_event` → `draft_prospect_pitch`.
- **Prospects** (staff): the pipeline tools are on MCP (core or through the gateway) (status, notes, do-not-contact, test events, claim
  decisions, prospects and contacts by hand; `create_test_event(s)` take other sources (`source_url`, `source_text`,
  `from_prospect_fields`, `replace`), `align_test_event_dates`; test events run at once; handovers, claim approvals,
  contact removal, prospect deletes and `feature_on_home` (`event_ids`, `featured`: prospect test events on the
  attnd.app home page whatever their date; one approval per batch; refuses non-test events per event) and
  `set_home_card_cities` (`labels`: [{`event_id`, `city`}], an empty city clears; one approval per batch; per event the
  card's label now and its source) always ask); `pitch_page_link` makes (or returns) the prospect's pitch page link
  with its anonymous counts at once, `revoke_pitch_page_link` always asks (it turns a public page off).
  `unpublish_events` (`event_ids`, at most 50; through the gateway) is `unpublish_event` for a list with one approval
  for the batch: the approval names every event moving back to draft (name, code, id) and the ones left as they are
  with the reason (no such event, not yours, not published, the DEMO event); a call where none qualifies, or with
  more than 50 ids, is refused before asking (the registry's `check`). Only the status changes, in one transaction;
  nothing is deleted and `home_featured` stays; the home page gallery cache is dropped so they leave it at once. `preview_home_page` (read, `latitude` / `longitude` optional) returns the home page gallery as that visitor sees it (`home.onboarding.preview`): the "Happening near" cards in order with name, dates, city and `city_source` (`override` / `locality` / `address`), miles and featured, then the showcase cards. Discovery runs and settings aren't offered yet; there is no send
  tool.
- Tests: `mcp_server/tests.py` (the OAuth dance, rotation and reuse, the grant's end, metadata, the tool list,
  confirm page, MCP App, Connected apps, the protocol over ASGI with the SDK, approval in the chat for both protocol
  eras with a direct ASGI driver that reads SSE mid-call).
