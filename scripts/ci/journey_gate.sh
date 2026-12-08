#!/usr/bin/env bash
# The release gate (docs/system/journey.md → The release gate): a merge into main deploys only when a customer journey
# passed on the develop commit it brings in. journey.yml sets the commit status `journey` = success on the dev
# commit it tested; this looks for it on the commit being deployed and on its parents (a merge commit's second parent
# is the develop head). Used by web.yml's journey-gate job, which runs only when the repository variable
# JOURNEY_GATE is 'true' (off by default).
set -euo pipefail
: "${GITHUB_REPOSITORY:?}" "${GITHUB_SHA:?}" "${GH_TOKEN:?}"

api() { curl -fsS -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/$GITHUB_REPOSITORY/$1"; }

shas="$GITHUB_SHA $(api "commits/$GITHUB_SHA" | python3 -c 'import json,sys; print(" ".join(p["sha"] for p in json.load(sys.stdin)["parents"]))')"
for sha in $shas; do
  state=$(api "commits/$sha/statuses?per_page=100" | python3 -c '
import json, sys
rows = [s for s in json.load(sys.stdin) if s.get("context") == "journey"]
print(rows[0]["state"] if rows else "none")')   # newest first
  echo "journey status on ${sha:0:9}: $state"
  if [ "$state" = "success" ]; then
    echo "### Release gate: a customer journey passed on \`${sha:0:9}\`" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    exit 0
  fi
done
echo "::error::No passing customer journey on this commit or the develop commit it merges. Run the Customer journey workflow on develop first (docs/system/journey.md), or turn the gate off (repository variable JOURNEY_GATE)."
exit 1
