# Round 3, group B: event creator scores (dev, develop 6d8cdb9, imports Dec 4 2026 18:43-18:48 UTC)

These are scored against truth-B.md with rubric.md: D dates, A address and pin, P places, S schedule, T details, 0-2
each. The scoring follows round-1-B.md and round-2-B.md, so the rounds compare.

**Sources.** I read everything from the dev console (event, edit, locations and every location page, schedule and
sample items), plus jobs(job_id) and list_prospects. I changed nothing. Distances are haversine from the console's
coordinates to the truth points.

**Event data tool.** `event_data` does not exist on dev, so I used read_page instead.

**Jobs.** All 7 imports finished OK, with no failures. Every AI call used claude-haiku-5-5.

**Prospects.** Each one now points to its round-3 event:

| Prospect | Event |
|---|---|
| 404 Cowtown | 150 |
| 405 Mayfest | 149 |
| 406 GrapeFest | 147 |
| 407 Thin Line | 148 |
| 408 Day of the Dead | 154 |
| 409 Peach | 151 |
| 410 Art | 152 |

The round-2 events (129, 126, 127, 128, 133, 130, 131) were archived; each job logs a content push for its old event.

**Prospect dates changed by the import.** Two imports did this, and both are right per the truth:

- Thin Line (407): Mar 10-14 2027
- Art in the Square (410): Apr 23-25 2027

The other five prospects' dates are unchanged.

| Prospect | Job | Event | AI cost | Duration |
|---|---|---|---|---|
| 404 Cowtown | 5963 | 150 | $0.0101 | 69.7 s |
| 405 Mayfest | 5964 | 149 | $0.0147 | 65.3 s |
| 406 GrapeFest | 5966 | 147 | $0.0013 | 12.3 s |
| 407 Thin Line | 5971 | 148 | $0.0056 | 36.2 s |
| 408 Day of the Dead | 5978 | 154 | $0.0162 | 93.9 s |
| 409 Peach | 5980 | 151 | $0.0118 | 57.7 s |
| 410 Art in the Square | 5982 | 152 | $0.0110 | 67.0 s |

---

## Round-3 changes, checked against these 7 imports

### 1. Crash fixes

- No crash and no `result.failure`.
- Large images went through. Examples: Peach map 3229x4152, Art food map 2500x4444, Day of the Dead map 2000x1150.

### 2. Event pin vs places

- **GrapeFest fixed:** 0.49 km from Main Street (round 2: 4.6 km west).
- Thin Line's pin is now the places' consensus. It is a per-axis median, 0.18 km from the Campus Theatre.
- The other pins are unchanged and right.
- "The only place is never dropped" didn't apply. GrapeFest's fallback built no place at all, and round 2 had 1 unpinned place.

### 3. Dates

- **Week shifts hold.** Day of the Dead, Peach and Art items moved 364 days.
- **Items outside the range are marked:**
  - Day of the Dead: the Thu and Fri Cirque shows
  - Peach: the Friday drop-off
- **A 00:00 end now becomes the closing time or 23:59:**
  - Thin Line: 23:59
  - GrapeFest: 23:59
  - Mayfest: 19:00
- **A prospect with no dates takes the site's dates:** Art in the Square.
- **New problem:** Day of the Dead's event start moved by the plain 366-day gap from the first item's time, so it lands on Sat 19:00.
- **Not checked:** an item's time of day against the opening hours. Art's DJ set is stored at 06:00 AM.

### 4. Text rewritten after the shift

- Done for Peach (hours FAQ, Barlow Hall "Friday, July 9") and Day of the Dead.
- **Numeric dates are missed:** Day of the Dead keeps "Saturday, 10/24" and "Thursday 10/22".
- **Rewrite artefact:** Peach's description now says "The 2027 edition ran Saturday, July 10 ... the next edition is Saturday, July 10, 2027".
- **Label in the description:** the carry-over label is pasted into the event description of Thin Line, Peach, Art and Day of the Dead.

### 5. Schedule-only retry

- It fired once: Mayfest "0 → 30, kept the retry".
- **Problem:** the 30 items keep their 2024 dates. They are not shifted, not marked and not linked to places.
- **Carried-over lineups kept and marked:** Art (24 items), Day of the Dead (28) and Peach (15).
- **Problem:** Thin Line now carries over a two-editions-old (2024) film list, all at 00:00.

### 6. Notes leak: clean in all 7

**Fields checked:**
- Event description
- About, FAQ, amenities, accessibility, policies, getting there, weather plan and links
- Every place page
- Sampled schedule items (every Day of the Dead item; 2-4 items elsewhere)

**Wording searched for:**
- "staff notes", "Attnd records", "our records"
- "Claude's research", "fit score", "pitch", "Andrew"
- "one partner for four events", "2026-27 guide", "dates are out of date"
- "One walkable district", "chamber's general email"
- Any other sales remark

No item was invented from notes. GrapeFest's fallback built 0 items.

### 7. Blocked site

- GrapeFest stops after 2× 403 (round 2: 13 requests).
- 2 Places text searches looked for an alternate page and found none (`alternate ""`).
- The blocked host was not worked round, so the import fell back to the prospect.

### 8. Places from prose and pins

**Amenities named only in prose now become places:**
- Peach: restrooms, first aid, shuttle
- Art in the Square: info tent, first aid, restrooms, free parking
- Day of the Dead: A-Train, DCTA shuttle

**New pin problems:**
- **Intersection addresses lost good pins:** Peach Stage Two (round 2: 0.20 km) and Day of the Dead Main Stage.
- **"Near <shop>" places got another branch's pin, 1.7-2.3 km out:** Art Youth Art, Info tent and First Aid.
- **A street-only address was pinned 1.7 km off:** Cowtown start line. This is against the rule.
- Art's two stages and its beer tent are unpinned with no log line. The likely cause is the 3+-on-one-point rule.

### 9. PDFs and images

- Cowtown's PDFs are now read by content, but the parking map and race maps were never fetched.
- **Old PDFs are still used:**
  - Mayfest: the 2024 schedule
  - Cowtown: the 2024 weather advisory
  - Thin Line: the 2024 schedule. The 2025 guide was skipped by the 24-page cap.
- **The image picker now takes real maps:** Peach `2026OnlineMap.jpg`, Art's food map and festival map.
- **It still takes non-maps:**
  - Peach: a sponsor logo (AquaPools)
  - Cowtown: a text banner (CALF)
  - Art: a stage photo
  - Day of the Dead: the same map twice (the image and its thumbnail)
- Mayfest's map JPEG was skipped as "not a web page".

### 10. Crawl waste

- Duplicate URL spellings are gone.
- Art dropped from 45 to 24 entries, with no past-year beneficiary or press pages.
- **Low-value pages are still over 3:**
  - Cowtown: about 10 (other races, training, press, contact, volunteer, sustainability)
  - Art: about 6 (board, contact, sponsorship, award-winners, new-page-1, beneficiary)
- No `summary.not_read` entries. No site here uses Eventive, Sched or Eventbrite for its schedule.

---

## 1. Cowtown Marathon: event 150 (prospect 404): D2 A2 P1 S2 T2 = 9/10 (round 2: 9, round 1: 8)

### What was built

**Dates (D2).**
- Name "The Cowtown Marathon 2027".
- Fri Feb 26 2027 10:00 to Sun Feb 28 17:00, America/Chicago. This matches the prospect and the site, with the expo on Friday.
- The FAQ's expo hours are right.

**Address and pin (A2).**
- Will Rogers Memorial Center, 3401 W Lancaster. The wrong ZIP 76110 is still there.
- Pin 32.745003, -97.367142, 0.24 km from the truth.

**Places (P1).**
- 6 built, 6 real, 0 junk, 0 unpinned.
- **Pinned outside the area: the start line.**
  - Its address is "Gendy St. south of Lancaster Ave." It is now pinned at 32.75132, -97.350179, 1.6-1.7 km east.
  - Round 2 had it within 0.4 km.
- The others are within about 0.5 km:
  - Will Rogers 0.51 km
  - Exhibit Hall 0.28 km
  - Reunite area 0.43 km
  - Gear check 0.47 km
  - Shuttle (Harley & Gendy, with the hotels in its text) 0.53 km
- **Missing as places:** parking (lots and the parking map), finish line, corrals and race office.
- Truth match is about 8 of the ~25 core places, counting the 2 starts merged into 1 place, the hotels named in the shuttle text, and the Solutions Desk and Pacer booth in the Exhibit Hall's text. Round 2 was 6 places in the same spread.

**Schedule (S2).** 9 items:
- **Expo Day 1 (Fri 10:00) and Day 2 (Sat 06:00) lost their end times.**
  - Round 2 had 10:00-18:00 and 06:00-17:00.
  - Both now carry "Time to be confirmed (the website gives only the day)", which is false.
- 10K, Sat 06:00, TBC.
- **New:** Cowtown Challenge, Sat 06:00, TBC, with no place.
- Adult 5K, 7:00.
- Kids 5K, 9:45.
- Full and Half Marathon, Sun 00:00, TBC.
- Ultra, Sun 7:00. It has an odd "21+" tag.
- The overview still reports "1 overlapping set (Half & Full)".
- The races and the expo are covered, so the score is 2, as in round 2.

**Details (T2).**
- The description names the 49th race, Feb 27-28 2027.
- **FAQ:** hours, pets, packet pickup, proxy pickup, gear check, strollers, refunds.
- **Amenities:** water, shuttle, solutions desk.
- **Also present:** policies, getting there (TEXRail, bike valet), and Race Roster links.
- The weather plan cites the 2024 heat advisory, labelled as 2024.
- No parking facts, as in round 2.
- No notes leak.

### Import facts

**Pages.** The website was read: 27 fetch entries, 26 used, all HTTP 200.
- One .docx was skipped.
- No followed hop, no alternate page, no fallback.
- The home page is read once now; the duplicate spellings and blogs are gone.
- **Still read:**
  - The CALF run, Boot Trot and Candy Cane races
  - Training (two pages)
  - Press, contact, volunteer, advocates, sustainability and community pages

**Files.**
- 3 press-release PDFs: Inhale Water (2 pages), weather advisory (2024, 1 page) and Jan 14 (2 pages).
- turn-by-turn-ultra-2026 (3 pages).
- The CALF text banner (webp), classed as a "schedule/lineup/map image".
- The parking map `/13-parking-map-2/` and the race maps were not fetched.

**AI.** $0.0101 in total, 69.7 s, no schedule retry, no warnings.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 54,877 / 8,351 | $0.0091 | 32 s |
| Detail fill (2 items) | | $0.0008 | |
| Theme | | $0.0002 | |

**Geocoding.** 6 geocodes and 1 Places search.

### Improved vs round 2

- The duplicate home-page spellings and blog pages are gone.
- PDFs are detected by content.
- The scores didn't change.

### Still off, with likely root causes

- **NEW: the start line got a street-only pin 1.7 km off (P).**
  - The new name-lookup / street-only path merged "Start line" with a street description and accepted a Places or geocode hit on Gendy St.
  - Change 8 says street-only answers aren't pins, but this one passed the distance gate (under the gate radius), so nothing rejected it.
- **NEW: the expo items lost their end times and got a false "Time to be confirmed" (S quality).**
  - The likely cause is that the round-3 TBC handling now treats any item whose source line is day-only ("Friday" / "Saturday" in the expo block) as TBC. It drops the range the page also gives.
  - Root cause unclear.
- **Old: TBC items still stored at filler times** (06:00, 00:00), and the overlap check still fires on Half and Full.
  - The request asked to keep TBC items out of the clock display and the overlap check. That hasn't happened server-side.
- **Old: the parking and race maps were never fetched.**
  - They are linked from pages that weren't queued. The crawl ranks other races and press pages above `/13-parking-map-2/`.
  - The 3-page cap on low-value pages isn't holding here: about 10 low-value pages were read.
- **Old: places stay in prose (P1):** parking lots, finish, corrals.
- **Old: wrong ZIP (76110)** taken from the source and not checked against the geocode.

---

## 2. Mayfest: event 149 (prospect 405): D2 A2 P0 S1 T1 = 6/10 (round 2: 6, round 1: 5)

### What was built

**Dates (D2; round 2: 1).**
- Name "Mayfest 2027".
- Thu Apr 29 2027 15:30 to Sun May 2 19:00, America/Chicago. The end is now the closing time.
- The FAQ hours match the truth on every day: Thu 15:30-21:00 (free), Fri 15:30-22:00, Sat 10:00-22:00, Sun 11:00-19:00.

**Address and pin (A2).** Trinity Park, 2401 University Dr, 76107. The pin 32.738319, -97.359062 is on the park.

**Places (P0).**
- **0 built.** Round 2 had 1 (Trinity Park). The overview says "No locations yet".
- **Truth has about 32:** 4 entrances, 2 paid lots and a tram, 7 stages, the children's area, Oasis, market, midway, beer garden, food courts, first aid, and lost and found.

**Schedule (S1).**
- **30 items, all dated Thu May 2 to Sun May 5 2024.** They come from the 2024 Oasis / Riverbank / Art schedule PDF. Examples:
  - Fort Worth School of Art 2024-05-02 15:30-19:30
  - September Moon 2024-05-04 20:30-22:00
- They are **not shifted to 2027, not marked carried over, and not linked to a stage**, though the PDF names the stages.
- They have no description and no tags.
- Round 2 scored 2 for opening-hours items. Now there are real but stale and unmarked items: 1.

**Details (T1).**
- The description is current: 2027, 33 acres, 3 stages, 135+ vendors, free Thursday Apr 29.
- The FAQ is only the generated hours question.
- **About, amenities, accessibility, policies, getting there, weather and links are all empty.** This is despite reading `mayfest.org/festival/`, which covers gates, stages, parking, the FAQ and prices.
- No notes leak. The prospect's "dates are out of date ... weren't confirmed" text is absent.

### Import facts

**Pages.** The website was read: 18 fetch entries (9 used, 4 refused with HTTP 404, 4 skipped).
- **City page:** 200, used. It is followed to `/festival-guide` (404).
- **The root `www.mayfest.org/`: 200, used.** The round-2 fix works, and "Read the event's own site" is now true.
- **The city portal's `warrant-parking-citations`:** used.
- **Skipped as script-only:** 3 city-portal pages.
- **mayfest.org pages used:** `/festival/`, `/get-involved/`, `/support/`, `/about/`, `/sponsor/`.
- **404s:** `/eventsummary`, `tribe`, `ical`.
- **`mayfestmap2025` JPEG:** skipped as "not a web page (image/jpeg)".
- **The 2024 schedule PDF:** 2 pages, used. The old PDF was not skipped.

**AI.** $0.0147 in total, 65.3 s.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 46,717 / 6,522 | $0.0074 | 26 s |
| Schedule-only retry | 26,059 / 4,992 | $0.0053 | 17.6 s |
| Detail fill, 2 calls ("No more details found") | | $0.0009 + $0.0010 | |
| Theme | | $0.0001 | |

**Geocoding.** None.

**Log.** `task.ingest.schedule_retry` "0 → 30 (kept the retry)".

### Improved vs round 2

- The domain root is read after the dead deep link.
- The end time is the closing time (D 1→2).
- The new retry fired when the first extraction returned 0 items.

### Still off, with likely root causes

- **NEW: the retry's items bypass the date pipeline (S 2→1).**
  - The schedule-only retry result is merged after (or outside) `align_job_dates` and the carry-over marking.
  - So its items keep the source's 2024 dates, get no label, and aren't matched to places. The retry is given no place list, and the stages it names are not created.
  - The retry also reads an old PDF that change 9 should have skipped.
- **NEW: places 1 → 0 and the context fields are empty.**
  - Either "kept the second reading" replaced the whole first extraction (places and context included), or the first extraction was thin.
  - The job record doesn't show the first reading's counts, so the cause is unclear. Detail fill then found "no more details", though `/festival/` was read.
- **Old: the map is a JPEG behind an HTML link** (`/mayfestmap2025/`). It is rejected as "not a web page" instead of being read as an image.

---

## 3. GrapeFest: event 147 (prospect 406, fallback): D1 A2 P0 S2 T1 = 6/10 (round 2: 5, round 1: 5)

### What was built

**Dates (D1).**
- Thu Sep 16 2027 00:00 to Sun Sep 19 23:59, America/Chicago. The dates are right.
- The start is at 00:00 and there are no daily hours. The site was not readable.

**Address and pin (A2; round 2: 1).**
- Address "Historic Main Street District, Grapevine, Texas, USA".
- **Pin 32.934649, -97.07863, 0.49 km from Main Street.** Round 2 was 4.6 km west.

**Places (P0).** 0 built. Round 2 had 1, unpinned.

**Schedule (S2).** 0 items, and the truth has no timed schedule.

**Details (T1).**
- The description is the prospect summary verbatim.
- About adds "Organized by the City of Grapevine (Visit Grapevine)".
- One link.
- Round 2's "Visit Grapevine's 2026-27 guide" sentence is gone.
- No notes leak: "one partner for four events", "Claude's research" and "fit score" are absent.

### Import facts

**Fetch: 2 requests, both HTTP 403.**
- The seed `/grapefest/general-information`.
- The 41st GrapeFest listing `/event/.../42560/`.
- `summary.blocked`: [grapevinetexasusa.com]. Round 2 made 13 requests.

**Alternate and fallback.**
- 2 Places text searches looked for an alternate page. `alternate` is "" (none usable).
- `fell_back_to_prospect` is true. The timeline says "Read your notes".

**AI.** $0.0013 in total (extraction $0.0012 at 6,776 in / 2,091 out, plus theme $0.0001), 12.3 s.

**Geocoding.** 2 geocodes and 1 Places search.

### Improved vs round 2

- The event pin is fixed (A 1→2).
- The blocked host is left alone after 2 refusals.
- The notes-derived sourcing sentence is gone.

### Still off, with likely root causes

- **The blocked site is accepted.**
  - The alternate search (Google Places' listed websites) found nothing usable. The Places listings for GrapeFest likely point back to the blocked host.
  - So the event has only the prospect summary: no hours, places or FAQ.
- **0 places.** The fallback extraction is given only the summary ("along Historic Main Street"), and the event-level address isn't turned into a place.
  - Change 2's "the only place is never dropped" can't help when no place is extracted.

---

## 4. Thin Line Fest: event 148 (prospect 407): D2 A2 P1 S1 T2 = 8/10 (round 2: 9, round 1: 8)

### What was built

**Dates (D2; round 2: 1).**
- Wed Mar 10 2027 00:00 to **Sun Mar 14 23:59** (round 2: 00:00), America/Chicago.
- The prospect's dates were set from the site (Mar 10-14 2027), which is right.

**Address and pin (A2).**
- Address "Downtown Denton, TX (venues across the historic downtown area)".
- Pin 33.214642, -97.13121. It is a per-axis median of the places (latitude from the Campus Theatre, longitude from Denton County Brewing Co), 0.18 km from the Campus Theatre.

**Places (P1; round 2: 2).**
- 13 built, all with the address "Downtown Denton, TX" and pinned by name search.
- **7 of the truth's 11 current venues match:**
  - Campus Theatre 0.13 km
  - Rubber Gloves 0.63 km
  - Dan's Silverleaf 0.29 km
  - Harvest House 0.40 km
  - Steve's 0.31 km
  - UNT CoLab 0.15 km
  - Arts Center 0.50 km
- **Lost vs round 2:** LensProToGo Theater, KERA, PDNB Gallery, Station 222.
- **6 places come only from the 2024 schedule PDF:**
  - Andy's 0.11 km
  - Green Room 0.53 km
  - **Lawn Stage 1.59 km south**
  - Beer Alley 0.18 km
  - Denton County Brewing Co 0.25 km
  - Denton Square 0.03 km
- The result is 64% of the venues, but 6 places come from a past edition and 1 pin is likely wrong: 1.

**Schedule (S1; round 2: 2).**
- **13 items from the 2024 schedule PDF, all at 00:00 with no end.** They are spread over Wed Mar 10 to Sun Mar 14 2027.
- Each item says "From the 2024 schedule; the 2027 lineup isn't out yet. Time to be confirmed...".
- About says "Schedule shown is from the 2024 festival (April 24-28, 2024)".
- All items are linked to places.
- **Truth:** there are no extractable 2027 items, and the film lineup changes every year. Round 2 correctly built 0 from the same PDF.
- These are untimed items from two editions back, so not the published schedule: 1.

**Details (T2).**
- The description is current: Mar 10-14 2027, free, wristband. It also ends with the carry-over label.
- **Also present:**
  - About: 2007, strands, awards
  - FAQ: free / $10 / VIP $99, wristband and ID, partner hotels, 12 and under, 21+
  - Accessibility, policies (the site's own registration terms), getting there and links
- **Missing:** "pickup starts the day before".
- No notes leak: "pitch soon" and "Claude's research" are absent.

### Import facts

**Pages.** The website was read: 12 fetch entries, all HTTP 200, with no hop, alternate or fallback.
- **10 pages used:** home, festival-map, archived-events, passes, about, hotels, live/streams, support, donate, sponsors.
- **2025 festival guide PDF:** 81 pages, skipped over the 24-page cap.
- **2024 schedule PDF:** 1 page, used.

**AI.** $0.0056 in total, 36.2 s, no warnings, no retry.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 15,223 / 8,359 | $0.0051 | 29 s |
| Detail fill (2 places) | | $0.0004 | |
| Theme | | $0.0001 | |

**Geocoding.** 3 geocodes and 6 Places searches.

### Improved vs round 2

- The 23:59 end (D 1→2).
- The prospect's dates were set from the site.
- The event pin is the places' consensus.

### Still off, with likely root causes

- **NEW: a stale, untimed carry-over (S 2→1).**
  - Change 5 now keeps a past lineup whenever the event is dated to the next edition. It doesn't check that the lineup is from the latest past edition, or that it has times.
  - The 2025 guide, the latest edition, was skipped by the 24-page PDF cap, so the 2024 one-page grid was the only schedule source.
  - Film-festival lineups don't carry over. A carry-over two editions old with every item TBC should be dropped or held for review.
- **NEW: current venues replaced by 2024 ones (P 2→1).**
  - The 2024 PDF's venues (Lawn Stage, Beer Alley, Green Room, Denton Square) crowd out the site's 2027 venue list.
  - Only 13 places were built where round 2 had more. Likely extraction variance on Haiku plus the 2024 grid pulling attention. Unclear.
- **Lawn Stage pinned 1.6 km south.** A name search hit for a generic name; it passed the distance gate because the gate radius is several km.
- **The label is pasted into the event description**, not just the items.

---

## 5. Denton's Day of the Dead Festival: event 154 (prospect 408): D1 A2 P2 S2 T2 = 9/10 (round 2: 9, round 1: 8)

### What was built

**Dates (D1; round 2: 2).**
- **Start Sat Oct 23 2027 19:00** (round 2: 11:00). End Sun Oct 24 17:00, America/Chicago.
- The prospect's dates are Oct 23-24 2027 (inferred), unchanged.
- **How the start time went wrong.** The job says "Moved the event and its schedule 366 days later". The source's first item is the private Cirque show on Thu Oct 22 2026 at 19:00, and that plus 366 days gives Sat Oct 23 2027 19:00. The items themselves moved 364 days.
- So Saturday's 11:00-19:00 programme sits before the event's start.
- The FAQ hours are right ("Saturday, October 23: 11:00 to 21:00"). Start time wrong: 1.

**Address and pin (A2).** Downtown grounds; pin 33.213483, -97.130281, 0.13 km.

**Places (P2).**
- 15 built, 15 real, 0 junk, 0 outside the area. About 13 of 15 truth places match.
- **4 unpinned:**
  - **Main Stage** (Industrial & Mulberry). Round 2 pinned it correctly; there is no log line.
  - Coffin Races Raceway ("Could not geocode")
  - Pit Row ("Could not geocode")
  - **First Aid** ("Ignoring geocode 4.4 km"). Round 2 pinned it.
- **Stacked or borrowed pins:** Community Stage and Pinebox Derby share the Arts Center point. Puppet Theatre sits on the Campus Theatre's exact point (0.51 km).
- **New real places:** the downtown A-Train station (0.30 km) and the DCTA free shuttle (604 E Hickory, 0.32 km).
- Missing: the parade route, and Denton PD (in the FAQ).

**Schedule (S2).**
- All 28 items moved 364 days to Thu Oct 21 to Sun Oct 24 2027, each labelled "From the 2026 schedule; the 2027 lineup isn't out yet.".
- The Thursday and Friday Cirque shows are marked "Moved ... onto a day outside the next edition's dates: check it."
- The Costume Contest is now at the Community Stage (fixed).
- Festival Gates Open has no place.

**Details (T2; round 2: 1).**
- The description says 2027 and carries the label.
- **Also present:**
  - About: 2011 and 2009 history, a labelled "In 2025 ... 40,000 visitors", beneficiaries
  - FAQ: hours (right weekday and date), cost, parking, shuttle, dogs, drones, lost and found with the PD address, wheelchairs, rain or shine
  - Amenities, accessibility, policies, getting there, weather plan and links
- **Residual stale numeric dates:** Main Stage hours "Saturday, 10/24, 11:00 AM to 9:00 PM"; item 24555 "Thursday 10/22, 7:00 PM".
- Pit Row's menu holds vendor booth fees ($100-$300).
- No notes leak.

### Import facts

**Pages.** The website was read: 17 fetch entries, with no hop, alternate or fallback.
- **13 pages used:** home, schedule, events, vendors, 5 event pages, about, partner-registration-2, volunteers, donate.
- **`tribe`:** 404.
- **`ical`:** "no events".
- **2 map PNGs:** 2000x1150 and its 1024 thumbnail, so the same map twice.
- Round 2's 2024 playbill PDF and the `/about` duplicate are gone.

**AI.** $0.0162 in total, 93.9 s, no retry.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 37,881 / 16,674 | $0.0116 | 61 s |
| Detail fill, 2 calls (14 items, 3 places) | | $0.0026 + $0.0017 | |
| Theme | | $0.0003 | |

**Geocoding.** 7 geocodes and 10 Places searches.

### Improved vs round 2

- Text dates moved with the shift (T 1→2).
- Items outside the range are flagged.
- The Costume Contest is linked.
- Transit stops became places.

### Still off, with likely root causes

- **NEW: the event start comes from the shifted first item (D 2→1).**
  - The event's own start is moved by the plain day gap (366 days) from the source's first item time, a private Thursday show at 19:00. It should come from the public opening of the next edition's main day.
  - The items are shifted by 364 days, so the two shifts disagree. It looks like separate code paths for the event and the items in `align_job_dates`.
- **NEW: Main Stage and First Aid lost their pins.**
  - Change 8's "street-only answers aren't pins / look up by name" path drops the intersection geocode (Industrial & Mulberry). The name search then fails ("Main Stage" is generic).
  - First Aid's name search lands 4.4 km out and is ignored.
- **Old / partial: the text rewrite misses numeric M/D dates** ("10/24", "10/22").
- **Old: the image picker reads the same map twice** (full size and thumbnail). There is no dedupe by image identity.

---

## 6. Parker County Peach Festival: event 151 (prospect 409): D2 A2 P1 S2 T2 = 9/10 (round 2: 8, round 1: 6)

### What was built

**Dates (D2).**
- Sat Jul 10 2027 08:00-16:00, America/Chicago.
- The FAQ hours are "Saturday, July 10: 08:00 to 16:00" (round 2: the stale "Saturday, July 11").
- The prospect's date is unchanged and right.

**Address and pin (A2).** "Historic Downtown Weatherford, Weatherford, TX 76086". Pin 32.76118, -97.798213, 0.22 km from the square.

**Places (P1): 15 built, 15 real, 0 junk, 4 unpinned, 2-3 doubtful pins.**

Close to the square:

| Place | Distance |
|---|---|
| Main Stage (Waco & Church) | 0.19 km |
| Peach Central (119 Palo Pinto, with the souvenir booth) | 0.15 km |
| Children's Area 2 (Waco & Spring) | 0.22 km |
| First Baptist Church (cooling gym, diaper station) | 0.24 km |
| Barlow Hall (food-competition drop-off) | 0.22 km |

The three remote lots, each with its own address:

| Lot | Distance |
|---|---|
| Ninth Grade Center | 1.35 km |
| Weatherford College | 2.22 km |
| Heritage Park | 0.85 km |

- **Unpinned:**
  - **Stage Two** (lot at Bridge & N Waco). Round 2 pinned it 0.20 km away; the log now says "Ignoring geocode ... 4.1 km".
  - Northwest and Southwest Food Courts: 3.8 km away, ignored, as in round 2.
  - "Free air-conditioned school bus shuttle": 3.1 km away, ignored.
- **Doubtful pins:**
  - Children's Area 1 (York & Dallas): 1.41 km ESE. Round 2 put it at the square (0.02 km). Can't verify without the map, but other festival spots on Dallas and York St are in the festival area.
  - "First Aid and EMS stations": pinned on a business at 614 Fort Worth Hwy, 0.97 km E. The text says only "marked on the festival map".
  - "Porta-Johns": one pin (321 W Oak St, 0.50 km) for 5 restroom spots.
- Round 2's pinned "Shuttle Stop at W. Oak & Waco" is no longer its own place.
- **Missing:** Doss Center, the Peach Pedal start (Weatherford HS, 76087), handicap parking, the Heritage Park shuttle stop, the Chamber.
- About 11-12 of ~22 (50-55%): 1.

**Schedule (S2).**
- 15 items: all 14 stage items on Sat Jul 10 2027 (the site's 8:14 typo kept), linked to Main Stage (7) and Stage Two (7). Each is labelled "From the 2026 schedule".
- The food-competition drop-off is on Fri Jul 9, 16:00-18:00, at Barlow Hall. It is labelled "Moved ... onto a day outside the next edition's dates: check it." (new).
- Missing: the 4 Peach Pedal starts, which are on another domain.
- 14 of 18 timed items match.

**Details (T2; round 2: 1).**
- **The description's dates are current, but it reads oddly:** "The 2027 edition ran Saturday, July 10, 8:00 am to 4:00 pm; the next edition is Saturday, July 10, 2027. (From the 2026 schedule; the 2027 lineup isn't out yet.)"
- About: the Chamber, second Saturday in July, 50,000+, the 2025 and 2024 awards (historical, correctly dated).
- **FAQ:** hours, free parking and shuttles from 3 lots, pets, bags and coolers, cooling off, lost and found.
- **Amenities:** restrooms with locations, water, first aid, info, shuttle.
- **Also present:** accessibility (handicap parking quadrants, the Ninth Grade Center shuttle), policies, getting there (I-20 exits, lot addresses, shuttle stops), weather plan and links.
- Barlow Hall and the drop-off item now say "Friday, July 9" (round 2: "Friday, July 10").
- No ticket price, which the truth marks as third-party.
- No notes leak: "Claude's research", the date note, "fit score" and "chamber's general email" are absent.

### Import facts

**Pages.** The website was read: 13 fetch entries, all HTTP 200 and used, with no hop, alternate or fallback.
- **10 pages,** including the `component/content` duplicate, `site-search.html`, `sitemap.html`, `photos.html` and `sponsors.html`.
- **3 images:**
  - **`2026OnlineMap.jpg` (3229x4152), now read**
  - `07-Bandws.jpg` (1200x422)
  - **AquaPools sponsor logo (3733x2986), still read as a map image**

**AI.** $0.0118 in total, 57.7 s, no retry.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 62,586 / 10,605 | $0.0110 | 38 s |
| Detail fill (1 item, 1 place) | | $0.0007 | |
| Theme | | $0.0001 | |

**Geocoding.** 14 geocodes and 6 Places searches. 4 "Ignoring geocode" lines.

### Improved vs round 2

- Edition dates in the text moved with the shift (T 1→2).
- The real map JPG is read.
- Restrooms, first aid and the shuttle became places.
- The out-of-range drop-off is flagged.
- 2 of round 2's 3 sponsor logos are gone.

### Still off, with likely root causes

- **NEW: Stage Two lost its intersection pin.**
  - Same as Day of the Dead's Main Stage: the intersection address is now treated as street-only and looked up by name. "Stage Two Weatherford" hits something 4.1 km out, and the guard drops it.
- **NEW: amenity places get arbitrary pins.**
  - "First Aid and EMS stations" (a business 1 km east) and "Porta-Johns" (one point for 5 spots) were name-searched from generic names.
  - A place with several spots or "marked on the map" should stay unpinned.
- **NEW: the text-rewrite artefact in the description.**
  - The rewrite swapped "2026" and "July 11" but kept "ran" (past tense), so the 2027 edition reads as already held.
  - The carry-over label is also pasted into the event description.
- **Old: Children's Area 1 pin unstable** between runs (0.02 km, then 1.41 km). The cause is unclear: the geocoder's choice for "York St & Dallas St" changes.
- **Old: places from other domains and pages missing** (Doss Center, Peach Pedal start).
- **Old: a sponsor logo still classed as a map image** (AquaPools 3733x2986). The image picker still doesn't reject sponsor or logo file names.

---

## 7. Art in the Square: event 152 (prospect 410): D2 A2 P1 S2 T2 = 9/10 (round 2: 6, round 1: 9)

### What was built

**Dates (D2).**
- Name "Art in the Square 2027".
- Fri Apr 23 2027 16:00 to Sun Apr 25 18:00, America/Chicago.
- **The prospect had no dates; the import set them from the site** (Apr 23-25 2027), which is right.
- The FAQ hours are right, including the 21:00 booth close and the Kids Korner, Zone and Youth Art hours.

**Address and pin (A2).** "Southlake Town Square, Hwy 1709 / Southlake Blvd, Southlake, TX". Pin 32.943862, -97.130139, 0.40 km.

**Places (P1; round 2: 0).**
- 14 built, 14 real, **0 junk.** None of the SLTS-Directory stores or restaurants became places.
- **Unpinned (4):**
  - **Main Stage** and **Gazebo Stage**, both stages
  - The Gazebo Beer Tent
  - Le Bistro ("Ignoring geocode 10.4 km")
  - The three without a log line likely hit the new 3+-on-one-point rule, since all had Town Square / Fountain Place addresses.
- **Pins within about 0.7 km:**
  - The Pub 0.38 km
  - Vineyard on Grand 0.36 km
  - The Zone (Prospect St by the post office) 0.38 km
  - Granite Place Garage (550 Reserve St) 0.68 km
  - Restrooms (1400 Main St) 0.26 km
  - Free parking (Town Square lots and garages) 0.40 km, on the event pin
- **Pins outside the square:**
  - Kids Korner 0.80 km, borderline
  - **Youth Art Exhibit 1.67 km west** ("across from Starbucks")
  - **Volunteers & Information Tent 2.28 km west** ("near Lululemon")
  - **First Aid Station 2.34 km east** ("near Victoria's Secret")
- **Truth match:** Main, Gazebo, Kids Korner, The Zone, Youth Art, Vineyard, Beer Tent, The Pub, Le Bistro, Granite Place. That is 10 of 16 (62%).
- **Missing:** Arts Alive, the CISD breezeway, artist booths, the East and West garages, handicap parking.
- 7 of 14 places are unpinned or pinned off the square: 1.

**Schedule (S2; round 2: 0).**
- 24 items from the 2026 stage PDFs moved 364 days onto Fri Apr 23 to Sun Apr 25 2027. Each is labelled "From the 2026 schedule; the 2027 lineup isn't out yet."
- Main Stage has 10 items and Gazebo Stage 14.
- The page's two timed items are right: Jack Blocker Sat 15:30-17:15 and Justin Mason Sat 20:30-22:30, Main Stage.
- **One wrong time:** DJ Mike Barbee is stored Fri **06:00-08:00 AM**. It should be PM: round 2's Main Stage hours said "Friday 6:00-10:30 pm". It sits 10 hours before the opening and is not flagged.
- Scored like Day of the Dead and Peach: a shifted, marked, linked carry-over gets 2.

**Details (T2).**
- The description is current, with the label appended.
- About: since 2000, 150+ artists, volunteers, 76 charities, $3M.
- **FAQ:** hours, free admission, cashless, no dogs except service animals, parking with Granite Place.
- **Also present:** amenities, accessibility, policies (21+, alcohol only in the area), getting there and links.
- **Small issues:**
  - The Main Stage text names "headliner Justin Mason on Saturday night" (2026's, unmarked in the place text).
  - The Main Stage's About lists the food vendors.
- No notes leak: "One walkable district rather than several venues", "Claude's research" and "expect late April" are absent.

### Import facts

**Pages.** The website was read: 24 fetch entries (round 2: 45), all HTTP 200 and used, with no hop, alternate or fallback.
- **17 pages,** including `/careers` (the FAQ), `/board`, `/contact-us`, `/sponsorship`, `/award-winners`, `/new-page-1` and `/beneficiary`.
- **4 PDFs:**
  - Festival map 2026
  - `AITS-stage-schedules-2026-for-print_Part2`
  - `Gazebo-Stage-Schedule-3`
  - `SLTS-Directory` (the Town Square store directory; it made no junk places)
- **3 images:**
  - The stage photo (2500x1875), classed as a schedule/map image
  - The Digital Kiosk food map (2500x4444)
  - The 2026 festival map JPEG (2500x3236)
- The past-year beneficiary and press pages, the grant PDF and the artist photo from round 2 are gone.

**AI.** $0.0110 in total, 67.0 s, no warnings, no retry.

| Call | Tokens in / out | Cost | Time |
|---|---|---|---|
| Extraction | 35,981 / 12,891 | $0.0095 | 45.6 s |
| Detail fill, 2 calls (1 item, 2 places) | | $0.0006 + $0.0008 | |
| Theme | | $0.0001 | |

**Geocoding.** 3 geocodes and 12 Places searches.

### Improved vs round 2

- The lineup is carried over and marked (S 0→2).
- Places went from 1 to 14 with no retail junk (P 0→1).
- The prospect's dates were set from the site.
- The crawl dropped from 45 to 24 entries.

### Still off, with likely root causes

- **NEW: "near <shop>" landmarks pinned to other branches 1.7-2.3 km away.**
  - Places described relative to a chain store are name-searched as that store, and Google returns a branch elsewhere in Southlake.
  - The distance gate passes them: it ignored only the 10.4 km hit, so its radius is far wider than a 0.5 km venue.
  - Root causes: a fixed gate radius not scaled to the venue's footprint, and landmark phrases used as the search term.
- **NEW: both stages unpinned.**
  - Probably the 3+-on-one-identical-point rule, because all three got the Town Square point. No log line says so.
  - The stages need a name search within the venue ("Gazebo, Southlake Town Square") or the festival map's positions instead.
- **NEW: the AM/PM misread isn't caught.**
  - The range check from change 3 compares days, not times, so an item at 06:00 on a day that opens at 16:00 passes.
- **Old: the 2026 headliner in place text** isn't labelled. The rewrite and label apply to items, not to place descriptions that mention a past act.
- **Old: crawl waste.** 6 low-value pages, above the 3-page cap, and the stage photo picked as a "schedule/map image". The image picker matches "Stage" in the file name.

---

## Summary

| event | D | A | P | S | T | total | round-2 total | round-1 total |
|---|---|---|---|---|---|---|---|---|
| Cowtown Marathon (150) | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 8 |
| Mayfest (149) | 2 | 2 | 0 | 1 | 1 | 6 | 6 | 5 |
| GrapeFest (147) | 1 | 2 | 0 | 2 | 1 | 6 | 5 | 5 |
| Thin Line Fest (148) | 2 | 2 | 1 | 1 | 2 | 8 | 9 | 8 |
| Denton Day of the Dead (154) | 1 | 2 | 2 | 2 | 2 | 9 | 9 | 8 |
| Parker County Peach Festival (151) | 2 | 2 | 1 | 2 | 2 | 9 | 8 | 6 |
| Art in the Square (152) | 2 | 2 | 1 | 2 | 2 | 9 | 6 | 9 |
| **group B (of 70)** | **12** (11) | **14** (13) | **6** (6) | **12** (12) | **12** (10) | **56** | **52** | **49** |

Brackets are round 2.

Up on 3 events (Art +3, GrapeFest +1, Peach +1), the same on 3, and down on 1 (Thin Line -1). By check: dates +1, address +1, places 0, schedule 0, details +2.

### Failures

None. All 7 jobs finished OK, with no `result.failure`.

### AI cost

**$0.0707** for the 7 imports (round 2: $0.0580; round 1: $0.0663), every call claude-haiku-5-5:

| Event | AI cost |
|---|---|
| Cowtown | $0.0101 |
| Mayfest | $0.0147 |
| GrapeFest | $0.0013 |
| Thin Line | $0.0056 |
| Day of the Dead | $0.0162 |
| Peach | $0.0118 |
| Art in the Square | $0.0110 |

The rise comes from the Mayfest schedule retry ($0.0053) and a larger Day of the Dead detail fill.

### Notes-leak check

Clean on all 7.
- No prospect-note wording in any attendee-facing field (event, context, place pages, sampled items).
- No "staff notes", "Attnd records" or "our records".
- No items made from notes.

---

## Still off after round 3 (ranked by events hurt)

### NEW regressions (introduced or exposed by the round-3 changes)

1. **Place pins from the new name-lookup / street-only rules (4 events: Art, Peach, Day of the Dead, Cowtown; holds Art at P1).**
   - **Intersection addresses** ("Lot at Bridge & N Waco", "Industrial & Mulberry") are no longer geocoded as intersections. They go to a name search that fails, so Peach's Stage Two and Day of the Dead's Main Stage lost good pins.
   - **Landmark-relative places** ("near Lululemon", "across from Starbucks", "near Victoria's Secret") are pinned to other branches 1.7-2.3 km away. Generic amenity names land on a business 1 km out ("First Aid and EMS stations").
   - **A street description got a pin** 1.7 km off (Cowtown's start line), though street-only answers shouldn't be pins.
   - **Probably the 3+-on-one-point rule** unpinned both Art stages, with no log line.
   - **The distance gate** is a fixed radius of several km, too wide for compact venues.
2. **Carry-over and retry outputs skip parts of the date pipeline (3 events: Mayfest, Thin Line, Art; -2).**
   - Mayfest: the schedule-only retry's 30 items keep their 2024 dates, with no label and no places (S 2→1). Places and context are empty after "kept the second reading".
   - Thin Line: a two-editions-old (2024) film list carried over with every item at 00:00 TBC, because the 2025 guide was skipped by the 24-page cap. Its 2024 venues displaced current ones (S 2→1, P 2→1).
   - Art: an AM/PM misread (DJ at 06:00) isn't caught, because the range check compares days, not hours.
3. **Event start shifted by the plain day gap from the first item (1 event: Day of the Dead; -1).**
   - The event start is 19:00, taken from a private Thursday show moved 366 days.
   - The items were moved 364 days, and Saturday's gates open at 11:00.
4. **Text rewrite artefacts (4 events: Peach, Day of the Dead, Thin Line, Art; 0 points).**
   - Peach's description says the 2027 edition "ran" on Jul 10.
   - Numeric dates ("10/24", "10/22") are not rewritten.
   - The carry-over label is appended to the event description.
   - Past headliners in place text are unmarked.
5. **False "Time to be confirmed" on items with a time range (1 event: Cowtown; 0 points).**
   - The expo days lost their 10:00-18:00 / 06:00-17:00 ranges.

### Old issues still open

1. **Places missing or left in prose (5 events: Cowtown, Mayfest, GrapeFest, Peach, Art).**
   - Cowtown: parking, finish, corrals.
   - Mayfest: 0 places although the site's festival page was read.
   - GrapeFest: 0 places on the fallback.
   - Peach: Doss Center, Peach Pedal start, handicap parking.
   - Art: Arts Alive, garages, handicap parking.
2. **File and image selection (5 events: Cowtown, Mayfest, Peach, Art, Day of the Dead).**
   - Cowtown's parking and race maps are never fetched.
   - Mayfest's map JPEG is rejected as "not a web page".
   - Old PDFs are still read: Mayfest 2024, Cowtown 2024.
   - Non-maps are taken as map images: a sponsor logo (Peach), a text banner (Cowtown), a stage photo (Art).
   - The same image is read twice (Day of the Dead).
3. **Crawl waste over the cap (2 events: Cowtown about 10 low-value pages, Art about 6).**
4. **"Time to be confirmed" items stored at filler times and counted as overlapping (1 event: Cowtown).**
5. **Blocked official site with no usable alternate (1 event: GrapeFest; accepted).**
   - No hours, places or FAQ beyond the prospect summary.
6. **Small source errors kept:** Cowtown's wrong ZIP 76110, Peach's "8:14" typo.
