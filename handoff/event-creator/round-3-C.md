# Round 3, group C: event creator scores (DEV, develop 6d8cdb9, Dec 4 2026)

Scored against truth-C.md, rubric.md and the prospects' dates, the same way as round-1-C.md and round-2-C.md, so the rounds compare. Everything was read from the dev console (read_page), the jobs tool and list_prospects; nothing on dev was changed. The `event_data` MCP tool still isn't on dev, so each event was read page by page (edit, locations and each location, schedule and sample items). Distances are approximate: haversine from the built lat/lng to truth's approximate coordinates.

Job ids: the job key is `ingest:<task key>` (not `task:<key>`). The job list shows no event id, so each job was matched by its key, then confirmed by its title and its two "Content push for event <old> / <new>" log lines. All 7 jobs started 18:48-18:49 UTC and finished with status ok by 18:49:50.

Prospect dates before the round-3 imports (list_prospects, 18:44 UTC): 411 Sep 18-19 2027 · 412 none · 413 Sep 10-12 2027 · 414 Oct 22-24 2027 · 415 May 14-16 2027 · 416 Apr 10 2027 · 417 Nov 22 2027 (no end). Afterwards only 412 changed (now Apr 9-11 2027, from the site).

New test events: 411 → 153, 412 → 155, 413 → 160, 414 → 157, 415 → 156, 416 → 158, 417 → 159 (round 2: 132, 134, 139, 135, 136, 137, 138).

---

## 1. West Main Arts Festival: event 153 (pk 411), job 5992. D2 A2 P1 S2 T1 = 8/10 (round 2: 7, round 1: 6)

**What was built**
- Dates: Sat Sep 18 2027 00:00 to **Sun Sep 19 2027 23:59**, America/Chicago (prospect dates; the job: "Set the event's dates to the next edition's (Saturday, September 18, 2027, from the prospect)"). The 00:00 end from round 2 is fixed. No hours: the site is dead and gives none, so they aren't required. Truth: a one-day Saturday event, noon-6 PM in 2026, with no 2027 date announced.
- Address: "West Main St, downtown Arlington". **Event pin 32.736963,-97.108534, about 0.08 km from truth** (round 2: 0.65 km west).
- Places: 1, "West Main Street" (Venue), pinned at 32.736955,-97.116122, about 0.65 km west, still on W Main St. The event pin and the place pin have swapped compared with round 2. "Artist booths" from round 2 is gone. Count: 1 built, 1 real (an area), 0 junk, 0 unpinned, 0 outside. Truth: about 3 unnamed stages and no map.
- Schedule: 0 items. Truth has no timed schedule, so S stays 2.
- Details:
  - The description is right but thin: "A arts festival on West Main Street ... 70+ artist booths and three stages ... Organized by Create Arlington. Next edition dates: Saturday, September 18, 2027 to Sunday, September 19, 2027." It has a grammar slip ("A arts"), drops "one-day", and the organizer is now Create Texas.
  - The About is "Organized by Create Arlington. Official website: <the dead 404 URL>".
  - There is no FAQ: nothing on free admission, all ages, lawn chairs or pets.
  - The place About uses internal wording: "The sources list 70+ artist booths and three stages ... but do not name the stages".
  - The "staff notes" / "Attnd's records" wording is gone.

**Import facts (job 5992)**
- Pages: 7 tries, 0 used. The seed `createarlington.com/west-main-arts-festival` returned HTTP 404 three times (https www, https bare, http bare) and HTTP 503 once (http www). The root `https://createarlington.com/` returned 503. The roots `https://www.createarlington.com/` and `http://createarlington.com/` returned HTTP 200 with 127,875 B, but were not used ("site root: doesn't mention the event", which is right: the root promotes Vibe Fest).
- summary: refused {404:3, 503:2}, skipped 2, no not_read.
- No followed hop and no alternate. fell_back_to_prospect true, with the "Read your notes" step. 0 files. No schedule retry.
- AI: $0.0014 on claude-haiku-5-5 (extract 6,771 in / 2,387 out $0.0013; colours $0.0001), 15.9 s. Google: 3 geocodes, 2 places_text.
- Log: the fallback line "the website gave nothing ... importing from the prospect's details", plus 2 push lines (132, 153). No warnings.

**Improved vs round 2**
- The end is set to 23:59 on Sep 19 (D 1 → 2).
- The prospect and staff notes are no longer quoted in the About.
- The event pin is now on the festival block.

**Still off, with root cause**
- The event is thin: no stages, no free/all-ages/lawn-chairs facts, no FAQ. Root cause: the seed is dead and the facts live only on arlingtontx.gov and downtownarlington.org pages. Neither is a prospect URL, and the alternate-page search found nothing to try.
- The dead official URL appears in the attendee About. Root cause: the fallback writes the prospect's URL as "Official website" without checking that it answered (it returned 404 in this same job).
- Internal wording ("The sources list ...") in the place About. Root cause: the fallback prompt doesn't forbid source/meta talk in attendee fields. These are not notes, but they read like them.
- The organizer name is outdated (Create Arlington, now Create Texas). This comes from the prospect, so it's minor.

---

## 2. South Street Art Festival: event 155 (pk 412), job 5995. D2 A2 P2 S2* T2 = 10/10 (round 2: 10, round 1: 10)

**What was built**
- Dates: Fri Apr 9 2027 15:00 to Sun Apr 11 2027 17:00, America/Chicago. **The prospect, which had no dates, now has 2027-04-09 to 2027-04-11** (the job: "The prospect had no dates: set them from the website (Friday, April 9, 2027 to Sunday, April 11, 2027)"). That matches TheCraftMap.
- Hours: the FAQ gives Fri 15-20 "(Festival site says ... opens to the public at 4pm on Day 1; schedule lists 3pm-8pm.)", Sat 11-20 and Sun 11-17.
- Address: "300-500 block East South Street", pin 32.734796,-97.103583, about 0.1 km from truth.
- Places: 2.
  - The festival grounds, at the event pin, with an image.
  - "Downtown parking (streets and garages)", a generic area at 32.736664,-97.107451 (about 0.45 km), with the address "Downtown Arlington". It is the round-2 parking place under a new name.
  - Count: 2 built, 1 real named place plus generic parking, 0 junk. Truth: 1.
- Schedule: 8 "Live music performance (TBA)" slots (Fri 5:00 and 7:00; Sat 11:30, 1:00, 5:00 and 7:00; Sun 12:00 and 1:30), the same as round 2. They are now **"No specific location"** (round 2 linked them to the grounds). Still provisional (*), as in rounds 1-2.
- Details: current and correct. Free entry, about 100 artists, free parking, lawn chairs, no coolers, leashed dogs, and the Zapplication artist deadline (Dec 31 2026). Round 2's garbled "ran 2013-2025 under the previous name" line is gone. The organizer (Moya Art Events) is still not named. No notes leak.

**Import facts (job 5995)**
- Pages: 7, all HTTP 200 and used: /ssaf 124,283 B, /festival-info, /music, /artists, /food, /sponsors, /contact-us.
- No refusals, follow, alternate or fallback. 0 files. No schedule retry.
- AI: $0.0042 on claude-haiku-5-5 (extract 9,222 / 5,660 $0.0032; detail fill 4,947 / 391 $0.0005; colours 5,167 / 155 $0.0005), 27.5 s. Google: 1 geocode.
- Log: 2 push lines (the new one "in 13768 ms"). No warnings.

**Improved vs round 2**
- The prospect now takes the site's dates (round-3 change 3).
- The garbled history line is gone.

**Still off, with root cause**
- The TBA slots lost their link to the grounds (NEW, minor). Root cause: the round-3 rule appears to unlink items whose source names no location. That is defensible for an event with a single place, but the app no longer shows them on the grounds.
- The event starts at 3 PM but the site gives a 4 PM public opening (old). Root cause: the start comes from the earliest time on the page, and the public time is left as a note.

---

## 3. Denton Arts & Jazz Festival: event 160 (pk 413), job 5996. D2 A2 P1 S1 T1 = 7/10 (round 2: 8, round 1: 8)

**What was built**
- Name: "Denton Arts & Jazz Festival 2027" (round 2: "...2026").
- Dates: Fri Sep 10 2027 15:00 to Sun Sep 12 2027 21:00, America/Chicago. These are the prospect's dates; no 2027 date is announced.
  - The job: "Moved the event and its schedule 364 days later ... Dates in the name, description, FAQ and place details moved with it."
  - The FAQ hours now read "Friday, September 10: 15:00 to 23:00; Saturday, September 11: 10:00 to 23:00; Sunday, September 12: 11:00 to 21:00": the 2026 hours on the right 2027 days.
  - The prospect is unchanged.
- Address: "North Texas Fairgrounds, 2217 North Carroll Blvd, Denton, TX 76201", event pin 33.234071,-97.13824, about 0.26 km from truth.
- Places: **11 built (round 2: 20)**, with **no place pinned on the fairgrounds**.

  | place | pin | distance / note |
  |---|---|---|
  | Main Stage (Jazz Stage merged) | **none** | |
  | Courtyard Stage | **none** | |
  | River Stage | **none** | |
  | UNT Showcase Stage | **none** | log: "Ignoring geocode ... 3.2 km from the event" |
  | Festival Stage | **none** | |
  | First Aid and Cooling Stations | **none** | log: "Ignoring geocode ... 3.1 km" |
  | Accessible fairgrounds (Entrance) | **none** | junk: a statement made into a place from the amenities list |
  | Children's Art Tent | 33.22066,-97.132566 | 1.7 km south, **0.4 km from Quakertown Park, the old venue** |
  | Food Courts | 33.215019,-97.133898 | 2.2 km south, **0.5 km from Quakertown Park** |
  | Restrooms | 33.238856,-97.154202 | 1.3 km west; the address was rewritten to "2001 W Windsor Dr, Denton, TX 76207", an unrelated site |
  | Info booths | 33.227069,-97.127473 | 1.5 km; the address was rewritten to "Information Booth, Denton, TX 76201", a Places hit for the generic name |

  - Missing vs round 2: North, South and Front Gates; Kid Zone; Indoor Fine Arts; Indoor and Outdoor Crafts; Beer & Wine (DFF) booths; Vendor and Public Parking.
  - Missing vs truth: Fair Hall, Rodeo Arena, Livestock Barn, the Exhibit Hall stage, Police and Lost Children.
  - Count: 11 built, 10 real (about 33% of about 30), 1 junk, **7 unpinned, 4 pinned 1.3-2.2 km away at other sites**.
- Schedule: **20 items (round 2: 36, round 1: 119), all on the Main Stage**: Fri 5, Sat 8, Sun 7. That is the complete Main/Jazz Stage (truth: Main 20) and nothing else.
  - Every item says "From the 2026 schedule; the 2027 lineup isn't out yet." Each has a performer line and a link to /stages/jazz-stage/. No end times.
  - Festival 0/27, River 0/19, Courtyard 0/18, UNT 0/14, Exhibit 0/3. About 20/101 = 20%.
  - Truth examples: Tom Braxton & Lin Rountree, Fri 9 PM Main: **yes**. Denton Community Band, Sat 10 AM Festival: **missing**. Trinity River Jazz Kings, Sun 2 PM River: **missing**. One O'Clock Lab Band, Fri 9 PM UNT: **missing**.
  - Mark Harper is still at Fri 2:30 PM, before the 3 PM event start.
- Details: thorough. Free admission, the Denton Festival Foundation, the venue move, the Celebration Stage not held, hotels via the website, no pets except service dogs, no coolers in the jazz area, accessibility, the DCTA A-Train stop about 3 blocks south, the 2024 shuttle labelled as past, parking, amenities and links. No notes leak (the site was read). **But the year rewrite turned facts about 2026 into false claims about 2027:**
  - About: the fairgrounds "is new for 2027". It was new for 2026.
  - FAQ: "Public parking is marked as #7 on the 2027 fairgrounds map". It is the 2026 map.
  - Main Stage: "Listed as a new location at the North Texas Fairgrounds for 2027"; "the 2027 maps label it Main Stage".
  - UNT stage: "the same stage on the 2027 maps".
  - Food Courts: "the 2027 vendor list includes ... Chef Donta, ... Dippin Dots".
  - Description: "The 2027 edition (35th annual)". The 35th was 2026.

**Import facts (job 5996)**
- Pages: 37 entries, 32 used: 27 HTML pages and 5 files.
  - Files: 4 PDFs (/events/festival-at-a-glance/, which now serves a PDF, was **read as a 5-page PDF**; the 2026 At-A-Glance 4 pp; the Fairgrounds Overview Map 1 p; fairgrounds-map-2026 1 p) and 1 image, Brave-Combo-2026-600x400.webp, an artist photo classed as "a schedule / lineup / map image".
  - Refused HTTP 404 ×3: /?page_id=56, DentonJazzFestLocation.pdf, the tribe events feed. `?ical=1` "feed: no events".
  - prekindle.com was not read ("another service"), so `summary.not_read` = ["prekindle.com"].
- No followed hop, no alternate, no fallback. No schedule retry: 20 items is above the retry trigger.
- AI: **$0.0182** on claude-haiku-5-5. Extract 95,038 in / 10,604 out $0.0142 (round 2: 82,252 / 19,162). "Added details for 16 schedule items" 16,638 / 2,720 $0.0029. A third call 4,878 / 920 $0.0008. Colours $0.0003.
- Duration 79.5 s (round 2: 97.6 s). Google: 1 geocode and **11 places_text** (round 2: 0).
- Warnings: "Ignoring geocode for 'UNT Showcase Stage': 3.2 km from the event", "Ignoring geocode for 'First Aid and Cooling Stations': 3.1 km from the event".

**Improved vs round 2**
- The name and the FAQ hours moved with the dates (round-3 change 4).
- A page URL that serves a PDF is now read as a PDF (change 9).
- Less crawl waste (change 10): 47 → 37 fetches. The 5 /volunteers/ sub-page 404s, /donate/, newsletter, videos, press release and the contact-form confirmation are gone. 2017 photos 3 → 0. PreKindle shows in not_read.

**Still off, with root cause**
- **Place pins (NEW regression, P 2 → 1 together with the place count).**
  - What happens: places that carry only the venue's address are no longer given the venue pin. Each is searched by name in Places (11 calls). When the search finds nothing (all 5 stages), the place is left unpinned. A hit 3+ km away is rejected and left unpinned. A hit under the gate is accepted even when it is an unrelated site: a park restroom, a generic "Information Booth", and spots by the old Quakertown venue. The accepted hit also overwrites the place's address.
  - Root cause: the round-3 pin reconciliation (change 2) dropped the "same address as the event → event pin" fallback.
  - Root cause: the about-3 km gate is far wider than a fairground (about 0.5 km).
  - Root cause: generic amenity names ("Restrooms", "Info booths", "Food Courts") are sent to a city-wide Places search.
- **Fewer places, 20 → 11 (NEW).** The gates, parking, Kid Zone and craft halls that round 2 took from the map PDFs are gone. Root cause: unclear. The extraction output halved (19.2K → 10.6K tokens) while the input grew (82K → 95K, with 5 files including the at-a-glance PDF, likely the 2025 edition). Either the model leaned on the HTML pages, or the new amenities-as-places rule (change 8) made places only from the amenity list.
- **Schedule 36 → 20, Main Stage only (NEW regression; was 119 in round 1).** The 20 Main Stage sets are exactly those on the HTML /stages/jazz-stage/ page, and none of the PDF grid's other 81 sets came through. The schedule-only retry fires only on 0 items, and nothing compares the item count with the source's grid or with the previous import (−83% across two rounds). Root cause: the 2026 PDF grid isn't transcribed. Unclear whether Haiku skips the dense 6-stage grid in page images, or it is crowded out by 11 PDF pages (the 5-page /events/festival-at-a-glance/ file is likely the 2025 edition at the old venue, per truth) and 27 HTML pages.
- **The year rewrite overreaches (NEW).** Root cause: the post-shift text rewrite (change 4) replaces 2026 with 2027 throughout the derived text, not only in dates of the edition. It also rewrites references to source documents (maps, vendor list) and facts that belong to 2026 ("new for 2026"), and doesn't touch ordinals ("35th").
- Junk place "Accessible fairgrounds" (NEW, change 8). Root cause: every amenity line becomes a place, including `accessible_entrance` lines that are statements rather than locations.
- Artist photo taken as a schedule image (old). Root cause: the image filter keys on the page/path context, not on content.
- A Friday set before the event start (old). Root cause: the event start comes from the stated hours, not the earliest item.

---

## 4. Harvest Moon Festival of the Arts: event 157 (pk 414), job 5998. D1 A0 P0 S0 T0 = 1/10 (round 2: 8, round 1: 5): WRONG EVENT

**What was built**
- Name: **"'Tis the Season for Art: Shanley House Gallery Holiday Sale & Candlelight Tour"**: the Lake Granbury Art Association's December gallery sale, not Harvest Moon.
- Dates: Fri Oct 22 2027 10:00 to Sun Oct 24 2027 16:00, America/Chicago. The job "Moved the event and its schedule 322 days later to the next edition's dates (Friday, October 22, 2027, from the prospect)". That shifts the gallery's December 2026 sale onto the prospect's Harvest Moon dates, so the days are right but the hours are the gallery's. The prospect is unchanged.
- Address: "224A North Travis, Granbury" (the gallery). Pin 32.444758,-97.789004, about 0.6 km NW of the courthouse square: a wrong venue, so A0.
- Places: 1, "Shanley House Gallery", **no pin** although its address is real (its Places match became the event pin). Its hours read "Holiday candlelight tour: Oct 22-23 10am-8pm, Oct 24 1pm-4pm". Count: 1 built, 0 real, 1 junk, 1 unpinned. Truth: Historic Granbury Square, Langdon Grounds, food and kids booths.
- Schedule: 3 items, "Candlelight Tour and Holiday Sale" Fri/Sat 10-8 and Sun 1-4, at the gallery, marked carried over. Truth has no schedule, and these belong to another event: S0.
- Details: all about the gallery.
  - The FAQ gives holiday hours ("Open Christmas Eve 10am-1pm; closed Christmas Day; open New Year's Eve...") inside an October event.
  - The description says "(From the 2026 schedule; the 2027 lineup isn't out yet.)".
  - The phone number is the gallery's.
  - Nothing about Harvest Moon, HGMA or the 75-100+ artists. No notes leak.

**Import facts (job 5998)**
- Pages: 12 entries, 6 used.
  - HTTP 403 on 4: the seed `visitgranbury.com/blog/post/harvest-moon-festival-of-the-arts/`, `visitgranbury.com/events/annual-events/harvest-moon-festival-of-the-arts/`, and `granburysquare.com/` over http and https (the organizer's domain root).
  - **Alternate `https://granburyart.org/`**: /, /about/, /location/, /gogh-to-camp/, /now-showing/ and /group-shows-a-how-to/, all 200 and used.
  - Two feeds returned 404.
- summary: blocked ["visitgranbury.com"]; refused {403:2}, although 4 entries were 403. granburysquare.com isn't counted or listed as blocked.
- Timeline: "Couldn't read any web pages" → 2 places_text → "Read 6 web pages (2 refused)". No follow and no fallback. 0 files. No schedule retry.
- AI: $0.0043 on claude-haiku-5-5 (extract 16,167 / 4,045 $0.0031; "No more details found" fill 8,109 / 593 $0.0009; colours $0.0003), 35.1 s. Google: 2 geocodes, 3 places_text.
- Log: 2 push lines (135, 157). No warnings.

**Improved vs round 2**
- Only 4 fetches were spent on blocked hosts (round 2: 13).
- The organizer's domain was tried.
- Nothing else improved; the score dropped 8 → 1.

**Still off, with root cause**
- **Wrong event from an unchecked alternate page (NEW regression).** Root cause: the alternate site (round-3 change 7) is taken from a Google Places result's listed website for a name search near Granbury. Here that is the Lake Granbury Art Association, a different organization. It is accepted without the check the site-root path already applies ("doesn't mention the event"): none of the 6 pages names Harvest Moon. The extraction is then free to retitle the event and adopt the other event's dates, hours, schedule and FAQ instead of keeping the prospect's name and treating the page as context.
- The only place is unpinned (old; round 2 had the same). Root cause: when a place's Places match is promoted to the event pin, the place itself isn't given that pin.
- The blocked-host summary undercounts. Root cause: `summary.refused` / `blocked` count only the seed host, not 403s on the organizer domain.

---

## 5. Main Street Fest (Grapevine): event 156 (pk 415), job 6000. D1 A2 P0 S0 T1 = 4/10 (round 2: 3, round 1: 4)

**What was built**
- Dates: Fri May 14 2027 00:00 to **Sun May 16 2027 23:59**, America/Chicago (the job: "Set the end to Sunday, May 16, 2027 (the next edition's last day)"). The 00:00 end from round 2 is fixed. The official hours (Fri 11-11, Sat 11-11, Sun 11-6) are missing because the site is blocked, so D1.
- Address: "Historic Main Street District, Grapevine, TX". **Event pin 32.934684,-97.078343, about 0.53 km from truth's centre** (round 2: 4.6 km west).
- Places: 1, "Historic Main Street District", **now pinned** at 32.935583,-97.078393 (about 0.43 km; round 2: unpinned by the gate). Count: 1 built, 1 real, 0 junk, 0 unpinned. Truth: about 30, so P0.
- Schedule: 0 items. Truth: 18 timed sets on 3 stages (2026). S0.
- Details: generic (stages, craft beer, rides) plus the organizer. **"Same partner as GrapeFest, the wine trails and the Christmas season" is gone.** No FAQ, tickets, parking or gates.

**Import facts (job 6000)**
- Pages: 2 tries, both HTTP 403: the seed `/main-street-fest` and `/event/43rd-annual-main-street-fest/42558/` on grapevinetexasusa.com (the deliberate block). summary.blocked ["grapevinetexasusa.com"].
- No alternate found; fell_back_to_prospect true, with "Read your notes". 0 files. No schedule retry.
- AI: $0.0013 on claude-haiku-5-5 (extract 6,771 / 2,146 $0.0012; colours $0.0001), 11.4 s. Google: 1 geocode, 3 places_text.
- Log: the fallback line and 2 push lines (136, 156). No warnings.

**Improved vs round 2**
- The event pin is reconciled with the place: A 1 → 2 (change 2).
- The end is set to 23:59 (change 3).
- The partner note is no longer quoted (change 6).
- Fetches on the blocked host: 13 → 2.

**Still off, with root cause**
- Everything on the site is missing: hours, 3 stages, the lineup, tickets ($10 / $5 / $20 weekend), gates, parking, TEXRail. Root cause: the grapevinetexasusa.com block (accepted). No alternate page names this event, and the fallback has only the prospect's fields.

---

## 6. Grapevine wine trails: event 158 (pk 416), job 6002. D2 A2 P0 S0 T0 = 4/10 (round 2: 4, round 1: 4): WRONG TRAIL

**What was built**
- Name: **"HalloWine Trail 2027"** (round 2: "Grapevine Wine Trails (Valentine, Spring, HalloWine)").
- Dates: Sat Apr 10 2027 11:00-18:00, America/Chicago. The job "Moved the event and its schedule 161 days later to the next edition's dates (Saturday, April 10, 2027, from the prospect)": the Oct 31 2026 HalloWine Trail was moved onto the Spring trail's day. The date and the 11-6 hours match the Spring trail **by coincidence** (truth: Spring trail Apr 10 2027, 11-6), so D2 on the facts. The Blessing at 10:20 and passport pickup 11-4 are missing. The prospect is unchanged.
- Address: "409 S. Main Street" (Grape Vine Springs Winery). **Event pin 32.937393,-97.078144, about 0.23 km from truth** (round 2: 1.2 km south). A2.
- Places: 1, "Grape Vine Springs Winery" (one tasting room), **no pin** (its Places match became the event pin), with the winery's regular hours. Count: 1 built, 1 real (1/11), 0 junk, 1 unpinned. P0.
- Schedule: 1 item, "HalloWine Trail", Apr 10 11:00-18:00, at the winery: $55, "From the 2026 schedule...", ticket link to the 2026 HalloWine page. This is another trail's item, with its price and tickets, so S0 (round 2 had a "Spring Wine Trail" item to be confirmed).
- Details:
  - The description gives the HalloWine content (6 wineries, a flight of 3 plus a food item, a glass, $55, starting at Grape Vine Springs) with "(From the 2026 schedule; the 2027 lineup isn't out yet.)".
  - The FAQ reads "Saturday, April 10: 11:00 to 18:00 (HalloWine Trail)".
  - The Spring and Valentine trails are not mentioned. Wrong event, so T0. No notes leak.

**Import facts (job 6002)**
- Pages: 8 entries, 6 used.
  - HTTP 403 on 2: the seed article `/articles/post/tickets-on-sale-spring-wine-trail/` and `/event/35th-annual-spring-wine-trail-featuring-new-vintage-wine-tastings/42559/`. summary.blocked ["grapevinetexasusa.com"].
  - **Alternate `http://grapevinespringswinery.com/`**: /, /venue-rental-1, /events, /events/2026/10/31/hallowine-trail, /events/2026/2/14/valentine-wine-trail, and /events/2025/10/25/hallowine-trail-11-to-6-live-music-rich-lloyd, all 200 and used.
- No follow and no fallback. 0 files. No schedule retry.
- AI: $0.0027 on claude-haiku-5-5 (extract 12,792 / 3,822 $0.0026; colours $0.0001), 22.3 s. Google: 1 geocode, 3 places_text.
- Log: 2 push lines (137, 158). No warnings.

**Improved vs round 2**
- The event pin is on Main Street: A 1 → 2.
- The trail hours exist, though only by coincidence.
- Fetches on the blocked host: 13 → 2.

**Still off, with root cause**
- **Wrong trail from an unchecked alternate page (NEW regression).** Root cause: the same as Harvest Moon. A participating winery's website (from Places) is accepted as the event's alternate site without checking that it names the Spring Wine Trail; its pages are about the HalloWine and Valentine trails. The extraction retitles the event after the most detailed event on that site, and the whole-week shift then moves that other event onto the prospect's date. The alternate should be checked for the event's name and edition before use, and the prospect's name kept.
- The only place is unpinned (old, now on 2 events). Root cause: as for Harvest Moon.
- No tasting rooms, check-ins or Blessing (old): the block plus no legitimate alternate.

---

## 7. Grapevine Christmas Capital of Texas season: event 159 (pk 417), job 6004. D1 A2 P0 S0 T1 = 4/10 (round 2: 4, round 1: 5)

**What was built**
- Dates: Mon Nov 22 2027 00:00 to **Mon Nov 22 2027 23:59**, America/Chicago (the job: "Set the event's dates to the next edition's (Monday, November 22, 2027, from the prospect)"). **The season is still one day**, where truth has Nov 22 2027 to early January. The prospect is unchanged (no end).
- Address: "Historic Main Street", **event pin 32.935583,-97.078393, about 0.43 km from truth** (round 2: 1.2 km south). It is the same point as the place.
- Places: 2.
  - "Historic Main Street", 32.935583,-97.078393.
  - "Palace Theatre", with the address "Grapevine, Texas" and a pin at 32.938964,-97.078525, about 0.1 km from 300 S Main (the city-level geocode is right only by luck).
  - Count: 2 built, 2 real, 0 junk, 0 unpinned. Truth: about 25 (8%), so P0.
- Schedule: **0 items** (round 2: 1, Carol of Lights, to be confirmed). The timeline says "Found 2 locations and 3 schedule items", but none were created. S0, since truth has Carol of Lights, the Parade (Dec 2 2027), the drone show and the North Pole Express.
- Details: the round-2 description (Carol of Lights, Parade of Lights, Hometown Christmas, Palace Theatre, "over several weeks") plus the organizer. The About carries internal wording: "The sources give one date for the next edition (Monday, November 22, 2027) but no full schedule with times." No FAQ. No notes leak.

**Import facts (job 6004)**
- Pages: 6 tries, all HTTP 403, 0 used.
  - Seed `grapevinetexasusa.com/christmas-capital-of-texas/` and `/event/a-christmas-story-(1983)/42080/` (a film-screening page picked from the sitemap).
  - Alternates tried: `grapevinemain.com/?utm_source=google...gbp_listing`, `grapevinemain.com/`, `http://www.palace-theatre.com/` and `https://palace-theatre.com/`.
- summary: blocked ["grapevinetexasusa.com"], refused {403:2} (6 were 403).
- No alternate used; fell_back_to_prospect true, with "Read your notes". 0 files. No schedule retry.
- AI: $0.0019 on claude-haiku-5-5 (extract 6,803 / 3,348 $0.0018; colours $0.0001), 18.8 s. Google: 3 geocodes, 5 places_text.
- Log: the fallback line and 2 push lines (138, 159). No warnings.

**Improved vs round 2**
- The event pin is reconciled with the Main Street place: A 1 → 2.
- The blocked host gets 2 fetches (round 2: 13).
- The alternates tried are plausible (the district's own site and the theatre), and their 403 led to a clean fallback rather than a wrong page.

**Still off, with root cause**
- **The season is squashed to one day (old).** Root cause: with no prospect end_date and no source read, the end rule falls back to the start day. "A season keeps its span" (change 3) only works when a source edition gives a span. With none, the end should stay open, or the fallback should flag the event as a multi-week season.
- **3 items found, 0 created (NEW, S 1 → 0).** Root cause: unclear. The items are dropped after extraction, most likely because they have no time, or fall outside the one-day event (the Parade is Dec 2), under the round-3 date handling. Round 2 kept a date-only "Carol of Lights" as "Time to be confirmed". Nothing reports the drop.
- Wasted sitemap pick (old, minor): a film-screening /event/ page was queued as the second URL.
- The Palace Theatre has only a city-level address (old).
- Internal wording in the About (minor).

---

## Summary

| event | D | A | P | S | T | total | round-2 total | round-1 total |
|---|---|---|---|---|---|---|---|---|
| West Main Arts Festival (153, pk 411) | 2 | 2 | 1 | 2 | 1 | 8 | 7 | 6 |
| South Street Art Festival (155, pk 412) | 2 | 2 | 2 | 2* | 2 | 10 | 10 | 10 |
| Denton Arts & Jazz Festival (160, pk 413) | 2 | 2 | 1 | 1 | 1 | 7 | 8 | 8 |
| Harvest Moon Festival of the Arts (157, pk 414) | 1 | 0 | 0 | 0 | 0 | 1 | 8 | 5 |
| Main Street Fest (156, pk 415) | 1 | 2 | 0 | 0 | 1 | 4 | 3 | 4 |
| Grapevine wine trails (158, pk 416) | 2 | 2 | 0 | 0 | 0 | 4 | 4 | 4 |
| Grapevine Christmas Capital (159, pk 417) | 1 | 2 | 0 | 0 | 1 | 4 | 4 | 5 |
| **Group C** | **11** (r2 10) | **12** (11) | **4** (6) | **5** (9) | **6** (8) | **38/70** | **44/70** | **42/70** |

\* Provisional, as in rounds 1-2: the TBA slots come from the 2027 /music page, which I didn't check.

Websites read: 2/7 own sites (412, 413), plus 2 events built from an alternate site (414, 416), both of them the wrong event. 3 fell back to the prospect (411, 415, 417).

### Failures

No import failed: all 7 jobs ended ok and created an event. Two produced the **wrong event**, which I count as failures in substance:
- **Harvest Moon (414) → "'Tis the Season for Art ... Holiday Sale & Candlelight Tour"** (1/10, was 8). Built from granburyart.org, the Lake Granbury Art Association's site, which Places listed as the alternate. Name, venue, hours, schedule and FAQ all belong to the gallery's December sale, shifted 322 days onto Oct 22-24 2027.
- **Grapevine wine trails (416) → "HalloWine Trail 2027"** (4/10, unchanged in total but the content is wrong). Built from a single participating winery's site; the October HalloWine trail was shifted 161 days onto the Spring trail's date, with the HalloWine price and ticket link.

### AI cost

Every AI call was claude-haiku-5-5. The 7 imports cost **$0.0340**: 411 $0.0014, 412 $0.0042, 413 $0.0182, 414 $0.0043, 415 $0.0013, 416 $0.0027, 417 $0.0019. Round 2: $0.0298; round 1: about $0.054. Denton is 54% of it.

### The 10 round-3 changes, as seen in group C

| change | result in group C |
|---|---|
| (2) Pin reconciliation | **Mixed.** Event pins are fixed where round 2 took a street centroid: 415 4.6 km → 0.5, 416 1.2 → 0.2, 417 1.2 → 0.4 km (A +3 overall), and 411's event pin is on the block. **Broke Denton**: places that carry only the venue's address lost the venue pin; 7 of 11 are unpinned and 4 are pinned 1.3-2.2 km away (2 by the old venue). The "only place loses its pin when its match becomes the event pin" bug is now on 2 events (414, 416). |
| (3) Dates | Whole-week shifts work: 413 +364 d Fri→Fri, 414 +322 d, 416 +161 d Sat→Sat. A 00:00 end now means end of day: 411, 415 (and 417's 23:59). A prospect with no dates takes the site's: 412 ✓. **A season keeps its span: not met for 417** (fallback, no source span, still one day). |
| (4) Text rewritten after the shift | Works for names and FAQ hours (413: "2027", Sep 10/11/12). **Overreaches**: 2026 → 2027 in references to source documents and 2026 facts (413: "new for 2027", "2027 fairgrounds map", "2027 vendor list", "2027 maps"; "35th" kept). On the wrong events it moves another event's text (414's Christmas Eve hours in October). |
| (5) Schedule-only retry | **Never triggered in group C.** No site-read event had 0 items; Denton's 20 of about 100 didn't trip it, and 417's "3 found, 0 created" was a drop, not an empty extraction. |
| (6) Notes kept out of attendee text | **Pass.** None of round 2's leak texts recur ("staff notes" / "Attnd's records" on 411, "Attnd record" on 414, "Same partner as GrapeFest..." on 415). I checked every attendee-facing field of 153 and 155-160: name, description, About, FAQ, amenities, accessibility, policies, getting there, links, each place's snippet, description, About and hours, and the item descriptions. No staff, prospect or partner wording. No items were invented from notes: the 3 fallback events (411, 415, 417) have 0 items. Leftover: internal "The sources ..." phrasing in 411's place About and 417's About. |
| (7) Blocked sites and alternate pages | Blocked hosts now cost 2 fetches instead of 13 (415, 416, 417), and 414 also tried the organizer's domain. **The alternate's legitimacy isn't checked**: granburyart.org (another organization) and grapevinespringswinery.com (one participating winery, other trails) were used and produced the wrong events. 417's alternates (grapevinemain.com, palace-theatre.com) were plausible but 403. `summary.refused` / `blocked` count only the seed host's 403s (414: 2 of 4, 417: 2 of 6). |
| (8) Amenities as places | 413 made places for restrooms, first aid, info and "Accessible fairgrounds" (junk, category Entrance). The generic names were then searched in Places and pinned at unrelated sites. 412's parking place existed in round 2 already. |
| (9) PDFs and images | 413 read 4 PDFs (11 pages), including the page URL that now serves a PDF (fixed). One artist photo is still classed as a schedule image. The PDF schedule grid still doesn't come through (Main Stage only). |
| (10) Crawl waste and summary.not_read | 413: 47 → 37 fetches; the volunteers 404s, donate, newsletter, videos, press-release and contact-confirmation pages are gone; `not_read` = ["prekindle.com"] ✓. Still read: /blog/ and 3 posts, /volunteers/, the vendor application, /events/contact-us/, /events/sponsors/, 2 gallery pagination pages, /?page_id=56 (404). 417 still queued an unrelated sitemap /event/ page (a film screening). |

### Still off after round 3 (ranked by events hurt)

**New regressions (introduced by the round-3 changes)**
1. **An alternate site is used without checking that it is about the event, and the event is renamed after it: 2 events (414: 8 → 1; 416: the Spring trail became HalloWine).**
   - Root cause: change 7 takes the website listed on a Google Places hit and reads it without the "page names the event" check the root path applies.
   - The extraction may retitle the event and adopt the other event's dates, hours, schedule and FAQ.
   - The whole-week shift then moves that other event onto the prospect's dates.
   - Fix: require the event's name, or a close variant, on the alternate's pages; keep the prospect's name; and fall back to the prospect when the alternate is about something else.
2. **Place pins: the venue-pin fallback was dropped and a loose name search replaced it: 1 event badly (413: 0 of 11 places on the grounds; 7 unpinned, 4 at 1.3-2.2 km, 2 at the old venue), and it adds to item 2 of the old list (414, 416).**
   - Root cause: change 2 sends places that share the event's address to a city-wide Places name search, including generic names ("Restrooms", "Info booths").
   - It accepts any hit under about 3 km, overwriting the address, and leaves misses unpinned instead of giving them the event pin.
3. **Schedule items lost: 2 events (413: 36 → 20, Main Stage only; 417: 3 found, 0 created), plus 412's TBA slots unlinked from the grounds (minor).**
   - Root cause for 413: the PDF grid isn't transcribed, and nothing compares the item count with the source or with the previous import. The retry fires only on 0 items.
   - Root cause for 417: items dropped after extraction (date-only or outside the one-day event); unclear which.
4. **The year rewrite overreaches: 1 event clearly (413), and on the wrong events (414, 416) it re-dates another event's text.**
   - Root cause: change 4 substitutes 2026 → 2027 in all derived text, including references to source documents and facts about the source edition ("new for 2026", "2026 map", "2026 vendor list"), and doesn't adjust ordinals.
5. **Fewer Denton places, 20 → 11, including the gates and parking from the map, plus 1 junk amenity place ("Accessible fairgrounds"): 1 event.**
   - Root cause: unclear for the drop (smaller extraction output, more files).
   - Root cause for the junk: change 8 turns every amenity line, including `accessible_entrance` statements, into a place.

**Old issues still open**
1. **Website blocked or dead and no legitimate alternate, so the import falls back to the prospect: no hours, places, items or FAQ: 3 events (411, 415, 417)**, and in effect 414 and 416 too. Root cause: the 403 blocks are accepted as deliberate, the seeds are dead, and the only good sources are third-party pages that nothing searches (city news, TheCraftMap, EntryThingy).
2. **The only place is left unpinned when its Places match becomes the event pin: 2 events (414, 416; round 2: 414).** Root cause: the promotion doesn't copy the pin back to the place.
3. **A season is squashed to one day without an end date: 1 event (417).** Root cause: the end rule uses the start day when neither the prospect nor a source gives an end.
4. **Minor:**
   - 413: a Friday set before the event start; an artist photo classed as a schedule image.
   - 411: the dead official URL in the About; "A arts"; outdated organizer name.
   - 412: 3 PM vs 4 PM opening; organizer not named.
   - 417: Palace Theatre city-level address; a sitemap pick of an unrelated /event/ page.
   - 411 and 417: internal "The sources ..." wording.
   - 414 and 417: the fetch summary undercounts 403s on hosts other than the seed's.

**Fixed in round 3**
- Notes and staff wording no longer reach attendee text (3 events).
- Event pins reconciled with the venue (415, 416, 417: A 1 → 2).
- 00:00 ends now mean end of day (411, 415).
- A prospect with no dates takes the site's (412).
- Denton's name and FAQ dates move with the shift.
- Blocked hosts cost 2 fetches instead of 13.
- A page URL serving a PDF is read.
- Ticket services show in `not_read`.
