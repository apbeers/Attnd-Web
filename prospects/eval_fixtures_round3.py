"""Round-3 fixtures for `manage.py import_eval` (prospects/import_eval.py): the failures the third scorecard found
(handoff/event-creator/round-3-*.md, Dec 4, 2026, develop 6d8cdb9), as short stand-in pages written from the evidence
and the truth files (not copies of the sites), a recorded AI answer, a gazetteer and the truth.

Section 1, the right event or say it can't be read:
- r3-gallery-alt: fwada.com refuses; Google Places lists one gallery's site (job 5938: "Kate Simon: 50 Years of
  Punk" built as Gallery Night, and a hop to galleryofdreams.org called "the event's own site").
- r3-harvest-moon: visitgranbury.com and granburysquare.com refuse; Places lists another club's site (job 5998: its
  December sale built as Harvest Moon); the only place lost its pin.
- r3-wine-trail: grapevinetexasusa.com refuses; Places lists a winery whose pages are the HalloWine and Valentine
  trails (job 6002: "HalloWine Trail 2027" on the spring trail's day).
- r3-food-wine-closed: fwfwf.org closes the connection on every variant (job 5961): no alternate was tried and the job
  didn't say why nothing was read.
Section 2, pins:
- r3-denton-grounds: places at the fairgrounds' address searched by name city-wide (job 5996: 0 of 11 on the grounds).
- r3-stock-pins: Will Rogers Coliseum unpinned; "Simmons Bank Plaza, adjacent to Ariat Arena" on another Simmons Bank
  2-3 km away; First Aid on a building 1 km out (job 5944).
- r3-peach: "Lot at Bridge & N Waco" lost its corner pin; generic, several-spot amenities pinned on businesses; the
  past tense restated as 2027 ("ran") (job 6007 in round-3-B).
- r3-art-pins: "near Lululemon" on another branch 2.3 km away; both stages unpinned by the 3-on-one-point rule; the DJ
  at 06:00 on a day that opens at 16:00.
- r3-cowtown: "Gendy St. south of Lancaster Ave." pinned 1.7 km off; expo items lost their time ranges.
- r3-lone-star: the hotel named the venue because its address was the city, the event pin moved onto it and Bowie
  House lost its pin; 2026 facts restated as 2027 ("2027 gala honorees").
Sections 3 and 4, dates and schedules:
- r3-day-dead: the event started at a private Thursday show's 19:00 moved 366 days; numeric dates ("10/24") not moved;
  the Main Stage at Industrial & Mulberry (the event's own address) unpinned.
- r3-mayfest-retry: the schedule-only retry's items kept their 2026 dates, no label, no places (job 5986 in round-3-B).
- r3-thin-line: the 2025 guide over the page cap, a 2024 grid read instead (job 5990).
- r3-jazz-retry: the first answer kept the HTML stage's sets, the PDF grid untranscribed, and the retry never fired
  (job 5996: 36 → 20).
- r3-christmas: items with a written day ("December 2, 2027") dropped at save; a season squashed to one day (job 6004).
- r3-artsgoggle-paused: a paused edition dated 2027 and stated as fact ("On Saturday, October 23, 2027").
"""

from prospects.eval_fixtures import _answer, _edition, _item, _loc, html

FW_CITY = {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'}


def _pdf(pages):
    return (b'%PDF-1.4\n' + b''.join(b'%d 0 obj << /Type /Page >> endobj\n' % (i + 1) for i in range(pages))
            + b'%%EOF\n')


def _places(*rows):
    return [{'name': n, 'aliases': a} for n, a in rows]


# --- Section 1: the right event, or say up front it can't be read --------------------------------------------------

FWA = 'http://www.fortworksart.com'

GALLERY_ALT = {
    'key': 'r3-gallery-alt',
    'prospect': {'name': 'Fort Worth Gallery Night', 'city': 'Fort Worth', 'start': '2027-04-03', 'end': '2027-04-03',
                 'urls': ['https://fwada.com/gallerynight/'],
                 'summary': 'Spring open house of Fort Worth galleries and museums, noon to 9 PM, free.'},
    'refuse': {'fwada.com': 'all', 'www.fwada.com': 'all'},
    'site': {
        f'{FWA}/': {'body': html('Fort Works Art', 'Kate Simon: 50 Years of Punk. Opening reception Sunday, April 5, '
                                 '2026, 5-8 PM; the show runs through June 19, 2026.', 'Fort Works Art, 2100 '
                                 'Montgomery St, Fort Worth. Our gallery is open Tuesday to Saturday, 11 to 5.',
                                 links=[(f'{FWA}/faq', 'FAQ'), ('https://galleryofdreams.org/', 'Gallery of Dreams')])},
        f'{FWA}/faq': {'body': html('FAQ', 'Parking off Montgomery and off Byers. The gallery is ADA accessible.')},
        'https://galleryofdreams.org/': {'body': html('Gallery of Dreams', 'Caravan of Dreams gallery residencies.')},
    },
    'ai': {
        'alt': [{'marker': 'Kate Simon', 'answer': _answer(
            'Kate Simon: 50 Years of Punk (Fort Works Art)', 'Fort Works Art, 2100 Montgomery Street, Fort Worth, TX '
            '76107', '2026-04-05T17:00:00', '2026-04-05T20:00:00',
            locations=[_loc('Fort Works Art', '2100 Montgomery St', 'Gallery')],
            schedule=[_item('Kate Simon: 50 Years of Punk opening reception', '2026-04-05T17:00:00',
                            '2026-04-05T20:00:00', 'Fort Works Art')], edition=_edition(2026))}],
        'fallback': _answer('Fort Worth Gallery Night', 'Fort Worth Cultural District, Fort Worth, TX',
                            '2027-04-03T12:00:00', '2027-04-03T21:00:00'),
    },
    'geo': [
        {'q': ['fort worth gallery night'], 'only': 'places', 'pin': [32.7384, -97.3703], 'website': f'{FWA}/'},
        {'q': ['2100 montgomery'], 'pin': [32.7384, -97.3703]},
        {'q': ['cultural district', 'fort worth'], 'pin': [32.7490, -97.3650]},
        FW_CITY,
    ],
    'truth': {'start': '2027-04-03', 'end': '2027-04-03', 'open': '12:00', 'pin': [32.7490, -97.3650], 'places': [],
              'items': [], 'name': 'Gallery Night', 'unread': 'fwada.com: it refuses automated readers'},
}

GRANBURY_CITY = {'q': ['granbury'], 'pin': [32.4485, -97.7867], 'precision': 'city'}

HARVEST_MOON = {
    'key': 'r3-harvest-moon',
    'prospect': {'name': 'Harvest Moon Festival of the Arts', 'city': 'Granbury', 'venue': 'Historic Granbury Square',
                 'start': '2027-10-23', 'end': '2027-10-24',
                 'urls': ['https://www.visitgranbury.com/blog/post/harvest-moon-festival-of-the-arts/',
                          'https://granburysquare.com/harvest-moon-festival-of-the-arts'],
                 'summary': 'Juried arts festival on the Historic Granbury Square in late October: 75-100 artists, '
                            'food and kids booths.'},
    'refuse': {'www.visitgranbury.com': 'all', 'visitgranbury.com': 'all', 'granburysquare.com': 'all',
               'www.granburysquare.com': 'all'},
    'site': {'https://granburyart.org/': {'body': html(
        'Lake Granbury Art Association', "'Tis the Season for Art: Shanley House Gallery Holiday Sale & Candlelight "
        'Tour, December 4-6, 2026, 10 AM-8 PM.', 'Shanley House Gallery, 224A North Travis, Granbury. A harvest of '
        'local art every season.')}},
    'ai': {
        'alt': [{'marker': 'Shanley House', 'answer': _answer(
            "'Tis the Season for Art: Shanley House Gallery Holiday Sale & Candlelight Tour", '224A North Travis, '
            'Granbury, TX', '2026-12-04T10:00:00', '2026-12-06T20:00:00',
            locations=[_loc('Shanley House Gallery', '224A North Travis', 'Gallery')],
            schedule=[_item('Candlelight Tour and Holiday Sale', '2026-12-04T10:00:00', '2026-12-04T20:00:00',
                            'Shanley House Gallery')], edition=_edition(2026))}],
        'fallback': _answer('Harvest Moon Festival of the Arts', 'Historic Granbury Square, Granbury, TX',
                            '2027-10-23T00:00:00', '2027-10-24T00:00:00',
                            locations=[_loc('Historic Granbury Square', 'Historic Granbury Square, Granbury, TX')]),
    },
    'geo': [
        {'q': ['harvest moon festival of the arts'], 'only': 'places', 'pin': [32.4448, -97.7890],
         'website': 'https://granburyart.org/'},
        {'q': ['historic granbury square'], 'only': 'places', 'pin': [32.4420, -97.7942],
         'website': 'https://granburysquare.com/'},
        {'q': ['historic granbury square'], 'only': 'geocode', 'pin': [32.4421, -97.7943]},
        {'q': ['224a north travis'], 'pin': [32.4448, -97.7890]},
        GRANBURY_CITY,
    ],
    'truth': {'start': '2027-10-23', 'end': '2027-10-24', 'pin': [32.4420, -97.7942],
              'places': _places(('Historic Granbury Square', ['granbury square'])), 'items': [],
              'name': 'Harvest Moon', 'unread': 'visitgranbury.com', 'pinned': ['Historic Granbury Square']},
}

GV = 'https://www.grapevinetexasusa.com'
GV_REFUSE = {'www.grapevinetexasusa.com': 'all', 'grapevinetexasusa.com': 'all'}
GRAPEVINE_CITY = {'q': ['grapevine'], 'pin': [32.9343, -97.0781], 'precision': 'city'}

WINE_TRAIL = {
    'key': 'r3-wine-trail',
    'prospect': {'name': 'Grapevine Wine Trails', 'city': 'Grapevine', 'venue': 'Historic Main Street',
                 'start': '2027-04-10', 'end': '2027-04-10',
                 'urls': [f'{GV}/articles/post/tickets-on-sale-spring-wine-trail/'],
                 'summary': "The Spring Wine Trail: tastings at Grapevine's Main Street wineries, 11 AM-6 PM."},
    'refuse': GV_REFUSE,
    'site': {'http://grapevinespringswinery.com/': {'body': html(
        'Grape Vine Springs Winery', 'HalloWine Trail, Saturday October 31, 2026, 11 AM-6 PM: six wineries, a flight '
        'of three and a glass, $55.', 'Valentine Wine Trail, February 14, 2026.', 'Grape Vine Springs Winery, 409 S. '
        'Main Street, Grapevine.')}},
    'ai': {
        'alt': [{'marker': 'HalloWine', 'answer': _answer(
            'HalloWine Trail 2026', '409 S. Main Street, Grapevine, TX', '2026-10-31T11:00:00', '2026-10-31T18:00:00',
            locations=[_loc('Grape Vine Springs Winery', '409 S. Main Street', 'Winery')],
            schedule=[_item('HalloWine Trail', '2026-10-31T11:00:00', '2026-10-31T18:00:00',
                            'Grape Vine Springs Winery')], edition=_edition(2026))}],
        'fallback': _answer('Grapevine Wine Trails', 'Historic Main Street, Grapevine, TX', '2027-04-10T11:00:00',
                            '2027-04-10T18:00:00',
                            locations=[_loc('Historic Main Street', 'Historic Main Street, Grapevine, TX')]),
    },
    'geo': [
        {'q': ['grapevine wine trails'], 'only': 'places', 'pin': [32.9374, -97.0781],
         'website': 'http://grapevinespringswinery.com/'},
        {'q': ['historic main street', 'grapevine'], 'pin': [32.9395, -97.0781]},
        {'q': ['409 s. main'], 'pin': [32.9374, -97.0781]},
        GRAPEVINE_CITY,
    ],
    'truth': {'start': '2027-04-10', 'end': '2027-04-10', 'open': '11:00', 'pin': [32.9395, -97.0781],
              'places': _places(('Main Street', ['main street'])), 'items': [], 'name': 'Grapevine Wine',
              'unread': 'grapevinetexasusa.com', 'pinned': ['Historic Main Street']},
}

FOOD_WINE_CLOSED = {
    'key': 'r3-food-wine-closed',
    'prospect': {'name': 'Fort Worth Food + Wine Festival', 'city': 'Fort Worth', 'start': '2027-04-08',
                 'end': '2027-04-11', 'urls': ['https://fwfwf.org/'],
                 'summary': 'Four nights of ticketed food and wine events in Fort Worth.'},
    'refuse': {'fwfwf.org': 'closed', 'www.fwfwf.org': 'closed'},
    'site': {},
    'ai': {'fallback': _answer('Fort Worth Food + Wine Festival', 'Fort Worth, TX', '2027-04-08T00:00:00',
                               '2027-04-11T00:00:00')},
    'geo': [{'q': ['fort worth food + wine'], 'only': 'places', 'pin': [32.7070, -97.3948],
             'website': 'https://fwfwf.org/'}, FW_CITY],
    'truth': {'start': '2027-04-08', 'end': '2027-04-11', 'pin': [32.7555, -97.3308], 'places': [], 'items': [],
              'name': 'Food + Wine', 'unread': 'fwfwf.org: it closed the connection'},
}


# --- Section 2: pins ------------------------------------------------------------------------------------------------

DJ = 'https://dentonjazzfest.com'
_FG = '2217 N Carroll Blvd, Denton, TX 76201'
DENTON_CITY = {'q': ['denton'], 'pin': [33.2070, -97.1330], 'precision': 'city'}

DENTON_GROUNDS = {
    'key': 'r3-denton-grounds',
    'prospect': {'name': 'Denton Arts & Jazz Festival', 'city': 'Denton', 'start': '2027-09-17', 'end': '2027-09-19',
                 'urls': [f'{DJ}/'], 'summary': 'Free arts and jazz festival at the North Texas Fairgrounds.'},
    'site': {f'{DJ}/': {'body': html(
        'Denton Arts & Jazz Festival', 'September 17-19, 2027 at the North Texas Fairgrounds, 2217 N Carroll Blvd. '
        'Free admission.', 'Stages: Jazz Stage, Celebration Stage, Festival Stage. Restrooms, info booths and the food '
        'court are on the fairgrounds. Kid Zone by the craft halls.')}},
    'ai': {'site_marker': 'Celebration Stage', 'site': _answer(
        'Denton Arts & Jazz Festival', _FG, '2027-09-17T15:00:00', '2027-09-19T21:00:00',
        locations=[_loc(n, _FG, c) for n, c in (
            ('Jazz Stage', 'Stage'), ('Celebration Stage', 'Stage'), ('Festival Stage', 'Stage'),
            ('Restrooms', 'Restrooms'), ('Info Booths', 'Information'), ('Food Court', 'Food'),
            ('Kid Zone', 'Kids'))], edition=_edition(2027))},
    'geo': [
        {'q': ['2217 n carroll'], 'pin': [33.2340, -97.1410]},
        {'q': ['restrooms'], 'only': 'places', 'pin': [33.2290, -97.1290]},  # a park's restroom, 1.3 km
        {'q': ['info booth'], 'only': 'places', 'pin': [33.2200, -97.1330]},
        {'q': ['food court'], 'only': 'places', 'pin': [33.2140, -97.1330]},  # by the old Quakertown venue
        {'q': ['kid zone'], 'only': 'places', 'pin': [33.2160, -97.1300]},
        DENTON_CITY,
    ],
    'truth': {'start': '2027-09-17', 'end': '2027-09-19', 'open': '15:00', 'pin': [33.2340, -97.1410],
              'area_km': 0.8, 'items': [],
              'places': _places(('Jazz Stage', ['jazz stage']), ('Celebration Stage', ['celebration']),
                                ('Festival Stage', ['festival stage']), ('Restrooms', ['restroom']),
                                ('Info', ['info']), ('Food Court', ['food court']), ('Kid Zone', ['kid zone'])),
              'pinned': ['Jazz Stage', 'Celebration', 'Festival Stage', 'Restrooms', 'Info', 'Food Court',
                         'Kid Zone']},
}

SS = 'https://www.fwssr.com'
_WRMC = 'Will Rogers Memorial Center, Fort Worth, TX'
_SIMMONS = 'Simmons Bank Plaza, adjacent to Ariat Arena'

STOCK_PINS = {
    'key': 'r3-stock-pins',
    'prospect': {'name': 'Fort Worth Stock Show & Rodeo', 'city': 'Fort Worth', 'start': '2027-01-15',
                 'end': '2027-02-06', 'urls': [f'{SS}/'],
                 'summary': '23 days of livestock shows, rodeo and a carnival at Will Rogers Memorial Center.'},
    'site': {f'{SS}/': {'body': html(
        'Fort Worth Stock Show & Rodeo', 'January 15 - February 6, 2027 at Will Rogers Memorial Center.',
        'Busch Light Roadhouse and The Corkyard on Simmons Bank Plaza, next to Ariat Arena. Will Rogers Coliseum. '
        'First Aid and Information Booths on the grounds.')}},
    'ai': {'site_marker': 'Corkyard', 'site': _answer(
        'Fort Worth Stock Show & Rodeo 2027', 'Will Rogers Memorial Center, 3401 W Lancaster Ave, Fort Worth, TX '
        '76107', '2027-01-15T08:00:00', '2027-02-06T22:30:00',
        locations=[_loc('Ariat Arena', '1911 Montgomery St, Fort Worth, TX 76107'),
                   _loc('Will Rogers Coliseum', _WRMC), _loc('Busch Light Roadhouse', _SIMMONS, 'Drinks'),
                   _loc('The Corkyard', _SIMMONS, 'Drinks'), _loc('First Aid station', _WRMC, 'First aid'),
                   _loc('Information Booths', _WRMC, 'Information')], edition=_edition(2027))},
    'geo': [
        {'q': ['3401 w lancaster'], 'pin': [32.7470, -97.3680]},
        {'q': ['1911 montgomery'], 'pin': [32.7410, -97.3690]},
        {'q': ['will rogers memorial center'], 'only': 'geocode', 'pin': [32.7468, -97.3678]},
        {'q': ['simmons bank'], 'only': 'geocode', 'pin': [32.7290, -97.3660]},  # another Simmons Bank, 2 km south
        {'q': ['will rogers coliseum'], 'only': 'places', 'pin': [32.7475, -97.3665]},
        {'q': ['ariat arena'], 'only': 'places', 'pin': [32.7410, -97.3690]},
        {'q': ['corkyard'], 'only': 'places', 'pin': [32.7175, -97.3640]},
        {'q': ['busch light'], 'only': 'places', 'pin': [32.7290, -97.3660]},
        {'q': ['first aid'], 'only': 'places', 'pin': [32.7550, -97.3600]},  # 3205 Hamilton Ave, 1 km out
        {'q': ['information booth'], 'only': 'places', 'pin': [32.7520, -97.3590]},
        FW_CITY,
    ],
    'truth': {'start': '2027-01-15', 'end': '2027-02-06', 'open': '08:00', 'pin': [32.7470, -97.3680],
              'area_km': 1.0, 'items': [],
              'places': _places(('Ariat Arena', ['ariat']), ('Will Rogers Coliseum', ['coliseum']),
                                ('Busch Light Roadhouse', ['roadhouse']), ('The Corkyard', ['corkyard']),
                                ('First Aid', ['first aid']), ('Information', ['information'])),
              'pinned': ['Coliseum', 'Roadhouse', 'Corkyard', 'First Aid']},
}

PF = 'https://www.parkercountypeachfestival.org'

PEACH = {
    'key': 'r3-peach',
    'prospect': {'name': 'Parker County Peach Festival', 'city': 'Weatherford', 'start': '2027-07-10',
                 'end': '2027-07-10', 'urls': [f'{PF}/'],
                 'summary': 'One-day peach festival around the courthouse square in downtown Weatherford.'},
    'site': {f'{PF}/': {'body': html(
        'Parker County Peach Festival', 'Saturday, July 11, 2026, 8 AM-4 PM in Historic Downtown Weatherford.',
        "Main Stage on the Courthouse Square. Stage Two in the lot at Bridge & N Waco. Children's Area at York & "
        'Dallas. First Aid and EMS stations are marked on the festival map. Porta-Johns at five spots. Free parking at '
        'Weatherford College, 225 College Park Dr, with shuttles.', 'The 41st festival ran Saturday, July 11, 2026 '
        'with 200 vendors. New for 2026: a second stage.')}},
    'ai': {'site_marker': 'Stage Two', 'site': _answer(
        'Parker County Peach Festival 2026', 'Historic Downtown Weatherford, 1 Courthouse Square, Weatherford, TX '
        '76086', '2026-07-11T08:00:00', '2026-07-11T16:00:00',
        locations=[_loc('Main Stage', 'Courthouse Square', 'Stage'),
                   _loc('Stage Two', 'Lot at Bridge St & N Waco Ave', 'Stage'),
                   _loc("Children's Area 1", 'York St & Dallas St', 'Kids'),
                   _loc('First Aid and EMS stations', '', 'First aid', description='Marked on the festival map.'),
                   _loc('Porta-Johns', '', 'Restrooms', description='Five spots around the square.'),
                   _loc('Weatherford College parking', '225 College Park Dr', 'Parking')],
        schedule=[_item('Opening ceremony', '2026-07-11T08:00:00', None, 'Main Stage'),
                  _item('Band on Stage Two', '2026-07-11T10:00:00', None, 'Stage Two')],
        hours=[('2026-07-11', '08:00', '16:00')], edition=_edition(2026),
        description='The 41st festival ran Saturday, July 11, 2026 with 200 vendors. New for 2026: a second stage. '
                    'The festival is Saturday, July 11, 8 AM to 4 PM.')},
    'geo': [
        {'q': ['1 courthouse'], 'pin': [32.7593, -97.7975]},
        {'q': ['lot at bridge'], 'only': 'geocode', 'pin': [32.7520, -97.7560]},  # the "lot at" form: 4 km out
        {'q': ['bridge st', 'waco'], 'only': 'geocode', 'pin': [32.7600, -97.7990], 'precision': 'corner'},
        {'q': ['york st', 'dallas st'], 'only': 'geocode', 'pin': [32.7590, -97.7960], 'precision': 'corner'},
        {'q': ['225 college park'], 'pin': [32.7410, -97.7870]},
        {'q': ['courthouse square'], 'only': 'geocode', 'pin': [32.7593, -97.7975]},
        {'q': ['first aid'], 'only': 'places', 'pin': [32.7593, -97.7870]},  # an EMS company, 1 km east
        {'q': ['porta'], 'only': 'places', 'pin': [32.7570, -97.8020]},
        {'q': ['stage two'], 'only': 'places', 'pin': [32.7900, -97.8200]},
        {'q': ['weatherford'], 'pin': [32.7668, -97.8053], 'precision': 'city'},
    ],
    'truth': {'start': '2027-07-10', 'end': '2027-07-10', 'open': '08:00', 'pin': [32.7593, -97.7975],
              'places': _places(('Main Stage', ['main stage']), ('Stage Two', ['stage two']),
                                ("Children's Area", ["children's area"]), ('First Aid', ['first aid']),
                                ('Porta-Johns', ['porta']), ('Weatherford College', ['weatherford college'])),
              'items': [{'name': 'Opening', 'aliases': ['opening'], 'day': '2027-07-10', 'time': '08:00'},
                        {'name': 'Band', 'aliases': ['band on stage two'], 'day': '2027-07-10', 'time': '10:00'}],
              'pinned': ['Stage Two', "Children's Area"], 'unpinned': ['First Aid', 'Porta-Johns'],
              # Round 5: the 2027 date is the prospect's guess, so it is never said as fact (it was moved in).
              'text_has': ['ran saturday, july 11, 2026', 'new for 2026', 'saturday, 8 am',
                           "2027 dates aren't announced yet; usually mid-july"],
              'stale': ['name:2026', 'july 10']},
}

AS = 'https://www.artinthesquare.com'
_TS = 'Southlake Town Square, Southlake, TX 76092'

ART_PINS = {
    'key': 'r3-art-pins',
    'prospect': {'name': 'Art in the Square', 'city': 'Southlake', 'start': '2027-04-23', 'end': '2027-04-25',
                 'urls': [f'{AS}/'], 'summary': 'Juried art festival at Southlake Town Square.'},
    'site': {f'{AS}/': {'body': html(
        'Art in the Square', 'April 23-25, 2027 at Southlake Town Square. Friday 4-10:30 PM, Saturday 10 AM-10:30 PM, '
        'Sunday 11 AM-6 PM.', "Main Stage, Gazebo Stage and the Beer Tent on the square. Volunteers & Information Tent "
        "near Lululemon. First Aid Station near Victoria's Secret. Youth Art Exhibit across from Starbucks.",
        'Friday: DJ Mike Barbee 6:00-8:00, Main Stage. Saturday: Jack Blocker 3:30-5:15 PM, Main Stage.')}},
    'ai': {'site_marker': 'Lululemon', 'site': _answer(
        'Art in the Square 2027', _TS, '2027-04-23T16:00:00', '2027-04-25T18:00:00',
        locations=[_loc('Main Stage', _TS, 'Stage'), _loc('Gazebo Stage', _TS, 'Stage'), _loc('Beer Tent', _TS, 'Drinks'),
                   _loc('Volunteers & Information Tent', 'near Lululemon', 'Information'),
                   _loc('First Aid Station', "near Victoria's Secret", 'First aid'),
                   _loc('Youth Art Exhibit', 'across from Starbucks', 'Art')],
        schedule=[_item('DJ Mike Barbee', '2027-04-23T06:00:00', '2027-04-23T08:00:00', 'Main Stage'),
                  _item('Jack Blocker', '2027-04-24T15:30:00', '2027-04-24T17:15:00', 'Main Stage')],
        hours=[('2027-04-23', '16:00', '22:30'), ('2027-04-24', '10:00', '22:30'), ('2027-04-25', '11:00', '18:00')],
        edition=_edition(2027))},
    'geo': [
        {'q': ['southlake town square'], 'pin': [32.9418, -97.1336]},
        {'q': ['lululemon'], 'only': 'places', 'pin': [32.9425, -97.1342]},
        {'q': ['lululemon'], 'only': 'geocode', 'pin': [32.9430, -97.1580]},  # another branch, 2.3 km west
        {'q': ['victoria'], 'only': 'places', 'pin': [32.9412, -97.1328]},
        {'q': ['victoria'], 'only': 'geocode', 'pin': [32.9400, -97.1085]},
        {'q': ['starbucks'], 'only': 'places', 'pin': [32.9421, -97.1345]},
        {'q': ['starbucks'], 'only': 'geocode', 'pin': [32.9420, -97.1515]},
        {'q': ['main stage'], 'only': 'places', 'pin': [32.9418, -97.1336]},
        {'q': ['gazebo'], 'only': 'places', 'pin': [32.9418, -97.1336]},
        {'q': ['beer tent'], 'only': 'places', 'pin': [32.9418, -97.1336]},
        {'q': ['southlake'], 'pin': [32.9465, -97.1495], 'precision': 'city'},
    ],
    'truth': {'start': '2027-04-23', 'end': '2027-04-25', 'open': '16:00', 'pin': [32.9418, -97.1336],
              'area_km': 0.8,
              'places': _places(('Main Stage', ['main stage']), ('Gazebo Stage', ['gazebo']), ('Beer Tent', ['beer']),
                                ('Information Tent', ['information']), ('First Aid', ['first aid']),
                                ('Youth Art', ['youth art'])),
              'items': [{'name': 'DJ', 'aliases': ['dj mike'], 'day': '2027-04-23', 'time': '18:00'},
                        {'name': 'Jack Blocker', 'aliases': ['jack blocker'], 'day': '2027-04-24', 'time': '15:30'}],
              'pinned': ['Main Stage', 'Gazebo', 'Information Tent', 'First Aid', 'Youth Art'],
              'times': {'DJ Mike Barbee': '18:00'}},
}

CT = 'https://www.cowtownmarathon.org'
_CT_WRMC = 'Will Rogers Memorial Center, 3401 W Lancaster Ave, Fort Worth, TX 76107'

COWTOWN = {
    'key': 'r3-cowtown',
    'prospect': {'name': 'Cowtown Marathon', 'city': 'Fort Worth', 'start': '2027-02-27', 'end': '2027-02-28',
                 'urls': [f'{CT}/'], 'summary': 'Marathon weekend starting and finishing at Will Rogers.'},
    'site': {f'{CT}/': {'body': html(
        'Cowtown Marathon', 'February 27th & 28th, 2027 at Will Rogers Memorial Center.', 'Start line: Gendy St. south '
        'of Lancaster Ave. Health & Fitness Expo in the Amon G. Carter Jr. Exhibits Hall: Friday 10 AM-6 PM, Saturday '
        '6 AM-5 PM.')}},
    'ai': {'site_marker': 'Gendy', 'site': _answer(
        'Cowtown Marathon 2027', _CT_WRMC, '2027-02-27T07:00:00', '2027-02-28T14:00:00',
        locations=[_loc('Start line', 'Gendy St. south of Lancaster Ave.', 'Start'),
                   _loc('Health & Fitness Expo', 'Amon G. Carter Jr. Exhibits Hall, 3401 W Lancaster Ave', 'Expo')],
        # The model gave the expo's days and its clock times apart (round 3: both items "Time to be confirmed").
        schedule=[_item('Expo (Friday)', '10:00', '18:00', 'Health & Fitness Expo', day='2027-02-26'),
                  _item('Expo (Saturday)', '6:00 AM', '5:00 PM', 'Health & Fitness Expo', day='2027-02-27'),
                  _item('Marathon start', '2027-02-28T07:00:00', None, 'Start line')],
        edition=_edition(2027))},
    'geo': [
        {'q': ['3401 w lancaster'], 'pin': [32.7470, -97.3680]},
        {'q': ['gendy', 'lancaster'], 'only': 'geocode', 'pin': [32.7478, -97.3660], 'precision': 'corner'},
        {'q': ['gendy'], 'only': 'geocode', 'pin': [32.7500, -97.3660], 'precision': 'street'},
        {'q': ['start line'], 'only': 'places', 'pin': [32.7513, -97.3502]},  # 1.7 km east
        FW_CITY,
    ],
    'truth': {'start': '2027-02-27', 'end': '2027-02-28', 'open': '07:00', 'pin': [32.7470, -97.3680],
              'area_km': 1.0, 'places': _places(('Start line', ['start']), ('Expo', ['expo'])),
              'items': [{'name': 'Expo Fri', 'aliases': ['expo (friday)'], 'day': '2027-02-26', 'time': '10:00'},
                        {'name': 'Expo Sat', 'aliases': ['expo (saturday)'], 'day': '2027-02-27', 'time': '06:00'},
                        {'name': 'Start', 'aliases': ['marathon start'], 'day': '2027-02-28', 'time': '07:00'}],
              'pinned': ['Start line'], 'times': {'Expo (Friday)': '10:00', 'Expo (Saturday)': '06:00'}},
}

LS = 'https://www.lonestarfilmfestival.com'

LONE_STAR = {
    'key': 'r3-lone-star',
    'prospect': {'name': 'Lone Star Film Festival', 'city': 'Fort Worth', 'start': '2027-11-04', 'end': '2027-11-07',
                 'urls': [f'{LS}/'], 'summary': 'Film festival in Fort Worth with a gala and screenings.'},
    'site': {f'{LS}/': {'body': html(
        'Lone Star Film Festival', 'Lone Star Film Festival Gala 2026 at Bowie House, 3700 Camp Bowie Blvd, Friday '
        'November 13, 2026.', '2026 gala honorees: Kara Killmer, Rob Riggle. Hotel deal at Aloft Fort Worth Downtown: '
        'the offer ended October 15, 2026.')}},
    'ai': {'site_marker': 'Bowie House', 'site': _answer(
        'Lone Star Film Festival 2026', 'Fort Worth, TX', '2026-11-12T00:00:00', '2026-11-15T00:00:00',
        locations=[_loc('Bowie House', '3700 Camp Bowie Blvd, Fort Worth, TX 76107', 'Venue',
                        description='The gala is on Friday, November 13, 2026.'),
                   _loc('Aloft Fort Worth Downtown', 'Fort Worth, TX', 'Hotel',
                        description='Hotel deal: the offer ended October 15, 2026.')],
        schedule=[_item('Lone Star Film Festival Gala 2026', None, None, 'Bowie House', day='2026-11-13')],
        edition=_edition(2026), description="The 2026 gala at Bowie House is the festival's main fundraiser.",
        context={'about': '2026 gala honorees: Kara Killmer, Rob Riggle.'})},
    'geo': [
        {'q': ['3700 camp bowie'], 'pin': [32.7505, -97.3700]},
        {'q': ['aloft'], 'only': 'places', 'pin': [32.7545, -97.3335]},
        FW_CITY,
    ],
    'truth': {'start': '2027-11-04', 'end': '2027-11-07', 'pin': [32.7490, -97.3630],
              'places': _places(('Bowie House', ['bowie house'])), 'items': [], 'pinned': ['Bowie House'],
              'text_has': ['2026 gala honorees', 'ended october 15, 2026'], 'stale': ['2027 gala honorees']},
}


# --- Sections 3 and 4: dates, date text and schedules --------------------------------------------------------------

DD = 'https://www.dentondayofthedead.com'
_DD_ADDR = 'Industrial St & Mulberry St, Denton, TX 76201'

DAY_DEAD = {
    'key': 'r3-day-dead',
    'prospect': {'name': "Denton's Day of the Dead Festival", 'city': 'Denton', 'start': '2027-10-23',
                 'end': '2027-10-24', 'urls': [f'{DD}/'], 'summary': 'Day of the Dead festival in downtown Denton.'},
    'site': {f'{DD}/': {'body': html(
        "Denton's Day of the Dead Festival", 'October 22-25, 2026 in downtown Denton. Main Stage at Industrial & '
        'Mulberry. Saturday 10/24 gates open 11 AM.', 'Thursday 10/22, 7 PM: Cirque des Morts at the Campus Theatre '
        '(private show).')}},
    'ai': {'site_marker': 'Cirque', 'site': _answer(
        "Denton's Day of the Dead Festival 2026", _DD_ADDR, '2026-10-22T19:00:00', '2026-10-25T18:00:00',
        locations=[_loc('Main Stage', _DD_ADDR, 'Stage', description='Saturday, 10/24, 11:00 AM to 9:00 PM.'),
                   _loc('Campus Theatre', '214 W Hickory St', 'Theatre')],
        schedule=[_item('Cirque des Morts', '2026-10-22T19:00:00', '2026-10-22T21:00:00', 'Campus Theatre'),
                  _item('Festival Gates Open', '2026-10-24T11:00:00', None, 'Main Stage'),
                  _item('Coffin Races', '2026-10-24T13:00:00', None, 'Main Stage'),
                  _item('Parade', '2026-10-25T12:00:00', None, None)],
        hours=[('2026-10-24', '11:00', '21:00'), ('2026-10-25', '11:00', '18:00')], edition=_edition(2026))},
    'geo': [
        {'q': ['industrial', 'mulberry'], 'only': 'geocode', 'pin': [33.2135, -97.1285], 'precision': 'corner'},
        {'q': ['214 w hickory'], 'pin': [33.2148, -97.1331]},
        {'q': ['main stage'], 'only': 'places', 'pin': [33.2500, -97.1500]},  # someone else's main stage
        DENTON_CITY,
    ],
    'truth': {'start': '2027-10-23', 'end': '2027-10-24', 'open': '11:00', 'pin': [33.2140, -97.1290],
              'area_km': 1.0, 'places': _places(('Main Stage', ['main stage']), ('Campus Theatre', ['campus'])),
              'items': [{'name': 'Gates', 'aliases': ['gates open'], 'day': '2027-10-23', 'time': '11:00'},
                        {'name': 'Coffin', 'aliases': ['coffin'], 'day': '2027-10-23', 'time': '13:00'},
                        {'name': 'Parade', 'aliases': ['parade'], 'day': '2027-10-24', 'time': '12:00'}],
              'pinned': ['Main Stage'], 'text_has': ['saturday, 11:00 am'],  # round 5: no guessed 10/23
              'stale': ['10/24', '10/23']},
}

MF = 'https://www.mayfest.org'
_MF_SCHEDULE = [_item('Opening Band', '2026-04-30T18:00:00', None, 'Main Stage'),
                _item('Second Band', '2026-04-30T19:30:00', None, 'Main Stage'),
                _item('Kids Show', '2026-05-01T17:00:00', None, 'Kids Stage'),
                _item('Headliner', '2026-05-01T19:00:00', None, 'Main Stage'),
                _item('Dance Troupe', '2026-05-02T11:00:00', None, 'Kids Stage'),
                _item('Closing Band', '2026-05-02T20:00:00', None, 'Main Stage')]

MAYFEST_RETRY = {
    'key': 'r3-mayfest-retry',
    'prospect': {'name': 'Mayfest', 'city': 'Fort Worth', 'start': '2027-04-29', 'end': '2027-05-02',
                 'urls': [f'{MF}/'], 'summary': 'Four-day family festival in Trinity Park.'},
    'site': {
        f'{MF}/': {'body': html('Mayfest', 'Mayfest 2027: April 29 - May 2, 2027 in Trinity Park, 2401 University Dr.',
                                links=[(f'{MF}/entertainment-schedule/', 'Entertainment schedule')])},
        f'{MF}/entertainment-schedule/': {'body': html(
            'Entertainment schedule', '2026 entertainment. Thursday April 30: 6:00 PM Opening Band, Main Stage; 7:30 '
            'PM Second Band, Main Stage. Friday May 1: 5:00 PM Kids Show, Kids Stage; 7:00 PM Headliner, Main Stage. '
            'Saturday May 2: 11:00 AM Dance Troupe, Kids Stage; 8:00 PM Closing Band, Main Stage.')},
    },
    'ai': {
        'site_marker': 'Trinity Park',
        'site': _answer('Mayfest 2027', 'Trinity Park, 2401 University Dr, Fort Worth, TX 76107', '2027-04-29T17:00:00',
                        '2027-05-02T22:00:00', locations=[_loc('Main Stage', 'Trinity Park', 'Stage'),
                                                          _loc('Kids Stage', 'Trinity Park', 'Stage')],
                        edition=_edition(2027)),
        'recovery': {'schedule': _MF_SCHEDULE},
    },
    'geo': [{'q': ['2401 university'], 'pin': [32.7383, -97.3591]},
            {'q': ['trinity park'], 'only': 'geocode', 'pin': [32.7390, -97.3600]}, FW_CITY],
    'truth': {'start': '2027-04-29', 'end': '2027-05-02', 'open': '17:00', 'pin': [32.7383, -97.3591],
              'places': _places(('Main Stage', ['main stage']), ('Kids Stage', ['kids stage'])),
              'items': [{'name': 'Opening', 'aliases': ['opening band'], 'day': '2027-04-29', 'time': '18:00'},
                        {'name': 'Headliner', 'aliases': ['headliner'], 'day': '2027-04-30', 'time': '19:00'},
                        {'name': 'Closing', 'aliases': ['closing band'], 'day': '2027-05-01', 'time': '20:00'}],
              'linked': {'Opening Band': 'Main Stage', 'Kids Show': 'Kids Stage'},
              'text_has': ['from the 2026 schedule']},
}

TL = 'https://thinlinefest.org'
_TL_GUIDE = f'{TL}/wp-content/uploads/2025/03/TLF-2025-Festival-Guide.pdf'
_TL_GRID = f'{TL}/wp-content/uploads/TLF24_Schedule.pdf'

THIN_LINE = {
    'key': 'r3-thin-line',
    'prospect': {'name': 'Thin Line Fest', 'city': 'Denton', 'start': '2027-03-10', 'end': '2027-03-14',
                 'urls': [f'{TL}/'], 'summary': 'Film, music and photography festival in downtown Denton.'},
    'site': {
        f'{TL}/': {'body': html('Thin Line Fest', 'March 10-14, 2027 in downtown Denton: films, music and photography at '
                                'the Campus Theatre and around the square.',
                                links=[(_TL_GUIDE, '2025 festival guide'), (_TL_GRID, 'Schedule grid')])},
        _TL_GUIDE: {'body': _pdf(81), 'type': 'application/pdf'},
        _TL_GRID: {'body': _pdf(1), 'type': 'application/pdf'},
    },
    'ai': {'site_marker': 'Campus Theatre', 'site': _answer(
        'Thin Line Fest 2027', 'Campus Theatre, 214 W Hickory St, Denton, TX 76201', '2027-03-10T00:00:00',
        '2027-03-14T00:00:00',
        locations=[_loc('Campus Theatre', '214 W Hickory St', 'Theatre'),
                   _loc('Lawn Stage', '', 'Stage', _needs='pdf:tlf24'), _loc('Beer Alley', '', 'Drinks', _needs='pdf:tlf24')],
        schedule=[_item(f'Film block {i}', None, None, 'Campus Theatre', day=f'2024-03-{13 + i}', _needs='pdf:tlf24')
                  for i in range(5)], edition=_edition(2027))},
    'geo': [{'q': ['214 w hickory'], 'pin': [33.2148, -97.1331]},
            {'q': ['lawn stage'], 'only': 'places', 'pin': [33.2005, -97.1330]}, DENTON_CITY],
    'truth': {'start': '2027-03-10', 'end': '2027-03-14', 'pin': [33.2148, -97.1331],
              'places': _places(('Campus Theatre', ['campus'])), 'items': [], 'no_items': True},
}

DJ2 = 'https://www.dentonartsandjazz.com'
_DJ_GRID = f'{DJ2}/documents/2027/DAJF-2027-Schedule-Grid.pdf'
_JAZZ_SETS = [_item(f'Jazz Stage set {i}', f'2027-09-18T{12 + i}:00:00', None, 'Jazz Stage') for i in range(6)]
_GRID_SETS = [_item(f'{stage} set {i}', f'2027-09-18T{12 + i}:30:00', None, stage, _needs='pdf:dajf-2027')
              for stage in ('Celebration Stage', 'Festival Stage') for i in range(4)]

JAZZ_RETRY = {
    'key': 'r3-jazz-retry',
    'prospect': {'name': 'Denton Arts & Jazz Festival', 'city': 'Denton', 'start': '2027-09-17', 'end': '2027-09-19',
                 'urls': [f'{DJ2}/'], 'summary': 'Free arts and jazz festival at the North Texas Fairgrounds.'},
    'previous_items': 12,
    'site': {
        f'{DJ2}/': {'body': html('Denton Arts & Jazz Festival', 'September 17-19, 2027 at the North Texas Fairgrounds, '
                                 '2217 N Carroll Blvd.', links=[(f'{DJ2}/stages/jazz-stage/', 'Jazz Stage'),
                                                                (_DJ_GRID, 'Schedule grid (all stages)')])},
        f'{DJ2}/stages/jazz-stage/': {'body': html('Jazz Stage', 'Saturday on the Jazz Stage: ' + '; '.join(
            f'{i or 12}:00 PM Jazz Stage set {i}' for i in range(6)) + '.')},
        _DJ_GRID: {'body': _pdf(2), 'type': 'application/pdf'},
    },
    'ai': {'site_marker': 'Jazz Stage set', 'site_first': _answer(
        'Denton Arts & Jazz Festival', _FG, '2027-09-17T15:00:00', '2027-09-19T21:00:00',
        locations=[_loc(n, _FG, 'Stage') for n in ('Jazz Stage', 'Celebration Stage', 'Festival Stage')],
        schedule=_JAZZ_SETS, edition=_edition(2027)),
        'site': _answer('Denton Arts & Jazz Festival', _FG, '2027-09-17T15:00:00', '2027-09-19T21:00:00',
                        locations=[_loc(n, _FG, 'Stage') for n in ('Jazz Stage', 'Celebration Stage', 'Festival Stage')],
                        schedule=_JAZZ_SETS + _GRID_SETS, edition=_edition(2027))},
    'geo': [{'q': ['2217 n carroll'], 'pin': [33.2340, -97.1410]}, DENTON_CITY],
    'truth': {'start': '2027-09-17', 'end': '2027-09-19', 'open': '15:00', 'pin': [33.2340, -97.1410],
              'places': _places(('Jazz Stage', ['jazz stage']), ('Celebration Stage', ['celebration']),
                                ('Festival Stage', ['festival stage'])),
              'items': [{'name': f'{s} {i}', 'aliases': [f'{s.lower()} set {i}'], 'day': '2027-09-18'}
                        for s in ('Jazz Stage', 'Celebration Stage', 'Festival Stage') for i in range(4)]},
}

CHRISTMAS = {
    'key': 'r3-christmas',
    'prospect': {'name': 'Grapevine Christmas Capital of Texas season', 'city': 'Grapevine',
                 'venue': 'Historic Main Street', 'start': '2027-11-22',
                 'urls': [f'{GV}/christmas-capital-of-texas/'],
                 'summary': 'Six-week Christmas season on Historic Main Street: Carol of Lights, Parade of Lights, '
                            'the North Pole Express.'},
    'refuse': GV_REFUSE,
    'ai': {'fallback': _answer(
        'Grapevine Christmas Capital of Texas', 'Historic Main Street, Grapevine, TX', '2027-11-22T00:00:00',
        '2027-11-22T23:59:00', locations=[_loc('Historic Main Street', 'Historic Main Street, Grapevine, TX')],
        schedule=[_item('Carol of Lights', None, None, None, day='2027-11-22'),
                  _item('Parade of Lights', None, None, None, day='December 2, 2027'),
                  _item('Drone show', '7 PM', None, None, day='Dec 7, 2027')])},
    'geo': [{'q': ['historic main street', 'grapevine'], 'pin': [32.9395, -97.0781]}, GRAPEVINE_CITY],
    'truth': {'start': '2027-11-22', 'end': '', 'open_end': True, 'pin': [32.9395, -97.0781],
              'places': _places(('Main Street', ['main street'])),
              'items': [{'name': 'Carol', 'aliases': ['carol'], 'day': '2027-11-22'},
                        {'name': 'Parade', 'aliases': ['parade'], 'day': '2027-12-02'},
                        {'name': 'Drone', 'aliases': ['drone'], 'day': '2027-12-07', 'time': '19:00'}],
              'unread': 'grapevinetexasusa.com'},
}

AG = 'https://artsgoggle.org'

ARTSGOGGLE_PAUSED = {
    'key': 'r3-artsgoggle-paused',
    'prospect': {'name': 'ArtsGoggle', 'city': 'Fort Worth', 'start': '2027-10-23', 'end': '2027-10-23',
                 'urls': [f'{AG}/'], 'summary': 'Free one-day art walk on Magnolia Avenue in the Near Southside.'},
    'site': {f'{AG}/': {'body': html('ArtsGoggle', 'ArtsGoggle 2026: Saturday, October 24, 2026, noon to 10 PM on '
                                     'Magnolia Ave.', 'ARTSGOGGLE WILL PAUSE IN 2027.')}},
    'ai': {'site_marker': 'Magnolia', 'site': _answer(
        'ArtsGoggle 2026', 'W Magnolia Ave, Fort Worth, TX 76104', '2026-10-24T12:00:00', '2026-10-24T22:00:00',
        hours=[('2026-10-24', '12:00', '22:00')],
        edition=_edition(2026, status='paused', evidence='ARTSGOGGLE WILL PAUSE IN 2027'),
        description='On Saturday, October 24, 2026 (noon to 10 p.m.), Magnolia Avenue closes to car traffic. '
                    'ArtsGoggle will pause in 2027.')},
    'geo': [{'q': ['magnolia ave'], 'pin': [32.7303, -97.3290], 'precision': 'street'},
            {'q': ['artsgoggle'], 'only': 'places', 'pin': [32.7303, -97.3290]}, FW_CITY],
    'truth': {'start': '2026-10-24', 'end': '2026-10-24', 'open': '12:00', 'pin': [32.7303, -97.3290],
              'places': [], 'items': [], 'stale': ['october 23, 2027', 'name:2027'],
              'text_has': ['pause in 2027']},
}

FIXTURES = [GALLERY_ALT, HARVEST_MOON, WINE_TRAIL, FOOD_WINE_CLOSED, DENTON_GROUNDS, STOCK_PINS, PEACH, ART_PINS,
            COWTOWN, LONE_STAR, DAY_DEAD, MAYFEST_RETRY, THIN_LINE, JAZZ_RETRY, CHRISTMAS, ARTSGOGGLE_PAUSED]
