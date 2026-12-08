"""The one SSRF-guarded fetcher for outside URLs (organizer websites, place photos, prospect pages, theme colours).

`fetch(url, limit)` → (bytes, content_type, final_url): http(s) only, ports 80 / 443, public addresses only (every
address the host resolves to; checked again on every redirect), a timeout and a size cap. A refused or failed
fetch raises `FetchError` (Studio's importer calls it `SiteImportError`), with the HTTP `status` when the site answered.
`fetch_page(url, limit, accept=…)` is the same with the answer's HTTP status: (bytes, content_type, final_url, status).

Every request is honest about who sends it (Dec 4, 2026, event-creator round 1): a standard-format bot user agent
with a contact page (`AttndBot/1.0`, https://attnd.app/bot), normal `Accept`, `Accept-Language` and
`Accept-Encoding: gzip, deflate` headers (the body is decompressed here). No browser impersonation and nothing that gets
round a bot check: a site that still refuses says so (the status), and the AI import's crawler respects robots.txt. Used by Studio's site import
(studio/importer.py), the AI import's crawler (scrape/crawler.py), place images (events/place_images.py,
attnd/images.py), the theme's colours (events/theme_ai.py), prospect discovery and the console's place photos.
"""

import gzip
import io
import ipaddress
import socket
import zlib
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

BOT_NAME = 'AttndBot'
USER_AGENT = 'Mozilla/5.0 (compatible; AttndBot/1.0; +https://attnd.app/bot)'
ACCEPT_HTML = 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
ACCEPT_LANGUAGE = 'en-US,en;q=0.9'
TIMEOUT = 20  # seconds to connect and between bytes (slow small-organization sites answer in 5-15 s)


class FetchError(ValueError):
    """A refused or failed fetch (the message says which and is safe to show). `status` is the HTTP status when the
    site answered (403, 404, 503…), else None (DNS, TLS, timeout, refused address)."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _public_host(host):
    """True when every address the host resolves to is a public one."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):  # Not logged: an unresolvable host is not public: the fetch is refused
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split('%')[0])
        if (address.is_private or address.is_loopback or address.is_link_local or address.is_multicast
                or address.is_reserved or address.is_unspecified):
            return False
    return bool(infos)


def check_url(url):
    parts = urlparse(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise FetchError(f'{url} is not a web address.')
    if parts.port not in (None, 80, 443):
        raise FetchError(f'{url} uses an unusual port.')
    if not _public_host(parts.hostname):
        raise FetchError(f'{url} is not a public website.')
    return url


class _SafeRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)  # every hop is checked, so a public URL can't redirect to an internal one
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = build_opener(_SafeRedirects)


def headers(accept=ACCEPT_HTML):
    """The request headers every outside fetch sends."""
    return {'User-Agent': USER_AGENT, 'Accept': accept, 'Accept-Language': ACCEPT_LANGUAGE,
            'Accept-Encoding': 'gzip, deflate'}


def _decode(data, encoding, limit, url):
    encoding = (encoding or '').strip().lower()
    if encoding in ('', 'identity'):
        return data
    try:
        if encoding in ('gzip', 'x-gzip'):
            out = gzip.GzipFile(fileobj=io.BytesIO(data)).read(limit + 1)
        elif encoding == 'deflate':
            try:
                out = zlib.decompressobj().decompress(data, limit + 1)
            except zlib.error:  # Not logged: some servers send raw deflate without the zlib header; tried below
                out = zlib.decompressobj(-zlib.MAX_WBITS).decompress(data, limit + 1)
        else:
            raise FetchError(f'{url} sent an encoding we did not ask for ({encoding}).')
    except (OSError, EOFError, zlib.error) as exc:
        raise FetchError(f'Could not decompress {url}: {exc}') from exc
    if len(out) > limit:
        raise FetchError(f'{url} is too big.')
    return out


def fetch_page(url, limit, accept=ACCEPT_HTML):
    """(bytes, content_type, final_url, http_status). Raises FetchError (with `status` when the site answered)."""
    check_url(url)
    try:
        with _opener.open(Request(url, headers=headers(accept)), timeout=TIMEOUT) as resp:
            length = resp.headers.get('Content-Length')
            if length and length.isdigit() and int(length) > limit:
                raise FetchError(f'{url} is too big.', resp.status)
            data = resp.read(limit + 1)
            if len(data) > limit:
                raise FetchError(f'{url} is too big.', resp.status)
            data = _decode(data, resp.headers.get('Content-Encoding'), limit, url)
            return (data, (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower(), resp.geturl(),
                    resp.status)
    except FetchError:
        raise
    except HTTPError as exc:
        raise FetchError(f'Could not load {url}: HTTP {exc.code} {exc.reason}', exc.code) from exc
    except Exception as exc:
        raise FetchError(f'Could not load {url}: {exc}') from exc


def fetch(url, limit, accept='*/*'):
    """(bytes, content_type, final_url). Raises FetchError for refused or failed fetches."""
    data, ctype, final, _ = fetch_page(url, limit, accept)
    return data, ctype, final
