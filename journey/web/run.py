"""Run the web customer journey against dev (docs/system/journey.md → The web participant).

    JOURNEY_SERVER=https://dev.attnd.app JOURNEY_CI_KEY=… ATTND_API_KEY=… python journey/web/run.py

Environment:
  JOURNEY_SERVER         the server (never production: attnd.app is refused)
  JOURNEY_CI_KEY         the run API's key (dev's config var)
  ATTND_API_KEY          the apps' static API key (dev's API_KEY), for the attendees' bundle checks
  JOURNEY_STAFF_EMAIL / _PASSWORD / _TOTP   the CI staff account (the claim path is blocked without them)
  JOURNEY_RUN            an existing run's token (the workflow's setup job made it); a new run otherwise
  JOURNEY_SKIP_PAYMENTS, JOURNEY_SKIP_AI   1 to skip Stripe / to import by hand instead of with AI
  JOURNEY_OUT            where screenshots, traces (failed steps), results.json and summary.md go (default journey-out)
  JOURNEY_TRACE          1 to record Playwright traces of failed steps (local runs only: a trace holds the requests,
                         staff session cookies included, so CI never records one: its artifacts are public)
  JOURNEY_ONLY           comma-separated phases to run (public,import,links,claim,payments,edits,live,health)
  JOURNEY_CLEANUP        1 to clean up and finish the run here too (local runs; the workflow's teardown does it)
  JOURNEY_APPS           comma-separated app participants in this run (android, ios): the web participant waits for
                         the first `app.ready` before the console edits (JOURNEY_APP_READY_TIMEOUT, default 1800 s),
                         each ready phone's mark on every edit it checks (180 s; a phone ready later joins in) and
                         every `participant.done` before the health step (JOURNEY_APP_DONE_TIMEOUT, default 1800 s);
                         in Actions (GH_TOKEN) it stops waiting for a phone whose job ended or hasn't started within
                         JOURNEY_APP_START_TIMEOUT (default 420 s)

Exit code 1 when a step failed, 0 otherwise (blocked and skipped steps are reported, not failures).
"""
import os
import secrets
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402

import steps  # noqa: E402
from lib import AttendeeApi, Journey, RunApi, env_flag  # noqa: E402

PHASES = ('public', 'import', 'links', 'claim', 'payments', 'edits', 'live', 'health')


def main():
    server = (os.getenv('JOURNEY_SERVER') or 'https://dev.attnd.app').rstrip('/')
    host = urlsplit(server).hostname or ''
    if host in ('attnd.app', 'www.attnd.app'):
        sys.exit('Refused: the customer journey runs against dev only.')
    key, api_key = os.getenv('JOURNEY_CI_KEY', ''), os.getenv('ATTND_API_KEY', '')
    if not key or not api_key:
        sys.exit('Set JOURNEY_CI_KEY and ATTND_API_KEY.')
    out = os.path.abspath(os.getenv('JOURNEY_OUT') or 'journey-out')
    only = [p.strip() for p in (os.getenv('JOURNEY_ONLY') or '').split(',') if p.strip()] or list(PHASES)
    skip_ai, skip_payments = env_flag('JOURNEY_SKIP_AI'), env_flag('JOURNEY_SKIP_PAYMENTS')
    staff = {'email': os.getenv('JOURNEY_STAFF_EMAIL', ''), 'password': os.getenv('JOURNEY_STAFF_PASSWORD', ''),
             'totp': os.getenv('JOURNEY_STAFF_TOTP', '')}

    api = RunApi(server, key)
    token = os.getenv('JOURNEY_RUN', '')
    run = api.get(token) if token else api.create(options={'skip_ai': skip_ai, 'skip_payments': skip_payments},
                                                   refs={}, ci_url=os.getenv('JOURNEY_CI_URL', ''))
    print(f'Run {run["run"]} against {host}; site {run["site_url"]}; Stripe {run["stripe_mode"]}; '
          f'Places searches left {run["places"].get("searches_left")}')
    apps = [a.strip() for a in (os.getenv('JOURNEY_APPS') or '').split(',') if a.strip() in ('android', 'ios')]
    J = Journey(server=server, out=out, api=api, run=run, apps=apps,
                attendee=AttendeeApi(server, api_key, f'{run["device_prefix"]}web'))
    J.preview = AttendeeApi(server, api_key, f'{run["device_prefix"]}preview')
    J.contexts, J.org_page, J.staff_page, J.health = [], None, None, None
    # The run's organizers' passwords: random per run, never stored (the accounts are deleted at cleanup).
    password = 'Jy-' + secrets.token_urlsafe(18)
    started = time.monotonic()

    with sync_playwright() as pw:
        proxy = os.getenv('HTTPS_PROXY') or os.getenv('https_proxy')  # a sandbox's egress proxy (none in Actions)
        browser = pw.chromium.launch(proxy={'server': proxy} if proxy else None)
        # Tracing (JOURNEY_TRACE=1, local runs only, never in CI) is per context, in one chunk per step: a failed step
        # keeps its chunk (traces/NN-<step>-<i>.zip, lib.Journey.trace_chunk); passing steps keep none. Off, every
        # step still has its screenshot.
        J.tracing = os.getenv('JOURNEY_TRACE') == '1' and not os.getenv('CI')
        if J.tracing:
            orig_new_context = browser.new_context

            def traced_context(**kw):
                ctx = orig_new_context(**kw)
                ctx.tracing.start(screenshots=True, snapshots=True, sources=False)
                return ctx
            browser.new_context = traced_context
        crashed = True  # until every phase returned: an exception outside a step keeps the contexts' last chunk
        try:
            if 'public' in only:
                steps.public_site(J, browser)
            if 'import' in only:
                # The staff's test event import starts while the organizer's runs (both are AI imports).
                steps.organizer_import(J, browser, skip_ai=skip_ai, password=password, meanwhile=(
                    lambda: steps.claim_start(J, browser, staff=staff, skip_ai=skip_ai)) if 'claim' in only else None)
            if 'links' in only:
                steps.join_links(J, browser)
            if 'claim' in only:
                steps.claim_path(J, browser, staff=staff, skip_ai=skip_ai, password=password)
            if 'payments' in only:
                steps.payments(J, browser, skip_payments=skip_payments)
            if 'edits' in only:
                steps.console_edits(J, browser, skip_ai=skip_ai)
            if 'live' in only:
                steps.live_event(J, browser)
            if J.apps:
                steps.apps_done(J)
            if 'health' in only:
                steps.health(J)
            crashed = False
        finally:
            for i, ctx in enumerate(J.contexts):
                try:
                    if J.tracing:
                        ctx.tracing.stop(path=os.path.join(out, 'traces', f'crash-{i + 1:02d}.zip') if crashed else None)
                    ctx.close()
                except Exception as exc:  # a context that already closed has no trace left to save
                    print(f'  (trace {i + 1} not saved: {exc})')
            browser.close()

    minutes = round((time.monotonic() - started) / 60, 1)
    groups = {}
    for r in J.results:  # time per group of steps (public, org, claim, stripe, apps, console…), for the summary
        groups[r['group']] = round(groups.get(r['group'], 0) + r['seconds'], 1)
    cost = {'minutes': minutes, 'seconds_by_group': groups, 'places_searches_used': None, 'ai_usd': (J.health or {}).get('ai', {}).get('usd'),
            'ai_calls': (J.health or {}).get('ai', {}).get('calls')}
    try:
        after = api.get(J.token)
        before_left, after_left = run['places'].get('searches_left'), after['places'].get('searches_left')
        if isinstance(before_left, int) and isinstance(after_left, int):
            cost['places_searches_used'] = before_left - after_left
    except Exception as exc:  # the cost line is informational
        print(f'  (cost not read: {exc})')
    extra = {'cost': cost, 'health': J.health}
    if env_flag('JOURNEY_CLEANUP'):
        try:
            extra['cleanup'] = api.call('POST', f'{J.token}/cleanup/')['deleted']
            totals = J.totals()
            api.call('POST', f'{J.token}/finish/', {'status': 'failed' if totals['failed'] else 'passed',
                                                     'summary': {'totals': totals, 'cost': cost}})
        except Exception as exc:  # reported; the workflow's teardown would retry
            print(f'  cleanup/finish failed: {exc}')
    totals = J.write(extra)
    print(f'{totals} in {minutes} min → {out}/summary.md')
    with open(os.path.join(out, 'token'), 'w') as fh:
        fh.write(J.token)
    return 1 if totals['failed'] else 0


if __name__ == '__main__':
    sys.exit(main())
