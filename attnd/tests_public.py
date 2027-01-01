"""Stage F2: LoginRequiredMiddleware. Every view needs a sign-in except this list of public pages; a new public page
must be added here on purpose."""
from django.test import TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

PUBLIC = {
    # site
    'health', 'place_photo', 'manifest', 'service_worker', 'stripe_webhook',  # the console's web app manifest (browsers fetch it without cookies)
    'indexnow_key', 'django.contrib.sitemaps.views.sitemap', 'homepage', 'home_page', 'privacy', 'brand', 'bot', 'csp_report',
    'deploy_hook',  # the deploy workflow's signed failure notice (a staff alert)
    'email_unsubscribe', 'mailgun_webhook',  # one-click unsubscribe (RFC 8058, a signed token), Mailgun's signed events
    'azure_email_events',  # Azure's delivery reports (a key in the address)
    # the apps' API (API keys / attestation, never a session)
    'nearby', 'lookup', 'bundle', 'join', 'changes', 'download', 'download_app', 'download_get', 'leave', 'usage', 'device', 'diagnostics_logs', 'diagnostics_reports', 'assistant_reports',
    'app_status', 'symbols', 'symbolicate', 'attest-nonce', 'attest-ios', 'attest-android',
    # join links, shared plans, well-known files
    'join_event', 'join_qr', 'shared_plan_qr', 'shared_plan', 'aasa', 'android_asset_links',
    # the MCP server's OAuth (clients call these; the consent page itself needs a sign-in)
    'oauth_server_metadata', 'oauth_resource_metadata', 'oauth_resource_metadata_path', 'token', 'revoke-token',
    # onboarding (Nov 21, 2026): the composer, the page's anonymous counts, the approximate "near you" cards; Claim it asks for a sign-in itself
    # (login_required)
    'start', 'metric', 'journey_beacon', 'near', 'claim',
    # See it work (Dec 2, 2026): the page, the remote-control demo (a signed cookie, no account), the visitor's own
    # import (story_build answers only its signed-in owner), the embed widget organizers put on their sites
    'see_it_work', 'sandbox_start', 'sandbox_action', 'sandbox_state', 'sandbox_qr', 'story_build', 'embed',
    # the clickable prototype (the shipped screens capture) and per-prospect pitch pages (an unguessable token,
    # noindex; revoked / expired links answer 404) with their anonymous counts (Dec 3, 2026)
    'try_prototype', 'try_image', 'pitch_page', 'pitch_metric',
    # the customer journey on dev (docs/system/journey.md): 404 unless JOURNEY_CI_KEY is set (never on production);
    # the run API needs that key as a bearer token, the test festival site is open while its run is
    'journey_runs', 'journey_run', 'journey_run_event', 'journey_price', 'journey_marks', 'journey_inspect', 'journey_health',
    'journey_finish', 'journey_cleanup', 'journey_qr', 'journey_site', 'journey_site_schedule', 'journey_site_map',
    'journey_site_faq', 'journey_site_pdf', 'journey_site_map_image',
    # an attended run's page, its QR and the owner's phone posting marks: 404 unless that run is open and attended
    'journey_attend', 'journey_attend_qr', 'journey_attend_marks',
    # signing in, signing up, passwords (the passkey registration endpoints answer their own JSON 403)
    'login', 'signup', 'passkey_auth_options', 'passkey_auth', 'passkey_register_options', 'passkey_register', 'password_reset', 'password_reset_done',
    'password_reset_confirm', 'password_reset_complete',
}


def walk(patterns, out, prefix=''):
    for p in patterns:
        if isinstance(p, URLResolver):
            walk(p.url_patterns, out, prefix + str(p.pattern))
        elif isinstance(p, URLPattern) and getattr(p.callback, 'login_required', True) is False:
            out.add(p.name or f'{prefix}{p.pattern}')
    return out


class PublicPagesTests(TestCase):
    def test_the_public_pages_are_exactly_these(self):
        found = walk(get_resolver().url_patterns, set())
        named = {n for n in found if not n.startswith(('^', 'manage-attnd', 'api/v', 'accounts/', 'p/'))}
        unnamed = found - named
        # (unnamed: static / media serving, the retired /api/vN/ catch-all, the admin's login redirect, the shared
        # plan link without its slash, Django's own auth URLs)
        self.assertEqual(named - {'logout', 'password_change', 'password_change_done'}, PUBLIC)
        self.assertTrue(all(u.startswith(('^', 'manage-attnd', 'api/v', 'accounts/', 'p/')) for u in unnamed), unnamed)

    def test_everything_else_needs_a_sign_in(self):
        for name in ('console:dashboard', 'console:assistant', 'agent:runs', 'console:account'):
            response = self.client.get(reverse(name), secure=True)
            self.assertEqual(response.status_code, 302, name)
            self.assertTrue(response['Location'].startswith(reverse('login')), name)

    def test_public_pages_open_signed_out(self):
        for url in ('/', '/home/', '/privacy/', '/health/', reverse('login'), reverse('console:signup'),
                    '/.well-known/assetlinks.json', reverse('password_reset')):
            self.assertEqual(self.client.get(url, secure=True).status_code, 200, url)
        self.assertNotEqual(self.client.get('/api/v2/events/nearby/', secure=True).status_code, 302)


class ManifestTests(TestCase):
    def test_manifest_opens_signed_out_as_json(self):
        response = self.client.get(reverse('console:manifest'), secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        data = response.json()
        self.assertEqual(data['start_url'], '/console/')
        for icon in data['icons']:
            self.assertEqual(self.client.get(icon['src'], secure=True).status_code, 200, icon['src'])
