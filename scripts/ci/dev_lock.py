"""Dev stays put during a customer journey (docs/system/journey.md → Dev stays put while a journey runs).

    python3 scripts/ci/dev_lock.py deploy    # web.yml deploy-dev, before pushing: wait while a journey runs
    python3 scripts/ci/dev_lock.py journey   # journey.yml setup, before the run: wait while a dev deploy pushes

The two waits never wait on each other: a deploy waits for any Customer journey run in progress; a journey waits only
for a deploy that is already past its own wait (its "Push to Heroku" has started). Neither fails its job: after the
limit (deploy 110 min, the journey's own timeout; journey 15 min) it goes ahead with a warning. GitHub REST with the
job's token (GH_TOKEN, `actions: read`); standard library only.
"""
import json
import os
import sys
import time
import urllib.request

REPO = os.environ.get('GITHUB_REPOSITORY', 'apbeers/Attnd-Web')
DEPLOY_JOB, DEPLOY_STEP = 'Deploy → Heroku dev', 'Push to Heroku'
LIMIT = {'deploy': 110 * 60, 'journey': 15 * 60}
EVERY = 30


def api(path):
    req = urllib.request.Request(f'https://api.github.com/repos/{REPO}/{path}', headers={
        'Authorization': f'Bearer {os.environ["GH_TOKEN"]}', 'Accept': 'application/vnd.github+json',
        'User-Agent': 'attnd-ci dev-lock/1'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def journeys():
    """Customer journey runs under way (the workflow allows one at a time: concurrency group `journey`). GitHub calls
    a run `queued` while any of its jobs waits for a runner (the iOS job for the Mac), even with the others running;
    a run held back by the concurrency group is `pending` and doesn't count."""
    runs = []
    for status in ('in_progress', 'queued'):
        runs += api(f'actions/workflows/journey.yml/runs?status={status}&per_page=10')['workflow_runs']
    return [f'journey run {r["id"]} ({r["status"]})' for r in runs]


def deploys():
    """Dev deploys past their wait: "Push to Heroku" started and not finished."""
    out = []
    for run in api('actions/workflows/web.yml/runs?status=in_progress&branch=develop&per_page=10')['workflow_runs']:
        for job in api(f'actions/runs/{run["id"]}/jobs?per_page=50')['jobs']:
            if job['name'] != DEPLOY_JOB or job['status'] != 'in_progress':
                continue
            push = next((s for s in job.get('steps') or [] if s['name'] == DEPLOY_STEP), None)
            if push and push['status'] == 'in_progress':
                out.append(f'dev deploy in web run {run["id"]}')
    return out


def main(mode):
    if mode not in LIMIT:
        sys.exit(f'usage: dev_lock.py {"|".join(LIMIT)}')
    if not os.environ.get('GH_TOKEN'):
        print('::warning::dev_lock: no GH_TOKEN, not waiting')
        return 0
    find = journeys if mode == 'deploy' else deploys
    started = time.monotonic()
    while True:
        try:
            busy = find()
        except Exception as exc:  # the API answering badly never blocks a deploy or a journey
            print(f'::warning::dev_lock: GitHub API: {exc}; going ahead')
            return 0
        waited = round(time.monotonic() - started)
        if not busy:
            print(f'dev_lock {mode}: clear after {waited} s')
            if waited and os.environ.get('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as fh:
                    fh.write(f'Waited {waited} s for dev to be free ({mode}).\n')
            return 0
        if waited > LIMIT[mode]:
            print(f'::warning::dev_lock {mode}: still busy after {waited} s ({", ".join(busy)}); going ahead')
            return 0
        print(f'dev_lock {mode}: waiting for {", ".join(busy)} ({waited} s)', flush=True)
        time.sleep(EVERY)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ''))
