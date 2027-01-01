"""Only for the switched-off Heroku copies (docs/ops/azure.md → The old Heroku copies): with FORWARD_TO set to an Azure
app's own address, attnd/asgi.py serves this instead of the site. Every request goes on to Azure under the name it was
asked for and the answer comes back as it is, so somebody whose DNS still gives Heroku's address gets the real site
instead of an old copy with another database. Nothing is stored or logged here. Remove it with the Heroku apps."""
import logging

import httpx

logger = logging.getLogger('attnd.forward')

# RFC 9110 §7.6.1: these belong to one connection, and are never passed on.
HOP_BY_HOP = {b'connection', b'keep-alive', b'proxy-authenticate', b'proxy-authorization', b'te', b'trailer',
              b'transfer-encoding', b'upgrade'}


class Forwarder:
    def __init__(self, target, transport=None):
        self.target = target
        self.transport = transport  # tests
        self._client = None

    @property
    def client(self):  # made inside the running event loop
        if self._client is None:
            self._client = httpx.AsyncClient(
                transport=self.transport, follow_redirects=False, trust_env=False,
                timeout=httpx.Timeout(None, connect=10), limits=httpx.Limits(max_connections=None))
        return self._client

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            while True:
                message = await receive()
                await send({'type': message['type'] + '.complete'})
                if message['type'] == 'lifespan.shutdown':
                    return
        if scope['type'] != 'http':
            return
        given = [(k.lower(), v) for k, v in scope['headers']]
        host = dict(given).get(b'host', b'').decode('latin-1').split(':')[0].lower()
        path = (scope.get('raw_path') or scope['path'].encode()).split(b'?')[0]
        query = scope.get('query_string', b'')
        target = path + (b'?' + query if query else b'')
        if dict(given).get(b'x-forwarded-proto') == b'http':
            return await self._plain(send, 301, [(b'location', b'https://' + host.encode() + target)])
        headers = [(k, v) for k, v in given if k not in HOP_BY_HOP]
        has_body = any(k in (b'content-length', b'transfer-encoding') for k, _ in given)

        async def body():
            more = True
            while more:
                message = await receive()
                if message['type'] != 'http.request':
                    raise httpx.ReadError('the client went away')
                more = message.get('more_body', False)
                if message.get('body'):
                    yield message['body']

        started = False
        try:
            # Connects to Azure's own address, but asks for (and checks the certificate of) the name the visitor used.
            request = httpx.Request(
                scope['method'], httpx.URL(scheme='https', host=self.target, raw_path=target), headers=headers,
                content=body() if has_body else None,
                extensions={'sni_hostname': host, 'timeout': self.client.timeout.as_dict()})
            answer = await self.client.send(request, stream=True)
            try:
                await send({'type': 'http.response.start', 'status': answer.status_code,
                            'headers': [(k.lower(), v) for k, v in answer.headers.raw if k.lower() not in HOP_BY_HOP]})
                started = True
                async for chunk in answer.aiter_raw():
                    await send({'type': 'http.response.body', 'body': chunk, 'more_body': True})
                await send({'type': 'http.response.body', 'body': b''})
            finally:
                await answer.aclose()
        except httpx.HTTPError as error:
            logger.warning('forward failed: %s', type(error).__name__)
            if started:
                raise  # the server closes the connection: the visitor sees a cut answer, not a complete one
            await self._plain(send, 502, [])

    @staticmethod
    async def _plain(send, status, headers):
        await send({'type': 'http.response.start', 'status': status, 'headers': [*headers, (b'content-length', b'0')]})
        await send({'type': 'http.response.body', 'body': b''})
