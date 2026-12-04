# Round 4, group B: event creator scores (dev, develop ffd3708, imports Dec 4 2026 20:10-20:16 UTC)

These are scored against truth-B.md with rubric.md: D dates, A address and pin, P places, S schedule, T details, 0-2
each. The scoring follows rounds 1-3 (round-3-B.md), so the rounds compare.

**Sources.** I read everything from the dev console: the event, edit, locations and location pages, schedule and
sample items. I also read jobs(job_id), list_prospects and show_event_overview. I changed nothing. Distances are
haversine from the console's coordinates to the truth points.

**Jobs.** All 7 imports finished OK, with no failures. Every AI call used claude-haiku-5-5.

**Prospects.** Each one now points to its round-4 event. Every prospect's dates are unchanged and match the truth.

| Prospect | Job | Event (round 3) | Prospect dates | AI cost | Duration |
|---|---|---|---|---|---|
| 404 Cowtown | 6543 | 171 (150) | Feb 26-28 2027 | $0.0108 | 106.0 s |
| 405 Mayfest | 6546 | 170 (149) | Apr 29 - May 2 2027 | $0.0143 | 80.8 s |
| 406 GrapeFest | 6547 | 168 (147) | Sep 16-19 2027 | $0.0014 | 10.7 s |
| 407 Thin Line | 6552 | 169 (148) | Mar 10-14 2027 | $0.0058 | 31.8 s |
| 408 Day of the Dead | 6568 | 172 (154) | Oct 23-24 2027 | $0.0139 | 77.0 s |
| 409 Peach | 6577 | 174 (151) | Jul 10 2027 | $0.0142 | 70.7 s |
| 410 Art in the Square | 6586 | 175 (152) | Apr 23-25 2027 | $0.0100 | 59.3 s |

Art's job logs a content push for its old event 152, as round 3 did when the old events were archived.

---

## Round-3 fixes: what held across the 7 events

**1. Right event, or say so.**
- All 7 are the right event with the right name:
  - "The Cowtown Marathon Weekend 2027"
  - "Mayfest 2027"
  - "GrapeFest"
  - "Thin Line Fest 2027"
  - "Denton's Day of the Dead Festival"
  - "Parker County Peach Festival"
  - "Art in the Square"
- **GrapeFest is the only unread site.** The line "Couldn't read grapevinetexasusa.com: it refuses automated readers (HTTP
  403); built from the prospect's details only." appears in these places:
  - jobs(job_id): the top-level `unread` field and the job summary
  - the job timeline, at step 4, after "Started" and two "Couldn't read any web pages" steps, so it is not the first step
  - the log, as `task.ingest.unread`
  - the console event page, as a warning
- **Gaps in where the line shows:**
  - It is **not on the show_event_overview MCP card**.
  - The prospect's import block in list_prospects shows `error ""`.
- **No alternate page was searched or rejected.** `fetch.alternate` and `why` are empty. Round 3 made 2 Places text
  searches for an alternate.
- The 6 readable sites needed no alternate.

**2. Pins in two passes: partly works, with a NEW regression.**
- **What works:**
  - House-number and intersection pins: Cowtown's start line (0.06 km, round 3: 1.7 km), DotD's Main Stage
    (Industrial & Mulberry, 0.13 km), Peach's Main Stage (Corner of Waco & Church, 0.19 km).
  - Amenities spread over several spots get no pin: Peach's First Aid and Porta-Johns, Art's Restrooms and First Aid.
  - A miss at the venue address takes the venue pin: Art's Gazebo Stage and Le Bistro.
  - No place is pinned more than about 2.2 km out (Peach's real Weatherford College lot). The round-3 landmark pins
    1.7-2.3 km off are gone.
- **NEW: the second pass never runs.**
  - **There are 0 Google Places calls in all 7 imports.** Round 3 made 12 for Art, 10 for DotD, 6 for Thin Line, 6
    for Peach, 3 for GrapeFest and 1 for Cowtown.
  - Every landmark ("across from Starbucks", "near Civic Place", "Prospect Street by the US Post Office"), every
    name-only venue and every place with an empty address ends as "Could not geocode", with no pin.
- **Unpinned places, round 4 vs round 3:**

| Event | Round 4 | Round 3 |
|---|---|---|
| Thin Line | 12 of 12 | 0 of 13 |
| Mayfest | 20 of 21 | 0 built |
| Art | 9 of 13 | 4 of 14 |
| Peach | 8 of 15 | 4 of 15 |
| DotD | 7 of 12 | 4 of 15 |
| Cowtown | 2 of 7 | 0 of 6 |

**3. Dates.**
- **Works:**
  - Numeric dates are rewritten (DotD About "Thursday 10/21 ... Sunday 10/24").
  - Past-tense facts keep their year (Peach "The 2026 edition was the 41st"; the awards).
  - The carried-over label is on items only. No event description carries the standard label, and Peach's "ran"
    artefact is gone.
- **Not effective:** "the event opens with the earliest item on the new first day". DotD starts Sat Oct 23 **00:00**;
  gates open at 11:00. The job still says "Moved ... 366 days" while the items moved 364 days.
- **One mixed item text:** DotD item 24849 says "Thursday 10/21 ... Part of the ... Festival 2026 weekend".

**4. Schedules.**
- **Works:**
  - Thin Line's retry fired, 0→0, and kept the first reading ($0.0003).
  - Old files are skipped by file name: Thin Line's 2025 guide and 2024 schedule, DotD's 2024 playbill, Mayfest's 2024
    Menus PDF.
  - Time ranges are kept: Cowtown's expo is 10-18 and 06-17 again, with no false TBC.
  - Art's DJ Mike Barbee is now at 18:00, which is right.
- **Not effective:**
  - Mayfest's **2024 stage-schedule PDF behind an HTML slug** (`/2024-mayfest-oasis-riverbank-art-schedule/`) was still
    used.
  - It is unclear whether Art's DJ time was moved 12 hours by the new rule (no flag shows on the item) or was simply
    read right.

**5. Files and images.**
- **Works:**
  - Images are deduped (DotD's map thumbnail: "the same image as one already picked").
  - Mayfest's map JPEG behind `/mayfestmap2025/` is read as an image (2560x1816).
  - Art's stage photo is no longer picked.
- **Still off:**
  - Art's `1000px-Texas_flag_map.svg.png` (800x300) is picked as a "schedule / lineup / map image".
  - Known, not fixed: Peach's AquaPools sponsor logo and Cowtown's CALF text banner.
  - Cowtown's 2024 weather-advisory PDF is still read. Its weather text is labelled 2024.

**6. Crawl.**
- **Works:** pages that a script loads are named in `not_read` (Mayfest's 3 city pages, Thin Line's `/festival-map`,
  DotD's `/events/`).
- **Still off:**
  - Thin Line's `/festival-map` and DotD's `/events/` are named as not read but were also fetched with HTTP 200 and used.
  - The cap of 3 low-value pages still doesn't hold: Cowtown about 9, Art about 6.

**Notes leak: none.**
- There are no staff notes, Attnd records, sales remarks or prospect-notes wording in any description, About, FAQ,
  place or item.
- Nothing is invented from notes. GrapeFest's text is the prospect summary plus the organizer.
- **One pipeline remark reaches attendee text.** Art item 24893's About says "Date shown is from the 2026 Main Stage
  schedule; Attnd will move it to the 2027 edition days." It is the model's own processing note, not prospect notes.

---

## 1. Cowtown Marathon: event 171 (prospect 404): D2 A2 P1 S2 T2 = 9/10 (round 3: 9, round 2: 9, round 1: 8)

### What was built

**Dates (D2).**
- Name "The Cowtown Marathon Weekend 2027".
- Fri Feb 26 2027 10:00 (the expo opens) to Sun Feb 28 17:00, America/Chicago.
- The prospect's dates are unchanged and right.

**Address and pin (A2).**
- "3401 W Lancaster Ave", with the wrong ZIP 76110 kept.
- Pin 32.745003, -97.367142, 0.24 km from Will Rogers.

**Places (P1).**
- 7 built, 7 real, 0 junk, 2 unpinned, none outside the area:

| Place | Pin |
|---|---|
| Will Rogers Memorial Center | 0.51 km |
| Exhibit Hall | on the event pin |
| Start Line (Gendy St) | 0.06 km (round 3: 1.7 km) |
| Finish Line ("Gendy St., near WRMC") | no pin |
| Reunite Area (Harley Ave and Trail Drive, inside a longer string) | no pin |
| Gear check | 0.47 km |
| Shuttle (Harley & Gendy, hotels in About) | 0.53 km |

- About 9 of the ~25 core places.
- Parking lots, the parking map and the corrals are still missing (known: the parking and race maps aren't fetched).

**Schedule (S2).** 12 items:
- Expo Fri 10:00-18:00 and Sat 06:00-17:00 (ranges back, no false TBC)
- Shuttles Sat 5:15-6:30 and Sun 5:00-6:30
- 10K Sat 06:00 TBC
- Adult 5K 7:00
- Kids 5K 9:45
- Ultra Sun 7:00
- Sun 00:00 TBC: Pace Groups, Finish Celebration, Full and Half Marathon
- Round 3's placeless "Cowtown Challenge" is gone. There is no overlap warning; the overview says only "Next: 2 places
  without a map pin".

**Details (T2).**
- **FAQ:** hours, pets, strollers, deferral and transfer, proxy pickup, free expo, onsite registration.
- **Getting there:** hotels, "2027 maps coming soon".
- **Weather plan:** the 2024 advisory, labelled 2024.
- No notes leak.

### Import facts

**Pages.** 24 fetch entries, 23 used, all HTTP 200, with no hop, alternate or fallback. One .docx was skipped.
- **Still read:** calf-program, c-a-l-f-run, boot-trot, candy-cane, community, advocates, training-copy, training and
  press, about 9 low-value pages.
- **Files:**
  - turn-by-turn-ultra-2026 (3 pages)
  - Inhale Water (2 pages)
  - Jan 14 release (2 pages)
  - the 2024 weather advisory (1 page)
  - the CALF text banner (webp), classed as a map image
- The parking map is not fetched.

**AI.** $0.0108 in total: extraction $0.0104 (53,492 in / 11,286 out) and theme $0.0004. 106 s. No detail fill, no
retry, no warnings.

**Geocoding.** 2 geocodes and 0 Places searches.

### Improved vs round 3

- The start line is pinned on Gendy St (1.7 km → 0.06 km).
- The expo keeps its ranges, with no false "time to be confirmed".
- The overlap warning and the placeless Challenge item are gone.
- The finish line and the reunite area are now places.

### Still off, with likely root causes

- **Finish Line and Reunite Area unpinned.**
  - "Gendy St., near WRMC" is a landmark phrase, and "Harley Ave and Trail Drive" is an intersection inside a sentence.
  - Both are routed to the second pass, which made no Places call.
- **Old: the Sunday races stored at 00:00 TBC.** TBC items still get a filler clock time.
- **Old: crawl waste (about 9 pages) and the unfetched parking and race maps (known).** The low-value slug list doesn't
  cover these race and program slugs, so the cap of 3 doesn't apply to them.
- **Old: the 2024 weather PDF is read.** The old-file check finds no year in the slug.
- **Old: the CALF banner is classed as a map image** (known: banners with neutral file names).
- **Old: the wrong ZIP (76110)** is taken from the source and not checked against the geocode.

---

## 2. Mayfest: event 170 (prospect 405): D2 A2 P1 S1 T2 = 8/10 (round 3: 6, round 2: 6, round 1: 5)

### What was built

**Dates (D2).**
- Name "Mayfest 2027".
- Thu Apr 29 2027 15:30 to Sun May 2 19:00, America/Chicago. The hours are right.

**Address and pin (A2).** Trinity Park, pin 32.738319, -97.359062, on the truth point.

**Places (P1; round 3: 0).**
- 21 built, 0 junk.
- **Only Trinity Park is pinned.** The other 20 have **empty addresses** and logged "Could not geocode".
- **Truth match:** about 17 of ~32 (53%): North Gate, South Entrance, Farrington Field, Dickies Yellow Lot, tram,
  Oasis / Riverbank / Art / Children's / Midway / Zone stages, Children's Area, Art & Gift Market, food courts, Carnival
  Midway, First Aid.
- **Extra but real:** Leisure Time Stage, Texas Stage, Texas Parks & Wildlife Area, Restrooms.
- **Missing:** beer garden, lost and found as its own place, the other entrances.

**Schedule (S1).**
- 30 items from the **2024** Oasis / Riverbank / Art schedule PDF, mapped by weekday onto Thu Apr 29 to Sun May 2 2027.
- They are linked to the stages: Oasis 11, Riverbank 9, Art 10.
- **The label is not the standard one.**
  - The description says "from the 2024 stage schedule".
  - About says "Times are from the 2024 stage schedule, Thursday mapped to April 29, 2027. Confirm before attending."
- The truth has no 2027 schedule. This is a carry-over from two editions back (2024, while 2026 was the last edition),
  so it scores 1, as Thin Line did in round 3.

**Details (T2; round 3: 1).**
- **FAQ:** tickets, cashless, parking, bus, dogs, prohibited items, the tram, no wheelchair rental.
- **Also present:** amenities, accessibility, policies, getting there, weather and links.
- No notes leak. The "dates out of date" prospect wording is absent.

### Import facts

**Pages.**
- The city page: 200, used. It is followed to `/festival-guide`, which is a 404.
- The root `www.mayfest.org/`: 200, used.
- `warrant-parking-citations`: used.
- `/festival/`, `/get-involved/`, `/support/`, `/about/` and `/sponsor/`: used.
- 404s: `/eventsummary`, `tribe` and `ical`.
- 3 city pages loaded by script: named in `not_read`.
- **Files:**
  - **2024 schedule PDF, behind the HTML slug `/2024-mayfest-oasis-riverbank-art-schedule/`: 2 pages, used.**
  - 2024 Menus PDF: skipped as too old.
  - `/mayfestmap2025/`: read as an image (2560x1816). Its logged bytes (56,334) equal the PDF's, possibly a log bug.

**AI.** $0.0143 in total, 80.8 s, no retry.

| Call | Tokens in / out | Cost |
|---|---|---|
| Extraction | 48,973 / 18,356 | $0.0135 |
| Detail fill (4 places) | | $0.0007 |
| Theme | | $0.0001 |

**Geocoding.** 0 geocodes and 0 Places searches.

### Improved vs round 3

- Places went from 0 to 21 (P 0→1).
- The context fields are full (T 1→2).
- The items are shifted to 2027, linked to stages and marked, where round 3's sat in 2024, unlinked.
- The map JPEG is read.
- No retry was needed.

### Still off, with likely root causes

- **NEW in kind: 20 of 21 places unpinned.**
  - The extractor left their addresses empty, and the second pass, a name search inside the park footprint, made no
    Places call.
  - "A miss at the venue address takes the venue pin" never applies when the address is empty.
- **Old: the 2024 schedule is used.**
  - The old-file check reads the PDF's file name, but this PDF is reached through an HTML slug, and the check doesn't
    look at the slug ("2024-mayfest-...") or the resolved file.
  - Skipping it would have given 0 items: S2, since there is no 2027 schedule.
- **The carry-over label is non-standard and also in the event description.** The weekday mapping path writes its own
  wording instead of the standard label.

---

## 3. GrapeFest: event 168 (prospect 406, fallback): D1 A2 P0 S2 T1 = 6/10 (round 3: 6, round 2: 5, round 1: 5)

### What was built

**Dates (D1).** Thu Sep 16 2027 00:00 to Sun Sep 19 23:59, America/Chicago. The dates are right, but there are no
hours (the site couldn't be read).

**Address and pin (A2).** "Historic Main Street District", pin 32.934649, -97.07863, 0.49 km from Main Street.

**Places (P0).** 1 built: "Historic Main Street District" (Venue), pinned on the event pin. That is 1 of ~27 (round 3:
0).

**Schedule (S2).** 0 items, and the truth has no timed schedule.

**Details (T1).**
- The description is the prospect summary.
- About adds the organizer. One link. The FAQ is empty.
- No notes leak.

### Import facts

**Fetch.** 2 requests, both HTTP 403 (a deliberate block; left alone).
- `alternate` "", `why` "". No alternate search ran (round 3: 2).
- `fell_back_to_prospect` is true.
- **Up-front line:** "Couldn't read grapevinetexasusa.com: it refuses automated readers (HTTP 403); built from the
  prospect's details only."
  - It is on the job (`unread`, the summary, and timeline step 4), in the log as `task.ingest.unread`, and on the console
    event page as a warning.
  - It is not on the show_event_overview MCP card.

**AI.** $0.0014 in total: extraction $0.0013 (6,776 in / 2,292 out) and theme $0.0001. 10.7 s.

**Geocoding.** 1 geocode and 0 Places searches.

### Improved vs round 3

- The import now says up front that the site couldn't be read.
- The event-level area became a place.

### Still off, with likely root causes

- **The MCP overview card doesn't carry the unread warning,** and the line is step 4 of the timeline, not the first.
  The card builder doesn't read the job's `unread` field.
- **No alternate search.**
  - Round 3 searched Google Places for listed websites; round 4 made no Places call at all.
  - This is probably the same gap as the missing second-pass pins, though the exact cause is unclear.
- **By design: prospect-only content** (no hours, places or FAQ) while the site blocks the importer.

---

## 4. Thin Line Fest: event 169 (prospect 407): D2 A2 P1 S2 T2 = 9/10 (round 3: 8, round 2: 9, round 1: 8)

### What was built

**Dates (D2).**
- Name "Thin Line Fest 2027".
- Wed Mar 10 2027 00:00 to Sun Mar 14 23:59, America/Chicago, scored as in round 3.

**Address and pin (A2).** "Downtown Denton, TX", pin 33.216586, -97.132411, 0.21 km from the Campus Theatre.

**Places (P1).**
- 12 built, 0 junk.
- **All 11 truth venues are present** (round 3: 7): Campus Theatre, LensProToGo, Harvest House, Steve's, Arts Center,
  UNT CoLab, KERA, PDNB Gallery, Station 222, Rubber Gloves, Dan's Silverleaf.
- Sunago Bell comes from the archive.
- **All 12 are unpinned, with empty addresses** ("Could not geocode" x12). Round 3 pinned all 13 by name search.
- The 2024-only venues (Lawn Stage, Beer Alley, Green Room) are gone, and so is the Lawn Stage pin 1.6 km off.
- All venues but no pins: 1.

**Schedule (S2; round 3: 1).**
- 0 items. The truth has no extractable 2027 schedule.
- The 2025 guide was skipped as "pdf: the 2025 edition's, too old", and the 2024 schedule as too old.
- The retry fired: 0→0, and kept the first reading.

**Details (T2).**
- The description is current, with no label.
- **FAQ:** free / $10 "(text from the 2026 registration page)", wristband, ID, 21+, 12 and under.
- Policies and getting there ("(2026 page)") are present.
- No notes leak.

### Import facts

**Pages.** 13 entries, 10 used, all HTTP 200.
- `/festival-map` is named in `not_read` (script-loaded) but was also fetched and used.
- The 2 PDFs were skipped as too old.

**AI.** $0.0058 in total, 31.8 s.
- Schedule retry $0.0003.
- Detail fill "No more details found" $0.0019.

**Geocoding.** 1 geocode and 0 Places searches.

### Improved vs round 3

- The stale, untimed 2024 carry-over is gone (S 1→2).
- All current venues are present, and the past-edition venues are dropped.
- The label is no longer in the description.

### Still off, with likely root causes

- **NEW: no venue is pinned (round 3: all pinned).** The extractor gives the venues no address, and the second-pass
  name search ("Rubber Gloves Rehearsal Studios" etc. inside the downtown footprint) made no Places call.
- **Small:** the source remarks "(text from the 2026 registration page)" and "(2026 page)" in the FAQ and getting
  there are visible to attendees.
- **Small:** `/festival-map` is listed as not read though it was used.

---

## 5. Denton's Day of the Dead Festival: event 172 (prospect 408): D1 A2 P1 S2 T2 = 8/10 (round 3: 9, round 2: 9, round 1: 8)

### What was built

**Dates (D1).**
- **Start Sat Oct 23 2027 00:00** (round 3: 19:00); the gates open at 11:00. End Sun Oct 24 23:59, America/Chicago.
- The FAQ hours are right ("Sat Oct 23 11:00-21:00").
- The prospect's dates are unchanged.

**Address and pin (A2).** The downtown streets; pin 33.21532, -97.133046, 0.40 km.

**Places (P1; round 3: 2).**
- 12 built, 12 real, 0 junk. About 12 of ~15 truth places.
- **5 pinned:**
  - Main Stage (Industrial & Mulberry): 0.13 km (fixed)
  - Street of Screams and Puppet Theatre: the same point (Austin & Oak), 0.31 km
  - Boneyard on Bell (400 E Hickory): 0.12 km
  - Twilight Parade Lineup (Locust & E Sycamore): 0.36 km
- **7 unpinned:**
  - Big Top Tent ("East Oak Street near Oakland Street")
  - Community Stage
  - Coffin Races Raceway
  - Community Altar
  - Lost and Found tent
  - Williams Square lot ("East Hickory Street")
  - MedPark DCTA stop
- **Lost vs round 3:** the downtown A-Train station, the DCTA shuttle, Pit Row, Pinebox Derby, First Aid.
- 7 of 12 unpinned: 1.

**Schedule (S2).**
- 28 items moved to Thu Oct 21 to Sun Oct 24 2027, labelled "From the 2026 schedule; the 2027 lineup isn't out yet.".
- The Thursday and Friday items are marked as outside the range.
- The Cirque shows at 4pm and 9pm are at the Big Top.
- Gates Open has no place.

**Details (T2).**
- About's numeric dates are rewritten right ("Thursday 10/21 ... Sunday 10/24").
- Item 24849 mixes "Thursday 10/21" with "Festival 2026 weekend".
- The FAQ, amenities, policies and getting there are present.
- No notes leak.

### Import facts

**Pages.** 19 entries, 14 used.
- `/events/` is named in `not_read` (script) but also used.
- The 2024 playbill PDF was skipped as too old.
- The map thumbnail was deduped; the 2000x1150 map was used.
- `tribe` is a 404, and `ical` has no events.

**AI.** $0.0139 in total, 77.0 s, no retry.

| Call | Tokens in / out | Cost |
|---|---|---|
| Extraction | 37,043 / 18,867 | $0.0126 |
| Detail fill (5 items) | | $0.0011 |
| Theme | | $0.0002 |

**Geocoding.** 6 geocodes and 0 Places searches.

### Improved vs round 3

- The Main Stage intersection is pinned.
- Numeric dates are rewritten.
- The map is read once.
- The old playbill is skipped.
- The Puppet Theatre is no longer on the Campus Theatre's point.

### Still off, with likely root causes

- **NEW: 7 of 12 places unpinned (P 2→1).**
  - The landmark and street-only addresses ("near Oakland Street", "East Hickory Street") and the name-only places
    go to the second pass, which made no Places call.
  - Fewer places were extracted than in round 3 (12 vs 15). This is likely Haiku variance; unclear.
- **Old: the event start is wrong (D1).**
  - Change 3's "open with the earliest item on the new first day" didn't apply. The start is the edition date at 00:00,
    not Saturday's 11:00 gates.
  - `align_job_dates` still moves the event by 366 days and the items by 364. The likely cause is that the event's
    start wasn't recognised as coming from a moved item, so the new rule never ran.
- **Small:** one item still says "Festival 2026 weekend". The rewrite changes dates but not the year inside a name
  phrase.

---

## 6. Parker County Peach Festival: event 174 (prospect 409): D2 A2 P1 S2 T2 = 9/10 (round 3: 9, round 2: 8, round 1: 6)

### What was built

**Dates (D2).**
- Name "Parker County Peach Festival".
- Sat Jul 10 2027 08:00-16:00, America/Chicago. The prospect's date is unchanged.

**Address and pin (A2).** Pin 32.76118, -97.798213, 0.22 km from the square.

**Places (P1).**
- 15 built, 15 real, 0 junk. About 11-12 of ~22 truth places.
- **Pinned:**

| Place | Distance |
|---|---|
| Main Stage (Corner of Waco & Church) | 0.19 km |
| Peach Central (119 Palo Pinto) | 0.15 km |
| Children's Area 2 (Waco & Spring) | 0.22 km |
| Barlow Hall (125 S Waco) | 0.22 km |
| Ninth Grade Center lot (1007 S Main) | 1.35 km |
| Weatherford College lot (225 College Park Dr) | 2.22 km |
| Heritage Park lot (317 Santa Fe Dr) | 0.85 km |

- The three lots are real remote lots at their own addresses, the same as round 3.
- **8 unpinned:**
  - Stage 2 ("Lot at Bridge St. & N. Waco St.")
  - Children's Area 1 ("Corner of York & Dallas St.")
  - **First Baptist Church** ("Palo Pinto St. entrance, corner of Church & Waco"; round 3: 0.24 km)
  - NW and SW Food Courts
  - Handicap Parking, First Aid + EMS and Porta-Johns. These are spread over several spots or "on the map", so no pin
    is right.
- **New place:** Handicap Parking.
- **Missing:** Doss Center, the Peach Pedal start, the Chamber, the two shuttle stops, the festival booth.

**Schedule (S2).**
- 16 items: the 14 stage items on Sat Jul 10, linked to Main Stage (7) and Stage 2 (7). The 8:14 typo is kept.
- Barlow Hall has the Fri Jul 9 drop-off (16:00-18:00) and the 20:30 pick-up deadline. Both are marked as outside the
  range.
- Each is labelled "From the 2026 schedule; the 2027 lineup isn't out yet." (checked on Tejas Classics, Sat 10:30, Main
  Stage).
- 14 of 18 timed truth items. The Peach Pedal starts are on another domain.

**Details (T2).**
- The description is current, with no label and no "ran" artefact.
- About: "The 2026 edition was the 41st annual festival; the homepage says 2027 is the 42nd", plus the 2025 and 2024
  awards.
- **FAQ:** Sat Jul 10 hours, parking and shuttles, bags, pets, cooling, lost and found, souvenirs.
- **Also present:** amenities, accessibility, policies, getting there, weather and links.
- No notes leak.

### Import facts

**Pages.** 13 of 13 entries used, all HTTP 200, with no hop, alternate or fallback.
- **Images:**
  - `2026OnlineMap.jpg`
  - `07-Bandws.jpg`
  - the AquaPools sponsor logo (3733x2986), still read as a map image (known)

**AI.** $0.0142 in total, 70.7 s, no retry.

| Call | Tokens in / out | Cost |
|---|---|---|
| Extraction | 62,586 / 15,398 | $0.0134 |
| Detail fill (1 item, 1 place) | | $0.0007 |
| Theme | | $0.0001 |

**Geocoding.** 6 geocodes and 0 Places searches.

### Improved vs round 3

- The description's date-rewrite artefact and label are gone.
- First Aid and the Porta-Johns no longer get arbitrary pins (1 km and 0.5 km off).
- Handicap parking is a place.
- The pick-up deadline is added and flagged.

### Still off, with likely root causes

- **Intersections still not pinned:** Stage 2 and Children's Area 1. First Baptist lost its pin.
  - Some "X & Y" pairs pin ("Corner of Waco & Church") and others don't, so the format isn't the cause.
  - Google likely returns a street-level result for these pairs, the street-only rule drops it, and no second pass
    retries by name. Unclear.
- **Old: the AquaPools logo is classed as a map image** (known: sponsor images with neutral file names).
- **Old: places on other pages or domains are missing:** Doss Center, Peach Pedal, the Chamber.
- **Old: the 8:14 typo is kept.** The extraction copies the source.

---

## 7. Art in the Square: event 175 (prospect 410): D2 A2 P1 S2 T2 = 9/10 (round 3: 9, round 2: 6, round 1: 9)

### What was built

**Dates (D2).**
- Name "Art in the Square".
- Fri Apr 23 2027 16:00 to Sun Apr 25 18:00, America/Chicago.
- **FAQ hours:** Fri 16:00-22:30, Sat 10:00-22:30 (booths close 21:00), Sun 11:00-18:00, plus the Kids Korner, Zone and
  Youth Art hours. These are right. The FAQ notes "(Zone 20:00 per one page)".

**Address and pin (A2).** "Southlake Town Square, Southlake Blvd (FM 1709)", pin 32.943862, -97.130139, 0.40 km.

**Places (P1).**
- 13 built, 13 real, 0 junk, none outside the area.
- **Truth match:** about 9 of 16 (56%): Main Stage, Gazebo Stage, Kids Korner, The Zone, Youth Art, Vineyard on Grand,
  The Pub, Le Bistro (with the beer tent in its text), Granite Place Garage.
- **Extra but real:** Southlake Town Square (venue), the Info tent, First Aid, Restrooms.
- **4 pinned:**
  - The venue (0.40 km)
  - Gazebo Stage ("Fountain Place, Southlake Town Square") and Le Bistro, both on the venue point
  - Granite Place Garage (550 Reserve St), 0.68 km
- **9 unpinned:**
  - Main Stage ("Southlake Town Square, near Main Street and Civic Place")
  - Kids Korner
  - The Zone ("Prospect Street by the US Post Office"; round 3: 0.38 km)
  - Youth Art Tent ("Main Street, across from Starbucks")
  - The Pub ("near Main Street"; round 3: 0.38 km)
  - Vineyard on Grand ("Grand Avenue"; round 3: 0.36 km)
  - Info tent ("near Civic Place")
  - First Aid ("Grand Avenue")
  - Restrooms
- **Missing:** Arts Alive, the CISD breezeway, a separate Beer Tent, the East and West garages, handicap parking.
- 9 of 13 unpinned: 1, as in round 3.

**Schedule (S2).**
- 24 items from the 2026 stage PDFs: Fri 4, Sat 12, Sun 8 on Apr 23-25 2027. Main Stage has 10 and Gazebo Stage 14.
- Each is labelled "From the 2026 schedule; the 2027 lineup isn't out yet.".
- **DJ Mike Barbee is now Fri 18:00-20:00, which is right** (round 3: 06:00).
- Jack Blocker Sat 15:30-17:15 and Justin Mason Sat 20:30-22:30 are right.

**Details (T2).**
- The description is current, with no label.
- **FAQ:** hours, free admission, cashless, no dogs except service dogs, free parking with Granite Place.
- **Also present:** amenities, accessibility, policies, getting there and links.
- **Small issues:**
  - Main Stage's website field is `justinmason.com`, the 2026 headliner's site.
  - The DJ item's About says "Attnd will move it to the 2027 edition days".
  - The Zone's hours carry "(per children's page; the event page lists 20:30 on Fri and Sat)".
- No notes leak.

### Import facts

**Pages.** 23 of 23 entries used, all HTTP 200, with no hop, alternate or fallback.
- **16 pages:** /, info-1, artistinfo, entertainment, youth-art-faq, artistlist-1, featured-artists,
  student-artists-1-1, children-1-1, food-vendors, beneficiary, sponsorship, new-page-1, contact-us, board, careers
  (the FAQ).
- **4 PDFs:** Festival map 2026, AITS stage schedules part 2, Gazebo stage schedule, SLTS directory. The directory
  made no junk places.
- **3 images:**
  - the Digital Kiosk food map (2500x4444)
  - the 2026 map JPEG (2500x3236)
  - **`1000px-Texas_flag_map.svg.png` (800x300)**, classed as a map image
- The stage photo is gone.

**AI.** $0.0100 in total, 59.3 s, no retry.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 33,328 / 13,583 | $0.0096 | 46.3 s |
| Detail fill (1 place) | | $0.0003 | |
| Theme | | $0.0001 | |

**Geocoding.** 3 geocodes and 0 Places searches (round 3: 12). 9 "Could not geocode" lines.

### Improved vs round 3

- The DJ's AM/PM is right.
- The "near Lululemon / across from Starbucks / near Victoria's Secret" pins 1.7-2.3 km off are gone.
- Both stages exist and the Gazebo Stage has a pin.
- The stage photo is no longer read.
- The 2026 headliner is out of the Main Stage description.
- The food-vendor list moved from the Main Stage to Le Bistro.

### Still off, with likely root causes

- **NEW: places pinned in round 3 lost their pins** (The Zone, The Pub, Vineyard, Restrooms).
  - Their landmark and street-only addresses are routed to the second pass, which made no Places call.
  - The Main Stage and the Youth Art Tent have no pin either.
- **NEW, small: a pipeline remark in attendee text.**
  - The extraction echoes the carry-over instruction ("Attnd will move it ...") into the item's About.
  - Nothing filters text that describes Attnd's own processing.
- **NEW, small: a performer's website is set on the stage.** The extraction attaches the headliner's link to the place
  he plays.
- **Small: the Texas flag map PNG is picked as a map.** The image picker matches "map" in the file name; the
  stage-photo fix doesn't cover it.
- **Old: crawl waste,** about 6 low-value pages (board, sponsorship, beneficiary, contact-us, new-page-1, artistinfo),
  above the cap of 3. These slugs aren't on the low-value list.

---

## Summary

| event | D | A | P | S | T | total | round-3 total | round-2 total | round-1 total |
|---|---|---|---|---|---|---|---|---|---|
| Cowtown Marathon (171) | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 9 | 8 |
| Mayfest (170) | 2 | 2 | 1 | 1 | 2 | 8 | 6 | 6 | 5 |
| GrapeFest (168) | 1 | 2 | 0 | 2 | 1 | 6 | 6 | 5 | 5 |
| Thin Line Fest (169) | 2 | 2 | 1 | 2 | 2 | 9 | 8 | 9 | 8 |
| Denton's Day of the Dead (172) | 1 | 2 | 1 | 2 | 2 | 8 | 9 | 9 | 8 |
| Parker County Peach Festival (174) | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 8 | 6 |
| Art in the Square (175) | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 6 | 9 |
| **group B (of 70)** | **12** (12) | **14** (14) | **6** (6) | **13** (12) | **13** (12) | **58** | **56** | **52** | **49** |

Brackets are round 3.

- Up on 2 events (Mayfest +2, Thin Line +1), the same on 4, down on 1 (Day of the Dead -1).
- By check: schedule +1, details +1, and dates, address and places unchanged.

**Failures.** None. All 7 jobs are status ok, and each prospect points to its new event.

**Total AI cost of the 7 imports: $0.0704** (round 3: $0.0707). Total import time: 436 s.

---

## Still off after round 4

### NEW regressions (worse than round 3), by events hurt

1. **The second pin pass makes no Google Places call (6 events pinned worse, plus GrapeFest's alternate search; DotD P
   2→1).**
   - Across all 7 imports there are 0 Places calls (round 3: 38).
   - Every place with a landmark, a street-only or empty address, or only a name ends "Could not geocode" with no pin:
     Thin Line 12/12, Mayfest 20/21, Art 9/13, Peach 8/15, DotD 7/12 and Cowtown 2/7 unpinned.
   - Places pinned in round 3 lost their pins: Art's Zone, Pub, Vineyard and Restrooms, Peach's First Baptist, and
     all of Thin Line's venues.
   - Root cause: the second pass (landmarks, then names, inside the footprint) is either never reached or its Places
     text search is switched off. The same helper probably feeds the GrapeFest alternate search, which also made no
     call. Which one is unclear: check whether the Places call is gated (a flag or key on dev, or an early return after
     "Could not geocode").
   - The fix did remove the wrong far pins, so the cost is unpinned places, not wrong ones.
2. **Extracted places with empty addresses (Thin Line, Mayfest).**
   - Without an address and without the second pass, nothing can place them. "A miss at the venue address takes the
     venue pin" doesn't apply to an empty address.
   - Root cause: the extraction leaves the address blank for name-only venues. Round 3 wrote "Downtown Denton, TX".
3. **Small, Art only:**
   - The pipeline remark "Attnd will move it to the 2027 edition days" is in an item's About.
   - A performer's website is on the Main Stage.
   - The Texas flag map PNG is read as a map.

### Old issues, by events hurt

1. **Crawl waste above the cap of 3 low-value pages** (Cowtown about 9, Art about 6; 2 events). The low-value slug list
   misses these race, program, board, sponsorship and beneficiary slugs.
2. **Some intersections never pin** (Peach's Stage 2 and Children's Area 1, DotD's Big Top, Cowtown's Reunite Area; 3
   events). This is likely a street-level geocode dropped by the street-only rule with no second pass; unclear.
3. **Sponsor banners and logos as map images** (Peach AquaPools, Cowtown CALF; 2 events; known).
4. **Places on unfetched pages, other domains or in prose are missing** (Cowtown parking and corrals, known; Peach's
   Doss Center, Peach Pedal and Chamber; Art's Arts Alive and East / West garages; 3 events).
5. **Old schedule files that the file-name check misses** (Mayfest's 2024 PDF behind an HTML slug: S1; Cowtown's 2024
   weather advisory, labelled). The check reads the PDF's file name, not the linking slug or the content year.
6. **The DotD start time (D1).**
   - The start is 00:00, not the 11:00 gates.
   - The event moves 366 days and the items 364.
   - Change 3's "open with the earliest item on the new first day" didn't trigger.
7. **GrapeFest, a blocked site, is prospect-only** (D1, P0, T1, by design). The unread line is missing from the MCP
   overview card and is timeline step 4, not step 1.
8. **Small, one event each:**
   - Cowtown: Sunday races at 00:00 TBC, and the wrong ZIP 76110.
   - Peach: the 8:14 typo kept.
   - DotD: the mixed "Festival 2026 weekend" item text.
   - Mayfest: the non-standard label wording, also in its description.
   - Thin Line and DotD: pages named in `not_read` were also used.
   - Thin Line and Art: source remarks such as "(2026 page)" and "per children's page" in attendee text.
