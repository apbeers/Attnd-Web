# Ground truth A: 7 Fort Worth events (dev pk 397 to 403)

Researched 2026-12-04 by plain fetching (no JS) plus web search. "Site" means the official site. A fact marked
*(ext: source)* comes from somewhere else; *(gk)* is general knowledge, not on any page read, so verify it before scoring
on it. Coordinates are approximate (venue's known location) and are for scoring "near the right place", not exact
matching.

---

## 1. MAIN ST. Fort Worth Arts Festival (dev pk 397)

- **site_readable:** partly. Home page and info pages are plain HTML. The entertainment schedule is a JS widget that
  comes back empty, and the map is a PDF.
  - Useful pages: `mainstreetartsfest.org/` (2027 dates and hours), `/schedule-map/` (hours, map PDF, program guide
    link), `/schedule-map/parking-transportation/` (transit), `/know-before-you-go-2026-main-st-fort-worth-arts-festival-presented-by-pnc-bank/`
    (2026 stages with cross streets, closures, parking).
- **next_edition:** **Thu Apr 15 to Sun Apr 18, 2027** (home page and `/schedule-map/`; 15 Apr 2027 is a Thursday, so
  this is consistent).
- **last_edition:** **Thu Apr 16 to Sun Apr 19, 2026**, 39th edition (know-before-you-go 2026 page; *ext: KERA, DFWI*).
- **daily_hours (2027, same pattern in 2026):** Thu 10 AM to 10 PM, Fri 10 AM to 11 PM, Sat 10 AM to 11 PM, Sun 10 AM
  to 8 PM. Artists may close at 8 PM (Thu to Sat) and 6 PM (Sun). Free admission.
- **main_address:** Main Street, Downtown Fort Worth, on the red bricks, from Weatherford St (Tarrant County Courthouse)
  south to 9th St (Fort Worth Convention Center), plus parts of 1st to 9th Sts and parts of Houston and Commerce Sts.
  18 square blocks. Fort Worth, TX 76102. Approx **32.7535, -97.3318** (Main and 4th St) *(gk coords)*.
- **places** (named on site, 2026 layout; no street numbers given, cross streets only):
  1. UTA West "Main" Stage: 9th and Main
  2. Thomas J. Henry Stage (presented by Hear Fort Worth): 7th and Main
  3. Studio 80 Pirate Ship: 1st and Main
  4. San Simeon Wine Pavilion / Wine Patio: 2nd and Main
  5. Festival Store: 5th and Main
  6. TCC Makers Zone (hands-on kids and youth area): north end of Main St
  7. Craft beer pavilions: mentioned, no location
  8. "Main and 1st Streets" and "Main Street Art": venue filters in the schedule widget
  9. Fort Worth Central Station (TEXRail and TRE): Jones and 9th St, two blocks away (1001 Jones St, 76102 *(gk)*)
  10. Blue Line free downtown shuttle: circles the festival area during festival hours
  11. Rideshare pickup and drop-off: Houston, Commerce or Throckmorton Sts
  12. Trinity Metro Bikes: 14 stations within walking distance
  13. Artist booths: numbered (seen #326 to #803), for example Kym Day booth #330 on Main between 2nd and 3rd
  - Total implied: about 8 to 12 attendee places plus about 200 numbered artist booths. 3 or 4 music stages (KERA says
    3 stages; the site lists 4 stage-like venues).
- **schedule:** yes for 2026, but **not readable without JS**. `/entertainers/` shows the 2027 heading with empty day
  lists (0 items in HTML). Timed items visible elsewhere:
  - Studio 80 Pirate Ship DJ: Fri and Sat, 8 to 10 PM, 1st and Main (2026)
  - Moo Brothers at TCC Makers Zone: Fri 4 to 7 PM; Sat and Sun 10 AM to 1 PM (2026)
  - 2026 headliners without times: Ian Moore, Ghosts of Hill County, Marion Meadows, Brian Simpson, Jessy J,
    Quimikoz del Son, Waterloo (ABBA tribute), In Halen (Van Halen tribute) and others.
  - The 2026 program guide is a FlipHTML5 flipbook (`online.fliphtml5.com/ftgby/MST-2026-guide_spreads0403-B/`).
- **other_details:** free admission. Vendors are cashless *(ext: KERA)*. Pets are not allowed or are discouraged. Folding
  chairs are allowed out of walkways *(ext: KERA)*. Street closures run Mon Apr 13 to Mon Apr 20 (2026), with
  contra-flow hotel access. Downtown meters are free after 6 PM Thu and Fri and all day Sat and Sun (FW Park app);
  60+ paid lots and garages; fortworthparking.com. Trinity Metro buses 1, 2, 5, 6, 11, 46, 89, Orange and Blue Lines.
  $4 local or $9 regional day pass. Special TRE train on Sunday.
- **pitfalls:**
  - The home page already shows 2027 dates while the map PDF, guide and stage info are 2026's. Don't pair 2027 dates
    with the 2026 lineup as if confirmed.
  - The schedule is a JS widget: plain fetch returns headings with no performers. Times exist only in the widget, the
    flipbook and the map PDF.
  - The map is a PDF (`.../uploads/2026/04/MST-2026-Map_0322REV.pdf`); places live in it and on the know-before-you-go
    news post, not on the Schedule & Map page.
  - Some links point to `live-main-st-arts-festival.pantheonsite.io` (a staging host).
  - The same-weekend "Fort Worth Art Fair" at Sundance Square Plaza (Apr 16 to 19, 2026) is a different event; don't
    merge it.

---

## 2. ArtsGoggle (dev pk 398)

- **site_readable:** yes (plain HTML), but the music lineup is in images and per-stage "View Bands" subpages.
  - Useful pages: `artsgoggle.org/` (date, hours, 2027 pause), `/maps` (parking, transit, rideshare, map images),
    `/guide` (blocks, venues, food courts), `/guide/stages` (stages by block), `/street-closure-info`.
- **next_edition:** **not announced. The home page says "ARTSGOGGLE WILL PAUSE IN 2027"** because of infrastructure
  construction, so there is no 2027 edition.
- **last_edition:** **Sat Oct 24, 2026**, noon to 10 PM (23rd year). Pre-party "ArtsBoggle" was Fri Oct 23, 2026 on
  Magnolia Ave (no hours given).
- **daily_hours:** noon to 10 PM. The free trolley runs noon to 10:30 PM (the `/maps` body text says noon to midnight,
  which is inconsistent).
- **main_address:** W Magnolia Ave from 8th Ave to S Main St (21 blocks, about 1 mile), Near Southside, Fort Worth, TX
  76104. 8th Ave, Hemphill St and S Main St stay open to cars. Approx **32.7303, -97.3290** (Magnolia and Hemphill)
  *(gk coords)*. Not the Near Southside, Inc. office at 1606 Mistletoe Blvd.
- **places** (about 40 named; addresses only for parking and transit):
  - Free parking lots:
    - P1 UT Southwestern Medical Center, 600 S Main St 76104
    - P2 T&P Station Park and Ride, 200 W Vickery Blvd 76104
    - P3 Former Dickies HQ lot, 100 S Jennings Ave 76104
    - P4 Broadway Baptist Church, 425 W Broadway Ave 76104
    - P5 JPS public lot, 201 E Terrell 76104
    - P6 Free garage (Magnolia Green Garage), 1201 Alston Ave 76104
    - P7 Tarrant County Public Health, 1101 S Main St 76104 (lots east of Crawford)
    - P8 Cook Children's Rehab Center, 1719 8th Ave 76104
  - Rideshare pickup and drop-off: One Safe Place lot (Block 14), 1100 Hemphill St 76104
  - Transit:
    - Trolley stops are marked with ArtsGoggle signs, every 5 to 7 minutes; no stop list is given.
    - Route 6 bus at 8th and Magnolia (west end)
    - Route 5 bus at S Main and Magnolia (east end)
    - Línea Rosa bus at the Magnolia intersection
    - Fort Worth T&P Station (TEXRail and TRE), 200 W Vickery Blvd
  - Stages (4 official; addresses not given):
    - West Stage, Block 8 (the guide also lists a "Side Stage", Block 8)
    - College Stage, Block 11
    - Stage at The Chat Room Pub, Block 6
    - Busking Stage at Hemphill, Block 15
  - Music venues (indoor):
    - GUSTOS burger bar, Block 3
    - Regul Silver Design Studio, Block 3
    - Vicela, Block 4
    - Avoca Coffee Roasters, Block 5
    - Maggie's R&R, Block 6
    - The Boiled Owl Tavern, Block 12
  - Other guide venues:
    - The Usual, Block 4
    - Spiral Diner, Block 4
    - Watch Preserve, Block 6
    - Magnolia Make Believe, Block 7
    - Paramount Tattoo, Block 10
    - SiNaCa Studios School of Glass, Block 10
  - Food courts:
    - 8th Ave (Block 1 and Blocks 20 to 21)
    - Chat Room (Block 6)
    - Henderson (Block 8)
    - Washington (Block 10)
    - Hemphill (Block 15)
    - St. Louis (Block 19)
  - Other places:
    - Community Lounge (Block 8)
    - ArtsGoggle apparel sales (Blocks 6 and 11)
    - Featured artist Mel Walker (Block 6)
    - Live mural by Jan Riggins (Block 9)
  - Blocks 1 to 21 are an artist grid.
  - Not listed anywhere: info booths, first aid, restrooms, entrances.
- **schedule:** yes for 2026, but not in text. `/stages` holds images; `/guide/stages` lists stages with "View Bands"
  links. Count of timed items unknown (0 readable in plain HTML), so there are no example items.
- **other_details:** free, family-friendly, 80,000+ attendees. Street closure from Fri Oct 23 at noon (usually about
  2 PM) until about 10 AM Sun Oct 25. Interactive Google My Map embed on `/maps`. Map images:
  `2026ArtsGoggle-Map-Blocks-...jpg` and `AG26FREETROLLEYmap.webp`.
- **pitfalls:**
  - The event is **over and paused for 2027**. An importer may roll the date to Oct 2027, or treat 2026 as upcoming.
  - Lineup and times are in images or subpages.
  - The Near Southside office address can be mistaken for the venue.
  - Trolley hours conflict (10:30 PM vs midnight).
  - Open Streets (also Near Southside, Magnolia Ave, also paused) is a different event.

---

## 3. Fort Worth Gallery Night (dev pk 399)

- **site_readable:** partly. `fwada.com/gallerynight/` and `/gallery-night` give the next date and hours.
  `/members` and `/news--events` are JS-rendered ("Loading...", 0 venues). Gallery Guides are PDFs on Google Drive
  (not readable).
- **next_edition:** **Spring Gallery Night, Sat Apr 3, 2027** ("SAVE THE DATE" on `fwada.com/gallery-night`). One
  evening only.
- **last_edition:** **Fall Gallery Night, Sat Sep 19, 2026** *(ext: fwculture.com Cultural District Alliance listing;
  Sid Richardson Museum event page)*. The site's newest archive item is "2026 Fall Gallery Night Guide" (no date on
  the site). Previous: Spring 2026 (date not read) and Fall 2025, Sat Sep 6, 2025 *(ext: KERA)*.
- **daily_hours:** most participants are open noon to 9 PM; hours vary by venue. Free and open to the public (some
  museums charge).
- **main_address:** **no single venue.** It is a citywide open house across galleries, museums, shops and restaurants:
  Cultural District, Downtown and Sundance Square, Near Southside, Camp Bowie, and Arlington. City-level: Fort Worth,
  TX (Cultural District center approx 32.7490, -97.3650). The FWADA / Cultural District Alliance mailing address
  (PO Box 471391, Fort Worth 76147) is not a venue.
- **places:** the site gives none in readable form. A real season typically has about 30 to 45 venues (fwtx.com
  listed 30 for one past fall; 2020 listed about 25). Known participants with addresses *(ext)*:
  1. Modern Art Museum of Fort Worth, 3200 Darnell St 76107 (2025)
  2. William Campbell Contemporary Art, 217 Foch St (2025)
  3. Kinfolk House, 1913 Wallace St (2025)
  4. 400h Gallery, 400 Houston St (Sundance Square) (2025)
  5. Zona 7 Gallery, 404 Houston St (2025)
  6. Caravan of Dreams Gallery, 501 Houston St (2025)
  7. Rebecca Low Sculpture Gallery, 7608 Camp Bowie West Blvd (2025)
  8. Sid Richardson Museum, 309 Main St 76102 (Fall 2026)
  9. Fort Worth Botanic Garden / BRIT "stop" (Fall, year not checked)
  - Frequent members without addresses: Amon Carter Museum, Kimbell Art Museum, Artspace111, Fort Works Art, Artes
    de la Rosa, Fort Worth Community Arts Center, The Upstairs Gallery, Weiler House, SiNaCa Studios, TCU galleries,
    UTA Gallery, Atrium Gallery at UNTHSC, Art on the Boulevard, McAnthony's.
- **schedule:** no central timed schedule. Venue-level items exist *(ext)*:
  - Sid Richardson Museum "Artist in Process | Isabel Lee-Rosson": Sat Sep 19, 2026, 1 to 3 PM
  - 2025: Art Tooth Gallery Night party bus, 4:30 to 8:30 PM
  - Gallery 440 live music, 5 to 9 PM (2024)
- **other_details:** held twice a year (spring and fall). Free. The organizer points to the Members page and the
  Gallery Guide PDF for venues and hours. No shuttle or parking information on the site.
- **pitfalls:**
  - Venue data is JS-only or in a Drive PDF, so an importer will likely find 0 places or invent one.
  - It may geocode to a PO Box or the city center.
  - It may treat the next edition as multi-day ("Gallery Week" in some past years).
  - It may pull past-year venue lists from news articles.
  - The given URL `/gallerynight/` and the site's `/gallery-night` both exist.

---

## 4. Fort Worth Stock Show & Rodeo (dev pk 400)

- **site_readable:** partly. Most `/p/...` pages are HTML. The schedule `/events` is a JS widget that returns
  "no events"; the grounds map is an interactive widget (its place names are in the markup).
  - Useful pages: `/p/plan-a-visit/frequently-asked-questions` (dates, hours, prices, parking, policies), `/p/tickets`
    (2027 rodeo performances), `/p/plan-a-visit/travel-and-transportation/grounds-map` (places).
- **next_edition:** **Fri Jan 15 to Sat Feb 6, 2027** (23 days). FAQ: "The 2027 Fort Worth Stock Show & Rodeo is
  scheduled for January 15 through February 6."
- **last_edition:** **Jan 16 to Feb 7, 2026** *(ext: CBS Texas)*. The 2026 parade was Sat Jan 17, 11 AM.
- **daily_hours:** show grounds 8 AM to 10:30 PM daily. Rodeo doors open 1 hour before each performance.
  FWSSR offices are open Mon to Fri, 8 AM to 5 PM.
- **main_address:** Will Rogers Memorial Center, 3401 W Lancaster Ave, Fort Worth, TX 76107 *(gk; the site doesn't
  print it on the pages read)*, approx **32.7455, -97.3680**. Rodeo: **Ariat Arena (formerly Dickies Arena), 1911
  Montgomery St, Fort Worth, TX 76107** (from `/p/tickets`), approx 32.7387, -97.3696. FWSSR office: 3400 Burnett
  Tandy Dr (southeast corner of Amon Carter Jr. Exhibits Hall).
- **places:** 68 unique names on the grounds map, plus about 10 more in the FAQ, so about **75 in total**:
  - Parking:
    - Orange Lot (from Lancaster Ave and Gendy St)
    - Western Heritage Garage
    - Cowgirl Museum Lot
    - Chevrolet Garage
    - Horse Exhibitor Parking
    - Yellow Lot (Trail Dr; trolley from here)
    - Farrington Field Lot (weekends; enter from University Dr or Lancaster)
    - Casa Mañana Lot
    - Blue Lot (accessible parking)
  - Services:
    - Ticket Office
    - Police Office / Lost and Found
    - Information Booth
    - Main Stock Show Office
    - Feed / Accounting Office
    - Livestock Show Arena Directors' Office
    - Family Assist Restroom
    - Ariat Arena Box Office (southwest corner of the arena)
    - Horse Show Office
    - Horse Show Stall Office
    - First Aid
    - Guest Services (in Ariat Arena)
  - Arenas and barns:
    - Ariat Arena
    - Will Rogers Coliseum
    - Will Rogers Auditorium (Auditorium Entertainment Series)
    - West Arena (auctions)
    - Watt Arena
    - Kit and Charlie Moncrief Building
    - Cattle Barns 1 to 4
    - Cattle Arena
    - Poultry, Pigeon, Rabbit barn
    - Sheep barn
    - Swine barn
    - Horse Stall Area
    - John Justin Arena
    - Equestrian Multi-Purpose Building
    - Richardson Bass building
    - Pioneer Tower
  - Rideshare:
    - Drop-off at Ariat Arena
    - Pickup and drop-off at Will Rogers Memorial Center (Harley Ave and Secretariat Dr, or Lancaster Ave at the
      Will Rogers Box Office)
    - Pickup at Dickies Arena
  - Shopping:
    - Amon G. Carter Jr. Exhibits Hall
    - Brown-Lupton Exhibits Hall South
    - Go Texan Market
    - FWSSR Fashion & Swag
    - Outdoor Commercial Vendors
  - Food:
    - Round Up Inn Food Court
    - Reata at the Rodeo
    - Reata Backstage (Backstage Club)
    - Stockman's 24-Hour Cafe
    - Outdoor Food Court
    - Pulido's Rodeo Kitchen
    - Carnival Food Court
    - The Corkyard
    - Nuts and Candy
    - Busch Light Roadhouse
    - Simmons Bank Plaza
  - Kids:
    - Doorways to Agriculture
    - Milking Parlor
    - Petting Zoo / Pony Rides
    - Carnival / Midway
    - FFA Learning Barn
    - Pioneer Outpost
    - Mooseum Experience
  - Nearby museums on the map:
    - Modern Art Museum
    - Kimbell Art Museum
    - Fort Worth Museum of Science and History
    - Cattle Raisers Museum
    - National Cowgirl Museum
    - BRIT
    - Fort Worth Community Arts Center
    - Amon Carter Museum
- **schedule:** yes for 2027 (rodeo). `/p/tickets` lists **25 Ariat Arena performances** with dates, times and prices,
  plus 4 Will Rogers Coliseum events (College Rodeo, College Rodeo Finals, Mustang Magic Top 10 Finals, Texas High
  School Rodeo Shootout). The full schedule (`/events`, with livestock and horse shows, parade and more) is JS-only.
  Examples:
  - Best of the West Ranch Rodeo: Fri Jan 15, 2027, 7:30 PM, Ariat Arena ($37)
  - Cowboys of Color: Mon Jan 18, 2027, 2:00 PM, Ariat Arena ($31)
  - PRORODEO Tournament Championship Finals: Sat Feb 6, 2027, 7:30 PM, Ariat Arena ($37)
- **other_details:**
  - Grounds admission: $15 adults, $8 ages 6 to 16, free 5 and under. Souvenir Pin season pass $55. Grounds
    admission does not include rodeo tickets.
  - Discounts: seniors (55+) $8 on Fridays (Jan 15, 22, 29 and Feb 5, 2027). Ariat Day (Jan 19, 2027): free grounds
    admission for anyone wearing Ariat. Tolltag Tuesdays.
  - Parking $20 per car, no in-and-out, no valet. The trolley from the Yellow Lot is not wheelchair accessible.
  - No bag policy on the grounds. Ariat Arena and Auditorium allow bags up to 12x6x12 in (no backpacks or coolers).
  - No pets (service animals OK). Wheelchairs and scooters are allowed, but no rentals.
  - Same-day re-entry with admission. Rodeo tickets went on sale Sep 14 (AXS/Ticketmaster).
- **pitfalls:**
  - The site uses both "Dickies Arena" and "Ariat Arena" for the same venue.
  - The home page states no dates.
  - `/events` is a JS widget and returns nothing.
  - Nav mixes 2026 results and 2027 info.
  - Hundreds of livestock and horse-show sessions.
  - The office address (3400 Burnett Tandy Dr) can be mistaken for the venue.
  - Nearby museums on the map are not event places.

---

## 5. Red Steagall Cowboy Gathering & Western Swing Festival (dev pk 401)

- **site_readable:** yes (WordPress HTML), but the home page is stale (2025 content) and no page gives a street
  address.
  - Useful page: `/schedule-tickets/` (full timed schedule). The schedule PDF is
    `/wp-content/uploads/2025/07/Tentative-RSCG-Schedule-9.3.26.pdf`.
- **next_edition:** the schedule page header says **"October 22-24, 2027"** and **"2027 Tickets Coming Soon"**. Oct
  22 to 24, 2027 is Fri to Sun, so this is plausible, but it is not confirmed anywhere else. Treat it as announced
  with low confidence. No 2027 schedule.
- **last_edition:** **Thu Oct 22 to Sun Oct 25, 2026**: gala Thu, main events Fri Oct 23 to Sun Oct 25. Sources:
  schedule body (OCT 22 to OCT 25, "Buy 2026 RSCG Tickets" AXS link) and *ext: fortworthstockyards.org* (Ranch Rodeo
  Sat Oct 24, 2026, 1:30 to 3:30 PM, Cowtown Coliseum). The 2025 edition was about Oct 24 to 26, 2025 (Cowboy Brunch
  Sun Oct 26, 2025 on the home page).
- **daily_hours:** none as such; per-item times (8 AM to about 10 PM). The office (not event) is open Mon to Sat 10 AM
  to 6 PM, Sun 11 AM to 6 PM.
- **main_address:** Fort Worth Stockyards, E Exchange Ave, Fort Worth, TX 76164. Main ticketed venue: **Cowtown
  Coliseum, 121 E Exchange Ave, Fort Worth, TX 76164** *(ext: fortworthstockyards.org)*, approx **32.7887, -97.3478**
  *(gk coords)*. Organizer office: 122 E Exchange Ave, Ste 420, 76164.
- **places** (10 named; the site gives no addresses):
  1. Cowtown Coliseum (Ranch Rodeo, Western Swing Festival), 121 E Exchange Ave *(ext)*
  2. RFD-TV Studios (cowboy music and poetry, Youth Fiddle Contest, Cowboy Church)
  3. River Ranch Stockyards (Red Steagall Institute Gala)
  4. Exchange Ave, Fort Worth Stockyards (Chuck Wagon Arrival)
  5. Chuck Wagon Camp (no venue given)
  6. Livestock Exchange Lawn (Youth Chuck Wagon Cookoff, awards). Livestock Exchange Building is at 131 E Exchange
     Ave *(gk)*.
  7. Schaefer Outfitter (Cowboy Gathering Celebration)
  8. Double D Ranch (Sip & Shop)
  9. Rodeo Music Stage
  10. Tannahill's Tavern & Music Hall (2025 Cowboy Brunch; may not be in 2026)
- **schedule:** yes, for 2026: **21 timed items** on `/schedule-tickets/` (dates only, no weekdays, no year).
  Examples:
  - Red Steagall Institute Gala: Oct 22, 6 PM, River Ranch Stockyards (ticketed)
  - Ranch Rodeo: Oct 23, 7:30 PM, Cowtown Coliseum
  - Western Swing Festival: Oct 24, 9:30 PM, Cowtown Coliseum
  - Also: Ranch Rodeo Finals Oct 24, 7:30 PM; Cowboy Church Oct 25, 10 AM, RFD-TV Studios
- **other_details:** tickets through AXS (Cowtown Coliseum box office, (817) 625-1025). Packages: Friday Roundup,
  Saturday Saddle-Up, Saturday Showdown & Swing, Ballads & Brands Pass, Two-Step Ticket. No prices on the page.
  Asterisked items need tickets; chuck wagon events are free. No parking information.
- **pitfalls:**
  - The home page shows "October 22-24" without a year alongside 2025 content.
  - The schedule page header says 2027 while the schedule body is 2026. Do not put the 2026 schedule on the 2027
    dates.
  - The PDF is in a 2025/07 upload folder, named 9.3.26.
  - Schedule rows lack the year and weekday.
  - No street addresses, so geocoding must use Stockyards venue names.
  - The office address may be taken as the venue.

---

## 6. Lone Star Film Festival (dev pk 402)

- **site_readable:** partly. The Wix site returns nav and headings but **no dates, venues or films in text**. The
  schedule is on Eventive (`lsff26.eventive.org/schedule`), which is blocked by robots and needs JS.
  - Useful pages: `/gala-2026` (gala date, venue, honorees); the rest *(ext)*.
- **next_edition:** **not announced.** The nav item "Beyond the Festival 2027" (`/btf-27`) is an empty title page,
  not festival dates.
- **last_edition:** **Nov 4 to 13, 2026** *(ext: Visit Fort Worth; includes the gala)*. Screenings ran **Wed Nov 4 to
  Wed Nov 11, 2026** *(ext: Texas Film Commission; CultureMap "through November 11")*. CultureMap says "six days" with
  18 features and 70+ shorts; opening film "Jimmy". Gala: **Fri Nov 13, 2026, Bowie House** (site).
- **daily_hours:** not given. CultureMap metadata shows first daily times: Nov 4 7 PM (opening night), Nov 5 11 AM,
  Nov 6 11 AM, Nov 7 10:15 AM, Nov 8 1 PM, Nov 9 3:15 PM, Nov 10 3:45 PM, Nov 11 5 PM.
- **main_address:** **Modern Art Museum of Fort Worth, 3200 Darnell St, Fort Worth, TX 76107** ("most screenings")
  *(ext: CultureMap, Visit Fort Worth)*, approx **32.7493, -97.3633**. Not the society's office at 329 S Main St #101,
  76104.
- **places:**
  1. Modern Art Museum of Fort Worth (screenings), 3200 Darnell St
  2. Bowie House (gala; site gives no address, it is 3700 Camp Bowie Blvd, 76107 *(gk)*)
  3. Other party and networking venues: unnamed
  - Total implied: 2 to 4.
- **schedule:** yes for 2026, on Eventive only (not fetchable). The count of timed items is unknown (about 18 features
  plus shorts blocks). Visible items:
  - Opening night: Wed Nov 4, 2026, 7 PM, Modern Art Museum
  - First screenings Sat Nov 7, 2026, 10:15 AM, Modern
  - Gala: Fri Nov 13, 2026, Bowie House (time not on the page)
- **other_details:** passes are sold through Eventive (prices not in text; an image says prices increased in November).
  Gala honorees: Kara Killmer, Rob Riggle, Betsy Price, Shakey Graves. Hotel deals are linked from an image. No
  parking information.
- **pitfalls:**
  - Dates and venues are absent from the official site's text; they are in images or Eventive on another domain
    (robots-blocked, JS).
  - The org address can be taken as the venue.
  - "Beyond the Festival 2027" reads like a 2027 edition but isn't one.
  - Sources disagree on the end date (Nov 11 for screenings vs Nov 13 for the gala).
  - The festival is already over.

---

## 7. Fort Worth Food + Wine Festival (dev pk 403)

- **site_readable:** yes (WordPress HTML). Dates are on `/festival/` and each event page; venue map and menus are PDFs.
  - Useful pages: `/festival/` (2027 dates), `/events/tacos-tequila/`, `/events/the-main-event/`, `/events/fork-fire/`,
    `/events/the-big-brunch/`, `/faqs/`.
- **next_edition:** **Thu Apr 1 to Sun Apr 4, 2027** (`/festival/`, with dates in M/D/YYYY form, and each event page).
- **last_edition:** **Thu Apr 9 to Sun Apr 12, 2026** (FAQ shuttle dates; Fork + Fire meta description "April 11,
  2026"; *ext: 95.9 The Ranch*).
- **daily_hours** (2027; "Early Entrance" / "GA"):
  - Thu: Tacos + Tequila, 5:30 to 9 PM / 6:30 to 9 PM
  - Fri: The Main Event, 5 to 9 PM / 6 to 9 PM
  - Sat: Fork + Fire, 5 to 9 PM / 6 to 9 PM
  - Sun: The Big Brunch, 11:30 AM to 3 PM / 12:30 to 3 PM
- **main_address:** **Heart of the Ranch at Clearfork, 5000 Clearfork Main St, Fort Worth, TX 76109** (all 4 event
  pages). Approx **32.6950, -97.3990** *(gk coords)*.
- **places:**
  1. Heart of the Ranch at Clearfork (festival grounds), 5000 Clearfork Main St 76109
  2. BMW shuttle pickup, 5600 Clearfork Main St (runs from 30 minutes before to 30 minutes after each event)
  3. On-site free parking (limited) at Heart of the Ranch. **No festival parking at The Shops at Clearfork.**
  4. Live-fire area (Main Event)
  5. Rideshare (encouraged; no spot named)
  - Venue map PDF is labeled 2026. Total implied: about 3 to 5 (more on the PDF map).
  - Not festival places: The Shack at Panther Island Pavilion, 395 Purcey St 76102, is the Night Market venue, a
    separate foundation event on Nov 12, 2026 (sold out).
- **schedule:** yes, **4 timed signature events** for 2027 (8 if Early Entrance and GA count separately):
  - Tacos + Tequila: Thu Apr 1, 2027, 6:30 to 9 PM GA (Early Entrance 5:30), Heart of the Ranch. $75 GA / $129
    Early Entrance.
  - The Main Event: Fri Apr 2, 2027, 6 to 9 PM GA (Early Entrance 5), Heart of the Ranch. $145 / $229.
  - The Big Brunch: Sun Apr 4, 2027, 12:30 to 3 PM GA (Early Entrance 11:30), Heart of the Ranch. $75 / $129.
  - Fork + Fire: Sat Apr 3, 2027, 6 to 9 PM, $105 / $159.
- **other_details:**
  - **21+ only** (no infants or strollers). Rain or shine; officials may close for severe weather. All sales final.
  - Food and drink are included in the ticket. No pets (service animals OK). Limited seating, no chairs, smart
    casual dress. Chefs can't accommodate allergies.
  - Tickets on Ticketsauce. Alerts by email and the FWFWF app.
- **pitfalls:**
  - **The site lists other foundation events** (Shooting with the Chefs Oct 18, 2026; Napa Valley Wine Experience
    Oct 29, 2026; Night Market Nov 12, 2026; The Shift Feb 3, 2027; Reserve Wine Tasting) that are not festival
    weekend. An importer may merge them or stretch the dates from Oct 2026 to Apr 2027.
  - **The FAQ shuttle dates are 2026's** (Apr 9 to 12).
  - The Fork + Fire meta description still says Apr 11, 2026.
  - Map and menu PDFs are labeled 2026.
  - The home page has no festival dates. The "Read Our FAQs" button links to the sponsors page.
