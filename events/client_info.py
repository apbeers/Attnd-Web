"""What an API request says about the app that sent it, without a database read: platform, app version, build, App
Clip and the layout catalogue version (docs/web/platform-and-billing.md → App versions).

What the apps send today (Dec 2, 2026):

- **iOS** (app and App Clip): `app_version` (CFBundleShortVersionString) and `app_clip` in the join/ and devices/
  bodies; `X-Attnd-Sections` and `X-Device-Id` on bundle/; URLSession's default User-Agent on every request,
  `<CFBundleName>/<CFBundleVersion> CFNetwork/… Darwin/…` (`Attnd/44 …`, the clip `AttndAppClip/44 …`): the build
  number and App vs App Clip come from there.
- **Android**: `app_version` (versionName) in the bodies; `X-Attnd-Sections` and `X-Device-Id` on bundle/;
  HttpURLConnection's `Dalvik/2.1.0 (Linux; U; Android 16; …)` User-Agent, which names no build (versionCode isn't
  sent anywhere yet). Android has no App Clip.
- Neither app sends `X-Attnd-App-Version` / `X-Attnd-Platform` yet; when one does, they win over everything else.
"""
import re

PLATFORMS = ('ios', 'android')
# `Attnd/44 CFNetwork/3826.400.120 Darwin/25.0.0`; the name is percent-encoded by CFNetwork.
_IOS_AGENT = re.compile(r'^(?P<name>[^/\s]+)/(?P<build>[0-9][0-9A-Za-z.\-]{0,31}) CFNetwork\b')


def user_agent(request):
    # The OS decides here (which app sent the request), not the layout: allow-listed in docs/arch.toml.
    return request.META.get('HTTP_USER_AGENT', '') if request is not None else ''


def ios_agent(request):
    """(build, app_clip) from an iOS app's User-Agent, or (None, None) when it isn't one."""
    match = _IOS_AGENT.match(user_agent(request))
    if not match:
        return None, None
    return match['build'][:32], 'clip' in match['name'].lower()


def platform(request):
    """'ios' / 'android' / '': the attestation token's platform, X-Attnd-Platform, then the User-Agent's OS."""
    value = getattr(request, 'attested_platform', None) or request.headers.get('X-Attnd-Platform', '').strip().lower()
    if value in PLATFORMS:
        return value
    agent = user_agent(request)
    if 'CFNetwork' in agent or 'Darwin' in agent:
        return 'ios'
    if 'Dalvik' in agent or 'Android' in agent:
        return 'android'
    return ''


def header_app_version(request):
    return (request.headers.get('X-Attnd-App-Version') or '').strip()[:32]


def sections(request):
    """X-Attnd-Sections as a number, or None when missing or invalid."""
    raw = (request.headers.get('X-Attnd-Sections') or '').strip()
    return min(int(raw), 999) if raw.isdigit() else None


def device_facts(request):
    """{'build', 'app_clip', 'sections'} this request tells about its device; a key is left out when unknown."""
    facts = {}
    build, clip = ios_agent(request)
    if build:
        facts['build'] = build
        facts['app_clip'] = clip
    value = sections(request)
    if value is not None:
        facts['sections'] = value
    return facts
