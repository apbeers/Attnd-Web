# Round 2, group C: event creator scores (DEV, develop 166bbd0, Dec 4 2026)

Scored against truth-C.md, rubric.md and the prospects' dates, the same way as round-1-C.md so the rounds compare. Everything was read from the dev console (read_page) and the jobs tool; nothing was changed. The `event_data` MCP tool asked for in round 1 is not on dev yet (ToolSearch found no such tool), so this took about 45 page reads. Distances are approximate, worked out from lat/lng.

Prospect dates (list_prospects, after the round-2 imports): 411 Sep 18-19 2027 · 412 none · 413 Sep 10-12 2027 · 414 Oct 22-24 2027 · 415 May 14-16 2027 · 416 Apr 10 2027 · 417 Nov 22 2027 (no end). **No import changed a prospect's dates** (the same as round 1). South Street's prospect still has no dates although the import used the site's own Apr 9-11 2027.

New test events: 411 → 132, 412 → 134, 413 → 139, 414 → 135, 415 → 136, 416 → 137, 417 → 138.

---

## 1. West Main Arts Festival: event 132 (pk 411), job 5596. D1 A2 P1 S2 T1 = 7/10 (round 1: 6)

**What was built**
- Dates: Sat Sep 18 2027 00:00 to **Sun Sep 19 2027 00:00**, America/Chicago. The prospect says Sep 18-19. The end is now set, but at midnight at the start of the prospect's last day, so the event as built covers Saturday only, while its own About says "Saturday, September 18 to Sunday, September 19". The start is a 00:00 placeholder (no hours known; truth has noon-6 PM for 2026, from city pages the importer never sees). Truth: a one-day Saturday event, next edition not announced.
- Address: "West Main St, downtown Arlington". Event pin 32.736955,-97.116122, about 0.65 km west of truth (32.7366,-97.1093), still on W Main St.
- Places: 2 built, both stacked on one pin, 32.736963,-97.108534, about 0.08 km from truth (by City Hall / Levitt).
  - "West Main Street festival area" (Venue), "Artist booths" (Vendor, 70+ booths).
  - Count: 2 built, 2 real (areas), 0 junk, 0 outside the area, 0 unpinned. Truth: about 3 stages (unnamed except the 2026 Hispanic Heritage stage), no map. No stage built.
- Schedule: 0 items. Truth has no timed schedule.
- Details: short, correct description ("one-day arts festival", 70+ booths, three stages, "Organized by Create Arlington"; now Create Texas). No FAQ: nothing on free admission, all ages, lawn chairs, pets. The About reads like staff notes: "Attnd's records list the 2027 edition as ... according to the staff notes". Nothing stale; the Vibe Fest trap was avoided.

**Import facts (job 5596)**: fell back to the prospect's details. Fetch block, 7 tries: the seed `createarlington.com/west-main-arts-festival` in 4 variants (https/http, www/bare) all **HTTP 404**; the site root (3 variants) **HTTP 200, 127,875 bytes, not used: "site root: doesn't mention the event"**. Followed hop: none. fell_back_to_prospect: true. 0 files. AI $0.0016 on claude-haiku-5-5 (extract 6,865 in / 2,749 out; colours), 16.9 s. Google: 1 geocode, 2 places_text. No warnings. Log: 2 push lines (old event 114 and new 132) instead of a flood.

**Improved vs round 1**
- The job now says why it fell back (404 on every seed variant; the root is live but about another festival) and tried the root and the http/www variants before falling back. Rejecting the root because it doesn't mention the event is right: it promotes Create Epic Vibe Fest in Grand Prairie.
- Place pin fixed: round 1 put the area 10 km away in Grand Prairie; now it sits on W Main St by City Hall.
- An end time is set (round 1 had none), though at the wrong hour (below).

**Still off, with likely root cause**
- End at 00:00 on the last day, so the event covers one day of the prospect's two. Root cause: the fallback extraction returns a date-only end ("2027-09-19" → 00:00), and the new end alignment only fires when the end is missing or on another day. A midnight end on the right day passes the check, so the "else 23:59 local" rule never runs. Harvest Moon, the wine trails and Christmas, where the AI gave no end, did get 23:59.
- No stages and no free/all-ages/lawn-chair facts. Root cause: the seed URL is dead and the only sources that carry them (arlingtontx.gov news and calendar, downtownarlington.org) are not prospect URLs and are not searched for. The follow-hop only leaves a page that was read, and nothing here was read.
- Prospect and staff wording in the attendee About. Root cause: the fallback prompt feeds the prospect's notes as source text and the AI quotes them as "Attnd's records" and "staff notes" in a field the apps answer from.
- Event pin 0.65 km from the place pins and not reconciled with them (harmless here).

---

## 2. South Street Art Festival: event 134 (pk 412), job 5598. D2 A2 P2 S2* T2 = 10/10 (round 1: 10)

**What was built**
- Dates: Fri Apr 9 2027 15:00 to Sun Apr 11 2027 17:00, America/Chicago, named "13th Annual". The prospect has no dates, so these are the site's own next-edition dates (they match TheCraftMap's Apr 9-11 2027). Daily hours are in the new FAQ "opening hours" answer and the grounds' hours: Fri 15:00-20:00 "(Site says the festival opens to the public at 4pm on Day 1)", Sat 11-20, Sun 11-17. The event start is 3 PM while the site says the public opening is 4 PM: a small conflict, now visible in the text.
- Address: "300-500 block East South Street, Arlington, TX 76010", pin 32.734796,-97.103583, about 0.1 km from truth.
- Places: 2 built.
  - "South Street Art Festival grounds" at the event pin (real; 8 items).
  - "Downtown Arlington free parking" (new), a generic area at 32.736664,-97.107451, about 0.45 km from the grounds: plausible, not a named lot.
  - Count: 2 built, 1 real named (+1 generic parking area), 0 junk, 0 outside the area. Truth count: 1.
- Schedule: 8 items, Apr 9-11 2027, all "Live music (TBA)" slots from the site's /music page, linked to the grounds. Same as round 1; still **provisional** (not checked against /music).
- Details: current and correct: free, up to 100 artists in 14 categories, free street and garage parking, lawn chairs, no coolers, leashed dogs. One garbled About line: "The festival ran 2013-2025 under the previous name listing on the website." The organizer (Moya Art Events) is not named.

**Import facts (job 5598)**: read the website: 7 pages, all HTTP 200 and used (/ssaf 124 KB, /festival-info, /music, /artists, /food, /sponsors, /contact-us), 0 files, no follow, no fallback. AI $0.0038 on claude-haiku-5-5 (extract 9,212 in / 5,423 out; colours), 24.8 s. Google: 1 geocode. No warnings. 2 push lines (one shows "in 12662 ms").

**Improved vs round 1**: a parking place; hours now in a structured FAQ answer; clean log. Score unchanged at the top.

**Still off**
- The prospect still has no dates although the site gives Apr 9-11 2027. Root cause: the "site announces a future edition → update the prospect" rule only runs when the prospect has dates that differ, not when it has none.
- The 3 PM vs 4 PM Friday opening. Root cause: the extraction keeps the earliest time for the event start (likely an artist or set-up time) and puts the public time in a note.

---

## 3. Denton Arts & Jazz Festival: event 139 (pk 413), job 5601. D2 A2 P2 S1 T1 = 8/10 (round 1: 8)

**What was built**
- Name: **"Denton Arts & Jazz Festival 2026"**: the source year is in the name of an event dated 2027.
- Dates: Fri Sep 10 2027 15:00 to Sun Sep 12 2027 21:00, America/Chicago. These are the prospect's dates (no 2027 date announced), with the 2026 hours (Fri 3-11, Sat 10-11, Sun 11-9). The job says it moved the event and schedule +364 days and marked the schedule as carried over. But the new FAQ "opening hours" answer still says **"Friday, September 11 ... Saturday, September 12 ... Sunday, September 13"**: the 2026 dates, which in 2027 fall on Sat-Mon.
- Address: "North Texas Fairgrounds, 2217 North Carroll Blvd, Denton, TX 76201", pin 33.234071,-97.13824, about 0.3 km from truth. The old Quakertown Park venue is not used.
- Places: **20 built** (round 1: 12).
  - Stages: Main Stage (Jazz Stage merged into it, "also labeled Jazz Stage on the website"), Courtyard, River ("also listed as Roving River Stage"), UNT Showcase ("called UNT Stage on the map"), Festival.
  - Areas: Food Court, Beer & Wine Booths (the DFF booths), Children's Art Tent, Kid Zone, Indoor Fine Arts (Exhibit Hall / Carol Short area), Indoor Crafts, Outdoor Crafts.
  - Services: Information Booths (Lost Children site noted), First Aid (cooling stations noted), Restrooms.
  - Gates: North, South, Front. Parking: Vendor Parking, Public Parking (#7) (from the 2026 fairgrounds overview map; truth's At-a-Glance map shows no public lot, so unverified).
  - Missing: Fair Hall, Rodeo Arena, Livestock Barn, the Exhibit Hall stage area as a stage, separate cooling stations, police, INFO; the 4 DFF booths are one place.
  - Pins: **16 stacked on the event pin** (every place whose address is the fairgrounds), **4 at 33.227987,-97.136875** (North, South, Front Gate and Public Parking #7, address "North Carroll Blvd, Denton"): the street's geocode centre about 0.7 km south of the event pin, at or just past the south edge of the grounds. The "North Gate" therefore sits at the south end.
  - Count: 20 built, about 19-20 real (about 65% of about 30), 0 junk, 0 at another venue, 4 at the street centroid (borderline), 0 unpinned. Truth count: about 30.
- Schedule: **36 items** (round 1: 119), Sep 10-12 2027, every one linked to a stage, every one described "From the 2026 schedule; the 2027 lineup isn't out yet." No end times.
  - Per stage vs the 2026 PDF: Main 20/20 (complete), Festival 6/27, Courtyard 4/18, River 3/19, UNT Showcase 2/14, Exhibit Hall (as "Indoor Fine Arts") 1/3. About 36/101 = 36%.
  - Truth examples: Tom Braxton & Lin Rountree Fri 9 PM Main **yes**; Denton Community Band Sat 10 AM Festival **missing**; Trinity River Jazz Kings Sun 2 PM River **missing**; One O'Clock Lab Band Fri 9 PM UNT **missing**.
  - Two sets still start before the 3 PM event start (U-Tubes Fri 2:00, Mark Harper Fri 2:30). "Ron Fink" is spelled right.
- Details: description current about the venue move, with "(From the 2026 schedule; the 2027 lineup isn't out yet.)". FAQ: free, service dogs only, no coolers in the jazz area, accessible grounds. Amenities, policies (Lost Children site), getting there (the 3 gates, vendor and public parking, the 2024 DCTA shuttle labelled as 2024 and unconfirmed). The About notes the Celebration Stage was not held in 2026. Missing: the hotel list and the PreKindle paid-area nuance. Stale: the name and the FAQ dates (above).

**Import facts (job 5601)**: read the website, no fallback, no follow. 47 fetches: 38 used (32 HTML pages, 3 PDFs: 2026 At-a-Glance 4 pages, Fairgrounds Overview Map 1 page, fairgrounds-map-2026 1 page; 3 images), 7 × HTTP 404 (5 /volunteers/ sub-pages, DentonJazzFestLocation.pdf, the tribe events REST feed), 2 not used (/events/festival-at-a-glance/ now serves a 2.8 MB **application/pdf** and was skipped as "not a web page"; `?ical=1` "feed: no events"). The 3 images are 2017 photos (crowd.jpg, bands17.jpg, bands24.jpg) classed as "a schedule / lineup / map image". Low-value pages still read and used: 4 blog posts, /donate/, newsletter, videos, the vendor application, the contact-form confirmation, /events/press-release/ (same size as /events/), 2 gallery pagination pages. AI **$0.0179** on claude-haiku-5-5 (extract 82,252 in / 19,162 out $0.0172; detail fill $0.0006 "Added details for 2 places"; colours), **97.6 s** (round 1: $0.0425, 200 s). Google: 3 geocodes, 0 places_text. "Found 20 locations and 37 schedule items" but 36 were created. Log: 2 push lines, no warnings.

**Improved vs round 1**
- Places: 12 → 20, now with the 3 gates, first aid, restrooms, info, beer and wine, kid areas and parking from the map; Jazz Stage / Main Stage deduped (round 1 had both).
- Pins: no place snaps to the old Quakertown Park venue or to downtown businesses any more (round 1: all 12 were 1.5-2.4 km off). The new distance gate and the "use the event pin when there is no own address" path both work.
- Carried-over lineup is marked on every item and in the description, as asked.
- Cost and time more than halved; the log is readable.

**Still off, with likely root cause**
- **Schedule 119 → 36 (NEW regression).** Only the Main Stage is complete. Its 20 sets are also on the HTML /stages/jazz-stage/ page; the other stages have only a handful each, consistent with the items coming from the HTML stage pages and not from the PDF grid. Likely root cause (unclear which):
  - (a) The PDF text no longer reaches the model in full: the source list now carries about 10 low-value pages ranked as visitor pages (blog, donate, newsletter, videos, vendor application, contact confirmation) plus 3 photos, so the 200K source cut, or the new way PDFs and images are attached as files (input grew 64K → 82K tokens), squeezes out most of the 4-page At-a-Glance grid.
  - (b) Haiku transcribes only part of a dense 6-stage grid when the PDF arrives as page images.
  - Either way, nothing compares the item count with the source (a 70% drop from the last import passed silently).
- **Derived text not shifted with the dates (NEW).** The FAQ "opening hours" answer generated from the extracted daily hours keeps the source edition's dates (Sep 11-13), and the name keeps "2026". Root cause: the hours FAQ and the name are written from the extraction before `align_job_dates` shifts the event +364 days, and the shift only moves start/end times, not text.
- **Stacked pins.** 16 places on one point and 4 gates and parking on a street centroid: places that have only the venue's address, or only a street name, get the venue or street geocode. The map PDFs place them (north/south gate, west-side vendor parking) but no position is taken from the map. Root cause: the "search by name" retry for places without their own address is not reaching these. 0 places_text calls were made, so the code took the event pin, and a street-only address ("North Carroll Blvd, Denton") is accepted as a pin within the new gate.
- Missing buildings (Fair Hall, Rodeo Arena, Livestock Barn) though the map PDFs name them; the extraction uses them only as "near X" landmarks in descriptions.
- A page URL that now serves a PDF (/events/festival-at-a-glance/) is dropped instead of handed to the PDF reader. Root cause: the content-type check rejects non-HTML on page URLs. Low impact here (the 2026 PDF was read by its own link).
- 2017 photos classed as schedule images: the image filter keys on generic words or paths, not on content.
- Two Friday sets before the event start: the event start comes from the "hours" and not from the earliest item (old).

---

## 4. Harvest Moon Festival of the Arts: event 135 (pk 414), job 5606. D2 A2 P1 S2 T1 = 8/10 (round 1: 5)

**What was built**
- Dates: Fri Oct 22 2027 00:00 to **Sun Oct 24 2027 23:59**, America/Chicago. The prospect says Oct 22-24 2027; the job says it set the dates from the prospect. No hours, and none are published for 2026. Truth notes Friday is artist load-in (public likely Sat-Sun), but that is the prospect's choice; the rubric takes the prospect's dates. The 2017 Oct 21-22 dates are not used.
- Address: "Granbury's historic square, Granbury". **Event pin now set**: 32.44248,-97.786991 (Places match "201 E Pearl St"), about 0.7 km east of the courthouse centre (truth 32.4420,-97.7942).
- Places: 1, "Granbury's historic square" (Venue), real, but **now with no pin** (round 1: pinned at the same 32.44248,-97.786991). Langdon Grounds, food booths and kids booths missing. Count: 1 built, 1 real, 0 junk, 0 outside the area, **1 unpinned**. Truth count: 3-5.
- Schedule: 0 items. Truth has none.
- Details: thin but honest: organizer HGMA, late October, the next-edition dates in the description. About: "Current dates are not confirmed by the sources beyond the Attnd record listed above" (internal wording). The only link is the 2017 Visit Granbury article. No artist count, admission or parking.

**Import facts (job 5606)**: fell back. Fetch block: **13 × HTTP 403** on visitgranbury.com in 8-131 ms: the seed blog post (4 variants), the root (4 variants), and 6 unrelated /event/ pages (a bird walk, a 5K, Christmas shows, apparently from the site's sitemap). No follow; granburysquare.com (the organizer page, which shows 2022) was not tried. 0 files. AI $0.0014 on claude-haiku-5-5, 12.3 s. Google: 1 geocode, 1 places_text. No warnings.

**Improved vs round 1**
- The event has a pin (round 1: none, "Could not geocode"): the event pin now falls back to a Places match when the geocode fails.
- End time set at 23:59 on the prospect's end date.
- The job states the real cause: visitgranbury.com refuses the bot with 403 (round 1: an unexplained "no content").

**Still off, with likely root cause**
- The place lost its pin. Root cause: the Places match was promoted to the event pin, and the place, whose address equals the event's, was left unpinned rather than given the event pin it now has (the apps' fallback may cover it, but the console and pin count show "No pin").
- Thin content. Root cause: visitgranbury.com returns 403 to the AttndBot user agent (a block, not to be worked round). The prospect has no other URL and nothing searches for one (EntryThingy, TheCraftMap and the HGMA page carry the 2026 facts). The fallback cannot produce Langdon Grounds or the artist count.
- Wasted fetches on 6 unrelated sitemap /event/ pages. Root cause: sitemap URLs are not ranked by match with the event name (no cost here, since all were 403).

---

## 5. Main Street Fest (Grapevine): event 136 (pk 415), job 5608. D1 A1 P0 S0 T1 = 3/10 (round 1: 4)

**What was built**
- Dates: Fri May 14 2027 00:00 to **Sun May 16 2027 00:00**, America/Chicago. The prospect and the site both say May 14-16 2027. The end is at midnight at the start of Sunday, so Sunday is not covered. The official 2027 hours (Fri 11-11, Sat 11-11, Sun 11-6) are missing (the site is blocked).
- Address: "Historic Main Street District, Grapevine, TX". **Event pin 32.942594,-97.127092, about 4.6 km west of Main Street** (truth 32.9395,-97.0781). Round 1's pin was 0.5 km away. The log says: "Ignoring geocode for 'Historic Main Street District': 4.6 km from the event".
- Places: 1, "Historic Main Street District" (Venue), real area, **no pin**: its correct geocode was thrown away by the new distance gate because the event pin is the wrong one. Count: 1 built, 1 real, 0 junk, 0 outside the area, 1 unpinned. Truth count: about 30 (3 stages, carnival, KidZone, Craft Brew, 3 gates, F1-F4, P1-P5, A1-A2, rideshare, TEXRail).
- Schedule: 0 items. Truth: 18 timed sets on 3 stages (the 2026 lineup).
- Details: generic (stages, craft beer, rides). The About carries a prospect note: "Same partner as GrapeFest, the wine trails and the Christmas season." No tickets, parking, shuttle, service-animal rule or Magic Money Card.

**Import facts (job 5608)**: fell back. Fetch block: **13 × HTTP 403** on grapevinetexasusa.com (the deliberate block of the bot user agent): the seed /main-street-fest (4 variants), the root (4), and 6 /event/ pages (3 relevant: 43rd Main Street Fest, 35th Spring Wine Trail, 47th Parade of Lights; 3 not). No follow. 0 files. AI $0.0013 on claude-haiku-5-5, 12.0 s. Google: 1 geocode. Warning: the "Ignoring geocode" line above.

**Improved vs round 1**: the job shows the true cause (403 from the site, a deliberate block), and there is now 1 place. Everything else is the same or worse.

**Still off, with likely root cause**
- **Event pin 4.6 km off (NEW regression; A 2 → 1).** The event pin (32.9426,-97.1271) is the same 4.6 km-west point GrapeFest got in round 1. It is a bad Google result for "Historic Main Street District, Grapevine" (or a coordinate carried in from the prospect side; there is only 1 geocode call in the job, so the event pin may not come from Google at all: unclear). The new place gate then treats the event pin as truth and drops the correct place pin. Round 1 asked to sanity-check the event pin against the places' pins; the implementation runs the check the other way round. Root cause: no reverse check (when the event pin is far from its own venue place or from the city's centre, distrust the event pin, not the place).
- End at 00:00 on the last day. Same root cause as West Main: a date-only end on the right day passes the "missing or other day" check.
- No places, items, hours, prices or parking. Root cause: the grapevinetexasusa.com 403 (accepted as a deliberate block) leaves only the prospect fields. No other source was tried (the CVB Festivals & Events Guide PDF, if hosted elsewhere, or a search).
- A prospect note in attendee text. Root cause: the fallback prompt passes prospect notes as source text without marking them internal.

---

## 6. Grapevine wine trails: event 137 (pk 416), job 5612. D1 A1 P0 S1 T1 = 4/10 (round 1: 4)

**What was built**
- Name: "Grapevine Wine Trails (Valentine, Spring, HalloWine)". The description says the Spring Wine Trail is Sat Apr 10 2027.
- Dates: Sat Apr 10 2027 00:00 to **Apr 10 2027 23:59**, America/Chicago (the job: "Set the end to Saturday, April 10, 2027"). That matches the prospect and the official date. Missing (the site is blocked): the 11 AM-6 PM trail hours, the 10:20 AM Blessing, passport pickup 11-4.
- Address: "Main Street, Grapevine, Texas". **Event pin 32.928364,-97.078386**, the geocode centre of Main Street, about 1.2 km south of truth (32.9395,-97.0781) and south of every tasting room (620 S Main to 805 N Main). Round 1: city centroid, about 0.05 km.
- Places: 1, "Winery tasting rooms along Main Street", an aggregate, pinned 32.942912,-97.077346 (a Places match on N Main, about 0.4 km north of truth centre; plausible). It is 1.6 km from the event pin and nothing reconciled the two. None of the 9 tasting rooms or the 2 check-in points (Peace Plaza, Liberty Park Plaza) is built. Count: 1 built, 0 real named (1 aggregate), 0 junk, 0 outside the area, 0 unpinned. Truth count: 11.
- Schedule: 1 item, "Spring Wine Trail", Sat Apr 10 2027, "Time to be confirmed (the website gives only the day)", linked to the tasting-rooms place. The extraction found 3 items; the other 2 (likely Valentine Feb 2027 and HalloWine Oct 2027, outside the event's day) were dropped. No Blessing.
- Details: correct, current, thin: three trails, ticket holders walk between tasting rooms, organized by Visit Grapevine. Nothing on what a ticket includes, the check-ins, the shuttle or 21+.

**Import facts (job 5612)**: fell back. Fetch block: **13 × HTTP 403** on grapevinetexasusa.com (the seed article in 4 variants, the root in 4, the same 6 /event/ pages). No follow. grapevinewinerytrail.com (bot-checked) was not tried. 0 files. AI $0.0019 on claude-haiku-5-5, 16.1 s. Google: 1 geocode, 1 places_text. No warnings.

**Improved vs round 1**: the end time is set at 23:59; the trail day is an item, flagged "Time to be confirmed" and linked to a place (round 1: 0 items); the fetch cause is shown.

**Still off, with likely root cause**
- Event pin 1.2 km south (A stays 1, but for a new reason). Root cause: the fallback now writes a more specific address ("Main Street, Grapevine") whose geocode is the whole street's centre point. Route-level (GEOMETRIC_CENTER) results are accepted as an event pin, and the pin is not checked against the event's own place pin (1.6 km away) or the city centre.
- No tasting rooms, check-ins, hours or Blessing: the 403 block and fallback (old). Even with the site readable, Valentine and HalloWine sit behind a bot check on another site.
- Valentine and HalloWine items dropped silently. Root cause: items outside the event's days are discarded rather than kept in the description; it is acceptable that they are not on the schedule, but the description doesn't give their months either (round 1's did).

---

## 7. Grapevine Christmas Capital of Texas season: event 138 (pk 417), job 5614. D1 A1 P0 S1 T1 = 4/10 (round 1: 5)

**What was built**
- Dates: Mon Nov 22 2027 00:00 to **Mon Nov 22 2027 23:59**, America/Chicago (the job: "Set the end to Monday, November 22, 2027 (the next edition's last day)"). The prospect has no end date, so the season (Carol of Lights Nov 22 2027 to early Jan 2028) became a one-day event. Truth also notes the 2026 season is under way now (a prospect choice, as in round 1).
- Address: "Historic Main Street, Grapevine, Texas" (right). **Event pin 32.928364,-97.078386**, the same Main Street centre point as the wine trails, about 1.2 km south of truth and south of the closure zone (Northwest Hwy to Dallas Rd). Round 1: city centroid, about 0.05 km.
- Places: 2, both real and plausibly pinned.
  - "Historic Main Street" at 32.935583,-97.078393 (around 530 S Main), about 0.45 km from truth centre.
  - "Palace Theatre" with address "Grapevine, Texas", pinned at the city centroid 32.939452,-97.078668, about 0.05 km from 300 S Main by luck (round 1 had its real address from a Places match).
  - Count: 2 built, 2 real, 0 junk, 0 outside the area, 0 unpinned. Truth count: about 25 (8%).
- Schedule: 1 item, "Carol of Lights", Mon Nov 22 2027, "Time to be confirmed (the website gives only the day)", **now linked** to Historic Main Street. The Parade of Lights (Dec 2 2027), the drone show and the North Pole Express departures are missing; the Parade falls outside the one-day event.
- Details: correct, thin: Carol of Lights, Parade of Lights, Hometown Christmas, Palace Theatre, "over several weeks". No parking, closures, North Pole Express rules, ice rink or market hours.

**Import facts (job 5614)**: fell back. Fetch block: **13 × HTTP 403** on grapevinetexasusa.com (the seed /christmas-capital-of-texas/ in 4 variants, the root in 4, the same 6 /event/ pages, incl. 47th Parade of Lights). No follow. 0 files. AI $0.0019 on claude-haiku-5-5, 16.5 s. Google: 2 geocodes, 1 places_text. No warnings.

**Improved vs round 1**: the item is linked to its place and labelled "Time to be confirmed"; an end time exists; the fetch cause is shown.

**Still off, with likely root cause**
- **Event pin 1.2 km south (NEW regression; A 2 → 1).** Same root cause as the wine trails: a street-centre geocode is accepted for the event and not checked against the event's own "Historic Main Street" place, 0.8 km north.
- **A season squashed to one day (NEW form of an old miss).** Root cause: with no prospect end_date, the new end rule uses the start day as the "last day". It should leave a multi-week season open (or take the source's span) rather than invent a one-day end.
- Nearly all season content missing: the 403 block and fallback (old). Even readable, the calendar is a JS widget.
- Palace Theatre has no street address. Root cause: the fallback place has only the city as address, so the city geocode is accepted (right only by luck); the Places name search wasn't tried for it this time.

---

## Summary

| event | D | A | P | S | T | total | round-1 total |
|---|---|---|---|---|---|---|---|
| West Main Arts Festival (132, pk 411) | 1 | 2 | 1 | 2 | 1 | 7 | 6 |
| South Street Art Festival (134, pk 412) | 2 | 2 | 2 | 2* | 2 | 10 | 10 |
| Denton Arts & Jazz Festival (139, pk 413) | 2 | 2 | 2 | 1 | 1 | 8 | 8 |
| Harvest Moon Festival of the Arts (135, pk 414) | 2 | 2 | 1 | 2 | 1 | 8 | 5 |
| Main Street Fest (136, pk 415) | 1 | 1 | 0 | 0 | 1 | 3 | 4 |
| Grapevine wine trails (137, pk 416) | 1 | 1 | 0 | 1 | 1 | 4 | 4 |
| Grapevine Christmas Capital (138, pk 417) | 1 | 1 | 0 | 1 | 1 | 4 | 5 |
| **Group C** | **10** (9) | **11** (11) | **6** (3) | **9** (10) | **8** (9) | **44/70** | **42/70** |

\* Provisional, as in round 1: the TBA slots come from the 2027 /music page, which I didn't check.

Website read 2/7 (the same as round 1): the 3 Grapevine CVB events and Harvest Moon got HTTP 403 (13 tries each), West Main's seed is 404 and its live root is about another festival. Every AI call was claude-haiku-5-5; the 7 imports cost **$0.0298** (round 1: about $0.054), Denton $0.0179 of it.

### Remaining root causes in this group (ranked by events hurt)

**New regressions (introduced or exposed by the round-1 fixes)**
1. **Event pin from a street or area geocode, not reconciled with the places: 3 events (415: 4.6 km west, 416 and 417: 1.2 km south; A 2 → 1 on 415 and 417).**
   - The fallback now writes a more specific address ("Main Street, Grapevine"), and the street's centre point is accepted.
   - The new place gate trusts the event pin and drops a place that disagrees: 415's correct "Historic Main Street District" pin was discarded as "4.6 km from the event".
   - Round 1 asked for the opposite check: distrust an event pin that is far from its own venue place or from the city centre, and reject route-level geocodes for the event.
2. **End alignment incomplete: 3 events.**
   - A date-only end at 00:00 on the right day passes the "missing or other day" test, so 411 and 415 end at midnight before their last day.
   - With no prospect end_date, 417's 6-week season is ended on its start day.
   - Fix: treat a 00:00 end as missing and use 23:59 or the source's closing time; leave the end open (or take the source's span) when there is no end date.
3. **Denton schedule 119 → 36 items: 1 event (S 2 → 1).** Only stages whose sets also appear on HTML pages are complete; the PDF grid is mostly lost. Likely causes:
   - the source budget is now spent on blog, donate, newsletter and vendor pages and 3 2017 photos ranked as visitor pages; or
   - the PDFs now reach Haiku as files (page images) rather than text.
   Unclear which. Nothing flags a 70% drop.
4. **Text not shifted with the dates: 1 event (413, T 2 → 1).** The new "opening hours" FAQ keeps the source edition's dates (Sep 11-13), and the name keeps "2026". They are written before `align_job_dates` shifts the event.
5. **Place left unpinned when its pin is promoted to the event: 1 event (414).**

**Old issues still open**
1. **Website not read, so the import falls back to the prospect fields: 5 events (411, 414, 415, 416, 417).** This is now well diagnosed in the fetch block:
   - grapevinetexasusa.com and visitgranbury.com return 403 to AttndBot (a deliberate block, accepted);
   - West Main's seed is 404 and its root is about another festival.
   No other source is tried (city news pages, EntryThingy or TheCraftMap, the organizer's own page). Fallback means no hours, almost no places or items, and thin details. Sitemap /event/ URLs are queued without matching the event name.
2. **Places without their own address stack on one pin: 2 events (139: 16 on the event pin and 4 gates/parking on a street centroid, the North Gate at the south end; 132: 2 on one point).** The search-by-name retry isn't reached; map PDFs don't give positions.
3. **Prospect or staff notes quoted in attendee text on the fallback path: 3 events (411, 414, 415).** For example "staff notes", "Attnd record", "Same partner as GrapeFest".
4. **Minor:**
   - 413: a page URL serving a PDF is skipped; Friday sets start before the event start; buildings named on the map are not made places.
   - 412: the prospect is not given the site's dates; the event starts at 3 PM while the site gives a 4 PM public opening.
