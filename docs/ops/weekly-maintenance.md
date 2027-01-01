---
kind: reference
summary: The weekly maintenance runbook: health, upgrades, build, the dev gate, the release of the proven commits to production and the stores, rollback and the report; the standing authorization, the launch suite and the gap audit.
read-when: running the weekly maintenance, or changing what it does, its scripts or its flow diagram
owns:
  - "scripts/maint/**"
  - "platform_admin/maintenance.py"
  - "platform_admin/tests_maintenance.py"
  - "platform_admin/management/commands/maintenance.py"
  - "console/templates/components/maintenance_flow.html"
---
# Weekly maintenance

**Nothing reaches production that wasn't proven on dev this run; if a step can't be proven, stop and report.**

**A run that finds an issue fixes it on develop and proves it on dev again, until it can go to production; only what can't be fixed in the run is held back, with the reason.**
(The owner, 2026-12-14: "Whenever you find issues during these just keep fixing them until we can deploy to prod.")

One Claude Code session runs this every week, unattended, from start to end. It follows the steps below in order and
ticks each one in its own notes. The steps and their ids are the ones in `platform_admin/maintenance.py`, which also
draws the flow on **Platform → Architecture → Maintenance** (`maintenance_flow`); `platform_admin/tests_maintenance.py`
fails when a step is missing here, and the index below is generated from it (`python3 scripts/docs/check.py --write`).
Keep the ids stable: a later live view attaches each run's state to them (ROADMAP.md → Live weekly-maintenance diagram).

<!-- generated:maintenance-steps -->
1. **Health**: `health.baseline` → `health.errors` → `health.perf` → `health.fix`
2. **Upgrades**: `up.web` → `up.heroku` → `up.actions` → `up.android` → `up.ios`
3. **Build and test on develop**: `build.web` → `build.checks` → `build.android` → `build.ios` → `build.gate`
4. **Deploy to dev and the dev gate**: `dev.deploy` → `dev.launch` → `dev.smoke` → `dev.soak` → `dev.gate` · branch: `dev.db_backup` → `dev.db_upgrade` → `dev.db_rehearse`
5. **Release the proven commits**: `prod.merge` → `prod.deploy` → `prod.launch` → `prod.smoke` → `prod.watch` → `prod.gate` · branch: `prod.db_backup` → `prod.db_upgrade`
6. **App stores**: `store.ios_build` → `store.ios_submit` → `store.android_draft` → `store.android_rollout` → `store.watch` → `store.halt` → `store.ios_brake` → `store.hotfix`
7. **Rollback**: `rb.heroku` · branch: `rb.db`
8. **Report**: `stop.fix` → `stop.report` → `report.owner` → `report.record`
<!-- /generated:maintenance-steps -->

## Hosting moved to Azure on 2027-01-01: read this first

The sites run on Azure ([`azure.md`](azure.md)); Heroku's apps are switched off and kept only as a fallback. Until the steps
below are rewritten for Azure, **a run must not release to, change, scale or restart anything on Heroku**, nor start
`upgrade-deps.yml` tasks that touch a Heroku database. In practice:

- Skip `up.heroku`, every `db_*` step and `rb.*`. Heroku's logs, releases and router say nothing about the live sites.
- Read errors on the sites themselves (Platform → Diagnostics) or in the container log (the Azure connector's `app_logs`).
- Web upgrades: build and test them on `develop` as usual. A push deploys nothing (web.yml, `HEROKU_DEPLOYS`): put the
  commit on dev with the Azure connector's `release`, prove it there, and only then on production the same way. Without the
  connector in the session, leave the web on `develop`, hold app changes that need it, and say so in the report.
- The phone apps' steps are unchanged.

## Standing authorization

The owner asked on 2026-12-13 for a full weekly maintenance: update everything to its latest version (GitHub
Actions, Android libraries, Python libraries, Postgres and Heroku), check the APIs for errors and performance, build
it all and push it straight to production when the big production launch suite passes. His explicit answers:

- **App stores: submit.** When everything passes, iOS goes to App Store review and Android rolls out on Google Play
  production, every week the tests pass.
- **Big upgrades: fully automatic.** A new Postgres major (a Heroku database upgrade on production), a new Python and
  a new Heroku stack go to production automatically when the launch suite passes, dev first.
- **Dev first** (the same day): every change is proven on dev before anything reaches production; the session doing
  the release is the one responsible for catching problems. A Postgres major that dev already runs (it can't be
  upgraded again) is proven by the **rehearsal** instead: production's data restored into a temporary database on that
  major, migrated and checked there (`dev.db_rehearse`).
- **Keep fixing** (2026-12-14): an issue a run finds (a red step, a flaky check, a finding) is fixed on develop and
  proven on dev again in the same run, as often as it takes; only what truly can't be fixed in the run is held, and the
  report says why (`stop.fix` → `stop.report`).

This authorizes, **for the weekly run only**: merging the proven commits to `main` in all three repos, the production
deploy, production database backups, upgrades and their recovery, the Heroku stack and Python change, a Heroku
rollback, App Store submission with a phased release (and pausing it), and the Play production rollout (promote,
halt, resume, complete). It overrides the repos' usual "owner's OK before production / no store pushes" rules for that
run alone. **Ad-hoc work outside this run still needs his OK.** It never covers deleting production data, destroying a
database add-on, scaling to zero, changing production config vars other than what a step names, or printing a secret.

## Before you start

- Read the three CLAUDE.md files (attnd-web first). Work in fresh clones of `develop` in a scratch folder (the
  session's project checkouts can be stale or read-only); GitHub through `gh api` REST only (no `gh run`, `gh pr`,
  GraphQL). Heroku through the Platform API (`api.heroku.com`, the proxy adds the token) and
  `scripts/maint/heroku_watch.py`; never the Attnd MCP tools (they spend AI credit).
- Remind the owner (in the report) of SETUP.md's open owner tasks that block this run.
- Keep a notes file with: the run date, each step's state and evidence (run URLs, release versions), and the
  **proven SHAs** (web, iOS, Android), the **TestFlight build** and the **Play version code**.
- A run in GitHub Actions: start it with `gh api -X POST repos/apbeers/<repo>/actions/workflows/<file>/dispatches -f
  ref=<branch> -f 'inputs[<name>]=<value>'`, find it with `gh api 'repos/apbeers/<repo>/actions/runs?branch=<branch>&per_page=5'`,
  its jobs with `…/actions/runs/<id>/jobs`, and failures through the check runs' annotations
  (`…/check-runs/<job id>/annotations`). Wait with a polling loop in a background task, not in the main chat.

## 1. Health

### `health.baseline` · Last week's baseline
- On each app, as a one-off: `python3 scripts/maint/heroku_watch.py run attnd-dev -- python manage.py maintenance snapshot --since 7d > baseline-dev.json`
  and the same for `attnd-web` (into baseline-prod.json). Strip the `# …` line the script writes to stderr.
- Router codes: `heroku_watch.py router attnd-dev --lines 1500 --out router-base-dev.json` (and `attnd-web`).
- `heroku_watch.py releases attnd-dev` / `attnd-web`: write down the **current production release** (the rollback
  target) and each app's stack and slug size (a slug that grew by more than 20 % is a finding).

### `health.errors` · Errors, 7 days
- `heroku_watch.py run <app> -- python manage.py logs errors --since 7d` on both apps; `logs error <id>` for each new
  or growing group; `logs tasks --failed` for background jobs.
- Group by root cause, not by message. Known noise (e.g. dev's Mailgun sandbox refusing an address) is a finding for
  the report, not a fix.

### `health.perf` · API performance
- `logs slow --since 7d` per app: p50 / p95 / max per route. Flag routes whose p95 rose since last week's report,
  API v2 routes over 500 ms p95, and any route with 5xx.
- `heroku_watch.py router <app> --lines 1500`: status mix, H / R codes (H12 timeouts, H13, R14 memory, R15), router
  service times; slow queries from `logs search --name db.slow --since 7d` where logged.
- `python manage.py check --deploy` as a one-off on dev: compare with the known findings below; a new one is a finding.

### `health.fix` · Fix on develop
- One commit per root cause on `develop`, with a test, following the repo's rules (arch check `--changed origin/develop`,
  docs check, the owning doc in the same commit). Anything that needs the owner (a key, a console setting) goes into
  the report instead.

## 2. Upgrades

Respect each repo's dependency rules: no new third-party libraries; only newer versions of what is there.

### `up.web` · Web / Python
- `uv run python scripts/upgrade_deps.py` (every pin in `pyproject.toml` to its newest release, `uv lock --upgrade`,
  the suite). Read the changelogs of majors (Django, psycopg, stripe, anthropic, openai, mcp, django-oauth-toolkit) for
  breaking changes before committing.
- Playwright pins (`journey.yml`, `web.yml`, `story.yml`) and `HEROKU_CLI_VERSION` in `upgrade-deps.yml`.
- A new Python minor: when `uv python list` and Heroku's Python buildpack both offer it, change `.python-version` and
  `requires-python`; CI reads `.python-version`. This takes the database branch's path (dev first, below).
- Fold in open Dependabot security-update pull requests (apply on develop, then close them with
  `gh api -X PATCH repos/apbeers/<repo>/pulls/<n> -f state=closed`).

### `up.heroku` · Heroku stack + Postgres
- Stack: `GET /stacks` (Platform API); a newer `heroku-NN` that is generally available → `app.json` `stack` and, on dev
  first, `PATCH /apps/attnd-dev {"build_stack": "heroku-NN"}` (takes effect on the next deploy).
- Postgres: `upgrade-deps.yml` task `db-info` (both targets) shows each database's version. A newer major that Heroku
  offers as its default → the database branch (`dev.db_backup` … `prod.db_upgrade`). Production behind dev (dev already
  on the newer major, so there is no dev upgrade to prove it): the branch takes `dev.db_rehearse` instead of
  `dev.db_backup` → `dev.db_upgrade`. CI and `scripts/dev_db.sh` use
  `postgres:18`; move them with Heroku.

### `up.actions` · GitHub Actions
- Every `uses:` in the three repos' `.github/workflows/` to its newest major (`gh api repos/<owner>/<action>/releases/latest`),
  runner images (`ubuntu-*`) and the `actions/setup-java` Java version. This run is the only source of Action and
  dependency upgrades: Dependabot version updates are off (no .github/dependabot.yml); its security alerts still apply.
- Lint every changed workflow with actionlint (`pip install actionlint-py` in a throwaway venv).

### `up.android` · Android
- `gradle/libs.versions.toml`: AGP and the Google Maven artifacts (`dl.google.com/android/maven2/<group path>/maven-metadata.xml`),
  Kotlin and kotlinx (Maven Central), AndroidX / Jetpack (the Compose BOM), Google first-party SDKs; the Gradle wrapper
  (`services.gradle.org/versions/current`, `./gradlew wrapper --gradle-version <v>` twice); compile / target SDK only
  when the new platform is stable and Play requires or allows it (keep `NewApi` lint clean). Dependabot security pull
  requests are folded in the same way.
- Locally: `bash scripts/dev/setup_sdk.sh` then `./gradlew testDebugUnitTest lintDebug assembleDebug` (first run
  behind the proxy: `--max-workers=1`).

### `up.ios` · iOS
- Apple frameworks only, so no packages. The Xcode version in CI (`vars.XCODE_VERSION || '<default>'` in `ios.yml`,
  `compat.yml`, attnd-web `journey.yml`) and the runner label, when GitHub's macOS image lists a newer stable Xcode
  (`gh api repos/actions/runner-images/contents/images/macos` → the macOS readme). The deployment target only when
  attnd-ios `docs/stack.md` says so. Every attnd-iOS commit carries `[skip ci]`.

## 3. Build and test on develop

### `build.web` · Web suite
- Push to `develop` (web.yml **Checks & tests**: system checks, migrations up to date, collectstatic as the release
  phase runs it, the whole suite on Postgres with the contract snapshot, the architecture check, deprecations as
  errors) → its **Deploy → Heroku dev** follows (`dev.deploy`). Locally first: `uv run python manage.py test --parallel auto`.

### `build.checks` · Docs + arch checks
- In each repo: `python3 scripts/docs/check.py` and the arch check `--changed origin/develop` (attnd-web:
  `uv run python scripts/arch/check.py --changed origin/develop`); the apps' `arch.yml` runs on push.

### `build.android` · Android
- The push to `develop` runs android.yml: **Unit tests & lint** + **Signed bundle** (`dev` build type, R8) →
  **Publish to Play internal testing**. Record its run number: version code `<run>000`.

### `build.ios` · iOS
- iOS pushes carry `[skip ci]`, so start it: `…/Attnd-iOS/actions/workflows/ios.yml/dispatches -f ref=develop` (Test
  with unit tests + the Dev archive to TestFlight). Record the build number (the run number). iOS has no UI tests yet;
  screenshot mode is covered by the journey's simulator participant and `store-screenshots.yml` when navigation changed.

### `build.gate` · All green?
- Every run above passed **on the same commits**: the develop SHAs you will release. Any red: `stop.fix` (then, only
  if it can't be fixed in the run, `stop.report`) for that
  part. A part that is red holds back only itself when it is independent (an Android lint failure does not hold the
  web release), never a part that depends on it (a server change an app needs).

## 4. Deploy to dev and the dev gate

### `dev.db_backup` · Dev backup (database branch)
- Only when this run changes the Postgres major, the stack or Python. `upgrade-deps.yml` task `db-backup`, target `dev`.

### `dev.db_upgrade` · Upgrade dev (database branch)
- Postgres: task `db-upgrade`, target `dev`, `confirm` `attnd-dev` (it backs up again, runs `pg:upgrade:run` + `wait`,
  checks health). Stack / Python: the dev deploy builds on them. Then **everything in `build.*` and `dev.*` again** on
  the new version: the full suite, the launch suite, smoke, the soak.

### `dev.db_rehearse` · Rehearse on a copy of production's data (database branch)
- When production is to move to a Postgres major that dev already runs (dev can't be upgraded in this run, so the
  upgrade can't be proven there). After `dev.soak` (attaching the temporary database releases attnd-dev and restarts
  its dynos), with attnd-dev running the develop SHA you will release:
  `gh api -X POST repos/apbeers/Attnd-Web/actions/workflows/upgrade-deps.yml/dispatches -f ref=develop -f 'inputs[task]=db-rehearse' -f 'inputs[target]=production' -f 'inputs[confirm]=attnd-web' -f 'inputs[pg_version]=<major>'`.
- The task (`confirm` must be `attnd-web`: it captures a backup of production): (1) a fresh production backup
  (`pg:backups:capture`, the id in the summary); (2) a temporary `heroku-postgresql` add-on on **attnd-dev** on the
  target major, production's plan, attached as `REHEARSAL_DATABASE` and named `attnd-rehearsal-<run id>` (the task
  fails when Heroku made another major); (3) that backup restored into it (`pg:backups:restore`, through a signed
  URL that never leaves the job's masked log); (4) a one-off dyno on attnd-dev runs `scripts/maint/rehearse_db.sh`
  against it: every migration of the code being released, `createcachetable`, `publish_snapshots` (as the release
  phase would), `maintenance selfcheck`, and the read-only checks: the smoke checks against a local server on the copy
  and the DEMO event's bundle read through the API v2 view (the content version, the event's number), with pushes,
  mail, payments and AI switched off; (5) the temporary add-on destroyed, also when a step failed.
- Production's data stays inside Heroku: the backup goes from Heroku's backup store into a Heroku database and is read
  only by a dyno; nothing of it is printed (counts, versions and statuses only) or downloaded.
- Green = every step passed: `prod.db_backup` → `prod.db_upgrade` may follow (fully automatic). Red: fix forward
  (`stop.fix`, often a migration that the copy's data breaks), rehearse again; production stays on its major until a
  rehearsal passes.
- The cloud session can't reach Heroku's data API (`postgres-api.heroku.com`), so this, the backups and the upgrade
  run in GitHub Actions, where the Heroku CLI can.

### `dev.deploy` · Deploy to dev
- web.yml's **Deploy → Heroku dev** on the develop push (it waits while a journey runs). The release phase migrates;
  a failed migration fails the deploy. Prove it: `heroku_watch.py slug attnd-dev <SHA>` says *same tree*, and
  `heroku_watch.py run attnd-dev -- python manage.py maintenance selfcheck` passes (versions, migrations all applied,
  static manifest, cache, GeoIP, push signing, SMTP login, the Stripe key's mode, the SDKs).
- Note the deploy time (UTC): the soak window starts there.

### `dev.launch` · Launch suite · dev
The **launch suite** is, on dev, all of:
1. **Customer journey, full** (`journey.yml` on `develop`, `ios_ref` and `android_ref` = the proven app SHAs, AI and
   payments on): the web participant (public site, sign-up, real AI import, join links, claim, Stripe **test** payments,
   console edits seen through the API), the Android participant on a headless emulator, the iOS participant on the
   simulator. Passing sets the commit status `journey` on the dev commit (the release gate reads it).
   `gh api -X POST repos/apbeers/Attnd-Web/actions/workflows/journey.yml/dispatches -f ref=develop -f 'inputs[ios_ref]=<ios sha>' -f 'inputs[android_ref]=<android sha>'`
2. **Live tests · dev**: `upgrade-deps.yml` task `live-tests`, target `dev` (`live_tests/` with dev's key, then smoke).
3. **The shipped clients against the new server**: android.yml on `main` with `play_action` `integration`, and ios.yml
   on `main` with `tests_only` (the apps' live API tests decode dev's and production's bundle with the code users
   have). Their "Integration · prod" is allowed to fail only when production is behind develop; dev must pass.

On production the launch suite is `prod.launch` (the journey never touches production).

### `dev.smoke` · Smoke · dev
- `python3 scripts/maint/smoke.py https://dev.attnd.app` (GET only; also in the live-tests task).

### `dev.soak` · Soak 30–60 min
- After the deploy and the launch suite, at least 30 minutes (60 when the database, stack or Python changed):
  `heroku_watch.py router attnd-dev --minutes 30 --since <deploy time> --out router-soak-dev.json` and
  `heroku_watch.py router-compare router-base-dev.json router-soak-dev.json` (a stream Heroku drops before the
  window ends is reopened and its replayed lines aren't counted twice; Dec 14, 2026 a reset lost a soak); then
  `run attnd-dev -- python manage.py maintenance snapshot --since <deploy time> > soak-dev.json` and, locally,
  `uv run python manage.py maintenance compare baseline-dev.json soak-dev.json --start <deploy time>`.
- Clean = no new error group, no 5xx rate above 1 % on a route, no new H / R code, no p95 over 1.5× and +150 ms
  against the baseline. The journey's own runs make traffic on purpose; a group its run caused is still a regression.
- Dev builds of the apps upload their logs to dev: `logs errors --source ios` / `android` since the deploy too.

### `dev.gate` · Proven on dev?
- Write down: the web SHA (dev's slug tree), the iOS SHA + TestFlight build, the Android SHA + internal version code,
  each run's URL. Only these go on. A newer develop commit that arrives meanwhile waits for next week.

## 5. Release the proven commits

### `prod.db_backup` · Fresh prod backup (database branch)
- Only when dev was upgraded in this run and passed, or `dev.db_rehearse` passed in this run on the develop SHA you
  release. `PATCH /apps/attnd-web {"maintenance": true}` (writes stop), then task `db-backup`, target `production`,
  `confirm` `attnd-web`. Write down the backup id (`b0NN`) from the run's summary, and write out in the notes, before
  the upgrade, the exact restore commands of `rb.db` with that id and the old major filled in.

### `prod.db_upgrade` · Upgrade production (database branch)
- Task `db-upgrade`, target `production`, `confirm` `attnd-web` (with maintenance mode on, its health step runs
  `selfcheck` in a one-off dyno, since the router answers 503); then `{"maintenance": false}`, `selfcheck` on
  attnd-web, smoke. Python / stack: `PATCH /apps/attnd-web {"build_stack": …}` before `prod.merge` (the deploy builds
  on it). Any failure: `rb.db`.

### `prod.merge` · Merge the proven SHA
- Per repo, before merging: `git fetch origin main && git merge-tree --write-tree origin/main <SHA>` must print the
  same tree as `git rev-parse <SHA>^{tree}` (main holds nothing develop lacks). Different: stop that repo, report.
- Then `gh api -X POST repos/apbeers/<repo>/merges -f base=main -f head=<SHA> -f commit_message='Release <date>: weekly maintenance (<sha7>)'`
  (the SHA, never `develop`). No `[skip ci]` in it: the merge starts web.yml's production deploy and ios.yml's release run.

### `prod.deploy` · Deploy production
- web.yml on `main`: Checks & tests → (with `JOURNEY_GATE`, the journey status on the merged develop SHA) →
  **Deploy → Heroku production** (release phase migrations, health). Prove it: `heroku_watch.py slug attnd-web <SHA>`
  says *same tree*; `run attnd-web -- python manage.py maintenance selfcheck` passes; write down the new release.

### `prod.launch` · Launch suite · prod
- `upgrade-deps.yml` task `live-tests`, target `production` (`live_tests/` with the DEMO-only CI key, then smoke).

### `prod.smoke` · Smoke · prod
- `python3 scripts/maint/smoke.py https://attnd.app`. **Never POST to production, and never to
  `/console/billing/stripe/webhook/`** (an unsigned POST raises the `stripe_webhook` staff alert); smoke.py refuses it.

### `prod.watch` · Watch 30 min
- As `dev.soak`, on attnd-web against baseline-prod.json and router-base-prod.json, from the deploy time, 30 minutes.

### `prod.gate` · Production healthy?
- Any failure in `prod.deploy` … `prod.watch` → `rb.heroku` at once, then the report.

## 6. App stores

Only after `prod.gate` passed (the apps need the server they were proven against).

### `store.ios_build` · iOS release build
- The iOS merge starts ios.yml on `main`: Test → **Archive & upload** (Release, to TestFlight) → **Prepare App Store
  release** (listing text, build attached to the editable version, not submitted). Write down its build number.

### `store.ios_submit` · App Store review
- `…/Attnd-iOS/actions/workflows/app-review.yml/dispatches -f ref=main -f 'inputs[build]=<build>' -f 'inputs[phased]=true'`:
  refuses unless that build is the attached one; Apple's 7-day phased release starts once approved.

### `store.android_draft` · Play production draft
- `…/Attnd-Android/actions/workflows/android.yml/dispatches -f ref=main -f 'inputs[play_draft]=true'`: tests, the
  `release` bundle of the merged SHA, a **draft** on the production track (nothing goes to users). Version code
  `<run>000`.

### `store.android_rollout` · Play staged rollout
- First `play_action` `status`. A staged rollout from last week whose vitals were clean for 7 days: `complete` it
  first. Then `play_action` `promote`, `version_code` = the draft's, `rollout` `0.1` (refuses any version code that is
  not on the track). Widen in later weeks (0.1 → 0.5 → `complete`) only with clean vitals.

### `store.watch` · Crash / ANR spike?
- `play_action` `vitals` with the version code (Play Developer Reporting API; exit 3 = above Play's bad-behaviour
  threshold or twice the other versions; its data lags 1–2 days, so the next week's run checks the last rollout
  first). iOS: `app-review.yml` action `vitals` (read only without `brake`: crashes per 1,000 sessions of the version on
  sale against the version before it, Analytics Reports API; exit 3 = over 10, or over 2× the previous version and
  over 2 with ≥ 5 crashes; under 500 sessions is `VITALS no-data`, clean), `status`, and
  `logs errors --source ios --since <release>` on attnd-web (MetricKit crash and hang reports). Android app errors:
  `--source android`.

### `store.halt` · Halt / pause
- A spike: android.yml `play_action` `halt` (resume later with `resume`); `app-review.yml` action `pause` for the iOS
  phased release. Report with the numbers.

### `store.ios_brake` · iOS crash brake
- `…/Attnd-iOS/actions/workflows/app-review.yml/dispatches -f ref=main -f 'inputs[action]=vitals' -f 'inputs[brake]=true'`
  while a phased release runs: on a spike (exit 3) the same run pauses the phased release (`asc.py phased --state
  PAUSED`) and prints the status; the run is red with the numbers in its summary. Already paused: no-op; a COMPLETE
  release can't be paused (go to `store.hotfix`). Apple's data is 1–2 days late, so each week's run brakes the last
  week's rollout. The Play equivalent is `store.halt`'s `play_action` `halt` (the run does it on `vitals` exit 3).

### `store.hotfix` · Hotfix after a halted rollout
1. Stopped: iOS phased release PAUSED (`store.ios_brake` or action `pause`), Play rollout halted (`play_action` `halt`).
2. The fix on develop through `build.*` and `dev.*` like any change (TestFlight, Play internal testing, the launch
   suite); then `prod.merge` of the proven SHA.
3. iOS: ios.yml on main attaches the fixed build to a new editable version → `app-review.yml` `submit` with
   `build=<fixed build>` and **`phased=false`** (any unstarted phased release on that version is removed): it goes to
   everyone once approved and replaces the paused version. Or submit it phased and, once on sale with clean vitals,
   action `complete` (release to everyone).
4. Android: android.yml on main with `play_draft` → `play_action` `promote`, `version_code=<fixed>`, **`rollout=1`**
   (a completed release that replaces the halted one), or promote at `0.1` and `complete` after clean vitals.
5. Report: the spike's numbers, the halted versions, the fixed versions.

## 7. Rollback

### `rb.heroku` · Heroku rollback
- `heroku_watch.py rollback attnd-web --to v<release before this run's deploy> --yes`, then health, smoke and
  `selfcheck`. Migrations are not undone by a rollback: the code of the earlier release must run on the newer schema
  (the repo's migrations are additive; a migration that isn't is a stop rule at `build.gate`). Leave `main` as it is
  and report; the next run fixes forward on develop. A stack change: also `PATCH build_stack` back.

### `rb.db` · Database recovery
- The essential tier upgrades in place, so the old database is gone; recovery is a restore of the fresh backup into a
  new database on the old major, which loses the writes after the backup (maintenance mode was on, so none).
- From a machine that reaches the data API (the owner's, with the Heroku CLI):
  `heroku addons:create heroku-postgresql:essential-0 --version <old major> --as RECOVERY_DATABASE -a attnd-web --wait`,
  `heroku pg:backups:restore <b0NN> RECOVERY_DATABASE -a attnd-web --confirm attnd-web`,
  `heroku pg:promote RECOVERY_DATABASE -a attnd-web`, then health, smoke, `selfcheck`. The upgraded add-on stays
  attached; destroying it is the owner's call. The session can't reach the data API itself, so it reports with these
  exact commands and keeps maintenance mode on until the owner has run them.

## 8. Report

### `stop.fix` · Fix and prove again
- A red step, a flaky check or a finding: find the root cause, fix it on develop (with its test, in the repo where it
  lives, the owning doc in the same commit), then run again every step the fix touches (`build.*`, the deploy to dev,
  the launch suite, the soak) on the new SHAs. Repeat until it passes. The proven SHAs move to the fixed ones.
- Only what truly can't be fixed in the run goes to `stop.report`: a key or console setting only the owner has, an
  outside service down for the rest of the run, a store review. Say why in the report.

### `stop.report` · Stop: leave it on develop
- A red step that `stop.fix` can't fix in the run: nothing after it is released for that part. The change stays on develop; the report names the failing
  step id, the run URL, the first failing line and what was tried. Never retry a production step more than once.

### `report.owner` · Weekly report
- Plain words, for the owner, in this order: what was released where with versions (web release `vNNN` and SHA, iOS
  version + build and its review state, Android version code + rollout %), upgrades (from → to), errors fixed (root
  cause, commit), performance findings (route, p95 before → after), what was held back and why, owner tasks that block
  the run. Nothing needed: one line saying so.

### `report.record` · Record the run
- `heroku_watch.py run attnd-web -- python manage.py maintenance record --status <ok|failed|partial|nothing> --summary '<the report's first line>' --released '<web vNNN, iOS x.y (b), Android vc>'`
  (and on attnd-dev): the Last run strip on Platform → Architecture → Maintenance.

## Stop rules

- Anything red: don't release that part; leave it on develop; report with evidence.
- A failed or regressing production deploy: `rb.heroku` (and `rb.db` for a database upgrade), then report.
- Never delete production data, destroy an add-on, scale to zero or print a secret (names, shapes and fingerprints only).
- Never POST to production (smoke is GET only), never to the Stripe webhook.
- Can't prove a step (a host unreachable, a secret missing, a run that won't start): stop and report; never assume.

## Rules the repos already require

- Commits straight to `develop`; releases are develop → `main` merges. Every commit message ends with the session's
  trailers (`Co-Authored-By: Claude …` and `Claude-Session: …`, as the session's attribution note gives them);
  attnd-iOS commits also carry `[skip ci]`; API work carries its tracker id (`API-0NN: …`).
- Before committing: the arch check `--changed origin/develop` and the docs check in that repo; the doc that owns a
  changed file in the same commit; a dated line in `docs/decisions.md` for a decision.
- attnd-web: no new dependencies beyond the approved list; logging through `diagnostics.log`; every view declares its
  permission; parity and capabilities docs regenerated (`check.py --write`). Android: no third-party libraries, version
  checks above API 33, `AppLog`. iOS: Apple frameworks only, new files in both targets, CI warnings at zero.

## Gap audit: what the tests would not catch in an upgrade

| Gap | Cheap check (where) |
|---|---|
| Migrations on real data (locks, long rewrites) | The dev deploy's release phase on dev's data (`dev.deploy`); `migrate` has a 10 s lock timeout |
| A deploy-only setting check | `manage.py check --deploy` on dev (`health.perf`). Known: `oauth2_provider.E001` (hashed token storage with a refresh grace period) and `E003` (http redirect URIs allowed), from django-oauth-toolkit's RFC 9700 checks; a new one is a finding |
| The API contract | `events/tests_contract.py` in the suite (`build.web`) |
| The shipped apps decoding the new bundle | `play_action` `integration` / `tests_only` on `main` (`dev.launch` 3) |
| Push credentials after a crypto / google-auth upgrade | `selfcheck`: APNs JWT signed, FCM token minted (nothing sent); the journey's live pushes on dev |
| Stripe | The journey's test-mode payments on dev; `selfcheck` checks each server has the right key mode |
| Mailgun | `selfcheck`: an SMTP login (nothing sent; required on production) |
| Static files | collectstatic in web.yml's tests; smoke fetches hashed files; `selfcheck` reads the manifest |
| Slug size | `heroku_watch.py releases` (size per release): +20 % is a finding |
| GeoIP files | `selfcheck` opens both DB-IP files (a warning: the slug builds without them) |
| The release build of the apps (R8 / Release) | Not run on an emulator; the `dev` build type is R8-minified like release and goes to internal testing; iOS Release archives on main before submit. Remaining gap |
| iOS UI | No XCUITest yet; the journey's simulator participant walks the app |
| Production-only traffic | `prod.watch` against last week's baseline |

## Owner setup this run depends on

- The `production` environments in the three repos must not wait for a reviewer (an unattended run would stall).
- Play: enable the **Google Play Developer Reporting API** in the Cloud project of the Play service account (vitals),
  and `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON` readable from attnd-android's `dev` environment (status / vitals run there).
- Recommended: the attnd-web repository variable `JOURNEY_GATE` = `true`, so the production deploy itself refuses a
  merge without a passing journey on its develop commit.
- iOS crash brake: once, `app-review.yml` action `vitals` with `request_reports=true` (creates the app's ONGOING
  Analytics Reports request; the ASC key is Admin, which may do that); data follows 1–2 days later. Until then vitals
  reports `VITALS no-data`.
- First run only: the new workflow inputs (`play_action`, `tests_only`, `app-review.yml`'s `build` / `phased` /
  `action` / `brake` / `request_reports`) exist on `main` once that repo's first release merge lands; until then dispatch them with `ref=develop`
  where that runs nothing on production, or do the step by hand.
