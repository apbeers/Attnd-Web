# Round 3 (final), group A: scores for the 7 Fort Worth events (dev pk 397 to 403)

Scored 2026-12-04 against `truth-A.md` with `rubric.md`, read-only, after the round-2 fixes in develop **6d8cdb9**. Sources:
the dev console pages, `jobs(job_id)` (fetch block, timeline, AI calls, log lines) and `list_prospects`. There is still no
`event_data` tool on dev, so every place and item was read page by page. All round-3 imports were queued at 18:43 UTC;
dev runs three at a time. Scoring rules are the same as rounds 1 and 2, so the totals compare. Borderline calls are
marked.

Prospect ids, new event ids and dates (from `list_prospects` after each import):

| pk | round-3 event | replaced event | prospect dates now | change made by the import |
|---|---|---|---|---|
| 397 MAIN ST | **141** | 104 (round 1; round 2 crashed) | Apr 15 to 18, 2027 | none (right) |
| 398 ArtsGoggle | **146** | 106 (round 1; round 2 crashed) | Oct 23, 2027 | none (the site says 2027 is paused) |
| 399 Gallery Night | **140** | 121 | Apr 3, 2027 | none (right; set from the site in round 2) |
| 400 Stock Show | **143** | 125 | Jan 15 to Feb 6, 2027 | none (right) |
| 401 Red Steagall | **142** | 124 | Oct 22 to 24, 2027 | none (matches the site's 2027 header) |
| 402 Lone Star | **145** | 122 | Nov 4 to 7, 2027 | none (the site names no 2027 edition) |
| 403 Food + Wine | **144** | 123 | Apr 8 to 11, 2027 | none (site not read; the site says Apr 1 to 4) |

Each import logged a content push for the replaced event and one for the new one.

---

## 1. MAIN ST. Fort Worth Arts Festival (event 141): D2 A2 P1 S0 T2 = **7/10** (round 1: 8; round 2: crashed, not scored)

**What was built**
- **Name:** "MAIN ST. Fort Worth Arts Festival" (no year).
- **Dates:** Thu Apr 15, 2027, 10:00 to Sun Apr 18, 2027, 20:00, America/Chicago. The prospect's dates and the site's
  2027 dates agree. The FAQ's hours answer is right for all four days, Saturday included (round 1 lost Saturday): Thu
  10 to 22, Fri and Sat 10 to 23, Sun 10 to 20, with the artists' earlier closing (8 PM, Sun 6 PM). D2.
- **Address and pin:** "Main Street between 2nd and 8th Streets, Downtown Fort Worth, TX", pin 32.751655, -97.330255,
  0.25 km from Main and 4th. A2. The event pin was not pulled towards the places, which is right here because most place
  pins are wrong (below).
- **Places:** 12 built, 12 real, 0 junk. Truth names about 12 attendee places.
  - On truth's list (7 of about 12, 58%): UTA West Stage, Thomas J. Henry Stage, San Simeon Wine Pavilion, Festival
    Store, Kids Activities & Maker's Zone (TCC Makers Zone), Fort Worth Central Station, Trinity Metro Bikes stations.
  - Real but not on truth's list: North, Central and South Food Courts, the 7th Street Food Truck Court, FWISD STEM
    Technology Labs.
  - Missing: Studio 80 Pirate Ship (1st and Main), the craft beer pavilions, the rideshare zone. The Blue Line is in
    Getting there as text, which is fine.
  - **No pin: 4.** Thomas J. Henry Stage (geocode 37.4 km off, rejected), Central Food Court (6.0 km), Festival Store
    ("5th and Main Streets", 12.2 km) and Kids Activities & Maker's Zone (9.2 km). Each far result was rightly rejected,
    but nothing then found the spot on Main Street.
  - **Pinned outside the festival footprint: 4**, all from street-only addresses:
    - North Food Court ("2nd Street, Downtown Fort Worth"): 32.7717, -97.3523, 2.8 km north-west of Main and 4th.
    - San Simeon Wine Pavilion (2nd and Main): 32.7423, -97.3257, 1.4 km south-east of Main and 4th, about 1.6 km from
      2nd and Main.
    - South Food Court ("8th Street"): 32.7423, -97.3257, the same point as the wine pavilion, about 1 km south-east of
      8th and Main.
    - 7th Street Food Truck Court ("7th Street"): 32.7360, -97.3338, 1.9 km south.
  - **Plausible pins: 4.** Central Station (0.5 km, right), the Bikes station at Lancaster and Houston (0.85 km, a real
    station near the south end), UTA West Stage at "1401 Jones St" (about 0.5 km east of 9th and Main) and STEM Labs
    (about 0.45 km west of 1st and Main). The last two are a few blocks off but in downtown.
  - So 8 of 12 places have no pin or a wrong one. P1 (truth coverage under 60% and several wrong pins), as in round 1.
- **Schedule: 0 items.** The timeline says "Found 12 locations and 1 schedule item"; the one item was dropped at save
  (which one, and why, is not shown). Round 1 had 6 (3 daily-hours items and 3 Moo Brothers times from the kids' page,
  which was read again this round). The 2027 entertainers widget is empty in HTML, and the only readable timed items are
  2026's (Moo Brothers at the Makers Zone, the Pirate Ship DJ). **S0, borderline S1**: a published (2026) schedule
  exists with readable times and none were kept, not even carried over and labelled.
- **Details:** right and current. T2.
  - Description: free four-day festival, art booths, stages, food courts, kids' activities, the four days' hours.
  - About: free, producer DFWI, presented by PNC Bank, booths on Main between 2nd and 8th, "its 2026 edition was the 39th
    active year" (correctly labelled).
  - FAQ: hours per day (right), free, pets (service animals; 6-foot leash), no coolers, chairs out of walkways, credit
    cards only with Fest Cards for cash, parking via fortworthparking.com.
  - Getting there: the bus routes, Orange and Blue Lines, TEXRail and TRE at Central Station with Sunday TRE service, the
    free Blue Line, 14 bike stations. Missing: the rideshare zone (it says "not given in the sources"), the street
    closure dates and the free meters.
  - Stale bits in place text: the Festival Store snippet says "2026 commemorative poster" and its About says signed
    posters ship "after April 20" (2026's date). Small.
  - **Notes-leak check:** clean. No staff, records or sales wording in any field read (event, 12 places).

**Import facts:** job **5936**, website path, no fallback, no hop, no alternate. 25 fetch entries:
- 20 pages used, all HTTP 200, 110 to 250 KB each, 17 to 69 ms each.
- 1 skipped as "the same text as a page already read" (`/street-closures/` = `/schedule-map/street-closures/`): the new
  content dedupe works.
- 2 map PDFs skipped for robots.txt, both on the staging host `live-main-st-arts-festival.pantheonsite.io` (the 2025 map
  and the 2026 map). Correct to respect robots; the 2025 one is an old PDF that should not have been queued at all.
- 2 WordPress feed probes (`/wp-json/tribe/...`, `/events/?ical=1`): HTTP 404.
- 0 files read. No `summary.not_read` entry, so the empty JS entertainers widget is not named.
- Low-value pages still take about 9 of the 20 slots: `/invitation-instructions/`, `/key-dates/` (artist dates),
  `/visual-arts-policies/`, `/jury/`, `/festival-team/`, `/going-green/`, `/artist-gallery/`, `/artist-gallery/?winner=1`,
  `/entertainers/band-application/`. The 2026 know-before-you-go post (stages with cross streets, closures, parking)
  was not read.
- AI **$0.0109**, 2 calls, both **claude-haiku-5-5** (extraction 49,606 in / 10,186 out, 39.4 s; colours). No schedule
  retry call. Took **51.1 s**. Warnings: 4 "Ignoring geocode" lines. The log also schedules a content push for the
  replaced round-1 event 104.

**Improved vs round 2 (crashed) and round 1**
- The crash is fixed: the event is built, with all four days' hours right (round 1 missed Saturday).
- The read is leaner (20 pages, 51 s, $0.011, against 40 pages, 151 s, $0.016 in round 1) and a duplicate page is dropped.
- The two big stages, Central Station and the bikes are places now (round 1 had no stage and no transit place).
- No round-1 2026 kids' times sit on 2027 days unmarked any more (there are no items at all).

**Still off, with likely root causes**
- **Street-only addresses become pins (old; round-3 fix 8 not effective here).** "2nd Street, Downtown Fort Worth",
  "8th Street" and "7th Street" geocode to some point on a street of that name 1 to 3 km away, and the pin is kept because
  it is inside the gate (the gate kept 2.8 km and dropped 6.0 km, so it is about 5 km, too wide for an 18-block street
  festival). Root cause: the "street-only answers aren't pins" check is not catching these (perhaps Google returns them
  as a point result, not `route`), and the gate radius is not scaled to the event's footprint.
- **Cross-street places left unpinned (old).** "5th and Main Streets" and the stage names give far results, which are
  rejected, but there is no intersection query ("Main St & 5th St, Fort Worth, TX") and no by-name search biased to the
  event pin. Root cause: the retry after a rejected geocode doesn't run or doesn't use the intersection form.
- **The one schedule item found is dropped, and the schedule retry did not run (NEW behaviour).** 1 item against round
  1's 6 is fewer than half, yet there is no retry call. Likely the retry compares with the last *import* of the prospect,
  which was round 2's failed job (0 items), or it only fires on 0. Unclear. The dropped item has no trace in the job.
- **Unread widget not named (old).** `/entertainers/` is an empty JS widget; `summary.not_read` is absent from the fetch
  block.
- **Crawl waste (old).** About 9 artist and admin pages read; the low-value cap doesn't recognise these slugs.

---

## 2. ArtsGoggle (event 146): D1 A2 P1 S2 T1 = **7/10** (round 1: 7; round 2: crashed, not scored)

**What was built**
- **Name: "ArtsGoggle 2027"**, although the home page says "ArtsGoggle will pause in 2027". The job summary warns staff
  ("The website says the next edition is paused: check before pitching"), but the event is still built for 2027.
- **Dates:** Sat Oct 23, 2027, 12:00 to 22:00, America/Chicago. This is the prospect's date. The 2026 edition (Sat Oct
  24, 2026, noon to 10 PM) was moved **364 days**, so Saturday holds and the hours are right for the pattern. But no 2027
  edition exists. D1, as in round 1.
- **Address and pin:** "Magnolia Avenue from 8th Avenue to S. Main Street, Fort Worth, TX 76104", pin 32.731693,
  -97.344134. That is the west end of the closed street at 8th Ave, 1.42 km from the truth reference (Magnolia and
  Hemphill) but on the festival's own 1.6 km street. It is not the Near Southside office. **A2, borderline**, as in
  round 1. The pin was not reconciled towards the places' median (most stage and venue pins lie 0.4 to 1.2 km east).
- **Places:** 18 built, 18 real, 0 junk. Truth names about 40.
  - On truth's list, 15 (38%):
    - 4 stages: Chat Room (Block 6), Henderson (Block 8, truth's West Stage), College (Block 11), Hemphill (Block 15).
    - 5 music venues: Gustos, Vicela, Avoca, Maggie's, The Boiled Owl.
    - 2 food courts: Block 1 at Hurley, Block 8.
    - 3 parking places: P1 UT Southwestern (600 S Main), P2 T&P Station (200 W Vickery), P6 Magnolia Green Garage (1201
      Alston).
    - The rideshare zone at One Safe Place (1100 Hemphill).
  - Also real: the festival site itself, the ArtsGoggle Trolley, portable restrooms ("Blocks 1, 3, 5, 7, 9, 11, 13 and
    19").
  - The prose amenities (parking lots, garage, rideshare, trolley, restrooms) became places. Round-3 fix 8 works here.
  - Missing: P3 to P5, P7 and P8; 4 of 6 food courts; Regul Silver, The Usual, Spiral Diner, Watch Preserve, Magnolia
    Make Believe, SiNaCa, Paramount Tattoo; the bus stops.
  - **No pin, 2:** the festival site, and College Stage ("Could not geocode location 'College Stage (Block 11)'").
  - **Wrong or stacked pins, 3:**
    - Hemphill Stage (Block 15) at 32.7436, -97.3317: 1.5 km north up Hemphill St, off the closed street.
    - Food Court (Block 8, "between Henderson and S. Adams") on the west-end point, 0.56 km west of Henderson.
    - Portable restrooms on one point near S Main, although they are spread over 8 blocks.
  - The other 11 are plausible: on Magnolia, or at their street address.
  - P1 (38% coverage, several wrong pins), as in round 1.
- **Schedule: 67 items** (round 1: 1 generic item). These are the 2026 stage lineups, read from the lineup images and
  moved 364 days.
  - 63 items are on Sat Oct 23 and 4 on Fri Oct 22. The ArtsBoggle pre-party is among the Friday items, marked "Moved
    from a past edition onto a day outside the next edition's dates: check it" and "Time to be confirmed".
  - Every item carries "From the 2026 schedule; the 2027 lineup isn't out yet." and is linked to one of the 9
    stages or venues, e.g. "The Unlikely Candidates", Chat Stage, 20:00.
  - Truth has the lineup only in images (count unknown). **S2.** The whole lineup is speculative for a paused year,
    but the D score already carries that.
- **Details:** rich, but the date rewrite states a 2027 date as fact.
  - Description: "On Saturday, October 23, 2027 (noon to 10 p.m.), the street closes to car traffic …", and then "The
    sources say ArtsGoggle will pause in 2027." The two sentences contradict each other.
  - FAQ: hours "Saturday, October 23: 12:00 to 22:00", setup closure "Friday, Oct 22", free entry, free parking (P6
    garage), and the trolley with both of the site's hours (10:30 PM and midnight).
  - About: 23rd year, 1,000+ artists, 80,000+ visitors, the Friday ArtsBoggle.
  - Policies, Getting there (transit, rideshare at 1100 Hemphill) and a weather plan are all present.
  - **T1** (round 1: T2): the rewritten dates turn a paused edition into a dated promise.
  - **Notes-leak check:** clean (event, 18 places, 2 items read).

**Import facts:** job **5937**. Website path; no fallback, hop or alternate.
- **43 fetches, all HTTP 200 and all used.**
  - 40 HTML pages of 14 to 108 KB:
    - the home page;
    - the artist, food-vendor, venue, street-closure, participant and music-booking info pages;
    - `/stages`, `/maps`, `/guide`, and `/guide/artists`, `/guide/stages`, `/guide/vendors`;
    - 28 `/guide/block/...` pages. 5 of these are WordPress "-2" near-duplicates
      (`block-3-gustos-burger-bar-more-2`, `block-4-venue-the-usual-2`, `block-4-venue-spiral-diner-2`,
      `watch-preserve-block-6-2`, `block-6-featured-artist-mel-walker-2`).
  - 3 images, each "a schedule / lineup / map image". `AG26stagelineupsmaggies7.webp` was used **twice**: the same
    250,758-byte file under two URLs. The third is `AG26POSTERback` (1900x2891). The picker chose by file name, so fix 9
    works here. The oversized-image crash is gone (fix 1).
- "Content truncated: 225676 → 200000 chars" (old; round 1 lost about 46K).
- No `summary.not_read` (there is no widget here).
- AI **$0.0238**, 7 calls, all **claude-haiku-5-5**:
  - extraction: 88,698 in / 21,528 out, 70.2 s;
  - 5 item-detail calls ("Added details for 13 schedule items");
  - colours.
- Geocoding: 13 geocode calls and 8 Places text searches.
- Took **160.8 s**. Warnings: the College Stage geocode failure, and one slow SQL statement (1.55 s).
- A content push was logged for the replaced round-1 event 106.

**Improved vs round 2 (crashed) and round 1**
- The event is built at all: the image crash is fixed.
- The stage lineups are read from the images for the first time: 67 items, each linked to its stage.
- Parking, the garage, rideshare, the trolley and the restrooms are places now.
- The job tells staff about the 2027 pause.

**Still off, with likely root causes**
- **Paused edition dated to 2027 and stated as fact (old cause, NEW wording).** The prospect's 2027 date wins over the
  site's "will pause in 2027". The post-shift rewrite (fix 4) then writes "Saturday, October 23, 2027" into the
  description and the hours FAQ, and the name gets "2027".
  - Root cause: when the source says the next edition is paused or cancelled, alignment should keep the past edition's
    dates (or leave the event undated), and the rewrite must not create next-edition dates. The pause belongs in the
    first line of the description.
- **Pins on a street festival (old).** Places are looked up by name ("Hemphill Stage" lands on Hemphill St 1.5 km
  north). Block 8's food court shares Block 1's point, and College Stage is not resolved.
  - Root cause: no "Magnolia Ave & <cross street>" intersection query built from the block or cross street. The
    distance gate (about 5 km) is too wide for a 1.6 km street to reject near misses. The event pin is not reconciled
    to the places' median (fix 2 only moves weak pins, and an intersection result is not counted as weak).
- **Coverage 38% (old).** The 200K truncation drops the tail of the guide.
  - Root cause: the "-2" duplicate block pages and the image sent twice take budget. URL normalisation doesn't fold
    WordPress "-2" slugs, the content dedupe needs identical text, and images are not deduplicated by hash.

---

## 3. Fort Worth Gallery Night (event 140): D1 A1 P0 S0 T0 = **2/10** (round 2: 8; round 1: 4)

**The import built a different event.** fwada.com answered HTTP 403 to both fetches (it answered 200 to all 8 in round 2),
so the new alternate-source path looked up the event on Google Places, took one listed website,
`http://www.fortworksart.com/` (Fort Works Art, one participating gallery), and imported that gallery's current
exhibition as the event.

**What was built**
- **Name: "Kate Simon: 50 Years of Punk (Fort Works Art)"**, a photography exhibition, replacing "Fort Worth Gallery
  Night". The prospect still points to it (test event 140).
- **Dates:** Sat Apr 3, 2027, 17:00 to 23:59, America/Chicago. The day is right (the prospect's date, set from the site in
  round 2); the hours are the exhibition reception's, not Gallery Night's noon to 9 PM. The job moved the gallery's
  2026 dates **160 days** (not a whole number of weeks) onto the prospect's day. D1.
- **Address and pin:** "Fort Works Art, 2100 Montgomery Street, Fort Worth, TX 76107", pin 32.738447, -97.370311, 1.3 km
  from the Cultural District centre. Fort Works Art is a real participant, but one gallery is not the venue of a
  citywide open house. **A1, borderline A0** (by distance it is 1 to 5 km; by identity the address is wrong).
- **Places: 3.** Fort Works Art (real participant, pinned at its address) and its two parking lots ("off Montgomery",
  "off Byers"), which belong to that gallery, not to the event. Real 1 of truth's about 23 named venues (4%), junk 2.
  P0 (round 2: 12 real venues).
- **Schedule: 2 items**, both Sun Apr 4, 2027, 5 to 8 PM at Fort Works Art: "Kate Simon: 50 Years of Punk opening
  reception" and "The Silent Cut: A Juried Exhibition opening reception". Both carry "From the 2026 schedule" and "Moved
  from a past edition onto a day outside the next edition's dates: check it". The out-of-range flag works, but these
  are another event's items. Truth has no central schedule. S0 (round 2: S2 with none).
- **Details: about the exhibition and the gallery.** Description: Kate Simon's punk photographs, "opening reception is
  Sunday, April 4, 5-8 PM, and the show runs through June 19, 2027", plus the carried-over caveat. About: Kate Simon,
  catalogues, the gallery. FAQ: the gallery's parking, ADA and opening hours (Tue to Sat 11 to 5). Nothing on Gallery
  Night. T0 (other event).
  - **Notes-leak check:** clean (no staff or records wording).

**Import facts:** job **5938**, website path with **alternate source**.
- `https://fwada.com/gallerynight/` and `https://fwada.com/`: HTTP 403, 47 and 55 ms. `summary.blocked: ["fwada.com"]`.
  The blocked host was left alone after two refusals (good; nothing worked round it).
- Timeline: "Couldn't read any web pages", then 2 Google `places_text` calls, then `fetch.alternate:
  http://www.fortworksart.com/`.
- Then 6 pages, all HTTP 200: fortworksart.com home, `/greg-bahr-transportationtransformation`, `/faq`,
  `/ban-this-show-1`, plus `galleryofdreams.org` and `/airprogram`, the latter **"followed from fortworksart.com: the
  event's own site"** (it is the Caravan of Dreams gallery's site, not the event's).
- 3 files: Squarespace images uploaded in 2019 (`The-Artist-Part1FLAT.jpg`, `The-Artist-Part2FLAT.jpg`, 2500x2593;
  `IMG_4989.jpeg`, 2500x1875), each picked as "a schedule / lineup / map image". They are artwork photos, not schedules.
  The pixel sizes are now logged.
- AI **$0.0055**, 3 calls, all **claude-haiku-5-5** (extraction 26,937 in / 4,823 out, 18.7 s; detail fill 5,380 / 110;
  colours). Took **33.8 s**. No warnings. No first-call failure this time.

**Improved vs round 2:** nothing for this event. The job record is better: the 403s, the blocked host, the alternate
page and the image sizes are all visible.

**Still off, with likely root causes**
- **Alternate source accepted without checking it is about this event (NEW regression, severe).** Google Places for
  "Fort Worth Gallery Night" returns participating venues; the first listed website (one gallery) was taken as the
  event's page. Root cause: the alternate path has no relevance check (the page must name the event, e.g. "Gallery
  Night", and the edition or its date) and no rule that a venue's own site is not the event's site. A citywide or
  multi-venue event will hit this every time.
- **The event's name is replaced by the source's headline (NEW).** The prospect's name "Fort Worth Gallery Night" was
  overwritten by the exhibition title. Root cause: the extraction's name wins over the prospect's on create; it should
  keep the prospect's name unless the source clearly names the same event.
- **A hop to a second gallery's site labelled "the event's own site" (NEW).** The follow rule trusts any outbound link
  from the alternate page.
- **Image picker chose artwork photos as schedule/map images (old, fix 9 not effective).** The names "The-Artist-Part1FLAT"
  and "IMG_4989" say nothing about a map or schedule; the picker seems to fall back to large images when nothing matches.
- **Shift of 160 days is not whole weeks (fix 3 not applied on this path).** Likely the whole-week rule applies to the
  schedule items only when the source edition has a weekday pattern; here the event start moved by the plain gap.
- **fwada.com now refuses with 403** (200 in round 2, same day). Either the host started blocking after repeated test
  crawls, or the round-3 fetcher's headers differ. Unclear; worth one manual check of the user agent.

---

## 4. Fort Worth Stock Show & Rodeo (event 143): D2 A2 P1 S2 T2 = **9/10** (round 2: 7; round 1: 5)

**What was built**
- **Name:** "2027 Fort Worth Stock Show & Rodeo".
- **Dates:** Fri Jan 15, 2027, 08:00 to Sat Feb 6, 2027, 22:30, America/Chicago. These are right: the FAQ dates and the
  8 AM to 10:30 PM grounds hours. The hours FAQ lists every day with its theme (Ariat Day Jan 19, Texas A&M Day Jan 21,
  Stock Show Goes Pink Jan 26, Military Day Feb 1 and so on). D2.
- **Address and pin:** "Will Rogers Memorial Center and Ariat Arena, 1911 Montgomery Street, Fort Worth, TX", pin
  32.741021, -97.368957. That is 0.06 km from the Ariat Arena place and 0.51 km from the WRMC reference. It is not the
  office. A2.
- **Places:** 22 built. Truth has about 67 event places on the grounds map and in the FAQ, plus 8 nearby museums that
  are not event places.
  - **Real, 18:**
    - Ariat Arena, Will Rogers Coliseum, Amon G. Carter Jr. Exhibits Hall;
    - Busch Light Roadhouse, The Corkyard, Carnival / Midway;
    - Petting Zoo & Pony Rides, Milking Parlor, Learning Barn, Doorways to Agriculture;
    - Ariat Arena Box Office, Ride Share Drop Off (Harley Ave);
    - Western Heritage Garage, Farrington Field Lot;
    - Stock Show Security station, First Aid station, Family Assist Restroom, Information Booths.
    - That is about 27% of truth's event places.
  - **Junk, 4:** Cattle Raisers Museum, National Cowgirl Museum, Fort Worth Museum of Science and History (truth: the
    nearby museums are not event places), and "Mobility device access" (a policy, not a place).
  - The amenities named in prose became places (security, first aid, family restroom, info booths, rideshare). Fix 8
    works here, but most of them are left without pins.
  - **No pin, 10:** Will Rogers Coliseum, Petting Zoo, Milking Parlor, Learning Barn, Doorways to Agriculture, the Box
    Office, Ride Share, Family Assist Restroom, Information Booths, Mobility device access.
    - Four far results were rightly rejected (10.2, 6.4, 3.8 and 3.4 km); the others got no result.
    - **Will Rogers Coliseum is unpinned**, although it is the second rodeo venue. Its address "Will Rogers Memorial
      Center, Fort Worth, TX" is shared with other places, and the by-name lookup didn't run or failed.
  - **Wrong pins, 3:**
    - Busch Light Roadhouse, 2.0 km south;
    - The Corkyard, 3.3 km south. Both have the address "Simmons Bank Plaza, adjacent to Ariat Arena", and the geocoder
      found a different Simmons Bank.
    - First Aid station at 3205 Hamilton Ave, 1.05 km north-east, off the grounds.
  - **Stacked:** the Security station sits on the Carnival / Midway point, with the office address (3400 Burnett Tandy
    Dr).
  - **Plausible:** Ariat Arena, Carter Exhibits Hall (0.12 km), Carnival, Western Heritage Garage (0.23 km), Farrington
    Field (0.72 km), Cattle Raisers Museum (0.19 km).
  - P1 (about 27% coverage, 4 junk, 13 of 22 unpinned or mispinned), as in round 2.
- **Schedule: 24 items** (round 2: 0; round 1: 10).
  - From `/p/tickets`: 16 of the 25 Ariat Arena performances and all 4 Will Rogers Coliseum events, each on the right
    day, time and venue. Examples:
    - Best of the West Ranch Rodeo, Fri Jan 15, 7:30 PM;
    - Cowboys of Color Rodeo, Mon Jan 18, 2:00 PM;
    - Mustang Magic Top 10 Finals, Fri Jan 29, 6 PM, Coliseum;
    - PRORODEO Championship Finals, Sat Feb 6, 7:30 PM.
  - Also:
    - Livestock Appreciation Day Luncheon, Thu Jan 21, 12 to 1 PM, Carter Hall;
    - Cowboy Campfire, Mon Jan 25, noon;
    - Sip & Shop Wine Tasting, Wed Jan 20, 4 PM, no place;
    - Petting Zoo and Pony Rides, as one item on Jan 15.
  - 20 of truth's 29 ticketed items (69%).
  - The items without a time (Petting Zoo, College Rodeo) carry "Time to be confirmed (the website gives only the
    day)". They are still stored at 08:00, which the console list shows as a clock time.
  - Missing: 9 Ariat performances.
  - **S2** (round 2: S0).
- **Details:** thorough and current. T2.
  - Description: the right dates and venues.
  - About: grounds admission and re-entry.
  - FAQ, 14 questions: day-by-day hours, prices ("$8 ages 6 to 15 (one source says 6 to 16)"), bags, weather, pets,
    food, strollers, RVs, lost and found, re-entry, weapons, tickets (Ticketmaster and the box office), parking.
  - Amenities, accessibility, policies, rideshare and a weather plan are all filled in.
  - **Notes-leak check:** clean (event, 11 places and 3 items read).

**Import facts:** job **5944**. Website path; no fallback, hop or alternate. 42 fetch entries:
- 35 used, all HTTP 200. They include:
  - FAQ, tickets, the grounds map and the walking map, travel, hotels;
  - 7 kids' pages, `/events`, music, directions;
  - 5 `/events/2027/...` performance pages.
- **5 dropped as "the same text as a page already read":** `hotel---test/lodging` and 4 kids' pages under a second
  path. The content dedupe works (round 2 read them twice).
- 1 HTTP 404 (`/p/plan-a-visit/childrens-barnyard`).
- The Ticketmaster link was not read and is named in `summary.not_read: ["ticketmaster"]` (fix 10).
- `/events`, the JS widget, was fetched and counted as used. It is not named as unread.
- 1 image: `cdn.saffire.com …23-5763(1).jpg`, 1852x1246, picked as "a schedule / lineup / map image". The name says
  nothing about what it shows (unclear).
- AI **$0.0143**, 3 calls, all **claude-haiku-5-5**:
  - extraction: 46,968 in / 16,932 out, 59.8 s;
  - details for 3 places: 11,445 / 759;
  - colours.
- Took **104.8 s**. Warnings: 4 "Ignoring geocode" lines. No schedule retry was needed.

**Improved vs round 2:** the schedule is back (0 to 24 items, right days and venues). The amenities are places. The
duplicate URLs are dropped, and Ticketmaster is named as unread.

**Still off, with likely root causes**
- **Fairground places mispinned or unpinned (old; Will Rogers Coliseum NEW).** "Simmons Bank Plaza" and "First Aid"
  resolve to other buildings 1 to 3 km away and are kept inside the ~5 km gate. Map-only buildings get no pin.
  - Root cause: the by-name Places search is not biased to the event pin and not qualified with "Will Rogers Memorial
    Center". The gate radius is not scaled to the venue's size.
- **Nearby museums become places (old).** The grounds map labels them, and nothing filters out map items marked as
  nearby.
- **9 Ariat performances missing (old).** Likely the extraction trims the long ticket table, at 16.9K output tokens.
  Unclear.
- **Coverage about 27% (old).** About 68 names on the grounds map are in the markup, but only 18 become places.

---

## 5. Red Steagall Cowboy Gathering & Western Swing Festival (event 142): D2 A2 P2 S2 T2 = **10/10** (round 2: 9; round 1: 9)

**What was built**
- **Name:** "Red Steagall Cowboy Gathering 2027".
- **Dates:** Fri Oct 22, 2027, 18:00 to Sun Oct 24, 2027, 23:59, America/Chicago.
  - They match the site's 2027 header and the prospect (Oct 22 to 24, set from the site in round 2; unchanged).
  - The end now runs to the end of the day: the Western Swing Festival ends at 12:00 AM (fix 3's 00:00 rule).
  - The 18:00 start is the gala's time, but Friday's items start at noon (the chuck wagon arrival). A small slip.
  - D2.
- **Address and pin:** "Fort Worth Stockyards, Fort Worth, TX", pin 32.789275, -97.34702, 0.10 km from Cowtown
  Coliseum. A2.
- **Places:** 10 built (round 2: 11), all real, 0 junk.
  - They are 9 of truth's 10 (Chuck Wagon Camp is folded into Livestock Exchange Lawn), plus PH Barn Door.
  - **All 10 are pinned in the Stockyards**, within 0.55 km of the Coliseum:
    - Cowtown Coliseum is 0.04 km from the truth coordinates;
    - River Ranch is at 500 NE 23rd St (its real address), 0.53 km south-east;
    - the rest are by name around Exchange Ave.
  - Rodeo Music Stage shares the Coliseum's point (2 places on one point, allowed).
  - Tannahill's has 0 items, and its text says it is "listed as the Sunday cowboy church location", but Cowboy Church
    is at RFD-TV. Small.
  - P2.
  - **Place text now moved with the dates (fix 4 works).** River Ranch says "Thursday, October 21 (doors 6 p.m.)",
    Double D "Oct 22, 4–7 p.m.", PH Barn Door "Saturday, October 23, 10:15–10:45 a.m." and Rodeo Music Stage "Oct 23
    at 5:15 p.m.". All of them agree with the items (round 2: "Oct 25" and "Thursday evening" contradicted them).
- **Schedule: 24 items** (truth: 21 timed rows; round 2: 27). The 2026 schedule was moved by whole weeks:
  - **Thu Oct 21:** the Red Steagall Institute Gala, 6 PM, River Ranch. It is marked "Moved from a past edition onto a
    day outside the next edition's dates: check it", which is right: in 2026 too the gala was the Thursday before.
  - **Fri Oct 22:** chuck wagon arrival (noon, Exchange Ave), Schaefer celebration and book signing, poetry and music
    at RFD-TV, Sip & Shop (Double D), Ranch Rodeo 7:30 PM (Coliseum).
  - **Sat Oct 23:** Youth Fiddle 8 AM, Chuck Wagon Camp, poetry and music, Matinee 1:30 PM, Finals 7:30 PM, Western
    Swing 9:30 PM to 12 AM.
  - **Sun Oct 24:** Cowboy Church 10 AM (RFD-TV), Youth Cook-Off, Awards 1:30 PM, Camp Breakdown 4:30 PM.
  - The "(Friday)" and "(Saturday)" in item names match their days. No item falls after the end.
  - Every item is linked to its venue and labelled "From the 2026 schedule; the 2027 lineup isn't out yet".
  - **S2** (round 2: S1, every item a weekday late).
- **Details:** current, honest, a little thinner than round 2. T2.
  - Description: the highlights, with the carried-over caveat.
  - About: the producer, founded in 1991 at the Coliseum, the camps, and "Prize money for the chuck wagon cook-off is
    $4,500 this year" (2026's figure).
  - FAQ: tickets ("sold at redsteagallcowboygathering.com", although the buttons lead to AXS and Etix; plus the
    Coliseum box office phone), and chuck wagons don't feed the public.
  - Getting there: Stockyards lodging. Links: 4 site pages.
  - Amenities, accessibility and policies are empty (round 2 had the box office under amenities).
  - **Notes-leak check:** clean (event, all 10 places, gala item read).

**Import facts:** job **5949**. Website path; no fallback, hop or alternate. 18 entries:
- 14 used, all HTTP 200:
  - 13 pages: home, cowboy-poetry, schedule-tickets, events, youth-events, the gala, ranch-rodeo, chuck-wagons,
    western-swing-festival, cowboy-church, our-story, sponsors, contact-us;
  - the schedule PDF (`/2025/07/Tentative-RSCG-Schedule-9.3.26.pdf`, "pdf: 1 page").
- The axs.com and etix.com ticket links were not read and are named in `summary.not_read` (fix 10).
- WordPress feed probes: the Tribe API gave HTTP 404; `/events/?ical=1` gave "feed: no events".
- AI **$0.0128**, 3 calls, all **claude-haiku-5-5**:
  - extraction: 25,510 in / 18,832 out, 65.1 s;
  - details for 4 items and 2 places;
  - colours.
- Took **76.6 s**. No warnings. Round 2's "Could not link test event … to its prospect" exception is gone.
- The job note says "Moved the event and its schedule 365 days later". The items actually moved 364 days, so weekdays
  hold. The note reports the plain gap, not the shift applied.

**Improved vs round 2:**
- The whole-week shift (fix 3): every item is on its weekday, none falls after the end, and the out-of-range gala is
  flagged.
- Place text follows the new dates (fix 4).
- The end time covers the late Western Swing.
- The link exception is gone.

**Still off, with likely root causes**
- **Start at 18:00 although Friday starts at noon (minor).** Likely the start time comes from the source's first item
  (the gala, 6 PM), and only its date is replaced when that item falls outside the range.
- **Job note's day count (cosmetic).** It reports the raw gap (365), not the whole-week shift (364).
- **"$4,500 this year" and the ticket host (minor).** A past-edition figure is stated as current, and the ticket
  sellers (AXS, Etix) are flattened into the event site.

---

## 6. Lone Star Film Festival (event 145): D2 A1 P1 S1 T1 = **6/10** (round 2: 6; round 1: 2)

**What was built**
- **Name:** "Lone Star Film Festival" (no year). Round 2's "Lone Star Film Festival 2026" is fixed (fix 4).
- **Dates:** Thu Nov 4, 2027, 00:00 to Sun Nov 7, 2027, 23:59, America/Chicago. These are the prospect's dates. The
  site announces no 2027 edition and gives no hours. **D2, borderline**, as in round 2.
- **Address and pin:** "Fort Worth, TX", pin 32.754387, -97.333732, the city centroid, 2.8 km from the Modern. A1, as in
  round 2.
  - Fix 2 should move a city-level event pin to the venue place (Bowie House), but it didn't.
- **Places: 2.**
  - **Bowie House** (the gala venue, real) has **no pin**: "Ignoring geocode for 'Bowie House': 3.7 km from the event".
    That is the right result, rejected by the gate measured from the city centroid, as in round 2.
  - **Aloft Fort Worth Downtown** (the hotel deal) is junk, as in rounds 1 and 2.
    - Its address is now only "Fort Worth, TX", and it is **pinned on the city centroid**, the same point as the
      event. In round 2 it was at its real address, 334 W 3rd St.
    - A locality-level answer was accepted as a place pin, against fix 8.
  - The Modern is still missing (it is not in any page text).
  - Real 1 (unpinned), junk 1, against truth's 2 to 4. P1.
- **Schedule: 1 item.** "Lone Star Film Festival Gala 2026" at Bowie House, Fri Nov 5, 2027, 00:00.
  - It carries "From the 2026 schedule; the 2027 lineup isn't out yet" and "Time to be confirmed".
  - The 2026 gala (Fri Nov 13, 2026) moved 51 weeks to a Friday **inside** the prospect's range. In round 2 it fell 5
    days after the end.
  - No screenings: they are on Eventive.
  - S1, as in round 2.
- **Details:** the title is fixed, but the rewrite now presents 2026 facts as 2027 ones.
  - Description: the society, "Top 50", and "**The 2027 gala** at Bowie House is the festival's main fundraiser", with
    the carried-over caveat.
  - About: "**2027 gala honorees**: Kara Killmer …, Rob Riggle …, Betsy Price …, Shakey Graves". These are the 2026
    honorees. Also "Film camp registration opens January 2027".
  - FAQ (2 questions): "black tie is requested for the **2027 gala**", and the hotel deal "offer ends October 15 (2027
    edition)".
  - Bowie House: "the Lone Star Film Festival Gala on **Friday, November 5, 2027**", stated as fact, while the item says
    the time is to be confirmed and carried over. Its link is labelled "Gala 2027" but points to `/gala-2026`.
  - Aloft: "offer ended October 15, 2027 per the page", a past tense on a future date.
  - Nothing on the Modern, passes or Eventive.
  - **T1**, as in round 2.
  - **Notes-leak check:** clean (event, both places and the item read).

**Import facts:** job **5958**. Website path (Wix); no fallback, hop or alternate. 16 entries:
- The Eventive schedule link (`lsff26.eventive.org/schedule`) was not read, and is named in `summary.not_read:
  ["eventive.org"]` (fix 10; round 2 didn't say).
- 15 Wix pages, all HTTP 200, 0.8 to 1.1 MB each.
  - 11 used.
  - 4 dropped as "the same text as a page already read": `/2026-films`, `/lsff-2026-winners`, `/btf-26`, `/btf-27`.
    These are Wix shells with no body text.
- Low-value pages are still read and used: `/donate-2025`, `/2022-film-camp-photos`, `/past-honorees`, `/supporters`,
  `/lsff-film-camps`, `/hotel-deal`, `/scroll`. The cap of 3 low-value pages was not applied.
- 0 files.
- AI **$0.0036**, 2 calls, all **claude-haiku-5-5**:
  - extraction: 13,138 in / 5,497 out, 21.7 s;
  - colours.
- Took **26.5 s**. Warning: 1 "Ignoring geocode" line.
- The note says "Moved … 356 days" (the plain gap to the prospect's start), while the gala moved 357 days (whole
  weeks).
- No schedule retry (1 item, the same as the last import).

**Improved vs round 2:**
- The title year is fixed.
- The gala is inside the dates, on its weekday.
- Eventive is named as unread.
- Four empty Wix shells are skipped.

**Still off, with likely root causes**
- **The rewrite asserts past-edition facts as 2027 facts (NEW; fix 4 over-applied).** Examples: "2027 gala
  honorees", "the 2027 gala", "Gala on Friday, November 5, 2027", "offer ended October 15, 2027".
  - Root cause: the post-shift rewrite replaces years and dates in all text. It should rewrite only the event's own
    dates, hours and name, and keep the year on carried-over facts ("the 2026 honorees").
- **Bowie House unpinned; city-centroid event pin kept (old; fix 2 not effective).**
  - Root cause: the place gate runs before the reconciliation, from the weak city-level pin, so the venue loses its
    pin and there is nothing left to reconcile to. Reconcile first, or measure a city-level pin's gate against the
    city's bounds.
- **Aloft pinned on the city centroid (NEW).**
  - Root cause: the "city-level answers aren't place pins" check doesn't cover a place whose address was reduced to
    "Fort Worth, TX". A hotel offer is still made a place (old).
- **No venue or screenings (old, by design).** The Modern is not in the site text, and Eventive can't be read; it is
  now named.
- **Low-value pages (old).** The donate, camp-photos, honorees and supporters pages take 5 of 11 slots.

---

## 7. Fort Worth Food + Wine Festival (event 144): D1 A1 P0 S0 T1 = **3/10** (round 2: 4; round 1: 2)

**What was built**
- **Name:** "Fort Worth Food + Wine Festival".
- **Dates:** Thu Apr 8, 2027, 00:00 to Sun Apr 11, 2027, 23:59. These are the prospect's dates; **the site says Thu Apr 1
  to Sun Apr 4, 2027.** D1, as in round 2.
- **Address and pin:** "Fort Worth, TX (one venue per night; 2026 venue was Clearfork)", pin 32.707017, -97.39484. That
  is 1.39 km from Heart of the Ranch at Clearfork. "One venue per night" is wrong: all four events are at Heart of the
  Ranch. A1.
- **Places: 0** (round 2: 1, "Clearfork"). Truth has 3 to 5. **P0.**
- **Schedule: 0 items** (round 2: 4 invented "Food and wine night N (of 4)" placeholders). Truth has 4 timed signature
  events. The event is published with no schedule, so **S0**. But the invented items are gone (fix 6).
- **Details:** thin, and partly wrong.
  - Description: "A four-night series of ticketed food and wine events in Fort Worth, each night at one venue
    (Clearfork in 2026)."
  - About: the organizer, and "No venue, time or lineup is published yet for the 2027 nights". That is false: the site
    publishes all four. We just couldn't read it.
  - No FAQ. Nothing on 21+, tickets, the shuttle or parking.
  - **T1, borderline T0.**
  - **Notes-leak check:** no "staff notes", records or sales wording, and no items made from the notes.
    - But this path builds attendee text from the prospect's details alone. "Four-night series" and "one venue per
      night" are the phrases round 2 traced to the prospect's notes, so note content (here wrong) still reaches the
      description and the address, paraphrased.
    - The notes themselves can't be read with the tools allowed here, so this attribution is likely, not proven.

**Import facts:** job **5961**. **Prospect-fields fallback.**
- 3 fetches, each "Could not load : Remote end closed connection without response", with no HTTP status, in 64 to
  100 ms: `https://fwfwf.org/`, `https://www.fwfwf.org/`, `http://fwfwf.org/`.
- `summary.errors: 3`, `fell_back_to_prospect: true`.
- **No alternate source was tried:** `alternate` is empty, and the timeline has no Places text search, only 1 geocode.
- Then "Read your notes".
- AI **$0.0012**, 2 calls, all **claude-haiku-5-5**:
  - extraction: 6,779 in / 2,018 out;
  - colours.
- Took **11.9 s**. The prospect's dates were left alone, which is right with nothing read.

**Improved vs round 2:** no placeholder items invented from the notes (fix 6).

**Still off, with likely root causes**
- **Site unread and no alternate tried (old, plus a fix-7 gap).** fwfwf.org drops the connection on every variant in
  under 0.1 s.
  - Root cause: the alternate-source path seems to fire only on the "blocked" class (two 401 or 403 answers from a
    host), not on connection-level refusals, although "nothing could be read" is its stated trigger. A connection
    closed straight after the request is a refusal too. It should count as blocked and get the alternate search, with
    a relevance check (see Gallery Night).
- **The prospect's own framing becomes attendee text (old).** With nothing read, the fallback still writes "one venue
  per night" and "nothing published yet".
  - Root cause: the notes are still passed as a source on this path. With no source text, the fallback should write
    only the name, dates and city.
- **Dates a week late (old).** This follows from the fallback.
- **The one vague place is gone (P1 to P0).** This follows from not making places out of the notes, which is arguably
  right, but the event ends up with nothing.

---

## Summary

| event | D | A | P | S | T | total | round-2 total | round-1 total |
|---|---|---|---|---|---|---|---|---|
| MAIN ST. Fort Worth Arts Festival (397, event 141, job 5936) | 2 | 2 | 1 | 0 | 2 | **7** | crashed | 8 |
| ArtsGoggle (398, event 146, job 5937) | 1 | 2 | 1 | 2 | 1 | **7** | crashed | 7 |
| Fort Worth Gallery Night (399, event 140, job 5938) | 1 | 1 | 0 | 0 | 0 | **2** | 8 | 4 |
| Fort Worth Stock Show & Rodeo (400, event 143, job 5944) | 2 | 2 | 1 | 2 | 2 | **9** | 7 | 5 |
| Red Steagall Cowboy Gathering (401, event 142, job 5949) | 2 | 2 | 2 | 2 | 2 | **10** | 9 | 9 |
| Lone Star Film Festival (402, event 145, job 5958) | 2 | 1 | 1 | 1 | 1 | **6** | 6 | 2 |
| Fort Worth Food + Wine Festival (403, event 144, job 5961) | 1 | 1 | 0 | 0 | 1 | **3** | 4 | 2 |
| **Total** | 11 | 11 | 6 | 7 | 9 | **44/70** | 34/50 (5 scored) | 37/70 |

- All 7 imports ran. Against round 1: **44/70, up from 37/70**.
- On the 5 events scored in both round 2 and round 3: **30, down from 34**.
  - Stock Show +2, Red Steagall +1, Lone Star 0, Food + Wine -1, Gallery Night -6.
  - Gallery Night alone accounts for the drop.
- The two round-2 crashes are fixed: MAIN ST 7 and ArtsGoggle 7, against round 1's 8 and 7.

## Failure write-ups

None. All 7 round-3 jobs ended `ok`. Neither round-2 crash (the None date comparison, job 5474; the image over 8000 px,
job 5477) recurred. For successful jobs, `jobs(job_id)` shows no `result` block, so `result.schedule_retry` and
`result.failure` could not be read. No timeline shows a schedule-retry AI call.

## Total AI cost

**$0.0721** for the 7 imports, in 22 AI calls, all on **claude-haiku-5-5**:

| job | event | cost |
|---|---|---|
| 5936 | MAIN ST | $0.0109 |
| 5937 | ArtsGoggle | $0.0238 |
| 5938 | Gallery Night | $0.0055 |
| 5944 | Stock Show | $0.0143 |
| 5949 | Red Steagall | $0.0128 |
| 5958 | Lone Star | $0.0036 |
| 5961 | Food + Wine | $0.0012 |

The import time is 465 s in all (11.9 s to 160.8 s each).

## The 10 round-3 changes in this group

| # | change | result here |
|---|---|---|
| 1 | Crash fixes | **Works.** MAIN ST and ArtsGoggle build; ArtsGoggle's lineup images go through. No failure to inspect. |
| 2 | Event pin reconciled with places | **Not seen working.** Lone Star keeps a city-centroid pin and Bowie House is still dropped (3.7 km). ArtsGoggle's pin stays at one end of the street. MAIN ST's pin was rightly kept. |
| 3 | Whole-week shift, out-of-range flags, 00:00 end | **Works** on Red Steagall (364 days; gala flagged), ArtsGoggle (364; 4 Friday items flagged) and Lone Star (gala on a Friday in range). Red Steagall and Lone Star now end at 23:59. Gallery Night's alternate path moved by 160 days. The job notes report the plain gap (365, 356), not the shift applied. |
| 4 | Text rewritten after the shift | **Over-applied.** Red Steagall place text now matches the items (good). But ArtsGoggle states "Saturday, October 23, 2027" for a paused edition. Lone Star turns the 2026 honorees, gala and hotel offer into "2027" facts. Lone Star's title year is fixed. |
| 5 | Schedule retry | **Never fired.** MAIN ST found 1 item, saved 0, and made no retry call. |
| 6 | Notes kept out of attendee text | **No internal wording anywhere**, and no items invented (Food + Wine: 0 instead of 4 placeholders). The fallback still paraphrases the prospect's framing ("one venue per night"). |
| 7 | Blocked sites and alternate pages | **Blocked host left alone (good), but the alternate is not checked.** Gallery Night: fwada.com 403 ×2, alternate = one gallery's site, which built another event. Food + Wine: a closed connection never triggers an alternate. |
| 8 | Amenities as places; street- and city-level answers aren't pins | **Half.** Stock Show and ArtsGoggle gain parking, rideshare, first aid and restrooms places. MAIN ST still pins "2nd Street" and "8th Street" answers 1 to 3 km off. Lone Star's Aloft is pinned on the city centroid. No 3+ stacks seen. |
| 9 | PDFs by content, image choice | **Mixed.** The Red Steagall PDF was read ("pdf: 1 page"). ArtsGoggle's lineup images were picked by name, but one was sent twice. Gallery Night's 2019 artwork photos were picked as "schedule/map". MAIN ST queued a 2025 map PDF (skipped for robots). |
| 10 | Crawl waste, `not_read` | **Mixed.** Content dedupe works (MAIN ST 1, Stock Show 5, Lone Star 4 dropped). Eventive, Ticketmaster, AXS and Etix are named. Not named: the JS widgets on MAIN ST (`/entertainers/`) and Stock Show (`/events`). Low-value cap not applied: MAIN ST about 9 pages, Lone Star 5, ArtsGoggle 5 "-2" duplicates and a 200K truncation. |

## Still off after round 3 (ranked by events hurt)

**NEW regressions (introduced or exposed by round 3)**
1. **The post-shift rewrite states past-edition facts as next-edition facts (2 events: 398, 402).**
   - Examples:
     - ArtsGoggle: "On Saturday, October 23, 2027" and "ArtsGoggle 2027" for a paused year;
     - Lone Star: "2027 gala honorees" (2026's), "the 2027 gala", "Gala on Friday, November 5, 2027", "offer ended
       October 15, 2027".
   - Cost: ArtsGoggle T2 to T1; it keeps Lone Star at T1.
   - Fix: rewrite only the event's own dates, hours and name. Keep the year on carried-over facts. Never date an edition
     the source says is paused.
2. **The alternate source is used without a relevance check (1 event: 399, from 8 to 2).**
   - A participating gallery's site, found through Google Places, was imported as the event, and its name replaced
     the prospect's.
   - Its outbound link was then followed as "the event's own site".
   - Fix: the page must name the event (and its edition or date). Keep the prospect's name unless the source names the
     same event.
3. **A city-level answer is used as a place pin (1 event: 402, Aloft on the city centroid).**
4. **Will Rogers Coliseum is unpinned (1 event: 400).** A main venue on a shared address got no by-name pin.
5. **A found schedule item is dropped at save, and the schedule retry doesn't fire (1 event: 397, S0).** Likely the
   retry compares with the last import (round 2's crash, 0 items), or fires only on 0.
6. **The fallback now builds no place at all (1 event: 403, P1 to P0).** This is the price of not using the notes, but
   no alternate source fills the gap.

**Old issues (still present)**
1. **Place pins (4 events: 397, 398, 400, 402).**
   - Street-only, cross-street and name lookups land 1 to 3 km off and are kept by a ~5 km gate. MAIN ST: 8 of 12
     unpinned or off. Stock Show: 13 of 22.
   - The right answers are dropped when the gate is measured from a city-centroid event pin (Bowie House).
   - Needed: intersection queries, a Places search biased to the event pin, a gate scaled to the event's footprint,
     and the reconciliation run before the gate.
2. **Low place coverage against truth (3 events: 397 58%, 398 38%, 400 about 27%).**
   - Grounds-map names, the guide's tail lost to truncation, and cross-street stages are not turned into places.
3. **Official site unreadable with no usable fallback (2 events: 399, 403).** These are the two biggest single-event
   losses.
   - Gallery Night: fwada.com answered 403 (200 in round 2, the same day).
   - Food + Wine: fwfwf.org closes the connection.
4. **Crawl waste and unnamed JS widgets (4 events: 397, 398, 400, 402).**
   - Donate, past-year, admin and "-2" duplicate pages are read.
   - `/entertainers/` and `/events` widgets are not named in `not_read`.
   - ArtsGoggle is still truncated at 200K.
5. **Events with no next edition are rolled forward on the prospect's dates (2 events: 398 paused, 402 not
   announced).** These cost D or T points.
6. **Image picker (2 events: 399, 398).** It took artwork photos as schedule images and sent one image twice.
