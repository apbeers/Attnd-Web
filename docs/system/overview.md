---
kind: reference
summary: How attnd-web, attnd-ios and attnd-android work together: who does what, the bundle, pushes, offline, the shared specs.
read-when: starting work in any of the three repos, or on anything that crosses them
owns:
  - "events/apis*.py"
  - "events/content.py"
  - "events/display.py"
  - "events/layout.py"
  - "events/push.py"
---

# How the platform fits together

Attnd lets attendees follow a live event (festival, market, conference) on their phone, and lets organizers run it.
Three repositories:

| Repo | What it is | Who uses it |
|---|---|---|
| **attnd-web** (this one, the coordinating repo) | Django backend: the REST API v2, push sending, the organizer console with Ask Attnd, Attnd Studio websites, the public site, diagnostics, the MCP server | organizers, staff, both apps |
| **attnd-ios** | SwiftUI app and an identical App Clip (iPhone, incl. iPhone Duo), Live Activity widgets | attendees |
| **attnd-android** | Kotlin / Jetpack Compose app (phones and foldables) | attendees |

Attendees have no account. A phone joins an event by code, QR, App Link / Universal Link, nearby search or (Android)
the Play install referrer, with a random device id (never a system identifier).

## Data flow

1. **Content in** (attnd-web): an organizer imports an event with AI from a website, PDF or text, edits it in the
   console or through Ask Attnd, and the website watcher proposes changes for review
   ([content-pipeline](../web/content-pipeline.md)). Rows are the **draft**. **Publish** makes the attendees' copy
   ([console](../web/console.md) → Draft and Publish).
2. **One bundle**: `GET /api/v2/events/<id>/bundle/` returns everything an app shows: event, locations, schedule,
   notifications, the resolved `display` config, `layout` (server-driven screens), `theme`, `context` (what the
   on-device assistants answer from), `live_activity`, plan suggestions. ETag + `If-None-Match` → `304`. The contract
   is [`API_V2.md`](../../API_V2.md); changes go through [`API_CHANGES.md`](../../API_CHANGES.md).
3. **Pushes** (APNs, FCM): a silent `content_updated` tells every joined device to refetch (an AI import sends one
   for all its rows, `events.content.deferred_bumps`); organizer notifications
   (`type=notification`, `priority=urgent` reaches everyone, plus the iOS Live Activity); the apps also poll slowly.
4. **Offline first**: both apps save the raw bundle and its images on the device and open from it with no network;
   search, My schedule, the planner, the assistant (rule-based router plus the on-device model: Apple Intelligence
   on iOS, Gemini Nano on Android) and the Lock Screen follow all run locally. Nothing typed is sent to the server.
5. **Back out**: anonymous usage counts (`usage/`), device registration (`devices/`), diagnostics (debug sessions,
   production errors, crash reports); never an identifier of a person.

## Rules both apps implement

The apps are separate code bases that follow the same rules and the same unit-test cases. Those rules live only here,
in [`docs/shared/`](../shared/):

- [search](../shared/search.md): local search, matching, time words, ranking
- [glance](../shared/glance.md): relative times, distances, compass, walking, glanceables, updates badge, hearts
- [planner](../shared/planner.md): preferences, plan requests, similarity, scheduling rules 1–20, onboarding
- [live-follow](../shared/live-follow.md): Follow on Lock Screen (Live Activity / Live Update), reminders, urgent
- [my-schedule](../shared/my-schedule.md): My schedule is the only stored list; the planner proposes edits to it
- [assistant](../shared/assistant.md): actions, blocks, router, model path, plan editing, sharing
- [logging](../shared/logging.md): one log contract for all three (`diagnostics/log_catalogue.json` generates each
  app's event list)
- the assistant eval ([`docs/assistant_eval/`](../assistant_eval/README.md)): 247 questions over a frozen DEMO
  bundle that both apps run

Each app's own `docs/` says how it implements these and where it differs (iOS leads; Android follows by a phase or
two, see `../Attnd-Android/docs/ios-parity-plan.md`).

## Where else to look

- [coordination](coordination.md): branches, environments, the API change process, never breaking installed apps
- [auth-and-links](auth-and-links.md): API keys, attestation, join and shared-plan links
- [ci-pipelines](ci-pipelines.md) and [release-and-ci](release-and-ci.md): CI and deployment for all three
- [legal-entity](legal-entity.md): Attnd is a service of Attnd, LLC
- [`architecture.toml`](architecture.toml): the machine-readable map (apps, services, hosts, env vars, flows), drawn
  on Platform → Architecture and checked by the `architecture-toml-drift` rule;
  [architecture-checks](architecture-checks.md): the structural rules of all three repos (`scripts/arch/check.py`)
