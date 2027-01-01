"""Azure services, used when the site runs there (docs/ops/azure.md): files in Blob Storage and email through
Communication Services, both over their REST APIs.

    BlobStorage          Django's storage for AZURE_STORAGE_ACCOUNT; the site's own identity opens it, no key
    send_email(message)  one Django email through ACS_CONNECTION_STRING

The container is private. Its files are served by attnd/media.py under MEDIA_URL.
"""
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import threading
import time
import uuid
from email.utils import formatdate, parseaddr
from functools import lru_cache
from urllib.parse import quote, urlsplit

import httpx
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

CONTAINER = 'media'
BLOB_VERSION = '2023-11-03'
EMAIL_VERSION = '2023-03-31'
_lock = threading.Lock()
_token = {'value': '', 'until': 0.0}


@lru_cache(maxsize=1)
def client():
    return httpx.Client(timeout=30)


def storage_token():
    """An access token of the site's managed identity, which App Service hands out inside the container."""
    with _lock:
        if time.time() > _token['until'] - 300:
            answer = client().get(os.environ['IDENTITY_ENDPOINT'],
                                  params={'resource': 'https://storage.azure.com/', 'api-version': '2019-08-01'},
                                  headers={'X-IDENTITY-HEADER': os.environ['IDENTITY_HEADER']})
            answer.raise_for_status()
            got = answer.json()
            _token.update(value=got['access_token'], until=float(got['expires_on']))
        return _token['value']


def blob(method, name, *, content=None, headers=None, stream=False):
    """The response for one blob. 404 is an answer; every other error raises."""
    url = f'https://{settings.AZURE_STORAGE_ACCOUNT}.blob.core.windows.net/{CONTAINER}/{quote(name)}'
    request = client().build_request(method, url, content=content, headers={
        'Authorization': f'Bearer {storage_token()}', 'x-ms-version': BLOB_VERSION, **(headers or {})})
    answer = client().send(request, stream=stream)
    if answer.status_code >= 400 and answer.status_code not in (404, 416):
        answer.close()
        answer.raise_for_status()
    return answer


@deconstructible
class BlobStorage(Storage):
    def _open(self, name, mode='rb'):
        answer = blob('GET', name)
        if answer.status_code == 404:
            raise FileNotFoundError(name)
        return ContentFile(answer.content, name=name)

    def _save(self, name, content):
        name = name.replace('\\', '/')
        content.seek(0)
        kind = getattr(content, 'content_type', None) or mimetypes.guess_type(name)[0] or 'application/octet-stream'
        blob('PUT', name, content=content.read(), headers={'x-ms-blob-type': 'BlockBlob', 'x-ms-blob-content-type': kind})
        return name

    def exists(self, name):
        return blob('HEAD', name).status_code != 404

    def size(self, name):
        return int(blob('HEAD', name).headers['Content-Length'])

    def delete(self, name):
        blob('DELETE', name)

    def url(self, name):
        return f'{settings.SITE_URL}{settings.MEDIA_URL}{quote(name)}'


def connection_parts():
    """(endpoint, key) of ACS_CONNECTION_STRING, `endpoint=https://…/;accesskey=…`."""
    parts = dict(p.split('=', 1) for p in settings.ACS_CONNECTION_STRING.split(';') if '=' in p)
    return parts['endpoint'].rstrip('/'), parts['accesskey']


def email_body(message):
    """Communication Services' JSON for one Django message. It sets Message-ID itself."""
    def people(addresses):
        return [{'address': address, **({'displayName': name} if name else {})}
                for name, address in map(parseaddr, addresses)]
    html = next((a[0] for a in getattr(message, 'alternatives', []) if a[1] == 'text/html'), None)
    body = {'senderAddress': parseaddr(message.from_email)[1],
            'recipients': {'to': people(message.to), 'cc': people(message.cc), 'bcc': people(message.bcc)},
            'content': {'subject': message.subject, 'plainText': message.body, **({'html': html} if html else {})},
            'replyTo': people(message.reply_to or []),
            'headers': {k: str(v) for k, v in message.extra_headers.items() if k.lower() != 'message-id'},
            'attachments': [],
            'userEngagementTrackingDisabled': True}
    for name, content, kind in message.attachments:
        data = content.encode() if isinstance(content, str) else content
        body['attachments'].append({'name': name, 'contentType': kind or 'application/octet-stream',
                                    'contentInBase64': base64.b64encode(data).decode()})
    return body


def signed_headers(method, url, body, key, date=None):
    """Communication Services' HMAC signature over the path, the date, the host and the body's hash."""
    parts, date = urlsplit(url), date or formatdate(usegmt=True)
    digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
    text = f'{method}\n{parts.path}?{parts.query}\n{date};{parts.netloc};{digest}'
    signature = base64.b64encode(hmac.new(base64.b64decode(key), text.encode(), hashlib.sha256).digest()).decode()
    return {'x-ms-date': date, 'x-ms-content-sha256': digest,
            'Authorization': f'HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={signature}'}


def email_key_works():
    """Asks for an email that doesn't exist: 404 means that the signature was accepted."""
    endpoint, key = connection_parts()
    url = f'{endpoint}/emails/operations/{uuid.uuid4()}?api-version={EMAIL_VERSION}'
    return client().get(url, headers=signed_headers('GET', url, b'', key)).status_code not in (401, 403)


def refusal(error):
    """(status, seconds to wait that Azure named or 0) of an error of send_email; status 0: no connection. None for
    any other error."""
    if isinstance(error, httpx.HTTPStatusError):
        asked = error.response.headers.get('Retry-After', '')
        return error.response.status_code, int(asked) if asked.isdigit() else 0
    return (0, 0) if isinstance(error, httpx.TransportError) else None


def send_email(message):
    endpoint, key = connection_parts()
    url = f'{endpoint}/emails:send?api-version={EMAIL_VERSION}'
    body = json.dumps(email_body(message)).encode()
    headers = {'Content-Type': 'application/json', **signed_headers('POST', url, body, key)}
    # The delivery reports name this id, and the Emails log has it in the Message-ID (console/mail.py).
    message_id = message.extra_headers.get('Message-ID', '').strip('<>').split('@')[0]
    if message_id:
        headers['Operation-Id'] = message_id
    answer = client().post(url, content=body, headers=headers)
    answer.raise_for_status()
