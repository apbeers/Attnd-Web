"""The one SSRF-guarded fetcher for outside URLs (organizer websites, place photos, prospect pages, theme colours).

`fetch(url, limit)` → (bytes, content_type, final_url): http(s) only, ports 80 / 443, public addresses only (every
address the host resolves to; checked again on every redirect), a short timeout and a size cap. A refused or failed
fetch raises `FetchError` (Studio's importer calls it `SiteImportError`). Used by Studio's site import
(studio/importer.py), the AI import's crawler (scrape/crawler.py), place images (events/place_images.py,
attnd/images.py), the theme's colours (events/theme_ai.py), prospect discovery and the console's place photos.
"""

import ipaddress
import socket
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

USER_AGENT = 'Mozilla/5.0 (compatible; AttndStudio/1.0; +https://attnd.app)'
TIMEOUT = 15


class FetchError(ValueError):
    """A refused or failed fetch (the message says which and is safe to show)."""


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


def fetch(url, limit):
    """(bytes, content_type, final_url). Raises FetchError for refused or failed fetches."""
    check_url(url)
    try:
        with _opener.open(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': '*/*'}), timeout=TIMEOUT) as resp:
            length = resp.headers.get('Content-Length')
            if length and length.isdigit() and int(length) > limit:
                raise FetchError(f'{url} is too big.')
            data = resp.read(limit + 1)
            if len(data) > limit:
                raise FetchError(f'{url} is too big.')
            return data, (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower(), resp.geturl()
    except FetchError:
        raise
    except Exception as exc:
        raise FetchError(f'Could not load {url}: {exc}') from exc
