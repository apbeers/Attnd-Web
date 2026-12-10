"""The MCP protocol layer (official `mcp` SDK, docs/web/mcp-design.md): one low-level server whose handlers only translate
between the SDK's types and mcp_server/service.py, and the ASGI app attnd/asgi.py mounts at ``/mcp``.

* Streamable HTTP, **stateless with JSON responses**: every POST is answered on its own (no SSE, no sessions), so
  any web dyno can answer any request and nothing waits on the event loop. The SDK serves every protocol version
  it knows (the 2025-11-25 handshake and the 2026-07-28 single-exchange form).
* **Approving always-ask actions in the chat** (MCP elicitation, docs/web/mcp.md): a 2026-07-28 client that declares
  `elicitation` gets an `InputRequiredResult` and retries with the person's answer (stateless, any dyno). A
  handshake-era client that declared `elicitation` at initialize gets a **stateful session with SSE responses** of
  its own (in this process's memory), so the server can send `elicitation/create` in the middle of the call;
  every other client is served exactly as before. No answer, no back-channel or any failure → the confirmation link.
* **Auth first**: the bearer token is checked (mcp_server/grants.py) before the SDK sees the request. Without a
  usable token the answer is ``401`` with ``WWW-Authenticate: Bearer resource_metadata=… scope="mcp"`` (RFC 9728),
  which is how Claude finds the OAuth server.
* The person is passed to the handlers in a context variable; the Django work runs in a worker thread and gives its
  database connection back afterwards.
"""

import asyncio
import contextvars
import json
import logging
from urllib.parse import urlsplit

import anyio
import mcp.types as t
from asgiref.sync import sync_to_async
from django.conf import settings
from mcp.server.lowlevel.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types.version import is_version_at_least

from mcp_server import grants, service

logger = logging.getLogger('attnd.mcp')

PRINCIPAL = contextvars.ContextVar('attnd_mcp_principal', default=None)
SCOPE_KEY = 'attnd.mcp_principal'  # the ASGI scope carries the person too: stateful sessions run handlers elsewhere
APPS_EXTENSION = 'io.modelcontextprotocol/ui'
INPUT_REQUIRED_VERSION = '2026-07-28'
# Heroku's router closes a response that sends nothing for 55 s: the chat's prompt waits a little less, then the
# call returns the confirmation link (still valid).
ELICIT_SECONDS = 45
MAX_PEEK = 1024 * 1024  # bytes of a sessionless POST read to see whether it is an initialize declaring elicitation


def _closing(fn):
    """Run Django work off the event loop and give the database connection back to the pool afterwards."""
    def run(*args, **kwargs):
        from django.db import close_old_connections, connections
        if settings.TESTING:  # a test's connection holds its transaction: leave it alone
            return fn(*args, **kwargs)
        close_old_connections()
        try:
            return fn(*args, **kwargs)
        finally:
            connections.close_all()
    return sync_to_async(run, thread_sensitive=settings.TESTING)


def _principal(ctx=None):
    request = getattr(ctx, 'request', None)
    principal = (getattr(request, 'scope', None) or {}).get(SCOPE_KEY) or PRINCIPAL.get()
    if principal is None:  # the ASGI app always sets it; a handler without it is a bug, not a client error
        raise RuntimeError('MCP request without a principal')
    return principal


async def list_tools(ctx, params):
    defs = await _closing(service.tools)(_principal(ctx).user)
    return t.ListToolsResult.model_validate({'tools': defs})


def _tool_result(out):
    result = {'content': [{'type': 'text', 'text': out['text']}], 'isError': bool(out['is_error'])}
    if out.get('image'):  # a data page that is an image (a QR code): MCP image content
        result['content'].append({'type': 'image', **out['image']})
    if out.get('structured') is not None:
        result['structuredContent'] = out['structured']
    return t.CallToolResult.model_validate(result)


def _can_elicit(ctx):
    """The client declared form elicitation (a bare `elicitation: {}` counts as form; url-only doesn't)."""
    caps = ctx.session.client_capabilities
    elicitation = caps.elicitation if caps is not None else None
    return elicitation is not None and (elicitation.form is not None or elicitation.url is None)


def _modern(ctx):
    return bool(ctx.protocol_version) and is_version_at_least(ctx.protocol_version, INPUT_REQUIRED_VERSION)


def _answer(response):
    """(action, content) from an ElicitResult, whatever model the SDK parsed it into."""
    if response is None:
        return None, None
    data = response if isinstance(response, dict) else response.model_dump(by_alias=True, exclude_none=True)
    return data.get('action'), data.get('content')


async def call_tool(ctx, params):
    principal = _principal(ctx)
    args = dict(params.arguments or {})
    if params.request_state is not None:  # 2026-07-28: the retry carrying the person's answer
        return await _retry(ctx, params, principal, args)
    out = await _closing(service.call)(principal, params.name, args)
    if out.get('step') is not None:
        return await _ask_in_chat(ctx, params, principal, out)
    return _tool_result(out)


async def _ask_in_chat(ctx, params, principal, out):
    """An always-ask action is waiting: ask the person in the chat where the client can, else give the link."""
    name, protocol = params.name, ctx.protocol_version or ''
    if not _can_elicit(ctx):
        await _closing(service.note)(name, 'link', 'no_capability', protocol)
        return _tool_result(out)
    prompt = await _closing(service.approval_prompt)(principal, out['step'])
    if prompt is None:
        await _closing(service.note)(name, 'link', 'guarded', protocol)
        return _tool_result(out)
    message, schema = prompt
    if _modern(ctx):  # stateless: the client asks the person, then retries the call with the answer
        state = await _closing(service.approval_state)(principal, out['step'], name)
        return t.InputRequiredResult(
            input_requests={service.APPROVAL_KEY: t.ElicitRequest(
                params=t.ElicitRequestFormParams(message=message, requested_schema=schema))},
            request_state=state)
    if not ctx.session.can_send_request:  # the stateless handshake path: nowhere for an answer to land
        await _closing(service.note)(name, 'link', 'no_back_channel', protocol)
        return _tool_result(out)
    try:
        with anyio.fail_after(ELICIT_SECONDS):
            response = await ctx.session.elicit_form(message, schema, related_request_id=ctx.request_id)
    except TimeoutError:  # Not logged: here; service.note logs the timeout
        await _closing(service.note)(name, 'link', 'timeout', protocol)
        return _tool_result(out)
    except Exception:  # the link fallback; the traceback goes to the Python log (server.log)
        logger.warning('mcp elicitation failed for %s', name, exc_info=True)
        await _closing(service.note)(name, 'link', 'error', protocol)
        return _tool_result(out)
    action, content = _answer(response)
    return _tool_result(await _closing(service.answer_from_chat)(principal, out['step'], action, content, protocol))


async def _retry(ctx, params, principal, args):
    """2026-07-28: the client retried a call we answered with InputRequiredResult. The signed state names the
    waiting step; the answer comes from the client's prompt (inputResponses), which no tool argument can supply."""
    name, protocol = params.name, ctx.protocol_version or ''
    step = await _closing(service.step_from_state)(principal, name, args, params.request_state)
    if step is None:
        await _closing(service.note)(name, 'chat', 'stale', protocol)
        return _tool_result({'text': 'That approval is no longer valid. Nothing was changed; ask again.',
                             'structured': None, 'is_error': True})
    response = (params.input_responses or {}).get(service.APPROVAL_KEY)
    if response is None:  # no answer yet (spec: ask again rather than fail)
        prompt = await _closing(service.approval_prompt)(principal, step.pk)
        if prompt is not None and _can_elicit(ctx):
            message, schema = prompt
            return t.InputRequiredResult(
                input_requests={service.APPROVAL_KEY: t.ElicitRequest(
                    params=t.ElicitRequestFormParams(message=message, requested_schema=schema))},
                request_state=params.request_state)
        action, content = 'cancel', None
    else:
        action, content = _answer(response)
    return _tool_result(await _closing(service.answer_from_chat)(principal, step.pk, action, content, protocol))


async def list_resources(ctx, params):
    return t.ListResourcesResult.model_validate({'resources': service.resources()})


async def read_resource(ctx, params):
    try:
        content = await _closing(service.read_resource)(str(params.uri))
    except service.ToolError as exc:
        from mcp.shared.exceptions import MCPError
        raise MCPError(code=-32002, message=str(exc)) from exc
    return t.ReadResourceResult.model_validate({'contents': [content]})


def build_server():
    server = Server('attnd', version='1', title='Attnd', instructions=service.instructions(),
                    website_url=settings.SITE_URL, on_list_tools=list_tools, on_call_tool=call_tool,
                    on_list_resources=list_resources, on_read_resource=read_resource)
    server.extensions = {APPS_EXTENSION: {'mimeTypes': [service.APP_MIME_TYPE]}}
    return server


def _security():
    host = urlsplit(settings.SITE_URL).netloc
    hosts = [host]
    if settings.DEBUG or settings.TESTING:
        hosts += ['localhost:*', '127.0.0.1:*', 'testserver', 'localhost', '127.0.0.1']
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts,
        allowed_origins=[settings.SITE_URL, 'https://claude.ai', 'https://claude.com'])


def challenge(error=''):
    """The 401's WWW-Authenticate value (RFC 6750 + RFC 9728)."""
    metadata = settings.SITE_URL + '/.well-known/oauth-protected-resource' + urlsplit(settings.MCP_RESOURCE_URL).path
    parts = [f'resource_metadata="{metadata}"', 'scope="mcp"']
    if error:
        parts.insert(0, f'error="{error}"')
    return 'Bearer ' + ', '.join(parts)


async def _json(send, status, body, headers=()):
    data = json.dumps(body).encode()
    await send({'type': 'http.response.start', 'status': status,
                'headers': [(b'content-type', b'application/json'), (b'content-length', str(len(data)).encode()),
                            (b'cache-control', b'no-store'), *headers]})
    await send({'type': 'http.response.body', 'body': data})


def _wants_elicitation(body):
    """A sessionless POST that is an `initialize` declaring the elicitation capability (handshake era)."""
    try:
        message = json.loads(body)
    except (ValueError, UnicodeDecodeError):  # Not logged: the SDK answers a malformed body itself
        return False
    if not isinstance(message, dict) or message.get('method') != 'initialize':
        return False
    params = message.get('params')
    caps = params.get('capabilities') if isinstance(params, dict) else None
    return isinstance(caps, dict) and isinstance(caps.get('elicitation'), dict)


async def _read_body(receive):
    """The whole request body (up to MAX_PEEK + 1 bytes kept) and a `receive` that replays it for the SDK."""
    chunks, size, more = [], 0, True
    while more:
        message = await receive()
        if message['type'] != 'http.request':
            return None, receive  # the client went away; let the SDK see it
        chunks.append(message.get('body', b''))
        size += len(chunks[-1])
        more = message.get('more_body', False)
    body = b''.join(chunks)
    replayed = False

    async def replay():
        nonlocal replayed
        if not replayed:
            replayed = True
            return {'type': 'http.request', 'body': body, 'more_body': False}
        return await receive()
    return (body if size <= MAX_PEEK else None), replay


class McpApp:
    """ASGI app for ``/mcp``: auth, then the SDK's Streamable HTTP handler: stateless JSON for everyone, except a
    handshake-era client that declared `elicitation` at initialize, which gets a stateful SSE session (in this
    process's memory) so an always-ask call can show the approval prompt in the chat."""

    def __init__(self):
        self.manager = None  # stateless, JSON responses (as before)
        self.sessions = None  # stateful, SSE responses: only clients that can answer elicitation/create
        self.owners = {}  # session id → the grant that opened it (a session answers to that connection only)
        self._ready = None

    async def _keep_running(self):
        async with self.manager.run(), self.sessions.run():
            self._ready.set()
            await asyncio.Event().wait()  # for the life of the process

    async def _started(self):
        if self.manager is None:
            self.manager = StreamableHTTPSessionManager(app=build_server(), json_response=True, stateless=True,
                                                        security_settings=_security())
            self.sessions = StreamableHTTPSessionManager(app=build_server(), json_response=False, stateless=False,
                                                         security_settings=_security())
            self._ready = asyncio.Event()
            self._task = asyncio.get_running_loop().create_task(self._keep_running())
        await self._ready.wait()

    def _remember(self, send, grant_id):
        """Wrap `send` to note which grant a new stateful session belongs to."""
        async def wrapped(message):
            if message['type'] == 'http.response.start':
                sid = dict(message.get('headers') or []).get(b'mcp-session-id')
                if sid:
                    live = getattr(self.sessions, '_server_instances', None)
                    if live is not None and len(self.owners) > 1000:  # drop sessions that have ended
                        self.owners = {k: v for k, v in self.owners.items() if k in live}
                    self.owners[sid.decode('latin-1')] = grant_id
            await send(message)
        return wrapped

    async def __call__(self, scope, receive, send):
        if not settings.MCP_ENABLED:
            return await _json(send, 404, {'error': 'not_found'})
        headers = dict(scope.get('headers') or [])
        auth = headers.get(b'authorization', b'').decode('latin-1')
        token = auth[7:].strip() if auth[:7].lower() == 'bearer ' else ''
        principal = await _closing(grants.principal)(token) if token else None
        if principal is None:
            return await _json(send, 401, {'error': 'invalid_token' if token else 'unauthorized',
                                           'error_description': 'Connect to Attnd first (OAuth).'},
                               headers=[(b'www-authenticate', challenge('invalid_token' if token else '').encode())])
        await self._started()
        manager = self.manager
        session_id = headers.get(b'mcp-session-id', b'').decode('latin-1')
        if session_id:  # only the stateful manager hands out session ids
            owner = self.owners.get(session_id)
            if owner is not None and owner != principal.grant.pk:
                return await _json(send, 404, {'error': 'not_found'})
            manager = self.sessions  # an unknown id (e.g. after a restart) gets the SDK's 404: the client starts over
        elif scope.get('method') == 'POST':
            body, receive = await _read_body(receive)
            if body is not None and _wants_elicitation(body):
                manager, send = self.sessions, self._remember(send, principal.grant.pk)
        scope = {**scope, SCOPE_KEY: principal}
        reset = PRINCIPAL.set(principal)
        try:
            await manager.handle_request(scope, receive, send)
        finally:
            PRINCIPAL.reset(reset)


class Router:
    """In front of the site's ASGI app: ``/mcp`` goes to the MCP server, everything else to Django as before."""

    def __init__(self, app, mcp_app=None):
        self.app = app
        self.mcp = mcp_app or McpApp()

    def __getattr__(self, name):  # the wrapped app's own attributes (e.g. the long-poll waiters in tests)
        return getattr(self.app, name)

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope.get('path') in ('/mcp', '/mcp/'):
            return await self.mcp(scope, receive, send)
        return await self.app(scope, receive, send)
