---
kind: reference
summary: CI/CD for all three repos: lean mode now, the full pipeline and how to restore it.
read-when: changing CI workflows in any repo
owns:
  - ".github/workflows/**"
  - "scripts/ci/**"
---
# CI/CD pipelines (all three repos)

## Current mode: LEAN (early build-out, since Nov 15, 2026)
The repos are private, so GitHub Actions minutes are limited (macOS minutes bill at ~10× Linux). While there are no
real users, CI runs the bare minimum needed to iterate:

| Repo | What runs automatically | Off (until "full" mode) |
|---|---|---|
| attnd-web | push to develop or main: **Checks & tests** (Linux). The two Heroku deploys are off since the move to Azure (repository variable `HEROKU_DEPLOYS`); releases go through the Azure connector ([`azure.md`](../ops/azure.md)) | Integration · dev, Integration · prod (live tests) on push; `upgrade-deps.yml` **Weekly maintenance** is manual only (tasks `outdated`, `live-tests` / `smoke` against dev or production, `db-info`, `db-backup`, `db-upgrade` with `confirm` = the app name), started by the weekly maintenance session ([`docs/ops/weekly-maintenance.md`](../ops/weekly-maintenance.md)) |
| attnd-ios | push to develop: **Archive & upload** only (Dev → TestFlight, ~8 Mac min). Push to main: Test + Archive + Submit for App Review | The Test job on develop pushes (unit tests: run by hand with "Run workflow", or set CI_FULL); Integration · dev / prod |
| attnd-android | push to develop (since Dec 9, 2026, like iOS → TestFlight): **Unit tests & lint** + **Signed bundle** → **Publish to Play internal testing** (Linux, a few minutes); pull requests: Unit tests & lint (+ `assembleDebug`); `arch.yml` on every push and PR. **main has no push trigger**: a production release is Run workflow on main, with the owner's OK | The integration matrix (needs CI_FULL); automatic production releases on push to main |
| manual workflows (all repos) | store text, store screenshots, symbolicate (iOS), weekly maintenance (web). The weekly maintenance also dispatches on main: android.yml `play_action` (`integration`, `status`, `vitals`, `promote` with `version_code` + `rollout`, `halt`, `resume`, `complete`; the default `release` is the normal pipeline) and ios.yml `tests_only` / app-review.yml `action` (`submit` with `build` + `phased`, `status`, `vitals` with `brake` = the iOS crash brake that pauses the phased release on a spike, `pause`, `resume`, `complete`; a hotfix = `submit` with `phased` off or `complete`, Play `promote` with `rollout` 1 or `complete`). Nothing reaches a store without one of these inputs | — |
| Customer journey (web, manual) | `journey.yml` by hand only: setup → web (Playwright against dev.attnd.app) and android (attnd-android at `android_ref`: debug build on a headless KVM emulator, plain sdkmanager/avdmanager, no third-party action; `android_ref` `skip` leaves it out) and ios (attnd-ios at `ios_ref`: Debug simulator build on the `xcode-27` Mac runner, simctl-driven, never uploaded; `ios_ref` `skip` leaves it out) → teardown (always); never deploys, and web.yml's dev deploy waits while a journey runs (`scripts/ci/dev_lock.py`); artifacts `journey-web-<run>`, `journey-android-<run>` and `journey-ios-<run>` 14 days ([`journey.md`](journey.md)). Phase 4 (live pushes to the run's own devices on dev, changes during the event, offline, `attended` for the owner's phone) adds no job. Its release gate in web.yml (`journey-gate`) is off until the repository variable `JOURNEY_GATE` is `true` | the gate |
| "See it work" story (manual) | iOS / Android store-screenshots.yml with input `story` (the story states from attnd-web develop's `home/story/apps.json`, artifacts `story-ios` / `story-android`, never uploaded to a store); then web `story.yml` (console capture with recorded AI, ffmpeg clips, artifact `story-set`, `publish_story` against attnd-dev only): [`web/see-it-work-story.md`](../web/see-it-work-story.md) | — |

Working rules in lean mode (Claude follows these):
- **Android**: every push to develop builds and uploads to Play internal testing, so batch commits and push when a
  change is ready to try on the phone. Never run the workflow on main (production) without the owner's OK.
- **iOS**: batch commits and push when a change is ready to try on the phone (each push = one ~8-minute Mac archive).
  Before pushing, run the pure-logic tests in the Swift-on-Linux harness (the planner/assistant/tab/proposal tests);
  run the full XCTest suite by hand ("Run workflow" on develop) before a release, or when something risky changed.
- **Web**: Linux minutes are cheap; normal pushes are fine. Docs-only commits (`*.md`, `docs/**`) never run, except a change to `docs/arch.toml` or `docs/docs.toml` (a rule flip runs the check).
- Newer pushes cancel older runs on develop (all repos).
- Artifacts: iOS dSYMs kept 30 days (was 90), test results 7 days, web `arch-report` and `platform-graph` 14 days.
- The platform graph ([`platform-graph.md`](platform-graph.md)): web.yml's **Platform graph** step builds
  `platform-graph.json` after the architecture check (never blocks), the deploy jobs download it and
  `scripts/ci/heroku_deploy.sh` ships it in a throwaway commit that only Heroku sees (never in the GitHub repo), with
  the screenshots of the newest successful screen captures (`platform-screens/`): the apps' store-screenshots.yml and
  web.yml run by hand with `screens: true` (artifacts `screens-ios`, `screens-android`, `screens-web`, 90 days).
- The architecture check (`scripts/arch/check.py`, [`architecture-checks.md`](architecture-checks.md)): web.yml's
  Checks & tests job (after cloning the app repos' `develop` next to it for the cross-repo rules; skipped with a
  notice if that fails); iOS's own Linux workflow `arch.yml` on every push (so `docs/arch.toml` changes run it without
  a Mac archive); Android's own Linux workflow `arch.yml` on every push and pull request (like iOS's). The apps' docs check runs as the `docs-check` rule there (no longer a hard step in ios.yml / android.yml).

## Full mode (restore before real customers)
1. In each repo, set the repository variable **`CI_FULL` = `true`** (Settings → Secrets and variables → Actions →
   Variables), or: `gh variable set CI_FULL --body true --repo apbeers/Attnd-Web` (and `Attnd-iOS`, `Attnd-Android`).
   That re-enables: web Integration · dev + prod; iOS Test on every push + both integration suites; Android integration.
2. Android: develop pushes and pull requests already run (since Dec 9, 2026). For automatic production releases, add
   `main` to `push: branches` in `.github/workflows/android.yml` (only with the owner's OK).
3. Web: the weekly maintenance is started by a Claude Code session, not a cron ([`docs/ops/weekly-maintenance.md`](../ops/weekly-maintenance.md)).
4. iOS: dSYM retention back to 90 days if symbolication needs older builds.

What the full pipelines do (as built through Nov 15, 2026):
- **Web**: tests on Postgres 18 (`--parallel auto`), then the **Architecture check** step
  ([`architecture-checks.md`](architecture-checks.md): always runs, warnings only annotate and fill the step summary,
  only `error` rules fail the job; the `arch-report` artifact holds the JSON), deploy dev (develop) / production (main) via
  `scripts/ci/heroku_deploy.sh` with a health check, live integration suites (`live_tests/`) against dev after its
  deploy and against production with the DEMO-only CI key (informational); a collectstatic build before the tests (as the release phase runs it).
- **iOS** (`ios.yml`): Test (Mac, `xcode-27`, Xcode 27.2): build-for-testing once while the simulator boots, then
  Unit tests, Integration · dev, Integration · prod on that build; Archive & upload (Dev on develop, Release on main,
  `get-task-allow` check, dSYM artifact); Submit for App Review on main (`asc.py metadata` + `release`). Compilation
  cache (CAS) kept per job. ~8–9 min push → TestFlight.
- **Android** (`android.yml`): Unit tests & lint (+ `lint_summary.py`), Integration · dev / prod matrix, Signed bundle
  (`bundleDev` / `bundleRelease`, mapping upload to attnd-web on main), Publish to Play (internal on develop,
  production on main with listing + mapping). Gradle caches per job. ~4–5 min.

## Planned for later (with real customers)
- Tickets' end-to-end tests (live_tests/live_tickets.py, the web job "E2E · dev (tickets)" with e2e/tickets_e2e.py
  and its `E2E_ORGANIZER_*` secrets) moved with ticketing to the git branch `parked/tickets`; the
  `E2E_ORGANIZER_*` secrets are unused until it comes back.
- One end-to-end test per user-facing flow on every develop push (join, bundle, push, planner/assistant, Studio
  publish, forms, diagnostics, passkey sign-in), so the three repos are always checked together.
- Pull-request based flow with required status checks on `main` (branch rulesets) once there are users.
- iOS UI tests (XCUITest) — the reason the tested code stays in the app target (no simulator-free package).
