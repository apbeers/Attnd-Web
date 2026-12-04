# Round 4, group A: scores for the 7 Fort Worth events (dev pk 397 to 403)

Scored 2026-12-04 against `truth-A.md` with `rubric.md`, read-only, after the round-3 fixes in develop **ffd3708**.

**Sources:**
- the dev console pages (event, details, locations, schedule, single items and places);
- `jobs(job_id)`: the fetch block, timeline, AI calls and log lines;
- `list_prospects`;
- `show_event_overview` for the two events whose site couldn't be read.

All round-4 imports started at about 20:10 to 20:13 UTC. All 7 jobs ended `ok` before scoring finished.

**Scoring rules:** the same as rounds 1 to 3, so the totals compare. Borderline calls are marked.

One rule is stated here because round 4 leaves many places with no pin instead of a wrong one. For **P2**, "pins
plausible" means:
- no wrong pins, and
- no more than about a quarter of the point places unpinned.

Amenities spread over several spots (toilets, trolley, info) get no pin by design, and don't count either way.

**Prospect ids, new event ids and dates** (from `list_prospects` after each import):

| pk | round-4 event (job) | replaced event (round 3) | prospect dates now | change made by the import |
|---|---|---|---|---|
| 397 MAIN ST | **162** (6512) | 141 | Apr 15 to 18, 2027 | none (right) |
| 398 ArtsGoggle | **166** (6513) | 146 | Oct 23, 2027 | none. The **event** now keeps Oct 24, 2026 (paused edition), so the prospect and event disagree |
| 399 Gallery Night | **161** (6514) | 140 | Apr 3, 2027 | none (right) |
| 400 Stock Show | **164** (6516) | 143 | Jan 15 to Feb 6, 2027 | none (right) |
| 401 Red Steagall | **163** (6520) | 142 | Oct 22 to 24, 2027 | none (matches the site's 2027 header) |
| 402 Lone Star | **165** (6535) | 145 | Nov 4 to 7, 2027 | none (the site names no 2027 edition) |
| 403 Food + Wine | **167** (6539) | 144 | Apr 8 to 11, 2027 | none (site not read; the site says Apr 1 to 4) |

All AI calls in all 7 jobs ran on **claude-haiku-5-5**.

---

## 1. MAIN ST. Fort Worth Arts Festival (event 162): D2 A2 P1 S1 T2 = **8/10** (round 3: 7; round 2: crashed; round 1: 8)

**What was built**
- **Name:** "MAIN ST. Fort Worth Arts Festival 2027". The year was added to the name, which is harmless.
- **Dates:** Thu Apr 15, 2027, 10:00 to Sun Apr 18, 2027, 20:00, America/Chicago.
  - The prospect's dates and the site's 2027 dates agree.
  - The FAQ hours are right for all four days.
  - **D2.**
- **Address and pin:**
  - Address: "Main Street between 2nd and 8th Streets, Downtown Fort Worth, TX 76102".
  - Pin: 32.752526, -97.326773. That is the exact point of the Fort Worth Central Station place (Jones and 9th), about
    0.48 km east of Main and 4th. It is off Main Street, but inside the downtown footprint.
  - The event pin seems to have been reconciled onto one place pin, not the centre of the places. The cause is unclear.
  - **A2** (round 3's pin was 0.25 km off).
- **Places:** 12 built, 12 real, 0 junk. Truth names about 12.
  - **On truth's list (6, 50%):**
    - UTA West Stage;
    - Thomas J. Henry Stage;
    - San Simeon Wine Pavilion;
    - Festival Store;
    - Kids & Youth Activities (the TCC Makers Zone);
    - Fort Worth Central Station.
  - **Real but not on truth's list:** Main Street Festival Grounds, North, Central and South Food Courts, the 7th St
    Food Truck Court, FWISD STEM.
  - Trinity Metro Bikes is no longer a place.
  - **Missing:** Studio 80 Pirate Ship (1st and Main), craft beer pavilions, rideshare zone.
  - **Pinned: 3, all plausible, 0 outside the area.**
    - Festival Store, "5th and Main Streets": 32.753902, -97.330753. The intersection query works now; round 3
      rejected a result 12.2 km off.
    - FWISD STEM, "1st and Main Streets": 32.756427, -97.332466.
    - Central Station, "Jones and 9th Street": 32.752526, -97.326773.
  - **Unpinned: 9 of 12** (9 "Could not geocode" warnings): Main Street Festival Grounds, Thomas J. Henry Stage, UTA
    West Stage, San Simeon Wine Pavilion, North, Central and South Food Courts, 7th St Food Truck Court, Kids & Youth
    Activities.
    - Several of them have the address "Main Street Festival Grounds, Downtown Fort Worth, TX". The pseudo-venue place
      with that name is itself unpinned. So "a miss at the venue address takes the venue pin" had no pin to take, though
      the event has one.
    - The street-only addresses ("2nd Street", "8th Street") are now left unpinned instead of being pinned 1 to 3 km
      off. That is better: no wrong pins at all, against 4 in round 3.
  - **P1:** coverage is 50%, and 9 of 12 have no pin.
- **Schedule: 7 items.**
  - 4 "Festival Day N" opening-hours items at Main Street Festival Grounds: Thu 10 to 22, Fri 10 to 23, Sat 10 to 23,
    Sun 10 to 20.
  - 3 Moo Brothers items at Kids & Youth Activities: Fri Apr 16, 4 to 7 PM; Sat Apr 17 and Sun Apr 18, 10 AM to 1 PM.
    - They are rightly shifted to the 2027 weekdays and linked to the right place.
    - Each is labelled "From the 2026 schedule; the 2027 lineup isn't out yet."
  - **Missing:** the Studio 80 Pirate Ship DJ (Fri and Sat, 8 to 10 PM) and all performers. The widget is empty in HTML.
  - **S1, borderline S2.** Strictly, 3 of truth's 5 readable timed items is 60%. But the Pirate Ship DJ is missing, the
    full 2026 schedule is much larger, and 12 found items were then dropped (see import facts). Round 1 also had these 3
    items (unlabelled) and scored S1.
- **Details:** right and current. **T2.**
  - The description, FAQ (hours, free, pets, coolers, chairs, cards) and Getting there are as in round 3.
  - Stale bits that are now labelled:
    - "closures run April 13-20, 2026 in the 2026 notice";
    - the Festival Store "2026 commemorative poster".
  - Not rewritten:
    - the Kids place About still lists "Friday 4/17 4-7pm, Saturday 4/18 …, Sunday 4/19". These are 2026's numeric
      dates; the 2027 days are 4/16 to 4/18, so the place text and the items disagree.
    - the Festival Store still says posters ship "after April 20".
  - **Notes-leak check:** clean. The event, all 12 places and the items were read.

**Import facts:** job **6512**. Website path; no fallback, hop or alternate.
- **Fetches:** 25 entries; 20 pages used, all HTTP 200.
  - 1 content dedupe (`/street-closures/`).
  - 2 WordPress feed probes returned HTTP 404.
- **Files:**
  - The 2025 map PDF on the staging host was skipped as "pdf: the 2025 edition's, too old" (fix 5 works).
  - The 2026 map PDF was skipped for robots.txt.
  - 0 files were read.
- **Schedule retry fired** (fix 4 works): "Schedule read again: 4 → 15 items (kept the retry)" (`task.ingest.schedule_retry`).
  - Then "Found 12 locations and 19 schedule items".
  - Then `task.ingest.items_dropped`: "12 schedule items without a readable day". The job does not say which. Likely
    the Pirate Ship DJ ("Fri and Sat") and the entertainers.
- **`summary.not_read`** does not name the `/entertainers/` JS widget (old).
- **Low-value pages** still take about 9 slots: `/key-dates/`, `/invitation-instructions/`, `/visual-arts-policies/`,
  `/jury/`, `/festival-team/`, `/going-green/`, `/artist-gallery/` ×2, `/band-application/`.
- AI **$0.0184**, 5 calls (round 3: $0.0109, 2 calls; the retry adds calls). Took **81.3 s**.
- 9 "Could not geocode" warnings.

**Improved vs round 3**
- The schedule retry fires, and the carried-over items are kept, shifted, labelled and linked (S0 to S1).
- No wrong pins: street-only answers are no longer pins.
- Intersection queries work (Festival Store, STEM, Central Station).
- The old 2025 PDF was skipped.

**Still off, with likely root causes**
- **9 of 12 places unpinned (mixed: no wrong pins any more, but fewer pins).**
  - Root cause: the second pass (landmarks, distinctive names inside the footprint) doesn't find stage or food-court
    names. The cross streets these places have in the source ("7th and Main", "2nd and Main") were not carried into
    their addresses, so the first pass had nothing to query.
  - The venue-pin fallback needs a pinned venue place, but here the event has the pin and the pseudo-venue place has
    none.
- **12 found items dropped "without a readable day" (NEW step, new loss).**
  - Root cause: likely items with day lists like "Fri and Sat", or day names whose dates only the widget gives. The new
    day check drops them instead of splitting a day list into one item per day.
  - The log doesn't name the dropped items, so this is unclear.
- **Event pin snapped to one place (NEW, harmless here).** It sits on Central Station, two blocks off Main. Root cause:
  unclear. The reconciliation may pick the nearest pinned place instead of the centre.
- **Numeric 2026 dates left in place text (fix 3 partial).** "Friday 4/17" is still there. Root cause: the numeric-date
  rewrite seems to run on the event's own dates only, or misses "M/D" written without a year.
- **Crawl waste and the unnamed `/entertainers/` widget (old).**

---

## 2. ArtsGoggle (event 166): D2 A2 P2 S2 T2 = **10/10** (round 3: 7; round 2: crashed; round 1: 7)

**What was built**
- **Name:** "ArtsGoggle 2026".
  - The job summary says: "The website says the next edition is paused: the event keeps the 2026 edition's dates (not
    moved to the prospect's). Check before pitching."
  - The console shows the event as "Ended".
- **Dates:** Sat Oct 24, 2026, 12:00 to 22:00, America/Chicago. These are the last edition's real date and hours.
  - The truth pitfall was "rolled to Oct 2027, or treat 2026 as upcoming". Neither happened: the event is shown as over
    and staff are warned.
  - **D2, borderline:** there is no next edition to be right about. The prospect still says Oct 23, 2027 (unchanged).
    Its home-page entry says "already over".
- **Address and pin:**
  - Address: "Magnolia Avenue from 8th Avenue to S. Main Street".
  - Pin: 32.731693, -97.344134. That is the west end at 8th Ave, the same as round 3. It is 1.42 km from Magnolia and
    Hemphill, but on the festival's own street.
  - It was not reconciled towards the places, most of which lie 0.3 to 0.5 km east.
  - **A2, borderline**, as in rounds 1 and 3.
- **Places:** 28 built. Truth names about 40.
  - **On truth's list: about 26 (65%).**
    - 4 stages: Chat, Henderson, College, Hemphill.
    - 6 music venues: Gustos, Regul Silver, Vicela, Avoca, Maggie's, The Boiled Owl.
    - Printed Threads (the apparel tent).
    - 3 food courts.
    - **P1 to P8, all 8 parking lots.**
    - The rideshare zone.
    - The 8th and Magnolia bus stop (Route 6, Línea Rosa).
    - The trolley.
  - **Junk: 2 (7%).** "ArtsGoggle info and event alerts" and a generic "Free public parking".
  - **Pinned: all plausible, 0 wrong:**
    - Chat Stage, 1263 W Magnolia: 32.730463, -97.339248
    - Henderson Stage, an intersection: 32.73064, -97.337669
    - Vicela: 32.730373, -97.34084
    - Avoca: 32.730337, -97.339968
    - Gustos: 32.730832, -97.34171
    - Maggie's: 32.730824, -97.339209
    - Printed Threads: 32.730516, -97.339249
    - Regul: 32.730489, -97.341417
    - P4: 32.740823, -97.329532
    - P8: 32.726126, -97.342888
    - the bus stop: 32.730687, -97.343754
    - and the other parking lots at their street addresses.
  - **Unpinned: 10** (10 "Could not geocode" warnings).
    - 4 by design: spread amenities (info, toilets, trolley, generic parking).
    - 6 point places of 24 (25%): College Stage, Hemphill Stage (the "Magnolia Avenue at Hemphill Street" intersection
      failed), The Boiled Owl and the 3 food courts.
  - **Missing from truth:** The Usual, Spiral Diner, Watch Preserve, Magnolia Make Believe, Paramount Tattoo, SiNaCa,
    3 more food courts, Community Lounge, Mel Walker, the mural, Route 5.
  - **P2, borderline:** 65% coverage, 7% junk, no wrong pins, and a quarter of the point places unpinned.
- **Schedule: 71 items.**
  - 3 Boiled Owl pre-party items on Fri Oct 23.
  - 68 on Sat Oct 24.
  - All stage lineups are linked to their stages. 3 items have no place: Camp Fire kids, the Watch Preserve workshop,
    Panther City Puppets.
  - It is the source edition's own schedule, so no carry-over was needed. **S2.**
- **Details:** **T2.**
  - The description is right in present tense: "The 2026 festival is Saturday, October 24, noon to 10 p.m."
  - FAQ: hours (with the trolley note), free entry, parking at P6, P1 and P2, the trolley, weather.
  - Getting there: transit, rideshare at 1100 Hemphill, GoPass codes expiring Oct 24, 2026.
  - Policies are filled in.
  - **Not said anywhere in attendee text:** that 2027 is paused. Only the job's staff note says it.
  - **Notes-leak check:** clean.

**Import facts:** job **6513**. Website path; no fallback, hop or alternate.
- **Pages:** 43 used.
  - `summary.not_read` names "a script on /guide/artists", "/guide/vendors" and "/stages" (fix 6 works). The same
    URLs also show as used entries (their static shells).
  - The 5 WordPress "-2" duplicates are still read (known, not fixed).
  - "Content truncated: 216914 → 200000 chars" (old).
- **Images:** 2 skipped as "the same image as one already picked" (dedupe works, fix 5). 3 used: AG26stagelineupsmaggies7
  (1900×2375), AG26POSTERback (1900×2891) and AG26CHAT8 (1900×2375).
- AI **$0.0278**, 8 calls. Took **182.6 s**.

**Improved vs round 3**
- The paused edition is not moved and not renamed "2027" (fixes 3 and 6). This fixes D1 and T1.
- Places went from 18 to 28. Coverage went from 38% to 65%: all 8 parking lots, more venues, transit.
- The repeated lineup image is gone.
- The script-loaded pages are named.

**Still off, with likely root causes**
- **Attendee text doesn't say there is no 2027 edition (new gap, small).**
  - Root cause: the pause is put in the staff summary only. The description could say "ArtsGoggle pauses in 2027".
- **The prospect stays on Oct 23, 2027 while the event is on Oct 24, 2026.**
  - Root cause: the import doesn't touch the prospect's dates when it refuses to move. Staff are told in the job only.
- **6 point places unpinned, including 2 stages (old).**
  - Root cause: the "at" form of an intersection ("Magnolia Avenue at Hemphill Street") isn't turned into an
    intersection query. The second-pass name search misses College Stage, The Boiled Owl and the food courts by block
    ("Block 1 at Hurley").
- **Event pin at the west end, not reconciled (old).**
  - Root cause: the reconciliation keeps a street-description pin when it sits on the festival street. With 20 pinned
    places, it should move to their centre.
- **"-2" duplicates and the 200K truncation (old, known).** The tail of the guide is still lost.

---

## 3. Fort Worth Gallery Night (event 161): D1 A1 P0 S0 T0 = **2/10** (round 3: 2; round 2: 8; round 1: 4)

**What was built**
- **Name:** "Fort Worth Gallery Night". The prospect's name is kept (fix 1: no rename works).
- **Content:** entirely one participating gallery's, Fort Works Art.
  - Description: Fort Works Art; "current exhibitions run April 4, 2027 to June 19, 2027"; Kate Simon / The Silent Cut;
    a reception on Sunday, April 4.
  - The exhibition dates are the gallery's own 2026 run, moved 160 days.
- **Dates:** Sat Apr 3, 2027, 17:00 to 23:59. The day is right, but truth's hours are noon to 9 PM. **D1.**
- **Address and pin:** 2100 Montgomery St (the gallery), pin 32.73837, -97.370421. That is about 1.2 km from the
  Cultural District centre. Gallery Night is citywide, and this pin is one participant's door. **A1**, as in round 3.
- **Places: 3.**
  - Fort Works Art: a real participant, pinned.
  - The gallery's Montgomery St and Byers parking lots: junk for this event, and unpinned ("Could not geocode").
  - Truth has about 30 to 45 venues. **P0.**
- **Schedule: 2 items.** Exhibition openings, Sun Apr 4, 5 to 8 PM.
  - Each is labelled "From the 2026 schedule…" and "Moved…outside…check it".
  - They are the gallery's events, not Gallery Night's, and fall the day after it. Truth has no central schedule.
  - **S0:** the items belong to another event.
- **Details:** they describe another event. **T0.**
  - **Notes-leak check:** clean.

**Import facts:** job **6514**.
- **Official site:** `fwada.com/gallerynight/` and `fwada.com/` both returned **HTTP 403**.
- **Up-front line** (fix 1):
  - Text: "Couldn't read fwada.com: it refuses automated readers (HTTP 403); built from www.fortworksart.com, which
    names this edition."
  - Logged as `task.ingest.unread`.
  - Shown as a [warning] on the console event page.
  - **Not** in the `show_event_overview` card's HTML.
- **Alternate:** `http://www.fortworksart.com/` was **accepted** as naming this edition. The 600-character check passed;
  it likely matched "Gallery Night" plus a year.
  - No hop was followed (`followed` is empty; fix 1 works).
  - 6 fortworksart.com pages were read, all HTTP 200: home, greg-bahr…, faq, ban-this-show-1, new-page-22,
    hillary-dohoney-traces.
  - 0 files were read. Round 3's artwork photos are gone.
- The shift was **160 days**, not whole weeks.
- The 6 gallery URLs are now the event's watched pages. They would be watched if syncing were turned on.
- AI **$0.0065**, 3 calls. Took **37.4 s**.

**Improved vs round 3**
- The prospect's name is kept.
- No outbound hop is followed.
- The unread host and the alternate are said up front on the job and the console page.
- No artwork photos are read as schedules.

**Still off, with likely root causes**
- **Still the wrong event (old; fix 1 not effective here).**
  - Root cause: the relevance check is met by a participating venue's page that mentions the event and a year.
    Extraction then takes that page's main subject (the gallery's exhibition) as the event.
  - The check should also need the event to be the page's subject, for example:
    - the event name in the title or H1, or
    - the dates within 600 characters of the name **on the same day** as this edition (Apr 3), not just the year.
  - Without that, it should take the "built from the prospect's details only" path.
- **The up-front line is missing from the MCP overview card (fix 1 gap).** It is on the job and the console page.
  - Root cause: the overview component doesn't render the import's unread warning.
- **The gallery's pages became watched sources (old).**
  - Root cause: the alternate's URLs are saved as `source_urls` like the official site's.

---

## 4. Fort Worth Stock Show & Rodeo (event 164): D2 A2 P1 S2 T2 = **9/10** (round 3: 9; round 2: 7; round 1: 5)

**What was built**
- **Name:** "2027 Fort Worth Stock Show & Rodeo".
- **Dates:** Fri Jan 15, 2027, 08:00 to Sat Feb 6, 2027, 22:30. The FAQ lists the daily hours. **D2.**
- **Address and pin:**
  - Address: "Will Rogers Memorial Center and Ariat Arena, 1911 Montgomery Street".
  - Pin: 32.741021, -97.368957, the same point as the Ariat Arena box office. That is about 0.5 km from the Will Rogers
    Memorial Center (WRMC) reference.
  - **A2.**
- **Places:** 18 built, 18 real, 0 junk.
  - The museums and "Mobility device access" are no longer places (fix 5 works).
  - Truth names about 67. About 17 match, roughly 25%.
  - **Pinned: 4, all plausible:**
    - Ariat Arena;
    - the Box Office (32.741021, -97.368957);
    - the Round Up Inn (32.74449, -97.367668);
    - the Show Grounds Parking Lots (32.747522, -97.368284).
  - **Unpinned: 14 of 18.**
    - **The 3+-on-one-point rule fired at the venue itself:**
      - "Left 'Will Rogers Coliseum' unpinned: 4 places share its point 32.74500, -97.36714". This covers Will Rogers
        Coliseum, Will Rogers Auditorium, Carter Exhibits Hall and the Carnival / Midway.
      - "… share its point 32.74451, -97.36710". This covers the Petting Zoo, Milking Parlor, Doorways to Agriculture
        and Kids Gone Wild.
      - Both points lie about 0.1 km from the WRMC reference, so these were right answers, thrown away.
    - "Could not geocode": Busch Light Roadhouse, The Corkyard, Learning Barn, Rideshare, First Aid, the family assist
      restroom.
    - The Round Up Inn is pinned, but the Carter hall that is its address is not.
  - **P1:** coverage is about 25%, and 14 of 18 have no pin.
- **Schedule: 37 items.**
  - 24 of the 25 Ariat Arena performances and all 4 Coliseum events (about 97%).
  - Also: the parade (Sat Jan 16, 10 AM, no place), Sip & Shop, Live Music, Indiana Jones with the FWSO, the Fiddle
    Showdown, the Cowboy Campfire (Mon Jan 25, 8:00 AM, at the Round Up Inn), Wine Camp, the Veterans Expo and the
    Livestock Luncheon.
  - Items with no time are stored at 08:00 (the gates). **S2.**
- **Details:** **T2.**
  - The FAQ has 15 questions: bags, re-entry, weather, pets, gate tickets, strollers, food, RV, lost and found, valet,
    cameras, firearms, nursing.
  - Youth price "6 to 15".
  - "The Stockyards is a separate place several miles away".
  - The office is marked "(office only, not an event venue)".
  - **Notes-leak check:** clean.

**Import facts:** job **6516**. Website path; no fallback, hop or alternate.
- **Pages:** 36 used, 4 content dedupes.
  - 1 HTTP 404 (`childrens-barnyard`).
  - `not_read` names Ticketmaster. The `/events` JS widget was read but is **not** named in `not_read`.
- **Image:** 1 used, `saffire 23-5763(1).jpg` (1852×1246).
- **Schedule retry:** "37 → 33 items (kept the first)".
- AI **$0.0229**, 4 calls. Took **134.4 s**.

**Improved vs round 3**
- The junk museum and mobility places are gone.
- No wrong pins.
- The schedule retry fired and rightly kept the larger set.

**Still off, with likely root causes**
- **The venue's own buildings are unpinned by the 3+ rule (NEW regression of fix 2).** The rule should apply only
  "away from the venue".
  - Root cause: the venue distance is likely measured from the event pin (Ariat Arena, about 0.5 km south). WRMC's
    buildings 0.4 km north then count as "away".
  - The exemption should use the venue's footprint, not a point. Several buildings on one campus geocoding to one
    address point is expected.
  - Round 3's complaint was Will Rogers Coliseum unpinned. It still is, now for this reason.
- **Low place coverage (old).** About 25% of truth's 67. The grounds map isn't read, and many barns, halls and
  stockyard areas named on the site are not made places.
- **The `/events` widget is not named in `not_read` (old).**

---

## 5. Red Steagall Cowboy Gathering & Western Swing Festival (event 163): D2 A2 P1 S2 T2 = **9/10** (round 3: 10; round 2: 9; round 1: 9)

**What was built**
- **Name:** "Red Steagall Cowboy Gathering".
- **Dates:** Fri Oct 22, 2027, **00:00** to Sun Oct 24, 2027, 23:59. These match the site header and the prospect.
  - The start has no time. The first Friday item is at noon; round 3 started at 18:00.
  - The fix-3 rule "open with the earliest item on the new first day" was not applied.
  - **D2, borderline.**
- **Address and pin:** "Fort Worth Stockyards", pin 32.789275, -97.34702. That is about 0.1 km from the Cowtown
  Coliseum. **A2.**
- **Places:** 10 built, 10 real, 0 junk. That is all 10 of truth's places.
  - **Pinned: 5.**
    - 4 on the venue pin. They share the address "Fort Worth Stockyards", so the "miss takes the venue pin" rule works
      here: Cowtown Coliseum, RFD-TV, Livestock Exchange Lawn, Rodeo Music Stage.
    - River Ranch, 500 NE 23rd St: 32.785421, -97.343723.
  - **Unpinned: 5** ("Could not geocode"): Tannahill's, Exchange Avenue ("Exchange Ave, Fort Worth Stockyards"), Chuck
    Wagon Camps, Schaefer Outfitter (empty address), Double D Ranch.
  - **Round 3 had all 10 pinned** by name around Exchange Avenue.
  - **P1, borderline:** coverage is 100% and there are no junk or wrong pins, but 4 of 9 point places have no pin
    (Exchange Avenue aside). Round 3: P2.
- **Schedule: 21 items**, Thu Oct 21 to Sun Oct 24, 2027.
  - All are labelled "From the 2026 schedule…" and linked to places.
  - The gala on Thu Oct 21, 6 PM, at River Ranch is flagged as outside the next edition's days.
  - Cowboy Church & Singing is now linked to **Tannahill's**. Truth, and round 3, have RFD-TV.
  - Western Swing lost its end time (round 3: 9:30 PM to 12 AM).
  - **S2.**
- **Details:** **T2.**
  - About: the ticket packages with shifted dates, "Managed by Marked For Greatness Properties LLC since 2022" (from the
    site's story page, likely; not a notes leak), "$4,500 in prize money".
  - FAQ: the box office and the chuck wagon rule.
  - Amenities and accessibility are empty.
  - **Notes-leak check:** clean.

**Import facts:** job **6520**. Website path; no fallback, hop or alternate.
- **Pages:** 13 used.
  - The Tribe feed returned HTTP 404; ical returned "no events".
  - `not_read` names axs.com and etix.com.
- **The 2026 schedule PDF was skipped:** `/wp-content/uploads/2025/07/Tentative-RSCG-Schedule-9.3.26.pdf`, as "pdf: the
  2025 edition's, too old". It is dated 9.3.26, so it is the 2026 schedule. The schedule still came from the HTML.
- The job note says "Moved … 365 days" (cosmetic, as before).
- AI **$0.0131**, 3 calls. Took **75.0 s**.

**Improved vs round 3:** nothing visible. The items are as good as before.

**Still off, with likely root causes**
- **5 places lost their pins (NEW regression of fix 2).** Round 3 pinned all 10 by name.
  - Root cause: the new second pass searches names only inside a footprint sized from first-pass places. Here the first
    pass had one street address (River Ranch) plus the venue, so the footprint is likely the 0.8 km minimum or
    mis-centred. Or the name search no longer runs city-wide with a bias. Tannahill's, Schaefer and Double D are on
    Exchange Avenue, well inside 0.8 km, so the search itself may not be running. Unclear.
- **The 2026 schedule PDF was skipped as a 2025 file (NEW regression of fix 4/5).**
  - Root cause: the "older than the last edition" check reads the year from the WordPress upload folder (`/2025/07/`),
    not from the file name or its content.
  - The folder is the upload month, not the edition. The file name's "9.3.26" should win, or the check should run on
    the PDF's text.
- **Start at 00:00 (NEW).**
  - Root cause: the earliest-item rule seems to run only when the start came from a moved item. Here the dates came
    from the site's 2027 header and the prospect, so no time was set.
- **Cowboy Church moved to Tannahill's, and Western Swing lost its end time (NEW, small).** Root cause: unclear.
  Probably extraction variance on the HTML, since the PDF that held the full table wasn't read.

---

## 6. Lone Star Film Festival (event 165): D2 A1 P1 S1 T1 = **6/10** (round 3: 6; round 2: 6; round 1: 2)

**What was built**
- **Name:** "Lone Star Film Festival".
- **Dates:** Thu Nov 4, 2027, 00:00 to Sun Nov 7, 2027, 23:59, America/Chicago. These are the prospect's dates. The
  site announces no 2027 edition and gives no hours.
  - The job moved the 2026 content 356 days "from the prospect" and labelled the schedule as carried over.
  - **D2, borderline**, as in rounds 2 and 3.
- **Address and pin:** "Fort Worth, TX", pin 32.755488, -97.330766. That is the city centroid, about 3.1 km from the
  Modern. **A1**, as before.
- **Places: 1.**
  - Bowie House (the gala venue, real), with **no pin**: "Could not geocode location 'Bowie House'". Round 3 said
    "Ignoring geocode: 3.7 km from the event".
  - **Aloft is gone.** The hotel-deal page wasn't read, and a city-only hotel is no longer a place (fix 2).
  - The Modern is still missing (it is not in the site text).
  - Real 1 (unpinned), junk 0, against truth's 2 to 4. **P1.**
- **Schedule: 1 item.** "Lone Star Film Society Gala 2026" at Bowie House, Fri Nov 5, 2027, 00:00, with no end.
  - It says "From the 2026 schedule; the 2027 lineup isn't out yet. Time to be confirmed (the website gives only the
    day)."
  - The honorees are now kept with the 2026 item, not called 2027's (fix 3 works here).
  - No screenings: they are on Eventive. **S1.**
- **Details:** thin; one over-rewrite is left. **T1.**
  - Description: the society, "Top 50", and "The society's black-tie gala at the Bowie House on **Friday, November 5,
    2027** raises money for the Johnny Langdon Film Education Initiative".
    - That states an unannounced 2027 gala date as fact, without the carried-over label.
  - About: the society's mission, the Langdon initiative, the summer film camp, and "Festival sections on the site
    include … Beyond the Festival 2026 and 2027 …".
    - That is a sourcing remark. It is fine as nav names, but it could read as a 2027 programme.
  - The FAQ, Getting there and Policies are empty. Round 3 had 2 FAQ questions.
  - Nothing on the Modern, passes or Eventive.
  - **Notes-leak check:** clean (event, place and item read).

**Import facts:** job **6535**. Website path (Wix); no fallback, hop or alternate.
- **Pages:** 15 Wix pages, all HTTP 200, 0.8 to 1.0 MB each.
  - **6 used:** home, `/lsff2026`, `/about`, `/gala-2026`, `/scroll`, `/donate-2025`.
  - 4 dropped as "the same text as a page already read": `/2026-films`, `/btf-26`, `/btf-27`, `/lsff-2026-winners`.
- **`summary.not_read`** (fix 6 works): "a script on /2026-films", "/btf-26", "/btf-27", "/lsff2026", and "eventive.org".
  - `/lsff2026` shows both as "loaded by a script" and as used.
- **Low-value pages:** down from 5 to 2 (`/scroll`, `/donate-2025`). That is under the cap of 3.
- 0 files.
- AI **$0.0024**, 2 calls. Took **19.6 s**.

**Improved vs round 3**
- "2027 gala honorees", "the 2027 gala" in the About and "offer ended October 15, 2027" are gone (fix 3).
- The Aloft junk place is gone.
- Fewer low-value pages are read.
- The script pages are named.

**Still off, with likely root causes**
- **The gala's shifted date is stated as fact in the description (old, fix 3 partial).**
  - Root cause: the description is written from the shifted item list, and the gala's date is treated as one of the
    event's own dates, so it gets rewritten into prose.
  - Carried-over item dates should stay out of the description, or be said with the label.
- **City-centroid event pin and Bowie House unpinned (old; fix 2 not effective).**
  - Root cause: the footprint (0.8 to 3 km) is centred on the city-centroid event pin, and Bowie House (3700 Camp
    Bowie) is about 3.7 km from it. So the second pass can't reach it, and the event pin has no place to reconcile to.
  - A city-level event pin shouldn't anchor the footprint. Search the venue by name city-wide and let it set the pin.
- **No venue or screenings (old, by design).** The Modern is not in the text; Eventive is named as unread.
- **Rolled forward onto the prospect's dates with nothing announced (old).** The labels make this honest, but the event
  presents a 2027 festival the site doesn't announce.

---

## 7. Fort Worth Food + Wine Festival (event 167): D1 A1 P0 S0 T1 = **3/10** (round 3: 3; round 2: 4; round 1: 2)

**What was built**
- **Name:** "Fort Worth Food + Wine Festival".
- **Dates:** Thu Apr 8, 2027, 00:00 to Sun Apr 11, 2027, 23:59. These are the prospect's dates; the site says Thu Apr 1
  to Sun Apr 4, 2027. **D1**, as before.
- **Address and pin:** "Fort Worth, TX", pin 32.709824, -97.399502.
  - The pin is about 1.65 km north of Heart of the Ranch at Clearfork. It is not the city centroid; it is likely a
    geocode of "Clearfork".
  - The address is just the city. **A1.**
  - Round 3's "(one venue per night; 2026 venue was Clearfork)" is gone from the address.
- **Places: 0.** Truth has 3 to 5. **P0.**
- **Schedule: 0 items.** Truth has 4 timed signature events. **S0.**
- **Details:** thin; the dates are wrong. **T1, borderline T0.**
  - Description: "A four-night series of ticketed food and wine events in Fort Worth, Texas. Each night is held at one
    venue (Clearfork in 2026)… Dates for the next edition: Thursday, April 8, 2027 to Sunday, April 11, 2027."
  - About: "In 2026 the venue was Clearfork. The sources do not give the 2027 venue for each night." This is better than
    round 3's false "nothing is published yet", but it is a sourcing remark.
  - Policies: "Events are ticketed."
  - Nothing on 21+, tickets, the shuttle or parking.
  - **Notes-leak check:** no "staff notes", records or sales wording, and nothing invented from the notes.
    - The prospect's framing is still paraphrased: "four-night series", "one venue each night", "Clearfork in 2026".

**Import facts:** job **6539**. **Prospect-fields fallback.**
- **Fetches:** 3, each "Could not load : Remote end closed connection without response", with no HTTP status, in 67 to
  101 ms: `https://fwfwf.org/`, `https://www.fwfwf.org/`, `http://fwfwf.org/`.
  - `fell_back_to_prospect: true`. `alternate` is empty: no alternate was searched.
- **Up-front line works** (fix 1):
  - Text: "Couldn't read fwfwf.org: it closed the connection without answering; built from the prospect's details
    only."
  - Where it shows:
    - the job's `unread` field and the start of its summary;
    - a timeline step right after the failed reads;
    - `task.ingest.unread`;
    - a [warning] on the console event page `/console/events/167/`.
  - **Not** in the `show_event_overview` MCP card.
  - `list_prospects` shows the import as "done" with no error. The prospect's activity can't be read with the allowed
    tools.
- The timeline then shows "Read your notes".
- AI **$0.0015**, 2 calls (extraction 6,779 in / 2,529 out; colours). Took **13.9 s**.

**Improved vs round 3**
- The unread site is said first, on the job and the console page.
- The address no longer carries the notes' framing.
- The About no longer claims nothing is published.

**Still off, with likely root causes**
- **Site unread, and no alternate searched (old).**
  - Root cause: the alternate search fires on HTTP 401 or 403 answers but not on connection-level refusals.
  - A connection closed in under 0.1 s on every variant is a refusal too. It should get the same alternate search,
    with the new relevance check.
- **The up-front line is missing from the MCP overview card (fix 1 gap)**, as for Gallery Night.
- **Dates a week late (old).** This follows from the fallback and the prospect's dates.
- **The prospect's framing becomes attendee text (old).**
  - Root cause: the notes are still a source on the fallback path. With no source text, the fallback should write only
    the name, the dates and the city.

---

## Summary

| event | D | A | P | S | T | total | round-3 total | round-2 total | round-1 total |
|---|---|---|---|---|---|---|---|---|---|
| MAIN ST. Fort Worth Arts Festival (397, event 162, job 6512) | 2 | 2 | 1 | 1 | 2 | **8** | 7 | crashed | 8 |
| ArtsGoggle (398, event 166, job 6513) | 2 | 2 | 2 | 2 | 2 | **10** | 7 | crashed | 7 |
| Fort Worth Gallery Night (399, event 161, job 6514) | 1 | 1 | 0 | 0 | 0 | **2** | 2 | 8 | 4 |
| Fort Worth Stock Show & Rodeo (400, event 164, job 6516) | 2 | 2 | 1 | 2 | 2 | **9** | 9 | 7 | 5 |
| Red Steagall Cowboy Gathering (401, event 163, job 6520) | 2 | 2 | 1 | 2 | 2 | **9** | 10 | 9 | 9 |
| Lone Star Film Festival (402, event 165, job 6535) | 2 | 1 | 1 | 1 | 1 | **6** | 6 | 6 | 2 |
| Fort Worth Food + Wine Festival (403, event 167, job 6539) | 1 | 1 | 0 | 0 | 1 | **3** | 3 | 4 | 2 |
| **Total** | 12 | 11 | 6 | 8 | 10 | **47/70** | 44/70 | 34/50 (5 scored) | 37/70 |

**Compared with round 3: 47, up from 44.**
- ArtsGoggle +3: the paused edition is respected, and places went from 18 to 28.
- MAIN ST +1: the schedule retry fired.
- Red Steagall -1: places lost their pins.
- The other four are unchanged.

**Borderline calls:**
- MAIN ST S1 (S2 by a strict 3 of 5 count, which would make it 9).
- ArtsGoggle D2, A2 and P2.
- Red Steagall D2 and P1.
- Lone Star D2.
- Food + Wine T1.

## Failure write-ups

**None.** All 7 round-4 jobs ended `ok`.

## Total AI cost

**$0.0926** for the 7 imports, in 27 AI calls, all on **claude-haiku-5-5**. Round 3 was $0.0721 in 22 calls.

| job | event | cost | calls | time |
|---|---|---|---|---|
| 6512 | MAIN ST | $0.0184 | 5 | 81.3 s |
| 6513 | ArtsGoggle | $0.0278 | 8 | 182.6 s |
| 6514 | Gallery Night | $0.0065 | 3 | 37.4 s |
| 6516 | Stock Show | $0.0229 | 4 | 134.4 s |
| 6520 | Red Steagall | $0.0131 | 3 | 75.0 s |
| 6535 | Lone Star | $0.0024 | 2 | 19.6 s |
| 6539 | Food + Wine | $0.0015 | 2 | 13.9 s |

The import time is 544 s in all (round 3: 465 s). The schedule retries and ArtsGoggle's larger read account for most
of the rise.

## The round-3 fixes in this group

| # | fix | result here |
|---|---|---|
| 1 | Right event or say so | **Half.** Food + Wine says "Couldn't read fwfwf.org…; built from the prospect's details only" first, on the job, in `task.ingest.unread` and on the console page. Gallery Night keeps its name and follows no hop. But its alternate (one gallery's site) **passed** the check and built the gallery's exhibition again. Neither event shows the line in the `show_event_overview` MCP card. |
| 2 | Pins, two passes | **No wrong pins anywhere** (round 3: 4 on MAIN ST, Aloft on Lone Star). Intersections work (Festival Store, STEM, Central Station, Henderson Stage). But **far fewer pins**: MAIN ST 9 of 12 unpinned, Red Steagall 5 of 10 (round 3: 0), Stock Show 14 of 18. The 3+ rule fired at Stock Show's own venue. The venue-pin fallback works only where places share the venue's address string (Red Steagall 4). Lone Star's city-centroid pin isn't reconciled, and Bowie House is out of reach. |
| 3 | Dates and date text | **Mostly works.** ArtsGoggle's paused edition is not moved or renamed. Lone Star's "2027 honorees" and similar are gone. MAIN ST's 2026 closures and poster keep 2026. Labels are on items only. Left: Lone Star's description states the gala on "Friday, November 5, 2027"; MAIN ST's "Friday 4/17" numeric dates aren't rewritten; Red Steagall starts at 00:00, not the first item. |
| 4 | Schedules | **Retry works** (MAIN ST 4 → 15 kept; Stock Show 37 → 33, kept the first). **But** MAIN ST then dropped 12 items "without a readable day". Red Steagall's **2026** schedule PDF was skipped as "the 2025 edition's" because of its upload-folder year. |
| 5 | Files and images | **Works.** "Mobility device access" and the museums are not places. MAIN ST's 2025 PDF was skipped. ArtsGoggle dedupes 2 images. No artwork photos are read as schedules. One false positive: Red Steagall's PDF (above). |
| 6 | Crawl | **Better.** `not_read` names script pages (ArtsGoggle 3, Lone Star 4). Lone Star's low-value pages fell from 5 to 2. ArtsGoggle isn't rolled forward. Left: MAIN ST about 9 artist and admin pages; `/entertainers/` (MAIN ST) and `/events` (Stock Show) still unnamed; ArtsGoggle's "-2" duplicates and 200K truncation (known). |
| leak | Notes kept out | **Clean on all 7.** No "staff notes", "Attnd records", sales or prospect-notes wording, and nothing invented. Food + Wine's fallback still paraphrases the prospect's framing ("four-night series", "Clearfork in 2026"). Two sourcing remarks reach attendees ("The sources do not give…", "Festival sections on the site include…"). |

## Still off after round 4 (ranked by events hurt)

**NEW regressions (worse than round 3)**
1. **Places left unpinned where round 3 had right pins (3 events: 401, 400, 397).**
   - Red Steagall: 0 to 5 unpinned (P2 to P1, -1).
   - Stock Show: the 3+ rule unpinned 8 WRMC buildings at their right point, because the venue exemption seems measured
     from the Ariat Arena event pin.
   - MAIN ST: 9 of 12 unpinned. These were 4 wrong and 4 missing before, so there is no score change.
   - Likely causes:
     - the second-pass name and landmark search is confined to a small or mis-centred footprint, or doesn't run;
     - the "near the venue" test uses a point, not the venue's footprint;
     - "miss takes the venue pin" needs an exact venue-address match.
2. **The old-file rule reads the upload folder year (1 event: 401).** The 2026 schedule PDF in `/uploads/2025/07/` was
   skipped as 2025's. No score cost this time, because the HTML had the schedule.
3. **Schedule items dropped "without a readable day" (1 event: 397).** 12 of 19 found items were discarded after the
   retry. It likely holds S at 1 instead of 2. The log doesn't name them.
4. **The start isn't taken from the first item (1 event: 401).** It is 00:00; round 3 had a time. Cowboy Church is on
   the wrong place and Western Swing lost its end time. No score cost.

**Old issues (still present)**
1. **The official site is unreadable with no usable fallback (2 events: 399, 403).** These remain the two lowest scores.
   - Gallery Night's alternate check accepts a participating gallery's page, which builds that gallery's exhibition.
   - Food + Wine's closed connection gets no alternate search at all.
   - Both now say so up front on the job and the console page, but **not in the MCP overview card**.
2. **Low place coverage against truth (3 events: 397 50%, 400 about 25%, 402).** Grounds maps, the guide's tail lost to
   truncation, and venues only on other domains are not reached.
3. **City-level event pins aren't replaced by the venue (2 events: 402, 403).** The address stays "Fort Worth, TX".
   Lone Star's footprint is centred on the centroid, so Bowie House is out of reach.
4. **Crawl waste and unnamed JS widgets (3 events: 397, 398, 400).**
   - MAIN ST still reads about 9 artist and admin pages.
   - `/entertainers/` and `/events` are not in `not_read`.
   - ArtsGoggle has "-2" duplicates and a 200K truncation (known).
5. **Past-edition dates in text (2 events: 402, 397).** Lone Star's description states the 2027 gala date as fact.
   MAIN ST's numeric "Friday 4/17" is untouched.
6. **Editions with nothing announced, and the prospect's date (2 events: 402, 398).**
   - Lone Star is rolled onto the prospect's dates.
   - ArtsGoggle is right to stay on 2026, but its attendee text doesn't say 2027 is paused, and the prospect still says
     Oct 23, 2027.
7. **Prospect framing in fallback text (1 event: 403).** "Four-night series" and "Clearfork in 2026" come from the
   notes, paraphrased.
