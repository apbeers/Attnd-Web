# Round 2, group A: scores for the 7 Fort Worth events (dev pk 397 to 403)

Scored 2026-12-04 against `truth-A.md` with `rubric.md`, read-only, after the fixes in develop **166bbd0**. Sources: the
dev console pages, `jobs(job_id)` (now with a `fetch` block on successful jobs) and `list_prospects`. There is no
`event_data` tool on dev yet, so every place and item was read page by page. All round-2 imports ran on 2026-12-04
between 17:39 and 17:42 UTC. Every AI call that ran used **claude-haiku-5-5**. Scoring rules are the same as round 1,
so the totals compare. Borderline calls are marked.

Prospect ids, new event ids and dates (from `list_prospects`, after the import):

| pk | event | round-2 event | prospect dates now | change made by the import |
|---|---|---|---|---|
| 397 MAIN ST | 104 (round 1, still in place) | none, job 5474 failed | Apr 15 to 18, 2027 | none |
| 398 ArtsGoggle | 106 (round 1, still in place) | none, job 5477 failed | Oct 23, 2027 | none |
| 399 Gallery Night | 103 | **121** | Apr 3, 2027 | **set from the site** (was no dates) |
| 400 Stock Show | 102 | **125** | Jan 15 to Feb 6, 2027 | none |
| 401 Red Steagall | 111 | **124** | Oct 22 to 24, 2027 | **set from the site's 2027 header** (was Oct 21 to 23) |
| 402 Lone Star | 110 | **122** | Nov 4 to 7, 2027 | none (the site names no 2027 edition) |
| 403 Food + Wine | 118 | **123** | Apr 8 to 11, 2027 | none (site not read; the site says Apr 1 to 4) |

---

## 1. MAIN ST. Fort Worth Arts Festival (pk 397): import FAILED, not scored (round 1: 8/10, event 104 kept)

See "Failure write-ups" at the end.

## 2. ArtsGoggle (pk 398): import FAILED, not scored (round 1: 7/10, event 106 kept)

See "Failure write-ups" at the end.

---

## 3. Fort Worth Gallery Night (event 121): D2 A1 P1 S2 T2 = **8/10** (round 1: 4)

**What was built**
- **Name:** "Fort Worth Gallery Night - Spring 2027".
- **Dates:** Sat Apr 3, 2027, 11:00 to 21:00, America/Chicago. This is the site's announced Spring 2027 date. The job
  note says so and the prospect was updated (it had no dates). **D2, borderline on hours:** truth says most
  participants open noon to 9 PM. The FAQ says the home page gives 11 AM and the Gallery Night page gives noon; the
  event start took the home page's 11:00.
- **Address and pin:** "Fort Worth, Texas (participating galleries, museums, shops and restaurants across the city)",
  pin 32.755488, -97.330766 (downtown city centre). That is 3.3 km from the Cultural District. Truth is city-level
  (no single venue), so A1, as in round 1.
- **Places:** 12 built, all real participating venues, 0 junk:
  - William Campbell Gallery (217 Foch St), SiNaCa Studios (1013 W Magnolia), Gold Mountain Gallery, Amon Carter
    Museum, Caravan of Dreams Gallery (501 Houston St), Art on the Boulevard, Kimbell Art Museum, Fort Works Art,
    Gallery 440 (440 S Main), McAnthony's, Artspace 111 (111 Hampton St) and Giant Runt.
  - 10 of them are on truth's list (9 known participants plus about 14 frequent members, so about 23 names). That is
    about 43% of truth's names, or 27 to 40% of a typical 30 to 45 venue season.
  - **5 have no pin** (Amon Carter, Kimbell, Art on the Boulevard, Fort Works Art, McAnthony's). The log shows each
    geocode was thrown away at 3.3 to 6.2 km "from the event". The 7 pinned ones sit 2.4 to 3.0 km from the event pin
    and are plausible.
  - Coverage under 60% and 5 unpinned, so P1.
  - The names match truth's member list. The job cannot show whether they came from page text (member links or alt
    text) or the model's own knowledge: the extraction call had only 3,303 uncached input tokens.
- **Schedule:** 0 items. Truth has no central timed schedule, so S2 is the rubric default, as in round 1.
- **Details:** right and current. The description gives Apr 3, 2027, free and public, twice a year. The FAQ covers hours
  (both values on the site), free entry and where the Gallery Guide is. Links go to the Gallery Night and Members pages.
  The round-1 inventions are gone ("2027 dates not announced", "a shuttle between stops"). No parking or getting-there
  text, but truth says the site has none.

**Import facts:** job 5478, website path, no fallback, no hop. 8 pages read, all HTTP 200 (`/gallerynight/`, `/`,
`/gallery-night`, `/about`, `/members`, `/join`, `/news--events`, `/contact`), 256 to 371 KB each, 0.1 to 0.5 s each.
0 files. AI $0.0057 over 3 calls (extraction 3,303 in / 4,783 out, detail fill 10,403 / 1,446, colours). **A first Claude
call failed after 199 ms** and was retried, with no error text in the job. Took 32.6 s. Warnings: 5 "Ignoring geocode
... km from the event" lines.

**Improved vs round 1:** the site is read now (round 1 failed in 0.15 s with "No content"). The date comes from the
site and the prospect was updated. The import-day placeholder is gone, the end time is set and the venues exist.

**Still off, with likely root causes**
- **5 real venues have no pin.** The new distance gate (it looks like about 3 km: 2.99 km was kept, 3.3 km dropped)
  measures from the event pin. For a citywide event that pin is the downtown city centroid, so the Cultural District
  museums 3 to 4 km away get thrown out. The gate needs another reference when the event address is city-level: the
  city's bounds, or the median of the other places' pins.
- **Event pin is the city centroid.** There is no single venue, so this is expected (A1 by the rubric).
- **Start 11:00 vs noon.** The site gives both. Extraction picked the home page's time for the event and kept both in
  the FAQ. Minor.

---

## 4. Fort Worth Stock Show & Rodeo (event 125): D2 A2 P1 S0 T2 = **7/10** (round 1: 5)

**What was built**
- **Name:** "Fort Worth Stock Show & Rodeo 2027".
- **Dates:** Fri Jan 15, 2027, 08:00 to Sat Feb 6, 2027, 22:30, America/Chicago. These are the site's grounds hours,
  8 AM to 10:30 PM, which the FAQ also lists per day. D2 (round 1 had 00:00 and 23:59 placeholders).
- **Address and pin:** "Will Rogers Memorial Center and Ariat Arena, 1911 Montgomery Street, Fort Worth, TX", pin
  32.741021, -97.368957. That is 0.26 km from Ariat Arena and 0.51 km from WRMC. **It is no longer the FWSSR office.**
  The street number is Ariat Arena's, not WRMC's (3401 W Lancaster), but the address names the real venues. A2.
- **Places:** 14 built, 14 real, 0 junk (truth about 75):
  - Venues: Ariat Arena, Will Rogers Coliseum, Will Rogers Memorial Center and the Amon G. Carter Jr. Exhibits Hall.
  - Attractions: Carnival Midway, Petting Zoo & Pony Rides, Milking Parlor, Learning Barn and Doorways to Agriculture.
  - Food and drink: Busch Light Roadhouse and The Corkyard.
  - Services: the Ariat Arena Box Office, the Ariat Arena rideshare pick-up (3526 Harley Ave) and Farrington Field
    Parking.
  - **No pin: 3** (Milking Parlor 4.1 km, Learning Barn 18.9 km, Doorways to Agriculture 12.1 km: the far geocodes
    were thrown away, which is right, but nothing found them on the grounds). **Outside the area: 0** (round 1 put Reata
    3.4 km away downtown).
  - **Stacked pins:** 5 places share one point, 32.745003, -97.367142, about 0.1 km from WRMC (Coliseum, WRMC, Carter
    Hall, Midway, Petting Zoo). 3 share the exact event pin (Busch Light Roadhouse, The Corkyard, Box Office). All
    are inside the grounds.
  - **Coverage is about 19%** (14 of about 75). Missing: 8 of the 9 parking lots, the ticket office, information booth,
    first aid, police and lost and found, the barns, John Justin Arena, the other arenas, and all the food courts that
    round 1 had (Round Up Inn, Reata, Stockman's, Pulido's and others). P1, as in round 1.
- **Schedule: 0 items** (round 1: 10). Truth: `/p/tickets` lists 25 Ariat Arena performances with dates, times and
  prices, plus 4 Coliseum events. **This time `/p/tickets` was read**, along with 4 `/events/2027/...` single-event pages
  (collegiate rodeo performances, the Livestock Appreciation Day luncheon, the Paint Horse show). The timeline says
  "Found 14 locations and 0 schedule items". S0.
- **Details:** mostly right and current.
  - Description: Jan 15 to Feb 6, 2027 at WRMC and Ariat Arena; grounds admission vs separately ticketed rodeo.
  - About: 23 days, "World's Original Indoor Rodeo", what grounds admission covers.
  - Accessibility: mobility devices, accessible parking lots, the Yellow Lot trolley is not wheelchair accessible.
  - Place details hold the rest: bag rules (none on the grounds; 12x6x12 in at Ariat Arena), no pets, outside food,
    strollers, the $20 parking with no in-and-out, box office hours and phone, Ariat Arena guest services.
  - Not visible: the grounds admission prices ($15 / $8 / free) and same-day re-entry.
  - Getting there and Policies at event level are empty.
  - The FAQ's first answer is a 23-day hours list, and the page shows the FAQ cut off at "Sunday, January 31:". Either
    the page reader cuts long values or the stored text is cut. Unclear which.
  - **T2, borderline** (round 1 T1 for missing hours, parking, bags and pets, which are now present).

**Import facts:** job 5483, website path, no fallback, no hop. 40 pages fetched, 39 used, 1 refused
(`/p/plan-a-visit/childrens-barnyard`, HTTP 404). 0 files. The visitor pages came first (home, `/p/tickets`, the visitor
FAQ, grounds admission, travel, grounds map, walking map, hotels, midway, shopping, kids' pages). **5 pages are
byte-identical duplicates** under a second path (`mooseum-experience`, `kids-gone-wild`, `milking-parlor`,
`doorways-to-agriculture` and `hotel---test/lodging`), plus `sitemap.aspx`. AI $0.0159 over 3 calls (extraction 49,068
in / 22,001 out, 76.8 s; detail fill 3,487 / 343; colours). Took 115.5 s. Warnings: 3 "Ignoring geocode" lines. No
"Content truncated" line.

**Improved vs round 1:**
- Visitor pages now win the crawl budget (round 1 read exhibitor premium lists and missed `/p/tickets` and the FAQ).
- Real grounds hours, an end time and a venue address instead of the office.
- No pin far off site.
- Bag, pet, parking and accessibility facts are in.
- New place types: box office, rideshare, parking.

**Still off, with likely root causes**
- **0 schedule items although the performance list was read (a NEW regression: round 1 had 10).** Cause unclear from
  the job. Either Haiku returned no items, or a step after extraction dropped them. The extraction produced 22K output
  tokens, much of it a 23-day hours list and long place details, so the items may have lost out in the output. Or a
  new rule (past-edition, carried-over or hours-as-items) drops dated items. The raw extraction of job 5483 would
  settle it. Test: `/p/tickets` must yield about 25 Ariat Arena items.
- **Low place coverage (old).** The 68 grounds-map names (in the map widget markup) are still not turned into places.
  Parking lots and services stay mostly in text. The food courts disappeared this round.
- **Stacked pins (old, changed form).** The AI now gives places the venue's address ("Will Rogers Memorial Center,
  Fort Worth, TX"), so they all geocode to one point. The fix asked for searching places without their own address by
  name, but a shared venue address still counts as "own address". Search by name first and use the venue address only
  as the bias.
- **3 attractions unpinned (old).** After the far result is rejected, the "<place>, <city>, <state>" retry didn't find
  them, or didn't run.
- **Crawl duplicates.** The same content under two paths takes 5 of the 40 page slots. Dedupe by content hash.

---

## 5. Red Steagall Cowboy Gathering & Western Swing Festival (event 124): D2 A2 P2 S1 T2 = **9/10** (round 1: 9)

**What was built**
- **Name:** "Red Steagall Cowboy Gathering".
- **Dates:** Fri Oct 22, 2027, 18:00 to Sun Oct 24, 2027, 16:30, America/Chicago. These match the site's 2027 header
  ("October 22-24, 2027"). The job note says so, and **the prospect was updated** from Oct 21 to 23. D2.
- **Address and pin:** "Fort Worth Stockyards, Fort Worth, TX", pin 32.789275, -97.34702. That is 0.10 km from Cowtown
  Coliseum. A2.
- **Places:** 11 built (truth 10). They are the same as round 1: the 10 truth places plus PH Barn Door. 0 junk. 8 of 11
  were checked, all in the Stockyards: Cowtown Coliseum 0.1 km from the event pin, River Ranch (500 NE 23rd St) 0.5 km.
  P2.
  - Place text is stale and now disagrees with the items. For example, "Gala on Thursday evening" while the gala item
    is on Friday, "chuck wagons arrive ... on Friday at noon" while that item is on Saturday, and the Livestock
    Exchange Lawn "Oct 25" wording.
- **Schedule:** 27 items (truth: 21 timed rows; round 1: 37). Each item is linked to the right venue and carries
  "From the 2026 schedule; the 2027 lineup isn't out yet". The description says the same. Some items also carry "Time
  to be confirmed".
  - **But every item is one weekday late.** The job moved the 2026 schedule **365 days** to start on Fri Oct 22, 2027.
    The 2026 edition started on a Thursday (the gala, Oct 22, 2026), so everything slid a weekday:
    - the gala is now on Friday;
    - "Ranch Rodeo (Friday)" is on **Saturday** Oct 23;
    - "Chuck Wagon Camp (Saturday)", the Matinee, the Finals and the Western Swing Festival are on **Sunday** Oct 24;
    - **5 items fall on Monday Oct 25, 2027, after the event ends** (Sun Oct 24, 16:30): Cowboy Church, Chuck Wagon
      Camp (Sunday), the Children's Chuck Wagon Cookoff, the Chuckwagon Awards and the camp breakdown.
  - The labels "(Friday)", "(Saturday)" and "(Sunday)" in item names now contradict their days.
  - S1: the carried-over marking is now there, but the days are wrong. Round 1 was S1 for having no marking.
- **Details:** good and honest.
  - Description: carried-over caveat.
  - About: history, the producer, and "the 2026 tentative schedule runs Thu Oct 22 to Sun Oct 25".
  - FAQ: tickets and the asterisk rule, chuck wagons don't feed the public.
  - Amenities: the Cowtown box office phone.
  - Policies and Getting there: lodging streets.
  - T2.

**Import facts:** job 5505, website path, no fallback, no hop. 17 fetches:
- 14 HTML pages, all HTTP 200;
- the schedule PDF, used ("pdf: 1 page");
- the Tribe events API: "feed: HTTP 404";
- `/events/?ical=1`: "feed: no events".

The WordPress feed probes ran but found nothing. AI $0.0144 over 3 calls (extraction 26,011 in / 18,717 out, 63.9 s;
detail fill 13,354 / 3,463; colours). Took 84.8 s. **Log: `server.exception` "Could not link test event 124 to its
prospect"**, although `list_prospects` shows the prospect on 124. Push log: 2 lines (round 1: dozens).

**Improved vs round 1:** carried-over marking on every item and in the description. The prospect dates were corrected
from the site. The end date is the site's last day. The push-log noise is gone.

**Still off, with likely root causes**
- **Weekday-breaking shift (NEW regression).** The aligner now uses the plain date gap between the extraction's first
  day and the new start (365 days). It should keep weekdays (shift by a multiple of 7, here 364), or map the source
  edition's days onto the announced days. After shifting, it should check that no item falls outside the event range,
  and flag or clamp any that do. In round 1 the shift happened to be 364 days.
- **End time borrowed from the wrong day.** The end is Oct 24 at 16:30. 16:30 is the camp breakdown's time, but that
  item now sits on Monday.
- **Stale 2026 dates and weekdays in place texts (old).** The carried-over rewrite touches item descriptions only, not
  place snippets and descriptions.
- **The link exception.** It needs a look in the logs. It may be a harmless second link attempt, but it is filed as an
  exception.

---

## 6. Lone Star Film Festival (event 122): D2 A1 P1 S1 T1 = **6/10** (round 1: 2)

**What was built**
- **Name: "Lone Star Film Festival 2026"** for an event dated 2027. This is a new defect: round 1 named it "... 2027".
- **Dates:** Thu Nov 4, 2027, 00:00 to Sun Nov 7, 2027, 23:59, America/Chicago. These are the prospect's dates. The site
  announces no 2027 edition, and gives no hours in text.
  - The job note: "Moved the event and its schedule 364 days later ... Set the end to Sunday, November 7, 2027".
  - **D2, borderline.** The prospect's dates, end set, and the site gives no hours, so the midnight start and the 23:59
    end are the designed fallback. Round 1 was D1 for the missing end.
- **Address and pin:** "Fort Worth, Texas", pin 32.755488, -97.330766 (city centroid). That is 3.1 km from the Modern
  Art Museum. **It is no longer the Film Society's office** (round 1: 329 S Main St, 3.6 km away, A0). The site's text
  never names the Modern. A1.
- **Places:** 2 built.
  - **Bowie House** (the gala venue, real) has **no pin**. The log has "Ignoring geocode for 'Bowie House': 4.0 km from
    the event". That is the correct result (3700 Camp Bowie Blvd is about 4 km from downtown), rejected by the same
    distance gate as on Gallery Night.
  - **Aloft Fort Worth Downtown** (the hotel deal, pinned at 334 W 3rd St) is junk, as in round 1. Its text is the stale
    2026 offer ("ends October 23").
  - The Modern Art Museum is missing. Real 1, junk 1, unpinned 1, against truth's 2 to 4. P1.
- **Schedule:** 1 item.
  - "Lone Star Film Society Gala 2026" at Bowie House, **Fri Nov 12, 2027, 00:00**: the 2026 gala (Fri Nov 13, 2026)
    moved 364 days.
  - Marked "From the 2026 schedule" and "Time to be confirmed (the website gives only the day)".
  - **The item is 5 days after the event ends** (Nov 7).
  - No screenings (they are on Eventive, another host, robots-blocked and JS-only).
  - S1: one real item on a wrong day. Round 1 was S0.
- **Details:** thin and partly stale.
  - Description: "The 20th Annual Lone Star Film Festival runs November 5-10, 2026" (truth: screenings Nov 4 to 11),
    "Top 50", and the 2026 gala at Bowie House, with the carried-over caveat.
  - About: the society's mission and film camps.
  - Policies: the gala is black tie.
  - Getting there: only the Aloft hotel block and valet.
  - Nothing on the Modern, passes or Eventive. No FAQ.
  - The gala honorees are now present, on the item.
  - With the "2026" title, T1, borderline T0.

**Import facts:** job 5515, website path (Wix), no fallback, no hop. 18 pages read, all HTTP 200, 0.8 to 1.3 MB each.
They include past or low-value pages (`/lsff-2026-winners`, `/2022-film-camp-photos`, `/jobs-2026`, `/info-form-26`,
`/donate-2025`, `/past-honorees`, the film camps). 0 files. AI $0.0035 over 2 calls (extraction 14,327 in / 5,127 out,
19.6 s; colours). Took 24.9 s. Warning: 1 "Ignoring geocode" line. **The job does not say that the schedule lives on
Eventive and could not be read** (round-1 request §4 asked for that).

**Improved vs round 1:** the office is no longer the venue. The end is set. Bowie House is found as a place, and the
gala is an item, marked carried over and time-to-be-confirmed.

**Still off, with likely root causes**
- **Title year from the past edition (NEW).** The extraction named the event after the edition it read (2026), and
  nothing rewrites the name's year when the event is aligned to 2027. The name should follow the aligned dates, or
  carry no year.
- **Gala item outside the event range (NEW, same family as Red Steagall).** The shift doesn't check items against the
  new start and end. The gala is also 2 days after the screenings in truth (Nov 13 vs Nov 11), so the prospect's
  4-day range can't hold it anyway. Flag such items rather than put them out of range.
- **Bowie House unpinned (NEW gate behaviour).** The distance gate measures from a city centroid (see Gallery Night).
- **No venue (old).** The Modern is not in any page text. The dates and venue are in images, and the schedule is on
  `lsff26.eventive.org` (robots-blocked, JS). Out of reach by design, but the job should say so.
- **Low-value pages and the hotel page (old).** Junk (Aloft) and stale text come from `/hotel-deal`, and the past-year
  pages fill the read. Rank the hotel and past-year pages lower, or keep hotel offers out of places.

---

## 7. Fort Worth Food + Wine Festival (event 123): D1 A1 P1 S0 T1 = **4/10** (round 1: 2)

**What was built**
- **Dates:** Thu Apr 8, 2027, 00:00 to Sun Apr 11, 2027, 23:59, America/Chicago. These are the prospect's dates; **the
  site says Thu Apr 1 to Sun Apr 4, 2027.** The end is set now, but the days are a week late. D1, as in round 1.
- **Address and pin:** "Clearfork, Fort Worth (venue varies by night)", pin 32.709824, -97.399502. That is about 1.6 km
  from Heart of the Ranch at Clearfork (truth coordinates are approximate). "Venue varies by night" is wrong: all four
  events are at Heart of the Ranch. A1 (round 1: city centre, 9.3 km, A0).
- **Places:** 1, "Clearfork" (the area name of the real venue), on the same pin as the event. Its text says the 2027
  venue "is not listed in the sources". Truth has 3 to 5 places: Heart of the Ranch, the BMW shuttle pickup at
  5600 Clearfork Main, on-site parking and the live-fire area. **P1, borderline:** one vague real place is about 25%
  of truth.
- **Schedule:** 4 items, "Food and wine night 1 (of 4)" to "... 4 (of 4)", Thu Apr 8 to Sun Apr 11 at 00:00, with no
  place. Each says "Time to be confirmed (the website gives only the day)", **although the website was never read.**
  Truth: Tacos + Tequila (Thu), The Main Event (Fri), Fork + Fire (Sat) and The Big Brunch (Sun, 12:30 to 3 PM), on
  Apr 1 to 4. These are invented placeholders on the wrong days, so S0.
- **Details:** thin and partly wrong. A "four-night series ... each night held at one venue (Clearfork in 2026)" with
  "dates shown are for the next edition, April 8 to 11, 2027" (wrong). About: the 2026 edition ran Apr 9 to 12. Missing:
  21+, tickets and prices, what's included, the shuttle and parking, no pets. No FAQ. T1.

**Import facts:** job 5523, **prospect-fields fallback**. The new fetch block shows 3 tries, each "Could not load :
Remote end closed connection without response", with no HTTP status:
- `https://fwfwf.org/` (98 ms)
- `https://www.fwfwf.org/` (97 ms)
- `http://fwfwf.org/` (64 ms)

`fell_back_to_prospect: true`. Then "Read your notes". AI $0.0020 over 2 calls (6,875 in / 3,523 out; colours). Took
16.7 s. The prospect's dates were left alone, which is correct since nothing from the site was read.

**Improved vs round 1:** the job now says exactly why it fell back, and it tried the `www` and `http` variants. The end
is set. The pin is in the right part of town (Clearfork) instead of downtown.

**Still off, with likely root causes**
- **Site still not read (old).** fwfwf.org drops the connection right after the request, on all three variants, in
  under 0.1 s. That is most likely a host or WAF rule against the bot user agent or the header set. Python's
  `http.client` reports it as RemoteDisconnected. The researcher's plain fetch got HTML the same day. Per the round-1
  constraints this is acceptable if reported, and it is now reported. Worth a check of which header triggers it (unclear).
- **Invented "time to be confirmed" items on the fallback path (NEW regression).** The new rule that keeps a dated item
  without a time also turns "a four-night series" in the prospect notes into 4 placeholder items. It even writes "the
  website gives only the day" when no website text was read. Items from prospect notes, or with no source text, should
  not be created.
- **Wrong dates (old, a consequence of the fallback).** With the site unread, the prospect's Apr 8 to 11 stands.

---

## Summary

| event | D | A | P | S | T | total | round-1 total |
|---|---|---|---|---|---|---|---|
| MAIN ST. Fort Worth Arts Festival (397; job 5474 failed, event 104 kept) | - | - | - | - | - | not scored | 8 |
| ArtsGoggle (398; job 5477 failed, event 106 kept) | - | - | - | - | - | not scored | 7 |
| Fort Worth Gallery Night (399, event 121) | 2 | 1 | 1 | 2 | 2 | **8** | 4 |
| Fort Worth Stock Show & Rodeo (400, event 125) | 2 | 2 | 1 | 0 | 2 | **7** | 5 |
| Red Steagall Cowboy Gathering (401, event 124) | 2 | 2 | 2 | 1 | 2 | **9** | 9 |
| Lone Star Film Festival (402, event 122) | 2 | 1 | 1 | 1 | 1 | **6** | 2 |
| Fort Worth Food + Wine Festival (403, event 123) | 1 | 1 | 1 | 0 | 1 | **4** | 2 |
| **The 5 scored** | 9 | 7 | 6 | 4 | 8 | **34 / 50** | 22 / 50 |

- Leaving the round-1 events of the two failures in place, group A is 49/70 (round 1: 37/70). Counting the two failures
  as 0, it is 34/70.
- Borderline calls: Gallery Night D (11:00 vs noon), Stock Show T, Lone Star D and T, Food + Wine P.
- AI cost of the 7 jobs: $0.0564, all claude-haiku-5-5. That includes $0.0149 spent on the failed MAIN ST job; the failed
  ArtsGoggle call was rejected with no cost.
- Imports took 16.7 to 115.5 s.
- Push-log noise is fixed: 1 or 2 lines per import, against 35 to 100 in round 1.

---

## Failure write-ups (for bug reports)

### Job 5474, MAIN ST. Fort Worth Arts Festival (pk 397): TypeError while saving

- **Error:** "Something went wrong while reading your event: '<' not supported between instances of 'NoneType' and
  'datetime.datetime'". Log: `server.exception` "Ingest job [id] crashed". Status failed after 57.7 s, peak memory
  274 MB. `can_retry`: https://www.mainstreetartsfest.org/.
- **Timeline:**
  1. Started 17:39:34.
  2. "Read 40 web pages (2 refused (HTTP 404 ×2), 4 skipped for robots.txt)". The log says "Read 41 of 47 pages".
  3. "Read 1 file from the website" (17:39:49). Which file isn't shown.
  4. "Content truncated: 215415 → 200000 chars".
  5. "Understood the event": one Haiku call, 40.0 s, 106,967 in / 9,619 out, **$0.0149**.
  6. "Checked addresses on the map": 12 geocode and 2 places_text calls, all ok. Log: "Ignoring geocode for 'Thomas J.
     Henry Stage': 37.4 km from the event".
  7. **"Saving 11 locations and 0 schedule items…" → failed** at 17:40:31.975. The job failed at 17:40:32.
- **Where it failed:** after extraction and geocoding, in the save and date step: diff.create_event_from_extraction or
  the new date alignment and hours code that runs with it. Nothing was saved: no event, and prospect 397 still points to
  round-1 event 104 (8/10).
- **What it points to:**
  - The extraction gave **0 schedule items**. Round 1 had 6, including the daily-hours items.
  - So the event start and end now depend on the extraction's own dates or daily hours, and one of those is None.
  - Most likely, new code compares a None start, end or day-hours value with a datetime. Candidates: "site announces a
    future edition: compare its start with the prospect's or with now", "end missing or on another day", or a
    `min`/`sorted` over daily hours with a day whose time is null.
  - Round 1 lost Saturday's hours item, so a null Saturday time is plausible. Unconfirmed: the job shows no traceback.
- **Also wrong in the job record:**
  - The crash is filed under the unrelated error group 1, "TaskFailed: refresh: No content could be retrieved from
    that URL." (count 4).
  - **A failed job has no `fetch` block**, so the 40 pages, the two 404s, the robots skips and the 1 file can't be
    seen.
- **Ask:**
  - Guard every date and hours comparison against None, and add a regression test from this case: MAIN ST daily hours
    Thu to Sun, one day without a time, no items.
  - Save the fetch block and a traceback summary on failure.
  - Give a new exception type its own error group.

### Job 5477, ArtsGoggle (pk 398): image over 8000 px sent to Claude

- **Error:** "The AI couldn't read those sources (Claude: ImageDimensionsTooLargeError: Error code: 400 ...
  'messages.0.content.2.image.source.base64.data: At least one of the image dimensions exceed max allowed size: 8000
  pixels' ...). Please try again." Anthropic request id `req_011Chh6ZVrmjo9CpGqS4x36y`. Status failed after 79.0 s, peak
  memory 324 MB, AI cost $0 (the call was rejected), no AI calls recorded. `can_retry`: https://artsgoggle.org/.
- **Timeline:**
  1. Started 17:39:43.
  2. "Read 40 web pages". The log says "Read 43 of 43 pages", with no refusals.
  3. "Read 3 files from the website" at 17:41:01, so the read phase took about 78 s.
  4. "Content truncated: 225676 → 200000 chars".
  5. "Finding the locations and the schedule…": the first Claude call failed in 511 ms.
  6. The job failed at 17:41:02.
- **Which image:** content block 2 of the first message, so one of the first images attached. The job doesn't name the
  file, because failed jobs have no `fetch` block. From truth, the candidates are the block map
  `2026ArtsGoggle-Map-Blocks-...jpg`, the trolley map `AG26FREETROLLEYmap.webp`, or a tall lineup image from `/stages`.
  A long stitched lineup or map image is the likely one (unclear).
- **Where it failed:** the new lineup, map and image reading puts images into the extraction call as base64 blocks
  without resizing them. One oversized image fails the whole import, and the message tells the user to "try again",
  which would fail the same way every time. Event 106 (7/10, round 1) is still the test event. Filed under the same
  unrelated error group 1.
- **Ask:**
  - Downscale every image before sending (long edge 1,568 px or less is enough for Claude and keeps cost down; never
    over 8,000 px). Split very tall images into tiles.
  - On an image error, drop that image and retry once without it.
  - List the files read, with sizes and pixel dimensions, in the fetch block, on success and on failure.
  - Add a test with a 1,000 × 9,000 px image.

---

## Remaining root causes in this group (ranked by events hurt)

### NEW regressions (introduced by the round-1 fixes, develop 166bbd0)

1. **The import crashes and builds nothing (2 events: 397, 398).** See the write-ups above. There are two separate
   bugs: a None-vs-datetime comparison in the new date and hours code, and images over 8000 px sent unresized. Both
   also show that failed jobs keep no fetch block and get filed under the wrong error group.
2. **Shifting the past schedule by the plain day gap breaks weekdays and leaves items outside the event (2 events:
   401, 402).**
   - Red Steagall moved 365 days: every item is a weekday late and 5 items fall on Mon Oct 25, after the Oct 24 end.
     The end time came from a Monday item.
   - On Lone Star, the gala lands on Nov 12, after the Nov 7 end.
   - Fix: shift by a multiple of 7, check every item against the new range, and flag what falls outside.
3. **The distance gate measures from a city-centroid event pin (2 events: 399, 402).** Real venues 3 to 6 km out get no
   pin: 5 of 12 on Gallery Night, plus Bowie House. When the event address is city-level or multi-venue, gate against
   the city's bounds or the median of the other pins.
4. **Stock Show schedule fell from 10 items to 0, although `/p/tickets` was read (1 event: 400).** Root cause unclear:
   the extraction returned no items, or a new filter dropped them. The output went to a 23-day hours list and long place
   details. Needs the raw extraction of job 5483.
5. **"Time to be confirmed" items invented on the fallback path (1 event: 403).** 4 "Food and wine night N (of 4)"
   placeholders come from prospect notes, with "the website gives only the day" although nothing was read.
6. **The event title takes the past edition's year (1 event: 402).** "Lone Star Film Festival 2026" on a 2027 event.

### Old issues still present

1. **Schedules in JavaScript widgets, on other hosts or in images stay unread, and the job doesn't say so (2 scored
   events: 400 `/events` widget, 402 Eventive; 397 and 398 untested this round).** Lone Star's job note doesn't mention
   Eventive, as the round-1 request asked.
2. **Stale past-edition text in place and item details (2 events: 401, 402).** Red Steagall place snippets still say
   "Thursday evening" and "Oct 25". Lone Star's Aloft text is the 2026 offer. The carried-over rewrite covers item
   descriptions only.
3. **A site that refuses the fetcher drives the whole score down (1 event: 403).** fwfwf.org closes the connection on
   https, www and http. Fallback follows: the prospect's wrong dates, invented items, thin details.
4. **Low place coverage and stacked pins on big sites (1 event: 400).** 14 of about 75 places. The grounds-map names
   aren't made into places. Places that share the venue's address all geocode to one point (5 on one WRMC point, 3 on
   the event pin). Far results are now rejected, but the retry by name doesn't find them.
5. **No venue in the page text means a city-level pin (1 event: 402; 399 is city-level by nature).** Lone Star's Modern
   Art Museum appears only in images and on Eventive.
6. **Crawl waste (2 events: 400, 402).** Stock Show: 5 byte-identical duplicate pages under second paths, plus
   `sitemap.aspx`. Lone Star: past-year and form pages (2022 camp photos, jobs, info form, donate 2025).
7. **Minor:**
   - Gallery Night: the first Claude call failed in 199 ms with no error text before the retry worked.
   - Red Steagall logged `server.exception` "Could not link test event 124 to its prospect", although the link exists.
