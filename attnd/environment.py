"""Which server this is: production, dev or local. The one place that decides it (docs/web/env-vars.md → ENVIRONMENT).

    environment.name()            'production' | 'dev' | 'local'
    environment.is_production()   attnd.app: indexing, IndexNow, PROD in references and logs; never the journey
    environment.is_dev()          dev.attnd.app: showcase events by default

`ENVIRONMENT` (settings, from the env var of that name) says it outright. Unset, it is derived from `SITE_URL`'s host,
read at call time (so tests that override `SITE_URL` still move it): attnd.app or www.attnd.app → production,
dev.attnd.app → dev, anything else → local. Code never compares hosts or `SITE_URL` to attnd.app to decide the
environment (the `environment-from-helper` architecture rule).
"""
from urllib.parse import urlsplit

from django.conf import settings

PRODUCTION, DEV, LOCAL = 'production', 'dev', 'local'
NAMES = (PRODUCTION, DEV, LOCAL)
PRODUCTION_HOSTS = ('attnd.app', 'www.attnd.app')
DEV_HOSTS = ('dev.attnd.app',)


def derive(site_url):
    """The environment a `SITE_URL` implies when `ENVIRONMENT` is unset."""
    host = (urlsplit(site_url or '').hostname or '').lower()
    if host in PRODUCTION_HOSTS:
        return PRODUCTION
    if host in DEV_HOSTS:
        return DEV
    return LOCAL


def name():
    return getattr(settings, 'ENVIRONMENT', '') or derive(getattr(settings, 'SITE_URL', ''))


def is_production():
    return name() == PRODUCTION


def is_dev():
    return name() == DEV


def azure_address(host):
    """Whether this is a name Azure gave the app (….azurewebsites.net), not one of ours."""
    return (host or '').lower().endswith('.azurewebsites.net')


def on_host_address():
    """Served at Azure's own address, not at ours yet: a second copy of the site that search engines must not list."""
    return azure_address(urlsplit(getattr(settings, 'SITE_URL', '') or '').hostname)
