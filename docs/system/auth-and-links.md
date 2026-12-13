---
kind: reference
summary: API keys, attestation JWTs, CI keys, the retired v1 API, join and shared-plan links, well-known files.
read-when: changing API authentication, attestation, join links or app links
owns:
  - "attestation/**"
  - "join/**"
  - "attnd/links.py"
---
# API auth, attestation and links

## API Authentication

All API views mix in `ApiKeyRequired` (`events/apis.py`). Three accepted token forms:

1. **Static API key** — `Authorization: Bearer <API_KEY>` env var. For dev/CI builds only. Keys listed (by SHA-256) in `REVOKED_API_KEY_SHA256` in `events/apis.py` are always rejected.
2. **Attestation JWT** — short-lived JWT issued by `/api/v1/attest/ios/` or `/api/v1/attest/android/` after verifying Apple App Attest or Google Play Integrity. Used by production mobile builds. The secret must be ≥ 32 bytes (system check `attnd.W001`, an error with `check --deploy`).
3. **CI key** (API-008) — `CI_API_KEYS`, for the live integration tests. Works with the static key off, but only for the DEMO event: views opt in with `ci_scope` (`event` → other ids 404, `lookup`/`nearby` → results limited to DEMO, `device`); `ci-` device ids only; usage is answered normally and discarded; anything else 401. Devices with a `ci-` id are excluded everywhere counts are shown (`Device.objects.real()`) and from pushes.

On 401 the mobile clients invalidate their stored JWT and re-attest before retrying once.

## API v1 (retired)

The v1 events API (`/api/v1/events/…`) was retired on Nov 19, 2026 (API-020): `SUPPORTED_API_VERSIONS` defaults to
`2`, so every `/api/v1/events/…` path answers `410` `update_required` (`events.app_status.retired_api_view`). Only
`/api/v1/attest/` (nonce, iOS, Android) stays, because both current apps attest there. `Device.api_version = 1` rows
remain from older builds.

## Attestation (`attestation/`)

- `ios_attest.py` — validates Apple App Attest CBOR attestation objects
- `android_attest.py` — calls Google Play Integrity API via service account
- `tokens.py` — issues/verifies short-lived JWTs signed with `ATTESTATION_JWT_SECRET`
- `views.py` — `/api/v1/attest/ios/` and `/api/v1/attest/android/` endpoints

Set `APPLE_ATTEST_ENVIRONMENT=development` locally to accept sandbox attestations from Xcode/TestFlight.

## Deep Linking (`join/`)

`/join/<event_code>/` detects OS via User-Agent and redirects:
- Android → Play Store with `referrer=event_code%3D<code>`
- iOS → App Store
- Desktop → landing page with both store links (its copy mentions the map only when the event has one,
  `events.display.has_map`, API-034)

`/p/<event_code>/<payload>` (API-015, trailing `/` optional) is a **shared plan link** from the apps: `payload` =
base64url (no padding) of `{"v":1,"ids":[…],"d":"YYYY-MM-DD"?}`, ≤ 1,500 chars (`join.views.encode_share_payload` /
`decode_share_payload`). Same routing as `/join/` (`SharedPlanRedirect`); the landing page (`join/landing.html` with
`shared_plan`) lists the items in the event's time zone with a QR of the link (`/p/<code>/<payload>/qr.svg`). Invalid
payload → the plain join page; unknown event → the join 404; opens count as `link_open`. An open of a prospect's
testing-only event (and a new app join of one) also counts on the prospect ("the organizer looked",
`prospects/looked.py`; not bots, `attnd-ci`, signed-in staff or CI devices).

Link origin (`attnd/links.py`, Nov 20, 2026): join and shared-plan links (QR codes, posters, `join_url` in the API, share pages) are `https://attnd.app/...`, except on the dev server (`SITE_URL` https://dev.attnd.app), which makes `https://dev.attnd.app/...` links so a dev event opened in a browser reaches the dev server instead of production's 404. iOS lists both domains as associated domains; Android's release build takes attnd.app links only, and its debug and dev builds (which talk to dev) also take dev.attnd.app's (attnd-android `docs/api-and-push.md` → Dev links).

**Join links in the apps** (both apps, same unit-test cases: attnd-android `JoinLinksTest`, attnd-ios
`testDeepLink_LinksInAnyCase`): a scanned QR code or a link typed / pasted into the launch screen's field joins by the
code after `/join/`, reading the scheme, the host and the `join` segment in any case (an all-caps QR code; Android's
code field capitalises what is typed); the code is sent as written and the lookup matches it in any case
(`lookup_event`, `event_code__iexact`). Anything else typed is looked up as a code or an exact event name.

**Open in Attnd**: on phones the console's QR card (`live_on_phone`, page and chat) shows an **Open in
Attnd** button (people can't scan their own screen); the code and QR stay as they are. `attnd.links.open_in_app_links`:
iPhone → `https://www.attnd.app/join/<code>/` (`ios_open_url`; Nov 26, 2026: iOS doesn't open a Universal Link to
the domain Safari is showing, and the old `attnd://` scheme made Safari say "the address is invalid" without the app;
www is another host the app claims (`applinks:www.attnd.app`), so the app opens, and without it www redirects to the
join page with the App Clip card; the dev server has no sibling host, so dev links are the join page); Android → Chrome's `intent://<host>/join/<code>/#Intent;scheme=https;package=<ANDROID_PACKAGE_NAME>;S.browser_fallback_url=<join link>;end`.
`console.js` picks the platform from the User-Agent (`data-open-app`, `window.attndOpenApp` for chat cards); desktop
shows no button.

Well-known files served from `join/views.py`:
- `/.well-known/apple-app-site-association` — iOS Universal Links + App Clips (`/join/*` and `/p/*`, QR images excluded)
- `/.well-known/assetlinks.json` — Android App Links (domain-wide; the app's intent filter picks `/join/` and `/p/`)
