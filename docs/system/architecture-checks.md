---
kind: reference
summary: The architecture check of all three repos: one engine (scripts/arch/check.py), rules as data (docs/arch.toml), severities, output, the web, iOS, Android and cross-repo rules, the layering graph, adding a rule, flipping warn to error, how agents use it.
read-when: adding or changing an architecture rule, reading the arch report, or before committing (run it with --changed)
owns:
  - "scripts/arch/**"
  - "docs/arch.toml"
  - "attnd/arch_rules.py"
  - "attnd/tests_arch.py"
---
# Architecture checks

The platform's structural rules (which app may import which, where outside services are called, permissions on
every view, components instead of bespoke markup, logging conventions…) are **data**, checked by **one engine**:

- `scripts/arch/check.py`: standard library only, **the same file in attnd-web, attnd-ios and attnd-android** (like
  `scripts/docs/check.py`). attnd-web's `attnd/tests_arch.py` fails when a copy next to this repo differs: change it
  here, then copy it to `../Attnd-iOS/scripts/arch/check.py` and `../Attnd-Android/scripts/arch/check.py`.
- `docs/arch.toml` in each repo: that repo's rules (web below; [App rules](#app-rules) for iOS and Android, and the
  cross-repo rules web runs when the app repos sit next to it).

## Running it

```bash
uv run python scripts/arch/check.py --changed origin/develop  # before committing: findings in the files you touched
uv run python scripts/arch/check.py                           # every rule over the whole repo (≈ 40 s: parity needs a DB)
uv run python scripts/arch/check.py --rule layering --all --graph
uv run python scripts/arch/check.py --json arch-report.json   # the full report
uv run python scripts/arch/check.py --strict                  # warnings fail too (local use)
uv run python scripts/arch/check.py --list                    # the rules
```

In attnd-web run it with `uv run` (the Django rules need the project's packages; with plain `python3` they are
listed as skipped). `--changed <rev>` looks at the files changed since the merge base with `<rev>` (committed or not,
plus untracked files), runs only the rules whose `paths` / `trigger` globs match one of them, and keeps only findings
in those files (and findings with no file). `--rule` (repeatable, or `a,b`) and `--area` pick rules.

**Agents**: run `--changed origin/develop` before each commit and fix the warnings in the files you touched (or, when
the finding is a deliberate exception, add it to the rule's allow-list with the reason). The JSON (`--json`) has every
finding with its `rule`, `severity`, `area`, `file`, `line`, `message`, `hint` and `doc`, plus `rules` (counts),
`skipped`, `graphs` (the layering graph) and `totals`.

## Severities

Every rule has a `severity`: **`warn`** findings are reported and never fail the run; **`error`** findings make it
exit 1 (CI fails). Every rule starts at `warn`; there is no baseline, just plain counts per rule. **To flip a rule**:
get its count to zero (`--rule <id>`), change its `severity` to `"error"` in `docs/arch.toml`, add a dated line to
`docs/decisions.md`. Exit codes: 0 = no error findings, 1 = error findings (or any finding with `--strict`), 2 = a
bad config (unknown matcher, area or severity, duplicate id, a plugin function that doesn't exist). A rule that
crashes reports one finding saying so, at its own severity.

## Output

- Console: per rule with findings, `[severity] id (area): count · description`, up to 10 findings (`--all` for every
  one), the fix hint and doc.
- In GitHub Actions (or with `--github`): annotations `::warning file=…,line=…,title=arch/<rule>::message — hint`
  (`::error` for error rules), at most `[report] annotations_per_rule` (10) per rule plus a notice with how many more;
  and a table in `$GITHUB_STEP_SUMMARY`: per rule its area, severity, count and top files, then the layering graph.
- CI: web.yml's **Checks & tests** job runs it as the step **Architecture check** after the tests, always (even when
  an earlier step failed), with `--json arch-report.json`, and uploads the **`arch-report`** artifact (14 days).

## Rules as data

A rule is a `[[rule]]` table: `id`, `area` (`layering`, `permissions`, `data`, `calls`, `packages`, `components`,
`api`, `conventions`), `severity`, `description`, `doc` (where the rule is explained), `hint` (how to fix a finding),
`matcher`, the matcher's options, and optionally `paths` / `exclude` (globs: `**`, `*`, `{a,b}`), `trigger` (globs
that make it run under `--changed`; default `paths`), `annotations` (its own cap), `requires` (paths that must exist,
e.g. `../Attnd-iOS`: otherwise the rule is skipped and the console says `[skipped] <id>: needs …`). Allow-lists are tables of
`"path" = "why"` so every exception carries its reason.

| Matcher | What it reports | Options |
|---|---|---|
| `pattern` | regex matches in files | `pattern`, `allow`, `allow_values` (allowed values of group 1), `unless` (a match that also matches this is fine), `file_unless` (skip files matching it), `ignore_after` (comment marker), `code_only` (Swift / Kotlin: comments and string literals blanked first), `once_per_file`, `message` |
| `file_paths` | files whose path matches a regex (Android resource qualifiers, package manager manifests) | `pattern`, `once_per_dir`, `allow`, `message` |
| `silent_catch` | Swift / Kotlin `catch { … }` blocks that log nothing (comments and strings are skipped when reading the code) | `ok` (regexes on the block's code; default `AppLog.`, `throw`), `markers` (regexes on its text, comments included; default `Not logged:`), `clause_ok` (regex on the catch clause, e.g. a named outcome), `allow` (`"file"` or `"file::text in the block"`) |
| `xcode_membership` | files not listed in an Xcode JSON project (`.xcproj`, trailing commas allowed) under each membership | `project`, `memberships` (e.g. both targets' `compile-sources`), `allow` |
| `same_set` | names that differ between sources (a doc table, a Swift switch, a Kotlin `when`) | `sources`: `[[rule.sources]]` with `file`, `pattern` (group 1 = a name), `start` / `end` (regexes bounding the part to read), `label`, `allow` |
| `command` | the lines of a command's output when it exits non-zero | `args` (`{python}` = this interpreter), `finding` (regex; named groups `file`, `line`), `message`, `ok_codes` |
| `required` | files in `paths` missing a pattern | `patterns` |
| `python` | forbidden imports / calls (Python `ast`) | `imports` (module or module.name prefixes), `calls` (dotted call names), `allow` |
| `layering` | imports between top-level packages that aren't allowed | `packages`, `allow`, `shared`, `deny` (globs, win over allow), `exempt` |
| `queries` | `Model.objects.<method>(…)` / `get_object_or_404` of listed models without a scoping keyword | `models`, `methods`, `scoped_by`, `scoping_decorators`, `allow` (`"file::function"`) |
| `silent_except` | `except` that neither logs, re-raises nor says `# Not logged: <why>`; bare `except:` | `marker`, `log_calls` |
| `log_catalogue` | literal log events not in the catalogue JSON | `catalogue`, `module`, `logger` |
| `dependencies` | manifest dependencies not on the approved list | `manifest`, `format` (`pyproject`, `gradle-catalog`), `approved` |
| `docs_check` | the errors of `scripts/docs/check.py` | `script` |
| `<plugin>:<function>` | a repo's own rule code | `[plugins.<plugin>]`: `module`, `path`; `django` also `settings`; `needs_db = true` gets a throwaway test database |

**Adding a rule**: prefer a generic matcher with options in `docs/arch.toml`; write plugin code only when the rule
needs the running app (attnd-web: a function in `attnd/arch_rules.py` taking `(rule, ctx)` and yielding
`(file, line, message)`). New rules start at `warn`. A new generic matcher goes into the engine here, with a test in
`attnd/tests_arch.py`, and is copied to the app repos.

## Web rules

`uv run python scripts/arch/check.py --list` lists them. By area:

- **layering**: `layering` (the graph below).
- **permissions**: `views-declare-permission` (every view declares its permission; `DeclaredPermissionMiddleware`
  still refuses undeclared views at runtime), `event-routes-per-event-permission`, `components-declare-permission`,
  `agent-actions-declare-permission` ([`web/security.md`](../web/security.md)).
- **data**: `scoped-lookups`: in views and components, `Model.objects.get|filter|exclude|get_or_create|update_or_create`
  / `get_object_or_404` of event-owned models (and prospects) without an event / owner keyword, outside
  `for_user`, outside a `@requires(...)` (platform-wide) function and outside the allow-list with reasons.
- **calls**: `google-calls-in-helper` (Maps Platform hosts only in `attnd/google.py`), `ai-clients-in-helpers`
  (`anthropic` / `openai` only in `attnd/claude.py`, `agent/providers.py`, `studio/ai.py`, `attnd/ai.py`, which charge the
  ledger;
  that each call runs inside a `spend_context` is not checked statically), `email-through-console-mail`,
  `raw-http-in-fetchers` (httpx / urllib.request / http.client / requests only in the modules that own an outside
  service), `architecture-toml-drift` (`docs/system/architecture.toml` names every app, host, env var, push type).
- **packages**: `approved-dependencies` (`pyproject.toml` ⊆ the list of [`web/stack.md`](../web/stack.md)).
- **components**: `console-urls-ask-attnd`, `always-ask-pin` (the always-ask set is pinned in `docs/arch.toml` with a
  reason per action; the rule reports any difference), `data-confirm-declared`, `components-drawn-by-page`,
  `console-parity` (page ↔ chat parity on the DEMO event in a throwaway database; `UPDATE_PARITY=1 uv run python
  scripts/arch/check.py --rule console-parity` rewrites [`web/parity.md`](../web/parity.md)), `console-raw-markup`
  (raw `<table>` / `<form>` / `style=` in console page templates: tables are `{% data_table %}`, forms are
  `{% action_button %}` / `{% action_form %}` or the form component; the allow-list names the Ask Attnd composer and
  a hosted Studio site's report page), `console-lists-without-components` (a page that loops out its own `<tr>` /
  `<li>` with no component: rows are `{% row %}` / `{% item %}` in `{% data_table %}` / `{% item_list %}`, or a
  `{% text_list %}`); both are `error`.
- **conventions**: the design system (`css-breakpoints`, `breakpoints-documented`, `js-width-checks`,
  `user-agent-checks`, `css-root-tokens-only`, `css-literal-colours`, `css-vars-defined`,
  `css-shared-components-once`, `css-no-fixed-width`, `css-fixed-width-classes`, `css-bundle-layers`,
  `style-attributes`, `stylesheets-through-tag`), `img-dimensions`, `no-system-dialogs`, logging (`no-silent-except`,
  `log-events-in-catalogue`, `no-print`), docs (`docs-check`, `docs-data-model-current`,
  `docs-capabilities-current`).

## App rules

The app repos run the same engine with plain `python3 scripts/arch/check.py` (no Django): every rule is a generic
matcher. Since 2026-12-02 every app rule is `error` (each started at `warn` and was flipped at zero; the exceptions
are allow-list entries with their reasons); `--list` in each repo lists them.

**attnd-ios** (`Attnd/`, `AttndWidgets/`, `AttndAppClip/`):

| id | area | what |
|---|---|---|
| `no-package-managers` | packages | no Podfile, Cartfile, Package.swift / .resolved or `swiftpm/` folder |
| `no-project-packages` | packages | no package reference keys in `Attnd.xcodeproj/project.xcproj` |
| `system-frameworks` | packages | `import` only frameworks on the approved list |
| `app-clip-sources` | components | every `Attnd/**/*.swift` is in both `Attnd/compile-sources` and `AttndAppClip/compile-sources` |
| `no-app-clip-conditions` | components | no `APP_CLIP` anywhere (Swift, xcconfig, project) |
| `pure-logic-imports` | layering | the Linux harness's Foundation-only files (listed in the rule) import no SwiftUI, UIKit, ActivityKit… |
| `network-in-api-client` | layering | `URLSession(` / `URLSession.shared` only in `APIClient.swift` (allow-listed: `ImageStore.swift`, public images; `AttestationManager.swift`, App Attest's own calls) |
| `storage-through-stores` | layering | `UserDefaults` / Keychain (`SecItem…`, `kSec…`) only in `AppState`, `PlanStore`, `Preferences`, `KeychainHelper` (and `AppHandover`'s clip → app copy); reading launch arguments isn't storage |
| `no-print` | conventions | no `print` / `debugPrint` / `NSLog` |
| `no-silent-catch` | conventions | every `catch` logs, throws, is a named outcome or says `// Not logged: <why>` (was `LogCatalogueTests.testNoSilentCatches`) |
| `event-time-zone` | conventions | no `TimeZone.current` / `Calendar.current` (allow-listed: an old saved Live Activity's fallback) |
| `lenient-decoding` | api | no `try c.decode(T.self, forKey:)` in the API model files, except `id` and `event` (required on purpose) |
| `one-renderer` | components | no view other than `ScreenComponentView` / `AssistantBlockView` switches over section or block types (the detail screens, the event's info page and Options' rows hand their sections to `ScreenComponentView` with `Component.screen`) |
| `docs-check` | conventions | `scripts/docs/check.py` (was a hard step in ios.yml) |

**attnd-android** (`app/src/main/java/com/arcu/attnd/`):

| id | area | what |
|---|---|---|
| `approved-dependencies` | packages | `gradle/libs.versions.toml` only AndroidX, kotlinx, Google first-party SDKs (docs/stack.md) |
| `no-inline-dependencies` | packages | no `"group:name:version"` dependency strings in build scripts |
| `domain-is-pure-kotlin` | layering | `domain/` imports no `android.*` / `androidx.*` |
| `ui-not-api` | layering | `ui/` doesn't import `data.api` |
| `http-in-api-layer` | layering | `HttpURLConnection` / `openConnection` only in `data/api` and `data/net` (allow-listed: `ImageDiskCache`, `PhotoAttributionLoader`; never in `ui/`) |
| `no-silent-catch` | conventions | every `catch` logs, rethrows, catches `CancellationException`, says `Logged by / below / in …` or `// Not logged: <why>` (was `LogLintTest.noSilentCatchBlocks`) |
| `log-through-applog` | conventions | no `Log.d` & co, `println`, `printStackTrace()` outside `AndroidLogSink` |
| `event-time-zone` | conventions | no `ZoneId.systemDefault()` / `TimeZone.getDefault()` (allow-listed with reasons: device-side times such as the last refresh and the log viewer, the zone fallback, the "Times shown in" comparison) |
| `no-size-qualifiers` | conventions | no `-sw600dp`, `-w…dp`, `-land`, `-large`… resource folders |
| `dto-fields-defaulted` | api | every `val` in a `@Serializable` response file of `data/api` is nullable or defaulted (request bodies, `ApiRequests.kt`, are written, never decoded) |
| `json-ignores-unknown-keys` | api | every `Json { }` sets `ignoreUnknownKeys = true` |
| `one-renderer` | components | no composable other than `ComponentView` / `AssistantBlockView` dispatches on section or block types (detail screens pass `Component.screen` + `DetailHost`) |
| `docs-check` | conventions | `scripts/docs/check.py` (was a hard step in android.yml) |

What stays a hard failure in the apps: every unit / behaviour test (including the log catalogue tests that need the
compiled catalogue: iOS `testGeneratedCatalogueMatchesJSON` / `testCallSitesGiveRequiredFields`, Android
`LogCatalogueTest` / `LogLintTest.callSitesPassTheRequiredFields`) and Android lint's `NewApi` / `InlinedApi`.

**Cross-repo rules** (in attnd-web's `docs/arch.toml`, `requires = ["../Attnd-iOS", "../Attnd-Android"]`; web.yml
clones both apps' `develop` before the check, and skips them with a notice when it can't):
`shared-block-types` (docs/shared/assistant.md §3 = iOS `BlockJSON.decode` = Android `BlockJSON.decode`),
`shared-section-types` (docs/shared/screens.md's catalogue table = iOS `ComponentCatalogue.specs` types with screens
= Android `ComponentCatalogue.SPECS`), both `error`; `app-log-catalogues-current` (`scripts/logging/gen.py --check`
for both apps) stays `warn`; `graph-annotations` (warn): the apps' `// graph: reads <key path>` comments point at a
contract key path, a column or a node of the shipped graph ([platform-graph](platform-graph.md)).

**CI**: iOS has its own Linux workflow **`arch.yml`** (every push to develop / main, pull requests, by hand), so a
change to `docs/arch.toml` runs the check without starting a Mac archive (ios.yml ignores `docs/**` and archives every
develop push it runs). Android's `android.yml` has an **Architecture check** job (Linux, no Gradle) that runs with every
manual run of the workflow, in line with lean mode's "nothing automatic". Both upload `arch-report` (14 days) and
write the step summary; only `error` rules fail them.

### The layering graph

Apps import downwards: the kit (`attnd`, `diagnostics`, `background`, `design`, `credit`, `attestation`) → `events`
(the core) → `scrape` (the content pipeline) → the features (`studio`, `prospects`, `home`, `join`) → the console UIs
(`console`, `agent`, `platform_admin`) → `mcp_server`. An app may import its own layer (sideways: `home` → `prospects`,
`console` ↔ `agent` ↔ `platform_admin`, the kit's `diagnostics` ↔ `credit`, `background` → `diagnostics`) and any layer
below; **no allowed edge points up**. Anyone may import the `shared` modules: `attnd`, `diagnostics.log`,
`background`, `credit.ledger` / `credit.decorators`, `console.mail` / `console.organizer_mail` (the one mail sender),
`console.paging`, `agent.registry` / `agent.summaries` (`@agent_action` and confirm texts). `mcp_server` reaches
writes only through Ask Attnd's dispatch, never `*.views*` modules (`deny`), and reads only the modules its allow-list
names. Composition roots and test code are `exempt`: `attnd/urls.py`, `attnd/asgi.py`, `attnd/longpoll_asgi.py`,
settings, `attnd/arch_rules.py`, management commands (the scheduler runs every app's jobs), `tests*.py` and `tests/`
packages, migrations. The test helpers `attnd/testing.py` and `console/testing.py` import nothing outside their own
app and need no exemption; `prospects/testing.py` is the prospect test-event workflow, checked like any module. The
allowed edges per app are `[rule.allow]` in `docs/arch.toml`; the report shows the current edges with ✗ on the ones
that aren't allowed. The rule is `error`: a new upward import fails CI.

When a lower app needs something from above, it doesn't import it:
- **Move the piece to the layer that owns it.** Shared helpers are in the kit (`attnd/fetch.py` the SSRF-guarded
  fetcher, `attnd/ai.py` the image model and token prices (`token_cost`), `attnd/claude.py` the schema clean-up for
  Anthropic (`claude_schema`), `attnd/api_keys.py` the static and CI key checks, `attnd/db.py` the JSON CHECK
  (`json_is`), `attnd/user_agents.py`, `attnd/images.py`, `attnd/zones.py`, `attnd/csv_export.py`,
  `attnd/agent_context.py`, `design/brand.py`); rules about the core's data are in `events` (`Event.indexable`,
  `Event.index_changed`, `events/usage_summary.py`, `events.usage.perf_table`, `events/self_host.py`, the v2 API's
  diagnostics uploads in `events/apis_v2.py`); Studio owns when a site may go live (`studio.access.can_go_live`);
  Prospects owns which test events the home page shows, how far, and drops its cache (`prospects/gallery.py`).
- **A hook the higher app registers** (`attnd/hooks.py`): the lower app declares a `Provider` (one function it asks
  for; `ImproperlyConfigured` when nothing provides it) or a Django `Signal`, and the higher app plugs in from its
  `AppConfig.ready`. The kit's: `attnd.permissions.event_of` and `diagnostics/hooks.py` (the staff diagnostics pages'
  event names, codes, edit check, performance and Apple Music counters), provided by `events/apps.py`. The core's are
  in `events/hooks.py` (Studio's website URL and published files, the Platform admin's overrides, the console's
  History (`record_history`) and email-confirmed gate (`email_confirmed`), `event_opened` for Prospects,
  `wholesale_change` for the console's Undo, [`event-content.md`](../web/event-content.md)); the AI import's in
  `scrape/hooks.py` (Prospects' test imports, Studio's site import,
  [`content-pipeline.md`](../web/content-pipeline.md)); the Platform admin's in `platform_admin/hooks.py` (the MCP
  grants of the Connected apps page, provided by `mcp_server`).
- **A service module instead of a view**: what two apps show the same way is a function outside `views*`
  (`scrape/tasks.py`, `studio/tasks.py`: the task cards the console and the MCP `task_status` tool share;
  `scrape.diff.pending_reviews`: the event page header's count for the console and Studio).
- **An allowed edge with its reason** only where the import is by design and points down or sideways (`docs/arch.toml`
  comments: the MCP server's reads).

## What stays a hard failure

Correctness and installed apps are not architecture rules; these still fail CI: the API contract snapshot
(`events/tests_contract.py`), `makemigrations --check`, `manage.py check` (also with deprecation warnings as errors),
and every unit / behaviour test (including the permission matrix and IDOR tests, CSP / inline-handler checks, the
legal-name surfaces, the engine's own tests and the copies-identical tests of both check scripts).
