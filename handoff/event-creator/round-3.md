# Round 3 scorecard (final; dev, develop 6d8cdb9, imports run Dec 4 2026 18:43-18:55 UTC)

Same rubric as rounds 1 and 2 (rubric.md). Evidence and root causes: round-3-A.md, round-3-B.md, round-3-C.md.
All 21 imports finished; no crashes.

| Prospect | Round 3 event | D/A/P/S/T | Total | Round 2 | Round 1 |
|---|---|---|---|---|---|
| 397 MAIN ST | 141 | 2/2/1/0/2 | 7 | crashed | 8 |
| 398 ArtsGoggle | 146 | 1/2/1/2/1 | 7 | crashed | 7 |
| 399 Gallery Night | 140 | 1/1/0/0/0 | 2 | 8 | 4 |
| 400 Stock Show | 143 | 2/2/1/2/2 | 9 | 7 | 5 |
| 401 Red Steagall | 142 | 2/2/2/2/2 | 10 | 9 | 9 |
| 402 Lone Star | 145 | 2/1/1/1/1 | 6 | 6 | 2 |
| 403 Food + Wine | 144 | 1/1/0/0/1 | 3 | 4 | 2 |
| 404 Cowtown | 150 | 2/2/1/2/2 | 9 | 9 | 8 |
| 405 Mayfest | 149 | 2/2/0/1/1 | 6 | 6 | 5 |
| 406 GrapeFest | 147 | 1/2/0/2/1 | 6 | 5 | 5 |
| 407 Thin Line | 148 | 2/2/1/1/2 | 8 | 9 | 8 |
| 408 Day of the Dead | 154 | 1/2/2/2/2 | 9 | 9 | 8 |
| 409 Peach | 151 | 2/2/1/2/2 | 9 | 8 | 6 |
| 410 Art in the Square | 152 | 2/2/1/2/2 | 9 | 6 | 9 |
| 411 West Main | 153 | 2/2/1/2/1 | 8 | 7 | 6 |
| 412 South Street | 155 | 2/2/2/2/2 | 10 | 10 | 10 |
| 413 Arts & Jazz | 160 | 2/2/1/1/1 | 7 | 8 | 8 |
| 414 Harvest Moon | 157 | 1/0/0/0/0 | 1 | 8 | 5 |
| 415 Main Street Fest | 156 | 1/2/0/0/1 | 4 | 3 | 4 |
| 416 Wine trails | 158 | 2/2/0/0/0 | 4 | 4 | 4 |
| 417 Christmas | 159 | 1/2/0/0/1 | 4 | 4 | 5 |

## Across the three rounds

| | Dates | Address/pin | Places | Schedule | Details | Total |
|---|---|---|---|---|---|---|
| Round 1 (fc721f2), all 21 | 26/42 | 32/42 | 12/42 | 27/42 | 31/42 | 128/210 |
| Round 2 (166bbd0), 19 ran, 2 crashed | 30/38 | 31/38 | 18/38 | 25/38 | 26/38 | 130/190 |
| Round 3 (6d8cdb9), all 21 | 34/42 | 37/42 | 16/42 | 24/42 | 27/42 | **138/210** |
| Same 19 as round 2: r1 / r2 / r3 | 23 / 30 / 31 | 28 / 31 / 33 | 10 / 18 / 14 | 25 / 25 / 22 | 27 / 26 / 24 | 113 / 130 / 124 |

Round 3 against round 1: up on 11 events, same on 5, down on 5. Three round-3 imports built the wrong event from an
unchecked "alternate" page (Gallery Night 8 -> 2, Harvest Moon 8 -> 1, the wine trails renamed "HalloWine Trail");
without those, the same-19 total would be about 137.

Fixed and holding: no crashes; prospect and staff notes no longer reach attendee text (checked on all 21); event pins on
the venue (Grapevine A 1 -> 2); 00:00 ends; a prospect with no dates takes the site's; a page serving a PDF is read;
blocked hosts cost 2 fetches, not 13; one push per import; every failure explained in the job.

Cost: every AI call claude-haiku-5-5; the 21 round-3 imports cost about $0.18. Platform AI spend this month $3.6004 at
18:55 UTC (baseline $2.5511): +$1.05 for the whole effort, including the place-image tasks the imports set off.
