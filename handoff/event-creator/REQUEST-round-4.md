# Event creator: what's still off after the live rerun (round 4, develop ffd3708)

Not sent yet: waits for Andrew's yes. Reference material only: don't merge this folder. Evidence: round-4.md and
round-4-A/B/C.md, truth-A/B/C.md. Round 4 scored 145/210 for all 21 (round 3: 138, round 1: 128). Constraints as before:
Haiku only, dev only, root causes with tests from these cases, proven on offline fixtures.

## Andrew's priorities (Dec 4, his words: "Pins and dates and getting the right event (or saying it can't scrape it
## up front) are super important")

## 1. Pins: the second pass isn't running (7+ events, the biggest change in round 4)
- No wrong pins now, but the landmark and name search inside the footprint made 0 Google Places calls in all of group B's
  imports (round 3: 38) and none on the fallback imports checked. Unpinned: Thin Line 12/12, Mayfest 20/21, Art in the
  Square 9/13, MAIN ST 9/12, Peach 8/15, Day of the Dead 7/12, Red Steagall 5 (was 0). Places pinned in round 3 lost
  their pins (Art's Zone, Pub, Vineyard, Restrooms; Peach's First Baptist; all of Thin Line's venues).
  Check whether the Places text search is gated on dev (flag, key, early return after "Could not geocode") or the pass is
  never reached. The GrapeFest alternate search also made no call: probably the same helper.
- Places extracted with empty addresses (Thin Line, Mayfest; round 3 wrote "Downtown Denton, TX"): keep the city/area so the
  second pass has something to search near.
- The 3+ on one point rule unpinned 8 Will Rogers buildings at the Stock Show's own venue: the venue exemption is measured
  from the Ariat Arena event pin, not the venue's footprint.
- Fallback imports (prospect details only): places at the event's own address get no pin (West Main, Christmas's Palace
  Theatre); the wine trail's event pin is back on the Main Street midpoint (1.24 km off).
- Street-only gates and intersections still fail both passes (Denton's 3 gates, Peach's Stage 2, Day of the Dead's Big Top).
- City-level event pins still aren't replaced by the venue (Lone Star: Bowie House out of the centroid footprint; Food + Wine).

## 2. Right event (2 events still wrong)
- Gallery Night (fortworksart.com, one gallery's exhibition) and Harvest Moon (granburyart.org, an art association's sale)
  pass the "names the event + date/year within 600 characters" test because they mention it. Also require the event to be
  the page's subject (title or H1, or most of the text), read only that page, and drop facts not about the event.
- Rejected alternates are crawled in full before the test (wine trail: 22 fetches, was 8): test the landing page first.
- Food + Wine (fwfwf.org closed the connection) got no alternate search at all.
- The up-front "Couldn't read" line is missing from the MCP show_event_overview output (5+ events) and is GrapeFest's 4th
  timeline step, not the 1st.

## 3. Dates and schedules
- Start at 00:00 instead of the first item / gates: Red Steagall, Day of the Dead (11:00 gates; the event moves 366 days and
  the items 364).
- Red Steagall's current 2026 schedule PDF skipped as 2025's because of its /uploads/2025/07/ folder: read the year from the
  content or the link text, not the upload folder.
- MAIN ST dropped 12 of 19 items "without a readable day" after the retry; the log doesn't name them.
- Mayfest's 2024 PDF behind an HTML link gets past the old-file check (it reads the PDF file name, not the slug or content).
- Lone Star states the 2027 gala date as fact; MAIN ST's numeric "Friday 4/17" isn't rewritten; Christmas's season is
  still one day.

## 4. Smaller
- "In the sources" / "per children's page" / "(2026 page)" wording in attendee text (7 events); an import remark ("Attnd will
  move it to the 2027 edition days") in an Art item's About.
- Dead or blocked prospect URLs written as attendee links (West Main 404; Grapevine 403s).
- Crawl waste above the cap (Cowtown ~9, Art ~6, MAIN ST ~9, Denton); JS widgets not named in not_read (MAIN ST, Stock Show).
- Known, not fixed: WordPress "-2" duplicates, sponsor banners as map images, Cowtown's parking/race-map PDFs, Denton's
  artist photo read as a schedule.
