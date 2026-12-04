# Round 4, group C: event creator scores (DEV, develop ffd3708, Dec 4 2026)

I scored these against truth-C.md, rubric.md and the prospects' dates, the same way as rounds 1-3, so the rounds compare. Everything was read from the dev console (read_page), the jobs tool, show_event_overview and list_prospects. Nothing on dev was changed. Each event was read page by page: the overview, edit, locations, each location, the schedule and sample items. Distances are approximate: haversine from the built lat/lng to truth's approximate coordinates.

Job ids: the job key is `ingest:<task key>`. Each job was matched by its key and confirmed by its title and its content-push log line. All 7 were queued at about 20:12 UTC. Six had finished by 20:19. Denton (job 6600) started at 20:16:04 and ran 165 s. **All 7 ended with status ok. No failures.**

Prospect dates before the round-4 imports (list_prospects, about 20:12 UTC):
- 411: Sep 18-19 2027
- 412: Apr 9-11 2027
- 413: Sep 10-12 2027
- 414: Oct 22-24 2027
- 415: May 14-16 2027
- 416: Apr 10 2027
- 417: Nov 22 2027, no end

No import changed them.

| pk | round-4 job | new event | round-3 event (job) |
|---|---|---|---|
| 411 | 6590 | 173 | 153 (5992) |
| 412 | 6593 | 176 | 155 (5995) |
| 413 | 6600 | 181 | 160 (5996) |
| 414 | 6601 | 178 | 157 (5998) |
| 415 | 6603 | 177 | 156 (6000) |
| 416 | 6606 | 179 | 158 (6002) |
| 417 | 6614 | 180 | 159 (6004) |

---

## 1. West Main Arts Festival: event 173 (pk 411), job 6590. D2 A2 P1 S2 T1 = 8/10 (round 3: 8, round 2: 7, round 1: 6)

**What was built**
- **Dates:** Sat Sep 18 2027 00:00 to Sun Sep 19 2027 23:59, America/Chicago (the prospect's dates). There are no hours, but the official page is dead and gives none, so D stays 2 as in round 3. Truth: a one-day Saturday event, noon-6 PM in 2026, with no 2027 date announced.
- **Address:** "West Main St, downtown Arlington, Arlington". Event pin 32.736963,-97.108534, about 0.08 km from truth (same as round 3). A2.
- **Places:** 1, "West Main Street" (Venue), with the same address as the event and **no pin**. Round 3 pinned it 0.65 km west, still on W Main St. The log says "Could not geocode location 'West Main Street'".
  - Its description says "Individual stage and booth locations are not named in the sources." This is internal wording.
  - Its website is the dead 404 URL.
  - Count: 1 built, 1 real (the area), 0 junk, 1 unpinned, 0 outside. Truth: the street plus about 3 unnamed stages, with no map.
  - P1, as in round 3. The place is real but unpinned; P would be 0 if it were mis-pinned.
- **Schedule:** 0 items. Truth has no timed schedule, so S2.
- **Details:**
  - The description: "A downtown Arlington arts festival on West Main Street with 70+ artist booths and three stages. Browse the booths along one street and catch stage acts." It is right and the "A arts" slip is fixed, but it is thin and drops "one-day".
  - The About: "Organized by Create Arlington…". The organizer's current name is Create Texas; the old name comes from the prospect.
  - The dead URL is no longer in the About, but Links still has "Event website | <the 404 URL>".
  - There is no FAQ or other context: nothing on free admission, all ages, lawn chairs or pets. T1.
  - No notes leak.

**Import facts (job 6590)**
- **Up-front line:** "Couldn't read createarlington.com: the page isn't there (HTTP 404); built from the prospect's details only." It appears in jobs(job_id).unread, as the first sentence of the import summary, as a timeline step, in the task.ingest.unread log and as a [warning] banner on the console overview /console/events/173/. **It is not in show_event_overview's MCP output**: that tool's HTML for 173 has no warning.
- **Pages:** 7 tries, 0 used.
  - HTTP 404 ×4: the seed over https www/bare and http bare/www.
  - 3 root fetches returned HTTP 200 (127,875 B), each "site root: doesn't mention the event". That is right: the root promotes another festival.
  - summary: used 0, refused {404: 4}, skipped 3.
- No alternate, no hop. fell_back_to_prospect true, with the "Read your notes" step. 0 files. No schedule retry.
- **AI:** $0.0012, all calls on claude-haiku-5-5: extract 6,771 in / 1,970 out $0.0011; colours 1,018 / 130 $0.0001. Duration 13.3 s. Google: 1 geocode.

**Improved vs round 3**
- The site's failure is now said up front: on the job, in the summary, in the log and on the console overview.
- "A arts" is fixed, and the dead URL is out of the About text.
- Round 3's 503s are now 404s; the server behaved differently, and the fetch count is the same.

**Still off, with root cause**
- **The only place lost its pin (NEW, P held at 1).**
  - The place shares the event's address. Fix 2 says a miss at the venue address takes the venue pin, but here the miss was left unpinned.
  - Root cause: unclear. Either the venue-pin fallback doesn't run in the prospect-fallback path (the event pin there is a street-level geocode), or the "amenities spread over several spots get none" rule treats a street-area place as spread. 416 shows the same thing.
- **The event is thin: no stages, FAQ or free/all-ages facts (old).** Root cause: the official page is dead. The facts are only on city and downtown pages that nothing searches.
- **The dead URL is still an attendee link, in Links (old).** Root cause: the fallback writes the prospect's URL without checking that it answered (404 in this same job).
- **Internal "in the sources" wording in the place description (old).** Root cause: the fallback and extraction prompts don't forbid source talk in attendee fields.

---

## 2. South Street Art Festival: event 176 (pk 412), job 6593. D2 A2 P2 S2* T2 = 10/10 (round 3: 10, round 2: 10, round 1: 10)

**What was built**
- **Name:** "13th Annual South Street Art Festival". This is right: 2026 was the 12th.
- **Dates:** Fri Apr 9 2027 15:00 to Sun Apr 11 2027 17:00, America/Chicago. These are the site's own 2027 dates and match the prospect. The FAQ hours: Fri 15:00-20:00, Sat 11:00-20:00, Sun 11:00-17:00. The Festival Info page says Friday opens at 4 PM (old, minor).
- **Address:** "300-500 block East South Street, Arlington, TX 76010". Event pin 32.734796,-97.103583, about 0.11 km from truth. A2.
- **Places:** 2.
  - The festival grounds: Venue, at the event pin, with 8 items.
  - "Downtown Arlington street and garage parking": Parking, address "Downtown Arlington", **no pin**. Round 3 pinned it 0.45 km away. Leaving it unpinned is right under the new spread-amenity rule.
  - The parking place's description says "Specific garage names and locations are not listed in the sources." This is internal wording.
  - Count: 2 built, 2 real, 0 junk, 1 unpinned by design, 0 outside. Truth: 1 area. P2.
- **Schedule:** 8 "Live music (performer TBA)" items:
  - Fri 5:00, 7:00 PM; Sat 11:30 AM, 1:00, 5:00, 7:00 PM; Sun 12:00, 1:30 PM.
  - They are **linked to the grounds again** (round 3: no location).
  - Each has a 90-minute end, "Free to attend the festival" and a link to /music.
  - S2*, provisional as in rounds 1-3: the TBA slots come from the 2027 /music page, which truth doesn't check.
- **Details:**
  - The description is current: April 9-11 2027, the 300-500 block, up to 100 artists in 14 categories, free.
  - The About covers the Zapplication deadline (Dec 31 2026) and lawn chairs.
  - The About also says "The festival has run since 2013 under the name South Street Art Festival". This is unverified: a 12th edition in 2026 implies a first edition in 2015.
  - The FAQ covers hours, free entry, parking, lawn chairs, coolers and dogs. There are also policies, getting there and 4 links.
  - The organizer, Moya Art Events, is not named. T2.
  - No notes leak.

**Import facts (job 6593)**
- **Pages:** 7, all HTTP 200 and all used:
  - /ssaf 124,283 B
  - /festival-info 122,030 B
  - /music 109,122 B
  - /artists 68,502 B
  - /food 64,582 B
  - /sponsors 77,845 B
  - /contact-us 75,993 B
- No refusals, alternate, hop or fallback, and no unread line (correct). 0 files. No schedule retry.
- **AI:** $0.0040, all calls on claude-haiku-5-5. Duration 28.5 s.
  - extract 9,345 / 5,132 $0.0029
  - detail fill 5,074 / 1,163 $0.0009, "Added details for 8 schedule items and 1 place"
  - colours 1,209 / 408 $0.0002
- Log: "Could not geocode location 'Downtown Arlington street and garage parking'". It is expected and harmless.

**Improved vs round 3**
- The music slots are back on the grounds.
- The parking area no longer gets an arbitrary pin.

**Still off, with root cause**
- **Internal "in the sources" wording in the parking description (old).** Root cause: the extraction prompt allows source talk in attendee fields.
- **An unverified "since 2013" (new wording, minor).** Root cause: the extraction infers a start year. Unclear from what.
- **Friday opening 3 PM vs 4 PM, and the organizer not named (old, minor).** Root cause: the pages differ, and the extraction takes the earliest time.

---

## 3. Denton Arts & Jazz Festival: event 181 (pk 413), job 6600. D2 A2 P1 S2 T2 = 9/10 (round 3: 7, round 2: 8, round 1: 8)

**What was built**
- **Name:** "Denton Arts & Jazz Festival". Round 3 had "…2027".
- **Dates:** Fri Sep 10 2027 15:00 to Sun Sep 12 2027 21:00, America/Chicago (the prospect's dates; no 2027 date is announced).
  - The job: "Moved … 364 days later … (Friday, September 10, 2027, from the prospect). The event's own dates in its name, description, FAQ and place details moved with it (past-tense facts about the source edition keep theirs). The schedule is the 2026 edition's, moved … and marked as carried over."
  - The FAQ hours: "Friday, September 10: 15:00 to 23:00; Saturday, September 11: 10:00 to 23:00; Sunday, September 12: 11:00 to 21:00". These are the 2026 hours on the right 2027 days. D2.
- **Address:** "North Texas Fairgrounds, 2217 North Carroll Blvd, Denton, TX 76201". Event pin 33.234071,-97.13824, about 0.26 km from truth. A2.
- **Places: 17 built** (round 3: 11, round 2: 20).

  | place | items | pin |
  |---|---|---|
  | Jazz Stage | 20 | venue pin |
  | Courtyard Stage | 18 | venue pin |
  | River Stage | 19 | venue pin |
  | UNT Showcase Stage | 19 | venue pin |
  | Festival Stage | 27 | venue pin |
  | Exhibit Hall | 3 | venue pin |
  | Arts and Crafts Areas, Children's Art Tent, Kid Zone, First Aid, Public Parking Lot #7 | 0 | venue pin |
  | Food Booths, Information Booths, Restrooms (venue address) | 0 | **none**: spread amenities, by design |
  | Front Gate, North Gate, South Gate (address "North Carroll Blvd, Denton, TX 76201") | 0 | **none** |

  - **0 pins off the grounds** (round 3: 4 at 1.3-2.2 km, 2 by the old venue). The 11 pinned places are all stacked on the one venue point. That is plausible inside the area, but they are not at their own spots.
  - "Accessible fairgrounds" is gone.
  - "Public Parking Lot #7" is unverified: truth finds no public lot on the 2026 map. It probably comes from the overview map PDF.
  - "Information Booths" folds in the Lost Children Connect Site. The North and South Gate snippets place them correctly: north near Fair Hall, south near the Courtyard Stage.
  - Missing vs truth: Fair Hall, Rodeo Arena, Livestock Barn and Indoor Crafts as places; the DFF booths; Denton Police; and Vendor Parking.
  - Count: 17 built, about 16-17 real (about 53-57% of about 30), 0 junk, **6 unpinned** (3 by design, 3 gates), 0 outside. P1, just under the 60% line.
- **Schedule: 106 items** (round 3: 20, round 2: 36, round 1: 119), on Fri Sep 10, Sat Sep 11 and Sun Sep 12 2027, each linked to its stage.
  - Per stage vs truth: Festival 27/27, Jazz (Main) 20/20, River 19/19, Courtyard 18/18, Exhibit Hall 3/3, UNT 19/14.
  - Every item says "From the 2026 schedule; the 2027 lineup isn't out yet." There are no end times.
  - Truth examples: Tom Braxton & Lin Rountree, Fri 9 PM, Jazz: yes. Denton Community Band, Sat 10 AM, Festival: yes. Trinity River Jazz Kings, Sun 2 PM, River: yes.
  - The fourth example, One O'Clock Lab Band, Fri 9 PM, UNT, is folded into one item, "Lab Band Madness (Seven through One O'Clock Lab Bands)", at Fri 3 PM. Its description runs to the One O'Clock band at 9 PM.
  - About 101 truth sets, about 95% matched. S2.
  - Items outside the stated hours: Fri U-Tubes 2:00 PM and Mark Harper 2:30 PM, before the 3 PM start (old). Sun Bobby Falk 10:00 AM and Electric Cedouin 10:30 AM, before the 11 AM opening; these are neither moved nor flagged.
- **Details:** thorough and now current. T2.
  - The description: "…five stages… Produced by the Denton Festival Foundation. Showing the 2026 (35th annual) edition."
  - The About: "In 2026 it moved to the North Texas Fairgrounds. The Celebration Stage was not held in 2026."
  - The FAQ covers free admission, no pets except service dogs, no coolers in the jazz area, and the A-Train stop 3 blocks away.
  - Getting there covers lot #7, vendor and monitored parking, and the DCTA shuttle "in an earlier year". The links include hotels.
  - Past-tense facts keep their year: Kid Zone "per the 2026 vendor list", Parking #7 "2026 fairgrounds map", Jazz Stage "2026 festival map".
  - Accessibility: "Sources say the Fairgrounds are accessible…". This is internal wording.
  - No notes leak.

**Import facts (job 6600)**
- **Pages:** 37 entries, 32 used: 27 HTML pages and 5 files. These are the same URLs as round 3.
  - Files:
    - /events/festival-at-a-glance/, read as a 5-page PDF (truth: the 2025 edition)
    - DAJF-2026-At-A-Glance, 4 pp
    - documents/2025/Fairgrounds-Overview-Map-With-Stages-2026.pdf, 1 p
    - fairgrounds-map-2026, 1 p
    - Brave-Combo-2026-600x400.webp, an artist photo, **still classed as "a schedule / lineup / map image"**
  - Refused with HTTP 404 ×3: /?page_id=56, DentonJazzFestLocation.pdf and the tribe events feed. `?ical=1` gave "feed: no events".
  - not_read: ["prekindle.com"].
  - Low-value pages still read: /blog/ and 3 posts, /volunteers/, the arts vendor application, /events/contact-us/, /events/sponsors/ and 2 gallery pagination pages.
- No alternate, hop, fallback or unread line (correct). No schedule_retry is recorded: the gain came from the main extraction.
- **AI:** $0.0408, all calls on claude-haiku-5-5. Duration 165.2 s (round 3: 79.5 s). Google: 2 geocodes (round 3: 1 geocode and 11 places_text).
  - extract 95,038 in / **25,872 out** $0.0219 (round 3: 10,604 out)
  - detail fill "Added details for 84 schedule items and 4 places", plus 8 more detail calls of about $0.0019-0.0028 each
  - a closing call 4,458 / 1,105 $0.0008
  - colours $0.0001
- Log: "Could not geocode location" for 'Food Booths', 'Information Booths', 'Restrooms', 'Front Gate', 'North Gate' and 'South Gate'. One content push.

**Improved vs round 3**
- **Schedule 20 → 106: the full 2026 PDF grid across all 6 stages (S 1 → 2).**
- **The year rewrite no longer overreaches:** 2026 facts keep 2026, and the name has no year (T 1 → 2).
- **Place pins: no place pinned off the grounds.** Venue-address places take the venue pin, generic amenities aren't searched city-wide, and the place addresses are no longer overwritten.
- Places 11 → 17: the gates, Kid Zone, the Exhibit Hall and parking are back. "Accessible fairgrounds" is gone. The Jazz Stage has its 2026 name.

**Still off, with root cause**
- **Places: 17 of about 30 (P1, old).** The buildings (Fair Hall, Rodeo Arena, Livestock Barn, Indoor Crafts), the DFF booths, Police and Vendor Parking are missing. Root cause: the extraction takes the stages and the services list but not the map's building labels. Unclear whether the map images are under-read or the model skips non-stage labels.
- **11 places stacked on one point, and the 3 gates unpinned (partly new).**
  - Root cause: no source gives per-place coordinates, so the venue pin is the best fallback.
  - The gates carry only a street ("North Carroll Blvd"), so they fail the house-number pass, aren't treated as the venue, and the name pass finds nothing. A gate on the venue's street could take the venue pin.
- **The artist photo is still taken as a schedule image (old; fix 5 not met here).** Root cause: the filter keys on camera-style names and "stage", and "Brave-Combo-2026-600x400.webp" has neither. Content is not checked.
- **The 2025 at-a-glance file is still read (old; fix 5 not met here).** Root cause: the URL /events/festival-at-a-glance/ has no year, so the "older than the last edition" skip can't see it. It didn't pollute the schedule this time.
- **Crawl waste unchanged (old; fix 6 not visible here):** the blog posts, volunteers page, vendor application, contact, sponsors and gallery pagination are the same as round 3. Root cause: these slugs aren't in the low-value list, or the cap of 3 is applied per pattern rather than to the whole crawl. Unclear.
- **Items before the stated opening (old)**, and the Lab Band block merged into one item. Root cause: the event's hours come from the home page, and nothing reconciles them with the PDF grid. The merged block is how the grid prints it.
- **Cost and time doubled** (extract output 2.4×, 9 detail-fill calls): $0.0182 → $0.0408, 80 → 165 s. This is the price of the full schedule.

---

## 4. Harvest Moon Festival of the Arts: event 178 (pk 414), job 6601. D1 A0 P0 S0 T0 = 1/10 (round 3: 1, round 2: 8, round 1: 5): STILL ANOTHER ORGANIZATION'S CONTENT

**What was built**
- **Name:** "Harvest Moon Festival of the Arts". The prospect's name is kept, which is the fix-1 no-rename rule. The content under the name is the Lake Granbury Art Association's (LGAA) gallery and holiday sale.
- **Dates:** Fri Oct 22 2027 10:00 to Sun Oct 24 2027 16:00, America/Chicago. The days are the prospect's, but the hours are the gallery sale's. The job: "Moved … 322 days later … 12 schedule items landed outside the next edition's days and are marked to check." D1, as in round 3.
- **Address:** "224A North Travis, Granbury, TX 76048" (the Shanley House Gallery). Pin 32.444758,-97.789004, about 0.58 km from the Historic Granbury Square. Wrong venue, so A0.
- **Places:** 1, "Shanley House Gallery" (Venue), **now pinned** at the event pin. This is fix 2: a promoted place keeps its pin. Its hours include a candlelight tour on Oct 22-24 and Christmas Eve/NYE. Count: 1 built, 0 real, 1 junk. P0.
- **Schedule: 15 items, none the festival's.** S0.
  - 11 "LGAA Monthly Meeting with Demo", Mondays 6 PM, from Mon Nov 30 2026 (already past today) to Mon Sep 27 2027. Each says "From the 2026 schedule…; Moved from a past edition onto a day outside the next edition's dates: check it."
  - 3 "Candlelight Tour and Holiday Sale": Fri and Sat 10-8, Sun 1-4, on Oct 22-24 2027.
  - "LGAA Member's Annual Holiday Party", Mon Nov 1 2027, 6-8 PM.
  - The console shows "Next: 12 schedule items outside the event's dates".
- **Details:** all about the gallery. T0.
  - The description: the 1886 Shanley House, and a "holiday gift shop sale with a candlelight tour in early December 2026".
  - The About: LGAA, May 1972, 501(c)(3), phone.
  - The FAQ: gallery hours and holiday closures.
  - Nothing about the Harvest Moon festival, the square, the artists or HGMA.
  - No notes leak.

**Import facts (job 6601)**
- **Up-front line:** "Couldn't read visitgranbury.com: it refuses automated readers (HTTP 403); built from granburyart.org, which names this edition. Not used: granburysquare.com (it gave nothing to read)." It appears on the job, in the summary, in the log and on the console overview.
- **Pages:** 13 entries, 5 used.
  - HTTP 403 ×4: the visitgranbury seed blog post, /events/annual-events/…, and granburysquare.com over http and https.
  - A note row: granburysquare.com, alternate not used.
  - **Alternate https://granburyart.org/ used**, plus its own pages /about/, /location/, /now-showing/ and /group-shows-a-how-to/. All returned HTTP 200: 180,673 / 149,290 / 139,926 / 143,158 / 150,288 B.
  - LGAA-Sample-ShowProspectus.docx: HTTP 200, "not a web page".
  - 2 feeds returned 404.
  - summary: used 5, blocked [visitgranbury.com], **refused {403: 2} while 4 were 403**.
- No hop, no fallback. 0 files. No schedule retry.
- **AI:** $0.0060, all calls on claude-haiku-5-5. Duration 36.5 s.
  - extract 14,527 / 8,330 $0.0051
  - "No more details found" 8,117 / 400 $0.0008
  - colours $0.0001
- The 5 granburyart.org pages are now on the event's watched pages, so later website watching would keep pulling the gallery's news.

**Improved vs round 3**
- The event keeps its own name (round 3: "'Tis the Season for Art …").
- The job says which site the event was built from.
- The only place keeps its pin.
- Nothing that changes the score.

**Still off, with root cause**
- **Built from another organization's site (old, introduced in round 3; fix 1 not met for this event).**
  - The new check accepted granburyart.org because it "names this edition": somewhere the LGAA site mentions the festival with a date or year within 600 characters. That proves a mention, not that the page or site is about the event.
  - The extraction is then fed the whole site (5 pages, the alternate's own pages crawled) and builds its dominant subject, the gallery and its sale.
  - The name is protected, but nothing else is.
  - Root cause: the check is a mention test on one page. It should also need the event to be the page's main subject, for example the name in the title or H1, or most of the page about it. Only the mentioning page should be read, not the alternate's other pages. Extracted facts should be kept only where they are about the event.
- **Out-of-range items kept and flagged instead of dropped (new behaviour).** One lands on Nov 30 2026, already past. Root cause: the carry-over keeps items that land outside the edition's days and marks them "check it". On a recurring club meeting that fills the schedule with 11 non-event items.
- **"early December 2026" in the description (old):** this is the gallery's own text, kept by the past-tense rule.
- **Refusal counts undercount the 403s, 2 of 4 (old).** Root cause: summary.refused counts only the seed host.

---

## 5. Main Street Fest (Grapevine): event 177 (pk 415), job 6603. D1 A2 P0 S0 T1 = 4/10 (round 3: 4, round 2: 3, round 1: 4)

**What was built**
- **Dates:** Fri May 14 2027 00:00 to Sun May 16 2027 23:59, America/Chicago (the prospect's dates, which match the official next edition). No hours, although the official site gives Fri and Sat 11 AM-11 PM and Sun 11 AM-6 PM. D1.
- **Address:** "Historic Main Street District, Grapevine, TX". Pin 32.934684,-97.078343, about 0.54 km from truth (same as round 3). A2.
- **Places: 0** (round 3: 1, the district, pinned). Truth: about 30 (stages, gates, parking codes). P0.
- **Schedule:** 0 items. Truth: 18 sets (2026). S0.
- **Details:**
  - The description: "Grapevine's three-day spring festival across downtown blocks of Historic Main Street, with stages, craft beer and rides…". It is right but thin.
  - **The About is empty** (round 3 named the organizer). The FAQ is empty.
  - Links point to the 403 site. T1.
  - No notes leak.

**Import facts (job 6603)**
- **Up-front line:** "Couldn't read grapevinetexasusa.com: it refuses automated readers (HTTP 403); built from the prospect's details only." It appears on the job (unread, summary, timeline, log) and on the console overview.
- **Pages:** 2, both HTTP 403: /main-street-fest and /event/43rd-annual-main-street-fest/42558/. summary: blocked [grapevinetexasusa.com], refused {403: 2}.
- No alternate was tried. fell_back_to_prospect true. 0 files.
- **AI:** $0.0011, all calls on claude-haiku-5-5: extract 6,771 / 1,821 $0.0010; colours $0.0001. Duration 9.1 s.

**Improved vs round 3**
- The block is said up front.

**Still off, with root cause**
- **Thinner than round 3: no place and an empty About (NEW, no score change).** Root cause: unclear. It is Haiku variance on the same prospect input, and nothing makes the fallback always turn the prospect's venue into a place or carry the organizer.
- **No hours, places, schedule or FAQ (old).** Root cause: grapevinetexasusa.com refuses automated readers, and the event's facts live only there. No alternate exists for the CVB-run festival.
- **The 403 URL as the attendee link (old).** Root cause: as for 411.

---

## 6. Grapevine wine trails: event 179 (pk 416), job 6606. D1 A1 P0 S1 T1 = 4/10 (round 3: 4, round 2: 4, round 1: 4): NOW THE RIGHT EVENT

**What was built**
- **Name:** "Grapevine Wine Trails (Valentine, Spring, HalloWine)", the prospect's name. Round 3 had "HalloWine Trail 2027" from one winery's site.
- **Dates:** Sat Apr 10 2027 00:00-23:59, America/Chicago (the prospect's date, which is the Spring trail's day). The job: "Set the end to Saturday, April 10, 2027".
  - No hours. Truth: 11 AM-6 PM, the Blessing at 10:20 and passport pickup 11-4.
  - Round 3's 11-6 came by coincidence from the HalloWine trail. D1, as in round 2.
- **Address:** "Main Street, Grapevine, Texas". Pin 32.928364,-97.078386, the Main Street geocode centroid (the same point as round 2).
  - It is **1.24 km south of truth** and 0.46 km south of Peace Plaza.
  - A1 (round 3: 0.23 km, from the wrong winery's Places match).
- **Places:** 1, "Winery tasting rooms along Main Street" (Venue), with the same address as the event and **no pin**. Its description says the winery names and addresses are "not given in the sources".
  - The log says "Could not geocode location 'Winery tasting rooms along Main Street'".
  - Count: 1 built, 1 real-ish aggregate (of 11: 9 tasting rooms, Peace Plaza and Liberty Park Plaza), 0 junk, 1 unpinned. P0.
- **Schedule:** 1 item, "Spring Wine Trail", Sat Apr 10 2027 00:00, linked to the tasting-rooms place.
  - It says "Time to be confirmed (the website gives only the day)". **The website was not read**, so the attribution is wrong.
  - S1, as in round 2: partial, the right day.
- **Details:**
  - The description covers the three seasonal trails, walking between tasting rooms, and "The next Spring Wine Trail is on Saturday, April 10, 2027." The About is similar.
  - The FAQ is empty. The organizer is not named. Links point to the 403 seed article. T1.
  - No notes leak. Nothing was invented from notes: the one item is the prospect's own date.

**Import facts (job 6606)**
- **Up-front line:** "Couldn't read grapevinetexasusa.com: it refuses automated readers (HTTP 403); built from the prospect's details only. Not used: grapevinespringswinery.com (it doesn't name Grapevine wine trails (Valentine, Spring, HalloWine)); landonwinery.com (it doesn't name …); crosstimberswinery.squarespace.com (it gave nothing to read)."
  - It appears on the job (unread, summary) and the console overview.
  - The timeline step and the task.ingest.unread log line are cut at about 200-250 characters.
- **Pages: 22 entries, 0 used** ("Read 0 of 22 pages"; round 3: 8).
  - HTTP 403 ×2 on grapevinetexasusa.com: the seed article and /event/35th-annual-spring-wine-trail…/42559/.
  - **grapevinespringswinery.com: 6 pages fetched** (HTTP 200, 89-108 KB: /, /venue-rental-1, /events, and the 2026 HalloWine, 2026 Valentine and 2025 HalloWine pages), then rejected.
  - **landonwinery.com: 6 pages** (/, /faq/, /locations/, and the McKinney, Greenville and Wylie location pages), plus its tribe events feed (373,116 B, 2.3 s) and an eventbrite note, then rejected.
  - crosstimberswinery.squarespace.com: robots ×2 and an SSL hostname mismatch.
  - summary: used 0, blocked [grapevinetexasusa.com], refused {403: 2}, **robots 0 while 2 were robots refusals**.
  - fell_back_to_prospect true.
- **AI:** $0.0015, all calls on claude-haiku-5-5: extract 6,799 / 2,483 $0.0014; colours 1,095 / 148 $0.0001. Duration 28.5 s. Google: 2 geocodes.

**Improved vs round 3**
- **The right event, with the right name.** The alternates were checked and rejected, each with its reason on the job.
- The site's failure is said up front.
- S 0 → 1 and T 0 → 1: the content is about the wine trails, not another trail's price and tickets.

**Still off, with root cause**
- **The event pin is back on the Main Street centroid, 1.24 km off (A 2 → 1; NEW vs round 3, same as round 2).** Round 3's good pin came from the wrong winery.
  - Root cause: the fallback geocodes "Main Street, Grapevine" to the street's midpoint. With no pinned place, the reconciliation has nothing to pull it toward the trail's end of Main Street.
  - The 700 S Main / Peace Plaza addresses are on the official site only.
- **The only place is unpinned (old: round 3's place was unpinned too).** Root cause: as for 411, the venue-pin fallback isn't applied to a place with the event's own address. Unclear whether the fallback path skips it or "tasting rooms" (plural) reads as a spread amenity.
- **Alternate candidates are crawled in full before the name check (fix 1 partly met; worse than round 3: 22 fetches vs 8).** Root cause: the candidate's pages are fetched like a site crawl (6 pages each, plus a 373 KB feed), and the "names the event" test runs after them. It should test the candidate's landing page first.
- **Robots refusals not counted in summary.robots (old).** Root cause: as for 414, the summary counts only the seed host.
- **"the website gives only the day" on a fallback item (new wording, minor).** Root cause: the fallback reuses the site-read note text.
- **No tasting rooms, check-ins, Blessing or hours (old).** Root cause: the official site blocks automated readers, and the wineries' own sites don't name the trail.

---

## 7. Grapevine Christmas Capital of Texas season: event 180 (pk 417), job 6614. D1 A2 P0 S0 T1 = 4/10 (round 3: 4, round 2: 4, round 1: 5)

**What was built**
- **Dates:** Mon Nov 22 2027 00:00-23:59, America/Chicago: **still one day**. Truth: a season from Nov 22 2027 to early January. The prospect still has no end. D1.
- **Address:** "Historic Main Street, Grapevine, Texas". Pin 32.935583,-97.078393, about 0.44 km from truth. A2.
- **Places:** 2.
  - "Historic Main Street", pinned at the event pin.
  - "Palace Theatre", address "Grapevine, Texas", **no pin**. Round 3 had a city-level pin that happened to land nearby. The log says "Could not geocode location 'Palace Theatre'".
  - Count: 2 built, 2 real (of about 25), 0 junk, 1 unpinned. P0.
- **Schedule: 0 items**, and the job found 0 (round 3: 3 found, 0 created). Truth: 212 North Pole Express departures, and the Parade on Dec 2 2027. S0.
- **Details:**
  - The description names the Carol of Lights, the Parade of Lights, Hometown Christmas, Main Street, the Palace Theatre and "several weeks".
  - The About opens "Events named in the sources include…", which is internal wording.
  - The organizer is not named (round 3 had it). The FAQ is empty. T1.
  - No notes leak.

**Import facts (job 6614)**
- **Up-front line:** "Couldn't read grapevinetexasusa.com: it refuses automated readers (HTTP 403); built from the prospect's details only. Not used: grapevinemain.com (it gave nothing to read); palace-theatre.com (it gave nothing to read)." It appears on the job and the console overview.
- **Pages: 8, all HTTP 403**:
  - the seed /christmas-capital-of-texas/
  - **/event/a-christmas-story-(1983)/42080/**, the sitemap pick of a film screening (old)
  - grapevinemain.com: the utm URL and the root
  - palace-theatre.com: http www and https
  - summary: refused {403: 2} while 6 were 403
  - fell_back_to_prospect true
- **AI:** $0.0015, all calls on claude-haiku-5-5: extract 6,803 / 2,473 $0.0014; colours 1,066 / 142 $0.0001. Duration 13.1 s. No Google place lookups appear on the timeline.

**Improved vs round 3**
- The block, and both rejected alternates, are said up front.

**Still off, with root cause**
- **The season is one day (old; fix 3's "ends on its last item's day" can't apply).** Root cause: there are no items, the prospect has no end and no source gives one. The end rule then falls back to the start day. A season-type prospect with no end needs its own default or an explicit "end unknown" state.
- **The Palace Theatre lost its pin (NEW vs round 3's lucky city-level pin).** Its address is only the city, so the first pass rejects it (correctly). The second-pass name search inside the footprint should find a distinctive name like this on Main Street, but no Places call appears on the timeline. Root cause: unclear. Either the second pass doesn't run in the fallback path, or the footprint is too small around a street-level event pin.
- **The organizer is missing, with internal "sources" wording in the About (NEW / old).** Root cause: as for 415 and 411.
- **An unrelated sitemap /event/ page is queued (old).** Root cause: the sitemap search matches "Christmas" in a film title.
- **No events, parade, train or parking (old).** Root cause: the CVB site blocks automated readers, and the alternates are 403 too.

---

## The six round-3 fixes, as seen in group C

| fix | result in group C |
|---|---|
| 1. Right event or say so | **Mostly works.** <br>• The up-front "Couldn't read <host>: <reason>; built from …" line is on all 5 events whose site couldn't be read (411, 414, 415, 416, 417): in jobs(job_id).unread, the summary's first sentence, a timeline step, the task.ingest.unread log and the console overview banner. <br>• **Not in show_event_overview's MCP output** (checked on 173). <br>• The log and timeline copies of long lines are cut (416). <br>• The prospect's name is kept everywhere (414, 416). <br>• Rejected alternates are noted with reasons (414, 416, 417). <br>• **416 is the right event again.** <br>• **414 still built from granburyart.org**: the mention test passed on another organization's site, and its own pages were crawled. <br>• Rejected candidates are crawled in full before the test (416: 13 pages and a feed). |
| 2. Pins | **Better on the read sites, worse on the fallbacks.** <br>• Denton: 0 places off the grounds (round 3: 4 at 1.3-2.2 km). Venue-address places take the venue pin. <br>• Spread amenities get no pin by design (413 food, info and restrooms; 412 parking). <br>• A promoted place keeps its pin (414). <br>• But **venue-address places in fallback imports are left unpinned** (411 West Main Street, 416 tasting rooms). <br>• Denton's gates with a street-only address are unpinned. <br>• 417's Palace Theatre wasn't found by the second pass. <br>• 416's event pin is back on the street centroid (1.24 km). <br>• The other event pins are 0.08-0.54 km. |
| 3. Dates and date text | **Works on Denton:** <br>• 2026 facts keep 2026 ("In 2026 it moved…", "2026 fairgrounds map", "2026 vendor list"). <br>• The name has no year, and the FAQ hours are on the 2027 days. <br>• The carried-over label is on items only. <br>• 414 keeps the gallery's "early December 2026" (another event's text). <br>• **417 is still one day**: there are no items to end the season on. |
| 4. Schedules | **Denton 20 → 106**, all 6 stages, per-stage counts matching truth (UNT +5). No schedule_retry was recorded: the main extraction returned it (output 10.6K → 25.9K tokens). <br>• 412's items are relinked to the grounds. <br>• 414's out-of-range items are kept and flagged "check it" (12), one of them already past. <br>• No AM/PM misreads seen; Denton's Sunday 10:00/10:30 sets before the 11:00 opening were left as they are. <br>• 417: 0 found, and nothing to retry from. |
| 5. Files and images | • "Accessible fairgrounds" is gone ✓. <br>• **The Brave Combo artist photo is still read as a schedule image.** <br>• The 2025 /events/festival-at-a-glance/ file is still read (no year in its URL). <br>• The 2026 map in a /documents/2025/ folder is rightly kept. |
| 6. Crawl | • not_read = ["prekindle.com"] (413), and an eventbrite note (416) ✓. <br>• Denton's low-value pages are unchanged from round 3 (blog and 3 posts, volunteers, vendor application, contact, sponsors, 2 gallery pages, page_id=56). <br>• 417 still queues a film page from the sitemap. <br>• No paused editions in group C. |
| Notes kept out | **Pass on all 7.** I checked the name, description, About, FAQ, other context fields, links, each place's text and the item text: no staff, prospect, sales or "Attnd records" wording. <br>• Nothing was invented from notes. The fallback events have 0 items except 416's one "Spring Wine Trail" on the prospect's own date. <br>• Leftover internal "in the sources" wording on 5 events (411, 412, 413, 416, 417). This is not notes, but it reads like them. |

---

## Summary

| event | D | A | P | S | T | total | round-3 total | round-2 total | round-1 total |
|---|---|---|---|---|---|---|---|---|---|
| West Main Arts Festival (173, pk 411) | 2 | 2 | 1 | 2 | 1 | 8 | 8 | 7 | 6 |
| South Street Art Festival (176, pk 412) | 2 | 2 | 2 | 2* | 2 | 10 | 10 | 10 | 10 |
| Denton Arts & Jazz Festival (181, pk 413) | 2 | 2 | 1 | 2 | 2 | 9 | 7 | 8 | 8 |
| Harvest Moon Festival of the Arts (178, pk 414) | 1 | 0 | 0 | 0 | 0 | 1 | 1 | 8 | 5 |
| Main Street Fest (177, pk 415) | 1 | 2 | 0 | 0 | 1 | 4 | 4 | 3 | 4 |
| Grapevine wine trails (179, pk 416) | 1 | 1 | 0 | 1 | 1 | 4 | 4 | 4 | 4 |
| Grapevine Christmas Capital (180, pk 417) | 1 | 2 | 0 | 0 | 1 | 4 | 4 | 4 | 5 |
| **Group C** | **10** (r3 11) | **11** (12) | **4** (4) | **7** (5) | **8** (6) | **40/70** | **38/70** | **44/70** | **42/70** |

\* Provisional, as in rounds 1-3: the TBA slots come from the 2027 /music page, which truth doesn't check.

Against round 3: up on 1 event (Denton +2), the same on 6. Under the same totals, 416 moved from the wrong event to the right one (D −1, A −1, S +1, T +1). Websites read: 2 of 7 own sites (412, 413), 1 built from an alternate (414, the wrong event's content) and 4 fell back to the prospect (411, 415, 416, 417). Every fallback now says so up front.

### Failures

None. All 7 jobs ended ok and created an event. One still has another organization's content under the right name (414; see section 4).

### AI cost

Every AI call was claude-haiku-5-5. The 7 imports cost **$0.0561**: 411 $0.0012, 412 $0.0040, 413 $0.0408, 414 $0.0060, 415 $0.0011, 416 $0.0015, 417 $0.0015. Round 3 cost $0.0340, round 2 $0.0298 and round 1 about $0.054. Denton is 73% of the total: its extract output grew 2.4× and it made 9 detail-fill calls for 106 items.

### Still off after round 4 (ranked by events hurt)

**New regressions (worse than round 3)**
1. **Places at the event's own address or area left unpinned in fallback imports: 2 events worse (411 West Main Street lost its pin; 417 Palace Theatre lost its rough pin).** The same pattern hits 416's tasting-rooms place (unpinned in round 3 too) and Denton's 3 gates (new places). No score changed, but on 411 P1 now rests on one unpinned place.
   - Root cause: unclear. Either the "venue miss takes the venue pin" step and the second-pass name search don't run in the prospect-fallback path, or street and plural names ("West Main Street", "tasting rooms") are taken as spread amenities.
   - Gates with a street-only address ("North Carroll Blvd") fail both passes.
2. **Thinner fallback text: 2 events (415 lost its place and its About; 417 lost the organizer).** No score changed. Root cause: Haiku variance on the same prospect input. Nothing requires the fallback to keep the prospect's venue as a place and its organizer in the About.
3. **416's event pin is back on the Main Street centroid, 1.24 km off: 1 event (A 2 → 1).** This is a side effect of rightly rejecting the winery alternate. Round 3's 0.23 km pin came from that wrong page; round 2 had the same 1.2 km pin. Root cause: the fallback geocodes a bare street name to its midpoint, and with no pinned place nothing reconciles it.
4. **More fetches on rejected alternates: 1 event (416: 22 fetches vs 8, including a 373 KB feed).** No score change. Root cause: each candidate site is crawled like a source (about 6 pages each) before the "names the event" test.

**Old issues still open**
1. **The official site is blocked or dead, so the import falls back to the prospect, with no hours, places, schedule or FAQ: 4 events (411, 415, 416, 417)**, and in substance 414. It is now said up front.
   - Root cause: grapevinetexasusa.com refuses automated readers, and createarlington.com's seed is a 404.
   - The good third-party sources (city and downtown pages, TheCraftMap, EntryThingy, the official trail and parade pages) aren't searched or aren't reachable.
2. **Internal "in the sources" or "sources say" wording in attendee text: 5 events (411, 412, 413, 416, 417).** Root cause: the extraction and fallback prompts don't forbid talk about sources in place descriptions, About and accessibility.
3. **The up-front "couldn't read" line is missing from show_event_overview's MCP output: 5 events (checked on 173; it is on the console overview).** Root cause: the MCP overview component doesn't render the job's unread warning.
4. **Dead or blocked URLs as attendee links: 4 events (411 404; 415, 416, 417 403).** Root cause: the fallback writes the prospect's URL into Links and place websites without checking the status it got in the same job.
5. **Refusal counts undercount: 3 events (414 refused 2 of 4; 417 2 of 6; 416 robots 0 of 2).** Root cause: summary.refused, blocked and robots count only the seed host's responses.
6. **Crawl waste: 3 events.** Denton's blog, volunteers, vendor-application, contact, sponsors and gallery pages are unchanged. 414 crawled 4 alternate pages and a .docx. 417's sitemap picked a film page. Root cause: the low-value slug list or the cap of 3 doesn't cover these. Alternates are crawled as sites. The sitemap match is a loose keyword match.
7. **Another organization's content from an alternate that only mentions the event: 1 event (414, 1/10; round 2 was 8).** This hurts one event but by the most. Root cause: fix 1's test proves a mention of the name with a date or year within 600 characters, not that the page is about the event. The extraction then builds the alternate site's main subject. The test should also need the event to be the page's subject (title or H1). Only that page should be read, and facts not about the event dropped.
8. **A season squashed to one day: 1 event (417).** Root cause: with no items, no prospect end and no source span, the end defaults to the start day. Fix 3's last-item rule needs items to work.
9. **Denton places 17 of about 30, with 11 stacked on the venue point: 1 event (413, P1).** The buildings, DFF booths, Police and Vendor Parking are missing. Root cause: the map's building labels aren't extracted (unclear why), and no source gives per-place coordinates.
10. **Files: an artist photo read as a schedule image, and the 2025 at-a-glance file still read: 1 event (413).** Root cause: the image filter looks at the name only. The old file has no year in its URL.
11. **Minor, 1 event each:**
    - 413: sets before the stated opening (Fri 2:00/2:30, Sun 10:00/10:30), and the Lab Band block merged into one item.
    - 412: 3 PM vs 4 PM Friday opening, the organizer not named, an unverified "since 2013".
    - 414: 12 out-of-range club meetings kept and flagged instead of dropped, one already past.
    - 416: a fallback item that says "the website gives only the day".
    - 416: long unread lines cut in the log and timeline.
