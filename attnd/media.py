"""Uploaded files and resized images at MEDIA_URL when they live in Azure Blob Storage (docs/ops/azure.md).

    /media/<name>                          the file, with byte ranges (videos)
    /media/v/<signature>/<size>/<name>     a raster image at that size, made once with Pillow and kept in variants/

The signature lets only sizes through that our own pages and the API asked for. Names never change their content, so
everything may be cached for a year. People upload these files, so nothing in them may run on our domain: they come with
a sandbox policy, and what isn't an image, a video or a PDF is a download.
"""
import hashlib
import hmac
import io
import mimetypes
import re

from django.conf import settings
from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.views.decorators.http import require_safe

from attnd import azure

SIZE = re.compile(r'^(\d{1,5})x(\d{1,5})(c?)$')
PASSED_ON = ('Content-Length', 'Content-Range', 'Accept-Ranges', 'ETag')


def signature(size, name, secret=None):
    text = f'attnd.media:{size}:{name}'.encode()
    return hmac.new((secret or settings.SECRET_KEY).encode(), text, hashlib.sha256).hexdigest()[:20]


def variant_url(name, width, height, crop):
    from urllib.parse import quote
    size = f'{int(width)}x{int(height or 0)}{"c" if crop and height else ""}'
    return f'{settings.SITE_URL}{settings.MEDIA_URL}v/{signature(size, name)}/{size}/{quote(name)}'


def resized(data, width, height, crop):
    """JPEG bytes at most `width` × `height` (0 = any), or exactly that with `crop`."""
    from PIL import Image, ImageOps
    image = Image.open(io.BytesIO(data))
    image.draft('RGB', (width, height or width * 4))  # a large photo is decoded near the size it is needed in
    image = ImageOps.exif_transpose(image)
    if image.mode != 'RGB':
        rgba = image.convert('RGBA')
        image = Image.new('RGB', rgba.size, (255, 255, 255))
        image.paste(rgba, mask=rgba.split()[-1])
    if crop and height:
        image = ImageOps.fit(image, (width, height))
    else:
        image.thumbnail((width, height or 10 ** 5))
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=80, optimize=True, progressive=True)
    return out.getvalue()


def _headers(response, name):
    kind = response['Content-Type']
    response['Cache-Control'] = 'public, max-age=31536000, immutable'
    response['Access-Control-Allow-Origin'] = '*'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    if not kind.startswith(('image/', 'video/', 'application/pdf')):
        response['Content-Disposition'] = 'attachment'
    return response


@require_safe
def variant(request, sign, size, name):
    match = SIZE.match(size)
    secrets = [settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS]
    if not match or not any(hmac.compare_digest(signature(size, name, s), sign) for s in secrets):
        raise Http404
    kept = f'variants/{size}/{name}'
    found = azure.blob('GET', kept)
    if found.status_code == 404:
        original = azure.blob('GET', name)
        if original.status_code == 404:
            raise Http404
        try:
            data = resized(original.content, int(match[1]), int(match[2]), bool(match[3]))
        except (OSError, ValueError):  # Not logged: Pillow can't read it, so the browser gets the file as it is
            return media(request, name)
        azure.blob('PUT', kept, content=data, headers={'x-ms-blob-type': 'BlockBlob', 'x-ms-blob-content-type': 'image/jpeg'})
    else:
        data = found.content
    return _headers(HttpResponse(data, content_type='image/jpeg'), name)


@require_safe
def media(request, name):
    wanted = request.headers.get('Range')
    answer = azure.blob(request.method, name, headers={'x-ms-range': wanted} if wanted else None, stream=True)
    if answer.status_code == 404:
        answer.close()
        raise Http404
    kind = answer.headers.get('Content-Type') or mimetypes.guess_type(name)[0] or 'application/octet-stream'
    response = StreamingHttpResponse(answer.iter_raw(256 * 1024), status=answer.status_code, content_type=kind)
    response._resource_closers.append(answer.close)
    for header in PASSED_ON:
        if header in answer.headers:
            response[header] = answer.headers[header]
    return _headers(response, name)
