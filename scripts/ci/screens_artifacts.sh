#!/usr/bin/env bash
# The screen captures the platform graph joins (docs/system/platform-graph.md → Screens): the newest screens-ios /
# screens-android artifact of a successful store-screenshots.yml run in the app repos, and screens-web (this run's
# console capture when web.yml ran with screens: true, else the newest successful one), into <dir>/<app>/.
#
#   GH_TOKEN=… bash scripts/ci/screens_artifacts.sh captures/      # then build_graph --screens captures/
#
# A missing capture is a notice, never a failure: that app's Screens tab says it has none yet.
set -uo pipefail
dir=${1:-captures}
mkdir -p "$dir"

fetch() {  # repo artifact app
  local repo=$1 name=$2 app=$3 run="" tmp
  if [ -d "$dir/$app" ] && [ -n "$(ls -A "$dir/$app" 2>/dev/null)" ]; then
    echo "$name: from this run"
    return 0
  fi
  for id in $(gh api "repos/apbeers/$repo/actions/artifacts?name=$name&per_page=20" \
      --jq '[.artifacts[] | select(.expired | not)] | sort_by(.created_at) | reverse | .[].workflow_run.id' 2>/dev/null); do
    if [ "$(gh api "repos/apbeers/$repo/actions/runs/$id" --jq .conclusion 2>/dev/null)" = success ]; then
      run=$id
      break
    fi
  done
  [ -n "$run" ] || { echo "::notice title=screens::No successful $name capture in $repo yet"; return 0; }
  tmp=$(mktemp -d)
  if gh run download "$run" -R "apbeers/$repo" -n "$name" -D "$tmp"; then
    mkdir -p "$dir/$app" && cp -R "$tmp"/. "$dir/$app/"
    echo "$name: run $run of $repo"
  else
    echo "::notice title=screens::$name of $repo run $run not downloaded"
  fi
}

fetch Attnd-iOS screens-ios ios
fetch Attnd-Android screens-android android
fetch Attnd-Web screens-web web
exit 0
