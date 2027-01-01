"""The old Heroku copies' forwarder (attnd/forward.py)."""
import asyncio

import httpx
from django.test import SimpleTestCase

from attnd.forward import Forwarder


def ask(handler, method='GET', path='/a/', query=b'', headers=(), body=b''):
    async def run():
        sent, parts = [], [{'type': 'http.request', 'body': body}]

        async def receive():
            return parts.pop(0)

        async def send(message):
            sent.append(message)
        app = Forwarder('app.azurewebsites.net', transport=httpx.MockTransport(handler))
        await app({'type': 'http', 'method': method, 'path': path, 'raw_path': path.encode(), 'query_string': query,
                   'headers': [(b'host', b'attnd.app'), *headers]}, receive, send)
        return sent[0]['status'], sent[0]['headers'], b''.join(m.get('body', b'') for m in sent[1:])
    return asyncio.run(run())


class ForwarderTests(SimpleTestCase):
    def test_request_and_answer_pass_unchanged(self):
        seen = {}

        async def azure(request):
            seen.update(url=request.url, host=request.headers.get_list('host'), auth=request.headers['authorization'],
                        sni=request.extensions['sni_hostname'], body=await request.aread(), te='te' in request.headers)
            return httpx.Response(401, headers=[('set-cookie', 'a=1'), ('set-cookie', 'b=2'), ('connection', 'close')],
                                  stream=httpx.ByteStream(b'no'))
        status, headers, body = ask(azure, 'POST', '/mcp%20x', b'q=%2F1', body=b'{"a":1}', headers=[
            (b'authorization', b'Bearer t'), (b'content-length', b'7'), (b'te', b'trailers')])
        self.assertEqual((status, body), (401, b'no'))
        self.assertEqual([v for k, v in headers if k == b'set-cookie'], [b'a=1', b'b=2'])
        self.assertNotIn(b'connection', dict(headers))
        self.assertEqual(str(seen['url']), 'https://app.azurewebsites.net/mcp%20x?q=%2F1')
        self.assertEqual((seen['host'], seen['sni'], seen['auth'], seen['body'], seen['te']),
                         (['attnd.app'], 'attnd.app', 'Bearer t', b'{"a":1}', False))

    def test_redirects_are_the_visitors(self):
        status, headers, _ = ask(lambda r: httpx.Response(302, headers={'location': '/b/'},
                                                            stream=httpx.ByteStream(b'')))
        self.assertEqual((status, dict(headers)[b'location']), (302, b'/b/'))

    def test_http_goes_to_https(self):
        status, headers, _ = ask(None, query=b'x=1', headers=[(b'x-forwarded-proto', b'http')])
        self.assertEqual((status, dict(headers)[b'location']), (301, b'https://attnd.app/a/?x=1'))

    def test_azure_unreachable_is_502(self):
        def down(request):
            raise httpx.ConnectError('no')
        with self.assertLogs('attnd.forward', 'WARNING'):
            self.assertEqual(ask(down)[0], 502)
