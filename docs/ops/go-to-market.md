---
kind: plan
summary: Who Attnd sells to, the offer and pricing ladder, the channels, and how Claude Duet runs prospecting with the owner approving.
read-when: working on prospecting, pitches, pricing, onboarding of new organizers, or the MCP tools Duet uses
owns:
---

# Go to market

## Who we sell to

**Events that fit:** people walk between several stops (stages, booths, vendors, courses), there is a schedule that
changes, and a few hundred to a few thousand attendees. Festivals, farmers and holiday markets, art walks, food truck
rallies, fun runs, county fairs, small conferences.

**Buyers, in order:**
1. **Recurring organizers** (weekly markets, monthly art walks, annual festivals): one win is many events; Copy or roll
   over makes next year a click.
2. **Partners who run many events:** downtown associations, tourism bureaus, city special-events offices, chambers,
   event production companies. One relationship covers many events (a prospect's organization: `save_prospect`
   `organization`, `list_prospects` `organizer`).
3. **One-off independent events:** volume and case studies.

**Where:** Dallas–Fort Worth first (Prospects settings), so the owner can walk events, take photos and collect
testimonials. More regions later (ROADMAP → Growth).

## The offer

**The wedge: "We already built your event's app. Scan this."** The prospect's testing-only event (their real content,
imported by AI) is the pitch: the organizer scans the QR and the App Clip opens on their own map and schedule.

**The ladder:**
1. **Free:** the event works for up to 20 phones (the free limit stays). The owner lifts it per event when it makes
   sense (Platform → the event's overrides, Ask Attnd `save_event_overrides` / `mark_event_paid`, or the same tools over
   MCP); every route asks first and is in History.
2. **Standard, $299 per event:** no phone limit, nearby listing.
3. **Studio, $499 per event:** the event website, once the app has proven itself.
4. **Next year:** the post-event recap (real numbers) sells the renewal and Studio.

**Timing:** organizers decide 6–10 weeks before the event. Pitch in that window, follow up about two weeks before,
recap within 48 hours after.

## Channels

1. Personal outbound from Prospects: about 10–20 researched pitches a week, each with its own working test event.
2. The home page gallery's **"Is this your event? Claim it"** (inbound); pitches can point at the event's card. Test
   events starting within 120 days show by themselves (the 8 nearest); `feature_on_home` (`event_ids` from
   `list_prospects` `test_event_id`, `featured` true / false; the owner approves the batch) shows chosen ones whatever
   their date. Its result says which actually show and why not (dates unknown, no map pin, over, claimed); `preview_home_page` (Fort Worth: latitude 32.75, longitude -97.33) shows the gallery as a visitor there sees it. Fix those
   with `align_test_event_dates`, `geocode_event_address` or `edit_event`. `list_prospects` `home_page` shows the state.
   A card with a wrong or no city (`preview_home_page` `city` / `city_source`): `set_home_card_cities` (`labels`:
   [{`event_id`, `city`}], "" clears; the owner approves the batch).
3. Attendees: every App Clip user at a festival is a potential organizer, vendor or volunteer elsewhere.
4. Partners (above).
5. Showing up: walk DFW events with the test event on the phone; talk to the organizer at the info booth.

## Running it with Claude Duet

Claude Duet (Anthropic's always-on agent) is connected to Attnd's production MCP server (`https://attnd.app/mcp`, the
owner's staff account), Gmail (andrew@attnd.app, Google Workspace) and Google Calendar. **Duet drafts, watches,
reminds and logs; the owner approves every email, claim, handover, invoice and publish.** Attnd never emails prospects
itself. Work that stays inside Attnd and can be undone runs straight away: test events (testing-only AI imports),
prospect and contact edits, dismissals, follow-ups, pitch logs, fill-in-details, place and schedule edits (deletes
too: Undo brings them back). Always-ask actions over MCP (handovers, claims, publishing, sending to attendees,
invoices and payments, team changes, permanent deletes such as `delete_prospect` / `remove_prospect_contact`) wait for
the owner: where the chat client supports it (MCP elicitation) he sees an approval prompt right in the chat and
approves or declines there; otherwise the result is a confirmation link he opens in Attnd. Duet can't approve for him. Anything Duet can't do
without the owner opening the Attnd console is a gap: tell the owner, so it gets added to the MCP server.

**Daily brief (Duet → owner):** `whats_new` (claims, upgrade requests, sign-ups, failed AI jobs, prospects whose
organizer opened their test event, handovers accepted, follow-ups due), Gmail replies from prospects,
`prospect_follow_ups` (due today or overdue), events going live this week.

**Events discovery missed** (it looks 90 days ahead and misses many): check first with `find_prospect_duplicates`
(name and official website), then `create_prospect` (name, organizer, organization, city, venue, next start / end
date, website, fit 0–100, walkable = people walk between several venues or stops, summary, notes, contacts with where
you found them). It refuses an event Attnd already has and returns that prospect: work on it instead
(`edit_prospect`; `allow_duplicate` only for a really different event on the same site). Contacts whose email is on
the do-not-contact list are saved as do not contact: never pitch them. Fix details with `edit_prospect`,
`add_prospect_contact`, `edit_prospect_contact`, `remove_prospect_contact`; not a fit → `dismiss_prospect`;
`delete_prospect` only for mistakes and duplicates (the owner confirms). Then the pipeline work below.

**Pipeline work:** pick the best new prospects (`list_prospects`), create their test events
(`create_test_event`; a site that blocks the crawler falls back to the prospect's own details, or pass
`source_url` / `source_text` / `from_prospect_fields`; a stuck or failed import: `restart_import` with the task id from
`list_prospects`), check them (`show_event_overview`; wrong dates: `align_test_event_dates`, other fixes:
`edit_event`), make its pitch page (`pitch_page_link`: attnd.app/for/<token>/, their event, the QR, the app to tap
through, the prices and Claim it; unlisted, revocable with `revoke_pitch_page_link`), draft the pitch
(`draft_prospect_pitch`, which links the page), ask the owner to
send it from Gmail, then `log_pitch` status sent (sets the next follow-up: +4 days, +10 after a second pitch).
Replies: `log_pitch` replied / declined / bounced (clears the follow-up); yes → `hand_over_test_event` (owner
approves in the chat's prompt, or through the confirmation link); not now → `set_prospect_follow_up`; stop → `mark_email_do_not_contact`.
Never contact a do-not-contact address (`list_do_not_contact`).

**Weekly:** a discovery run (`run_prospect_discovery`), the funnel (`prospect_funnel`, or the `prospect_funnel` card
through `show_component`: found → test event → pitched → replied → handed over → paid), and which DFW events to visit.

**Around a customer's event:** readiness the week before, health while it runs (logs tools), the recap draft within
48 hours (`draft_event_recap`, owner sends), renewal / Studio offer.

**Money:** the owner approves an upgrade request or claim; Duet sends the invoice (`send_invoice`), watches payment,
sends the receipt. Production still uses Stripe's sandbox keys until the owner switches (SETUP.md).

**Email rules:** sent from andrew@attnd.app by the owner (Duet drafts and asks), low volume (≤ ~20 new pitches a
day), every pitch identifies the sender, says it is promotional, has a working opt-out that is honoured, and says
where the address was found. No postal address while the owner sends personally (owner's call; CAN-SPAM asks for one
in commercial email: set `LEGAL_ADDRESS` to a PO box or virtual mailbox to add it to every pitch).

## Setting Duet up (owner)

1. In Claude: Settings → Connectors → add a custom connector `https://attnd.app/mcp`, sign in with the staff account
   (passkey), allow. Add Gmail and Google Calendar for andrew@attnd.app.
2. Give Duet one standing instruction: "Run Attnd sales: read sales_playbook over the Attnd connector and follow
   it." The `sales_playbook` tool serves this doc from the deployed code, and the MCP server's instructions already
   say: read it first, draft and ask before every email, check `list_do_not_contact`, record pipeline state in Attnd.
