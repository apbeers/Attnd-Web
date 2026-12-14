#!/usr/bin/env bash
# The Postgres rehearsal's checks (docs/ops/weekly-maintenance.md → dev.db_rehearse), run by upgrade-deps.yml
# `db-rehearse` in a one-off attnd-dev dyno: the code being released against REHEARSAL_DATABASE_URL, a temporary
# database on the target major holding a fresh copy of production's data.
#
#   heroku run --exit-code -a attnd-dev -- bash scripts/maint/rehearse_db.sh
#
# 1. the release phase's database work: every migration, the cache table, publish_snapshots;
# 2. manage.py maintenance selfcheck (versions, migrations all applied, cache, static, the keys; nothing sent);
# 3. read-only checks: the smoke checks (GET only) against a local server on the copy, and the DEMO event's bundle
#    through the API v2 view (200, its content version, the event's number = the bundle's).
# Nothing leaves the dyno: pushes, mail, payments and AI are switched off for 1 and 3, and only statuses, counts and
# versions are printed, never the copy's data. Exit 1 on any failure.
set -euo pipefail
: "${REHEARSAL_DATABASE_URL:?no REHEARSAL_DATABASE_URL: the temporary database is not attached to this app}"
export DATABASE_URL="$REHEARSAL_DATABASE_URL"
PORT_LOCAL=8123

quiet() {
  # The copy is production's: nothing may reach a phone, an inbox, Stripe or an AI provider from it.
  env CONTENT_PUSH_ENABLED=0 APNS_AUTH_KEY= FCM_SERVICE_ACCOUNT_JSON= STRIPE_SECRET_KEY= STRIPE_WEBHOOK_SECRET= \
    EMAIL_HOST_PASSWORD= MAILGUN_SMTP_PASSWORD= MAILGUN_API_KEY= ANTHROPIC_API_KEY= OPENAI_API_KEY= GEMINI_API_KEY= \
    INDEXNOW_KEY= "$@"
}

echo "== REHEARSAL on $(python -c 'import os,urllib.parse as u; print(u.urlsplit(os.environ["DATABASE_URL"]).hostname.split(".")[0][:6] + "…")')"
python - <<'EOF'
import os
import psycopg
with psycopg.connect(os.environ['DATABASE_URL']) as c:
    print('== server', c.execute('SHOW server_version').fetchone()[0])
    print('== tables', c.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'").fetchone()[0])
EOF

echo "== migrate"
quiet python manage.py migrate --noinput
quiet python manage.py createcachetable
echo "== publish_snapshots"
quiet python manage.py publish_snapshots

echo "== selfcheck"
python manage.py maintenance selfcheck

echo "== read-only checks (local server on the copy)"
quiet gunicorn attnd.asgi --worker-class asgi --workers 1 --timeout 120 --bind "127.0.0.1:$PORT_LOCAL" \
  --log-level warning &
SERVER=$!
trap 'kill $SERVER 2> /dev/null || true' EXIT
for _ in $(seq 1 60); do
  if python - "$PORT_LOCAL" <<'EOF' 2> /dev/null; then break; fi
import sys, urllib.request
urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{sys.argv[1]}/health/',
                                              headers={'X-Forwarded-Proto': 'https'}), timeout=5)
EOF
  sleep 1
done
python3 scripts/maint/smoke.py "http://127.0.0.1:$PORT_LOCAL" --forwarded-https

echo "== API v2 bundle of the DEMO event"
quiet python manage.py shell -c "
import sys
from django.conf import settings
from django.test import Client
from events.apis import demo_event
key = (getattr(settings, 'API_KEY', '') or '').strip()
demo = demo_event()
if demo is None:
    print('FAIL no DEMO event in the copy'); sys.exit(1)
c = Client(HTTP_HOST='localhost')  # an allowed host (ALLOWED_HOSTS has localhost everywhere)
auth = {'HTTP_AUTHORIZATION': f'Bearer {key}', 'HTTP_X_ATTND_SECTIONS': '2'}
r = c.get('/api/v2/events/lookup/', {'q': 'DEMO'}, secure=True, **auth)
print(('ok  ' if r.status_code == 200 else 'FAIL'), 'lookup', r.status_code)
b = c.get(f'/api/v2/events/{demo.pk}/bundle/', secure=True, **auth)
ok = b.status_code == 200
data = b.json() if ok else {}
same = ok and data.get('content_version') == (data.get('event') or {}).get('content_version')
print(('ok  ' if ok else 'FAIL'), 'bundle', b.status_code, 'content_version', data.get('content_version'),
      'locations', len(data.get('locations') or []), 'schedule', len(data.get('schedule') or []))
print(('ok  ' if same else 'FAIL'), 'the event\'s content_version is the bundle\'s')
n = c.get(f'/api/v2/events/{demo.pk}/bundle/', secure=True, HTTP_IF_NONE_MATCH=b.get('ETag', ''), **auth)
print(('ok  ' if n.status_code == 304 else 'FAIL'), 'If-None-Match', n.status_code)
sys.exit(0 if (r.status_code == 200 and ok and same and n.status_code == 304) else 1)
"
echo "REHEARSAL PASSED"
