"""The API's shared keys (API_V2.md → Authentication): the static key for dev builds and CI, and the CI keys
(API-008). events.apis.ApiKeyRequired checks them for the API; the diagnostics symbol uploads and the ASGI front too."""

from django.conf import settings

# SHA-256 of static API keys that were exposed (e.g. committed to a repo). Never accepted,
# even if the API_KEY environment variable still holds one of them.
REVOKED_API_KEY_SHA256 = {
    '350fcb758264f3634f5a65c7278014dc34d08fd592cac9cefb722f8937af61b0',
}


def static_key_ok(bearer):
    import hashlib
    import hmac
    key = settings.API_KEY
    if not key or not bearer or not getattr(settings, 'STATIC_API_KEY_ENABLED', True):
        return False
    if hashlib.sha256(key.encode()).hexdigest() in REVOKED_API_KEY_SHA256:
        return False
    return hmac.compare_digest(bearer.encode(), key.encode())


# CI keys (API-008) shorter than this are ignored (system check attnd.W002 warns about them).
CI_KEY_MIN_LENGTH = 32


def ci_key_ok(bearer):
    """True if `bearer` is one of settings.CI_API_KEYS. Compared by SHA-256 digest in constant time,
    against every configured key. Independent of STATIC_API_KEY_ENABLED."""
    import hashlib
    import hmac
    keys = [k for k in getattr(settings, 'CI_API_KEYS', []) if len(k) >= CI_KEY_MIN_LENGTH]
    if not bearer or not keys:
        return False
    digest = hashlib.sha256(bearer.encode()).digest()
    ok = False
    for key in keys:
        ok |= hmac.compare_digest(digest, hashlib.sha256(key.encode()).digest())
    return ok
