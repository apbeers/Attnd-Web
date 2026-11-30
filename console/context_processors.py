from django.conf import settings


def maps(request):
    """Google Maps browser key (restricted to our domains) for console pages; empty = no Google Maps."""
    return {'GOOGLE_MAPS_BROWSER_KEY': settings.GOOGLE_MAPS_BROWSER_KEY, 'GOOGLE_MAPS_MAP_ID': settings.GOOGLE_MAPS_MAP_ID}


def store_links(request):
    """The apps' store pages (App Store / Google Play), for download links on any page."""
    return {'IOS_APP_STORE_URL': settings.IOS_APP_STORE_URL, 'ANDROID_PLAY_STORE_URL': settings.ANDROID_PLAY_STORE_URL}


def signups(request):
    """SIGNUPS_OPEN for templates (sign-up links become the invite-only notice while it is off)."""
    from console.signups import signups_open
    return {'SIGNUPS_OPEN': signups_open()}


def legal(request):
    """Who runs Attnd (LEGAL_NAME, e.g. "Attnd, LLC"), for every footer and legal line."""
    return {'LEGAL_NAME': settings.LEGAL_NAME, 'LEGAL_ADDRESS': settings.LEGAL_ADDRESS, 'LEGAL_EMAIL': settings.LEGAL_EMAIL}
