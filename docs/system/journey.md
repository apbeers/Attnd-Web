---
kind: reference
summary: The customer journey on dev: one workflow drives a real customer's path end to end (public site, sign-up and AI import, claim, Stripe test payments, console edits seen by attendees); the run API, the test festival site, step names, timeouts, the participant protocol for the apps, cleanup and the release gate.
read-when: changing the customer journey, its run API or test site, adding a participant (iOS, Android), or the release gate
owns:
  - "journey/**"
---
# The customer journey (dev only)

One workflow, **Customer journey** (`.github/workflows/journey.yml`, run by hand only), walks a real customer's path
end to end against **dev.attnd.app** and nothing else: the public site, an organizer who signs up from the home
composer and imports a festival website with the real AI, the join links, a prospect claimed through a pitch page,
Stripe test payments, and console edits checked the way a phone sees them (the API v2 bundle). Phase 1 is the web
participant; phase 2 adds the Android emulator and phase 3 the iOS simulator as attendees of the same run (below);
phase 4 runs the event live: real pushes to the phones, changes during the event, offline and back, and an optional
attended mode where the owner's own phone joins the run.

It never deploys, never runs on a schedule and never touches production: every endpoint answers 404 unless
`JOURNEY_CI_KEY` is set, and always on production whatever its config (`journey.runs.enabled`), and the workflow's
key loader refuses any Heroku app but `attnd-dev`.

## Pieces

| Piece | Where |
|---|---|
| Run record (`JourneyRun`, `JourneyMark`) and the service (create, marks, what the run made, inspect, health, AI spend, cleanup, finish) | `journey/models.py`, `journey/runs.py` |
| Run API and the test festival site | `journey/views.py`, `journey/urls.py` (mounted at `/journey/`), `journey/site.py`, `journey/templates/journey/site.html` |
| CI staff account | `journey/management/commands/journey_staff_account.py` |
| Web participant (Playwright, Python) | `journey/web/run.py` (entry), `journey/web/steps.py` (steps), `journey/web/lib.py` (run API, attendee API, TOTP, step recorder) |
| Workflow, keys, release gate, dev lock | `.github/workflows/journey.yml`, `scripts/ci/journey_env.sh`, `scripts/ci/journey_gate.sh`, web.yml's `journey-gate` job, `scripts/ci/dev_lock.py` |
| Android participant | attnd-android `scripts/journey/` (`run.py`, `device.py`, `runapi.py`, `emulator.sh`; its `docs/ci-and-store.md` → Customer journey) |
| iOS participant | attnd-ios `scripts/ci/journey.sh` (build + simulator), `scripts/ci/journey.py` (the steps), `scripts/ci/journey_qr.swift`, the app's `JourneyProbe.swift` (its `docs/testing.md` → Customer journey) |

`journey/web/` is stdlib + Playwright only (installed by the workflow: `pip install playwright==1.66.1`), never a
project dependency and never collected by `manage.py test`. The architecture check treats it like `live_tests/` (CI code: `print`, `urllib` and
broad `except` are fine there). The server side is a normal Django app (`journey`, top
of the layering graph: it imports what it inspects and cleans up; nothing imports it).

## Keys

| Name | Where | What |
|---|---|---|
| `JOURNEY_CI_KEY` | Heroku `attnd-dev` config (never production) | Turns the app on and is the run API's bearer key |
| `API_KEY` | Heroku `attnd-dev` (already there) | The apps' static key: the runner's attendee checks (device ids `ci-journey-<run>-…`, never counted; pushed to on dev only, below) |
| `GOOGLE_SERVICES_JSON_B64` | GitHub secret, or `JOURNEY_GOOGLE_SERVICES_JSON_B64` in attnd-dev's config (optional) | The Android app's Firebase config (its google-services.json, both packages), base64 on one line: the Android job's build registers a real FCM token. Not a secret (it ships in every APK); without it the Android phone has no FCM |
| `JOURNEY_STAFF_EMAIL`, `JOURNEY_STAFF_PASSWORD`, `JOURNEY_STAFF_TOTP` | Heroku `attnd-dev` | The CI staff account (below) |

`scripts/ci/journey_env.sh` takes each from a GitHub secret of the same name when the repository has one, otherwise
from attnd-dev's config vars (read with the `dev` environment's `HEROKU_API_KEY`), masks every value and prints
only names. So the dev config is enough; the GitHub secrets are optional overrides (SETUP.md has the `gh secret set`
lines).

### The CI staff account

`heroku run -a attnd-dev python manage.py journey_staff_account` creates or updates it from the three
`JOURNEY_STAFF_*` config vars (nothing typed or printed). Least permissions: the **Staff** group only (prospects,
claims, the Emails log), not `is_staff` (no Django admin), no platform-admin role, with a confirmed authenticator app
(the TOTP secret) as its second factor. The command refuses on production, without `JOURNEY_CI_KEY` and for a
superuser's email. The runner signs in with a fresh TOTP code (`lib.fresh_totp`: each 30 s step once).

## The run API

`/journey/api/runs/…`, JSON in and out, `Authorization: Bearer <JOURNEY_CI_KEY>` or `X-Journey-Key: <JOURNEY_CI_KEY>` (for
clients behind a proxy that sets `Authorization` for the host itself): 404 while the app is off, 401 with
a wrong key, 405 for a wrong method, 404 for an unknown run. A run touches only what it made (below).

| Method | Path | What |
|---|---|---|
| POST | `/journey/api/runs/` | New run (`refs`, `options`, `ci_url`); 201 with the run's description |
| GET | `/journey/api/runs/<run>/` | The run: `run`, `status`, `web_sha` (dev's `HEROKU_SLUG_COMMIT`), `site_url`, `emails` (`org`, `claimer`), `device_prefix`, `stripe_mode` (`test` / `live` / `none`, by the key's prefix only), `places` (Places quota: `searches_left`, `enough`), `store` (App Store / Play URLs), `event` (below, once named), `marks` |
| POST | `/journey/api/runs/<run>/event/` | Name the attendees' event (`code` or `id`; one of the run's own, 404 otherwise) |
| POST | `/journey/api/runs/<run>/price/` | Give one of the run's events its own plan price (`id` or `code`, `plan`, `price` ≥ 0.50; `platform_admin.plans.set_event_price`, logged with `via` `journey`) |
| GET / POST | `/journey/api/runs/<run>/marks/` | GET `?since=<seq>`: marks after that sequence number. POST `{participant, step, status, detail}`: one mark per (participant, step), updated in place with a new `seq`; 409 once the run is closed |
| GET | `/journey/api/runs/<run>/inspect/` | What the run made: accounts, events (status, owner, testing-only, paid, plan, dates, time zone, address, pin, places, items, invoices with `amount` and `total_paid`, claims), prospects, the Emails log rows to the run's addresses, and `devices` (the run's phones: `device` without the prefix, platform, whether dev has a `push_token` / `live_activity_token` (never the tokens), `subscribed`, `app_clip`, `event`) |
| GET | `/journey/api/runs/<run>/health/` | Since the run started, server-wide (dev is quiet): new and recurring error groups, failed or lost JobRuns (not `journey`), crash reports, the Places quota, and `ai` (the run's AI credit: USD, calls, by feature). The job watchdog's alerts about the `journey` job itself (`task.job.failing` / `task.job.stuck` with domain `journey`: an earlier run failed, or this one runs long) are listed under `ignored`, not as errors |
| GET | `/journey/api/runs/<run>/qr.png` | The attendees' event's join QR (PNG; it encodes `event.links.qr`) |
| POST | `/journey/api/runs/<run>/cleanup/` | Delete what the run made (below); returns the counts |
| GET | `/journey/attend/<attend>/`, `…/qr.png` | Attended runs only (below): the owner's page (the QR, what the run saw), no key |
| POST | `/journey/api/attend/<attend>/marks/` | Attended runs only: `{step, status, detail}` from the owner's phone, participant `device`, steps `device.…`; the attend token is the credential; 404 once the run is closed |
| POST | `/journey/api/runs/<run>/finish/` | Close the run: `status` (`passed`, `failed`, `blocked`, `cancelled`), `summary` (kept; the artifacts link goes on the JobRun) |

`event` in the description, once named: `id`, `code`, `name`, `time_zone` and `links`: `universal`
(`https://dev.attnd.app/join/<CODE>/`, the App Clip / Universal Link / App Link URL), `qr` (the API above), `qr_png`
(the public QR image), `scheme` (`attnd://join/<CODE>`), `open_in_app` (the per-platform open links) and `preview`
(the owner's preview-phone link, API-026 `?preview=<token>`).

### What a run made, and cleanup

Ownership is decided on the server, never sent by CI: accounts `journey-<run>-<role>@example.com` joined after the run
started; prospects created after it whose website is the run's test site; events owned by those accounts or linked to
those prospects (the claimed test event too). Cleanup, in order: Stripe test customers of those events' invoices
(`platform_admin.billing.delete_test_customer`, refused for anything but an `sk_test_` / `rk_test_` key and a `cus_`
id), CI devices of the events deleted and other devices detached, prospects, import jobs, events, accounts (an event
or account whose delete a row written meanwhile refuses, such as an import's follow-up task still recording its AI
spend, is deleted again after a moment, up to four tries). Events and accounts are deleted inside
`platform_admin.models.deleting_test_billing()`, so their test invoices and payments go too (everywhere else an
event with a paid or open invoice can't be deleted; the block raises on production). It logs
`server.journey.cleanup` with the counts and stores them on the run; running it twice is harmless.

Each run is a JobRun of kind `journey` (Platform → Jobs, "Customer journey (dev CI)", stuck after 90 minutes) with
the workflow link and artifacts link in its detail. Log events: `server.journey.started`, `server.journey.finished`,
`server.journey.cleanup`, `server.journey.stripe_cleanup_failed`.

## The test festival site

`/journey/site/<run>/` (home), `schedule/`, `map/`, `faq/`, `workshop-schedule.pdf`, `festival-map.png`: "Lantern
Nights on Sundance Square", Fort Worth (venue 420 Main St, pin 32.7539, -97.3318), today and tomorrow in
America/Chicago, built from the run's start time (`journey/site.py`). It answers only while its run is open (6 h) and
not cleaned up, carries `noindex` (meta and `X-Robots-Tag`), and robots.txt off production allows `AttndBot` on
`/journey/site/` only when `JOURNEY_CI_KEY` is set (everything else stays `Disallow: /`).

It exercises the importer's known weak spots (event-creator rounds 1–5, [content-pipeline.md](../web/content-pipeline.md)):
places with real street addresses near the plaza, a crossing ("Main St at 3rd St"), a "between" block, a place "on
the plaza" (takes the venue's pin), amenities with only the city or several spots (must stay unpinned), mixed time
formats, an item "after midnight", workshops only in the PDF, the map only as an image, an FAQ, and a staff-only
marker (`Bluebonnet-7731`) in an HTML comment and in the prospect's staff notes that must never reach attendees.

## Running it

- **The workflow**: Actions → Customer journey → Run workflow (`ios_ref` / `android_ref` default to `develop`;
  `skip` leaves that phone out, as do `none`, `-` and empty in the form) (or `gh api -X POST
  repos/apbeers/Attnd-Web/actions/workflows/journey.yml/dispatches -f ref=main -f 'inputs[android_ref]=skip'
  -f 'inputs[ios_ref]=skip'` for the web participant alone: an empty input sent through the API falls back to
  `develop`). **Partial runs**: `only` (comma-separated phases of `run.py`, e.g. `import,payments` with `skip_ai`)
  runs the web participant alone for those phases, a few minutes: no phones, no health step unless named, no
  release-gate status, and a concurrency group of its own, so it neither waits behind a full run nor cancels one
  that is waiting (GitHub keeps a single pending run per group and cancels the older one). The jobs check out the commit dev runs when GitHub has it
  (setup's `checkout` output), else the dispatched commit: a deploy's slug commit is a throwaway one only Heroku
  sees (`heroku_deploy.sh` adds the platform graph). GitHub offers a workflow for
  dispatch only once its file is on the default branch, so it can be started from the develop → main merge that
  brings `journey.yml` to main onwards; it still runs develop's copy with `ref=develop`.
- **From a shell** (a cloud session included): the env in `journey/web/run.py`'s docstring with `JOURNEY_CLEANUP=1`.
  Behind an egress proxy the browser uses `HTTPS_PROXY`, and the run key goes in `X-Journey-Key` (the proxy may own
  `Authorization` for dev.attnd.app; it then supplies the apps' API key itself). Stripe Checkout needs
  `checkout.stripe.com` and Stripe's frames to be reachable; otherwise run with `JOURNEY_SKIP_PAYMENTS=1`. With a
  phone alongside, set `JOURNEY_APPS=android` here and start attnd-android's `scripts/journey/run.py` with the same
  `JOURNEY_RUN` (`JOURNEY_DRY=1` without an emulator).

## The web participant: steps

`python journey/web/run.py` (env in its docstring; `JOURNEY_ONLY` picks phases, `JOURNEY_CLEANUP=1` cleans up for a
local run). Each step posts `reached`, then `done` / `failed` / `skipped` marks as participant `web`, and records a
screenshot (`screens/NN-<step>.png`), its time and facts. Assertions are tolerant where an AI or Google decides the
detail and exact where our code does.

| Group | Steps |
|---|---|
| public | `public.home.{desktop,phone}-{light,dark}` (composer, gallery cards with QR, store badges = the run's `store`, no script errors), `public.legal.{privacy,bot,brand}`, `public.see_it_work` |
| org | `org.composer` (the test site's URL in the home composer, or by hand with `skip_ai` / too few Places searches), `org.signup` (unique email), `org.chat_default_off`, `org.import` (the real AI import, up to 15 min) or `org.blank_event`, `org.review`, `org.publish` (event status + publish the draft; names the run's event), `org.import_result` (name has "Lantern Nights", dates today, ≥ 3 places pinned within 1 km of the venue, ≥ 6 timed items, no staff marker) |
| join | `join.links` (iPhone: the page with the App Clip card and App Store link; Android: Play with the code; desktop page store links; the QR PNG; the AASA has `/join/` and the App Clip) |
| claim | `staff.signin` (password + TOTP), `staff.prospect` (with staff notes), `staff.test_event_start` (Create test event), `staff.test_event` (its AI import done), `staff.test_event_text` (no staff marker in the bundle), `staff.pitch_link`, `claimer.pitch_page` (pricing, noindex, Claim link), `claimer.signup_and_claim`, `staff.approve_claim` (owner = claimer, no longer testing-only, prospect claimed), `claimer.owns_event` |
| stripe | `stripe.test_mode` (blocked unless the key is a test key), `stripe.declined` (4000 0000 0000 0002: an error, nothing paid), `stripe.pay` (the event's own Standard price set to $0.50 through `price/`, Pay now shows it, 4242: webhook → paid, the paid invoice is 0.50), `stripe.three_d_secure` (4000 0027 6000 3184 completes), `stripe.portal`, `stripe.emails` (invoice and receipt in the Emails log). A Checkout or portal step that fails leaves **diagnostics**: what Checkout showed just before Pay and at the failure (visible fields filled or empty and invalid, never their values; validation messages; buttons and whether they are disabled; frames; the start of the page text; and, per child frame, its fields and buttons), in the job log, `summary.md`, `results.json` and the step's mark detail (`GET …/marks/`), so a failure can be read without the artifact. The Checkout driver looks for the form in the page and in every frame: since Dec 2026 Managed Payments' Checkout ("Sold through Link") puts the payment methods, card fields and Pay in a "Secure embedded form frame" (journey #57/#58 timed out on the page's own `button.SubmitButton`) |
| console | `console.preview_join` (the preview phone), `console.place_add_draft` (seen by the preview phone, not attendees), `console.place_publish`, `console.place_edit_and_pin`, `console.place_hide`, `console.place_delete`, `console.item_add_edit`, `console.item_hide_delete`, `console.existing_item_time`, `console.theme`, `console.tabs`, `console.ask_attnd` (one chat edit), `console.notify_now`, `console.notify_scheduled` (not in the bundle early), `console.notify_urgent` (priority urgent) |
| apps | only with `JOURNEY_APPS`: `apps.ready` (before the console group: the **first** phone's `app.ready`, up to 30 min; the others are `late` and join in when ready; skipped when none is ready) and `apps.done` (before `after.health`: each phone's `participant.done`, up to 30 min while its job runs, 2 if every phone fell behind; skipped if late). In Actions the web participant also reads the phones' jobs (`GH_TOKEN`, `lib.WorkflowJobs`, every 20 s): a phone whose job has ended, or hasn't started after 7 min (`JOURNEY_APP_START_TIMEOUT`, 420 s: no runner), is "no participant" at once, in these two steps and the per-edit waits. Neither ever fails the web job |
| live | after the console group (phase 4, `JOURNEY_ONLY` phase `live`; each phone's mark is waited for as in the console group): `live.setup` (two items around now added: one running since 10 min ago, one in 25 min; each phone puts both in My schedule, and its Live Update / Live Activity follows them), `live.item_move` (the next item 30 min later), `live.item_cancel` (the running item deleted: My schedule says it was cancelled), `live.urgent` (an urgent announcement: a real push on dev; facts `devices`, which phones dev has a token for), `live.offline` (reached → waits up to 240 s for each phone's `app.offline`: network off, the event opens from what it stored; then an update sent and the next item renamed; done → the phones back online catch up) |
| attended | only in an attended run (below): `attended.join` (before `live.setup`, up to `JOURNEY_ATTEND_TIMEOUT`, 900 s, for the owner's phone's `device.joined`; skipped when none came), `live.urgent`'s fact `owner_phone` (its `device.urgent` / `device.push`, 120 s), `attended.marks` (after `live.offline`: the phone reported `device.joined` and `device.urgent`) |
| after | `after.health` (no new error groups, failed jobs or crash reports in the window) |

A step that needs an earlier one's result is **skipped** with the reason; one that can't run for a reason outside
the code (missing staff secrets, a live Stripe key) is **blocked**. The job fails only on a **failed** step.

Timeouts: a console change must reach the attendees' bundle within 90 s (polled every second), an AI import 15 min, the webhook marking an event paid 2 min, each browser action 30 s; the web job 100 min
(60 on its own; the phones' joins and their check of each edit add to it).
The staff's test event import starts while the organizer's runs (`organizer_import(meanwhile=claim_start)`): dev
runs up to three AI imports at once, so the two take about as long as one.
The Places quota guard: with fewer than 60 Text Search calls left today (dev's counter; production shares Google's
400-a-day project quota but keeps its own count) the imports are made by hand instead.

The Playwright browser is cached between runs (`~/.cache/ms-playwright`, keyed on the Playwright version).
It installs the headless shell only (`--only-shell`, all the journey launches) within an 8-minute step timeout, and
runs `install-deps` (apt) only when the browser doesn't start on the runner image as it is.
Artifacts (`journey-web-<run>`, 14 days): `screens/`, `results.json` (every step, facts, health, cost) and `summary.md` (also the job's step summary). **No Playwright
traces in CI**: the repository is public and a trace holds the requests, dev staff session cookies included (launch
audit, Dec 11, 2026). A local run records them with `JOURNEY_TRACE=1` (`traces/NN-<step>-<i>.zip`, a failed step's
chunk per browser context, `lib.Journey.trace_chunk`: `playwright show-trace`).

## Dev stays put while a journey runs

A dev deploy (web.yml `deploy-dev`) first runs `scripts/ci/dev_lock.py deploy`: while a Customer journey run is in
progress it waits (up to 110 min, then deploys with a warning), so dev doesn't restart or change under a journey. A
journey's setup runs `dev_lock.py journey` before it makes the run: it waits (up to 15 min) only for a dev deploy
already pushing to Heroku. Neither waits for the other's wait, so they can't deadlock; a newer push to develop still
cancels a deploy that is waiting. Not a shared `concurrency` group: GitHub cancels a pending run in a group when a
newer one queues, which would drop a dispatched journey on the next push.

## Participant protocol (phases 2–3)

An app participant (the Android emulator, the iOS simulator) joins a run the web participant made:

1. Poll `GET /journey/api/runs/<run>/` until `event` is set (the web participant names it after `org.publish`).
2. Open `event.links.universal` (or scan `event.links.qr`) as an attendee; for the owner's preview phone, the
   `preview` link. Device ids start with the run's `device_prefix` (`ci-journey-<run>-`) so the server never counts
   them; on dev it pushes to them (Live pushes, below).
3. Join, then post `app.ready` (both right after the joins; each walks the app between the edits): the web
   participant (`JOURNEY_APPS`) starts the console edits as soon as the **first** phone is ready
   (`apps.ready`, up to 30 min; detail `<app>: done` for it, `late` for the others, skipped when none is ready), so a
   slow phone never holds the others. A late phone joins in when it posts `app.ready`: from the next edit on the web
   waits for its mark too (`lib.Journey.promote_ready`). The edits made before its `app.ready` (their `done` mark's
   `seq` is lower) it checks against the latest state (iOS: one refresh, then each step's check on the app and the
   bundle, `late`, `superseded` when a later step changed it) or skips (Android); it still posts a mark for each.
4. Follow the web participant's marks with `GET …/marks/?since=<seq>`: each console step is `reached` before the
   change and `done` after it is published and in the bundle; its `detail` names what to look for (`place`, `item`,
   `local_start` as event-local `HH:MM`, `words`, `title`, `primary`, `hidden_tab`). Check that the app shows it and
   post the step's own mark: the web participant waits up to 180 s for every phone's mark on each step a phone
   checks (`lib.APP_CHECKED`; facts `android: done|failed|skipped|timeout` and `apps_wait_s`, the wait, which the
   step's own time leaves out, on the web's step), so a place is seen
   before the next step hides it; after two missed steps in a row it stops waiting for that phone.
5. Post the app's own marks as participant `ios` or `android` with the same step names (`done` when the app shows
   it, `failed` with a `detail`), plus app-only steps (`app.join.*`, `app.ready`, `app.push`…), and
   `participant.done` last, whatever happened: the web participant waits for it before `after.health` (`apps.done`).
6. Never clean up; the teardown job does, after every participant has finished. The run's status is `passed` only
   when every job that ran succeeded.

## Live pushes (phase 4)

On dev the server pushes to the journey's devices like to real ones (`events/push.py` `journey_pushes` / `pushable`):
`ci-journey-…` devices get the content pushes, notifications, urgent announcements and Live Activity updates their
event sends, while `JOURNEY_CI_KEY` is set and never on production (the same rule as the run API: `SITE_URL` must not
be attnd.app). They are still left out of every count (`Device.objects.real()`, reach, the jitter's size) and other
`ci-` devices (the live integration suites) still get nothing. iOS tokens of journey devices come from simulators,
so they go to APNs' sandbox host whatever `APNS_USE_SANDBOX` says (`_sandbox_tokens`); everything else on dev goes
where it went before. What reaches a phone, per platform:

| | Android (emulator, `google_apis` with Play services) | iOS (simulator on an Apple-silicon Mac) |
|---|---|---|
| Push token | real FCM token when the build has the Firebase config (`GOOGLE_SERVICES_JSON_B64`, above); `app.push` checks dev has it | a real sandbox APNs token only for a signed build with `aps-environment` (see the iOS participant). The ad-hoc signed build (no team, no profile) builds and installs, but on GitHub's macOS runner APNs never answers its registration (no token, no error; run 48208626320): a token is bound to a team and app id, so this needs team signing with a development profile for `com.arcu.Attnd` on the runner (an owner step); until then `app.push.token` is skipped and pushes are `simctl push` (which refuses a silent push: `UNErrorDomain` 1401) |
| `content_updated` | real FCM data message; `app.push.content_updated`: a live change seen on the Live Update without touching the app within 45 s | real when the simulator has a token, else `simctl push` (as phase 3) |
| Urgent announcement | real FCM high-priority data message: the urgent notification in the shade (`dumpsys notification`) | real alert when there is a token, else the bundle's urgent block |
| Live Update / Live Activity | the Live Update notification's text (`live_update` channel) after each live change; while the console's urgent announcement is still up it shows that instead of Now / Next (`live_follows: false`), so then only its text is reported | the app-side state the probe reports (`live_activity`; so far none starts on the CI simulator) |

## During the event (phase 4)

The test site's event is open while the run works (it opens an hour before the run started), so the `live` group's
items are happening now: each phone hearts both, checks the Live Update / Live Activity follows them, sees "X moved
to 8:30 PM." and "X was cancelled." in My schedule (`docs/shared/my-schedule.md` §3) and the urgent banner, then
goes offline (Android: airplane mode, Wi-Fi and data off with adb; iOS: the app's own network layer refuses every
request in a journey launch, `JourneyProbe` offline) and reopens the event from its stored copy before the web
changes it again; back online it must catch up without a reinstall.

## Attended runs (optional: the owner's own phone)

Run the workflow with **attended** ticked (or `-f 'inputs[attended]=true'`). The setup job's summary links the run's
attend page `https://dev.attnd.app/journey/attend/<attend>/` (open on a computer; it reloads every 15 s): once the
organizer's import has made the event it shows a QR of the event's join link with `?journey=<attend>`. Scan it with
the phone (a dev, TestFlight or Play internal testing build: the dev server). Dev and debug builds that open a join link with that parameter post
marks to `/journey/api/attend/<attend>/marks/` as participant `device`: `device.joined` after the join,
`device.push` for each push of that event, `device.urgent` when the urgent announcement arrives and `device.live` when the
Lock Screen follow (Live Activity / Live Update) shows. Release builds never post them. The web participant waits for
the phone at `attended.join` (15 min, then goes on without it) and checks its marks at the end (`attended.marks`).
The attend token is derived from the run key (`runs.attend_token`), answers only while that attended run is open, and
lets its holder do nothing but join the run's test event and post `device.…` marks. The phone is a real device: dev
pushes to it as to any attendee (TestFlight and Play builds use APNs production / FCM, as dev always does).

## The Android participant (phase 2)

`journey.yml`'s **Android (emulator)** job (when `android_ref` isn't empty; 100 min) checks out attnd-android at
`android_ref` next to this repo, takes the keys from the dev environment like the others (`journey_env.sh`: dev's
`API_KEY` is the app's static key), builds `assembleDebug` (dev server, `com.arcu.attnd.debug`, no Maps key, no
Firebase config) **without the key**: the participant writes it into the app's device file before each launch
(attnd-android `DevicePrefs.journeyApiKey`, debug builds only), so the APK and Gradle's outputs hold none and are
cached (this repo is public, and Actions caches are readable by its workflows): the APK per app source (key
`journey-android-apk-v1-dev-fcm<0|1>-<hash of app/ (with google-services.json when written), gradle/, the build files>`; a change to `scripts/journey/` only skips
Gradle and Java), Gradle's dependencies and build cache otherwise (`journey-gradle-v1-<build files>-<apk key>`,
saved after a build that missed it). An `android_ref` from before the keyless build is built with the key and
nothing is cached. It boots a headless `google_apis` API 37 emulator on the runner's
KVM with plain `sdkmanager` / `avdmanager` (`scripts/journey/emulator.sh` there, no third-party action; `emulator.sh
prep` sets up KVM and the system libraries while the caches restore, `start` sets the emulator up and boots it in the
background while Gradle builds; the emulator and its system image are kept in
the Actions cache, key `journey-android-sdk-v1-37.0-google_apis-x86_64`, restored before the boot and saved after a
run that missed it) and runs
`scripts/journey/run.py`, a host-side adb driver (`uiautomator dump`, `input`, `screencap`; the run key stays on the
runner). Artifacts `journey-android-<run>` (14 days): screenshots per step, results.json, summary.md, logcat,
emulator log.

| Group | Steps (participant `android`) |
|---|---|
| join | `app.join.universal` (must resolve to the app: the debug build's dev.attnd.app filter, approved with `pm set-app-links-user-selection`), `app.join.open_in_app` (the intent:// link, package swapped for the debug one), `app.join.scheme` (skipped: Android registers no `attnd://`), `app.join.qr` (the QR's payload in the code field), `app.join.preview` ("Instant updates on"); each from a first launch with device id `<device_prefix>android-<way>` |
| app | `app.join` (`<device_prefix>android`), `app.ready`; then, between the console checks (when the web has no edit for this phone), `app.home`, `app.map`, `app.places` + `app.place_detail`, `app.schedule` + `app.heart` + `app.my_schedule`, `app.updates`, `app.push` (dev has an FCM token for the device; skipped without the Firebase config) |
| console | the 14 `console.*` steps of `lib.APP_CHECKED`, each look after a pull to refresh (every 2 s within 120 s; lists without search swiped until they end); the theme is read from the screenshot's pixels and only ever skipped when not seen |
| live | `live.setup`, `live.item_move`, `live.item_cancel`, `live.urgent` (with FCM: the notification in the shade within 60 s, then the banner on Home and the Live Update's urgent block), `app.offline` (when the web reaches `live.offline`), `live.offline` (back online: the update sent meanwhile within 60 s by its retry poll, `via: poll`, else after a pull), `app.push.content_updated` (FCM only: at least one live change reached the Live Update without a touch, `via: push`) |
| end | `participant.done` |

Without an emulator (a cloud sandbox has no KVM) `JOURNEY_DRY=1` runs the same flow against a real run with a
stand-in phone that joins through the attendees' API and shows the bundle's texts: it checks the protocol and the
checks' logic, not the app's screens.

## The iOS participant (phase 3)

`journey.yml`'s **iOS (simulator)** job (when `ios_ref` isn't empty; 100 min) runs on attnd-ios's Mac runner
(`vars.MACOS_RUNNER` or `xcode-27`, Xcode `vars.XCODE_VERSION` or 27.2; the repos are public, so no Mac minutes are
billed), checks out attnd-ios at `ios_ref` next to this repo, takes the keys from the dev environment
(`journey_env.sh`: dev's `API_KEY` becomes the simulator build's static key; the build never leaves the runner) and
runs attnd-ios `scripts/ci/journey.sh`: a Debug simulator build (unsigned, `ATTND_SERVER` = dev, the App Clip
embedded) on the newest `iPhone NN Pro` simulator, then `scripts/ci/journey.py` drives it with simctl. No UI test
target: the app is steered by launch arguments (and, while it runs, screen commands in a file in its data container:
`simctl openurl` doesn't deliver the app's own URLs on a simulator) and reports what it shows itself (`JourneyProbe`, Debug / Dev only,
active only with the run's device prefix: device ids `<device_prefix>ios-…`, `…ios-clip-…` from the App Clip,
`…ios-check` for the runner's own bundle reads). Artifacts `journey-ios-<run>` (14 days): screenshots per step,
results.json, summary.md. The build waits for the simulator's boot (~5 min on a fresh runner); building for the
generic destination during the boot was slower (Dec 9: 8:00 vs ~6:20), the warm build needs the CPU the boot takes. Xcode's compilation cache is kept between runs (`actions/cache`, key
`journey-ios-cas-v1-<Xcode build>-<iOS commit>`, saved whenever the app was built): the cold build takes ~10 min, and
the web participant waits for this phone's `app.ready` before the console edits, so the iOS build and joins are the
run's critical path.

| Group | Steps (participant `ios`) |
|---|---|
| join | `app.wait_event`, `app.qr_payload` (the run's QR decoded with Core Image = `links.qr`), `app.clip.invocation` and `app.join.universal` (skipped at once: a simulator never hands the App Clip its invocation URL, and an unsigned build has no associated domains; `JOURNEY_TRY_SIMULATOR_LINKS=1` tries them), `app.clip.join` (the App Clip joins from the QR payload), `app.join.qr`, `app.join.scheme` (`attnd://join/<CODE>`, must pass: `simctl openurl`, or when iOS doesn't hand it over within 10 s, the simulator's "Open in Attnd?" confirmation, the same link through the app's own URL handler as a launch argument; fact `route`); each from a fresh install; the simulator's location is set once, `app.ready` right after |
| app | between the console checks, while the web has nothing for this phone: `app.home`, `app.map`, `app.places`, `app.schedule`, `app.updates`, `app.details.place`, `app.details.item`, `app.heart` and `app.my_schedule` back to back (still there after a relaunch), `app.assistant` (skipped without the on-device model), `app.push.content_updated` (`simctl push`, must reach the app; skipped when simctl refuses it, then the console checks refresh by relaunch), `app.push.notification` (skipped at once: simctl can't grant notification permission; `JOURNEY_TRY_SIMULATOR_LINKS=1` tries it); every screen must show what the attendees' bundle says |
| console | the `console.*` steps of `lib.APP_CHECKED`: a `content_updated` push with the bundle's version (the relaunch's foreground refresh when it doesn't land), the step's screen, then the app equal to the bundle plus the step's own check from the web mark's detail |
| push (phase 4) | `app.push.token`: `journey.sh` first tries an ad-hoc signed simulator build (`CODE_SIGN_IDENTITY=-`, no team or profile, so the `aps-environment` entitlement is embedded; falls back to the unsigned build, `JOURNEY_SIGNED`); the probe's `push_registration` says whether APNs gave the simulator a token (`token`) or refused (`failed: …`); with a token dev must have it for the device (inspect → devices), and the console and live checks first wait 30 s for dev's own push (`refreshed_by: apns`) before sending `simctl push`; skipped without a token |
| live (phase 4) | the `live.*` steps: a refresh as above, then `live.setup` both items hearted (`heart:<id>` screen command) and in My schedule, `live.item_move` / `live.item_cancel` My schedule's organizer change ("moved" at the event-local time, "cancelled"), `live.urgent` the urgent announcement in the app; each reports the Live Activity's state (`now · next · urgent`, from the app's live-follow controller) and the cancelled item must not be its Now; `app.offline` when the web reaches `live.offline`: a relaunch with `-AttndJourneyOffline 1` (Debug, the run's device prefix only: `APIClient` answers every request with "not connected", as with no network; a simulator can't drop its Mac's network) must open the event from storage with every item; `live.offline` done: a normal launch catches up (the update sent meanwhile, the renamed item) |
| end | `participant.done` |

Without a Mac `JOURNEY_DRY_RUN=1 python3 scripts/ci/journey.py` (in attnd-ios) runs the same flow against a real run
with a stand-in app made from the attendees' API: it checks the protocol and the checks' logic, not the app. An alert
push shown to the user, Universal Links, the App Clip card and the Live Activity on the Lock Screen need a signed build
on a device: an attended run (above) covers them by hand.

## The release gate

web.yml's **Release gate (customer journey)** job runs on pushes to main only when the repository variable
`JOURNEY_GATE` is `true` (**off by default**). It looks for the commit status `journey` = success on the commit
being deployed or its parents (a develop → main merge commit's second parent is the develop head;
`scripts/ci/journey_gate.sh`), and the production deploy waits for it. The journey's teardown sets that status on the
commit its jobs checked out when the run passed (no failed step) and ran the commit dev was running (no `web_ref`):
dev's own commit, or the dispatched develop commit when dev runs a deploy-only commit GitHub doesn't have
(`heroku_deploy.sh`; a status on that one was refused with a 422). To turn
it on: Settings → Secrets and variables → Actions → Variables → `JOURNEY_GATE` = `true`; delete it to turn it off.

## Cost per run

Recorded in each run's `results.json` → `cost` and the step summary: seconds per step and per group
(`seconds_by_group`), minutes (about 15–25 with AI imports; the
Android job about 30–45 more runner minutes: Gradle, the emulator's boot, the joins), the AI
credit the run's accounts and events spent (`health.ai`, read before cleanup) and Places searches used (dev's counter,
before and after). With `skip_ai` there is no AI and no Places search.
