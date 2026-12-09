#!/usr/bin/env bash
# The customer journey's keys (docs/system/journey.md → Keys), for .github/workflows/journey.yml.
#
# Each value comes from a GitHub secret when the repository has one, otherwise from the dev Heroku app's config vars
# (read with the `dev` environment's HEROKU_API_KEY). Every value is masked before it reaches $GITHUB_ENV, and only
# names are ever printed. Refuses unless HEROKU_APP is the dev app: the journey never touches production.
set -euo pipefail

: "${HEROKU_APP:?HEROKU_APP (the dev environment variable) is not set}"
if [ "$HEROKU_APP" != "attnd-dev" ]; then
  echo "::error::Refused: the customer journey runs against attnd-dev only (HEROKU_APP is '$HEROKU_APP')."
  exit 1
fi

config='{}'
if [ -n "${HEROKU_API_KEY:-}" ]; then
  config=$(curl -fsS "https://api.heroku.com/apps/$HEROKU_APP/config-vars?t=$(date +%s)" \
    -H "Accept: application/vnd.heroku+json; version=3" -H "Cache-Control: no-cache" \
    -H "Authorization: Bearer $HEROKU_API_KEY") || { echo "::error::Couldn't read $HEROKU_APP's config vars"; exit 1; }
fi

# name in $GITHUB_ENV = (GitHub secret passed in as the same name, else this Heroku config var)
CONFIG="$config" python3 - <<'PY'
import json, os
config = json.loads(os.environ['CONFIG'] or '{}')
wanted = {'JOURNEY_CI_KEY': 'JOURNEY_CI_KEY', 'ATTND_API_KEY': 'API_KEY',
          'JOURNEY_STAFF_EMAIL': 'JOURNEY_STAFF_EMAIL', 'JOURNEY_STAFF_PASSWORD': 'JOURNEY_STAFF_PASSWORD',
          'JOURNEY_STAFF_TOTP': 'JOURNEY_STAFF_TOTP',
          # The Android Firebase config, base64 (one line; the Android job's FCM pushes, phase 4).
          'GOOGLE_SERVICES_JSON_B64': 'JOURNEY_GOOGLE_SERVICES_JSON_B64'}
with open(os.environ['GITHUB_ENV'], 'a') as env:
    for name, heroku_name in wanted.items():
        value = os.environ.get(name) or config.get(heroku_name) or ''
        source = 'secret' if os.environ.get(name) else ('dev config' if value else 'missing')
        if value:
            for line in value.splitlines() or [value]:
                print(f'::add-mask::{line}')
            env.write(f'{name}<<__JOURNEY_EOF__\n{value}\n__JOURNEY_EOF__\n')
        print(f'{name}: {source}')
for name in ('JOURNEY_CI_KEY', 'ATTND_API_KEY'):
    if not (os.environ.get(name) or config.get(wanted[name])):
        raise SystemExit(f'::error::{name} is not set (docs/system/journey.md → Keys)')
PY
