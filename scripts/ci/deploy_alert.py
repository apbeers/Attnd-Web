"""A failed deploy → Attnd's `deploy_failed` staff alert (docs/web/emails.md → Staff alerts; platform:deploy_hook).

Run by the deploy jobs' `if: failure()` step in .github/workflows/web.yml. POSTs the run's facts as JSON, signed
`X-Attnd-Signature: sha256=<HMAC-SHA256 of the body with DEPLOY_ALERT_SECRET>`, to ALERT_URL (the server keeps
running its previous release when a deploy fails, so it can still take the notice). Without the secret it does nothing;
it always exits 0 (GitHub's own failure email is the fallback when the server can't be reached).

    DEPLOY_ALERT_SECRET=… ALERT_URL=https://dev.attnd.app/console/platform/hooks/deploy/ HEROKU_APP=attnd-dev \
        python3 scripts/ci/deploy_alert.py
"""
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.request


def main():
    secret, url = os.environ.get('DEPLOY_ALERT_SECRET', ''), os.environ.get('ALERT_URL', '')
    if not secret or not url:
        print('deploy_alert: no DEPLOY_ALERT_SECRET or ALERT_URL; GitHub emails the failure')
        return 0
    env = os.environ.get
    server, repo, run_id = env('GITHUB_SERVER_URL', 'https://github.com'), env('GITHUB_REPOSITORY', ''), env('GITHUB_RUN_ID', '')
    body = json.dumps({
        'app': env('HEROKU_APP', ''), 'sha': env('GITHUB_SHA', ''), 'ref': env('GITHUB_REF_NAME', ''),
        'run_id': run_id, 'run_url': f'{server}/{repo}/actions/runs/{run_id}' if repo and run_id else '',
        'job': env('GITHUB_JOB', ''), 'actor': env('GITHUB_ACTOR', ''), 'ts': int(time.time())}).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(url, data=body, method='POST', headers={
        'Content-Type': 'application/json', 'X-Attnd-Signature': f'sha256={signature}', 'User-Agent': 'attnd-ci'})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            print(f'deploy_alert: {response.status} {response.read(200).decode(errors="replace")}')
    except Exception as exc:  # the server is down too: GitHub's own failure email still goes
        print(f'deploy_alert: could not reach Attnd ({exc.__class__.__name__}: {exc})', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
