# Round 1, group A: scores for the 7 Fort Worth events (dev pk 397 to 403)

Scored 2026-12-04 against `truth-A.md` with `rubric.md`, read-only, from the dev console pages, `jobs` and
`list_prospects`. All 7 imports ran on 2026-12-04 between 16:40 and 16:47 UTC. Every AI call used
**claude-haiku-5-5**. No job logged an "Ignoring geocode for X, N km from the event" line. The "watched pages" list
on each event looks capped at 25, so a page missing from it was not necessarily left unread.

---

## 1. MAIN ST. Fort Worth Arts Festival (event 104): D2 A2 P1 S1 T2 = **8/10**

**What was built**
- **Dates:** Thu Apr 15, 10:00 to Sun Apr 18, 2027, 20:00, America/Chicago. This matches both the prospect and the
  site. The daily-hours items are right for Thu (10 AM to 10 PM), Fri (10 AM to 11 PM) and Sun (10 AM to 8 PM).
  **There is no Saturday item.** The AI found only 6 items, so the item was never extracted, not dropped later.
- **Address and pin:** "Main Street, Downtown Fort Worth, TX (between Weatherford Street and 9th Street)", pin
  32.751806, -97.332162. That is 0.19 km from Main and 4th.
- **Places:** 12 built (truth about 12 named, plus artist booths).
  - **3 match truth:** Sam Simeon Wine Pavilion (truth spells it San Simeon), Festival Store and Maker's Zone.
  - **8 are real festival spots not on the truth list:** 5 food courts (2nd, 4th, 6th, 7th and 8th St) and 3 kids'
    activity areas (Youth Art Contest display, Kaman's Art Projects, Panther City mosaic).
  - **1 more real spot has no pin:** FW ISD STEM Tech Labs ("Could not geocode" in the log).
  - **Junk:** 0. No pin is outside the festival area.
  - **Stacked pins:** 2 of the 4 sampled (North Food Court and Festival Store) sit exactly on the event pin. The 7th St
    Food Truck Court is pinned near 3rd/4th St, about 0.5 km north of 7th St, but still inside the footprint.
  - **Missing from truth:** all 3 or 4 music stages (UTA West Main Stage, Thomas J. Henry Stage, Studio 80 Pirate
    Ship), Fort Worth Central Station, the rideshare zone, the Blue Line shuttle and Trinity Metro Bikes.
- **Schedule:** 6 items.
  - 3 daily-hours items, with no place.
  - 3 "Moo Brothers photo time" items (Fri 4 to 7 PM, Sat and Sun 10 AM to 1 PM), linked to the Youth Art Contest
    display. Their times match truth's 2026 times.
  - These are 2026 items on 2027 days with no marker. The place's own Hours field still reads "Friday 4/17 ...
    Sunday 4/19", which are 2026 dates.
  - Missing: the Pirate Ship DJ (Fri and Sat, 8 to 10 PM) and every performer or stage set.
- **Details:** the description is current (2027 dates) and correct.
  - FAQ: free entry, pets, coolers, chairs, cashless (with a 2026 Fest Card caveat) and parking via
    fortworthparking.com.
  - Getting there: the bus routes, TEXRail/TRE at Central Station, the free Blue Line and bikes.
  - Small issues: "about 9 blocks" (truth says 18 square blocks). The Festival Store text is about the 2026 poster.
    No street-closure dates and no free-meter detail.

**Import facts:** job 5140, website path. Read 40 web pages and 0 files. AI cost $0.0160 (102,210 tokens, three Haiku
calls). Took 150.9 s. One log warning: "Could not geocode location 'FW ISD STEM Tech Labs (1st & Main)'". Of the 25
watched pages, 13 are `artist-gallery/?artistid=...` variants.

**Misses and likely root causes**
- **No stages and no transit places.** Crawl budget went to artist-gallery query-string variants, and the
  know-before-you-go 2026 news post (stages with cross streets, closures, parking) is not among the watched pages.
  The map PDF (`MST-2026-Map_0322REV.pdf`) was not read: the timeline has no "Read N files" step. That PDF is
  probably linked through the staging host `live-main-st-arts-festival.pantheonsite.io`, so the same-host PDF rule
  skips it. Unclear.
- **No performers.** `/entertainers/` is a JavaScript widget, and the plain fetch returns empty day lists. The
  FlipHTML5 program guide is on another host.
- **Saturday hours item missing.** The extraction (Haiku) emitted only 6 items.
- **2026 items presented as 2027 without a marker.** The extraction mapped 2026 kids-zone times onto 2027 weekdays
  and left the 2026 dates in the place's Hours text.
- **Stacked pins.** The place address has no city ("5th and Main Streets", "2nd Street, Main Street area"), and the
  search query is "location name + event name". The lookup most likely returned the festival's own map listing, the
  same one the event pin came from. Unclear without the raw responses.
- **STEM Tech Labs has no pin.** The address "1st & Main" didn't geocode, and nothing falls back to a cross-street or
  city-biased lookup.

---

## 2. ArtsGoggle (event 106): D1 A2 P1 S1 T2 = **7/10**

**What was built**
- **Dates:** Sat Oct 23, 2027, noon to 10 PM, America/Chicago, with the end time set. This is the prospect's date
  (2027-10-23). **The site says ArtsGoggle pauses in 2027**, so no 2027 edition exists. The description says so
  plainly ("will pause in 2027 ... confirm with the official site") and gives the last edition, Oct 24, 2026. The
  hours are right.
- **Address and pin:** "Magnolia Avenue, from 8th Avenue to S. Main Street, Fort Worth, TX 76104", pin 32.72818,
  -97.326397. That is 0.34 km from Magnolia and Hemphill. It is not the Near Southside office.
- **Places:** 8 built (truth about 40 named), all 8 real and 0 junk.
  - Stages: Main Stage at Henderson (Blocks 7/8), Solo Songwriter Stage at College, Busking Stage at Hemphill and
    the Chat Room Pub stage.
  - Also: The Boiled Owl Tavern, the Block 8 food court, Magnolia Green Garage (P6) and the One Safe Place rideshare
    lot.
  - All sampled pins are plausible: 3 checked, 0.8 to 1.05 km from Magnolia and Hemphill along the 1-mile street,
    the Chat Room about 400 m north of Magnolia.
  - **Coverage is 8 of about 40, or 20%.** Missing: parking lots P1 to P5, P7 and P8 (they are in Getting there as
    text but are not places), the T&P Station and bus stops, 5 indoor music venues (Gustos, Regul, Vicela, Avoca,
    Maggie's), 5 more food courts, the Community Lounge and the guide venues.
- **Schedule:** 4 items, all logistics or opening hours.
  - Street closure, Fri Oct 22 at noon.
  - Festival day, Sat noon to 10 PM.
  - Trolley, noon to 10:30 PM.
  - "Live Music on ArtsGoggle Stages", linked to the Main Stage only.
  - No band or set times. The job reported 5 items found, so 1 was dropped.
- **Details:** rich and accurate for 2026, and honest about the pause.
  - About: producer, 80,000+ attendees, the street closure.
  - FAQ: free entry, P1 to P8 parking, the trolley (with both of the site's conflicting end times), weather.
  - Getting there: all 8 lots with addresses, routes 5 and 6, Línea Rosa, TEXRail/TRE at T&P, rideshare at One Safe
    Place.

**Import facts:** job 5139, website path. Read 40 web pages and 0 files. AI cost $0.0132 (94,861 tokens). Took
166.2 s. Log: **"Content truncated: 246266 → 200000 chars"**. The watched pages include featured-artist pages for 2022
to 2025, 2023 maps and stages, artist, vendor and participant info pages, and duplicate block pages. The main `/guide`
page is not listed.

**Misses and likely root causes**
- **The date is for an edition that won't happen.** The prospect's start/end was taken over the site's "will pause
  in 2027": the prospect start is aligned regardless of what the site says. The AI did flag it in the text.
- **Low place coverage.**
  - The crawl budget went to past-year pages (2022 to 2025 featured artists, 2023 maps and stages).
  - The 200K-character truncation cut about 46K characters, probably including the guide's block pages.
  - The extraction kept the parking lots and transit as Getting there text instead of places, although the lots
    have street addresses.
- **No band schedule.** The lineup is in images on `/stages` and in "View Bands" subpages. Images aren't read, and
  the subpages weren't reached.
- **One item dropped,** probably the ArtsBoggle pre-party, which has no hours: diff.py:622 skips items without a
  parseable start time. Unclear.

---

## 3. Fort Worth Gallery Night (event 103): D0 A1 P0 S2 T1 = **4/10**

**What was built**
- **Dates:** start 2026-12-04 00:00, the import day, with no end time and America/Chicago. The console shows it as
  "Happening now". The prospect has no dates, but the site announces **Sat Apr 3, 2027** (Spring Gallery Night).
- **Address and pin:** "Fort Worth, TX, USA", pin 32.755488, -97.330766 (downtown city centre). That is 3.3 km from
  the Cultural District. Truth itself is city-level, since there is no single venue.
- **Places:** 0 (truth: 9 known participants with addresses, all from outside sources; the site gives none in
  readable form).
- **Schedule:** 0. Truth has no central timed schedule.
- **Details:** thin. A citywide hop across "about 30 galleries", twice a year. The description says **"2027 dates have
  not been announced yet"**, which is wrong (the site announces Apr 3, 2027). It also claims "a shuttle between
  stops", which nothing in truth supports. No hours (noon to 9 PM), no "free".

**Import facts:** job 5150, **prospect-fields fallback**: "Couldn't read any web pages", then "used the prospect's
details instead". Read 0 pages and 0 files. AI cost $0.0009 (8,142 tokens). Took 8.3 s. Log: "the website gave
nothing (No content could be retrieved from that URL.); importing from the prospect's details". The crawl step gave up
about 0.15 s after it started.

**Misses and likely root causes**
- **Nothing read from the site.** The fetch of `https://fwada.com/gallerynight/` returned no text. The researcher's
  plain fetch did get HTML (the date and hours on `/gallery-night`). The near-instant failure points to an immediate
  refusal, such as an HTTP error or bot block for the `AttndStudio/1.0` user agent, or a redirect or TLS problem,
  rather than a timeout or a JavaScript page. Exact cause unclear. Venue lists would have been out of reach anyway:
  `/members` is JS-only and the guides are PDFs on Google Drive.
- **Import-day placeholder date.** The fallback path has no site dates, and the prospect has no start or end, so
  the import-day 00:00 placeholder is used.
- **City-centre pin.** The geocode ran on a city-only address. Truth itself is city-level, hence A1.
- **Thin, partly wrong details.** Detail fill is skipped on the fallback path, and the AI wrote from the prospect's
  notes alone. That is where "not announced" and "shuttle" come from.
- **S2 is a rubric default** (no central schedule, none built), not a sign that the importer worked.

---

## 4. Fort Worth Stock Show & Rodeo (event 102): D1 A1 P1 S1 T1 = **5/10**

**What was built**
- **Name:** "Fort Worth Stock Show & Rodeo 2027" (year added).
- **Dates:** 2027-01-15 00:00 to 2027-02-06 23:59, America/Chicago. The days are right (prospect and FAQ). **The
  hours are placeholders.** The site gives grounds hours of 8 AM to 10:30 PM daily.
- **Address and pin:** "3400 Burnett Tandy Dr, Fort Worth, TX 76107, USA", which is **the FWSSR office**, the pitfall
  truth names. The pin 32.744512, -97.367096 is on the grounds, 0.14 km from Will Rogers Memorial Center, but the
  address doesn't name WRMC (3401 W Lancaster).
- **Places:** 17 built (truth about 75).
  - **16 match truth:** Will Rogers Coliseum, John Justin Arena, Ariat Arena, Petting Zoo/Pony Rides,
    Carnival/Midway, Busch Light Roadhouse, The Corkyard, Round Up Inn, Reata at the Rodeo, Stockman's, Outdoor Food
    Court, Pulido's, Carnival Food Court, FFA Learning Barn, Doorways to Agriculture and the Amon G. Carter Jr.
    Exhibits Hall.
  - **1 more is real but niche:** the Exhibitor Study Hall. Junk: 0.
  - **No pin:** 1 (Stockman's 24-Hour Cafe).
  - **Pin outside the area:** 1. "Reata at the Rodeo" was pinned to the downtown Reata restaurant (530 Throckmorton
    St), **3.4 km** from the grounds.
  - **Stacked:** 4 of the 7 sampled (Carnival Food Court, Pulido's, Busch Light Roadhouse, Exhibitor Study Hall) sit
    exactly on the office/event pin with the office's address.
  - **Coverage is 16 of about 75, or 21%.** Missing: the 9 parking lots, ticket office, information booth, first aid
    and police (these went into Amenities text), the barns, the other arenas and the rideshare zones.
- **Schedule:** 10 items, Jan 24 to Feb 3, 2027, on the right weekdays.
  - From horse-show pages: show jumping and Grand Prix, Cowboy Mounted Shooting, Mustang Magic events, Escaramuza
    and Charro Cala, and Bridles & Brains.
  - 7 are linked to the Coliseum or John Justin Arena, and 4 have no place.
  - 2 are all-day 00:00 to 23:59 placeholders.
  - **None of the 25 Ariat Arena rodeo performances on `/p/tickets`.** Of the 4 Coliseum events, only the Mustang
    Magic Top 10 Finals appears, and it has no place. Ariat Arena has 0 items.
  - The job reported 11 items found, so 1 was dropped.
- **Details:** the description is current (2027), and the map amenities are listed (ATMs, first aid, information
  booths, Wi-Fi passes).
  - **Main visitor facts are missing:** grounds admission ($15 / $8 / free), the $20 parking, the 8 AM to
    10:30 PM hours, the bag policy, pets and re-entry.
  - It says "The sources give no street address for the grounds".

**Import facts:** job 5145, website path. Read 40 web pages and 0 files. AI cost $0.0133 (67,914 tokens; extraction
input only 35,986 tokens). Took 105.8 s. Log: "Could not geocode location "Stockman's 24-Hour Cafe"". The watched
pages are mostly exhibitor pages: livestock and horse premium lists, entry forms, results, patterns, exhibitor FAQs
and the study hall. Two grounds-map pages are listed. `/p/tickets` and the visitor FAQ
`/p/plan-a-visit/frequently-asked-questions` are not.

**Misses and likely root causes**
- **No rodeo performances, no admission or parking facts.** The 40-page budget and the crawl order favoured exhibitor
  pages over the visitor pages, so `/p/tickets` and the visitor FAQ were most likely never fetched. The full schedule
  `/events` is a JavaScript widget the plain fetch can't render.
- **Placeholder hours.** The AI gave a date range with no daily hours, and nothing fills hours from the FAQ (which
  wasn't read anyway).
- **Office address as the venue.** The AI gave no address. The event geocode on "name + address" most likely
  matched FWSSR's own map listing at the office, and its formatted address (ending ", USA") was saved as the event
  address.
- **Stacked and off-site pins.** The Places Text Search query "location name + event name" tends to return the
  event's own listing, which gives the stacked office pins. A brand name ("Reata") can match a same-name business
  inside the loose 50 km bias. Nothing checks that a place falls inside the grounds.
- **Few places.** The extraction put parking and services into Amenities text instead of places. 68 names on the
  grounds-map markup were cut to 17.
- **One item dropped** for having no parseable start time (diff.py:622).

---

## 5. Red Steagall Cowboy Gathering & Western Swing Festival (event 111): D2 A2 P2 S1 T2 = **9/10**

**What was built**
- **Dates:** Thu Oct 21, 2027, 18:00 (the gala) to Sun Oct 24, 2027, 16:30, America/Chicago.
  - The prospect says Oct 21 to 23 (Thu to Sat). The site's 2027 header says **Oct 22 to 24** (Fri to Sun).
  - The built range is the 2026 format shifted 364 days: a Thursday gala, then Fri to Sun. It agrees with the
    site's Fri to Sun main days. The end did not take the prospect's (wrong) Oct 23.
  - **Scored 2, borderline:** the Thursday Oct 21 gala date for 2027 is inferred, not announced.
- **Address and pin:** "Fort Worth Stockyards, Fort Worth, TX", pin 32.789275, -97.34702. That is 0.10 km from Cowtown
  Coliseum.
- **Places:** 11 built (truth 10).
  - **10 match truth:** Cowtown Coliseum, RFD-TV Studios, River Ranch Stockyards, Exchange Ave, the Chuck Wagon Camp
    (as "Livestock Exchange & RFD-TV Lawns"), Livestock Exchange Lawn, Schaefer Outfitter, Double D Ranch, Rodeo
    Music Stage and Tannahill's.
  - **1 extra real place:** PH Barn Door, the book-signing venue.
  - **Junk:** 0. Tannahill's is stale (2025 brunch) but labelled as such.
  - **Pins:** all 4 sampled are in the Stockyards (121 to 128 E Exchange Ave). PH Barn Door landed on the organizer
    office address, 122 E Exchange Ste 420, which is still on the block.
- **Schedule:** 37 items, Thu Oct 21 to Sun Oct 24, 2027, almost all linked to the right venue.
  - Truth counts 21 rows on `/schedule-tickets/`. The extra 16 are per-performer slots (Jean Prescott, Dan Roberts,
    Andy Hedges, ...), most likely from the PDF. They are not invented.
  - All 5 of truth's examples match on weekday, time and place: gala 6 PM at River Ranch, Ranch Rodeo 7:30 PM at
    Cowtown, Finals 7:30 PM, Western Swing 9:30 PM and Cowboy Church 10 AM at RFD-TV.
  - **But they are the 2026 schedule placed on 2027 days.** Truth flags exactly this: "Do not put the 2026 schedule
    on the 2027 dates." The only marker is one sentence in the description ("schedule times are carried over from
    the published 2026 edition"). The items themselves carry none.
- **Details:** good and honest.
  - About: history, founder, lodging.
  - FAQ: tickets via the schedule page, "2027 tickets coming soon", the asterisk rule, the chuck-wagon food rule,
    and the Cowtown box office at (817) 625-1025.
  - Gala attire, the River Ranch address, and "no parking information".

**Import facts:** job 5158, website path. Read 14 web pages and **1 file** (the schedule PDF). AI cost $0.0183
(82,788 tokens, four Haiku calls). Took 114.3 s. No warnings beyond slow-SQL lines. "Added details for 14 schedule
items".

**Misses and likely root causes**
- **The 2026 schedule is shown as 2027.** The extraction took the 2026 schedule body, and align_dates shifted
  everything by the start-day difference (364 days). Nothing marks items as carried over from a past edition. This
  is the main miss. S would be 2 if the description's caveat counted as marking.
- **The prospect end date (Oct 23) was ignored.** Harmless here, because the site says Oct 24. But it shows that
  align_dates keeps the extraction's span and doesn't apply the prospect's end.

---

## 6. Lone Star Film Festival (event 110): D1 A0 P0 S0 T1 = **2/10**

**What was built**
- **Name:** "Lone Star Film Festival 2027" (year added).
- **Dates:** start 2027-11-04 00:00, **no end time**, America/Chicago. This is the prospect's start (prospect Nov 4 to
  7, 2027). Truth: no next edition is announced; the 2026 edition was Nov 4 to 11, plus the Nov 13 gala.
- **Address and pin:** "329 S. Main Street #101, Fort Worth, TX 76104", **the Film Society's office**. The pin
  32.74122, -97.325552 is **3.6 km** from the Modern Art Museum, where most screenings are.
- **Places:** 2 built, **both junk:** Aloft Fort Worth Downtown (the hotel deal) and the Lone Star Film Society office.
  Truth has 2 to 4 (the Modern and Bowie House). Real: 0.
- **Schedule:** 0 items. Truth: a 2026 schedule on Eventive (opening night Nov 4 at 7 PM at the Modern, the Nov 13 gala
  at Bowie House).
- **Details:** thin. The description is generic (mission, "Top 50 Film Festival"), with "Nov 4 to 7, 2027 per Attnd's
  records" and "not published yet". The About text is the society's mission, film camps and education. Getting there
  covers only valet at the Aloft from the 2026 hotel offer (stale). Nothing on the Modern, passes, the gala or its
  honorees. No FAQ.

**Import facts:** job 5170, website path (Wix). Read 18 web pages (13 watched, including `/gala-2026` and
`/hotel-deal`) and 0 files. AI cost $0.0034 (19,530 tokens). Took 25.1 s. No warnings.

**Misses and likely root causes**
- **No venue, films or times.**
  - The Wix pages' text has no dates, venues or films: they are in images, or rendered by JavaScript.
  - The schedule is on `lsff26.eventive.org`, another host (subdomains are not followed, it is robots-blocked and
    JS-only), so the crawler can't reach it.
  - `/gala-2026` was read, yet neither Bowie House nor the gala made it in. The likely reasons are that the
    extraction dropped the past (2026) edition's facts and that the gala has no time (no parseable start). Unclear.
- **Office as the venue.** With no venue in the text, the extraction took the society's footer address as the event
  address, then built places from the hotel-deal page and the office.
- **No end time.** The AI had no end date. align_dates only shifts and doesn't set the end from the prospect's
  2027-11-07.

---

## 7. Fort Worth Food + Wine Festival (event 118): D1 A0 P0 S0 T1 = **2/10**

**What was built**
- **Dates:** start 2027-04-08 00:00, **no end time**, America/Chicago. This is the prospect's date (Apr 8 to 11,
  2027). **The site announces Thu Apr 1 to Sun Apr 4, 2027,** so the dates are a week late. Scored a weak 1: dates
  from the prospect while the site says otherwise, plus no end time and no hours.
- **Address and pin:** "Fort Worth, TX, USA", pin 32.755488, -97.330766 (the downtown city centre). That is **9.3 km**
  from Heart of the Ranch at Clearfork.
- **Places:** 0 (truth 3 to 5: Heart of the Ranch, the BMW shuttle pickup, on-site parking, the live-fire area).
- **Schedule:** 0 (truth: 4 timed signature events: Tacos + Tequila Thu, Main Event Fri, Fork + Fire Sat, Big Brunch
  Sun).
- **Details:** thin and partly wrong. "A four-night series ... (Clearfork in 2026)". The description says
  **"Thursday, April 8 to Sunday, April 11, 2027 (dates not yet announced by the organizer)"**, which is wrong. Missing:
  21+, tickets and prices, what's included, shuttle and parking, no pets. No FAQ.

**Import facts:** job 5198, **prospect-fields fallback**: "Couldn't read any web pages", then "used the prospect's
details instead". Read 0 pages and 0 files. AI cost $0.0011 (8,568 tokens). Took 10.3 s. Log: "the website gave nothing
(No content could be retrieved from that URL.)". The crawl step gave up about 0.34 s after it started.

**Misses and likely root causes**
- **Nothing read from the site.** The fetch of `https://fwfwf.org/` returned no text, although truth says the site is
  plain WordPress HTML. The near-instant failure points to an immediate refusal, such as an HTTP error or bot/WAF
  block for the `AttndStudio/1.0` user agent, or a TLS or redirect problem, rather than a timeout. Unclear which.
  Once the start URL fails, the crawl never reaches `/festival/`, the event pages or `/faqs/`.
- **Wrong dates.** The fallback trusts the prospect's Apr 8 to 11, which are not the site's dates. With no end in the
  extraction, the end stays empty.
- **City-centre pin.** The prospect facts gave only the city ("Clearfork" appears only in the prose). The geocode
  ran on "Fort Worth, TX" with no venue.
- **Thin details.** Detail fill is skipped on the fallback path.

---

## Summary

| event | D | A | P | S | T | total |
|---|---|---|---|---|---|---|
| MAIN ST. Fort Worth Arts Festival (104) | 2 | 2 | 1 | 1 | 2 | 8 |
| ArtsGoggle (106) | 1 | 2 | 1 | 1 | 2 | 7 |
| Fort Worth Gallery Night (103) | 0 | 1 | 0 | 2 | 1 | 4 |
| Fort Worth Stock Show & Rodeo (102) | 1 | 1 | 1 | 1 | 1 | 5 |
| Red Steagall Cowboy Gathering (111) | 2 | 2 | 2 | 1 | 2 | 9 |
| Lone Star Film Festival (110) | 1 | 0 | 0 | 0 | 1 | 2 |
| Fort Worth Food + Wine Festival (118) | 1 | 0 | 0 | 0 | 1 | 2 |
| **Group A** | 8 | 8 | 5 | 6 | 10 | **37 / 70** |

Import cost for the 7 jobs: about $0.066. Gallery Night's S2 is a rubric default: it has no central schedule and
nothing was built.

### Cross-cutting root causes seen in this group (ranked by how many events each hurt)

1. **Dates and hours don't come from the site (5 events: 106, 103, 102, 110, 118).** Each fails one of these ways:
   - The prospect's dates are trusted over the site's (Food + Wine is a week late; ArtsGoggle is dated for a paused
     2027).
   - No end time is set when the AI gives none: align_dates only shifts and doesn't use the prospect's end (110,
     118).
   - 00:00 or 23:59 placeholders stand in for the published daily hours (102, 110, 118).
   - The import day is used as the start when the prospect has no dates (103).
2. **Schedules in JavaScript widgets, images or other hosts are never read (4 events: 104, 106, 102, 110).** These
   are the MAIN ST entertainers widget, the ArtsGoggle lineup images and "View Bands" subpages, the FWSSR `/events`
   widget, and Lone Star's schedule on Eventive (another host, robots-blocked). The fetch is plain urllib with no
   rendering, no images and no subdomains.
3. **Past-edition content is put on next-edition days without a marker (3 events: 104, 111, 106).** The whole 2026
   Red Steagall schedule appears on 2027 days, as do the 2026 Moo Brothers times with "4/17 to 4/19" left in the place
   text. ArtsGoggle's 2026 edition is rolled to a 2027 that won't happen. align_dates shifts whatever edition the
   extraction picked, and items carry no "carried over" flag.
4. **The crawl budget goes to low-value pages and misses the key visitor pages (3 events: 104, 106, 102).** The pages
   read were artist-gallery `?artistid=` variants, featured-artist pages for 2022 to 2025, 2023 maps, and exhibitor
   premium lists and entry forms. The pages missed were the know-before-you-go post, `/guide`, `/p/tickets` and the
   visitor FAQ. ArtsGoggle also lost about 46K characters to the 200K truncation.
5. **Place geocoding (2 events: 104, 102).**
   - "Location name + event name" queries return the event's own map listing, so places stack on the event pin.
   - Brand names match same-name businesses inside the loose 50 km bias (Reata, 3.4 km downtown).
   - A cross-street or vague address doesn't geocode, and nothing falls back (STEM Tech Labs, Stockman's).
   - Nothing checks that a place falls inside the event area.
6. **The start URL fetch returns nothing, so the import falls back to the prospect fields (2 events: 103, 118).**
   Both failed in under 0.4 s, which suggests an immediate HTTP or bot refusal of the AttndStudio user agent, not
   JavaScript. The fallback then skips detail fill and geocodes the bare city. These are 2 of the 3 lowest scores.
7. **An organizer or office address is used as the venue (2 events: 102, 110).** On 102 the geocoder matched FWSSR's
   own listing at the office. On 110 the AI took the footer address when the text names no venue.
8. **The extraction turns places into context text or leaves them out (2 events: 106, 102).** Parking lots, transit,
   services and first aid end up in Getting there or Amenities instead of places. 68 grounds-map names were cut to
   17, and about 40 guide names to 8.
9. **Items without a parseable start time are dropped (2 events: 106, 102,** 1 item each, at diff.py:622), and
   Lone Star's gala probably went the same way.
10. **The map PDF was not read (1 event: 104).** It is probably linked via the staging host, so the same-host PDF rule
    skipped it. Red Steagall's schedule PDF was read fine.
