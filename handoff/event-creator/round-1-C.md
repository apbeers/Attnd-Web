# Round 1, group C: event creator scores (DEV, Dec 4 2026)

Scored against truth-C.md, the rubric, and the prospects' dates (list_prospects). Everything here was read from the dev console and the jobs tool. Nothing was changed. Distances are approximate, worked out from lat/lng.

Prospect dates used: 411 Sep 18-19 2027 · 412 none · 413 Sep 10-12 2027 · 414 Oct 22-24 2027 · 415 May 14-16 2027 · 416 Apr 10 2027 · 417 Nov 22 2027 (no end).

---

## 1. West Main Arts Festival: event 114 (pk 411). D1 A2 P0 S2 T1 = 6/10

**What was built**
- Dates: starts Sat Sep 18 2027 00:00 with no end time, America/Chicago. The prospect says Sep 18-19 2027. Truth: a one-day Saturday event (noon-6 PM in 2026), and the next edition is not announced.
- Address: "West Main St, downtown Arlington", pin 32.736955,-97.116122. That is about 0.65 km west of the City Hall/Levitt stretch (truth 32.7366,-97.1093), still on W Main St.
- Places: 1 built, "West Main Street (festival area)". It is real as an area, but its pin is 32.745725,-97.005564, about 10 km east in Grand Prairie, well outside the event area. Truth: 3 unnamed stages, with no named places and no map. Count: 1 built, 1 real (area), 0 junk, 1 pinned outside the area. Truth count is about 3.
- Schedule: 0 items. Truth has no timed schedule (the lineup was on social media only).
- Details: a short, correct description (70+ booths, 3 stages, organized by Create Arlington; the organizer is now Create Texas). There is no FAQ, and nothing on free admission, all ages, lawn chairs or pets. Nothing stale. The Vibe Fest trap was avoided because the site was never read.

**Import (job 5183):** fell back to the prospect fields ("the website gave nothing (No content could be retrieved from that URL.)"). 0 pages and 0 files read. AI cost $0.0014 on claude-haiku-5-5 (2 calls), 12.6 s. Google calls: 1 geocode and 1 places_text. No other warnings.

**Misses and root causes**
- No end time and no hours. Root cause: on the fallback path the AI sets only a date-level start at 00:00, and the pipeline never turns the prospect's end_date (Sep 19) into end_time. Date alignment only shifts what exists. The prospect card also flags "no end time".
- The place pin is about 10 km off. Root cause: the place's address equals the event address, so the pipeline runs a Places Text Search on "West Main Street (festival area) West Main Arts Festival", biased 50 km around the event pin. It matched a W Main St in Grand Prairie. A 50 km radius is far too loose for a street festival, and a place with no own address should fall back to the event pin.
- Thin details. Root cause: the seed URL is dead (truth: client error), the crawler tries no other source (for example the City of Arlington news page or downtownarlington.org), and the fallback path skips detail fill.

---

## 2. South Street Art Festival: event 115 (pk 412). D2 A2 P2 S2 T2 = 10/10

**What was built**
- Dates: Fri Apr 9 2027 15:00 to Sun Apr 11 2027 17:00, America/Chicago, named the "13th Annual". The prospect has no dates, so these are the site's own announced next-edition dates. They match TheCraftMap's Apr 9-11 2027. Daily hours (Fri 3-8, Sat 11-8, Sun 11-5) are in the FAQ and the place hours. Friday is 3 PM in 2027, against 4 PM in 2026, so the importer read the current site.
- Address: "300-500 block East South Street, Arlington, TX 76010", pin 32.734796,-97.103583. That is about 0.1 km from truth (32.7338,-97.1035).
- Places: 1, "South Street Art Festival grounds", correctly pinned. The truth names only the street blocks. Count: 1 built, 1 real, 0 junk, 0 off-area. Truth count: 1.
- Schedule: 8 items, Apr 9-11 2027, all "Live music (performer TBA)" time slots taken from the site's /music page, all linked to the grounds. Truth (built from 2026 third-party sources) has no times. The items are current-edition slots, not invented. Scored 2, **provisional**, because I couldn't check them against the /music page. One item note says the page lists two entries per slot, so the AI may have collapsed two stages or duplicates.
- Details: current and correct. Free admission, 100 artists in 14 categories, free parking, lawn chairs, no coolers, leashed dogs, and FAQ hours.

**Import (job 5185):** read the website, 7 pages (/ssaf, /artists, /festival-info, /music, /food, /sponsors, /contact-us) and 0 files. AI cost $0.0042 on claude-haiku-5-5, 28.5 s. No Google geocode call, so the AI took the coordinates from the source. No warnings.

**Misses:** none of substance. The plain fetch that failed for the truth researcher (robots.txt unreachable) worked for Attnd's crawler. The organizer (Moya Art Events, per Eventeny) is not named.

---

## 3. Denton Arts & Jazz Festival: event 120 (pk 413). D2 A2 P0 S2 T2 = 8/10

The import finished at 16:49:34 UTC as job 5190, and the test event is id 120.

**What was built**
- Dates: Fri Sep 10 2027 15:00 to Sun Sep 12 2027 21:00, America/Chicago. These are the prospect's dates (the next edition isn't announced), with the 2026 daily hours (Fri 3-11, Sat 10-11, Sun 11-9) in About. Small inconsistency: two Friday sets (2:00 and 2:30 PM) start before the 3 PM event start.
- Address: "2217 North Carroll Blvd., Denton, TX 76201" (the new venue, North Texas Fairgrounds), pin 33.233698,-97.138789. That is about 0.2 km from truth. The 2025 venue, Quakertown Park, was correctly *not* used for the event.
- Places: 12 built.
  - Main Stage, Festival Stage, Courtyard Stage, River Stage, UNT Showcase Stage, Jazz Stage, Inside the Exhibit Hall, Carol Short Fine Arts Area, Indoor Crafts, Outdoor Crafts, Food Courts, Kid Zone.
  - About 10 of them are distinct real truth places, roughly 33% of about 30. One is a duplicate: "Jazz Stage" (0 items) is the same stage as "Main Stage" (20 items). The truth notes the naming varies between the two.
  - Not built: the 3 gates, Fair Hall, Rodeo Arena, Livestock Barn, the DFF booths, First Aid, cooling stations, restrooms, police, Lost Children, INFO and vendor parking. Some of these went into the amenities text instead.
  - **All 12 pins are outside the fairgrounds.**
    - 9 sit at 700 Oakland St (33.220623,-97.129527), the old Quakertown Park venue, about 1.7 km away.
    - Inside the Exhibit Hall: 400 E Hickory St, downtown, about 2.4 km.
    - Food Courts: 204 E McKinney St, about 2.1 km.
    - Indoor Crafts: 728 N Elm St Ste 100, about 1.5 km.
  - Count: 12 built, about 10 real, 1 duplicate, 0 junk, 12 with the pin outside the area. Truth count: about 30.
- Schedule: 119 timed items on Sep 10-12 2027, all linked to stages.
  - Per stage: Festival 27, Main 20, River 19, Courtyard 18 and Exhibit Hall 3 match the 2026 PDF exactly. UNT Showcase has 32 against the PDF's labelled 14; the PDF's unlabelled block is the likely source.
  - Every truth example matches: Braxton & Rountree Fri 9 PM Main; Denton Community Band Sat 10 AM Festival; Trinity River Jazz Kings Sun 2 PM River; One O'Clock Lab Band Fri 9 PM UNT. The "Ron Funk" typo was fixed.
  - These are 2026 (current-edition) sets shifted +364 days, not the stale 2025 HTML at-a-glance. "Vocal Ensemble Sound Check" is a sound check listed as a set.
- Details: current. The new venue, free admission, no pets (service dogs only), no coolers in the jazz area, an amenities list, gates, and the 2024 shuttle correctly labelled as old ("no shuttle is listed for the current edition"). Missing: the hotel list (there is a link only) and the PreKindle paid-area nuance.

**Import (job 5190):** read the website, 30 pages and 2 files (PDFs, which include the 2026 At-a-Glance). AI cost $0.0425 on claude-haiku-5-5: extract $0.0207 (64.3K in, 29.5K out), 9 detail-fill calls of about $0.021 ("Added details for 98 schedule items and 8 places"), and colours. Duration 200 s: crawl 24 s, extract 95 s, detail fill 73 s. Google calls: 1 geocode and 12 places_text. No "Ignoring geocode" warnings, because every pin was within the 50 km gate. The job's 100 log lines are all "push.content.scheduled … joins the follow-up", so any other warning would have been crowded out.

**Misses and root causes**
- Every place is mis-pinned. Root cause: the places carry no address of their own, so each one goes through a Places Text Search on "<place> Denton Arts & Jazz Festival" biased 50 km around the event pin. Google's POI for the festival still sits at its historic venue (700 Oakland St, Quakertown Park), so 9 of 12 stages snap there. The other 3 match unrelated downtown businesses. Fix: accept a place match only within about 1 km of the event pin, otherwise use the event pin. Results that land on the event's own Google POI shouldn't be trusted when the event address differs.
- Duplicate Jazz/Main Stage. Root cause: extraction merged the stages page ("Jazz Stage") and the PDF ("Main Stage") as separate places. Items link by name similarity of 0.9 or more, so all items went to "Main Stage" and "Jazz Stage" is left empty.
- Gates, services and buildings missing as places. Root cause: extraction put services into the amenities text, and the PDF map labels weren't turned into places. Unclear whether the map labels came through as text.
- Places score 0 only because of the pins. With the pins fixed this would be a 1 (33% real), and 2 would need the map's gates and services.

---

## 4. Harvest Moon Festival of the Arts: event 117 (pk 414). D1 A0 P1 S2 T1 = 5/10

**What was built**
- Dates: starts Fri Oct 22 2027 00:00 with no end time, America/Chicago. The prospect says Oct 22-24 2027. Truth: the next edition isn't announced, the 2026 dates were Oct 23-25, and the Friday is artist load-in, not a public day. No hours, and none are published for 2026. The 2017 Oct 21-22 dates were not used.
- Address: **empty, and the event has no pin**. The log says "Could not geocode event 'Harvest Moon Festival of the Arts'". The prospect card flags "no map pin".
- Places: 1, "Granbury Historic Square", at 201 E Pearl St b202, Granbury, pin 32.44248,-97.786991. That is about 0.7 km east of the courthouse centre (truth 32.4420,-97.7942) and plausible. Langdon Grounds is missing. Count: 1 built, 1 real, 0 junk, 0 off-area. Truth count: 3-5.
- Schedule: 0 items. Truth has none.
- Details: thin but honest. It says the next edition is Oct 22-24 2027 with no times published, and that the source is an older Visit Granbury article. There is no artist count, no admission or parking information, and no wrong year.

**Import (job 5194):** fell back to the prospect fields ("No content could be retrieved from that URL"). 0 pages and 0 files read. AI cost $0.0012 on claude-haiku-5-5, 12.1 s. Google calls: 1 geocode, which failed, and 1 places_text.

**Misses and root causes**
- No event address or pin. Root cause: the fallback AI returned no address, and the event geocode runs on name + address only, with no city or prospect fallback and no region bias. Meanwhile its own place was found and pinned correctly; nothing copies a place's pin up to the event.
- Website not read. Root cause: the seed visitgranbury.com blog post (which the truth researcher could read) returned no content in about 0.8 s. That fits the Simpleview CVB site rejecting the plain urllib "AttndStudio/1.0" fetch. The HTTP status isn't logged, so this is unclear. In any case the seed is a 2017 article and granburysquare.com shows 2022, so a read would have needed stale-edition handling.
- No end time or hours. Same fallback cause as event 114.

---

## 5. Main Street Fest (Grapevine): event 105 (pk 415). D1 A2 P0 S0 T1 = 4/10

**What was built**
- Dates: starts Fri May 14 2027 00:00 with no end time, America/Chicago. The prospect and the site both say May 14-16 2027. The official 2027 hours (Fri 11-11, Sat 11-11, Sun 11-6) are missing. The description even says "Daily times and the full lineup are not in the sources yet", but both are on the site.
- Address: "Historic Main Street District, Grapevine", pin 32.934684,-97.078343. That is about 0.5 km south of truth centre, inside the festival footprint near Dallas Rd.
- Places: **0**. Truth has about 30: 3 stages, the carnival, KidZone, Craft Brew, 3 gates, F1-F4, P1-P5, A1-A2, rideshare and TEXRail. Count: 0 built.
- Schedule: **0 items**. Truth: 18 timed sets on 3 stages (the 2026 lineup).
- Details: generic (stages, craft beer, rides, organized by Visit Grapevine). No ticket prices, parking, shuttle, service-animal rule or Magic Money Card. Not wrong, just thin.

**Import (job 5151):** fell back to the prospect fields ("No content could be retrieved from that URL"). 0 pages and 0 files read. AI cost $0.0011 on claude-haiku-5-5, 11.3 s. Google calls: 1 geocode.

**Misses and root causes**
- Almost everything. Root cause: grapevinetexasusa.com gave the fetcher no content (it failed in about 1.8 s), even though the truth researcher read it fine. The truth also notes the domain has blocked readers before. It looks like a bot or user-agent block on the plain urllib fetch with UA "AttndStudio/1.0", and it hit all 3 Grapevine CVB imports here, plus GrapeFest (pk 406, job 5143: 12.5 s, $0.0012, the same pattern). There is no retry with a browser-like UA, no rendering fallback, and no logged HTTP status. The fallback path then skips detail fill, so there are no places, items, hours, tickets or parking.
- No end time. Same fallback cause.

---

## 6. Grapevine wine trails (Valentine, Spring, HalloWine): event 100 (pk 416). D1 A1 P0 S1 T1 = 4/10

**What was built**
- The event is named "Grapevine Spring Wine Trail". The importer sensibly picked the one trail with a firm date, and the description explains the other two (Valentine Feb 2027, HalloWine Oct 2027).
- Dates: Sat Apr 10 2027 00:00 with no end time, America/Chicago. That matches the prospect and the official date. Missing: the hours (11 AM-6 PM), the Blessing at 10:20 AM and passport pickup 11-4.
- Address: "Grapevine, TX, USA", the city only. The pin, 32.939452,-97.078668, is the city centroid and happens to sit on Main St, about 0.05 km from truth.
- Places: 1, "Main Street winery tasting rooms", a generic catch-all pinned at 409 S Main St (Grape Vine Springs Winery's address, found by places_text). None of the 9 tasting rooms or the 2 check-in points (Peace Plaza, Liberty Park Plaza) is named. Count: 1 built, 0 real named, 1 aggregate (not junk, not a place), 0 off-area. Truth count: 11.
- Schedule: 0 items. Truth has no real schedule, but it does give 1-2 timed items: the Blessing of the Wines & Vines at 10:20 AM, plus the trail and pickup hours.
- Details: correct and current (Spring 2027, from the 26/27 guide) but thin. Nothing on what a ticket includes (glass, passport, 3 tastings per room, food item), the check-in points, the shuttle or the 21+ rule for HalloWine.

**Import (job 5141):** fell back to the prospect fields ("No content could be retrieved from that URL"). 0 pages and 0 files read. AI cost $0.0023 on claude-haiku-5-5, 21.7 s. The extract call shows only 730 input tokens, against about 5,600 on the other fallbacks; unclear why. Google calls: 1 geocode and 1 places_text.

**Misses and root causes**
- No tasting rooms, check-ins, hours or Blessing. Root cause: the same grapevinetexasusa.com fetch failure as event 105, then the fallback (the prospect fields hold no addresses). Reading the site would still have left Valentine and HalloWine short, because grapevinewinerytrail.com shows a bot check.
- City-only address. Root cause: fallback extraction plus a geocode with no venue.
- The catch-all place takes one winery's pin. Root cause: Places Text Search on a generic name.

---

## 7. Grapevine Christmas Capital of Texas season: event 107 (pk 417). D1 A2 P0 S1 T1 = 5/10

**What was built**
- Dates: starts Mon Nov 22 2027 00:00 with no end time, America/Chicago. That matches the prospect, which has no end date. Truth: the **2026 season is under way now** (Nov 23 2026 to about Jan 3 2027), and the 2027 season starts Nov 22 2027. The prospect itself targets the season a year out, so this is a prospect/discovery choice, not an import error. No end date or season span was set.
- Address: "Grapevine, Texas, USA (downtown Historic Main Street area)", pin 32.939452,-97.078668. That is the city centroid, about 0.05 km from truth, so correct partly by luck.
- Places: 2, both real and plausibly pinned. "Historic Main Street" is at 530 S Main St (32.935583,-97.078393), and "Palace Theatre" at 300 S Main St (32.938964,-97.078525).
  - Missing: the North Pole Express / Christmas Market at 705 S Main, Photos with Santa, Peace Plaza Ice Rink, the 9 parking lots, the CVB/Visitor Information Center, and the outlying venues (Gaylord Texan, Great Wolf Lodge, Bass Pro, Nash Farm, Lake Grapevine).
  - Count: 2 built, 2 real, 0 junk, 0 off-area. Truth count: about 25, so 8%.
  - Scored 0 strictly (under the 25% bar). Nothing built was wrong.
- Schedule: 1 item, "Carol of Lights", Mon Nov 22 2027 00:00, with no time and **not linked** to the Historic Main Street place. The 2027 Parade of Lights (Dec 2 2027, in the same CVB guide) is missing, as are the 212 North Pole Express departures and the drone show.
- Details: correct but thin. Carol of Lights, the Parade, Hometown Christmas and the Palace Theatre are named. No parking, street closures, North Pole Express rules, ice rink or market hours.

**Import (job 5157):** fell back to the prospect fields ("No content could be retrieved from that URL"). 0 pages and 0 files read. AI cost $0.0017 on claude-haiku-5-5, 15.6 s. Google calls: 1 geocode and 2 places_text.

**Misses and root causes**
- Nearly all season content missing. Root cause: the same grapevinetexasusa.com fetch failure, then the fallback. Even with the fetch working, the season calendar is a JS widget (the truth says it is empty in plain HTML), so the no-JS fetcher would still miss the 1,400 calendar items. Only the parking, FAQ and North Pole Express pages are static.
- Item not linked to a place. Root cause: the AI gave the item no location (the guide line has no venue), and linking is by name only.
- No end time. The fallback cause, and the prospect has no end date either.

---

## Summary

| event | D | A | P | S | T | total |
|---|---|---|---|---|---|---|
| West Main Arts Festival (114) | 1 | 2 | 0 | 2 | 1 | 6 |
| South Street Art Festival (115) | 2 | 2 | 2 | 2* | 2 | 10 |
| Denton Arts & Jazz Festival (120) | 2 | 2 | 0 | 2 | 2 | 8 |
| Harvest Moon Festival of the Arts (117) | 1 | 0 | 1 | 2 | 1 | 5 |
| Main Street Fest (105) | 1 | 2 | 0 | 0 | 1 | 4 |
| Grapevine wine trails (100) | 1 | 1 | 0 | 1 | 1 | 4 |
| Grapevine Christmas Capital (107) | 1 | 2 | 0 | 1 | 1 | 5 |
| **Group C** | 9 | 11 | 3 | 10 | 9 | **42/70** |

\* Provisional: the TBA time slots come from the 2027 /music page, which I didn't check.

Total AI cost across the 7 imports: about $0.054, all on claude-haiku-5-5.

### Cross-cutting root causes seen in this group (ranked by events hurt)

1. **Website not read, so the import fell back to the prospect fields: 5 of 7 (114, 105, 100, 107, 117).** The causes:
   - A dead seed URL (114).
   - grapevinetexasusa.com and visitgranbury.com (both Simpleview CVB sites) returned no content to the plain urllib "AttndStudio/1.0" fetch in 1-2 s, though a normal reader got through the same day. GrapeFest (406) shows the same pattern.

   Nothing retries with a browser-like UA or tries another source URL, and the job log has no HTTP status. The fallback then skips detail fill.
2. **No end time and no daily hours on the fallback path: 5 (114, 117, 105, 100, 107).** The start is set to 00:00 and end_time stays empty, even when the prospect has an end_date (114, 117, 105). Nothing turns the prospect's end_date or the source's hours into times.
3. **Fallback extraction yields almost no places or items: 4 (105: 0/0, 100: 1 aggregate/0, 107: 2/1, 117: 1/0).** This follows from cause 1: the prospect fields hold no addresses or lineups.
4. **Place pins from Places Text Search "<place> <event>" with a 50 km gate: 2 badly (120: all 12 at the old venue or downtown, 1.5-2.4 km off; 114: about 10 km off in Grand Prairie), plus 1 mild (100: the catch-all snapped to one winery).** The gate is too loose, and a festival's stale Google POI pulls every stage to its old venue. Places without their own address should default to the event pin, or accept matches only within about 1 km.
5. **Event geocode with no city or prospect fallback: 1 (117: no event pin at all, while its own place was pinned fine), plus 1 vague (100: city-only address).**
6. **Minor, 1 each:** a duplicate stage under two names (120, Jazz/Main); an item not linked to an existing place (107); the job log flooded by about 100 push.content.scheduled lines, hiding any geocode warnings (120); and a JS-only calendar that would block 107 even if the fetch worked.
