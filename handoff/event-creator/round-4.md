# Round 4: live rerun after the round-3 fixes (develop ffd3708), Dec 4 2026

Andrew asked for a live rerun of the 21 ("Rerun the 21"). All 21 imports ran on dev at 20:10-20:17 UTC, all OK, every AI call
on claude-haiku-5-5. Scored by the same rubric as rounds 1-3; detail in round-4-A/B/C.md.

| Prospect | Event | Round-4 event | D | A | P | S | T | R4 | R3 | R2 | R1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 397 | MAIN ST | 162 | 2 | 2 | 1 | 1 | 2 | 8 | 7 | crash | 8 |
| 398 | ArtsGoggle | 166 | 2 | 2 | 2 | 2 | 2 | 10 | 7 | crash | 7 |
| 399 | Gallery Night | 161 | 1 | 1 | 0 | 0 | 0 | 2 | 2 | 8 | 4 |
| 400 | Stock Show | 164 | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 7 | 5 |
| 401 | Red Steagall | 163 | 2 | 2 | 1 | 2 | 2 | 9 | 10 | 9 | 9 |
| 402 | Lone Star Film | 165 | 2 | 1 | 1 | 1 | 1 | 6 | 6 | 6 | 2 |
| 403 | Food + Wine | 167 | 1 | 1 | 0 | 0 | 1 | 3 | 3 | 4 | 2 |
| 404 | Cowtown | 171 | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 9 | 8 |
| 405 | Mayfest | 170 | 2 | 2 | 1 | 1 | 2 | 8 | 6 | 6 | 5 |
| 406 | GrapeFest | 168 | 1 | 2 | 0 | 2 | 1 | 6 | 6 | 5 | 5 |
| 407 | Thin Line | 169 | 2 | 2 | 1 | 2 | 2 | 9 | 8 | 9 | 8 |
| 408 | Day of the Dead | 172 | 1 | 2 | 1 | 2 | 2 | 8 | 9 | 9 | 8 |
| 409 | Peach | 174 | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 8 | 6 |
| 410 | Art in the Square | 175 | 2 | 2 | 1 | 2 | 2 | 9 | 9 | 6 | 9 |
| 411 | West Main | 173 | 2 | 2 | 1 | 2 | 1 | 8 | 8 | 7 | 6 |
| 412 | South Street | 176 | 2 | 2 | 2 | 2 | 2 | 10 | 10 | 10 | 10 |
| 413 | Denton Arts & Jazz | 181 | 2 | 2 | 1 | 2 | 2 | 9 | 7 | 8 | 8 |
| 414 | Harvest Moon | 178 | 1 | 0 | 0 | 0 | 0 | 1 | 1 | 8 | 5 |
| 415 | Main Street Fest | 177 | 1 | 2 | 0 | 0 | 1 | 4 | 4 | 3 | 4 |
| 416 | Wine trails | 179 | 1 | 1 | 0 | 1 | 1 | 4 | 4 | 4 | 4 |
| 417 | Christmas | 180 | 1 | 2 | 0 | 0 | 1 | 4 | 4 | 4 | 5 |

| Round | D | A | P | S | T | Total |
|---|---|---|---|---|---|---|
| 1 (all 21) | 26 | 32 | 12 | 27 | 31 | 128/210 |
| 3 (all 21) | 34 | 37 | 16 | 24 | 27 | 138/210 |
| 4 (all 21) | 34 | 36 | 16 | 28 | 31 | 145/210 |

Better than round 3 on 5 events (ArtsGoggle +3, Mayfest +2, Denton +2, MAIN ST +1, Thin Line +1), worse on 2 (Red Steagall -1,
Day of the Dead -1), the same on 14. No crashes, no notes leak. AI cost of the 21 imports $0.219 (A $0.0926, B $0.0704,
C $0.0561). Dev month spend $4.0509 at 20:21 UTC (+$1.50 since the 16:40 baseline of $2.5511, including place-image tasks).

## Right event
- 19 of 21 are the right event with the right name. The wine trail is fixed (three winery sites checked and turned down).
- Still wrong: Gallery Night (built from fortworksart.com, one gallery's exhibition) and Harvest Moon (granburyart.org, an art
  association's sale). Both pages mention the event with a date or year, so they pass the 600-character test; the page isn't
  about the event.
- The up-front "Couldn't read <host>: <reason>" line appears on all 8 events whose site couldn't be read (399, 403, 406, 411,
  414, 415, 416, 417), on the job and the console event page. It is missing from the MCP show_event_overview output, and on
  GrapeFest it is the 4th timeline step, not the 1st.

## Pins
- No wrong pins anywhere now; the far-off pins are gone.
- But many more places have no pin. The second pass (landmark, then name search inside the footprint) made no Google Places
  call in any of group B's 7 imports (round 3: 38) and none appeared on the checked fallback imports. Unpinned: Thin Line 12/12,
  Mayfest 20/21, Art 9/13, MAIN ST 9/12, Peach 8/15, Day of the Dead 7/12, Red Steagall 5 (was 0).
- Stock Show: the 3+ rule unpinned 8 buildings at the venue itself (exemption measured from the Ariat Arena event pin).
- Fallback imports: places at the event's own address get no pin (West Main, Christmas); the wine trail's event pin is back on
  the Main Street midpoint, 1.24 km off.
- City-level event pins still not replaced by the venue (Lone Star, Food + Wine).

## Dates and schedules
- Better: Denton 20 -> 106 items matching truth by stage; Mayfest and Thin Line schedules right; 2026 facts keep their year.
- Red Steagall and Day of the Dead start at 00:00 instead of the first item / gates (11:00).
- Red Steagall's current 2026 schedule PDF skipped as 2025's because of its /uploads/2025/07/ folder.
- MAIN ST dropped 12 of 19 items "without a readable day" (log doesn't name them).
- Mayfest's 2024 PDF behind an HTML link still gets past the old-file check.
- Lone Star states the 2027 gala date as fact; MAIN ST's numeric "4/17" untouched; Christmas season still one day.
