"""Response compression for the app's own responses (WhiteNoise already serves static files pre-compressed).

The apps' JSON (the v2 bundle is ~20 KB for the DEMO event, ~4 KB gzipped) and the HTML pages went out
uncompressed: Heroku's router doesn't compress. URLSession and Android's HttpURLConnection ask for gzip and
decompress it transparently.
"""

import re

from django.middleware.gzip import GZipMiddleware

_COMPRESSIBLE = re.compile(r'^(text/|application/(json|javascript|xml|manifest\+json)|image/svg\+xml)', re.I)


class CompressionMiddleware(GZipMiddleware):
    """Django's GZipMiddleware (with its BREACH mitigation), limited to text responses that are already in
    memory, and keeping the response's ETag as it is.

    Django turns a strong ETag weak (`W/"…"`) when it compresses. Our ETags name a content version (the
    bundle's `"e<id>-v<version>"`, the Studio data version), and the views compare
    `If-None-Match` to them exactly, so a weakened tag would turn every conditional poll into a full
    download. The tag still identifies the same content in either encoding.
    """

    def process_response(self, request, response):
        if response.streaming or not _COMPRESSIBLE.match(response.get('Content-Type', '')):
            return response
        etag = response.get('ETag')
        response = super().process_response(request, response)
        if etag is not None:
            response.headers['ETag'] = etag
        return response


class SecurityHeadersMiddleware:
    """Permissions-Policy on our own pages (stage G; settings.PERMISSIONS_POLICY). Studio's hosted sites set their
    own headers (studio.middleware answers them before this runs)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings
        response = self.get_response(request)
        policy = getattr(settings, 'PERMISSIONS_POLICY', '')
        sites = (getattr(settings, 'SITES_HOST', '') or '').split(':')[0]
        if sites and request.get_host().split(':')[0] == sites:
            return response  # Studio's hosted sites: their own headers
        if policy and 'Permissions-Policy' not in response:
            response['Permissions-Policy'] = policy
        return response


def indexable():
    """Only production (attnd.environment) may be indexed; dev.attnd.app, its sites host and a copy on
    Azure's own address never."""
    from attnd import environment
    return environment.is_production() and not environment.on_host_address()


def private_path(path):
    """The console, sign-in / account pages and the admin: never indexed (Lighthouse, Nov 22, 2026)."""
    from django.conf import settings
    admin = '/' + (getattr(settings, 'ADMIN_URL_PATH', 'manage-attnd/') or '').lstrip('/')
    return path.startswith(('/console/', '/accounts/', admin))


class NoIndexMiddleware:
    """Off production: robots.txt disallows everything and every response says `X-Robots-Tag: noindex, nofollow`
    (also the Studio sites on dev.attnd.site). First in MIDDLEWARE, so it wraps the sites host too."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if indexable():
            response = self.get_response(request)
            if private_path(request.path):  # the console and sign-in pages are private on every host
                response['X-Robots-Tag'] = 'noindex, nofollow'
            return response
        if request.path == '/robots.txt':
            from django.conf import settings
            from django.http import HttpResponse
            text = 'User-agent: *\nDisallow: /\n'
            if getattr(settings, 'JOURNEY_CI_KEY', ''):
                # The customer journey's test site (docs/system/journey.md): the run's real AI import must read it,
                # and the crawler keeps robots.txt. Only that path, only for AttndBot, only where the key is set (dev).
                text = 'User-agent: AttndBot\nAllow: /journey/site/\nDisallow: /\n\n' + text
            response = HttpResponse(text, content_type='text/plain')
        else:
            response = self.get_response(request)
        response['X-Robots-Tag'] = 'noindex, nofollow'
        return response


class WwwRedirectMiddleware:
    """One public host (SITE_URL): www.attnd.app → https://attnd.app/<same path and query> (301), for search engines,
    and Azure's own address (…azurewebsites.net) → the same page on SITE_URL (302), where forms would be refused (not
    a trusted origin). The well-known files (Apple's AASA must never redirect, assetlinks) are served as they are.
    Azure's address keeps answering /health/ (Azure's checks) and every POST (email delivery reports)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from attnd import environment
        host = request.get_host().split(':')[0].lower()
        if request.path.startswith('/.well-known/'):
            return self.get_response(request)
        from django.http import HttpResponsePermanentRedirect, HttpResponseRedirect
        if host.startswith('www.') and host == f'www.{self.site().hostname}':
            return HttpResponsePermanentRedirect(self.address(request))
        if (environment.azure_address(host) and not environment.on_host_address() and request.path != '/health/'
                and request.method in ('GET', 'HEAD')):
            return HttpResponseRedirect(self.address(request))
        return self.get_response(request)

    @staticmethod
    def site():
        from urllib.parse import urlsplit

        from django.conf import settings
        return urlsplit(getattr(settings, 'SITE_URL', '') or 'https://attnd.app')

    def address(self, request):
        site, query = self.site(), request.META.get('QUERY_STRING', '')
        return f'{site.scheme}://{site.netloc}{request.path}' + (f'?{query}' if query else '')
