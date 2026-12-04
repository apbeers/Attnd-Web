# Round 2, group B: event creator scores (dev, develop 166bbd0, read Dec 4 2026)

Scored against truth-B.md with rubric.md (D dates, A address/pin, P places, S schedule, T details; 0-2 each),
exactly as in round-1-B.md so the rounds compare. Data read from the dev console (event, edit, locations and every
location page, schedule and sample item pages) and `jobs(job_id)` (timeline, AI calls, log lines, the new `fetch`
block). Read-only: nothing was changed. All seven jobs finished "ok" and every AI call was claude-haiku-5-5.
The one-call `event_data` MCP tool is not on dev yet (ToolSearch finds none), so this round again took about 70 page reads.

Prospect dates were not changed by any import (no site announced a future edition that differs from the prospect).
Thin Line and Art in the Square still have no prospect dates, although both sites print the 2027 range.

| prospect | round-2 event (round 1) | job | prospect dates now |
|---|---|---|---|
| 404 Cowtown | 129 (119) | 5528 | Feb 26 - Feb 28 2027 |
| 405 Mayfest | 126 (116) | 5534 | Apr 29 - May 2 2027 |
| 406 GrapeFest | 127 (101) | 5538 | Sep 16 - Sep 19 2027 |
| 407 Thin Line | 128 (109) | 5545 | none |
| 408 Day of the Dead | 133 (112) | 5546 | Oct 23 - Oct 24 2027 |
| 409 Peach | 130 (108) | 5553 | Jul 10 - Jul 10 2027 |
| 410 Art in the Square | 131 (113) | 5572 | none |

Distances are computed from console coordinates against the truth file's approximate coordinates.

---

## 1. Cowtown Marathon: event 129 (prospect 404): D2 A2 P1 S2 T2 = 9/10 (round 1: 8)

**What was built**
- Name "The Cowtown Marathon 2027 (Cowtown Race Weekend)". Start Fri Feb 26 2027 10:00 (expo opening), **end Sun Feb
  28 2027 17:00** (job: "Set the end to Sunday, February 28, 2027 (the next edition's last day)"), America/Chicago.
  FAQ gives the expo hours (Fri 10-18, Sat 06-17), which match the site. Prospect dates Feb 26-28 match the site.
- Address "Will Rogers Memorial Center, 3401 W. Lancaster Ave., Fort Worth, TX 76110" (still the site's wrong ZIP).
  Pin 32.745003, -97.367142, 0.24 km from Will Rogers. Good.
- Places: **6 built, 6 real, 0 junk, 0 without pin, 0 outside the area** (all within 0.4 km of the event pin).
  Truth about 25 core (42 with spectator spots). Built: Will Rogers Memorial Center, Amon G. Carter Exhibit Hall
  (both stacked on the same 3401 W Lancaster geocode), Race Start Line (Gendy St.) (one place for both start lines;
  its description says which race starts on which side), Gear Check at Swine Barn, Reunite Area, Hotel Shuttle
  Pick-up (Harley & Gendy). Missing: finish line, corrals, spectator stands, Solutions Desk / Pacer Booth (text only),
  the 7 hotel pickups (listed in the shuttle place's text), **all 5 parking lots**, Cowtown Office, the 17 spectator
  spots. 6-7/25 = 24-28%: 1.
- Schedule: **8 items**, all on the right 2027 days and all linked to places: Expo Fri 10-18 and Sat 6-17 (Exhibit
  Hall); Adults 5K Sat 7:00; Kids 5K Sat 9:45; **10K Sat, Half Sun, Full Sun now created** (round 1 dropped them) with
  "Time to be confirmed (the website gives only the day)" in the description; Ultra Sun 7:00. The two shuttle items of
  round 1 are now in the shuttle place's hours instead. About 8 of ~10 assemblable items: 2.
  - Problem: the time-to-be-confirmed items carry real-looking times. **10K at 6:00 AM** (the day's earliest time, the
    expo opening; Race Roster says 7:00), **Half and Full at 12:00 AM** with no end. The console's overview now
    reports "1 overlapping set at the same place (Half Marathon and Full Marathon)" as the next thing to fix, and the
    apps will list a midnight marathon.
- Details: current (49th annual, 2027, Kids 5K by PNC, Ultra by Miller Lite, C.A.L.F. beneficiary). FAQ: hours,
  pets, strollers (last corral), refunds/transfers, walkers and cutoffs, gear check, proxy pickup, Boston qualifiers.
  Policies, shuttles with times, hotels, weather, Race Roster registration link. Gaps: **no parking at all** (lots,
  prices, cash-on-exit), RaceSafe, water/e-Gel only in amenities. 2.

**Import facts**: website read, no fallback, no followed hop. 46 fetch entries: 34 used (28 pages + 6 files),
12 skipped, 0 errors, all HTTP 200. Skipped: **11 PDFs served at extensionless WordPress attachment URLs**
("not a web page (application/pdf)"): `/13-parking-map-2/`, `/2026-saturday-maps/`, `/2026-sunday-map_course/`, the 5
turn-by-turn PDFs, 3 press releases; plus 1 .docx. Files read: 3 course-map PDFs (5K, 1 Mile, 10K) and 3 images
classed as "a schedule / lineup / map image": the Kids 5K graphic, **a BSW hospital logo** and a C.A.L.F. text
banner. Pages still include 5 blog posts (sweat rate, hydration, Inhale water, breathing, blog index), press, the
unrelated C.A.L.F. Run, Boot Trot and Candy Cane Run, and the home page under 3 URL spellings (http://, https:// with
and without the slash). AI $0.0096 (68,315 tokens; extraction 54,740 in / 8,269 out, 31 s), claude-haiku-5-5,
97 s in all. Detail fill ran ("No more details found"). 5 geocodes, no warnings. One content push for the event
(plus one for the replaced event 119).

**Improved vs round 1**: end time set (D 1→2); 10K / Half / Full no longer dropped; start line added as a place;
all places pinned; the job shows each page's status and why it was skipped.

**Still off, with likely root causes**
- Parking lots, 2026 race maps never read (P, T): the crawler decides "is it a PDF" from the URL, not the
  Content-Type. WordPress attachment pages (`/13-parking-map-2/`) answer 200 with `application/pdf` and are discarded
  as "not a web page" instead of being handed to the PDF reader. The parking map is the only source of the 5 lots.
- TBC placeholder times (S quality): items with a day but no time are stored with a filler start (00:00, or the
  day's first known time, 06:00) and only the description says "time to be confirmed". The apps and the overlap
  check read the filler as a real time. Needs a real "time unknown" flag (or an all-day item) rather than a fake time.
- Few places / start lines merged (P): extraction still leaves hotel pickups, finish line and corrals in prose and
  merges the two Gendy St start lines.
- Crawl ranking (budget): blog posts, other races and duplicate URL spellings are still read; the image picker treats
  sponsor logos as map images.

---

## 2. Mayfest: event 126 (prospect 405): D1 A2 P0 S2 T1 = 6/10 (round 1: 5)

**What was built**
- Start Thu Apr 29 2027 15:30, **end Sun May 2 2027 23:59** (the 23:59 fallback), America/Chicago. Job: "Moved the
  event and its schedule 1456 days later ... Set the end to Sunday, May 2, 2027 ... The schedule is the 2023
  edition's ... marked as carried over." The opening times happen to match 2027; **closing times (9 / 10 / 10 / 7 pm)
  are still missing**, so the end is 23:59 instead of 7 pm: 1.
- Address "Trinity Park, 2401 University Drive, Fort Worth, TX 76107", pin 32.738319, -97.359062: exactly Trinity Park. 2.
- Places: 1 built (Trinity Park), real, pinned. Truth about 32 (gates, 7 stages, areas, first aid, lost and found,
  2 lots, tram, bike rack). 3%: 0.
- Schedule: 4 day items at Trinity Park (Thu 3:30 pm, Fri 3:30 pm, Sat 10:00 am, Sun 11:00 am), start only, each
  marked "From the 2023 schedule; the 2027 lineup isn't out yet". The round-1 "Mayfest closes (Sunday) 11:00" error is
  gone. Truth has no 2027 timed schedule, so opening-hours items are acceptable: 2.
- Details: thin and city-sourced. Description says the city page "gives the 2023 edition's dates and times". No FAQ,
  tickets, prices, Thursday-free, cashless, dogs, banned items, gates, lots, tram. 1.

**Import facts**: website read (city page only). 7 fetch entries: city page 200 (used); **followed hop to
`https://www.mayfest.org/festival-guide` → HTTP 404**; then 3 more city-portal pages ("warrant parking citations"
used; "maps apps", "crime mapping", "permit mapping" skipped as "no text (a script-only page?)"). 3 used, 1 refused,
3 skipped. The fetch block lists the hop twice, once as "used: true, 0 bytes, status null" and once as the 404, and the
timeline says **"Read the event's own site, www.mayfest.org" although nothing from mayfest.org was read**. AI $0.0045
(32,266 tokens), claude-haiku-5-5, 28 s. Detail fill "Added details for 4 schedule items".

**Improved vs round 1**: the one-hop follow to the official site now exists and was tried; the crawl no longer burns
37 city-portal pages; end set; carried-over items are marked; Sunday no longer called a closing.

**Still off, with likely root causes**
- Official site still not read (P, S, T, D hours): the hop takes the exact deep link printed on the city page
  (`/festival-guide`, a 2024 page that now 404s) and gives up on that host. Nothing retries the hop's domain root
  (`https://www.mayfest.org/`) or crawls it, although the round-1 request asked for root / www variants before falling
  back. The rest of the budget goes back to the city portal (parking citations page).
- Misleading timeline step: "Read the event's own site" is logged when the hop is chosen, not when a page from it is
  actually used.
- Closing hours (D): the 2023 city page lists start times only; with mayfest.org unread there is no closing time, so
  the end falls back to 23:59.

---

## 3. GrapeFest: event 127 (prospect 406): D1 A1 P0 S2 T1 = 5/10 (round 1: 5)

**What was built**
- Start Thu Sep 16 2027 **00:00**, end **Sun Sep 19 2027 23:59**, America/Chicago (prospect dates, which match the site).
  No daily hours (truth: Thu 11-10, Fri 11-11, Sat 11-11, Sun 11-6). 1.
- Address "Historic Main Street District, Grapevine, Texas" (names the area). **Event pin 32.942594, -97.127092, still
  4.6 km west of Main Street**, identical to round 1 to six decimals. 1.
- Places: 1 built (Historic Main Street District), real, **now with no pin**: the job logged "Ignoring geocode for
  'Historic Main Street District': 4.6 km from the event". In round 1 this place had the right pin (0.4 km from truth).
  Truth about 27. 0.
- Schedule: 0 items; truth has no timed schedule. 2.
- Details: thin, generic, correct. About says the dates come from "Visit Grapevine's 2026-27 festivals and events
  guide" and that hours, tastings and tickets were not in the sources. No FAQ, prices, no-pets rule, parking, gates. 1.

**Import facts**: **fell back to prospect fields** ("Couldn't read the website: used the prospect's details instead").
13 fetch entries, **all HTTP 403** in 29-237 ms: the seed `/grapefest/general-information`, the root, and the
http/https and www/no-www variants of both, plus 6 other same-host event pages (Tribute Masters, ItalianCarFest,
Spring Wine Trail, the 41st GrapeFest listing, Main Street Fest, Parade of Lights; source of these URLs unclear,
probably the prospect's stored links). AI $0.0015 (10,696 tokens), claude-haiku-5-5, 15 s. 1 geocode + 1 Places
search, both for the place, both rejected at 4.6 km. No detail fill.

**Improved vs round 1**: the job now says why (403 ×13) and tried the root and scheme/www variants; end time set.

**Still off, with likely root causes**
- Site refuses the fetcher (P, T, D hours): every variant 403s within ~30 ms, so it is a WAF rule on the bot user
  agent or on Heroku's IP range, not content. Acceptable per the request ("a site that still refuses is fine: say so"),
  and the job says so. It still costs this event about 4-5 points.
- **NEW: correct place pin thrown away (P).** The new distance guard measures place pins against the event pin and
  trusts the event pin. Here the event pin is the outlier (no geocode call was made for it in this job, so it most
  likely comes from the prospect's stored coordinates or the fallback extraction, unchanged since round 1), and the one
  correct pin is the one dropped. The round-1 request's "sanity-check the event pin against the places' pins / the
  prospect city" is not in place: with one or more places agreeing with each other and disagreeing with the event pin,
  the event pin should be re-geocoded (venue + city + state) or moved, not the places.
- 00:00 / 23:59 placeholders (D): expected on the fallback path with no hours.

---

## 4. Thin Line Fest: event 128 (prospect 407): D1 A2 P2 S2 T2 = 9/10 (round 1: 8)

**What was built**
- Name "Thin Line Fest". Start Wed Mar 10 2027 00:00, **end Sun Mar 14 2027 00:00**, America/Chicago. The range on the
  home page now sets both dates (prospect has none). Daily hours are not published, so 00:00 start is fine, but an end
  at **00:00 on Mar 14 ends the event as its last day begins**: the apps will treat Sunday's programming as after the
  event. Scored 1 as "end wrong" (a literal reading of the rubric, "end time set", would give 2; I score the effect).
- Address "Downtown Denton, Texas", pin 33.216586, -97.132411, 0.21 km from the Campus Theatre. 2.
- Places: **11 built, 11 real, 0 junk, 0 without pin, 0 outside the area** (all within 0.7 km of the event pin).
  Truth 11 (+ unlocated wristband pickup). Pins checked against truth's street addresses: Campus Theatre (214 W Hickory)
  ✓, Harvest House (331 E Hickory) ✓, Steve's Wine Bar (111 Industrial) ✓, Dan's Silverleaf (103 Industrial) ✓,
  Rubber Gloves (411 E Sycamore) ✓, Station 222 ✓, Arts Center at the Patterson-Appleton (400 E Hickory) ✓; UNT CoLab,
  PDNB, LensProToGo (no longer the sponsor's office 3.5 km away) plausible in downtown. **KERA Gallery is stacked on the
  Arts Center's point** (unverifiable). Every place's address field is just "Downtown Denton, Texas". 2.
- Schedule: 0 items; truth has no extractable 2027 schedule (JS placeholders, image-only PDFs). The 1-page 2024 schedule
  PDF was read and correctly produced no 2027 items. 2.
- Details: current. Three strands, history since 2007, awards; FAQ on registration and free GA wristband ($10 suggested),
  partner-hotel pickup, ages (12 and under, 21+ venues), **VIP $99** and T-shirt add-on (new); policies (photo ID).
  Missing: pickup starts the day before. 2.

**Import facts**: website read. 12 fetch entries, all 200: 10 pages used, the 2024 schedule PDF read (1 page), the 2025
festival guide PDF skipped ("81 pages, over the 24-page cap"; image-only per truth anyway). AI $0.0056 (35,233 tokens;
extraction 15,213 in / 6,033 out), claude-haiku-5-5, 33 s. Detail fill "No more details found". 1 geocode + 11
Places searches, no warnings.

**Improved vs round 1**: the 4 unpinned venues and the 2 wrong pins are fixed (Places search now finds small venues
by name in the city); end date now comes from the printed range.

**Still off, with likely root causes**
- End at 00:00 (D): when the end comes from a date-only range in the extraction (no prospect dates, so `align_dates`
  doesn't run), the end date is stored at midnight. The 23:59 / closing-time rule from the request is applied only on
  the prospect-alignment path (Mayfest, GrapeFest got 23:59). A date-only end should always become the closing time or
  23:59.
- Prospect dates stay empty although the site printed the next edition's range; the import doesn't backfill them.
- KERA Gallery / Arts Center stacked: probably the same Places result returned for both names; unclear.

---

## 5. Denton's Day of the Dead Festival: event 133 (prospect 408): D2 A2 P2 S2 T1 = 9/10 (round 1: 8)

**What was built**
- Start Sat Oct 23 2027 11:00, **end Sun Oct 24 2027 21:00**, America/Chicago: the prospect's (inferred) dates, end at
  the source's closing time. Saturday's 11-9 hours are right. No 2027 date is announced, so prospect dates stand: 2.
  The schedule still has **Thu Oct 21 and Fri Oct 22 items before the event's start** (the festival runs Thu-Sun; the
  prospect's span is Sat-Sun and nothing widens it).
- Address "Downtown Denton (festival grounds around E. Oak, E. Hickory, Industrial and Mulberry streets), Denton, TX",
  pin 33.21532, -97.133046, 0.40 km from the grounds. 2.
- Places: **12 built, 12 real, 0 junk, 1 without pin (DCTA MedPark Train Stop), 0 outside the area** (pinned ones all
  within 0.75 km). Truth about 15; matched about 10 (67%): Festival Grounds, Main Stage (Industrial & Mulberry ✓), Community
  Stage (Oak St), Street of Screams (Austin & Oak ✓), Boneyard on Bell (400 E Hickory ✓), Big Top (126 E Oak), Twilight
  Parade Line-Up (Locust & E Sycamore ✓), Volunteer Tent / lost and found (Williams Square), DCTA MedPark; plus real
  extras Coffin Races Raceway, Pit Row (stacked on the raceway's point), First Aid (read off the map PNG). The 4 places
  whose geocodes landed 1,000+ km away in round 1 are now all pinned correctly. MedPark was dropped at 5.4 km; the
  station really is about 5 km south, so no pin is right, but truth's downtown A-train stop is missing. Also missing:
  parade route, Community Altar, pumpkin patch, Denton PD office (in FAQ). 2.
- Schedule: **28 items = all 28 timed items of the 2026 schedule**, shifted 364 days to Thu Oct 21 - Sun Oct 24 2027,
  linked to the right places except Costume Contest (no place; truth: Community Stage). Every item and the description
  now say "From the 2026 schedule; the 2027 lineup isn't out yet". 2.
- Details: strong FAQ (free, ticketed shows, parking limited, DCTA shuttle 10am-midnight, leashed dogs, drones, lost and
  found then Denton PD 601 E Hickory, rain or shine), policies, getting there, accessibility. **But the past edition's
  date leaks into the text**: description "Its main day is Saturday, October 24, 2026 (11 AM to 9 PM)"; FAQ "What are the
  opening hours? Saturday, October 24: 11:00 to 21:00" (in 2027, Oct 24 is the Sunday); Festival Grounds hours
  "Saturday, October 24, 2026". The rubric's "no wrong year/edition" fails: 1 (round 1: 2).

**Import facts**: website read. 22 fetch entries: 19 used, 2 refused (404: `/sponsors/become-a-sponsor/`, the
`wp-json/tribe/events` feed), 1 failed (the `?ical=1` feed timed out after 20 s). Files: the 2026 map PNG (new; gave
First Aid) and a 13-page **2024** Cirque du Horror playbill PDF (stale). Duplicate pages: `/about` and `/about/`,
`/about/schedule` and `/about/schedule/`, the root under http and https. One partner-registration page took 16.7 s and
the 404 took 12.8 s; the crawl took 54 s. AI $0.0163 (101,367 tokens; extraction 70,434 in / 15,796 out, 60 s),
claude-haiku-5-5, 124 s in all. Detail fill "Added details for 6 schedule items". 12 geocodes + 1 Places search;
log "Ignoring geocode for 'DCTA MedPark Train Stop': 5.4 km from the event".

**Improved vs round 1**: end set (D 1→2); all intersection places pinned (city added to partial addresses); 3 more
real places (grounds, first aid, volunteer tent, transit); the map image read; carried-over lineup marked; iCal and the
events API tried.

**Still off, with likely root causes**
- **NEW: past-edition dates left in prose (T).** The extraction dated the source to 2026 and wrote that date into the
  description, location hours and an "opening hours" FAQ that the pipeline builds from the extracted daily hours.
  `align_dates` then shifts only the structured times (event, items) by 364 days. Text fields keep "Saturday, October 24,
  2026", and the generated FAQ shows a weekday/date pair that is wrong for 2027. Fix: build the hours FAQ after the
  shift, and rewrite or drop dates in description/hours when shifting (or have the extraction keep dates out of prose).
- Event span narrower than the schedule (D quality): the prospect's inferred Sat-Sun span is kept while shifted items
  run Thu-Sun; nothing widens the event to cover them (old, round 1).
- Costume Contest unlinked: the schedule row has no place on the site; matching by name can't recover it.
- Crawl: URL variants not normalised (trailing slash, scheme), so the same page is read twice; a 2024 playbill PDF is
  picked as a schedule file.

---

## 6. Parker County Peach Festival: event 130 (prospect 409): D2 A2 P1 S2 T1 = 8/10 (round 1: 6)

**What was built**
- Sat Jul 10 2027 08:00 - 16:00, America/Chicago. Right. 2. (Job: "Moved the event and its schedule 364 days later to
  the next edition's dates (Saturday, July 10, 2027, from the prospect)": the extraction dated the source as the 2026
  edition although the site's header announces the 42nd on Jul 10, 2027; the shift lands on the right day anyway.)
- Address "Historic Downtown Weatherford, Weatherford, TX 76086", pin 32.76118, -97.798213, 0.22 km from the square. 2.
- Places: **13 built, 13 real, 0 junk, 2 without pin, 0 outside the area** (round 1: 0 places). Matched to truth:
  Main Stage (Waco & Church), Stage Two (Bridge & N Waco), Peach Central (119 Palo Pinto, with the souvenir booth in its
  text), Children's Area 1 (York & Dallas), Children's Area 2 (Waco & Spring), First Baptist Church (cooling gym,
  diaper changing; stacked with the Main Stage on the same corner), 3 remote lots with their own addresses (Ninth Grade
  Center 1.6 km, Heritage Park 1.0 km, Weatherford College 2.4 km out, all plausible), Shuttle Stop W Oak & Waco.
  Real extras: Barlow Hall (food-competition drop-off, 125 S Waco), Northwest and Southwest Food Courts (**no pin**: no
  address, the name search found something 3.8 km away and the guard dropped it, correctly). Missing as places:
  restrooms (6 spots, in FAQ), Heritage Park shuttle stop (Palo Pinto entrance), handicap parking, Doss Center, Peach
  Pedal start, Chamber (FAQ). About 10-11 of ~22 (45-50%): 1.
- Schedule: **15 items** (round 1: 0): all **14 stage items** (7 Main Stage 8:00-3:15, 7 Stage Two 8:14-2:30, with the
  site's 8:14 typo kept) on Sat Jul 10 2027, linked to the right stage, plus "Peach Food Competition Entry Drop-Off"
  Fri Jul 9 16:00-18:00 at Barlow Hall (outside the one-day event). All marked "From the 2026 schedule". Missing: the 4
  Peach Pedal starts (other domain). 14 of 18 timed items: 2.
- Details: FAQ is strong (3 free lots with addresses, shuttle stops, handicap parking, bags/coolers, pets, lost and found
  at Peach Central then the Chamber, souvenir booth, restrooms), accessibility, weather plan, I-20 exits. **But stale
  edition facts**: about "The 2026 edition (41st annual) is listed for Saturday, July 11, 2026"; FAQ "What are the
  opening hours? Saturday, July 11: 08:00 to 16:00" (Jul 11 2027 is a Sunday); Barlow Hall hours and the drop-off item
  say "Friday, July 10" while the item sits on Fri Jul 9. 1 (round 1: 2).

**Import facts**: website read. 14 fetch entries, all 200 and used: 11 pages (including `sitemap.html`,
`site-search.html`, `reset.html` and a `component/content` duplicate) and 3 images picked as "a schedule / lineup / map
image" that are **sponsor logos** (AquaPools, Southside Bank, Satisfaction Solutions); the actual map
`2026OnlineMap.jpg` was not read. AI $0.0136 (88,266 tokens; extraction 67,358 in / 13,198 out, 46 s),
claude-haiku-5-5, 62 s. Detail fill "Added details for 2 places". 12 geocodes + 2 Places searches; 2 "Ignoring
geocode ... 3.8 km" lines (the food courts).

**Improved vs round 1**: the biggest gain in the group: places 0 → 13 and items 0 → 15 from the same two pages
(stage tables and information.html are now extracted, places named in FAQ and parking text become locations, intersections
geocode in the right town, distant name matches are dropped).

**Still off, with likely root causes**
- **NEW: wrong source edition and unshifted prose (T).** The extraction labels the whole source as the 2026 edition
  (the lineup is unlabeled and the food-competition page has 2026 dates) even though every page's header says 42nd /
  Jul 10, 2027, and writes 2026 dates into about, FAQ and place hours. The pipeline then shifts only structured times
  (same cause as Day of the Dead).
- Drop-off item before the event (D quality): an organiser-facing pre-event item lands outside the one-day span; the
  span isn't widened and the item isn't flagged.
- Image picker (P): sponsor logos are classed as map images while the real map JPG is skipped; the classifier seems to
  pick by something other than name words like "map" (how it chooses is unclear from the job record).
- Places still partly prose (P): restrooms, Doss Center, Chamber, Heritage Park shuttle stop stay in FAQ text.

---

## 7. Art in the Square: event 131 (prospect 410): D2 A2 P0 S0 T2 = 6/10 (round 1: 9)

**What was built**
- Name "Art in the Square 2027". Fri Apr 23 2027 16:00 - Sun Apr 25 2027 18:00, America/Chicago, from the site
  (prospect has none). FAQ hours right, including Saturday booths closing at 21:00 and the kids/youth hours. 2.
- Address "Southlake Town Square, Southlake, TX", pin 32.943862, -97.130139, 0.40 km from the truth point. 2.
- Places: **1 built (Main Stage), real, pinned 0.21 km from the event pin.** Round 1 had 8. Truth about 16. Kids Korner,
  The Zone, Youth Art (about text: "Main Street across from Starbucks"), Granite Place Parking Garage (getting there:
  550 Reserve St), first aid, lost and found and handicap parking (amenities, "marked on the festival map") are all in
  prose only. Gazebo Stage is gone entirely. 6%: 0 (round 1: 1).
- Schedule: **0 items** (round 1: 24). The two stage-schedule PDFs were read (`AITS-stage-schedules-2026-for-print_Part2`,
  `Gazebo-Stage-Schedule-3`), and the model saw them: the Main Stage's hours field says "Friday 6:00-10:30 pm, Saturday
  12:15-10:30 pm, Sunday 11:30 am-6:00 pm (2026 schedule)", and its description names the 2026 headliner Justin Mason
  (unmarked). Truth: a published (2026) schedule exists (2 timed items on the page, full stage schedules in the PDFs),
  so by the rubric 0 items scores 0. If withholding a past lineup is the intended behaviour this would be 1-2, but then
  Day of the Dead and Peach are treated inconsistently (see root causes).
- Details: current. Description (27th-year content, 150+ juried artists, two stages, free admission, beneficiaries);
  FAQ (hours, free, cashless, no dogs except service animals, alcohol 21+ inside the area only, rain or shine);
  free parking and the Granite Place garage; Youth Art location. Minor: 2026 headliner in the Main Stage text. 2.

**Import facts**: website read. 45 fetch entries, all 200 and used: 39 pages and 6 files. Pages include **13 past-year
beneficiary pages (2016-2025) and 6 press pages from 2016-2018**, `/rsvp`, `/board`, an http duplicate of
`/sponsorship`. Files: the 2026 map PDF, the two stage-schedule PDFs, **a 2027 grant-application-guidelines PDF**, a
stage photo and **an artist photo (Jack Blocker.jpg)** classed as schedule/map images. AI $0.0069 (51,815 tokens;
extraction 44,765 in / **5,831 out**, 26 s; round 1 was 13,481 out), claude-haiku-5-5, 47 s. **No detail-fill step.**
1 geocode + 1 Places search, no warnings. Job summary "1 locations, 0 schedule items" with no warning.

**Improved vs round 1**: nothing measurable; dates, pin and details hold.

**Still off, with likely root causes**
- **NEW: past-edition lineup dropped when the event itself is dated to the next edition (S, -2).** The new carry-over
  logic only works when the extraction dates the whole source to a past edition (Day of the Dead 2026, Peach 2026,
  Mayfest 2023): the job then shifts everything and marks it carried over. Here the home page says 2027, so the event is
  dated 2027, and the 2026 stage PDFs don't fit it. The model left the items out and only noted "(2026 schedule)" in the
  stage's hours. There is no per-item edition / carried-over path for "current-edition event, last edition's lineup".
  Likely, not provable from the job record (the extraction's raw output isn't shown).
- Places back in prose (P, -1): same old extraction weakness, with large run-to-run variance on Haiku (8 places in
  round 1, 1 now, from almost the same sources). The output was less than half of round 1's.
- No recovery pass: a job that read 2 schedule PDFs and a map and produced 1 place and 0 items raises no warning and
  skips detail fill (the round-1 Peach case, still unguarded).
- Crawl ranking: past-year and press pages are still read in bulk; the PDF/image picker takes a grant-application PDF
  and an artist photo.

---

## Summary

| event | D | A | P | S | T | total | round-1 total |
|---|---|---|---|---|---|---|---|
| Cowtown Marathon (129) | 2 | 2 | 1 | 2 | 2 | 9 | 8 |
| Mayfest (126) | 1 | 2 | 0 | 2 | 1 | 6 | 5 |
| GrapeFest (127) | 1 | 1 | 0 | 2 | 1 | 5 | 5 |
| Thin Line Fest (128) | 1 | 2 | 2 | 2 | 2 | 9 | 8 |
| Denton Day of the Dead (133) | 2 | 2 | 2 | 2 | 1 | 9 | 8 |
| Parker County Peach Festival (130) | 2 | 2 | 1 | 2 | 1 | 8 | 6 |
| Art in the Square (131) | 2 | 2 | 0 | 0 | 2 | 6 | 9 |
| **group B (of 70)** | **11** (9) | **13** (13) | **6** (4) | **12** (11) | **10** (12) | **52** | **49** |

AI cost for the 7 imports: $0.0580 (round 1: $0.0663), every call claude-haiku-5-5, $0.0015-0.0163 per import.
Website read 6/7 (GrapeFest 403 ×13). End time set 7/7 (round 1: 2/7), but Thin Line's is at 00:00 of the last day.
Pins: every place with a usable address or name is now pinned inside its event area except GrapeFest's (see below).
Logs: one content push per import (round 1: 35-100 lines), plus one for the replaced round-1 event.

### Remaining root causes in this group (ranked by events hurt)

**NEW regressions (introduced or exposed by the round-2 changes)**
1. **Carry-over handled inconsistently (3 events: Day of the Dead, Peach, Art in the Square; -4 points).**
   When the extraction dates the whole source to a past edition, `align_dates` shifts only structured times, and the
   past date stays in the description, location hours, item text and the pipeline-generated "opening hours" FAQ
   (Day of the Dead "Saturday, October 24, 2026"; Peach "Saturday, July 11"), so T drops 2→1 on both. For Peach the
   extraction even picks 2026 over the header's 42nd / 2027. When instead the event is dated to the next edition and
   only the lineup is old (Art), there is no carried-over path and the 24 stage items are dropped (S 2→0).
2. **Date-only end stored at 00:00 (1 event: Thin Line; -1).** The 23:59 / closing-time end applies only on the
   prospect-alignment path; an end taken from a printed range ends the event as its last day begins.
3. **Distance guard anchored on a bad event pin (1 event: GrapeFest; 0 points but the only correct pin lost).** Places
   are judged against the event pin, and the event pin itself (unchanged since round 1, 4.6 km off) is never checked
   against the places or the city.
4. **"Time to be confirmed" stored as a filler time (1 event: Cowtown; 0 points so far).** 10K at 06:00, Half and Full at
   00:00; the apps show them as real times and the overlap check fires.

**Old issues still open**
1. **Places left in prose (4 events: Cowtown, Peach, Art, Mayfest via its source).** Parking lots, finish line, hotel
   pickups, restrooms, kids areas, garages stay in FAQ/amenities text; output varies a lot between runs on Haiku (Art
   8 → 1).
2. **Crawl and file selection (4 events: Cowtown, Peach, Art, Day of the Dead).** PDFs at extensionless URLs are
   rejected by URL instead of Content-Type (Cowtown's parking map and race maps); the image picker reads sponsor logos
   and artist photos as "map images" and missed Peach's map JPG; past-year, press and blog pages are still crawled in
   bulk (Art 19, Cowtown 5 + other races); URL spellings aren't normalised (pages read twice).
3. **Event span narrower than the shifted schedule (2 events: Day of the Dead Thu/Fri items, Peach Friday drop-off).**
4. **No recovery check when schedule/map sources were read but extraction returned almost nothing (1 event: Art; same
   as round-1 Peach).**
5. **Official site not reached (2 events: Mayfest, GrapeFest).** Mayfest: the hop follows a dead deep link (404) and
   never tries mayfest.org's root, and the timeline wrongly says the event's own site was read. GrapeFest: 403 from a WAF
   on every variant (accepted, reported).
