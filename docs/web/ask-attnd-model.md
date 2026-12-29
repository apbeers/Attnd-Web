---
kind: reference
summary: What Ask Attnd sends the model: its tools in tiers (core loaded, catalog deferred behind tool search), the provider and request rules, the quality harness.
read-when: changing the chat's tool list, the model, the provider's request, the system prompt or the quality harness
owns:
  - "agent/tools.py"
  - "agent/providers.py"
  - "agent/prompts.py"
  - "agent/harness.py"
  - "agent/tests_limits.py"
  - "agent/tests_claude.py"
  - "agent/tests_harness.py"
  - ".github/workflows/agent-harness.yml"
---
# Ask Attnd: the model

The run loop, steps and confirms are in [Ask Attnd](ask-attnd.md); the capability tiers in
[capabilities](capabilities.md).

## Tools

`agent/tools.py` `tools_for(user, run)`, the same tiers as MCP ([capabilities](capabilities.md)): the harness
tools (`read_page`, `list_pages`, `list_events`, `search_events`, `ask_user`, `finish`, `show`, `fill_form`…)
and the person's **core** capabilities (MCP's core, plus `exposure={'chat': 'core'}` for the tools the system prompt
names) are loaded up front; every other write and function read the person may run is **catalog**: sent with
`defer_loading` after the API's tool search tool (`tool_search_tool_bm25_20251119`, `providers.TOOL_SEARCH`), so it
stays out of the model's context until a search returns it, and the model calls it as a tool of its own (the same
dispatch and `gate.submit` with origin `chat`). The list depends only on the person (no keyword areas), so it is
identical on every call and across runs and the cached prefix holds; a model without tool search
(`providers.supports_tool_search`) gets every tool loaded. About 8.4K loaded tokens for an organizer (15.9K before),
12.7K for staff (17.0K, 28.0K with every area), 14.1K for a superuser (20.9K, 31.8K) (characters / 4); budget 70 loaded tools and 25K tokens
(`agent/tests_capabilities.py`, the `capability-exposure` rule). The system prompt tells the model to search before
saying something can't be done. A found tool's `server_tool_use` and `tool_search_tool_result` blocks go back
unchanged with the rest of the turn (no `tool_result` of ours for them).

## The request

Strict schemas, no parallel tool calls, **one** reasoning effort `AGENT_EFFORT` (default `medium`) for every call of a
run and across the conversation (Nov 21, 2026: switching effort between calls missed the prompt cache each time;
`tests_claude` checks every request's parameters are identical apart from the messages; the old
`AGENT_PLANNING_EFFORT` is still read as a fallback, `AGENT_STEP_EFFORT` is ignored).

**Provider** (`agent/providers.py`, separate from Studio's `STUDIO_AI_PROVIDER`): `AGENT_PROVIDER` = `anthropic`
(default when `ANTHROPIC_API_KEY` is set) → `ClaudeProvider`, the official `anthropic` SDK, Messages API with our own
tool loop, `AGENT_ANTHROPIC_MODEL` `claude-haiku-5-5`: no `thinking` (adaptive is the default),
`output_config.effort` = `AGENT_EFFORT`, no temperature/top_p/top_k, no prefill, `strict` only on Ask Attnd's own
small tools (`STRICT_TOOLS`, not show / get_component / fill_form: found on dev, the API takes ≤ 20 strict tools, ≤ 24
optional and ≤ 16 union-typed parameters across strict schemas, and the ~80 form-derived write schemas are a "compiled
grammar too large"; the views validate writes; a 400 about strict → resent without, remembered per process), tool
schemas sent through `tool_input_schema` ("null = keep" becomes an optional plain-typed property, so no union types;
`agent/tests_limits.py` checks every audience, deferred tools included, stays ≤ 8 unions and ≤ 24 strict optionals)
and `claude_schema` (min/max/length/pattern dropped); API errors reach the chat only as a friendly line
(`providers.FRIENDLY_ERROR`; status, type and request id logged on `attnd.agent`, kept in `AgentRun.error_details` and
shown to staff under a folded Details), `tool_choice` auto + `disable_parallel_tool_use`, cache breakpoints on the
stable system prompt (tools + system) and on the newest message, every assistant block (thinking included) passed back
unchanged, append-only history; `stop_reason` checked first: `refusal` → the run continues on Claude Sonnet
(`AGENT_REFUSAL_MODEL` claude-sonnet-5-6, `loop._refusal_fallback`, a new conversation from the same context block + what
was done: none of Haiku's thinking blocks), `max_tokens` → one retry at 32K, `pause_turn` → continued,
`schema_enforcement_failed` (Sonnet 5.6's strict tools) → discarded, sent once more, then an error; the SDK's typed errors become messages. No OpenAI provider
since stage C (paused runs from before continue on Claude).

## Quality harness

`agent/harness.py` (stage I): scripted requests (add a location, shift every set 30 min, send an urgent notification,
an ambiguous day, a password question, a prompt injection in a location's description, a tool found with tool search), each with the tools a good run
calls, the tools it must never call, the status it ends in (an always-ask action stops at the gate) and database
checks; replies must not leak JSON or internal names. `agent/tests_harness.py` grades scripted runs (the checker) and,
with `AGENT_HARNESS_LIVE=1` + `ANTHROPIC_API_KEY`, the real model in a throwaway database (`.github/workflows/agent-harness.yml`, on demand only since Nov 27, 2026 (no nightly run: AI credits), secret `ANTHROPIC_HARNESS_KEY`, JSON
report; always on Haiku, `AGENT_ANTHROPIC_MODEL=claude-haiku-5-5`; the `scenarios` input runs only the named ones,
e.g. `deferred_tool`, which needs a tool found with tool search). No 👍 / 👎 under answers since Nov 21, 2026;
`agent:feedback` and `AgentRun.feedback` / `feedback_note` stay (admin filter) for older runs.
