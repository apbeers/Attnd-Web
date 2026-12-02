---
kind: reference
summary: Branching, who leads API changes, the contract and tracker, never breaking installed apps, the cloud environment.
read-when: changing anything the apps consume, or working across repos
owns:
  - "contract/**"
  - "API_V2.md"
  - "API_CHANGES.md"
  - "events/tests_contract.py"
---
# Working across the three repos

## Branching (initial development)

- `main` = production (default branch), `develop` = dev/beta. Pushing to `develop` deploys to the dev server / TestFlight / Play internal testing; pushing to `main` deploys to production.
- **Run it yourself**: set keys and run Heroku commands through the Heroku Platform API (`api.heroku.com`, token injected by the proxy) on dev and production instead of asking the owner; never print secret values (check them by name, shape or fingerprint; copying a value between apps is fine). Only a genuinely destructive command (deleting data, apps, add-ons, scaling to zero) still needs the owner's go-ahead. When something needs the owner's own machine or accounts (a file on their Mac, a web console), give a command to paste rather than click-by-click steps. Note: reading config vars right after a `PATCH` can return a stale cached copy (Nov 25, 2026: the change had applied; the release list showed it). Read them back with a cache-busting query (`?t=<now>`) and `Cache-Control: no-cache`, and check the release list, before retrying.
- **docs/ops/llc-migration.md is the running list for moving Attnd to an LLC.** Whenever a feature adds an account, key, certificate, service, domain, store listing or legal text, add it to its inventory in the same commit.
- **ROADMAP.md lists agreed future work** (things needed before release, and later features). Add items there when the user parks an idea; remove them once built.
- **SETUP.md is the living setup checklist.** When the user reports completing a setup step, record it in SETUP.md (progress table and the step itself) instead of repeating instructions in chat. **At the start of each working session, remind the user of the unchecked "Open owner tasks" in SETUP.md.**
- **While there are no real users yet, commit and push straight to `develop`** — no feature branches or PRs needed. Merge `develop` → `main` to release. Revisit this once the apps have users.

## iPhone Duo

iPhone Duo is brand new (released late Oct 2026). For anything Duo-related in any of the three repos, always check online for the latest Apple docs and App Store Connect behaviour instead of relying on model training data (see attnd-ios `CLAUDE.md` → iPhone Duo for the current facts).

## Cross-repo coordination (this repo leads)

attnd-web is the coordinating repo for all three. Any feature that touches the API starts here. Follow `API_CHANGES.md`:
1. Add a tracker row and a log entry: the API change, additive or breaking, and exactly what iOS and Android must do.
2. Server first: implement it, update `API_V2.md`, refresh the snapshot with `UPDATE_CONTRACT=1 uv run python manage.py test events.tests_contract`, and add tests.
3. Then implement the app parts in attnd-ios and attnd-android (in the same session when all three repos are present). Reference the entry ID in commit messages and tick the tracker.

- **Never break installed apps.** Only additive changes go into v2. `events/tests_contract.py` fails CI on a removed or renamed key, endpoint or push type, or a changed type. A breaking change means a new `/api/v3/` alongside v2. Retire an old version only once `manage.py api_usage` (based on `Device.api_version`) shows its devices are gone.
- **Deprecating old app behaviour** (dropping a field, a fallback, an endpoint or a minimum version): first run the
  deprecation check (Platform → App usage, or the MCP tool `deprecation_check`) with the platform, the first version
  that no longer needs it and, for an endpoint, its route, over at least 30 days. Go ahead when no active device is
  below that version (or only a handful, and none in an upcoming event) and no request below it reached the route;
  otherwise wait, or ship the API-003 `min_version` update prompt first and check again. Requests without an app
  version (nearby/, lookup/ and usage/ name no device; Android sends no build) can't be attributed: weigh them
  before removing an endpoint. Details: [`platform-and-billing.md`](../web/platform-and-billing.md) → App usage.
- The mobile repos have no copy of the contract. `API_V2.md` and `API_CHANGES.md` live only here.

## Claude cloud environment ("Attnd Cloud Environment")

- A Heroku API token is stored as a network secret for `api.heroku.com`. Call the Platform API directly (`Accept: application/vnd.heroku+json; version=3`); the proxy injects the token. There is no Heroku CLI login.
- Allowed hosts: `api.heroku.com`, `attnd.app` (production) and `dev.attnd.app` (dev app `attnd-dev`; its Heroku hostname `attnd-dev-7ab893f37020.herokuapp.com` is allowed too).
- Heroku apps: `attnd-web` = production (attnd.app), `attnd-dev` = dev (deployed from `develop`).
- Changing **production** config needs the user's go-ahead. Full key and setup checklist: `SETUP.md`.
