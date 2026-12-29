"""One small helper for Claude calls outside Ask Attnd's own loop (official `anthropic` SDK).

    data, cost = claude.structured(system=PROMPT, content='…', schema=SCHEMA)

Structured output (`output_config.format` = a JSON schema), a cached system prompt, one effort for every call of a
feature, and the cost in USD from `attnd.ai.token_cost` (cache reads at a tenth, writes ×1.25). Raises
`ClaudeError` for anything that isn't a usable answer (no key, API errors, refusals, cut-off output), so callers
fall back to their non-AI path.
"""

import json
import logging
from decimal import Decimal

from django.conf import settings

logger = logging.getLogger(__name__)


class ClaudeError(RuntimeError):
    pass


def _too_large_known(key):
    """A schema the API refused before, in any process (the scheduler starts a new one every run): 30 days."""
    from django.core.cache import cache
    try:
        return bool(cache.get(f'claude:too-large:{key}'))
    except Exception:  # Not logged: the cache is only a shortcut; without it the call is tried
        return False


def _remember_too_large(key):
    from django.core.cache import cache
    try:
        cache.set(f'claude:too-large:{key}', 1, 30 * 86400)
    except Exception:  # Not logged: the cache is only a shortcut; without it the call is tried
        pass


def available():
    return bool(getattr(settings, 'ANTHROPIC_API_KEY', ''))


def fast_model():
    """Claude Haiku: imports, website checks, tags, vision, form fills, scores."""
    return getattr(settings, 'AI_MODEL', '') or 'claude-haiku-5-5'


def smart_model():
    """Claude Sonnet: where Haiku can't (web search) or as the stronger fallback."""
    return getattr(settings, 'AI_SMART_MODEL', '') or 'claude-sonnet-5-6'


def client(timeout=60.0):
    import anthropic
    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=timeout, max_retries=2)


def cost_of(model, usage):
    from attnd.ai import token_cost
    cached = getattr(usage, 'cache_read_input_tokens', 0) or 0
    written = getattr(usage, 'cache_creation_input_tokens', 0) or 0
    return token_cost(model, (getattr(usage, 'input_tokens', 0) or 0) + cached + written,
                      getattr(usage, 'output_tokens', 0) or 0, cached_tokens=cached, cache_write_tokens=written)


def image_block(data, media_type):
    import base64
    return {'type': 'image', 'source': {'type': 'base64', 'media_type': media_type,
                                        'data': base64.standard_b64encode(data).decode('ascii')}}


def adapt_schema(schema):
    """A JSON schema as Anthropic's structured output accepts it (claude_schema: nullable enums as anyOf, no numeric /
    length / pattern keywords)."""
    return claude_schema(schema)


UNSUPPORTED_KEYWORDS = ('minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'multipleOf', 'minLength',
                        'maxLength', 'pattern', 'minItems', 'maxItems', 'uniqueItems')


def claude_schema(schema):
    """A tool schema as Anthropic's strict mode accepts it (a copy): an enum on a nullable type also lists null
    (as anyOf: the API checks every enum value against the declared type), and numeric / length / pattern constraints are
    dropped (not supported; our views validate anyway)."""
    if isinstance(schema, list):
        return [claude_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: claude_schema(v) for k, v in schema.items() if k not in UNSUPPORTED_KEYWORDS}
    kind = out.get('type')
    if 'enum' in out and isinstance(kind, list):
        # A nullable enum: the API reads a type list on an enum as one type ("Enum value 'new' does not match
        # declared type ['string', 'null']"), so it becomes anyOf: the enum of that type, or null.
        values = [v for v in out.pop('enum') if v is not None]
        out.pop('type')
        branches = [{'type': t, 'enum': [v for v in values if _is(t, v)]} for t in kind if t != 'null']
        branches = [b for b in branches if b['enum']]
        if 'null' in kind:
            branches.append({'type': 'null'})
        out['anyOf'] = branches
    return out


def _is(kind, value):
    if kind == 'string':
        return isinstance(value, str)
    if kind == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == 'boolean':
        return isinstance(value, bool)
    return True


def document_block(data, media_type='application/pdf', name=''):
    import base64
    block = {'type': 'document', 'source': {'type': 'base64', 'media_type': media_type,
                                            'data': base64.standard_b64encode(data).decode('ascii')}}
    if name:
        block['title'] = name[:200]
    return block


def traced(op, model, call):
    """Run one Anthropic call as an `anthropic` span + ext.call record (docs/shared/logging.md): ms, tokens, cost, request id."""
    from diagnostics import log
    with log.span('anthropic', op, model=model) as s:
        response = call()
        try:
            usage = getattr(response, 'usage', None)
            tokens_in = (getattr(usage, 'input_tokens', 0) or 0) + (getattr(usage, 'cache_read_input_tokens', 0) or 0)
            tokens_out = getattr(usage, 'output_tokens', 0) or 0
            if isinstance(tokens_in, int) and isinstance(tokens_out, int):
                s['tokens_in'], s['tokens_out'] = tokens_in, tokens_out
                s['cost_usd'] = float(cost_of(model, usage))
            ref, stop = _request_id(response), getattr(response, 'stop_reason', '')
            s['ref'] = ref if isinstance(ref, str) else ''
            s['status'] = stop if isinstance(stop, str) and stop else 'ok'
        except Exception:  # Not logged: usage on the span is best effort; the call itself succeeded
            pass
    return response


def _create(api, kwargs):
    """messages.create, streamed for long answers (the SDK wants streaming when max_tokens is large)."""
    def call():
        if kwargs.get('max_tokens', 0) > 16000:
            with api.messages.stream(**kwargs) as stream:
                return stream.get_final_message()
        return api.messages.create(**kwargs)
    return traced('messages.create', kwargs.get('model', ''), call)


# Schemas the API refused as structured output in this process (too large a grammar): go straight to the tool.
_TOO_LARGE = set()
MAX_OUTPUT = 64000
# Claude Opus / Sonnet 5.6: structured output or a strict tool whose output never matched the schema ends with this
# stop reason (HTTP 200, billed). The response is discarded (its JSON can be cut short, its tool calls must not run).
SCHEMA_FAILED = 'schema_enforcement_failed'


def _schema_key(schema):
    import hashlib
    return hashlib.sha256(json.dumps(schema, sort_keys=True, default=str).encode()).hexdigest()


def parse_json(text):
    """The first JSON object in a model's text (``` fences, prose around it), or raises ValueError."""
    text = (text or '').strip()
    start = text.find('{')
    if start < 0:
        raise ValueError('no object')
    obj, _end = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(obj, dict):
        raise ValueError('not an object')
    return obj


def _request_id(response):
    return getattr(response, '_request_id', None) or getattr(response, 'id', '') or ''


def structured(*, system, content, schema, model=None, effort='low', max_tokens=4096, timeout=90.0, api=None, meta=None):
    """(parsed JSON, cost in USD). `content` is the user message: text or a list of content blocks.

    1. Structured output (`output_config.format` json_schema): the answer is guaranteed to match.
    2. When the API refuses the schema itself (e.g. "the compiled grammar is too large" for the import's event schema),
       the schema becomes the input schema of one `submit` tool the model must call: tool input is always a JSON
       object (no fences, no prose around it). Remembered per process, so later calls skip step 1.
    `stop_reason`: schema_enforcement_failed (Opus / Sonnet 5.6) → discarded, sent once more, then an error;
    max_tokens → once more with twice the room (≤ 64K); refusal → a clear error. Every failure is logged with the
    request id."""
    import anthropic
    if api is None and not available():
        raise ClaudeError('No ANTHROPIC_API_KEY.')
    model = model or fast_model()
    api = api or client(timeout)
    key = _schema_key(schema)
    base = dict(model=model, max_tokens=max_tokens, messages=[{'role': 'user', 'content': content}])
    cost = Decimal(0)

    def with_format():
        return dict(base, system=[{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
                    output_config={'effort': effort, 'format': {'type': 'json_schema', 'schema': adapt_schema(schema)}})

    def with_tool():
        return dict(base, system=[{'type': 'text', 'cache_control': {'type': 'ephemeral'},
                                   'text': system + '\n\nGive your answer by calling the submit tool exactly once with '
                                                    'the complete result. Don\'t answer in text.'}],
                    output_config={'effort': effort},
                    tools=[{'name': 'submit', 'description': 'Submit the complete answer.',
                            'input_schema': adapt_schema(schema)}],
                    tool_choice={'type': 'auto'})

    def call(kwargs):
        nonlocal cost
        try:
            response = _create(api, kwargs)
        except anthropic.APIError as exc:
            raise exc
        spent = cost_of(model, response.usage)
        cost += spent
        _ledger(model, response, spent)
        if meta is not None:  # (callers that log usage themselves)
            meta.update(model=model, input=(getattr(response.usage, 'input_tokens', 0) or 0)
                        + (getattr(response.usage, 'cache_read_input_tokens', 0) or 0),
                        output=getattr(response.usage, 'output_tokens', 0) or 0,
                        cached=getattr(response.usage, 'cache_read_input_tokens', 0) or 0, cost=cost)
        return response

    def run(build):
        kwargs = build()
        response = call(kwargs)
        if response.stop_reason == SCHEMA_FAILED:  # (Opus / Sonnet 5.6) discarded unread; resending can succeed
            logger.warning('Claude stopped without matching the schema (request %s): once more', _request_id(response))
            response = call(kwargs)
        if response.stop_reason == 'max_tokens' and kwargs['max_tokens'] < MAX_OUTPUT:
            logger.warning('Claude ran out of room (%s output tokens, request %s): once more with twice the room',
                           kwargs['max_tokens'], _request_id(response))
            kwargs['max_tokens'] = min(MAX_OUTPUT, kwargs['max_tokens'] * 2)
            response = call(kwargs)
        return response

    try:
        if key in _TOO_LARGE or _too_large_known(key):
            response = run(with_tool)
        else:
            try:
                response = run(with_format)
            except anthropic.BadRequestError as exc:
                text = str(getattr(exc, 'message', exc)).lower()
                if not any(w in text for w in ('schema', 'grammar', 'output_config', 'format')):
                    raise
                logger.info('Structured output refused (%s): answering through a submit tool from now on', text[:120])
                _TOO_LARGE.add(key)
                _remember_too_large(key)
                response = run(with_tool)
    except anthropic.APIError as exc:
        logger.warning('Claude call failed: %s: %s (request %s)', exc.__class__.__name__,
                       str(getattr(exc, 'message', exc))[:300], getattr(exc, 'request_id', ''))
        raise ClaudeError(f'Claude: {exc.__class__.__name__}: {getattr(exc, "message", exc)}'[:300]) from exc

    rid = _request_id(response)
    if response.stop_reason == SCHEMA_FAILED:
        logger.warning('Claude stopped without matching the schema twice (request %s)', rid)
        raise ClaudeError('Claude\'s answer did not match the expected format.')
    if response.stop_reason == 'refusal':
        logger.warning('Claude declined (request %s)', rid)
        raise ClaudeError('Claude declined to read this')
    if response.stop_reason == 'max_tokens':
        logger.warning('Claude ran out of room twice (request %s)', rid)
        raise ClaudeError('the answer was too long for one reply; try fewer sources')
    for block in response.content:
        if block.type == 'tool_use' and block.name == 'submit' and isinstance(block.input, dict):
            return block.input, cost
    text = ''.join(b.text for b in response.content if b.type == 'text')
    try:
        return parse_json(text), cost
    except ValueError as exc:
        logger.warning('Claude returned no JSON (stop %s, request %s): %r', response.stop_reason, rid, text[:200])
        raise ClaudeError('Claude returned no JSON.') from exc


def message(*, system, messages, model=None, effort='low', max_tokens=4096, tools=None, timeout=120.0, api=None,
            **extra):
    """A plain Messages call (tools such as web search): (response, cost in USD)."""
    import anthropic
    if api is None and not available():
        raise ClaudeError('No ANTHROPIC_API_KEY.')
    model = model or fast_model()
    api = api or client(timeout)
    kwargs = dict(model=model, max_tokens=max_tokens, messages=messages,
                  system=[{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
                  output_config={'effort': effort, **extra.pop('output_config', {})}, **extra)
    if tools:
        kwargs['tools'] = tools
    try:
        response = traced('messages.create', model, lambda: api.messages.create(**kwargs))
    except anthropic.APIError as exc:
        raise ClaudeError(f'Claude: {exc.__class__.__name__}: {getattr(exc, "message", exc)}'[:300]) from exc
    cost = cost_of(model, response.usage)
    _ledger(model, response, cost)
    if response.stop_reason == SCHEMA_FAILED:  # (only with a schema or strict tools) never read
        logger.warning('Claude stopped without matching the schema (request %s)', _request_id(response))
        raise ClaudeError('Claude\'s answer did not match the expected format.')
    return response, cost


def _ledger(model, response, cost):
    """Every Claude call into the AI credit ledger (credit.ledger; who and what come from its spend context)."""
    from credit import ledger
    usage = getattr(response, 'usage', None)
    ledger.record(cost=cost, model=model, provider='anthropic',
                  input_tokens=(getattr(usage, 'input_tokens', 0) or 0) + (getattr(usage, 'cache_read_input_tokens', 0) or 0),
                  output_tokens=getattr(usage, 'output_tokens', 0) or 0, request_id=_request_id(response))


def nullable(schema):
    """A JSON schema that also allows null (structured output: anyOf)."""
    return {'anyOf': [schema, {'type': 'null'}]}


ZERO = Decimal('0')
