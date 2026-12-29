"""Ask Attnd's model providers.

Ask Attnd runs on Anthropic's Messages API with the official SDK and Claude Haiku 5.5 (stage C: no OpenAI); a run
Haiku declines continues on Claude Sonnet 5.6 (a new conversation from the context block: no Haiku thinking blocks).
Studio's own provider choice is separate (`STUDIO_AI_PROVIDER`).

The Anthropic provider has the loop interface of `studio.ai` (start / chat / add_turn / add_results / state /
restore / effort), so `agent.loop` drives both the same way; we host the tool loop ourselves (tools run our views).

Request rules for claude-haiku-5-5 (see the model's migration notes):
- adaptive thinking is the default: `thinking` is omitted; depth is `output_config.effort` (one `AGENT_EFFORT` for every call, so the cache holds);
- no temperature / top_p / top_k, no assistant prefill (the conversation always ends with a user turn);
- strict tools, `tool_choice` auto with `disable_parallel_tool_use`;
- catalog tools deferred (`defer_loading`) behind the API's tool search tool (BM25); its `server_tool_use` and
  `tool_search_tool_result` blocks go back unchanged with the rest of the turn;
- prompt caching: a breakpoint on the (stable) system prompt caches tools + system; one on the newest message caches
  the conversation so far. Everything volatile (the context block: now, the event, the page) is in the first user
  message, after the system breakpoint;
- every assistant content block goes back unchanged (thinking blocks included) and the history is append-only;
- `stop_reason` is checked before content: refusal → `Refused` (no server-side fallback on Haiku; the loop moves
  the run to Claude Sonnet, AGENT_REFUSAL_MODEL), max_tokens → one retry with a larger cap, pause_turn → continued,
  schema_enforcement_failed (Sonnet 5.6's strict tools) → discarded, sent once more, then an error.
The same rules hold on Claude Sonnet 5.6 (the refusal fallback): thinking can't be turned off there either, the
effort is the same explicit AGENT_EFFORT, and its history is append-only too.
"""

import logging

from django.conf import settings

from studio.ai import AIError, ToolCall, Turn

logger = logging.getLogger('attnd.agent')

MAX_TOKENS = 16000
MAX_TOKENS_RETRY = 32000
MAX_CONTINUATIONS = 3
# Claude Opus / Sonnet 5.6 (HTTP 200): output that never matched a strict tool's schema. Discarded, resent this often.
SCHEMA_FAILED = 'schema_enforcement_failed'
SCHEMA_RETRIES = 1
# (show / get_component / fill_form are not strict: their id sets alone were 24 optional parameters, and the API allows
# 24 optional and 16 union-typed parameters across all strict schemas of a request; their handlers validate the ids.)
STRICT_TOOLS = {'search_everything', 'remember', 'propose_changes', 'read_page', 'list_pages', 'list_events', 'search_events', 'ask_user', 'finish', 'platform_help'}

# Catalog tools (agent/tools.py: ``defer``) go with ``defer_loading`` next to the API's tool search tool, so only the
# core tools are in the model's context and the rest load when it searches (BM25: natural-language queries). Every
# model Ask Attnd runs on supports it (Haiku 5.5, its refusal fallback Sonnet 5.6); a model that doesn't gets every tool
# loaded, as before.
TOOL_SEARCH = {'type': 'tool_search_tool_bm25_20251119', 'name': 'tool_search_tool_bm25'}
TOOL_SEARCH_MODELS = ('claude-haiku-5', 'claude-sonnet-5', 'claude-opus-5', 'claude-fable-', 'claude-mythos-',
                      'claude-opus-4-5', 'claude-opus-4-6', 'claude-opus-4-7', 'claude-opus-4-8', 'claude-sonnet-4-5',
                      'claude-sonnet-4-6', 'claude-haiku-4-5')


def supports_tool_search(model):
    return str(model or '').startswith(TOOL_SEARCH_MODELS)


# Strict schemas the API refused once (too complex): this process sends tools without `strict` from then on.
_strict_refused = set()


FRIENDLY_ERROR = 'Ask Attnd couldn’t finish that. Try again in a moment.'


class ProviderError(AIError):
    """An API error, shown as a friendly line (never the provider's own text, which can be a raw error dict);
    `details` (status, error type, request id) is logged on attnd.agent and shown to staff only."""

    def __init__(self, message=FRIENDLY_ERROR, details=''):
        super().__init__(message)
        self.details = details[:500]


def _api_error(exc, message=FRIENDLY_ERROR):
    body = getattr(exc, 'body', None)
    kind = ''
    if isinstance(body, dict):
        err = body.get('error') if isinstance(body.get('error'), dict) else body
        kind = str(err.get('type') or '')
    status = getattr(exc, 'status_code', '') or ''
    request_id = getattr(exc, 'request_id', '') or ''
    details = ' · '.join(str(p) for p in (status, kind or type(exc).__name__, request_id and f'request {request_id}') if p)
    logging.getLogger('attnd.agent').warning('Ask Attnd: AI request failed (%s): %s', details,
                                             str(getattr(exc, 'message', exc))[:500])
    return ProviderError(message, details)


class Refused(AIError):
    """The model declined (stop_reason refusal). The loop retries the run once on Claude Sonnet (AGENT_REFUSAL_MODEL)."""

    def __init__(self, message, category=''):
        super().__init__(message)
        self.category = category or ''


def provider_name():
    return 'anthropic'  # stage C: all of Ask Attnd on Claude (OpenAI only makes Studio's images)


def get_provider(name=None, model=None):
    """The provider for a run: Claude (AGENT_ANTHROPIC_MODEL; `model` = the refusal fallback's Sonnet, or a paused
    run's model). Paused runs from before stage C that were on OpenAI continue on Claude."""
    if not settings.ANTHROPIC_API_KEY:
        raise AIError('No AI key is configured on the server (ANTHROPIC_API_KEY).')
    if model and not model.startswith('claude'):
        model = None
    return ClaudeProvider(model=model or settings.AGENT_ANTHROPIC_MODEL, effort=settings.AGENT_EFFORT)


# The schema clean-up for Anthropic's strict mode is the kit's (attnd/claude.py: attnd's structured calls use it too).
from attnd.claude import UNSUPPORTED_KEYWORDS, claude_schema  # noqa: E402,F401


def _non_null(schema):
    """The schema without its null option, or None when it has none (a plain, non-nullable schema)."""
    kind = schema.get('type')
    if isinstance(kind, list) and 'null' in kind:
        out = dict(schema)
        rest = [t for t in kind if t != 'null']
        out['type'] = rest[0] if len(rest) == 1 else rest
        if 'enum' in out:
            out['enum'] = [v for v in out['enum'] if v is not None]
        return out
    for key in ('anyOf', 'oneOf'):
        branches = schema.get(key)
        if isinstance(branches, list) and any(isinstance(b, dict) and b.get('type') == 'null' for b in branches):
            rest = [b for b in branches if not (isinstance(b, dict) and b.get('type') == 'null')]
            out = {k: v for k, v in schema.items() if k != key}
            if len(rest) == 1:
                out.update(rest[0])
            else:
                out[key] = rest
            return out
    return None


def tool_input_schema(schema):
    """A tool's parameters as sent to Claude: "null = keep / leave empty" becomes an optional property with a plain
    type (left out of `required`) instead of a nullable union, at any depth, and a nullable enum becomes the plain
    enum. The API allows only 16 union-typed parameters per request (found on dev, Nov 21, 2026: 33 from the
    components' id sets), and a missing argument means exactly what null did (the callers read args.get()). Unions
    of two real types stay. Then claude_schema's clean-up."""
    def walk(s):
        if isinstance(s, list):
            return [walk(v) for v in s]
        if not isinstance(s, dict):
            return s
        out = {k: walk(v) for k, v in s.items()}
        props = out.get('properties')
        if isinstance(props, dict):
            required = list(out.get('required') or [])
            for name, prop in list(props.items()):
                plain = _non_null(prop) if isinstance(prop, dict) else None
                if plain is not None:
                    props[name] = plain
                    if name in required:
                        required.remove(name)
            out['required'] = required
        elif isinstance(out.get('items'), dict):
            plain = _non_null(out['items'])
            if plain is not None:
                out['items'] = plain
        return out
    return claude_schema(walk(schema))


def _block_dict(block):
    if isinstance(block, dict):
        return block
    return block.model_dump(mode='json', exclude_none=True)


def first_text(messages):
    """The text of the conversation's first user message (the context block) in either provider's format."""
    if not messages:
        return ''
    content = messages[0].get('content') if isinstance(messages[0], dict) else ''
    if isinstance(content, str):
        return content
    return '\n'.join(b.get('text', '') for b in content or [] if isinstance(b, dict) and b.get('type') == 'text')


class ClaudeProvider:
    name = 'anthropic'

    def __init__(self, model=None, effort='medium', client=None):
        self.model = model or settings.AGENT_ANTHROPIC_MODEL
        self.effort = effort or 'medium'
        self._client = client

    # -- the loop interface -------------------------------------------------------------------------------------

    def start(self, user_text):
        return [{'role': 'user', 'content': [{'type': 'text', 'text': user_text}]}]

    def state(self):
        return {'name': self.name, 'model': self.model}  # `messages` holds the whole conversation

    def restore(self, state):
        self.model = state.get('model') or self.model

    def add_turn(self, messages, turn):
        messages.append(turn.raw)  # every block back unchanged, thinking blocks included

    def add_results(self, messages, results):
        if not results:
            return
        blocks = [{'type': 'tool_result', 'tool_use_id': call.id, 'content': text or '(empty)'}
                  for call, text in results]
        last = messages[-1] if messages else None
        if last and last.get('role') == 'user' and all(b.get('type') == 'tool_result' for b in last['content']):
            last['content'].extend(blocks)  # a second batch for the same turn (e.g. "not run" after a pause)
        else:
            messages.append({'role': 'user', 'content': blocks})

    # -- the request --------------------------------------------------------------------------------------------

    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=300.0, max_retries=2)
        return self._client

    def tools(self, tools):
        """Strict mode only for Ask Attnd's own small tools (STRICT_TOOLS). Found on dev: the API takes at most 20
        strict tools, and with the console's ~80 form-derived write schemas strict even "compiled grammar is too
        large". The writes are validated by their views (form errors go back to the model) anyway.

        Tools marked ``defer`` (catalog, agent/tools.py) are sent with ``defer_loading`` after the tool search tool:
        the API keeps them out of the model's context until a search returns them, and every request sends the same
        list (deferred tools stay out of the cached prefix)."""
        strict = self.model not in _strict_refused
        search = supports_tool_search(self.model)
        out, searched = [], False
        for t in tools:
            tool = {'name': t['name'], 'description': t['description'][:1000],
                    'input_schema': tool_input_schema(t['parameters'])}
            if strict and t.get('strict') and t['name'] in STRICT_TOOLS:
                tool['strict'] = True
            if search and t.get('defer'):
                if not searched:
                    out.append(dict(TOOL_SEARCH))
                    searched = True
                tool['defer_loading'] = True
            out.append(tool)
        return out

    @staticmethod
    def system(text):
        return [{'type': 'text', 'text': text, 'cache_control': {'type': 'ephemeral'}}]

    @staticmethod
    def cached(messages):
        """A copy of the messages with a cache breakpoint on the newest block (the caller's list is unchanged)."""
        if not messages:
            return messages
        last = dict(messages[-1])
        content = last.get('content')
        blocks = [{'type': 'text', 'text': content}] if isinstance(content, str) else [dict(b) for b in content or []]
        if not blocks:
            return messages
        blocks[-1]['cache_control'] = {'type': 'ephemeral'}
        last['content'] = blocks
        return [*messages[:-1], last]

    def _create(self, system, messages, tools, max_tokens):
        import anthropic
        body = dict(model=self.model, max_tokens=max_tokens, system=self.system(system),
                    messages=self.cached(messages), tools=self.tools(tools),
                    tool_choice={'type': 'auto', 'disable_parallel_tool_use': True},
                    output_config={'effort': self.effort})
        try:
            from attnd.claude import traced
            return traced('agent.messages.create', self.model, lambda: self.client().messages.create(**body))
        except anthropic.BadRequestError as exc:
            text = str(exc).lower()
            if 'strict' in text and self.model not in _strict_refused:  # schema too complex for strict mode
                logger.warning('Ask Attnd: strict tools refused for %s (%s); sending them without strict', self.model,
                               exc)
                _strict_refused.add(self.model)
                return self._create(system, messages, tools, max_tokens)
            raise _api_error(exc) from exc
        except anthropic.RateLimitError as exc:
            raise _api_error(exc, 'Ask Attnd is busy right now. Try again in a minute.') from exc
        except anthropic.APITimeoutError as exc:
            raise _api_error(exc, 'Ask Attnd took too long to answer. Try again.') from exc
        except anthropic.APIConnectionError as exc:
            raise _api_error(exc, 'Ask Attnd couldn’t reach the AI service. Try again.') from exc
        except anthropic.APIError as exc:  # authentication, permission, not found, any other status
            raise _api_error(exc) from exc

    def chat(self, system, messages, tools):
        """One model turn. Handles pause_turn (continues, appending the paused content to `messages`),
        max_tokens (one retry with a larger cap), schema_enforcement_failed (discarded, resent once) and refusal
        (raises Refused) before reading any content."""
        totals = {'input': 0, 'cached': 0, 'output': 0, 'written': 0}
        max_tokens, continuations, schema_retries = MAX_TOKENS, 0, 0
        while True:
            response = self._create(system, messages, tools, max_tokens)
            usage = response.usage
            read = getattr(usage, 'cache_read_input_tokens', 0) or 0
            written = getattr(usage, 'cache_creation_input_tokens', 0) or 0
            totals['input'] += (usage.input_tokens or 0) + read + written
            totals['cached'] += read
            totals['written'] += written
            totals['output'] += usage.output_tokens or 0
            stop = response.stop_reason
            if stop == 'refusal':
                details = getattr(response, 'stop_details', None)
                category = getattr(details, 'category', None) or ''
                logger.warning('Ask Attnd: %s refused (category %s, request %s)', self.model, category,
                               getattr(response, '_request_id', ''))
                raise Refused('The AI declined this request.', category)
            if stop == SCHEMA_FAILED:
                # Claude Sonnet 5.6 (the refusal fallback) with strict tools: a call that never matched its schema.
                # The response is discarded (none of its tool calls run) and the same request is sent once more.
                logger.warning('Ask Attnd: %s stopped without matching a tool schema (request %s)', self.model,
                               getattr(response, '_request_id', ''))
                if schema_retries < SCHEMA_RETRIES:
                    schema_retries += 1
                    continue
                raise AIError(FRIENDLY_ERROR)
            content = [_block_dict(b) for b in response.content]
            if stop == 'pause_turn' and continuations < MAX_CONTINUATIONS:
                messages.append({'role': 'assistant', 'content': content})
                continuations += 1
                continue
            if stop == 'max_tokens':
                if max_tokens < MAX_TOKENS_RETRY:
                    max_tokens = MAX_TOKENS_RETRY
                    continue
                raise AIError('The AI\'s answer was cut off (too long). Try a smaller request.')
            break
        text = '\n'.join(b.get('text', '') for b in content if b.get('type') == 'text').strip()
        calls = [ToolCall(b['id'], b['name'], b.get('input') if isinstance(b.get('input'), dict) else {})
                 for b in content if b.get('type') == 'tool_use']
        turn = Turn(text=text, calls=calls, model=getattr(response, 'model', '') or self.model,
                    raw={'role': 'assistant', 'content': content}, input_tokens=totals['input'],
                    output_tokens=totals['output'], cached_tokens=totals['cached'])
        turn.cache_written = totals['written']
        return turn
