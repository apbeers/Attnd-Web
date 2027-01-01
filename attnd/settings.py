import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = bool(os.getenv('DEBUG'))

SECRET_KEY = os.getenv('SECRET_KEY', '')
# Key rotation (stage G): put the old key here (comma-separated) when setting a new SECRET_KEY; sessions, password
# reset links and signed values made with it keep working until they expire. Remove it after two weeks.
SECRET_KEY_FALLBACKS = [k.strip() for k in os.getenv('SECRET_KEY_FALLBACKS', '').split(',') if k.strip()]
if not SECRET_KEY:
    if DEBUG or os.getenv('CI'):
        SECRET_KEY = 'insecure-dev-only-secret-key'
    else:
        raise RuntimeError('SECRET_KEY must be set in production')

# HTTPS only outside local development (DEBUG). Heroku terminates TLS and sets X-Forwarded-Proto.
SECURE_SSL_REDIRECT = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
CSRF_FAILURE_VIEW = 'console.views_auth.form_refused'  # Attnd's own page for a refused form
LANGUAGE_COOKIE_SECURE = not DEBUG
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Browsers remember to use HTTPS only (1 year, every subdomain). Not on the preload list (hard to undo).
SECURE_HSTS_SECONDS = 0 if DEBUG else int(os.getenv('SECURE_HSTS_SECONDS', str(365 * 24 * 3600)))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
# security.W021 ("not preloaded") is deliberate: the preload list is hard to leave again.
SILENCED_SYSTEM_CHECKS = ['security.W021']
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'

if DEBUG:
    ALLOWED_HOSTS = ['*']
else:
    # Only our own hostnames (stage G): the site's host from SITE_URL (+ www for attnd.app) and the Studio sites host
    # are added below, once they are known; ALLOWED_HOSTS_EXTRA (comma-separated) adds others.
    ALLOWED_HOSTS = [h.strip().lower() for h in os.getenv('ALLOWED_HOSTS_EXTRA', '').split(',') if h.strip()]

# Local runs (manage.py runserver/test, health checks from inside the dyno). This used to also switch off
# the HTTPS redirect and secure cookies everywhere, because this list always contains localhost; local
# development runs with DEBUG=1, which already does that (see the top of this file).
ALLOWED_HOSTS += ['127.0.0.1', 'localhost']

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'design.apps.DesignConfig',  # one design system: shared CSS layers and the bundles pages load
    'django.contrib.sitemaps',
    'background.apps.BackgroundConfig',  # django.tasks on our own database queue (F5)
    'django.contrib.humanize',  # naturaltime / intcomma in the console (F4)
    'django.contrib.postgres',  # GIN trigram + BRIN indexes for diagnostics (built into Django)
    'cloudinary_storage',
    'cloudinary',
    'events.apps.EventsConfig',
    'console.apps.ConsoleConfig',
    'home.apps.HomeConfig',
    'join.apps.JoinConfig',
    'scrape.apps.ScrapeConfig',
    'attestation.apps.AttestationConfig',
    'diagnostics.apps.DiagnosticsConfig',
    'studio.apps.StudioConfig',
    'prospects.apps.ProspectsConfig',
    'agent.apps.AgentConfig',
    'credit.apps.CreditConfig',
    'platform_admin.apps.PlatformAdminConfig',  # superusers: prices, customers, upgrades, overrides (D2)
    'oauth2_provider',  # django-oauth-toolkit: the MCP server's OAuth authorization server (docs/web/mcp-design.md)
    'mcp_server.apps.McpServerConfig',  # the MCP server for Claude and other assistants (staff)
    'journey.apps.JourneyConfig',  # the customer journey's run records and test site (dev only: JOURNEY_CI_KEY)
]

MIDDLEWARE = [
    # Off production (dev.attnd.app, dev.attnd.site): robots.txt disallows everything, X-Robots-Tag noindex.
    'attnd.middleware.NoIndexMiddleware',
    # www.attnd.app → attnd.app (301; /.well-known/ served on www as is).
    'attnd.middleware.WwwRedirectMiddleware',
    # Attnd Studio's hosted sites (SITES_HOST): only site routes there, no cookies, the sites' own CSP.
    'studio.middleware.SitesHostMiddleware',
    # First, so it times the whole request: the log context (req_id…), one JSON line per /api/ request, X-Request-Id,
    # database time and the kept requests (RequestLog; docs/shared/logging.md §5).
    'diagnostics.middleware.RequestLogMiddleware',
    # Exact /api/v2/ request counts per day, route, platform and app version, in memory, written once a minute by a
    # background thread (events/request_counts.py; the Platform usage page's deprecation check).
    'events.request_counts.ApiCountMiddleware',
    'platform_admin.visits.VisitMiddleware',  # real visitors for the staff alerts (no IP kept; platform_admin/visits.py)
    # Requests from outside the US that geo-blocking would refuse, counted per day / country / route; blocks nothing
    # (GEO_BLOCK_MODE; platform_admin/geo_block.py).
    'platform_admin.geo_block.GeoBlockMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    # gzip for the API's JSON and the HTML pages (after WhiteNoise, which serves static files pre-compressed).
    'attnd.middleware.CompressionMiddleware',
    'attnd.middleware.SecurityHeadersMiddleware',
    # Django's session middleware + Ask Attnd's internal requests (they use the person's session, never saved).
    'agent.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # The signed-in user's id in the log context (diagnostics.context; docs/shared/logging.md), never the email.
    'diagnostics.middleware.UserContextMiddleware',
    # AI credit (credit/): every AI call while answering a request is attributed to its person (or visitor).
    'credit.middleware.SpendContextMiddleware',
    # Organizers' 14-day sliding sign-in (7 days idle); staff keep until-midnight (console/session_expiry.py).
    'console.session_expiry.SessionLifetimeMiddleware',
    # Where the account is signed in (Account → Signed in on other devices) + the device cookie (console/user_sessions.py).
    'console.user_sessions.SessionTrackingMiddleware',
    # Every view needs a sign-in unless it is marked public (attnd/public.py; the list: attnd/tests_public.py).
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    # Deny by default: a view that declares no permission is refused (attnd/permissions.py; scripts/arch/check.py reports one).
    'attnd.permissions.DeclaredPermissionMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'console.middleware.TwoFactorMiddleware',
    # Ask Attnd's chat cards (console.middleware): a form with errors comes back as just that component; a saved one
    # answers JSON with the Undo id (outside UndoMiddleware, which adds it).
    'console.middleware.ComponentFragmentMiddleware',
    # Undo for every console change (console/undo.py): after MessageMiddleware, so it can tag the success message.
    'console.undo.UndoMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
]

ROOT_URLCONF = 'attnd.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.csp',
                'console.context_processors.maps',
                'console.context_processors.store_links',
                'console.context_processors.legal',
                'console.context_processors.signups',
                'studio.context_processors.studio',
            ],
        },
    },
]

WSGI_APPLICATION = 'attnd.wsgi.application'

# PostgreSQL everywhere (Heroku, CI, local, tests), so behaviour never differs between them.
# Without DATABASE_URL this points at the local database from `scripts/dev_db.sh` (Postgres 18 in Docker).
import dj_database_url  # noqa: E402

# psycopg 3 with Django's connection pool (psycopg_pool, one per process), sized for essential-0's 20 connections, and
# Postgres timeouts per process (attnd/dbconfig.py; docs/web/performance.md → Database connections): the web process
# DB_POOL_MAX (12) connections, a 30 s statement limit; manage.py processes DB_POOL_MAX_COMMAND (3), 5 min; `migrate`
# no statement limit but a 10 s lock_timeout. DB_POOL=0 = Django's persistent connections (CONN_MAX_AGE 600).
import sys  # noqa: E402

from attnd import dbconfig  # noqa: E402

DB_POOL = os.getenv('DB_POOL', '1') != '0'
DB_ROLE = dbconfig.role(sys.argv)
DATABASES = {
    'default': dj_database_url.config(
        default='postgres://attnd:attnd@localhost:5432/attnd', conn_max_age=0 if DB_POOL else 600,
        conn_health_checks=not DB_POOL),
}
DATABASES['default'].setdefault('OPTIONS', {})['options'] = dbconfig.options(DB_ROLE, os.environ)
if DB_POOL:
    DATABASES['default']['OPTIONS']['pool'] = dbconfig.pool(DB_ROLE, os.environ)

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
# The CSS bundles (design/bundles.py) are generated files served by the last finder.
STATICFILES_FINDERS = [
    'django.contrib.staticfiles.finders.FileSystemFinder',
    'django.contrib.staticfiles.finders.AppDirectoriesFinder',
    'design.finders.BundleFinder',
]
WHITENOISE_ROOT = os.path.join(BASE_DIR, 'public')
WHITENOISE_MIMETYPES = {'.webmanifest': 'application/manifest+json'}
# Root files (H): icons a day with a week of stale-while-revalidate (their names never change, so not immutable);
# robots.txt and the manifest an hour. Hashed /static/ files stay immutable for a year (WhiteNoise's default).
from attnd.static_headers import root_headers as WHITENOISE_ADD_HEADERS_FUNCTION  # noqa: E402,N812
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')
MEDIA_URL = '/media/'

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'attnd.static_storage.MinifyingStaticFilesStorage',
    },
}

# Tests render templates without running collectstatic first
import sys  # noqa: E402
# Passwords (stage G): scrypt first (memory-hard); existing PBKDF2 hashes keep working and are upgraded at sign-in.
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.ScryptPasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher',
    'django.contrib.auth.hashers.Argon2PasswordHasher',
    'django.contrib.auth.hashers.BCryptSHA256PasswordHasher',
]
# Browser features the site never uses are switched off (attnd.middleware.SecurityHeadersMiddleware). The console's
# map may ask for the location and Ask Attnd's voice input the microphone; nothing may use the camera, payment or USB.
PERMISSIONS_POLICY = os.getenv('PERMISSIONS_POLICY', 'accelerometer=(), camera=(), geolocation=(self), gyroscope=(), '
                               'magnetometer=(), microphone=(self), payment=(), usb=(), interest-cohort=(), '
                               'browsing-topics=()')

# `import_eval` (the AI import's offline scorecard) runs in a throwaway test database like the tests.
TESTING = len(sys.argv) > 1 and sys.argv[1] in ('test', 'import_eval')
if TESTING:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher'] + PASSWORD_HASHERS  # fast tests
    STORAGES['staticfiles']['BACKEND'] = 'django.contrib.staticfiles.storage.StaticFilesStorage'
    # No collectstatic in tests: WhiteNoise finds files through the finders on demand instead of scanning
    # STATIC_ROOT at startup (which warned "No directory at: …/staticfiles/").
    WHITENOISE_AUTOREFRESH = True
    WHITENOISE_USE_FINDERS = True

# Silent "content_updated" push whenever attendee-visible content changes (events.push.content_changed).
CONTENT_PUSH_ENABLED = not TESTING and os.getenv('CONTENT_PUSH_ENABLED', '1') not in ('0', 'false', 'False')
CONTENT_PUSH_DELAY = int(os.getenv('CONTENT_PUSH_DELAY', '0'))  # API-026: the first change goes out at once
CONTENT_PUSH_MIN_INTERVAL = int(os.getenv('CONTENT_PUSH_MIN_INTERVAL', '15'))

# Rate limits (attnd.ratelimit), the bundle cache, component and place-search caches live in the database cache
# (F1), shared by every process and dyno (web, worker, Heroku Scheduler, a second web dyno one day); the table is
# made by `createcachetable` in the Procfile's release line (and by the test runner). `local` is a per-process
# LocMemCache for hot, rebuildable things. CACHE_BACKEND=locmem keeps everything in memory (one process).
if os.getenv('CACHE_BACKEND', 'database') == 'locmem':
    _default_cache = {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'attnd'}
else:
    _default_cache = {'BACKEND': 'django.core.cache.backends.db.DatabaseCache', 'LOCATION': 'attnd_cache'}
CACHES = {
    'default': {**_default_cache, 'OPTIONS': {'MAX_ENTRIES': 20000, 'CULL_FREQUENCY': 4}},
    'local': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'attnd-local',
              'OPTIONS': {'MAX_ENTRIES': 5000}},
}


def _rate(name, default):
    """A limit as (count, window seconds) from env RATE_LIMIT_<NAME>="count/seconds", e.g. "5/900"."""
    value = os.getenv(f'RATE_LIMIT_{name.upper()}', default)
    count, _, window = value.partition('/')
    return int(count), int(window)


# Sign-in, password reset, signup and two-factor attempts (attnd.ratelimit). Override per deployment with
# RATE_LIMIT_<NAME> (e.g. RATE_LIMIT_LOGIN_EMAIL=10/900) or in tests with override_settings(RATE_LIMITS=…).
RATE_LIMITS = {
    'login_email': _rate('login_email', '5/900'),     # failed sign-ins per email, 15 min
    'login_ip': _rate('login_ip', '20/900'),          # failed sign-ins per IP, 15 min
    'reset_email': _rate('reset_email', '3/3600'),    # password reset requests per email, 1 hour
    'reset_ip': _rate('reset_ip', '10/3600'),         # password reset requests per IP, 1 hour
    'signup_ip': _rate('signup_ip', '10/3600'),       # signup attempts per IP, 1 hour
    'otp_user': _rate('otp_user', '5/900'),           # wrong two-factor codes per account, 15 min
    'passkey_ip': _rate('passkey_ip', '20/900'),      # failed passkey sign-ins per IP, 15 min
    'email_code_user': _rate('email_code_user', '3/900'),  # sign-in codes emailed per account, 15 min
    'email_confirm_user': _rate('email_confirm_user', '4/900'),  # email confirmation codes per account, 15 min
    'csp_report_ip': _rate('csp_report_ip', '60/60'),  # CSP violation reports logged per IP, 1 min
    'diagnostics_ip': _rate('diagnostics_ip', '600/600'),  # debug log uploads per IP, 10 min (API-013)
    'diagnostics_reports_ip': _rate('diagnostics_reports_ip', '60/3600'),  # crash/hang report uploads per IP
    'diagnostics_anon': _rate('diagnostics_anon', '20/3600'),  # production error uploads per anon_id (API-032)
    'answer_report_ip': _rate('answer_report_ip', '30/3600'),  # Ask Attnd answer reports per IP (API-033)
    'answer_report_device': _rate('answer_report_device', '10/3600'),  # … and per device id
    'studio_form_ip': _rate('studio_form_ip', '10/600'),       # Studio site form posts per IP per site, 10 min
    'studio_form_site': _rate('studio_form_site', '300/3600'),  # Studio site form posts per site, 1 hour
    'studio_report_ip': _rate('studio_report_ip', '5/3600'),    # "Report this site" per IP, 1 hour
    'studio_hit_ip': _rate('studio_hit_ip', '120/600'),         # site analytics beacons per IP per site, 10 min
    'attest_nonce_ip': _rate('attest_nonce_ip', '30/60'),       # attestation challenges per IP, 1 minute
    'place_search_user': _rate('place_search_user', '60/600'),  # the location form's address searches per person
    'location_fill_user': _rate('location_fill_user', '30/3600'),  # "Fill from this website?" per person, 1 hour
    'agent_quiet_runs': _rate('agent_quiet_runs', '60/3600'),  # chat buttons that start a quiet run, per person
    'agent_start_user': _rate('agent_start_user', '30/600'),
    'limit_request_user': _rate('limit_request_user', '3/86400'),  # "Remove the limit" requests per person, a day
    'home_metric_ip': _rate('home_metric_ip', '120/600'),  # the home page's anonymous counts per IP, 10 minutes
    'home_near_ip': _rate('home_near_ip', '30/600'),
    'place_photo_ip': _rate('place_photo_ip', '300/600'),  # live Google place photos per IP, 10 minutes (API-031)  # the home page's approximate "near you" lookups per IP, 10 minutes
    'pending_import_ip': _rate('pending_import_ip', '10/3600'),  # home composer submissions per IP, an hour
    'claim_user': _rate('claim_user', '5/86400'),  # "Claim this event" requests per person, a day
    'sandbox_ip': _rate('sandbox_ip', '4/3600'),  # See it work's remote-control demos made per IP, an hour
    'sandbox_action_ip': _rate('sandbox_action_ip', '60/600'),  # its buttons pressed per IP, 10 minutes
    'mcp_token_ip': _rate('mcp_token_ip', '60/600'),  # OAuth token requests per IP, 10 minutes
    'mcp_calls_user': _rate('mcp_calls_user', '600/600'),  # MCP tool calls per person, 10 minutes
    'browser_log_user': _rate('browser_log_user', '60/600'),  # console log batches (POST /console/log/) per person
    'agent_contact_user': _rate('agent_contact_user', '3/3600'),  # "Talk to a person" messages per person, an hour  # Ask Attnd requests started per person, 10 minutes
}
# Heroku's router appends the connecting IP to X-Forwarded-For; the last entry is the one to trust.
# Set to 0 when not behind such a proxy (the header could then be forged freely).
RATE_LIMIT_TRUST_X_FORWARDED_FOR = os.getenv('RATE_LIMIT_TRUST_X_FORWARDED_FOR', '1') not in ('0', 'false', 'False')

# The Django admin lives at a non-obvious path (/admin/ is a 404). Example: ADMIN_URL_PATH=backstage-7f3/
ADMIN_URL_PATH = os.getenv('ADMIN_URL_PATH', 'manage-attnd/').strip('/') + '/'
if ADMIN_URL_PATH in ('/', 'admin/'):
    raise RuntimeError('ADMIN_URL_PATH must be a non-empty path other than admin/')

# Two-factor sign-in (console.twofactor): staff and superusers must use it; anyone can turn it on.
TWO_FACTOR_ISSUER = os.getenv('TWO_FACTOR_ISSUER', 'Attnd')

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/console/'
LOGOUT_REDIRECT_URL = '/'

API_KEY = os.getenv('API_KEY', '')
CONTACT_EMAIL = os.getenv('CONTACT_EMAIL', '')

# Website watching (scrape.watch): limits on AI runs triggered by detected page changes, per event.
WATCH_MIN_AI_GAP_MINUTES = int(os.getenv('WATCH_MIN_AI_GAP_MINUTES', '15'))
WATCH_MAX_AI_RUNS_PER_DAY = int(os.getenv('WATCH_MAX_AI_RUNS_PER_DAY', '24'))

# Organizers sign in with their email (or username), case-insensitively.
AUTHENTICATION_BACKENDS = ['console.auth_backends.EmailOrUsernameBackend']  # + attnd.permissions (roles)

# Google Maps in the console (address autocomplete, pin map). A *browser* key restricted to our domains
# (HTTP referrers) for the Maps JavaScript API and Places API (New); not the server key above.
GOOGLE_MAPS_BROWSER_KEY = os.getenv('GOOGLE_MAPS_BROWSER_KEY', '')
GOOGLE_MAPS_MAP_ID = os.getenv('GOOGLE_MAPS_MAP_ID', 'DEMO_MAP_ID')

# The always-current demo event (manage.py load_demo_event); run_scheduled_tasks reloads it before it
# ends so App Store / Play reviewers and demos always see an event that is happening now. Empty = off.
DEMO_EVENT_CODE = os.getenv('DEMO_EVENT_CODE', 'DEMO')

# Store links, used by /join/<code>/ and the apps' update prompt (/api/app-status/).
IOS_APP_STORE_URL = os.getenv('IOS_APP_STORE_URL', 'https://apps.apple.com/us/app/attnd/id1470627406')
ANDROID_PACKAGE_NAME = os.getenv('ANDROID_PACKAGE_NAME', 'com.arcu.attnd')
ANDROID_PLAY_STORE_URL = f'https://play.google.com/store/apps/details?id={ANDROID_PACKAGE_NAME}'

# Update prompt (API_CHANGES.md, API-003). Builds older than APP_MIN_VERSION_<PLATFORM> must update;
# builds older than APP_LATEST_VERSION_<PLATFORM> are told an update is available. Empty = no prompt.
APP_MIN_VERSION_IOS = os.getenv('APP_MIN_VERSION_IOS', '')
APP_MIN_VERSION_ANDROID = os.getenv('APP_MIN_VERSION_ANDROID', '')
APP_LATEST_VERSION_IOS = os.getenv('APP_LATEST_VERSION_IOS', '')
APP_LATEST_VERSION_ANDROID = os.getenv('APP_LATEST_VERSION_ANDROID', '')
APP_UPDATE_MESSAGE = os.getenv('APP_UPDATE_MESSAGE', '')
# API versions the server still serves. An app on any other version is told to update.
SUPPORTED_API_VERSIONS = [int(v) for v in os.getenv('SUPPORTED_API_VERSIONS', '2').split(',') if v.strip()]
# Production should set STATIC_API_KEY_ENABLED=0 so only attested official apps can call the API.
STATIC_API_KEY_ENABLED = os.getenv('STATIC_API_KEY_ENABLED', '1') not in ('0', 'false', 'False')
# CI keys (API-008): comma-separated bearer tokens for the apps' live integration tests against production.
# Separate from API_KEY and still accepted with STATIC_API_KEY_ENABLED=0, but only for the DEMO event
# (lookup, nearby, its bundle/join/leave/usage) and for `ci-…` device ids; usage they post is discarded.
CI_API_KEYS = [k.strip() for k in os.getenv('CI_API_KEYS', '').split(',') if k.strip()]

# Diagnostics (API-013, diagnostics/): debug log sessions, crash reports, R8 mappings, endpoint timings.
# The tables together stay under DIAGNOSTICS_MAX_MB (Heroku essential-0 Postgres has 1 GB in all); log entries
# are kept 7 days from dev builds and 14 days from production debug mode (purged by run_scheduled_tasks).
DIAGNOSTICS_MAX_BYTES = int(os.getenv('DIAGNOSTICS_MAX_MB', '300')) * 1024 * 1024
# Server capture (docs/shared/logging.md, diagnostics/capture.py): 'thread' = a background writer every ~2 s, 'sync' = at
# once (tests that check it), 'off' = nothing stored (the default in tests, so query counts don't change).
DIAGNOSTICS_CAPTURE = os.getenv('DIAGNOSTICS_CAPTURE', 'off' if TESTING else 'thread')
DIAGNOSTICS_REQUEST_SAMPLE = float(os.getenv('DIAGNOSTICS_REQUEST_SAMPLE', '0.02'))  # share of ordinary requests kept
# Kept days per level (docs/shared/logging.md §5): error+ 90, warning 30; below warning DIAGNOSTICS_RETENTION_DAYS by reason.
DIAGNOSTICS_LEVEL_DAYS = {'error': 90, 'warning': 30}
DIAGNOSTICS_PURGE_BATCH = 5000  # rows per table per purge run
DIAGNOSTICS_RETENTION_DAYS = {'dev': int(os.getenv('DIAGNOSTICS_DEV_DAYS', '7')),
                              'debug_mode': int(os.getenv('DIAGNOSTICS_DEBUG_DAYS', '14'))}
DIAGNOSTICS_SESSION_WINDOW = 600  # seconds
DIAGNOSTICS_SESSION_MAX_ENTRIES = int(os.getenv('DIAGNOSTICS_SESSION_MAX_ENTRIES', '20000'))  # per window
DIAGNOSTICS_MAX_SYMBOL_FILES = int(os.getenv('DIAGNOSTICS_MAX_SYMBOL_FILES', '20'))
DIAGNOSTICS_VACUUM_FULL = True
# events/request_counts.py: thread (default), manual (tests turn it on where they check it: written by flush()), off
API_REQUEST_COUNTS = 'off' if TESTING else 'thread'
DIAGNOSTICS_TIMING = not TESTING  # endpoint timings (tests turn it on where they check it)
# iOS symbolication: the panel dispatches symbolicate.yml in attnd-ios (fine-grained token with
# "Actions: read and write" on that repo only). Unset = the Symbolicate button explains what's missing.
GITHUB_SYMBOLICATE_TOKEN = os.getenv('GITHUB_SYMBOLICATE_TOKEN', '')
GITHUB_SYMBOLICATE_REPO = os.getenv('GITHUB_SYMBOLICATE_REPO', 'apbeers/Attnd-iOS')
GITHUB_SYMBOLICATE_REF = os.getenv('GITHUB_SYMBOLICATE_REF', 'main')

# Public base URL of this deployment, for links in emails (dev: https://dev.attnd.app).
SITE_URL = os.getenv('SITE_URL', 'https://attnd.app').rstrip('/')
# Which server this is: production, dev or local (attnd/environment.py, the one place that decides it). Unset = derived
# from SITE_URL's host (attnd.app / www.attnd.app → production, dev.attnd.app → dev, else local).
ENVIRONMENT = os.getenv('ENVIRONMENT', '').strip().lower()
if ENVIRONMENT not in ('', 'production', 'dev', 'local'):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured(f'ENVIRONMENT must be production, dev or local, not {ENVIRONMENT!r}')

# --- MCP server (docs/web/mcp-design.md): Claude and other assistants run Attnd's tools as a staff member, through OAuth.
# Off unless MCP_ENABLED is set (on for dev.attnd.app; production stays off until the owner signs off). Every URL is
# derived from SITE_URL, so dev and production are separate servers with separate clients, tokens and data.
MCP_ENABLED = bool(os.getenv('MCP_ENABLED')) or DEBUG or (len(sys.argv) > 1 and sys.argv[1] == 'test')
MCP_RESOURCE_URL = SITE_URL + '/mcp'
MCP_GRANT_MAX_DAYS = int(os.getenv('MCP_GRANT_MAX_DAYS', '90'))  # then the client connects again
MCP_GRANT_IDLE_DAYS = int(os.getenv('MCP_GRANT_IDLE_DAYS', '30'))  # a refresh token unused this long expires
# Client ID Metadata Documents (how Claude identifies itself): only these hosts may be client ids.
MCP_CIMD_HOSTS = [h.strip() for h in os.getenv('MCP_CIMD_HOSTS', 'claude.ai,claude.com').split(',') if h.strip()]
OAUTH2_PROVIDER_APPLICATION_MODEL = 'oauth2_provider.Application'
OAUTH2_PROVIDER = {
    'OAUTH2_VALIDATOR_CLASS': 'mcp_server.oauth.Validator',
    'SCOPES': {'mcp': 'Use Attnd from an AI assistant', 'offline_access': 'Stay connected'},
    'DEFAULT_SCOPES': ['mcp'],
    'ACCESS_TOKEN_EXPIRE_SECONDS': 3600,
    'REFRESH_TOKEN_EXPIRE_SECONDS': MCP_GRANT_IDLE_DAYS * 86400,  # each refresh issues a new one: an idle limit
    'AUTHORIZATION_CODE_EXPIRE_SECONDS': 60,
    'ROTATE_REFRESH_TOKEN': True,
    'REFRESH_TOKEN_REUSE_PROTECTION': True,  # a reused refresh token revokes its whole family
    'REFRESH_TOKEN_GRACE_PERIOD_SECONDS': 30,  # a retry right after a lost response doesn't count as reuse
    'PKCE_REQUIRED': True,
    'REQUEST_APPROVAL_PROMPT': 'force',
    'ALLOWED_REDIRECT_URI_SCHEMES': ['https', 'http'],  # http only for Claude Code's loopback redirect
    'ALLOW_LOCALHOST_LOOPBACK': True,  # Claude Code: localhost on any port, like 127.0.0.1
    'CIMD_ENABLED': True,
    'CIMD_METADATA_FETCHER': 'mcp_server.oauth.ClientMetadataFetcher',  # keeps only the grants we offer
    'CIMD_REGISTRATION_PERMISSION_CLASSES': ('oauth2_provider.cimd.HostAllowlistCIMDPermission',),
    'CIMD_ALLOWED_HOSTS': MCP_CIMD_HOSTS,
    'DCR_ENABLED': False,  # no open registration: Claude uses CIMD
    'OAUTH2_RESPONSE_TYPES_SUPPORTED': ['code'],
    'OAUTH2_GRANT_TYPES_SUPPORTED': ['authorization_code', 'refresh_token'],
    'OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED': ['none', 'client_secret_post', 'client_secret_basic'],
    'OAUTH2_PROTECTED_RESOURCE_IDENTIFIER': MCP_RESOURCE_URL,
    'OAUTH2_PROTECTED_RESOURCE_AUTHORIZATION_SERVERS': [SITE_URL],
    'OAUTH2_PROTECTED_RESOURCE_NAME': 'Attnd',
    'OIDC_ISS_ENDPOINT': SITE_URL,
    # RFC 9700 (OAuth 2.0 security best practice): every compliant behaviour on.
    'COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT': True,
    'COMPLIANT_BCP_RFC9700_PASSWORD_GRANT': True,
    'COMPLIANT_BCP_RFC9700_PKCE_METHOD': True,
    'COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT': True,
    'COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS': True,
    'COMPLIANT_BCP_RFC9700_TOKEN_STORAGE': True,  # tokens stored as SHA-256 checksums only
    'COMPLIANT_BCP_RFC9700_REFRESH_TOKEN': True,
    'COMPLIANT_BCP_RFC9700_REDIRECT_URI_SCHEME': True,
    'COMPLIANT_BCP_RFC9700_REDIRECT_URI_MATCHING': True,
    'COMPLIANT_BCP_RFC9700_PKCE_REQUIRED': True,
}

# Passkeys (WebAuthn, console.webauthn). A passkey belongs to one domain (the relying party ID): passkeys
# made on the dev app (dev.attnd.app) don't work on attnd.app and the other way round.
# WEBAUTHN_RP_ID defaults to SITE_URL's host; WEBAUTHN_ORIGINS (comma-separated) to SITE_URL's origin, plus
# http://localhost:8000 with DEBUG (pages served from localhost then use the RP ID "localhost"; WebAuthn
# doesn't work on IP addresses such as 127.0.0.1).
from urllib.parse import urlsplit as _urlsplit  # noqa: E402

_site = _urlsplit(SITE_URL)
WEBAUTHN_RP_ID = os.getenv('WEBAUTHN_RP_ID', '').strip().lower() or (_site.hostname or 'localhost')
WEBAUTHN_RP_NAME = os.getenv('WEBAUTHN_RP_NAME', 'Attnd')
WEBAUTHN_ORIGINS = [o.strip().rstrip('/') for o in os.getenv('WEBAUTHN_ORIGINS', '').split(',') if o.strip()] or [
    f'{_site.scheme}://{_site.netloc}']
# Production also answers at www.attnd.app (a Heroku domain); a passkey for the RP ID attnd.app works there too.
if _site.hostname == 'attnd.app':
    WEBAUTHN_ORIGINS += [o for o in (f'{_site.scheme}://www.{_site.netloc}',) if o not in WEBAUTHN_ORIGINS]
if DEBUG:
    WEBAUTHN_ORIGINS += [o for o in ('http://localhost:8000',) if o not in WEBAUTHN_ORIGINS]

# Email: Mailgun SMTP (Heroku add-on; SETUP.md step 11). Production sends from mg.attnd.app; dev uses its
# own Mailgun sandbox, which only delivers to authorized recipients. The env vars EMAIL_HOST_USER/PASSWORD are the
# domain's SMTP credentials (the add-on doesn't provide a password). Without a password, mail is printed
# to the log instead of sent.
# Django 6.1 MAILERS (the EMAIL_HOST/EMAIL_PORT/... settings are deprecated). EMAIL_ENABLED says whether real
# mail can be sent (console.mail.email_enabled); EMAIL_SMTP_OPTIONS are the SMTP backend's options.
_SMTP_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD') or os.getenv('MAILGUN_SMTP_PASSWORD', '')
# On Azure (docs/ops/azure.md) mail goes through Communication Services instead (attnd/azure.py).
ACS_CONNECTION_STRING = os.getenv('ACS_CONNECTION_STRING', '')
ACS_EVENTS_KEY = os.getenv('ACS_EVENTS_KEY', '')  # in the address Event Grid sends delivery reports to
EMAIL_ENABLED = bool(_SMTP_PASSWORD or ACS_CONNECTION_STRING)
EMAIL_SMTP_OPTIONS = {
    'host': os.getenv('MAILGUN_SMTP_SERVER', 'smtp.mailgun.org'),
    'port': int(os.getenv('MAILGUN_SMTP_PORT', '587')),
    'username': os.getenv('EMAIL_HOST_USER') or os.getenv('MAILGUN_SMTP_LOGIN', ''),
    'password': _SMTP_PASSWORD,
    'use_tls': True,
    'timeout': 15,
}
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Attnd <noreply@mg.attnd.app>')
SERVER_EMAIL = DEFAULT_FROM_EMAIL
# Comma-separated; these get server error emails.
ADMINS = [('Attnd admin', e.strip()) for e in os.getenv('ADMIN_EMAILS', '').split(',') if e.strip()]
# Staff alerts (attnd/staff_alerts.py): STAFF_ALERT_EMAILS (comma-separated) get every staff alert on top of each
# kind's permission holders; STAFF_ALERTS_OFF (comma-separated kinds, e.g. "error") turns kinds off.
STAFF_ALERT_EMAILS = [e.strip() for e in os.getenv('STAFF_ALERT_EMAILS', '').split(',') if e.strip()]
STAFF_ALERTS_OFF = [k.strip().lower() for k in os.getenv('STAFF_ALERTS_OFF', '').split(',') if k.strip()]
# The owner's day for the alerts' daily limits and the digests (visitors at 7:00, the weekly summary on Mondays).
STAFF_ALERT_TIME_ZONE = os.getenv('STAFF_ALERT_TIME_ZONE', 'America/Los_Angeles')
# At most this many first-visit emails a day (the digest has everyone); the log of sent alerts keeps STAFF_ALERT_DAYS.
STAFF_ALERT_VISITORS_PER_DAY = int(os.getenv('STAFF_ALERT_VISITORS_PER_DAY', '20'))
STAFF_ALERT_DAYS = int(os.getenv('STAFF_ALERT_DAYS', '90'))
VISIT_DAYS = int(os.getenv('VISIT_DAYS', '90'))  # visitor sessions, journeys and geo-block counts (platform_admin)
# Rough location and network owner (attnd/geoip.py): the DB-IP Lite city and ASN files the build puts in the slug
# (bin/post_compile), and where a server downloads the new month's files when the slug's are older (default the system
# temp dir).
GEOIP_PATH = os.getenv('GEOIP_PATH', str(BASE_DIR / 'var' / 'geoip' / 'dbip-city-lite.mmdb'))
GEOIP_ASN_PATH = os.getenv('GEOIP_ASN_PATH', str(BASE_DIR / 'var' / 'geoip' / 'dbip-asn-lite.mmdb'))
GEOIP_REFRESH_DIR = os.getenv('GEOIP_REFRESH_DIR', '')
# Geo-blocking outside the US (platform_admin/geo_block.py): off / monitor (count what would be blocked, block
# nothing). Unset: monitor on dev, off elsewhere. `enforce` isn't built and counts like monitor.
GEO_BLOCK_MODE = os.getenv('GEO_BLOCK_MODE', '')
# A failed deploy (.github/workflows/web.yml) POSTs a notice signed with this secret (HMAC-SHA256) to
# /console/platform/hooks/deploy/; without it the endpoint is a 404.
DEPLOY_ALERT_SECRET = os.getenv('DEPLOY_ALERT_SECRET', '')
# Comma-separated addresses or @domains; when set, mail to anyone else is logged and dropped (use on dev).
EMAIL_ALLOWED_RECIPIENTS = [e.strip().lower() for e in os.getenv('EMAIL_ALLOWED_RECIPIENTS', '').split(',') if e.strip()]
# Mailgun's webhook signing key (Sending → Webhooks): delivered / failed / complained events update the Emails log.
MAILGUN_WEBHOOK_SIGNING_KEY = os.getenv('MAILGUN_WEBHOOK_SIGNING_KEY', '')
# Only what somebody asked for is emailed: codes, resets, invitations, receipts. Unset: on dev only (console.mail.quiet).
EMAIL_QUIET = {'1': True, '0': False}.get(os.getenv('EMAIL_QUIET', '0' if TESTING else ''))
# Staff alerts that can wait go out as one email an hour (platform_admin/alerts.py); 0 = every alert is its own email.
STAFF_ALERTS_COMBINE = os.getenv('STAFF_ALERTS_COMBINE', '0' if TESTING else '1') != '0'
EMAIL_LOG_DAYS = int(os.getenv('EMAIL_LOG_DAYS', '90'))  # the Emails log's retention
# Ask Attnd chat history and MCP history (agent/retention.py, owner Dec 2, 2026): a conversation, a run or an MCP session
# goes this many days after its last activity; Ask Attnd's notes (console.ConsolePreference.agent_notes) stay.
CHAT_HISTORY_DAYS = 90
MAILERS = {
    'default': ({'BACKEND': 'console.mail.AzureEmailBackend'} if ACS_CONNECTION_STRING
                else {'BACKEND': 'console.mail.AllowListSMTPBackend', 'OPTIONS': EMAIL_SMTP_OPTIONS} if EMAIL_ENABLED
                else {'BACKEND': 'django.core.mail.backends.console.EmailBackend'}),
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---------------------------------------------------------------------------
# Attnd Studio (studio/, docs/web/studio-spec.md): AI-designed event websites hosted by Attnd
# ---------------------------------------------------------------------------
# Hosted sites live on a SEPARATE registrable domain, path-based: https://<SITES_HOST>/<slug>/. Until a domain is
# bought, each Heroku app's own herokuapp.com hostname is used (herokuapp.com is on the Public Suffix List, so it is a
# different site from attnd.app and can never read its cookies). Empty = no hosting (the editor still works).
_HEROKU_SITES_HOSTS = {'attnd.app': 'attnd-web-7a02b020850d.herokuapp.com',
                       'dev.attnd.app': 'attnd-dev-7ab893f37020.herokuapp.com'}
SITES_HOST = os.getenv('SITES_HOST', '').strip().lower().rstrip('/') or (
    '127.0.0.1:8000' if DEBUG else _HEROKU_SITES_HOSTS.get(_site.hostname or '', ''))
if '*' not in ALLOWED_HOSTS:
    if _site.hostname:
        ALLOWED_HOSTS.append(_site.hostname)  # attnd.app / dev.attnd.app
        if _site.hostname == 'attnd.app':
            ALLOWED_HOSTS.append('www.attnd.app')
    if SITES_HOST:
        ALLOWED_HOSTS.append(SITES_HOST.split(':')[0])  # the Studio sites host (attnd.site / dev.attnd.site)
# The sites' old host (the Heroku app's herokuapp.com name) once SITES_HOST names a real domain: it only answers 301s
# from a site's path to the same path on SITES_HOST (studio.middleware); everything else there is a 404.
OLD_SITES_HOST = _HEROKU_SITES_HOSTS.get(_site.hostname or '', '')
if OLD_SITES_HOST == SITES_HOST.split(':')[0]:
    OLD_SITES_HOST = ''
if OLD_SITES_HOST and '*' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(OLD_SITES_HOST)
SITES_ORIGIN = f"{'http' if DEBUG and SITES_HOST.startswith(('127.0.0.1', 'localhost')) else 'https'}://{SITES_HOST}"
# Console origins allowed to frame hosted pages (the editor's preview); nobody else may frame them.
STUDIO_CONSOLE_ORIGINS = list(dict.fromkeys(WEBAUTHN_ORIGINS))
# Organizer sign-ups (console.signups): off = invite-only (only invited emails can create an account, and the
# homepage's anonymous AI import is closed). Attendees and existing accounts are unaffected.
# Open since the onboarding work (owner, Nov 21, 2026): anyone can sign up and make demo events; going live stays
# invite-only (an admin marks the event paid). SIGNUPS_OPEN=0 closes sign-ups again (invited emails only).
# Home page showcase events (events/showcase.py): unset = on for dev.attnd.app and DEBUG only; 1 / 0 overrides.
SHOWCASE_EVENTS = (os.getenv('SHOWCASE_EVENTS').strip().lower() in ('1', 'true', 'yes', 'on')
                   if os.getenv('SHOWCASE_EVENTS') else None)
# The full-screen chat as the console's default view for new accounts (owner, Nov 21, 2026); off in tests (TESTING
# below) so page tests see the pages.
CHAT_DEFAULT_ON = os.getenv('CHAT_DEFAULT_ON', '1') not in ('0', 'false', 'False') and not TESTING
FREE_DEVICE_LIMIT = int(os.getenv('FREE_DEVICE_LIMIT', '20'))  # API-025: phones per unpaid event
NEW_ACCOUNT_DAILY_IMPORTS = int(os.getenv('NEW_ACCOUNT_DAILY_IMPORTS', '3'))  # AI imports a day for new accounts
SIGNUPS_OPEN = os.getenv('SIGNUPS_OPEN', '1').strip().lower() in ('1', 'true', 'yes', 'on')
# Email confirmation (console/email_confirm.py). Off (owner, Nov 30, 2026): sign-up doesn't wait for a code, an email
# change applies at once, and verifying the address is optional on the Account page. True turns both gates on.
EMAIL_CONFIRM_REQUIRED = False
# Studio is for admins (staff and superusers) only. These emails (comma-separated, default none) are an explicit
# override that also get Studio.
STUDIO_BETA_EMAILS = [e.strip().lower() for e in os.getenv('STUDIO_BETA_EMAILS', '').split(',') if e.strip()]
# AI: auto = Anthropic when ANTHROPIC_API_KEY is set, else OpenAI. OpenAI stays only for Studio's images (and Studio's
# optional OpenAI text provider); everything else runs on Claude (stage C).
ANTHROPIC_API_KEY = os.getenv('ANTHROPIC_API_KEY', '')
STUDIO_AI_PROVIDER = os.getenv('STUDIO_AI_PROVIDER', 'auto').strip().lower()
STUDIO_OPENAI_MODEL = os.getenv('STUDIO_OPENAI_MODEL', 'gpt-5.5')
STUDIO_OPENAI_FALLBACK_MODEL = os.getenv('STUDIO_OPENAI_FALLBACK_MODEL', 'gpt-5')
STUDIO_ANTHROPIC_MODEL = os.getenv('STUDIO_ANTHROPIC_MODEL', 'claude-sonnet-5-6')  # owner: Sonnet Nov 21, 2026; 5.6 Dec 29
STUDIO_IMAGE_MODEL = os.getenv('STUDIO_IMAGE_MODEL', 'gpt-image-2')
STUDIO_IMAGE_FALLBACK_MODEL = os.getenv('STUDIO_IMAGE_FALLBACK_MODEL', 'gpt-image-1')
# AI spend per event per UTC day (all Studio calls: chat, images, asset descriptions). 0 = no Studio AI.
# $10: a full import (a 10-25 page site rebuilt in one run) costs roughly $2-4 with gpt-5.5 and prompt caching, up
# to ~$6 on Claude, so $5 left little or nothing for the chat turns that follow it on the same day.
STUDIO_DAILY_SPEND_CAP_USD = float(os.getenv('STUDIO_DAILY_SPEND_CAP_USD', '10'))

# Background tasks (F5): Django's tasks framework. TASKS_BACKEND=database queues them in Postgres
# (background.backend.DatabaseBackend) for `manage.py run_tasks` (a `tasks` dyno, or Heroku Scheduler's
# `run_scheduled_tasks`, which drains the queue for up to 4 minutes); otherwise (default) work keeps running in this
# process's background threads and TASKS is Django's immediate backend.
TASKS_BACKEND = os.getenv('TASKS_BACKEND', 'threads')
TASKS = {'default': {'BACKEND': 'background.backend.DatabaseBackend' if TASKS_BACKEND == 'database'
                     else 'django.tasks.backends.immediate.ImmediateBackend'}}

# Place images found automatically (stage D, events/place_images.py): on for new places (not in tests), checked by
# Claude Haiku's vision, a cost cap over every look per UTC day.
# API-030: Apple Music artist links (events/music.py). The MusicKit key; without both, nothing is looked up.
APPLE_MUSIC_KEY_ID = os.getenv('APPLE_MUSIC_KEY_ID', '')
APPLE_MUSIC_PRIVATE_KEY = os.getenv('APPLE_MUSIC_PRIVATE_KEY', '')
MUSIC_LINKS_ON_SAVE = not TESTING

PLACE_IMAGES_ENABLED = os.getenv('PLACE_IMAGES_ENABLED', '1') != '0'
PLACE_IMAGES_ON_CREATE = PLACE_IMAGES_ENABLED and not TESTING
PLACE_IMAGES_DAILY_CAP_USD = float(os.getenv('PLACE_IMAGES_DAILY_CAP_USD', '1'))
# The home page gallery's card covers (events/covers.py): Wikimedia checks + AI pictures, all of them per UTC day.
EVENT_COVERS_DAILY_CAP_USD = float(os.getenv('EVENT_COVERS_DAILY_CAP_USD', '2'))
PLACE_IMAGES_MIN_CONFIDENCE = 0.75
STUDIO_MAX_STEPS = int(os.getenv('STUDIO_MAX_STEPS', '24'))
STUDIO_IMPORT_MAX_STEPS = int(os.getenv('STUDIO_IMPORT_MAX_STEPS', '40'))  # model calls of an import run
STUDIO_RUN_MAX_MINUTES = int(os.getenv('STUDIO_RUN_MAX_MINUTES', '25'))  # wall clock per run (stops, keeps the work)
# Bring into Studio: per run, time and bytes for crawling the old site and copying its files.
STUDIO_IMPORT_SECONDS = int(os.getenv('STUDIO_IMPORT_SECONDS', '300'))
STUDIO_IMPORT_MAX_MB = int(os.getenv('STUDIO_IMPORT_MAX_MB', '150'))
STUDIO_PREVIEW_LINK_DAYS = int(os.getenv('STUDIO_PREVIEW_LINK_DAYS', '7'))
# USD per 1M input / output tokens, and per generated image. Conservative estimates (check the providers' price
# pages); a model missing here is priced at STUDIO_PRICES['default'] so the cap errs on the safe side.
STUDIO_PRICES = {
    'default': (10.0, 40.0),
    'gpt-5.5': (5.0, 30.0),
    'gpt-5': (1.25, 10.0),
    'gpt-5-mini': (0.25, 2.0),
    'claude-opus-5-6': (4.0, 20.0),
    'claude-sonnet-5-6': (2.0, 10.0),
    'claude-opus-5-5': (4.0, 20.0),  # (5.5 rows stay: past spend and paused runs still price)
    'claude-sonnet-5-5': (2.0, 10.0),
    'claude-haiku-5-5': (0.10, 0.50),  # prompts <= 100K tokens (Ask Attnd's are far smaller); cache reads a tenth
    'image': 0.25,
}

# Prospects (prospects/, staff only): find events in a region that suit the app (Claude Sonnet with web search), read
# their pages for organizer contacts (Claude Haiku scores them), and make testing-only copies. By hand or scheduled.
PROSPECT_MODEL = os.getenv('PROSPECT_MODEL', 'claude-sonnet-5-6')  # the search (Haiku has no web search)
PROSPECT_SCORE_MODEL = os.getenv('PROSPECT_SCORE_MODEL', 'claude-haiku-5-5')  # fit score + contacts
PROSPECT_DAILY_SPEND_CAP_USD = float(os.getenv('PROSPECT_DAILY_SPEND_CAP_USD', '5'))  # all runs per UTC day
PROSPECT_RUN_MAX_MINUTES = int(os.getenv('PROSPECT_RUN_MAX_MINUTES', '20'))  # wall clock per run
PROSPECT_WEB_SEARCH_CALL_USD = 0.01  # Anthropic's web search: $10 per 1,000 searches (+ results as input tokens)

# Ask Attnd (agent/): the console's AI agent. Every tool runs the real console view as the signed-in person.
# Claude only (stage C, agent/providers.py; the official SDK, AGENT_ANTHROPIC_MODEL).
# Claude everywhere outside Ask Attnd's loop and Studio (attnd/claude.py): Haiku for imports, website checks, tags,
# vision, form fills and scores; Sonnet where Haiku can't (web search).
AI_MODEL = os.getenv('AI_MODEL', 'claude-haiku-5-5')
AI_SMART_MODEL = os.getenv('AI_SMART_MODEL', 'claude-sonnet-5-6')
AGENT_ANTHROPIC_MODEL = os.getenv('AGENT_ANTHROPIC_MODEL', 'claude-haiku-5-5')  # owner, Nov 21, 2026
PLAN_SUGGESTIONS_MODEL = os.getenv('PLAN_SUGGESTIONS_MODEL', 'claude-haiku-5-5')  # API-021 (events/plan_suggestions.py)
# A run Claude Haiku declines (stop_reason refusal) continues once on this model (agent/loop.py _refusal_fallback).
AGENT_REFUSAL_MODEL = os.getenv('AGENT_REFUSAL_MODEL', 'claude-sonnet-5-6')
AGENT_DAILY_SPEND_CAP_USD = float(os.getenv('AGENT_DAILY_SPEND_CAP_USD', '2'))  # per person per UTC day
# AI credit (credit/): first defaults of the staff-editable "AI limits" (the database row wins once saved).
# schema.org sameAs on the home page: the company's profiles once they exist (comma-separated URLs; SETUP.md).
SOCIAL_PROFILES = os.getenv('SOCIAL_PROFILES', '')
AI_MONTHLY_CREDIT_USD = float(os.getenv('AI_MONTHLY_CREDIT_USD', '30'))  # per person per calendar month (UTC)
AI_VISITOR_CREDIT_USD = float(os.getenv('AI_VISITOR_CREDIT_USD', '5'))  # signed-out visitors, carried over at sign-up
AI_PLATFORM_ALERT_USD = float(os.getenv('AI_PLATFORM_ALERT_USD', '100'))  # all AI spend this month → email admins
AGENT_MAX_STEPS = int(os.getenv('AGENT_MAX_STEPS', '40'))  # model calls per run
AGENT_RUN_MAX_MINUTES = int(os.getenv('AGENT_RUN_MAX_MINUTES', '15'))  # wall clock per run (waiting doesn't count)
# One reasoning effort for every call of a run and the whole conversation (a changed effort loses the prompt cache).
# AGENT_PLANNING_EFFORT (the old first-call setting) is still read as a fallback; AGENT_STEP_EFFORT is ignored.
AGENT_EFFORT = os.getenv('AGENT_EFFORT') or os.getenv('AGENT_PLANNING_EFFORT') or 'medium'
AGENT_MAX_ATTACHMENT_MB = int(os.getenv('AGENT_MAX_ATTACHMENT_MB', '15'))

# ---------------------------------------------------------------------------
# Content Security Policy (Django's built-in CSP middleware)
# ---------------------------------------------------------------------------
# CSP_MODE=enforce (default) | report (Content-Security-Policy-Report-Only: browsers only report) | off.
# Inline <script> blocks carry nonce="{{ csp_nonce }}"; inline event handlers (onclick=…) are not used.
# Violations are posted to /csp-report/ and logged (logger attnd.csp).
from django.utils.csp import CSP  # noqa: E402

CSP_MODE = os.getenv('CSP_MODE', 'enforce').strip().lower()
if CSP_MODE not in ('enforce', 'report', 'off'):
    raise RuntimeError('CSP_MODE must be enforce, report or off')

# Google Maps JavaScript API (console address autocomplete and pin map, console/static/console/maps.js),
# following Google's allowlist CSP guidance for the Maps JavaScript API. Only when a browser key is set.
_MAPS = GOOGLE_MAPS_BROWSER_KEY != ''
_MAPS_SCRIPT = ['https://*.googleapis.com', 'https://*.gstatic.com', '*.google.com', 'https://*.ggpht.com',
                '*.googleusercontent.com', 'blob:'] if _MAPS else []
_MAPS_CONNECT = ['https://*.googleapis.com', '*.google.com', 'https://*.gstatic.com', 'data:', 'blob:'] if _MAPS else []

CSP_POLICY = {
    'default-src': [CSP.SELF],
    'script-src': [CSP.SELF, CSP.NONCE, *_MAPS_SCRIPT],
    # Style attributes and <style> blocks are used across the site, and Google Maps injects styles.
    'style-src': [CSP.SELF, CSP.UNSAFE_INLINE, *(['https://fonts.googleapis.com'] if _MAPS else [])],
    # https: because organizers can point location images and event logos at any website (image_url,
    # logo_url); Cloudinary (res.cloudinary.com), OpenStreetMap tiles (tile.openstreetmap.org, console.js)
    # and Google Maps tiles are covered by it. data: = generated QR codes, blob: = Maps.
    'img-src': [CSP.SELF, 'data:', 'blob:', 'https:', *([SITES_ORIGIN] if SITES_HOST else [])],  # + Studio assets
    'font-src': [CSP.SELF, *(['https://fonts.gstatic.com'] if _MAPS else [])],
    'connect-src': [CSP.SELF, *_MAPS_CONNECT],
    # Studio's draft previews come from the sites host (a separate site), always in a sandboxed iframe.
    'frame-src': (['*.google.com'] if _MAPS else [CSP.SELF]) + ([SITES_ORIGIN] if SITES_HOST else []),
    'worker-src': [CSP.SELF, 'blob:'],  # /console/sw.js; Maps uses blob: workers
    'frame-ancestors': [CSP.NONE],
    'base-uri': [CSP.SELF],
    # Pay now / the billing portal post to us, then redirect to Stripe (form-action covers the redirect).
    'form-action': [CSP.SELF, 'https://checkout.stripe.com', 'https://billing.stripe.com'],
    'object-src': [CSP.NONE],
    'report-uri': '/csp-report/',
}
SECURE_CSP = CSP_POLICY if CSP_MODE == 'enforce' else {}
SECURE_CSP_REPORT_ONLY = CSP_POLICY if CSP_MODE == 'report' else {}

if os.getenv('CLOUDINARY_URL'):
    STORAGES['default']['BACKEND'] = 'cloudinary_storage.storage.MediaCloudinaryStorage'
# On Azure uploads live in a Blob Storage account (attnd/azure.py), served and resized by attnd/media.py.
AZURE_STORAGE_ACCOUNT = os.getenv('AZURE_STORAGE_ACCOUNT', '')
if AZURE_STORAGE_ACCOUNT:
    STORAGES['default']['BACKEND'] = 'attnd.azure.BlobStorage'

# Images (attnd/images.py): without Cloudinary (local dev) pages get Pillow-made resized copies of our media files;
# outside image links (location image_url, event logo_url) are copied into our storage after a save.
IMAGE_LOCAL_VARIANTS = (os.getenv('IMAGE_LOCAL_VARIANTS', '1' if DEBUG else '0') != '0'
                        and not os.getenv('CLOUDINARY_URL') and not TESTING)
IMAGE_SELF_HOST_ON_SAVE = os.getenv('IMAGE_SELF_HOST_ON_SAVE', '1') != '0' and not TESTING


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{levelname}] {name}: {message}",
            "style": "{",
        },
        "message": {
            "format": "{message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "request": {
            "class": "logging.StreamHandler",
            "formatter": "message",
        },
        # Every line at warning or above → a stored server record (diagnostics.capture; docs/shared/logging.md).
        "capture": {
            "class": "diagnostics.capture.CaptureHandler",
            "level": "WARNING",
        },
        # Only while the database is down, at most one an hour: every other error is a staff alert (attnd/log_email.py)
        "admins": {"class": "attnd.log_email.AdminEmailHandler", "level": "ERROR", "filters": ["not_debug"]},
    },
    "filters": {"not_debug": {"()": "django.utils.log.RequireDebugFalse"}},
    "root": {
        "handlers": ["console", "capture"],
        "level": "INFO",
    },
    "loggers": {
        "django": {"handlers": ["admins"], "level": "INFO"},
        # A request for a name that isn't ours: scanners, or a new name the running copy doesn't know yet. No email:
        # on 2027-01-01 these used up the hour's email limit within minutes.
        "django.security.DisallowedHost": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        # One JSON line per API request (diagnostics.middleware), the message alone.
        "attnd.request": {
            "handlers": ["request"],
            "level": "INFO",
            "propagate": False,
        },
        "attnd.csp": {
            "handlers": ["console", "capture"],
            "level": "WARNING",
            "propagate": False,
        },
        # httpx logs every request's full URL at INFO: the Geocoding API's key is in its query string.
        "httpx": {"handlers": ["console", "capture"], "level": "WARNING", "propagate": False},
        "httpcore": {"handlers": ["console", "capture"], "level": "WARNING", "propagate": False},
        "scrape": {
            "handlers": ["console", "capture"],
            "level": "DEBUG",
            "propagate": False,
        },
        # Ask Attnd: one JSON line per internal request (run, step, method, path, status) and run failures.
        "attnd.agent": {
            "handlers": ["request", "capture"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
if TESTING:
    # Many tests deliberately get 4xx answers (404, 401, 429...), which django.request logs as warnings.
    # Only its errors (5xx, unhandled exceptions) stay visible in test output.
    LOGGING["loggers"]["django.request"] = {"handlers": ["console", "capture"], "level": "ERROR", "propagate": False}
    LOGGING["loggers"]["attnd.request"]["level"] = "WARNING"  # one line per API call would flood the output
    LOGGING["loggers"]["attnd.agent"]["level"] = "WARNING"

GOOGLE_PLACES_API_KEY = os.getenv('GOOGLE_PLACES_API_KEY', '')
# API-031 (owner: OK): live Google Places photos for places no free source had a photo for; never stored.
# IndexNow (attnd/indexnow.py): production only; 8–128 letters, digits or '-' (any random string).
INDEXNOW_KEY = os.getenv('INDEXNOW_KEY', '')
GOOGLE_PLACE_PHOTOS = os.getenv('GOOGLE_PLACE_PHOTOS', '1') not in ('0', 'false', '')
GOOGLE_PHOTOS_DAILY_MAX = int(os.getenv('GOOGLE_PHOTOS_DAILY_MAX', '2000'))  # loads per Pacific day (2 calls each)
GOOGLE_PLACES_TEXT_DAILY = 400  # the Google Cloud daily SearchText quota (SETUP.md): place images leave the last 150 to imports

# ---------------------------------------------------------------------------
# Apple App Attest
# ---------------------------------------------------------------------------
# The bundle ID and team ID are embedded in the attestation object's rpIdHash.
# Set APPLE_ATTEST_ENVIRONMENT = 'development' in your local .env to allow
# sandbox attestations from Xcode simulators / TestFlight builds.
APPLE_APP_BUNDLE_ID = os.getenv('APPLE_APP_BUNDLE_ID', '')
APPLE_TEAM_ID = os.getenv('APPLE_TEAM_ID', '')
APPLE_ATTEST_ENVIRONMENT = os.getenv('APPLE_ATTEST_ENVIRONMENT', 'production')

# ---------------------------------------------------------------------------
# Google Play Integrity
# ---------------------------------------------------------------------------
# Set to the full contents of your Google service account JSON key file.
# If running on GCP/Cloud Run, leave empty and application default credentials
# will be used automatically.
# ANDROID_PACKAGE_NAME is set above (default com.arcu.attnd); it used to be redefined here with an empty default.
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv('GOOGLE_SERVICE_ACCOUNT_JSON', '')

# ---------------------------------------------------------------------------
# Attestation JWT
# ---------------------------------------------------------------------------
# Dedicated secret for signing attestation tokens.
# Falls back to SECRET_KEY if not set.
ATTESTATION_JWT_SECRET = os.getenv('ATTESTATION_JWT_SECRET', '')
ATTESTATION_JWT_TTL_HOURS = int(os.getenv('ATTESTATION_JWT_TTL_HOURS', '24'))
# HS256 keys must be at least 32 bytes (RFC 7518 §3.2); the system check attnd.W001/E001 enforces it.
# Tests run with a short SECRET_KEY, so they get a dedicated test-only secret of the right length.
if TESTING and not ATTESTATION_JWT_SECRET:
    ATTESTATION_JWT_SECRET = 'test-only-attestation-jwt-secret-32-bytes-or-more'

# ---------------------------------------------------------------------------
# Push notifications (see events/push.py)
# ---------------------------------------------------------------------------
APNS_AUTH_KEY = os.getenv('APNS_AUTH_KEY', '')
APNS_KEY_ID = os.getenv('APNS_KEY_ID', '')
APNS_TEAM_ID = os.getenv('APNS_TEAM_ID', '')
APNS_TOPIC = os.getenv('APNS_TOPIC', '')
APNS_CLIP_TOPIC = os.getenv('APNS_CLIP_TOPIC', '')  # API-019: default '<APNS_TOPIC>.clip'
APNS_USE_SANDBOX = bool(os.getenv('APNS_USE_SANDBOX'))
FCM_PROJECT_ID = os.getenv('FCM_PROJECT_ID', '')
FCM_SERVICE_ACCOUNT_JSON = os.getenv('FCM_SERVICE_ACCOUNT_JSON', '')

# ---------------------------------------------------------------------------
# AI event import (see scrape/)
# ---------------------------------------------------------------------------
# (Claude Haiku: AI_MODEL above, through attnd/claude.py.)
# Run AI jobs in a background thread of the web dyno when no worker dyno is running.
INGEST_RUN_INLINE = os.getenv('INGEST_RUN_INLINE', '1') not in ('0', 'false', 'False', '')

# ---------------------------------------------------------------------------
# Device attestation policy (see attestation/android_attest.py)
# ---------------------------------------------------------------------------
def _env_bool(name, default):
    value = os.getenv(name)
    return default if value is None else value not in ('0', 'false', 'False', '')


ANDROID_ALLOW_UNRECOGNIZED_APP = _env_bool('ANDROID_ALLOW_UNRECOGNIZED_APP', False)
ANDROID_REQUIRE_PLAY_LICENSE = _env_bool('ANDROID_REQUIRE_PLAY_LICENSE', True)
ANDROID_REQUIRE_STRONG_INTEGRITY = _env_bool('ANDROID_REQUIRE_STRONG_INTEGRITY', False)
ANDROID_SIGNING_CERT_SHA256 = os.getenv('ANDROID_SIGNING_CERT_SHA256', '') or os.getenv('ANDROID_SHA256_FINGERPRINT', '')

# See it work (/see-it-work/, its prototype page, the story-build polling, the remote-control sandbox): off unless
# SEE_IT_WORK=1 (owner, Dec 3, 2026: on for dev.attnd.app, hidden on production until it's ready). The embed widget
# and pitch pages work either way. docs/web/home-and-onboarding.md → See it work behind SEE_IT_WORK.
SEE_IT_WORK = _env_bool('SEE_IT_WORK', False)

# The customer journey pipeline (docs/system/journey.md): set on attnd-dev only. Without it every /journey/ URL is a
# 404; on production (attnd.environment) it stays off whatever this says (journey.runs.enabled).
JOURNEY_CI_KEY = os.getenv('JOURNEY_CI_KEY', '')


# Billing (batch 7): Stripe Checkout + Customer Portal + webhooks, off until both are set (platform_admin/billing.py).
# The legal entity that runs Attnd (owner, Nov 29, 2026): every footer, email, invoice, hosted site and legal page
# names it, so Attnd is clearly a service of the LLC. LEGAL_ADDRESS = its mailing address (invoices, emails, CAN-SPAM).
LEGAL_NAME = os.getenv('LEGAL_NAME', 'Attnd, LLC')
LEGAL_ADDRESS = os.getenv('LEGAL_ADDRESS', '')
LEGAL_EMAIL = os.getenv('LEGAL_EMAIL', 'support@attnd.app')
STRIPE_SECRET_KEY = os.getenv('STRIPE_SECRET_KEY', '')
STRIPE_WEBHOOK_SECRET = os.getenv('STRIPE_WEBHOOK_SECRET', '')
# Product tax code for Checkout (Stripe Managed Payments / Tax): Software as a service, business use.
STRIPE_TAX_CODE = os.getenv('STRIPE_TAX_CODE', 'txcd_10103001')
