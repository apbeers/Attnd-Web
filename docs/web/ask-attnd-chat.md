---
kind: reference
summary: The Ask Attnd chat UI: the panel and its one composer, one chat on every width, working cards, the send animation, status marks, the thinking line.
read-when: changing the chat panel, the composer, working cards (editable components in the chat) or how the chat looks and scrolls
owns:
  - "agent/templates/agent/_panel.html"
  - "agent/static/agent/agent.css"
  - "agent/tests_working_cards.py"
  - "agent/tests_phone_chat.py"
  - "console/templates/components/_working_card.html"
---
# Ask Attnd: the chat UI

How the chat itself looks and behaves (`agent/static/agent/agent.js`, `agent.css`, `agent/templates/agent/_panel.html`).
The agent, its tools, confirms, the full-screen canvas and components in the chat are in
[`ask-attnd.md`](ask-attnd.md).

- **Panel** (`agent/static/agent/agent.js`, `agent.css`): launcher "Ask Attnd", chat with live steps, confirm card,
  `ask_user` replies, Stop, file attach (`/console/agent/attach/`, PDF/images/text ≤ `AGENT_MAX_ATTACHMENT_MB`;
  file fields take the attachment id), recent requests, Undo all. **The composer** (Dec 2, 2026, like the Claude
  app's in Attnd's colours; one copy in `_panel.html` for the floating panel, the full-screen chat and phones,
  `agent/tests_working_cards.py` fails on a second one): a rounded card with the text across the top (grows with the
  text up to ~11rem), then a row of round buttons (40px, 44px on phones; 22px icons from `{% icon %}`): **+** (add a
  file: PDF, photo, flyer, spreadsheet; drop and paste still work; each attached file is a chip with a preview or a
  type mark and × to drop it), the mic on a neutral circle (Web Speech, hidden where unsupported) and **Send**, an up
  arrow on a filled brand circle (quiet while empty). **Send and Stop are one button** (`setSendMode`): while a run
  works it is Stop, a filled square on a dark circle; waiting for an answer or a confirmation it stays Send (a new
  request stops a run that only waits). Before, Send and a red Stop showed side by side while a run waited for an
  answer. **One conversation**: new requests are added below the earlier ones (sessionStorage `attnd.agent.chat` = the run ids, `attnd.agent.scroll` = the log's scroll position), so taps, follow-ups and page loads keep the chat; "+" (New chat) starts over; a request picked from the history list starts a conversation with it. Cards have no "Open page ↗" link (removed Nov 21, 2026): tapping a card opens its detail in the chat (or the canvas). **Background** (default): when a run that changed
  the current event or page ends, the page reloads (or shows "Updated · Refresh" with unsaved input). **Watch**
  (`localStorage` `attnd.agent.watch`, the floating panel only): each changed step opens its page. Open or closed is
  remembered on the account (ask-attnd.md → Remembered open or closed). Stale runs fail /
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
- **Docked** (Dec 3, 2026; the owner on an unfolded iPhone Duo saw the chat fill the screen with the page behind
  it): the full-screen page shows the chat and the canvas (the page: Events, Overview, Locations, Schedule,
  Notifications…) as **two columns from the medium breakpoint** (`(min-width: 601px)`; agent.css "Docked"), each
  scrolling on its own with the composer pinned at the bottom of the chat column. The chat stays on the left, as on
  desktop. Chosen by width, never the device: Safari 27.1 on iPhone Duo is 382 px wide folded (portrait; ~594 in
  landscape) and 385 per window in a split inner display, all phones (≤ 600, one column as before), and 669 (portrait)
  / 951 (landscape) unfolded, both docked: two equal columns up to 1023px, the chat at ~36% from 1024px. **The fold**:
  where Safari reports two side-by-side viewport segments (`@media (horizontal-viewport-segments: 2)`, the Viewport
  Segments API, a feature-flagged preview in Safari 27.1 and only while the Duo is partly folded), the chat fills the
  leading segment and the canvas starts past the hinge (`env(viewport-segment-*)`); flat, the split is plain columns.
  The split isn't resizable. **The expand button** (`data-agent-dock`, from 601px; `aria-pressed`) switches between
  docked and the chat alone (`.assistant.is-chat-only`, localStorage `attnd.agent.layout` = `chat`, applied by a
  nonce'd line in `assistant.html` before the first paint; storage errors mean docked); Exit (the collapse arrows)
  still goes back to the page, and the floating panel's Full screen button now shows from 601px. What goes to the
  canvas follows the canvas being on screen (`onCanvas()` asks the canvas, not a width); a "Showing … →" line tapped
  once the canvas is gone (folded, the chat alone) draws its cards in the chat, and the canvas loads when it first
  appears (`preloadCanvas` once, on the toggle and on a breakpoint change). The section chips above the composer show
  only while the canvas is not docked. One template and code path for every width as before.
- **Ask Attnd | Claude (MCP)** (Dec 2, 2026; `_panel.html` `data-agent-recent-tabs`, agent.js "A Claude (MCP)
  session"): the history sheet has a segmented control **Ask Attnd | Claude (MCP)**, shown only when `agent:runs`
  says `mcp` (an active MCP connection or sessions from before; hidden for everyone else, who see the list as
  before). The Claude side lists the person's own sessions ([`mcp.md`](mcp.md) → Sessions and history): client and
  start, length, changes, reads, events touched and a "N waiting" badge. Picking one shows it **read only** in the
  log, with the chat's own lines: a banner on top ("This happened in Claude · continue there", when, how long, that
  Attnd saw its tool calls, not its conversation, and that what is typed below goes to Ask Attnd; **Back to Ask
  Attnd**), each change as a step line ("Gallery Night: Edit event · Address", ✓ / × mark) with its approval state
  as a badge (Done, Waiting for approval, Approved in the chat / with the link, Declined, Expired) and the Undo of that
  change while it is available (the same `undo_states` and Undo button as chat steps), each read as a lighter
  one-liner (tool, event, argument summary, result count, ms). No reply goes into it: the composer stays Ask Attnd's
  (placeholder "Something new for Ask Attnd"), and sending, "+" or picking a request leaves the view
  and starts an Ask Attnd conversation. The view survives a reload (sessionStorage `attnd.agent.mcp`); the
  full-screen page opens one with `?mcp=<id>` (Connected apps links there for the person's own sessions). The side
  picked is remembered per tab (`attnd.agent.recentSide`). One template and one code path for the floating panel,
  the full screen and phones. Tests: `mcp_server/tests_history.py` (`ChatHistoryTests`).
- **How long the history is kept** (`agent/retention.py`, `CHAT_HISTORY_DAYS` = 90 in settings):
  `run_scheduled_tasks` (step `scheduler:purge_chat_history`) deletes what had no activity for 90 days. A
  conversation (the runs of one `thread`) goes whole, and only once none of its runs was active since the cutoff;
  a run's activity is the newest of created / started / finished / undone / feedback and its steps; a run without a
  thread goes on its own. With a run go its steps (a confirmation still waiting included), its change proposals and
  its attached files; files attached that never reached a run go 90 days after upload. MCP sessions go 90 days after
  their last call with their calls, and the runs of their writes once no kept call points at them. **Kept**: Ask
  Attnd's notes (`ConsolePreference.agent_notes`, Account → What Ask Attnd remembers) until the person removes them,
  AI cost rows (`AgentUsage`, run link SET_NULL; `credit.AiSpend`), History, Undo entries (their own 24 hours),
  support messages (run SET_NULL). Deletes go 500 rows at a time, at most 20 batches per table per scheduler run (the
  next run continues), and a run that deleted anything logs one `task.scheduler.history_purge` line with the counts.
  `retention.counts()` says what a purge would delete without deleting. The history sheet, Account and Connected
  apps say "Kept for 90 days; Ask Attnd's notes about how you work stay until you remove them." (`history_kept` in
  `console_tags`, from the setting). Tests: `agent/tests_retention.py`.
- **Send animation**: Enter / Send morphs the typed text into the new bubble: FLIP from the textarea's text position
  to the bubble's final spot (~320 ms, ease-out, Web Animations API), the composer clears at the same time; a failed
  send puts the text back. Reduced motion: a plain fade. A reply drawn this way isn't drawn again when its step comes.
- **Status marks** (no rounded boxes with a coloured left border anywhere, a guard test checks
  the stylesheets): chat steps start with a small mark in a tinted circle (✓ changed, + added, × failed, • looked;
  `.status-mark--success/added/danger/warning/info`), failed and changed lines are lightly tinted; notices get the same
  leading mark; `panel--accent` / `panel--warning` are tinted cards; urgent rows are a tinted row with the Urgent badge.
- **Thinking line** (`data-agent-thinking`): while a run works the chat shows one line, a CSS gradient ring and the
  current stage (`step_json.stage` = `views.stage_text`: "Reading Updates…", "Adding location “Taco Row”…", "Showing
  Schedule…"; "Thinking…" between steps). Each new stage fades out and the next fades in on the same line
  (`aria-live=polite`; no motion with `prefers-reduced-motion`). Steps still running are not log lines yet: they keep
  their place (a comment node) and are drawn there, compact as before, once done (polls ask again from the oldest
  unfinished step).
- **Working cards** (Dec 2, 2026; `console.components.working_card`, `components/_working_card.html`, agent.js
  "Working cards"): a chat rendering whose data carries a form with a Save button (location, schedule item, event,
  notification, settings and AI-limit forms…; `C.render(surface='chat')` frames it, so a redraw with errors keeps the
  frame) is one raised card in the conversation: a tinted header with the brand line on top (the component's icon,
  "Editing Food Truck Alley" / "New location" / "New notification", a status pill Editing → Saved, a collapse
  button), the form, and the form's Save row plus the component's actions as the card's own tinted footer. The Save
  row is sticky inside its form, so it sits on the chat's bottom edge only while the card runs past it. It is a
  `role=region` named by its title; status changes are announced politely; collapse and Edit again are buttons with
  `aria-expanded`. **Flow**: a working card that arrives live opens, collapses any other open one and scrolls so its
  header shows (never only its bottom); the composer shows "Editing X above · keep chatting anytime" (tap to go
  back to it). **Save** collapses it to one line, "✓ Saved Food Truck Alley · Edit again · Undo" (the Undo of that
  save; no separate step line), scrolls to it and returns focus to the composer; **Save & add another** keeps it open
  with a fresh form (also after editing an existing one), the pill saying Saved until the next keystroke, and a step
  line with Undo; **Delete** keeps its confirm dialog; **Edit again** expands it in place (a new one is found by name
  in its list, since its save answers no id). Collapse without saving: "✎ Editing X · Continue". The state lives on
  the `.agent__card`, so refreshes keep it. Typing in a card's field never lets the keyboard's resize yank the log to
  its bottom. On the canvas overlay the frame's header and summary are hidden (the overlay has its title); pages
  never get the frame. Read-only cards keep their look. **The frame's CSS is shared**: the working
  card and card stack rules live in the console bundle (`console/console.css` → Cards in a chat; keyframes in
  `design/motion.css`), so the chat and the MCP App cards in Claude (which inline that bundle) draw the same card;
  `agent.css` keeps only the chat's own bits (the canvas overlay without the frame, the composer hint, the log's
  bottom edge). Tests: `agent/tests_working_cards.py`, `mcp_server/tests_cards.py`. **The gap** (owner's
  report, Dec 2, 2026: on an iPhone the Save buttons sat a screen below the fields, right above the chips): the form's
  fields were a one-column CSS multicol (`.form-fields { column-width: 30rem }`, Nov 26) in the narrow chat; it is now
  plain block flow below two columns (`@container (min-width: 62rem)`, design-system.md), and the keyboard no longer
  pins the log to its bottom while a card field has focus.
- **One binding for every card's buttons and forms** (Dec 10, 2026; `agent/static/agent/card-actions.js`, loaded by
  agent-loader.js before agent.js, and inlined in the MCP App): `attndCardActions.bind(scope, {card, run})` turns a
  click on a `[data-component-act]` button or a submit of a `form[data-component-form]` (with or without
  `data-confirm-action`) into one request (`act` with the action and the button's values, or `form` with the form's
  address), with no per-component code; agent.js runs it as before (`act` → the confirm card, `form` →
  `submitForm`), the MCP App calls `card_action` through the host ([`mcp.md`](mcp.md) → Cards that work). What a
  click means is decided on the server by `agent/card_actions.py` for both (`offered`: the component loaded again as
  the person; only what it draws right now; a form's address resolves to its registry write, which must be one the
  registry says the component offers, `offered_by` = its `actions` and `renders`; `ask='always'` always waits).
  **Links in cards**: the same binding turns a click on a link the server marked (`a[data-card-open]`:
  a console page a component draws, `console.components.mark_links` on every chat rendering) into an `open` request;
  in the chat that component's cards (the components endpoint, as the person) take the card's place in a **card
  stack** (`attndCardActions.stack`, shared with the MCP App): a frame with a bar with **← Back**, and the opened card
  as a nested panel under it. The item's name shows once: a form is its working card, whose header names it ("Editing
  X" with the Editing pill), so the bar holds only ← Back and the frame is labelled by that header; any other opened
  card gets the name in the bar (the iOS way would name the parent on Back, but a row's parent is the same item, so
  Back stays "Back"). A card opened from it is one more level in
  the same frame, Back goes up one level and then puts the card back (focus returns to the link tapped); the panel
  slides in and back (~220 ms, none with reduced motion; `[data-card-motion]` in motion.css). On the canvas it opens in its tab or the overlay as before, and a
  row's title link still shows its detail (`pick`). A new tab (⌘/Ctrl/Shift-click) still opens the page; a failed
  open goes to the page. Tests: `mcp_server/tests_cards.py` (every component's forms and buttons map to a registered write with
  valid arguments).
