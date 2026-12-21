---
kind: reference
summary: Discovery with web search, contacts checked against their pages, test events, outreach rules.
read-when: changing Prospects discovery, contacts, test events or pitches
owns:
  - "prospects/**"
---
# Prospects (staff sales pipeline)

## Prospects (staff only; `prospects/`)

A sales pipeline for the growth plan (offer organizers the free app first, then sell Attnd Studio): find upcoming
events in a region that suit the app (outdoor or mostly outdoor, people walk between several stops), keep the
organizer contacts their own pages publish, and make testing-only copies of them.
- **Access**: `/console/prospects/` (Platform sub-tabs "Prospects" and "Claims" for staff), `is_staff` or superuser, else 404
  (`diagnostics.views.staff_required`; the console's 2FA middleware applies). Tabs: Prospects (search, filters, sort,
  bulk actions, CSV), Pipeline (the funnel, follow-ups due, test events opened), Runs (Run now, log, cost), Claims,
  Playbook, Settings.
- **Models** (`prospects/models.py`): `ProspectSettings` (singleton pk 1: region, time zone, themes one per line,
  horizon days, new events per run, schedule on/off + interval days, last run), `ProspectRun` (trigger, status,
  found/new/updated/skipped, cost, log), `Prospect` (event, organizer, dates, city, venue, urls, fit 0–100 + reasons,
  traits, pipeline status, notes, dedupe keys `url_key` (host without www + path) and `name_key` (normalised name +
  year), linked `Event` and `IngestJob`, organization, next follow-up, test event views, handover),
  `ProspectContact` (`source_url` required, `do_not_contact`), `ProspectActivity`, `ClaimRequest`, `PitchDraft`,
  `RecapDraft`.
- **Discovery** (`prospects/discover.py`): A) **Claude Sonnet with Anthropic's web search** (`web_search_20260209`,
  `PROSPECT_MODEL`; Haiku can't search; JSON in the reply, `pause_turn` resumed), 5 themes per call;
  B) each unknown candidate (not a known prospect by either key, not an `Event.source_urls`) is read with Studio's
  SSRF-guarded `attnd.fetch.fetch` + `scrape.service._page_text` (its page plus ≤ 2 same-site about / contact /
  sponsor / vendor pages), then one Claude Haiku structured call (`PROSPECT_SCORE_MODEL`) scores the fit and lists contacts. **Contacts are checked in code**:
  the `source_url` must be a page we fetched and an email / phone is kept only when it is written on that page (never
  guessed). Known prospects are merged (dates, links, blanks), never their status or notes. Cost = `attnd.ai.token_cost`
  (`STUDIO_PRICES`) + `PROSPECT_WEB_SEARCH_CALL_USD` per `web_search_call`. A run stops at `PROSPECT_RUN_MAX_MINUTES`,
  at its cap of new events, or at `PROSPECT_DAILY_SPEND_CAP_USD` (all runs, UTC day). `claim` locks the settings row,
  so runs never overlap (a running one older than the time cap + 10 min counts as interrupted).
- **Running it** (each run a task run `prospects:discover` and a job run on Platform → Jobs): "Run now" (a daemon thread in the web dyno, like AI imports), `python manage.py find_prospects
  [--max N]` (inline), or the schedule: `run_scheduled_tasks` calls `prospects.schedule.maybe_run()` (inline, only
  when enabled and `interval_days` have passed since the last run started; off by default; a scheduled run stops
  after 8 minutes so it ends before the next scheduler dyno).
- **Test events** (`prospects/testing.py`): "Create test event" (detail or bulk) queues the normal AI import
  (`IngestJob`, `trigger='prospect'`, `testing_only=True`) owned by the staff member who clicked. Ask Attnd and MCP
  run `create_test_event` / `create_test_events` at once (testing-only, a few cents each; the list's bulk button keeps
  its dialog). Big batches queue
  (3 at a time, `docs/web/background-work.md`). **Sources**: the prospect's website (≤ 3 of its `urls`), or
  `source_url`, pasted `source_text`, or `from_prospect_fields` (its name, organizer, dates, city, venue, website and
  summary as a short "About this event (public facts Attnd collected)" text, `testing.facts`; never the staff notes
  or fit reasons, which reached attendees' FAQ in round 2: they go only as `hints.internal` to the guard that keeps
  them out of attendee fields, `scrape/internal.py`); a prospect with no website uses its details by itself. **Fallback**: when the website gives
  nothing (a site refusing the crawler: no content, or no event found), the job reads the prospect's details instead
  (kept on the job as `result.fallback_text`; the step and the activity say so; an AI outage is not retried this way).
  **Dates**: the prospect's `start_date` / `end_date` are the next edition: the import's instructions say so, and when
  the event is created it is moved by whole days so it starts on `start_date` and every schedule item by whole weeks
  (`week_shift`: a Friday set stays on a Friday; an item landing outside the new days is marked to check), times of
  day kept, in the event's time zone (`align_dates`), with a note; the event's own dates in the name, description,
  FAQ and place details move with it, and the old year only in the name (`rewrite_text`; past-tense facts about the
  source edition keep theirs: `docs/web/content-pipeline.md`). `align_test_event_dates` (`prospects:detail`
  `action=align_dates`) does it for an existing test event (row by row: History / Undo; republished at once). Every
  import path (create_test_event(s), `replace`, `restart_import`, the task card's Retry, the website fallback) builds
  its instructions from the prospect's current dates and ends in `align_job_dates` (`scrape.hooks.test_import_dates`,
  registered in `prospects/apps.py` with `job_restarted` and `test_import_done`). The job carries `result.hints`
  (the prospect's name, city, venue and other links: the crawl recognises the event's own site, geocodes in the city
  and tries those links when the given ones give nothing; `internal`, its notes and fit reasons for the guard; and
  `previous_items`, its current test event's item count: an import finding under half of them reads the schedule
  again). **The website's next edition wins**: when the extraction's
  `edition` announces future dates with a quote and they differ from the prospect's, the prospect takes them (with an
  activity) and the event moves there; a site saying the next edition is paused or cancelled keeps the event on the
  edition it shows (never dated to one that isn't happening) and says so. The end goes
  on `end_date` (the source's closing time, else 23:59) when the model gave none or ended on another day, and a past
  edition's lineup moved onto the next one is marked "From the 2026 schedule; the 2027 lineup isn't out yet." on each
  item (the job's note says it; the description stays as written), also when the prospect has dates. **Unread
  site**: when the website gave nothing, the job, its result (`unread`), the activity, the console and MCP say
  "Couldn’t read <host>: <reason>; built from …" first, and starting another import for the prospect repeats the last
  one's (`testing.unread_before`). A prospect **without dates** takes the website's when they are current (with an
  activity), and a past lineup under an event already on the next edition is moved onto it and marked. The activity
  line is clipped to its 512 characters (a long note failed it: "Could not link test event"). **A stated rhythm**
  (round 6, Third Thursday: "every other month", "the third Thursday"; `testing.infer_dates`, `scrape/edition.py`)
  gives a prospect without dates the next occurrence after the past edition shown, set as its dates with an activity
  line and marked estimated. **Otherwise, without prospect dates nothing is invented**: the dates the source states are kept even when past, and a past edition is said in the result
  (`result.dates_note`, the task card's summary, the activity: "The source dates are from 2023 (a past edition): set
  the prospect's next date … and run align_test_event_dates"); a source with no date at all leaves the event
  `dates_unknown` (`docs/web/content-pipeline.md`: off the home page and nearby search) with a note saying so, and
  aligning to the prospect's dates later sets them (start 00:00, end 23:59 of `end_date`) and clears the flag. After
  aligning, a start still at 00:00 opens with that day's earliest timed item (`testing.open_with_first_item`).
  **Estimated dates**: the prospect's dates are told to the import as Attnd's estimate (`instructions`, `facts`:
  "Dates (next edition, estimated)"); when the event ends on them and no page announced them, `testing.mark_estimated`
  keeps them but says "2027 dates aren't announced yet; usually late October." in attendee text instead of the dates
  (a recurring event: "…; it runs every other month, on the third Thursday."), and the job, the staff job page and
  the overview say "Dates not announced yet (estimated)" ([content-pipeline](content-pipeline.md) → Since round 5,
  round 6; the text step is `scrape/estimated.py`, which an AI refresh runs again so a stale line is said afresh).
  An event moved off its source's edition keeps that edition's lineup only in its places' context, labelled
  with the edition (`testing.label_lineup`), each artist on the venue whose address or name its sentence gives
  (`scrape.edition.match_lineups`).
  **Scorecard**: `manage.py import_eval` (`prospects/import_eval.py`, fixtures `prospects/eval_fixtures.py`) runs
  test-event imports on saved pages with a recorded AI answer and a gazetteer, offline in a throwaway database, and
  scores dates, address, places and schedule ([content-pipeline](content-pipeline.md) → Scorecard; tests
  `prospects/tests_import_round1.py` to `prospects/tests_import_round6.py`).
  **Again**: `create_test_event` with `replace` imports a prospect that has a test event again (not once handed over /
  Claimed / Won); when done the new event takes the old join code (links, QR codes, pitch drafts keep working) and
  the old one gets a new code and is archived. `restart_import` restarts a stuck or failed import, with new sources
  if given. `list_prospects` shows each prospect's latest import (`import.task_id`, status, error) and dates. The event is
  published, `public=False`, `paid=False` (Demo) and `Event.testing_only=True`: never in `nearby` (`events.apis`),
  never website-watched (`refresh_schedule` off, `watch.due_events` excludes it), never brought into Studio; lookup by
  code / QR and join work. Console badge "Testing only". `testing_only` is not in the API (the contract is unchanged).
  When the job is done the prospect links the event and moves to "Test event created". Nobody is invited or emailed.
  `fill_in_details` on a test event whose pages give nothing reads the prospect's details the same way (also
  `source_url` / `source_text`, `docs/web/content-pipeline.md`).
- **Taking test events down in one go** (`unpublish_events`, `prospects:unpublish_events` POST,
  `testing.unpublish_events`; e.g. a whole city's test events off the home page with one approval instead of one
  each): `unpublish_event` for up to 50 event ids, always asks once for the batch. The approval lists each
  event (name, code, id) and the ones left as they are with the reason (`testing.unpublish_plan`: no such event, not
  the person's to manage, not published, the DEMO event); `testing.unpublish_check` refuses a call with no qualifying
  id or more than 50 before asking. All qualifying events go back to draft in one transaction (status only: invoices,
  content, prospects and `home_featured` stay; `publish_event` brings one back); the result lists `unpublished` and
  `refused`; logged `server.event.unpublished_batch`; the gallery cache is dropped.
- **On the attnd.app home page** (`feature_on_home`, `prospects:feature_on_home` POST, `testing.feature_on_home`;
  always asks: it is public): published test events show in the home page's "Happening near …"
  (`docs/web/home-and-onboarding.md`) when they start within 120 days, the 8 nearest. `feature_on_home(event_ids,
  featured)` sets `Event.home_featured` so they show whatever their start date (`featured: false` stops it); one
  approval for the batch (summary "Show 21 test events on the attnd.app home page …"). Only testing-only events
  linked to a prospect can be featured: others are refused with a reason per event (`refused`); the result says per
  event whether it shows now (`on_home_page`) and why not (`why_not`: dates unknown, over, no map pin, claimed, not
  published; `prospects.gallery.gallery_status`). An activity line on the prospect; the gallery cache is dropped so
  the page shows it at once. The console: the detail card's **Show on the home page / Take off the home page** with
  the status line, the list's bulk **Show on home page / Take off home page** (prospect ids → their test events), a
  "Home page" badge on the list and the prospect rows. `list_prospects` rows carry `test_event_id` and `home_page`
  (`featured`, `qualifies`, `why_not`, `card_city`, `city_source`).
- **The card's city** (`set_home_card_cities`, `prospects:set_home_card_cities` POST, `testing.set_home_card_cities`;
  always asks: public text): a card shows the prospect's city, else the address's city
  (`prospects.gallery.card_city`, `docs/web/home-and-onboarding.md`). `set_home_card_cities(labels: [{event_id, city}])`
  sets `Event.home_city` (at most 60 characters) for wrong or missing ones; an empty city clears it. One approval for
  the batch; only prospect test events and showcase / featured events (others refused per event). Per event the
  result gives the label the card now shows (`city`) and its source (`override` / `locality` / `address`); an
  activity line on the prospect; the gallery cache is dropped. The console: the detail card's "Card city" line and
  **Card city override** field (pages only; in the chat, the tool).
- **Outreach rules**: Attnd never emails prospects itself. People who reach out (the owner from his own Gmail, with
  Claude drafting and asking: `docs/ops/go-to-market.md`) identify the sender, mark it promotional, offer an easy
  opt-out that is honoured, and never contact a contact marked do not contact (the CSV leaves out their email, phone
  and profile). The dashboard says so. CSV export is formula-safe (`attnd.csv_export.csv_safe`, shared by every CSV download).
- **Pitch drafts** (`prospects/pitch.py`, `draft_prospect_pitch`): the organizer's test event with its join link and
  QR, signed by the person, the promotional marking, where the address was found and the opt-out line
  (`pitch.footer`, shared with recaps). The postal address line is added only when `LEGAL_ADDRESS` is set
  (`pitch.address_lines`); no placeholder. Refused for do-not-contact contacts, prospects without a test event and
  lost / dismissed ones. Stored as `PitchDraft`; `log_pitch` records sent / replied / declined / bounced.
- **Pitch pages** (`prospects/pitch_page.py`, model `PitchPage`; the public page is
  [home-and-onboarding.md](home-and-onboarding.md) → Pitch pages): attnd.app/for/<token>/, one live link per
  prospect with a test event. The token is `secrets.token_urlsafe(18)` (never the event code or an id). The detail
  card's **Pitch page** (the link, Copy link, Open, "Viewed 3 times, last 2 days ago", prototype taps · QR shown ·
  CTA clicked) with **Make pitch page link** (`pitch_page_link`, runs at once: unlisted, nothing sent; an existing live
  link is returned) and **Revoke link** (`revoke_pitch_page_link`, always asks: it turns a public page off), both
  `prospects:pitch_link` (`action=create|revoke`), `exposure='core'`, JSON with the link and its counts. Revoked links stay
  revoked (a new link is a new token). **Expiry**: the page answers 404 while the prospect is dismissed, when every
  contact with an email is do not contact (the pitch draft's own rule), or without a published test event; nothing
  is deleted, so it comes back if that changes (unless revoked). Activity lines "Pitch page link made / revoked";
  logged `server.pitch_page.created` / `.revoked` (never the token). `draft_prospect_pitch` adds "I also made a page
  that shows how it works …" with the link when one is live (`pitch_page_url` in its result).
- **Follow-ups** (`prospects/followups.py`): `Prospect.next_follow_up` + `follow_up_note`. `log_pitch` sent sets it
  to the pitch's day + 4 days after the first sent pitch, + 10 after the second, none after a third; replied,
  declined or bounced clears it, and so does a prospect left with no contactable email (`after_do_not_contact`, from
  the contact toggle and `mark_email_do_not_contact`). By hand: `set_prospect_follow_up` (`prospects:detail`
  `action=follow_up`, date `YYYY-MM-DD` or empty to clear; the detail card's form). `due(user)` = due today (in the
  Prospects time zone) or overdue, not lost / dismissed: the Pipeline page, `list_prospects due`, MCP
  `prospect_follow_ups` and `whats_new.follow_ups_due`.
- **"The organizer looked"** (`prospects/looked.py`, `note_open`, connected to `events.hooks.event_opened` in
  `prospects/apps.py`): a testing-only event's join page / QR / App Clip page open (`join/views._count_open`: not bots or `attnd-ci`, not a signed-in staff member) and a new app join
  (`events.apis.register_device`: not CI devices, not a device that is a preview phone at that moment) add to
  `Prospect.view_count` and set `first_viewed_at` / `last_viewed_at` (one indexed update; other events skip it on
  `testing_only`). Staff scanning their own QR on a phone that isn't signed in still counts (the server can't tell).
  Shown in `list_prospects` (`test_event_views`), the detail and row cards, the Pipeline page and `whats_new`
  (`test_events_opened`: "The organizer of X opened their test event").
- **Handover** (`prospects/handover.py`, `hand_over_test_event`, always asks; the detail card's "Hand over to
  <first contactable email>" button, or any email through the tool): the email is invited as the event's owner
  (`EventInvite` role `owner`; `console.accounts.claim_invites` moves the event to them once they sign up and confirm
  that email with the emailed code, or sign in with it; an existing account with that email confirmed gets it at once,
  an unconfirmed one when it confirms; with confirmation optional, the email alone: `console/email_confirm.py`), `testing_only` is cleared, the event stays unpaid (the free phone
  limit stays until staff lift it with `save_event_overrides` / `mark_event_paid`), pending claims are declined, the
  prospect → Claimed (`handed_over_at`, `handover_email`; `handover_accepted_at` when it became theirs), the
  follow-up cleared. A console POST, so History and Undo record the event change and the invitation. Attnd emails
  nobody: the result names the sign-up link to send. Refused without a test event, once handed over, for lost /
  dismissed prospects and for do-not-contact addresses. The owner invite lets them sign up while sign-ups are closed.
  Claims (`request_claim`) need a confirmed email too. An approved home-page claim (`prospects/claims.py`) sets
  the same handover fields.
- **Funnel** (`prospects/funnel.py`, MCP `prospect_funnel`, component `prospect_funnel` on Prospects → Pipeline,
  `prospects:pipeline` = read `prospect_pipeline`): for the prospects found in the last 30 days, 90 days and all
  time, how many reached found → test event → pitched (a pitch logged sent or later) → replied (a pitch replied, or
  Interested / Claimed / Won) → handed over (handed over, Claimed or Won) → paid (its event is paid), with the share
  of found and of the stage before, and the cohort's current statuses.
- **Recap drafts** (`prospects/recap.py`, `draft_event_recap` = `prospects:recap`, POST `event_id`, JSON; tool only):
  for an ended event the person can see (`Event.objects.for_user(user, 'events.view_event')`), an email to its owner
  (or, when the owner is staff, the first contactable prospect contact; or `to`) with numbers from
  `events.usage_summary.event_usage`: phones joined, QR / link opens, interactions and the busiest hour, the most liked (or
  viewed) places and items, notifications sent / urgent / delivered / opened; a next-year line (copy or roll over)
  and the Studio offer, the promotional footer and opt-out. Stored as `RecapDraft` (with its numbers), returned as
  text; never sent. Refused before the event ends and for do-not-contact addresses.
- **By hand** (`prospects/manual.py`; for events discovery misses, e.g. past its 90-day horizon):
  `create_prospect` (`prospects:new`, the list's "Add prospect" page), `edit_prospect` (`prospects:edit`, the
  detail's "Edit" page), `add_prospect_contact` / `edit_prospect_contact` (`prospects:contact`, `action=add|edit`),
  `remove_prospect_contact` (`prospects:detail` `action=delete_contact`, always asks), `dismiss_prospect` (the list's
  Dismiss: status Dismissed) and `delete_prospect` (`prospects:delete`, always asks); all staff-only, `exposure='core'`,
  JSON for Ask Attnd / MCP and a message + redirect for the pages. Fields: name, organizer, organization, city, venue,
  start / end date (the next occurrence), website (the first of `urls`), fit 0–100, walkable, traits, summary, notes,
  status, contacts. Keys as discovery makes them (`discover.url_key` of the website, `discover.name_key` of the name +
  start year), recomputed on every edit, so a later run merges into a hand-made prospect. **Walkable**: yes = the
  discovery traits `multiple_stops` + `walking`, no = `single_site` (a hand-only trait discovery never sets; both
  drop the other). **Duplicates**: `create_prospect` (and `edit_prospect` on a new name, website or year) refuses a
  prospect matching by website (its `url_key`, or the URL among another prospect's links) or by name (`name_key` of
  the same year or without a year, or the same name) and returns the matches with their pk and status;
  `allow_duplicate` overrides (one organizer site for several events). MCP `find_prospect_duplicates(name, website,
  start_date)` checks first. **Do not contact**: a contact (added with the prospect or later, or an edited email)
  whose email any contact already has marked do-not-contact is saved marked do-not-contact, and the result says so;
  `remove_prospect_contact` refuses a do-not-contact contact (its row keeps the address on the list; mark it
  contactable first). A contact's `source_url` defaults to the prospect's website (else its own website / profile;
  refused with none). **Delete** is for mistakes and duplicates: refused while the prospect has a do-not-contact
  contact, once handed over / Claimed / Won, or once a pitch was logged sent or later (dismiss it instead); its
  contacts, activity and drafts go with it, its testing-only `Event` stays (the foreign key is on the prospect;
  claims keep the event, `prospect` set null). Every change adds a `ProspectActivity` line ("Added by hand", "Edited
  by hand: …", "Contact added by hand: …").
- **Organizations**: `Prospect.organization` (a partner or organizer grouping: downtown association, tourism bureau,
  production company), set by hand with `save_prospect`; `list_prospects organizer` and the list page's
  Organization filter match it or the organizer text. No separate discovery; the funnel and `whats_new` ignore it.
- **Sales playbook** (`prospects/playbook.py`): `docs/ops/go-to-market.md` without its front matter, read from the
  deployed code (one source; the slug has no `.slugignore`): MCP `sales_playbook` (staff) and Prospects → Playbook
  (`prospects:playbook`, read `sales_playbook` for Ask Attnd).
- Tests: `prospects/tests.py` (discovery, schedule, test events, CSV), `prospects/tests_sales.py` (the sales tools
  above, over MCP and the views) and `home/tests_pitch.py` (pitch pages).
