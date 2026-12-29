"""Claude Sonnet / Opus 5.6 (Dec 29, 2026): the model IDs and prices, schema_enforcement_failed, no thinking settings
the 5.6 models reject, and every schema we send in plain JSON Schema (5.6 returns a 400 for keywords such as
`nullable`). Haiku 5.5 stays where it was."""
import json
import os
from unittest import mock, skipIf

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from attnd import claude
from attnd.testing import fake_claude, reply

SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {'name': {'type': 'string'}},
          'required': ['name']}
SONNET = 'claude-sonnet-5-6'
HAIKU = 'claude-haiku-5-5'

# JSON Schema (2020-12) keywords, annotations included. Anything else in a schema node fails the walk below.
JSON_SCHEMA_KEYWORDS = {
    'type', 'properties', 'required', 'additionalProperties', 'items', 'prefixItems', 'enum', 'const', 'anyOf',
    'allOf', 'oneOf', 'not', '$ref', '$defs', 'definitions', '$schema', '$id', '$comment', 'description', 'title',
    'default', 'examples', 'format', 'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'multipleOf',
    'minLength', 'maxLength', 'pattern', 'minItems', 'maxItems', 'uniqueItems', 'minProperties', 'maxProperties',
    'patternProperties', 'propertyNames', 'dependentRequired', 'dependentSchemas', 'contains', 'minContains',
    'maxContains', 'if', 'then', 'else', 'readOnly', 'writeOnly', 'deprecated', 'contentMediaType', 'contentEncoding',
}


def non_standard_keywords(schema, path='$'):
    """[(path, keyword)] for every key of a schema node that isn't JSON Schema (property names are not keywords)."""
    found = []
    if isinstance(schema, list):
        for i, s in enumerate(schema):
            found += non_standard_keywords(s, f'{path}[{i}]')
        return found
    if not isinstance(schema, dict):
        return found
    for key, value in schema.items():
        if key not in JSON_SCHEMA_KEYWORDS:
            found.append((path, key))
        if key in ('properties', 'patternProperties', '$defs', 'definitions', 'dependentSchemas'):
            for name, sub in (value or {}).items():
                found += non_standard_keywords(sub, f'{path}.{key}.{name}')
        elif key in ('items', 'additionalProperties', 'not', 'if', 'then', 'else', 'contains', 'propertyNames'):
            if isinstance(value, (dict, list)):
                found += non_standard_keywords(value, f'{path}.{key}')
        elif key in ('anyOf', 'allOf', 'oneOf', 'prefixItems'):
            found += non_standard_keywords(value, f'{path}.{key}')
    return found


def thinking_settings(body):
    """Request settings the 5.6 models reject with a 400, anywhere in a request body."""
    text = json.dumps(body, default=str)
    return [w for w in ('"thinking"', 'budget_tokens', 'between_tools', '"disabled"', 'temperature', 'top_p', 'top_k')
            if w in text]


class ModelIdTests(SimpleTestCase):
    @skipIf(any(os.getenv(k) for k in ('STUDIO_ANTHROPIC_MODEL', 'PROSPECT_MODEL', 'AI_SMART_MODEL',
                                       'AGENT_REFUSAL_MODEL')), 'a model is set in the environment')
    def test_every_sonnet_use_defaults_to_5_6(self):
        for name in ('STUDIO_ANTHROPIC_MODEL', 'PROSPECT_MODEL', 'AI_SMART_MODEL', 'AGENT_REFUSAL_MODEL'):
            self.assertEqual(getattr(settings, name), SONNET, name)

    @skipIf(any(os.getenv(k) for k in ('AI_MODEL', 'AGENT_ANTHROPIC_MODEL', 'PLAN_SUGGESTIONS_MODEL',
                                       'PROSPECT_SCORE_MODEL')), 'a model is set in the environment')
    def test_haiku_stays_on_5_5(self):
        for name in ('AI_MODEL', 'AGENT_ANTHROPIC_MODEL', 'PLAN_SUGGESTIONS_MODEL', 'PROSPECT_SCORE_MODEL'):
            self.assertEqual(getattr(settings, name), HAIKU, name)

    def test_kit_fallbacks(self):
        with override_settings(AI_SMART_MODEL='', AI_MODEL=''):
            self.assertEqual(claude.smart_model(), SONNET)
            self.assertEqual(claude.fast_model(), HAIKU)

    def test_no_code_default_left_on_sonnet_or_opus_5_5(self):
        """(5.5 IDs stay only in the price table, for past spend, and in tests of old paused runs.)"""
        root = settings.BASE_DIR
        for rel in ('attnd/settings.py', 'attnd/claude.py', 'agent/providers.py', 'agent/loop.py', 'studio/ai.py',
                    'prospects/discover.py'):
            with open(os.path.join(root, rel), encoding='utf-8') as f:
                lines = [ln for ln in f if ('claude-sonnet-5-5' in ln or 'claude-opus-5-5' in ln)
                         and not ln.strip().startswith("'claude-")]  # (the price rows)
            self.assertEqual(lines, [], rel)

    def test_5_6_prices(self):
        from attnd.ai import token_cost
        self.assertEqual(settings.STUDIO_PRICES['claude-sonnet-5-6'], (2.0, 10.0))
        self.assertEqual(settings.STUDIO_PRICES['claude-opus-5-6'], (4.0, 20.0))
        for old in ('claude-sonnet-5-5', 'claude-opus-5-5'):  # past spend still prices
            self.assertIn(old, settings.STUDIO_PRICES)
        self.assertEqual(str(token_cost(SONNET, 1_000_000, 1_000_000)), '12.0')
        self.assertEqual(token_cost(SONNET, 1_000_000, 0, 1_000_000), token_cost(SONNET, 100_000, 0))


class SchemaEnforcementTests(TestCase):
    def ask(self, *answers, **kw):
        with fake_claude(*answers) as fake:
            out = claude.structured(system='s', content='c', schema=SCHEMA, model=SONNET, **kw)
        return out, fake

    def test_discarded_and_sent_once_more(self):
        # The failed reply's text parses as JSON: it must not be used.
        (data, cost), fake = self.ask(reply({'name': 'WRONG'}, stop='schema_enforcement_failed'), reply({'name': 'A'}))
        self.assertEqual(data, {'name': 'A'})
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(fake.calls[0], fake.calls[1])  # the same request
        (_, one), _fake = self.ask(reply({'name': 'A'}))
        self.assertEqual(cost, one * 2)  # the failed call is billed and counted

    def test_twice_is_an_error_and_never_parsed(self):
        with self.assertRaisesMessage(claude.ClaudeError, 'did not match'), self.assertLogs('attnd.claude', 'WARNING'):
            self.ask(reply({'name': 'WRONG'}, stop='schema_enforcement_failed'))

    def test_a_submit_tool_call_is_never_run(self):
        from attnd.testing import tool_reply
        with self.assertRaises(claude.ClaudeError), self.assertLogs('attnd.claude', 'WARNING'):
            self.ask(tool_reply({'name': 'half'}, stop='schema_enforcement_failed'))

    def test_message_raises(self):
        with fake_claude(reply('{"x": 1}', stop='schema_enforcement_failed')), self.assertRaises(claude.ClaudeError), \
                self.assertLogs('attnd.claude', 'WARNING'):
            claude.message(system='s', messages=[{'role': 'user', 'content': 'c'}], model=SONNET)


class RequestShapeTests(TestCase):
    def test_no_thinking_settings_and_an_explicit_effort(self):
        with fake_claude(reply({'name': 'A'})) as fake:
            claude.structured(system='s', content='c', schema=SCHEMA, model=SONNET, effort='low')
            claude.message(system='s', messages=[{'role': 'user', 'content': 'c'}], model=SONNET, effort='medium')
        for body in fake.calls:
            self.assertEqual(body['model'], SONNET)
            self.assertEqual(thinking_settings(body), [])
            self.assertIn(body['output_config']['effort'], ('low', 'medium', 'high', 'xhigh', 'max'))

    def test_prospect_search_on_sonnet_5_6(self):
        """The web search: Sonnet 5.6 at an explicit medium effort, room for thinking, an append-only history across
        pause_turn (the earlier paused turns stay, unchanged, in order)."""
        from types import SimpleNamespace

        from prospects import discover
        usage = SimpleNamespace(input_tokens=10, output_tokens=0, cache_read_input_tokens=0,
                                cache_creation_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=1))

        def paused(n):
            block = {'type': 'thinking', 'thinking': '', 'signature': f'sig{n}'}
            return SimpleNamespace(stop_reason='pause_turn', usage=usage,
                                   content=[SimpleNamespace(type='thinking', model_dump=lambda **k: dict(block))])
        done = SimpleNamespace(stop_reason='end_turn', usage=usage,
                               content=[SimpleNamespace(type='text', text='{"candidates": []}')])
        tool = {'type': 'web_search_20260209', 'name': 'web_search'}
        with fake_claude(paused(1), paused(2), done) as fake:
            data, _cost, model = discover.respond('I', 'U', discover.SEARCH_SCHEMA, 'x', web_search=tool)
        self.assertEqual((data, model), ({'candidates': []}, SONNET))
        for body in fake.calls:
            self.assertEqual(body['model'], SONNET)
            self.assertEqual(body['output_config'], {'effort': 'medium'})
            self.assertGreaterEqual(body['max_tokens'], 16000)
            self.assertEqual(thinking_settings({k: v for k, v in body.items() if k != 'messages'}), [])
        third = fake.calls[2]['messages']
        self.assertEqual([m['role'] for m in third], ['user', 'assistant', 'assistant'])
        self.assertEqual([m['content'][0]['signature'] for m in third[1:]], ['sig1', 'sig2'])
        self.assertEqual(fake.calls[1]['messages'], third[:2])  # each request extends the one before

    def test_studio_on_sonnet_5_6(self):
        """Studio: effort high set explicitly (Sonnet 5.5's default; 5.6's is medium), no thinking settings,
        server-side fallbacks, and a schema_enforcement_failed reply discarded and sent once more."""
        from types import SimpleNamespace

        from studio import agent, ai
        sent = []
        replies = [{'stop_reason': 'schema_enforcement_failed', 'content': [
                       {'type': 'tool_use', 'id': 'bad', 'name': 'write_file', 'input': {'path': 'x'}}]},
                   {'model': SONNET, 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Done.'}],
                    'usage': {'input_tokens': 1, 'output_tokens': 1}}]

        class Api:
            class messages:
                @staticmethod
                def stream(**kwargs):
                    sent.append(kwargs)
                    data = replies.pop(0)

                    class Stream:
                        def __enter__(self):
                            return SimpleNamespace(get_final_message=lambda: SimpleNamespace(
                                model_dump=lambda **kw: data))

                        def __exit__(self, *a):
                            return False
                    return Stream()

        with override_settings(ANTHROPIC_API_KEY='sk-ant-test', STUDIO_ANTHROPIC_MODEL=SONNET), \
                mock.patch('attnd.claude.client', return_value=Api()), self.assertLogs('studio.ai', 'WARNING'):
            provider = ai.AnthropicProvider()
            turn = provider.chat('SYSTEM', provider.start('hi'), agent.TOOLS)
        self.assertEqual((turn.text, turn.calls), ('Done.', []))  # the failed reply's call never surfaced
        self.assertEqual(len(sent), 2)
        for body in sent:
            self.assertEqual(body['model'], SONNET)
            self.assertEqual(body['output_config'], {'effort': 'high'})
            self.assertEqual(body['extra_body'], {'fallbacks': 'default'})
            self.assertEqual(thinking_settings(body), [])
            for tool in body['tools']:
                self.assertEqual(non_standard_keywords(tool['input_schema']), [], tool['name'])
        replies[:] = [{'stop_reason': 'schema_enforcement_failed', 'content': []}] * 2
        sent.clear()
        with override_settings(ANTHROPIC_API_KEY='sk-ant-test', STUDIO_ANTHROPIC_MODEL=SONNET), \
                mock.patch('attnd.claude.client', return_value=Api()), self.assertLogs('studio.ai', 'WARNING'), \
                self.assertRaisesMessage(ai.AIError, 'did not match'):
            ai.AnthropicProvider().chat('SYSTEM', [{'role': 'user', 'content': 'hi'}], agent.TOOLS)


class SchemaKeywordTests(SimpleTestCase):
    def test_the_walk_finds_nullable(self):
        bad = {'type': 'object', 'properties': {'a': {'type': 'string', 'nullable': True}}}
        self.assertEqual(non_standard_keywords(bad), [('$.properties.a', 'nullable')])
        self.assertEqual(non_standard_keywords(claude.nullable({'type': 'string'})), [])

    def test_every_structured_schema_is_plain_json_schema(self):
        from console.places import FILL_SCHEMA
        from events import about_summary, place_images, plan_suggestions, theme_ai
        from prospects import discover
        from scrape import detail_fill, service
        from studio import safety
        from studio.assets import DESCRIBE_SCHEMA
        schemas = {'scrape EVENT_SCHEMA': service.EVENT_SCHEMA, 'scrape TAGS_SCHEMA': service.TAGS_SCHEMA,
                   'detail_fill': detail_fill._schema(), 'place_images': place_images.CHECK_SCHEMA,
                   'plan_suggestions': plan_suggestions.SCHEMA, 'theme_ai': theme_ai.SCHEMA,
                   'about_summary': about_summary.SCHEMA, 'studio safety': safety.SCHEMA,
                   'studio describe': DESCRIBE_SCHEMA, 'console fill': FILL_SCHEMA,
                   'prospects search': discover.SEARCH_SCHEMA, 'prospects enrich': discover.ENRICH_SCHEMA}
        for name, schema in schemas.items():
            self.assertEqual(non_standard_keywords(claude.adapt_schema(schema)), [], name)
