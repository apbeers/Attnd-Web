# Scoring rubric (same every round)
Score each event on 5 checks, 0 / 1 / 2 points each (max 10). Judge against truth-A/B/C.md and the prospect's dates.

1. Dates (D)
 - 2: start and end dates both right for the next edition (the prospect's dates, or the site's own announced next-edition dates when they differ: note which), end time set, time zone America/Chicago, daily hours right when the site gives them.
 - 1: start right but end missing/wrong, or hours wrong, or dates from the prospect while the site announces different ones.
 - 0: wrong year/edition, placeholder/import-day date, dates unknown although the site or prospect has them.
2. Address and pin (A)
 - 2: event address names the real venue/area and the pin is within ~1 km of it.
 - 1: address vague (just the city) or pin 1-5 km off.
 - 0: no pin, pin >5 km off or on the wrong place (e.g. a visitors bureau or tourism office), or wrong address.
3. Places (P) (the named places an attendee goes to: stages, venues, galleries, gates, parking, info, first aid...)
 - 2: >=60% of the truth's named places, no more than ~10% junk (places that are not part of the event), pins plausible (inside the event area).
 - 1: some real places (>=25%) or several junk / wrong-pinned places.
 - 0: none or nearly all junk / mis-pinned.
 Report: count built, count real, count junk, count with no pin or pin outside the area, truth count.
4. Schedule (S)
 - 2: items match the published schedule (>=60% of timed items), shifted to the next edition's days, linked to the right places; or truth has no timed schedule and the event has none / only the event's own opening hours.
 - 1: partial (some items, or items with wrong days/places, or stale items not marked).
 - 0: published schedule exists but 0 items, or items invented.
5. Details (T) (description and context: about, FAQ, parking, tickets, accessibility, getting there)
 - 2: description right and current (no wrong year/edition, no wrong venue), main FAQ/parking/ticket facts present.
 - 1: thin or partly stale.
 - 0: wrong (other event, wrong venue/year) or empty.

Also record per event: import path (website read / fell back to prospect fields), pages read, AI cost of the job, model, and the root cause of each miss (fetch blocked, JS-only page, PDF/image not read, budget, extraction, geocoding, date alignment, etc.).
