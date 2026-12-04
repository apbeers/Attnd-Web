# Event creator: round 3 fixes (after the final run)

Reference material only: don't merge this folder. Evidence: round-3.md, round-3-A/B/C.md, truth-A/B/C.md.
Round 3 (develop 6d8cdb9): 138/210 for all 21 (round 1: 128/210). Constraints as before: Haiku only, dev only, root
causes with tests from these cases. There is no fourth live run: prove each fix on the offline fixtures.

## Andrew's priorities (Dec 4, his words: "Pins and dates and getting the right event (or saying it can't scrape it
## up front) are super important")
1. The right event, or say up front that it can't be read (section 1).
2. Pins (section 2).
3. Dates and date text (sections 3 and 4).
The rest after these.

## 1. Unchecked alternate pages build the wrong event (3 events) - fix first
When the official site can't be read, change 7 takes the website listed on a Google Places hit and imports it without
the "page names the event" check: Gallery Night (fwada.com 403) became one gallery's exhibition and was renamed;
Harvest Moon became another organization's December sale (granburyart.org); the Spring wine trail became "HalloWine
Trail 2027" from one winery's site, then the week shift moved it onto the Spring date. The alternate's outbound link
was also followed as "the event's own site".
Fix: use an alternate page only when it names the event (or a close variant) and its edition or dates; never rename the
event from an alternate; follow no hop from it. When the official site can't be read and no verified page about the
event is found, say so up front (in the job, the import result and the console/MCP response that started it: "couldn't
read <host>: <reason>; built from the prospect's details only") rather than building from an unverified source.

## 2. Place pins (8 events)
- Places that share the venue's address go to a city-wide Places name search, including generic names ("Restrooms",
  "Info booths"), and misses are left unpinned instead of taking the venue pin (Denton: 0 of 11 on the grounds; Stock
  Show's Will Rogers Coliseum unpinned).
- Intersections ("Bridge & N Waco", "Industrial & Mulberry") are no longer geocoded as intersections (Peach Stage Two,
  Day of the Dead Main Stage lost good pins).
- "Near <shop>" places are pinned at another branch 1.7-2.3 km away; generic amenities land on a business 1 km out.
- A city-level answer is still used as a place pin (Lone Star's Aloft); a street description got a pin (Cowtown start).
- The 3+-on-one-point rule unpinned both Art stages with no log line.
- The gate is a fixed several-km radius: scale it to the event's footprint and run the reconciliation before it.
- A promoted place still loses its pin (Harvest Moon, wine trails).

## 3. Text rewrite after the shift goes too far (6 events)
Past-edition facts are restated as next-edition facts: "On Saturday, October 23, 2027" for ArtsGoggle's paused year,
"2027 gala honorees" (2026's), "new for 2027", "2027 fairgrounds map", Peach's 2027 festival "ran". Numeric dates
("10/24") aren't touched, and the carried-over label is pasted into event descriptions. Rewrite only the event's own
dates, hours and name; keep the year on facts about the source edition; never date an edition the source says is paused.

## 4. Schedules (6 events)
- The schedule-only retry fired once (Mayfest), and its 30 items kept their 2024 dates, no label and no places; it never
  fired where needed (Denton 36 -> 20, Christmas 3 found and 0 created, MAIN ST 1 found and dropped at save). Compare
  with the source as well as the last import, and send retry output through the same date and place steps.
- Thin Line kept a 2024 list because the 2025 guide was skipped by the 24-page cap: prefer the newest edition's file.
- Event start from the first item's plain-day shift (Day of the Dead 19:00 instead of 11:00 gates).
- Time ranges lost and false "time to be confirmed" (Cowtown expo); an AM/PM misread (06:00 DJ) isn't flagged.

## 5. Places coverage and junk (6 events)
Places still left in prose (Cowtown parking and corrals, Peach, Art, Mayfest 0 places); Denton 20 -> 11; amenity lines
like "Accessible fairgrounds" become junk places.

## 6. Smaller
- Old PDFs and non-maps still read (Mayfest 2024, Cowtown 2024, sponsor logo, banner, stage photo); the same image
  read twice; a map JPEG rejected as "not a web page"; Cowtown's parking map never fetched.
- Crawl waste over the cap of 3 (Cowtown about 10, Art about 6); JS widgets (`/entertainers/`, `/events`) not named in
  `not_read`.
- Events with no announced next edition rolled forward anyway (ArtsGoggle paused, Lone Star).
- A season with no end date still ends on day 1 (Christmas).
