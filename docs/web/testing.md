---
kind: reference
summary: Local Postgres, the test suite, live integration tests against a server.
read-when: running or adding tests, or setting up locally
owns:
  - "live_tests/**"
  - "scripts/dev_db.sh"
---
# Running and writing tests

## Local Development

PostgreSQL 18 runs in Docker, the same major version as CI (production is on 17.10 until its upgrade):

```bash
uv sync
scripts/dev_db.sh                     # start Postgres 18 (Docker Desktop on Mac; `dockerd &` first in a Claude cloud session)
export DEBUG=1 SECRET_KEY=dev-secret API_KEY=dev-key
uv run python manage.py migrate
uv run python manage.py runserver
```

`scripts/dev_db.sh stop` stops it; `scripts/dev_db.sh reset` deletes it and its data.

## Running Tests

```bash
scripts/dev_db.sh && DEBUG=1 SECRET_KEY=x API_KEY=k uv run python manage.py test
```
Tests always run on PostgreSQL 18 (locally via `scripts/dev_db.sh`, in CI via the `postgres:18` service). Add `--parallel auto` to run them across CPUs (CI does; ~3x faster).

Tests live in `<app>/tests.py` (`diagnostics/tests.py`: uploads, caps, purge, retrace, request log, symbols, symbolication, panel, API-014, `LOG_EVENTS.md`), `events/tests_ci_keys.py` (API-008), `events/tests_hearts_tags_urgent.py` (API-009–011), `events/tests_demo_facts.py` (the DEMO facts the live suites rely on), `events/tests_v2.py` (v2 API, display, push), `console/tests_security.py` (rate limits, 2FA, CSP, admin path), `console/tests_passkeys.py` (WebAuthn with a software authenticator, emailed codes, sign-in policy), `agent/tests.py` (Ask Attnd: schemas, off-limits, audiences, writes through the real views, confirm gates, caps), `prospects/tests.py` (staff-only pages, discovery with OpenAI and HTTP mocked, contact source rule, caps, schedule, test events, CSV), `studio/tests.py` (Studio access, sites-host isolation, pages, previews, data.json, forms, assets, versions, reports) + `studio/tests_ai.py` (agent loop, providers, images, importer) `events/tests_contract.py` (the v2 contract snapshot) and `attnd/tests_arch.py` (the architecture check engine).

**Hard failures vs architecture rules.** The test suite, `manage.py check` (also with deprecation warnings as
errors), `makemigrations --check` and the API contract snapshot (`events/tests_contract.py`) fail CI. Structural
rules (permissions declared on every view, Ask Attnd coverage and the always-ask pin, parity, layering, the design
system's CSS rules, outside calls, logging conventions, the docs check) are the architecture check's rules instead
(`uv run python scripts/arch/check.py --changed origin/develop`; [`docs/system/architecture-checks.md`](../system/architecture-checks.md)):
warnings until a rule is flipped to `error`.

Test settings (`TESTING` in `attnd/settings.py`): WhiteNoise uses the finders (no `staticfiles/` needed), `django.request` logs only errors (tests hit 4xx on purpose), and a 32+ byte test JWT secret. CI also runs `manage.py check` with `-W error::DeprecationWarning`; run the whole suite that way when upgrading Django/Python.

**Customer journey** (`journey/web/`, Playwright, dev only): the workflow **Customer journey** (`journey.yml`, by
hand) walks a customer's path end to end against dev.attnd.app; locally, against `runserver` with
`JOURNEY_CI_KEY=<any>` and `SITE_URL=http://localhost:8000` on the server and
`JOURNEY_SERVER=http://localhost:8000 JOURNEY_CI_KEY=<same> ATTND_API_KEY=<API_KEY> JOURNEY_SKIP_AI=1 JOURNEY_SKIP_PAYMENTS=1 JOURNEY_CLEANUP=1 python journey/web/run.py`
(`pip install playwright` in a venv of its own). Server side: `journey/tests.py`. [`system/journey.md`](../system/journey.md).

**Live integration tests** (`live_tests/`, stdlib only, not collected by `manage.py test`): `ATTND_IT_SERVER=<host> ATTND_IT_KEY=<key> python3 live_tests/run.py` checks a deployed server: the v2 edge cases (status codes per `API_V2.md`), the DEMO facts shared with the iOS/Android suites, `/join/` per user agent, well-known files, `/health/`, security headers, `/admin/` 404. Skipped without both variables. CI: "Integration · dev" after the dev deploy (`ATTND_DEV_API_KEY`), "Integration · prod" alongside the tests (`ATTND_PROD_CI_KEY`, informational). Device ids `ci-web-…`; user agent contains `attnd-ci`.
