---
kind: reference
summary: The AI spend ledger, monthly limits, overrides, warnings and the staff AI spend page.
read-when: adding an AI call or entry point, or changing AI limits
owns:
  - "credit/**"
  - "attnd/claude.py"
  - "attnd/ai.py"
---
# AI credit

## AI credit (`credit/`)

Every AI call goes into one ledger and counts toward a monthly credit per person.
- **Ledger** (`credit/ledger.py`, `AiSpend`): `ledger.record(cost, model, provider, tokens, request_id)` is called by the
  shared helpers (`attnd/claude.py` `_ledger` for every Claude call, Ask Attnd's loop, Studio's text calls, the image
  model `attnd/ai.py` `generate_image` for Studio's art and the AI covers);
  each row also names the background job it was made in (`AiSpend.job_run`, and the job's own totals, through
  `background.runs.note_ai`; Platform → Jobs); who and what come from `spend_context(user, event, feature, background, visitor, exempt)`, a contextvar set by
  `SpendContextMiddleware` (the signed-in person, else a lazy visitor key; the feature by URL name) and by the
  background entry points (`scrape.jobs.run_job`, `place_images.find_for`, `plan_suggestions.generate`, `about_summary.generate`, `covers.ensure`,
  `prospects.discover.execute`). A new AI entry point outside a request must open a `spend_context` itself.
  An event deleted while its AI work runs (e.g. a customer-journey cleanup) doesn't lose the cost: the row is kept
  without its event, with a warning.
- **Counting rules**: a person's own requests count to them; background work for an event (photos, plan suggestions,
  website watching) to the event's owner; not counted (`counted=False`): Prospects, covers, showcase / DEMO / App Review
  sample events, CI. Staff are counted but have no monthly limit.
- **Limits** (`AiLimits`, pk 1, staff-editable live, cached 30 s; first values from `AI_MONTHLY_CREDIT_USD` 30,
  `AI_VISITOR_CREDIT_USD` 5, `AI_PLATFORM_ALERT_USD` 100, `AI_DAILY_ALERT_USD` 20 and the old per-day caps, which now read from it too);
  `AiLimitOverride` per person (an amount or no limit). Calendar month in UTC.
- **Enforcement**: `@ai_credit_required` (`credit/decorators.py`) on the AI views (website check, paste import, colours,
  Fill from website, Studio design / start / bring in), the AI path of New event, the home composer's `consume` and
  Ask Attnd's start: "You've used this month's AI credit ($30). It renews on Dec 1." (429 JSON or a message); editing,
  publishing and notifications keep working. Background work checks `ledger.owner_allowed(event)`.
- **Warnings**: 80 % and 100 % once a month each (`AiCreditNotice`): an email and a line above the Ask Attnd composer
  (`run_json.credit_note`); the platform alert emails `ADMINS` once a month. **Daily**: when all AI calls of the UTC
  day together pass `AiLimits.daily_alert_usd` ($20 by default; 0 = off), the `ai_spend` staff alert goes once that
  day with the top features and events (the scheduler's `staff_alerts` step, `platform_admin/alerts.py`;
  [emails.md](emails.md) → Staff alerts).
- **Screens**: Account → **AI credit** (`ai_credit_meter`: used / left / renews, by feature); staff **AI spend**
  (`/console/ai-spend/`, `credit:spend`, the Platform sub-tab "AI spend" and the canvas Platform tab): `ai_spend_summary` (month, by feature /
  model / person / event, latest calls, CSV `credit:export`), `ai_limits_form` and `ai_limit_overrides`. Changing a
  limit or an override always asks (page `data-confirm`, Ask Attnd `save_ai_limits` / `set_ai_limit_override` /
  `remove_ai_limit_override`, `ask='always'`) and is a History `LogEntry`.
- **Anonymous visitors**: AI still needs an account (the home composer waits for sign-up); their visitor key is
  tracked anyway, and any spend under it moves into the account at sign-in (`credit/signals.py`).
- Tests: `credit/tests.py`.
