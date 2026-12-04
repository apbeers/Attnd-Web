# Round 1, group B: event creator scores (dev, read Dec 4 2026)

Scored against truth-B.md with rubric.md (D dates, A address/pin, P places, S schedule, T details; 0-2 each).
Data read from the dev console (event, edit, locations, schedule, sample location pages), the import jobs and the
prospects list. Read-only: nothing was changed. All seven jobs used claude-haiku-5-5 and finished "ok".

Job ids: Cowtown 5178, Mayfest 5186, GrapeFest 5143, Thin Line 5163, Day of the Dead 5160, Peach 5154,
Art in the Square 5174. Distances below are computed from the console coordinates vs the truth file's approximate
coordinates.

---

## 1. Cowtown Marathon: event 119 (prospect 404): D1 A2 P1 S2 T2 = 8/10

**What was built**
- Name "The Cowtown Marathon Weekend 2027". Start Fri Feb 26 2027 10:00 (expo opening), **end time empty**,
  America/Chicago. Prospect dates Feb 26-28 2027 (match the site). Console flags "2 schedule items outside the event's
  dates" (Sunday items) because there is no end.
- Address "3401 W. Lancaster Ave., Fort Worth, TX 76110" (the expo hall address, with the site's wrong ZIP 76110).
  Pin 32.744628, -97.363304, about 0.5 km from Will Rogers Memorial Center. Fine.
- Places: 5 built, 5 real, 0 junk, 0 without pin, 0 outside the area (sampled: Gear Check 32.7440,-97.3706; shuttle
  pickup 32.7423,-97.3685). Truth: about 25 core places (42 with spectator spots). Built: Will Rogers Memorial
  Center, Amon G. Carter Exhibit Hall, Gear Check (Swine Barn), Reunite Area (South Lot), Hotel Shuttle Pickup
  (Harley & Gendy). Missing: both Gendy St start lines, finish line, corrals, spectator stands, the 7 hotel pickups
  (listed only as text), all 5 parking lots, Solutions Desk / Pacer Booth (Solutions Desk is in amenities), Cowtown
  Office, all 17 spectator spots. 5/25 = 20% (28% if the hotel pickups are not counted separately): borderline 1.
- Schedule: 7 items, all on the right 2027 days, all linked to places: Expo Fri 10-6 and Sat 6-5 (Exhibit Hall),
  hotel shuttles Sat 5:15-6:30 and Sun 5:00-6:30, Adults 5K Sat 7:00, Kids 5K Sat 9:45, Ultra Sun 7:00 (all at Will
  Rogers). The job's extraction found 10 items; 3 were not created. **Missing: 10K, Half and Full Marathon** (the
  headline Sunday races). The Ultra's 7:00 start is not on the site per truth (Race Roster gives 7:00 as the day's
  start); unclear where it came from. About 7 of ~10 assemblable items: 2.
- Details: current (49th annual, 2027 virtual window Jan 8 - Mar 31 2027, Cowtown Challenge). FAQ covers expo
  hours and place, proxy pickup, pets, strollers, gear-check bag rules, cutoffs; policies, shuttles, weather,
  amenities (water every 1.5 mi, Solutions Desk). Gaps: parking lots and prices ("Parking map on the website" only),
  registration/prices, RaceSafe form.

**Import facts**: website read. 32 pages, 5 files, $0.0106 (74,855 tokens; main call 57,679 in / 9,447 out),
claude-haiku-5-5, 158 s. The crawl alone took about 117 s (16:45:15 to 16:47:12), close to MAX_SECONDS 120. Watched
pages include 9 blog posts (sweat rate, running shoes, cross-training...); the parking map page
(/13-parking-map-2/) and Race Roster are not among them. Detail fill ran ("No more details found"). No geocode
warnings.

**Misses and likely root causes**
- End time not set (D): extraction gave only a start; `align_dates` shifts the start but does not set the end from the
  prospect's end_date. Also causes the "items outside the event's dates" warning and the home-page "no end time" block.
- 10K / Half / Full missing (S): 10 items extracted, 7 created, so 3 were dropped. Most likely they had no parseable
  start_time (the site gives no per-race times) and `diff.py:622` skips items without one rather than keeping them
  untimed or using the day's 7:00 start. Race Roster (off-host) was apparently not read (not in watched pages).
- Few places (P): extraction emitted only the 5 places with prose descriptions; parking lots, start lines, finish,
  corrals and hotel pickups stayed as text (getting-there prose) or were not seen. The parking map page was likely not
  reached because the crawl spent its page/time budget on blog posts (same-host, depth-2 crawl with no relevance
  ranking).
- Address ZIP 76110 copied verbatim from the site's /expo/ page (site error); harmless for the pin.

---

## 2. Mayfest: event 116 (prospect 405): D1 A2 P0 S1 T1 = 5/10

**What was built**
- Start Thu Apr 29 2027 15:30, **end empty**, America/Chicago. Prospect dates Apr 29 - May 2 2027 (match mayfest.org's
  2027 dates). Opening times (3:30 / 3:30 / 10:00 / 11:00) come from the city page's **2023** listing and happen to
  match 2027; closing times (9 / 10 / 10 / 7 pm) are missing.
- Address "2401 University Drive, Fort Worth 76107", pin 32.738319, -97.359062: exactly Trinity Park. Good.
- Places: 1 built (Trinity Park), 1 real, 0 junk, pin fine. Truth about 32 (gates, 7 stages, areas, first aid, lost &
  found, 2 parking lots, tram, bike rack...). 1/32 = 3%.
- Schedule: 4 items, one per day, all at Trinity Park: "Mayfest opens" Thu 3:30 pm, Fri 3:30 pm, Sat 10:00 am, and
  **"Mayfest closes (Sunday)" at 11:00 am**, which is wrong (11:00 is Sunday's opening; it closes at 7 pm). No end
  times. Truth has no 2027 timed schedule, so opening hours alone would be acceptable; scored 1 for the wrong Sunday
  item and the 2023 sourcing.
- Details: thin and partly stale. Description says the dates are "per Attnd's records"; FAQ answer gives "start times
  ... for the 2023 edition"; about cites a park-closure news item. No tickets/prices, cashless, Thursday-free, dogs,
  banned items, gates, parking lots, tram.

**Import facts**: website read, but only the city site. Source URL
fortworthtexas.gov/departments/public-events/events/mayfest. 37 pages, 5 files, $0.0097 (83,751 tokens),
claude-haiku-5-5, 48 s (crawl 26 s). The 25 watched pages are city-portal pages (salary schedule, West Nile map,
fire member-services map, library programs, district map...). mayfest.org was never read. No detail fill step, one
location geocoded.

**Misses and likely root causes**
- Wrong source (P, S, T): the prospect's website is the city's listing page, which is stale (2023) and whose "read
  more" link goes to an unrelated site (per truth). The official mayfest.org is on another host and not linked, so the
  same-host crawler could never reach it; nothing in the pipeline looks for the official site when the given URL is a
  third-party listing.
- Crawl budget wasted (P, T): the crawler followed the city portal's global navigation (37 unrelated pages), with no
  relevance filter.
- End time not set (D): same cause as Cowtown (start only; prospect end_date unused).
- Sunday item mislabeled (S): extraction turned the 2023 "start times" list into "opens/closes" items and called
  Sunday's 11:00 start a closing.

---

## 3. GrapeFest: event 101 (prospect 406): D1 A1 P0 S2 T1 = 5/10

**What was built**
- Start Thu Sep 16 2027 **00:00**, **end empty**, America/Chicago. Prospect dates Sep 16-19 2027 (match the site).
  No daily hours (truth: Thu 11-10, Fri 11-11, Sat 11-11, Sun 11-6).
- Address "Historic Main Street District, Grapevine, Texas" (names the area). **Event pin 32.942594, -97.127092 is
  about 4.6 km west of Main Street** (truth 32.939, -97.078). The one place has a good pin (32.935583, -97.078393,
  about 0.4 km from truth), so the event pin and its own place disagree by 4.6 km.
- Places: 1 built (Historic Main Street District), real, pin fine. Truth about 27 (3 gates, stages, Champagne Terrace,
  GrapeStomp, carnival, Rest Station, rideshare, 4 free and 5 paid lots, TEXRail). 1/27 = 4%.
- Schedule: 0 items. Truth: no timed schedule published, so 0 is right (2).
- Details: thin. A two-sentence generic description (correct), about cites Visit Grapevine's guide. No FAQ, prices,
  no-pets rule, parking, shuttles, gates.

**Import facts**: **fell back to prospect fields**. "Couldn't read any web pages" about 0.1 s after start, then "the
website gave nothing (No content could be retrieved from that URL.); importing from the prospect's details". Source
URL www.grapevinetexasusa.com/grapefest/general-information. 0 pages, 0 files, $0.0012 (8,805 tokens),
claude-haiku-5-5, 12.5 s. Only 1 watched page.

**Misses and likely root causes**
- Fetch blocked (P, T, D hours): truth says a plain fetch of this exact host worked for the researcher, but the dev
  fetcher got nothing within ~100 ms. That speed points to an immediate refusal (a WAF/bot block of the
  "AttndStudio/1.0" user agent or of Heroku's IPs) rather than a timeout or a JS-only page. Exact status unclear: the
  log keeps only "No content could be retrieved".
- Fallback path is thin by design: detail fill is skipped on the fallback path, so only prospect facts were used.
- Event pin off by 4.6 km (A): the event pin comes from the Geocoding API on "name + address" with no region bias and
  no check against the prospect city or the event's own place pins. What it matched is unclear.
- End time / hours (D): start set to 00:00 from the prospect date (no hours known), end not set from the prospect's
  end_date.

---

## 4. Thin Line Fest: event 109 (prospect 407): D1 A2 P1 S2 T2 = 8/10

**What was built**
- Name "Thin Line Fest 2027". Start Wed Mar 10 2027 **00:00**, **end empty**, America/Chicago. Prospect has no dates;
  the dates come from the home-page header (Mar 10-14, 2027), which the description quotes, yet the end was not set.
  Daily hours are not published (truth), so 00:00 is acceptable.
- Address "Downtown Denton, Texas", pin 33.216586, -97.132411, about 0.2 km from the Campus Theatre hub. Good.
- Places: 11 built, **11 real, 0 junk** (exactly the site's 11 venues). Truth 11 (+ an unlocated wristband pickup).
  Pins:
  - Good (5): Campus Theatre 214 W Hickory; Rubber Gloves 411 E Sycamore; Steve's Wine Bar 111 Industrial; Station
    222 222 S Elm; PDNB Gallery 101 S Locust (plausible, in downtown).
  - Wrong building (1): "Arts Center" pinned at "214 W Hickory St 2nd floor" (the Campus Theatre's address); truth
    suggests Patterson-Appleton Arts Center, 400 E Hickory.
  - Outside the event area (1): LensProToGo Theater pinned at 3220 Town Center Trail (the company's office, about
    3.5 km west of the square).
  - **No pin (4)**: Dan's Silverleaf, Harvest House, UNT CoLab, KERA Gallery.
  6 of 11 lack a usable pin: scored 1.
- Schedule: 0 items. Truth: no extractable 2027 schedule (JS placeholders, image-only PDFs), so 0 is right (2).
- Details: current and good. Three strands (film / music / photo), all-volunteer, walkable; FAQ on free GA with $10
  suggested donation, wristband with photo ID, partner-hotel pickup, ages (12 and under, 21+ venues). Pass details are
  marked as from 2026 registration. Missing: pickup starts the day before, VIP.

**Import facts**: website read. 10 pages, 0 files, $0.0050 (32,663 tokens; extraction $0.0030, place detail fill
$0.0019), claude-haiku-5-5, 31 s. Detail fill "Added details for 11 places". Log: "Could not geocode location" for
Dan's Silverleaf, Harvest House, UNT CoLab, KERA Gallery.

**Misses and likely root causes**
- 4 places without pin (P): the site gives no addresses, so places go to Places Text Search as "loc_name
  event_name" ("Dan's Silverleaf Thin Line Fest 2027"); appending the event name makes small-venue lookups fail, and
  there is no retry with the place name plus city. Failures leave the pin null.
- Wrong pins (P): ambiguous "Arts Center" matched the Campus Theatre's 2nd floor; "LensProToGo Theater" matched the
  sponsor's office. The 50 km acceptance radius is far wider than a downtown festival, so a 3.5 km miss passes.
- End time not set (D): the AI knew "March 10-14, 2027" (it is in the description) but only start_time reached the
  event; with no prospect dates there was nothing to align from either.

---

## 5. Denton's Day of the Dead Festival: event 112 (prospect 408): D1 A2 P1 S2 T2 = 8/10

**What was built**
- Start Sat Oct 23 2027 11:00, **end empty**, America/Chicago. Prospect dates Oct 23-24 2027 are an inference (the
  site announces no 2027 date; truth's inferred weekend is Thu Oct 21 - Sun Oct 24 with the main day Sat Oct 23).
  The about text says the dates are "Attnd's next edition". Thu/Fri schedule items fall before the event start.
- Address "Downtown Denton, TX", pin 33.216586, -97.132411, about 0.4 km from the grounds (truth 33.2140, -97.1290).
- Places: 9 built, **9 real, 0 junk**. Truth about 15, so 60%. Built: Big Top Tent, Main Stage, Community Stage,
  Street of Screams, Pumpkin Patch Puppet Theatre, Coffin Races, Boneyard on Bell, Community Altar, Parade Lineup.
  **4 without pin** (Big Top Tent, Coffin Races, Boneyard on Bell, Parade Lineup): their geocodes landed 1,059 to
  1,277 km away and were dropped. Of the 5 pinned, Main Stage and Community Altar share one point (317 W Mulberry,
  about 0.4 km west of Industrial & Mulberry) and Street of Screams and Puppet Theatre share another; all are in the
  downtown area. Missing: the street grounds, parade route, volunteer tent / lost and found (in FAQ/amenities), DCTA
  stop, Denton PD office. Scored 1 for 44% unpinned.
- Schedule: **28 items = all 28 timed items of the 2026 schedule**, shifted weekday-for-weekday to Thu Oct 21 - Sun
  Oct 24 2027 and linked to the right places (only "Gates Open" has no place). Includes Cirque du Horror (Thu 7pm
  private, Fri 7pm, Sat 4pm and 9pm, Sun 5pm, at the Big Top), Coffin Races 12-4, Costume Contest 5pm, parade lineup
  6pm and parade 7pm, Selena Experience 7:30-9, Pinebox Derby Sun 1:30-4. Scored 2 per the rubric (shifted to the
  next edition), but it is the 2026 lineup presented as 2027 with no "last year's lineup" note on the items.
- Details: current and strong. Free admission, Cirque ticketed and wheelchair-accessible, DCTA shuttle 10am-midnight,
  A-train, limited parking, leashed dogs, drones, lost and found (Williams Square, then Denton PD 601 E Hickory),
  rain or shine.

**Import facts**: website read. 30 pages, 2 files, $0.0207 (130,058 tokens; main call 97,366 in / 18,620 out, 69 s),
claude-haiku-5-5, 123 s. Detail fill "Added details for 4 schedule items and 2 places". Log: "Ignoring geocode for
'Big Top Tent (Cirque du Horror)' 1276.9 km", "'Coffin Races' 1058.8 km", "'Boneyard on Bell (Greater Denton Arts
Council)' 1113.5 km", "'Parade Lineup (Locust and E. Sycamore)' 1225.9 km".

**Misses and likely root causes**
- 4 pins dropped (P): own-address geocoding of bare street names or intersections ("Locust and E. Sycamore streets",
  "Hickory, Oak & Industrial") with the Geocoding API and **no region bias or city appended**, so they resolved to
  same-named streets 1,000+ km away. The 50 km guard then drops them and nothing retries with the city or Places search.
- Stacked pins (P): different places resolved to the same point. Unclear whether that is a Places result reused or
  an identical geocode of a partial address.
- End time / span (D): end not set; the prospect's inferred Sat-Sun span is narrower than the festival's Thu-Sun span,
  and nothing widens it to cover the extracted items.
- Unannounced edition (S, D): the past lineup is carried onto inferred dates without marking it provisional.

---

## 6. Parker County Peach Festival: event 108 (prospect 409): D2 A2 P0 S0 T2 = 6/10

**What was built**
- Sat Jul 10 2027 08:00 - 16:00, America/Chicago. Correct (prospect and site agree), end set.
- Address "Historic Downtown Weatherford, Texas 76086", pin 32.76118, -97.798213, about 0.2 km from the courthouse
  square. Good.
- Places: **0 built**. Truth about 22 (Peach Central, booth, Main Stage, Stage Two, two children's areas, cooling gym,
  restrooms, 3 free lots, 2 shuttle stops, handicap parking, Doss Center, Peach Pedal start, Chamber).
- Schedule: **0 items**. Truth: 14 stage items in HTML tables (7 per stage, probably the 2026 lineup) plus 4 Peach
  Pedal starts.
- Details: current (42nd annual, 2027, 200+ booths, two stages, Peach Pedal, 42 tourney, food competition). FAQ covers
  the 3 free lots with addresses, shuttle stops, handicap parking, bags and coolers, pets, the cooling gym, misting
  tents, lost and found at Peach Central and the Chamber, souvenir booth. The about notes the pages list 2026 details.
  Ticket prices absent (truth has them only from a third party).

**Import facts**: website read. 11 pages including information.html and entertainment.html, 2 files, $0.0084
(69,613 tokens; extraction 63,429 in / 4,886 out), claude-haiku-5-5, 41 s. "Found 0 locations and 0 schedule items";
only the event pin was geocoded; no detail-fill step.

**Misses and likely root causes**
- Extraction returned empty places and items (P, S) although both source pages were read (they are in the watched
  pages and the FAQ quotes information.html). The output was small (4,886 tokens), so this was not truncation. Likely
  the model treated the undated, unlabeled stage tables as last year's (its own note says the pages show 2026
  details) and dropped them, and it wrote every place into FAQ prose instead of locations. Exact reason unclear from
  the job record.
- No recovery pass: with zero places/items, detail fill did not run, and nothing checks "schedule page read but 0 items".
- Peach Pedal start (Weatherford HS) is on another domain and the map is a JPG; neither was used (minor here).

---

## 7. Art in the Square: event 113 (prospect 410): D2 A2 P1 S2 T2 = 9/10

**What was built**
- Name "Art in the Square 2027". Fri Apr 23 2027 16:00 - Sun Apr 25 2027 18:00, America/Chicago. Correct (prospect
  has no dates; taken from the site's 2027 home page), end set, open and close hours right.
- Address "Southlake Town Square, Southlake, TX", pin 32.943862, -97.130139, about 0.4 km from the truth point.
- Places: 8 built, **8 real, 0 junk** (none of the map's retail stores or restaurants were picked up). Truth about 16,
  so 50%. Built: Main Stage, Gazebo Stage, Le Bistro Food Area, The Pub, Kids Korner, The Zone (Prospect St
  32.9443,-97.1326), Youth Art Exhibit, Granite Place Parking Garage (550 Reserve St, 32.9473,-97.1306). **2 without
  pin** (Le Bistro, The Pub). Main Stage and Kids Korner sit exactly on the event pin (stacked on the "Southlake Town
  Square" geocode). Missing: Arts Alive, CISD K-8 Breezeway, Vineyard on Grand, Beer Tent, East and West garages,
  handicap parking, artist booths.
- Schedule: **24 items** from the two stage-schedule PDFs (10 Main Stage, 14 Gazebo), on Fri-Sun Apr 23-25 2027,
  all linked to the right stage, with end times. They are the **2026** lineup (Jack Blocker Sat 3:30-5:15, Justin Mason
  headliner Sat 8:30-10:30) weekday-matched onto 2027; only the Main Stage's hours field says "2026 schedule,
  weekday-matched", the items themselves are not marked. Scored 2 per the rubric.
- Details: current and strong. 27th-year content, juried 150+ artists, free admission, cashless, no dogs except service
  animals, 21+ alcohol inside the area only, free parking and the Granite Place garage, rain or shine, restrooms /
  first aid / lost and found from the map.

**Import facts**: website read. 40 pages (hit MAX_PAGES), 5 files (the stage PDFs and the 2026 map), $0.0107
(57,602 tokens; extraction 42,804 in / 13,481 out), claude-haiku-5-5, 63 s. Log: "Could not geocode location" for
Le Bistro Food Area and The Pub. No detail-fill step.

**Misses and likely root causes**
- 2 no-pin places and stacked pins (P): no addresses on the site; Places Text Search "loc_name event_name" fails for
  generic names ("The Pub Art in the Square 2027"); a place whose address equals the event address gets the event pin.
- Missing places (P): areas named only on the map PDF or in passing were not emitted; the crawl stopped at 40 pages.
- Stale lineup (S, not penalized): the 2027 page links the 2026 PDFs; the creator stamps them on 2027 without marking.

---

## Summary

| event | D | A | P | S | T | total |
|---|---|---|---|---|---|---|
| Cowtown Marathon (119) | 1 | 2 | 1 | 2 | 2 | 8 |
| Mayfest (116) | 1 | 2 | 0 | 1 | 1 | 5 |
| GrapeFest (101) | 1 | 1 | 0 | 2 | 1 | 5 |
| Thin Line Fest (109) | 1 | 2 | 1 | 2 | 2 | 8 |
| Denton Day of the Dead (112) | 1 | 2 | 1 | 2 | 2 | 8 |
| Parker County Peach Festival (108) | 2 | 2 | 0 | 0 | 2 | 6 |
| Art in the Square (113) | 2 | 2 | 1 | 2 | 2 | 9 |
| **group B (of 70)** | 9 | 13 | 4 | 11 | 12 | **49** |

Total AI cost for the 7 imports: $0.0663.

### Cross-cutting root causes seen in this group (ranked by events hurt)

1. **End time never set (5 events: Cowtown, Mayfest, GrapeFest, Thin Line, Day of the Dead).** Extraction only
   yields start_time; `align_dates` shifts the start but ignores the prospect's end_date, and an explicit range on the
   page ("March 10-14, 2027") is not turned into an end. Every one of these lost a D point, gets "items outside the
   event's dates" warnings, and is blocked from the home page ("no end time").
2. **Place or event pins missing, far off or stacked (4 events: Thin Line, Day of the Dead, Art in the Square,
   GrapeFest).** Causes: Places Text Search query
   "loc_name event_name" fails for small or generic venues (8 places, no retry with name plus city); own-address
   geocoding of bare intersections with no region bias lands 1,000+ km away (4 places, then dropped); the event pin
   is geocoded without bias or a check against its own place pins (GrapeFest 4.6 km); places sharing the event address
   all stack on one point; the 50 km acceptance radius lets a 3.5 km miss through.
3. **Places under-extracted as prose (4 events: Cowtown, Peach, Art, Day of the Dead; plus Mayfest and GrapeFest via
   their source problems).** Parking lots, gates, start/finish lines, services and lost and found end up in FAQ or
   amenities text instead of locations. Peach is the extreme case: 0 places and 0 items from pages that list ~22
   places and 14 timed items.
4. **No usable official source (2 events: Mayfest, GrapeFest), each costing about 4-5 points.** Mayfest: the prospect
   URL is a stale third-party city listing; the official site is off-host and never found, and the crawl spent 37
   pages on the city portal. GrapeFest: the fetch got nothing in ~0.1 s (likely a WAF/UA or IP block of the
   AttndStudio fetcher) and the import fell back to prospect fields, which skips detail fill.
5. **Schedule items dropped at extraction or creation (2 events: Peach, Cowtown).** Peach: undated HTML stage tables
   not emitted at all. Cowtown: 3 of 10 extracted items (10K, Half, Full) not created, most likely because they had no
   parseable start_time (`diff.py:622`).
6. **Crawl budget spent on irrelevant same-host pages (2 events: Cowtown blog posts with the crawl near its 120 s
   limit and the parking-map page not reached; Mayfest city portal).** No relevance ranking of links.
7. **Past-edition lineups stamped onto next-edition dates without marking (3 events at risk: Day of the Dead,
   Art in the Square; Mayfest used 2023 hours).** Not penalized by the rubric when shifted, but attendees see last
   year's acts as this year's, and for Day of the Dead the 2027 dates themselves are only inferred.
