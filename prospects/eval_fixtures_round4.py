"""Round-4 fixtures for `manage.py import_eval` (prospects/import_eval.py): the failures the fourth scorecard found
(handoff/event-creator/round-4*.md, Dec 4, 2026, develop ffd3708), as short stand-in pages written from the evidence
(not copies of the sites), a recorded AI answer, a gazetteer served as Google's HTTP answers (attnd/google.py runs,
with its cache, counters and quota handling) and the truth.

Section 1, pins:
- r4-thin-line-pins: the venues come with empty addresses under a "Downtown Denton, TX" event; the name search in
  the city finds each (round 4: 12 of 12 unpinned, 0 Places calls).
- r4-thin-line-quota: the same with Google's per-day SearchText quota spent (dev, Dec 4 10:53 Pacific): the job says
  the lookups were refused, not "could not geocode".
- r4-mayfest-grounds: 20 stages and gates in Trinity Park with empty addresses (round 4: 20 of 21 unpinned) and the
  2024 stage schedule behind a page URL (/2024-mayfest-oasis-riverbank-art-schedule/) read as current.
- r4-stock-complex: the Will Rogers buildings share their address's point 0.45 km from the Ariat Arena event pin
  (round 4: unpinned as a stack).
- r4-main-st-grounds: stages and food courts addressed at "Main Street Festival Grounds" under a street-level event
  pin (round 4: 9 of 12 unpinned); "Fri and Sat" / "Friday" items (12 of 19 dropped); "Learn more" links to artist
  pages read past the low-value cap; the /entertainers/ widget not named.
- r4-west-main: the prospect's details only: the one place shares the event's street address (lost its pin), the
  dead 404 URL in Links, "not named in the sources" in its text.
- r4-christmas-palace: the Palace Theatre with only the city as its address, found by name near Main Street.
- r4-lone-star-city: a city-level event pin moves to its venue, found by name 3.7 km from the centroid.
Section 2, the right event:
- r4-gallery-subject / r4-harvest-subject: another site's page names the event with this edition's date but is about
  a gallery's show and an art association (round 4: both passed the mention test): turned down from the landing page
  alone, nothing of them reaches the event.
- r4-food-wine-alt: fwfwf.org closes the connection; the festival's other site, listed by Google, is about it.
- r4-grapefest-refused: the search for another page is refused by Google's quota: said up front.
Section 3, dates:
- r4-red-steagall: the 2026 schedule PDF in /wp-content/uploads/2025/07/ (named 9.3.26) skipped as 2025's; the start
  at 00:00, not the first item.
- r4-day-dead: the start at 00:00, not the 11:00 gates.
"""

from prospects.eval_fixtures import _answer, _edition, _item, _loc, html
from prospects.eval_fixtures_round3 import FW_CITY, GRAPEVINE_CITY, _pdf, _places

DENTON_CITY = {'q': ['denton'], 'pin': [33.2070, -97.1330], 'precision': 'city'}

# --- Section 1: pins ------------------------------------------------------------------------------------------------

TL = 'https://thinlinefest.org'
_TL_VENUES = (('Campus Theatre', [33.2146, -97.1316]), ('Rubber Gloves Rehearsal Studios', [33.2116, -97.1286]),
              ('Harvest House', [33.2128, -97.1295]), ("Steve's Wine Bar", [33.2142, -97.1327]),
              ("Dan's Silverleaf", [33.2120, -97.1281]))


def _thin_line(key, refuse=None):
    fx = {
        'key': key,
        'prospect': {'name': 'Thin Line Fest', 'city': 'Denton', 'start': '2027-03-10', 'end': '2027-03-14',
                     'urls': [f'{TL}/'], 'summary': 'Film, music and photography festival in downtown Denton.'},
        'site': {f'{TL}/': {'body': html(
            'Thin Line Fest 2027', 'March 10-14, 2027 in downtown Denton. Free with registration.',
            'Venues: ' + ', '.join(n for n, _ in _TL_VENUES) + '.')}},
        'ai': {'site_marker': 'Rubber Gloves', 'site': _answer(
            'Thin Line Fest 2027', 'Downtown Denton, TX', '2027-03-10T00:00:00', '2027-03-14T00:00:00',
            locations=[_loc(n, '', 'Venue') for n, _ in _TL_VENUES], edition=_edition(2027))},
        'geo': [*({'q': [n.lower()], 'only': 'places', 'pin': pin} for n, pin in _TL_VENUES),
                {'q': ['downtown denton'], 'pin': [33.2148, -97.1331], 'precision': 'city'}, DENTON_CITY],
        'truth': {'start': '2027-03-10', 'end': '2027-03-14', 'pin': [33.2146, -97.1316], 'area_km': 1.5,
                  'places': _places(*((n, [n.lower().split("'")[0]]) for n, _ in _TL_VENUES)), 'items': [],
                  'pinned': [n for n, _ in _TL_VENUES]},
    }
    if refuse:
        fx['geo_refuse'] = refuse
        fx['truth'] = {**fx['truth'], 'pinned': [], 'job_says': ['Google refused', 'not because nothing was found']}
    return fx


THIN_LINE_PINS = _thin_line('r4-thin-line-pins')
THIN_LINE_QUOTA = _thin_line('r4-thin-line-quota', {'places_text': 'day'})

MF = 'https://www.mayfest.org'
_MF_PLACES = ('Oasis Stage', 'Riverbank Stage', 'Art Stage', "Children's Area", 'Carnival Midway', 'North Gate',
              'Leisure Time Stage')

MAYFEST_GROUNDS = {
    'key': 'r4-mayfest-grounds',
    'prospect': {'name': 'Mayfest', 'city': 'Fort Worth', 'start': '2027-04-29', 'end': '2027-05-02',
                 'urls': [f'{MF}/'], 'summary': 'Four-day family festival in Trinity Park.'},
    'site': {
        f'{MF}/': {'body': html(
            'Mayfest 2027', 'April 29 - May 2, 2027 in Trinity Park, 2401 University Dr, Fort Worth.',
            'Stages: Oasis, Riverbank, Art and Leisure Time. Children\'s Area, Carnival Midway, North Gate.',
            links=[(f'{MF}/2024-mayfest-oasis-riverbank-art-schedule/', 'Stage schedule')])},
        f'{MF}/2024-mayfest-oasis-riverbank-art-schedule/': {'body': _pdf(2), 'type': 'application/pdf'},
    },
    'ai': {'site_marker': 'Leisure Time', 'site': _answer(
        'Mayfest 2027', 'Trinity Park, 2401 University Dr, Fort Worth, TX 76107', '2027-04-29T15:30:00',
        '2027-05-02T19:00:00', locations=[_loc(n, '', 'Stage') for n in _MF_PLACES],
        schedule=[_item('Oasis Stage opener', '2024-05-02T16:00:00', None, 'Oasis Stage', _needs='pdf:2024-mayfest'),
                  _item('Riverbank band', '2024-05-03T18:00:00', None, 'Riverbank Stage',
                        _needs='pdf:2024-mayfest')], edition=_edition(2027))},
    'geo': [{'q': ['2401 university'], 'pin': [32.7383, -97.3591]}, FW_CITY],
    'truth': {'start': '2027-04-29', 'end': '2027-05-02', 'open': '15:30', 'pin': [32.7383, -97.3591],
              'places': _places(*((n, [n.lower().split("'")[0]]) for n in _MF_PLACES)), 'items': [],
              'no_items': True, 'pinned': list(_MF_PLACES)},
}

SS = 'https://www.fwssr.com'
_WRMC_BUILDINGS = ('Will Rogers Coliseum', 'Will Rogers Auditorium', 'Carter Exhibits Hall', 'Carnival Midway')

STOCK_COMPLEX = {
    'key': 'r4-stock-complex',
    'prospect': {'name': 'Fort Worth Stock Show & Rodeo', 'city': 'Fort Worth', 'start': '2027-01-15',
                 'end': '2027-02-06', 'urls': [f'{SS}/'], 'summary': 'Livestock shows and rodeo at Will Rogers.'},
    'site': {f'{SS}/': {'body': html(
        'Fort Worth Stock Show & Rodeo', 'January 15 - February 6, 2027 at Will Rogers Memorial Center and Ariat '
        'Arena, 1911 Montgomery Street.', 'Will Rogers Coliseum, Will Rogers Auditorium, Carter Exhibits Hall and the '
        'Carnival Midway are on the Will Rogers grounds.')}},
    'ai': {'site_marker': 'Carter Exhibits', 'site': _answer(
        '2027 Fort Worth Stock Show & Rodeo', 'Will Rogers Memorial Center and Ariat Arena, 1911 Montgomery Street',
        '2027-01-15T08:00:00', '2027-02-06T22:30:00',
        locations=[_loc('Ariat Arena', '1911 Montgomery St, Fort Worth, TX 76107')]
        + [_loc(n, 'Will Rogers Memorial Center, Fort Worth, TX') for n in _WRMC_BUILDINGS], edition=_edition(2027))},
    'geo': [{'q': ['1911 montgomery'], 'pin': [32.7410, -97.3690]},
            {'q': ['will rogers memorial center'], 'only': 'geocode', 'pin': [32.7450, -97.3671]}, FW_CITY],
    'truth': {'start': '2027-01-15', 'end': '2027-02-06', 'open': '08:00', 'pin': [32.7470, -97.3680],
              'area_km': 1.0, 'stack_max': 5, 'items': [],
              'places': _places(('Ariat Arena', ['ariat']), *((n, [n.lower()]) for n in _WRMC_BUILDINGS)),
              'pinned': list(_WRMC_BUILDINGS)},
}

MS = 'https://www.mainstreetartsfest.org'
_GROUNDS = 'Main Street Festival Grounds, Downtown Fort Worth, TX'
_MS_LOW = ('jury', 'festival-team', 'going-green', 'band-application', 'key-dates', 'invitation-instructions')

MAIN_ST_GROUNDS = {
    'key': 'r4-main-st-grounds',
    'prospect': {'name': 'MAIN ST. Fort Worth Arts Festival', 'city': 'Fort Worth', 'start': '2027-04-15',
                 'end': '2027-04-18', 'urls': [f'{MS}/'], 'summary': 'Four-day arts festival on Main Street.'},
    'site': {
        f'{MS}/': {'body': html(
            'MAIN ST. Fort Worth Arts Festival', 'April 15-18, 2027 on Main Street between 2nd and 8th Streets, '
            'Downtown Fort Worth.', 'Thomas J. Henry Stage and the North Food Court on the festival grounds. Festival '
            'Store at 5th and Main. FWISD STEM at 1st and Main. Studio 80 Pirate Ship DJ Friday and Saturday 8-10 PM. '
            'Moo Brothers Friday 4-7 PM.',
            links=[(f'{MS}/entertainers/', 'Entertainers')] + [(f'{MS}/{p}/', 'Learn more') for p in _MS_LOW])},
        f'{MS}/entertainers/': {'body': '<html><head><title>Entertainers</title></head><body><main><h1>Entertainers'
                                        '</h1><p>Meet the musicians, dancers and street performers who bring the '
                                        'festival to life on four stages along Main Street. Check back for the '
                                        'full lineup.</p><div class="elfsight-app-1234"></div><script src="https://'
                                        'static.elfsight.com/platform/platform.js"></script></main></body></html>'},
        **{f'{MS}/{p}/': {'body': html(p.replace('-', ' ').title(), 'For artists and staff: forms and deadlines.')}
           for p in _MS_LOW},
    },
    'ai': {'site_marker': 'Pirate Ship', 'site': _answer(
        'MAIN ST. Fort Worth Arts Festival 2027', 'Main Street between 2nd and 8th Streets, Downtown Fort Worth, TX '
        '76102', '2027-04-15T10:00:00', '2027-04-18T20:00:00',
        locations=[_loc('Main Street Festival Grounds', _GROUNDS, 'Venue'),
                   _loc('Thomas J. Henry Stage', _GROUNDS, 'Stage'), _loc('North Food Court', _GROUNDS, 'Food'),
                   _loc('Festival Store', '5th St & Main St', 'Shop'), _loc('FWISD STEM', '1st St & Main St', 'Kids'),
                   _loc('Fort Worth Central Station', 'Jones St & 9th St', 'Transit')],
        schedule=[_item('Studio 80 Pirate Ship DJ', '20:00', '22:00', 'Thomas J. Henry Stage', day='Fri and Sat'),
                  _item('Moo Brothers', '16:00', '19:00', 'Thomas J. Henry Stage', day='Friday')],
        edition=_edition(2027))},
    'geo': [{'q': ['main street between'], 'only': 'geocode', 'pin': [32.7540, -97.3315], 'precision': 'street'},
            {'q': ['5th st', 'main st'], 'only': 'geocode', 'pin': [32.7539, -97.3308], 'precision': 'corner'},
            {'q': ['1st st', 'main st'], 'only': 'geocode', 'pin': [32.7564, -97.3325], 'precision': 'corner'},
            {'q': ['jones st', '9th st'], 'only': 'geocode', 'pin': [32.7525, -97.3268], 'precision': 'corner'},
            FW_CITY],
    'truth': {'start': '2027-04-15', 'end': '2027-04-18', 'open': '10:00', 'pin': [32.7553, -97.3316],
              'area_km': 1.5,
              'places': _places(('Festival Grounds', ['festival grounds']), ('Henry Stage', ['henry stage']),
                                ('North Food Court', ['food court']), ('Festival Store', ['festival store']),
                                ('STEM', ['stem']), ('Central Station', ['central station'])),
              'items': [{'name': 'Pirate Ship', 'aliases': ['pirate ship'], 'day': '2027-04-16', 'time': '20:00'},
                        {'name': 'Pirate Ship', 'aliases': ['pirate ship'], 'day': '2027-04-17', 'time': '20:00'},
                        {'name': 'Moo Brothers', 'aliases': ['moo brothers'], 'day': '2027-04-16', 'time': '16:00'}],
              'pinned': ['Henry Stage', 'North Food Court', 'Festival Grounds'], 'not_read': ['/entertainers/'],
              'max_fetches': 10},
}

WM_URL = 'https://createarlington.com/west-main-arts-festival/'

WEST_MAIN = {
    'key': 'r4-west-main',
    'prospect': {'name': 'West Main Arts Festival', 'city': 'Arlington', 'start': '2027-09-18', 'end': '2027-09-18',
                 'urls': [WM_URL], 'summary': 'One-day arts festival on West Main Street in downtown Arlington: 70+ '
                                              'artist booths and three stages.'},
    'site': {WM_URL: {'status': 404, 'body': ''}},
    'ai': {'fallback': _answer(
        'West Main Arts Festival', 'West Main St, downtown Arlington, Arlington', '2027-09-18T00:00:00',
        '2027-09-18T00:00:00',
        locations=[_loc('West Main Street', 'West Main St, downtown Arlington, Arlington', 'Venue',
                        description='Artist booths line the street. Individual stage and booth locations are not '
                                    'named in the sources.', website=WM_URL)],
        context={'links': [{'title': 'Event website', 'url': WM_URL}]})},
    'geo': [{'q': ['west main st'], 'only': 'geocode', 'pin': [32.7369, -97.1085], 'precision': 'street'},
            {'q': ['arlington'], 'pin': [32.7357, -97.1081], 'precision': 'city'}],
    'truth': {'start': '2027-09-18', 'end': '2027-09-18', 'pin': [32.7369, -97.1085],
              'places': _places(('West Main Street', ['west main'])), 'items': [], 'pinned': ['West Main Street'],
              'text_lacks': ['createarlington.com/west-main', 'in the sources'],
              'unread': 'createarlington.com', 'first_step': 'Couldn’t read createarlington.com'},
}

GV = 'https://www.grapevinetexasusa.com'
GV_REFUSE = {'www.grapevinetexasusa.com': 'all', 'grapevinetexasusa.com': 'all'}

CHRISTMAS_PALACE = {
    'key': 'r4-christmas-palace',
    'prospect': {'name': 'Christmas Capital of Texas', 'city': 'Grapevine', 'venue': 'Historic Main Street',
                 'start': '2027-11-22', 'urls': [f'{GV}/christmas-capital-of-texas/'],
                 'summary': 'Grapevine\'s holiday season on Historic Main Street and at the Palace Theatre.'},
    'refuse': GV_REFUSE,
    'site': {},
    'ai': {'fallback': _answer(
        'Christmas Capital of Texas', 'Historic Main Street, Grapevine, Texas', '2027-11-22T00:00:00', None,
        locations=[_loc('Historic Main Street', 'Historic Main Street, Grapevine, Texas'),
                   _loc('Palace Theatre', 'Grapevine, Texas', 'Theatre')])},
    'geo': [{'q': ['historic main street', 'grapevine'], 'only': 'geocode', 'pin': [32.9395, -97.0781],
             'precision': 'street'},
            {'q': ['palace theatre'], 'only': 'places', 'pin': [32.9373, -97.0780]}, GRAPEVINE_CITY],
    'truth': {'start': '2027-11-22', 'end': '', 'open_end': True, 'pin': [32.9395, -97.0781],
              'places': _places(('Historic Main Street', ['main street']), ('Palace Theatre', ['palace'])),
              'items': [], 'pinned': ['Palace Theatre'], 'unread': 'grapevinetexasusa.com'},
}

LS = 'https://www.lonestarfilmfestival.com'

LONE_STAR_CITY = {
    'key': 'r4-lone-star-city',
    'prospect': {'name': 'Lone Star Film Festival', 'city': 'Fort Worth', 'start': '2027-11-04', 'end': '2027-11-07',
                 'urls': [f'{LS}/'], 'summary': 'Film festival in Fort Worth with a gala at the Bowie House.'},
    'site': {f'{LS}/': {'body': html(
        'Lone Star Film Festival', 'The 2026 festival ran November 5-8, 2026 in Fort Worth.',
        'The Lone Star Film Society Gala at the Bowie House.')}},
    'ai': {'site_marker': 'Society Gala', 'site': _answer(
        'Lone Star Film Festival', 'Fort Worth, TX', '2026-11-05T00:00:00', '2026-11-08T00:00:00',
        locations=[_loc('Bowie House', 'Fort Worth, TX', 'Venue')], edition=_edition(2026))},
    'geo': [{'q': ['bowie house'], 'only': 'places', 'pin': [32.7497, -97.3712]}, FW_CITY],
    'truth': {'start': '2027-11-04', 'end': '2027-11-07', 'pin': [32.7494, -97.3627],
              'places': _places(('Bowie House', ['bowie house'])), 'items': [], 'pinned': ['Bowie House']},
}

# --- Section 2: the right event -------------------------------------------------------------------------------------

FWA = 'http://www.fortworksart.com'

GALLERY_SUBJECT = {
    'key': 'r4-gallery-subject',
    'prospect': {'name': 'Fort Worth Gallery Night', 'city': 'Fort Worth', 'start': '2027-04-03', 'end': '2027-04-03',
                 'urls': ['https://fwada.com/gallerynight/'],
                 'summary': 'Spring open house of Fort Worth galleries and museums, noon to 9 PM, free.'},
    'refuse': {'fwada.com': 'all', 'www.fwada.com': 'all'},
    'site': {
        f'{FWA}/': {'body': html(
            'Fort Works Art | Exhibitions', 'Kate Simon: 50 Years of Punk. Open late for Fort Worth Gallery Night, '
            'Saturday April 3, 2027, noon to 9 PM.', 'Fort Works Art, 2100 Montgomery St. Tuesday to Saturday, 11-5.',
            links=[(f'{FWA}/faq', 'FAQ'), (f'{FWA}/artists', 'Artists')])},
        f'{FWA}/faq': {'body': html('FAQ', 'Parking off Montgomery.')},
        f'{FWA}/artists': {'body': html('Artists', 'Kate Simon.')},
    },
    'ai': {
        'alt': [{'marker': 'Kate Simon', 'answer': _answer(
            'Kate Simon: 50 Years of Punk', 'Fort Works Art, 2100 Montgomery St, Fort Worth, TX', '2026-04-05T17:00:00',
            None, locations=[_loc('Fort Works Art', '2100 Montgomery St', 'Gallery')], edition=_edition(2026))}],
        'fallback': _answer('Fort Worth Gallery Night', 'Fort Worth Cultural District, Fort Worth, TX',
                            '2027-04-03T12:00:00', '2027-04-03T21:00:00'),
    },
    'geo': [
        {'q': ['fort worth gallery night'], 'only': 'places', 'pin': [32.7384, -97.3703], 'website': f'{FWA}/'},
        {'q': ['2100 montgomery'], 'pin': [32.7384, -97.3703]},
        {'q': ['cultural district', 'fort worth'], 'pin': [32.7490, -97.3650]}, FW_CITY,
    ],
    'truth': {'start': '2027-04-03', 'end': '2027-04-03', 'open': '12:00', 'pin': [32.7490, -97.3650], 'places': [],
              'items': [], 'name': 'Gallery Night', 'unread': 'fortworksart.com (it isn’t about',
              'text_lacks': ['kate simon', 'fort works'], 'max_fetches': 8},
}

GRANBURY_CITY = {'q': ['granbury'], 'pin': [32.4485, -97.7867], 'precision': 'city'}

HARVEST_SUBJECT = {
    'key': 'r4-harvest-subject',
    'prospect': {'name': 'Harvest Moon Festival of the Arts', 'city': 'Granbury', 'venue': 'Historic Granbury Square',
                 'start': '2027-10-23', 'end': '2027-10-24',
                 'urls': ['https://www.visitgranbury.com/blog/post/harvest-moon-festival-of-the-arts/'],
                 'summary': 'Juried arts festival on the Historic Granbury Square in late October.'},
    'refuse': {'www.visitgranbury.com': 'all', 'visitgranbury.com': 'all'},
    'site': {
        'https://granburyart.org/': {'body': html(
            'Lake Granbury Art Association', "'Tis the Season for Art: Shanley House Gallery Holiday Sale, December "
            '4-6, 2026. Members also show at the Harvest Moon Festival of the Arts, October 23-24, 2027.',
            'Shanley House Gallery, 224A North Travis, Granbury. LGAA monthly meeting with demo, Mondays 6 PM.',
            links=[('https://granburyart.org/about/', 'About'), ('https://granburyart.org/location/', 'Location')])},
        'https://granburyart.org/about/': {'body': html('About LGAA', 'Founded May 1972.')},
        'https://granburyart.org/location/': {'body': html('Location', 'Shanley House.')},
    },
    'ai': {
        'alt': [{'marker': 'Shanley House', 'answer': _answer(
            "'Tis the Season for Art", '224A North Travis, Granbury, TX', '2026-12-04T10:00:00', '2026-12-06T20:00:00',
            locations=[_loc('Shanley House Gallery', '224A North Travis', 'Gallery')],
            schedule=[_item('LGAA Monthly Meeting with Demo', '2026-11-30T18:00:00', None, 'Shanley House Gallery')],
            edition=_edition(2026))}],
        'fallback': _answer('Harvest Moon Festival of the Arts', 'Historic Granbury Square, Granbury, TX',
                            '2027-10-23T00:00:00', '2027-10-24T00:00:00',
                            locations=[_loc('Historic Granbury Square', 'Historic Granbury Square, Granbury, TX')]),
    },
    'geo': [
        {'q': ['harvest moon festival of the arts'], 'only': 'places', 'pin': [32.4448, -97.7890],
         'website': 'https://granburyart.org/'},
        {'q': ['historic granbury square'], 'only': 'geocode', 'pin': [32.4421, -97.7943]},
        {'q': ['224a north travis'], 'pin': [32.4448, -97.7890]}, GRANBURY_CITY,
    ],
    'truth': {'start': '2027-10-23', 'end': '2027-10-24', 'pin': [32.4420, -97.7942],
              'places': _places(('Historic Granbury Square', ['granbury square'])), 'items': [],
              'name': 'Harvest Moon', 'unread': 'granburyart.org (it isn’t about', 'no_items': True,
              'text_lacks': ['shanley', 'lgaa'], 'max_fetches': 9},
}

FWFW = 'https://fwfoodandwinefestival.com'

FOOD_WINE_ALT = {
    'key': 'r4-food-wine-alt',
    'prospect': {'name': 'Fort Worth Food + Wine Festival', 'city': 'Fort Worth', 'start': '2027-04-08',
                 'end': '2027-04-11', 'urls': ['https://fwfwf.org/'],
                 'summary': 'Four nights of ticketed food and wine events in Fort Worth.'},
    'refuse': {'fwfwf.org': 'closed', 'www.fwfwf.org': 'closed'},
    'site': {f'{FWFW}/': {'body': html(
        'Fort Worth Food + Wine Festival', 'April 8-11, 2027. The Main Event: Saturday April 10, 2027, 7-10 PM at '
        'Heart of the Ranch at Clearfork, 5000 Clearfork Main St.', '21+ only. Tickets online.')}},
    'ai': {
        'alt': [{'marker': 'Heart of the Ranch', 'answer': _answer(
            'Fort Worth Food + Wine Festival', 'Heart of the Ranch at Clearfork, 5000 Clearfork Main St, Fort Worth, '
            'TX', '2027-04-08T19:00:00', '2027-04-11T22:00:00',
            locations=[_loc('Heart of the Ranch at Clearfork', '5000 Clearfork Main St', 'Venue')],
            schedule=[_item('The Main Event', '2027-04-10T19:00:00', '2027-04-10T22:00:00',
                            'Heart of the Ranch at Clearfork')], edition=_edition(2027))}],
        'fallback': _answer('Fort Worth Food + Wine Festival', 'Fort Worth, TX', '2027-04-08T00:00:00',
                            '2027-04-11T00:00:00'),
    },
    'geo': [{'q': ['fort worth food + wine'], 'only': 'places', 'pin': [32.7070, -97.3948], 'website': f'{FWFW}/'},
            {'q': ['5000 clearfork'], 'pin': [32.6950, -97.3995]}, FW_CITY],
    'truth': {'start': '2027-04-08', 'end': '2027-04-11', 'pin': [32.6950, -97.3995],
              'places': _places(('Heart of the Ranch', ['heart of the ranch'])),
              'items': [{'name': 'The Main Event', 'aliases': ['main event'], 'day': '2027-04-10', 'time': '19:00'}],
              'name': 'Food + Wine', 'unread': 'built from fwfoodandwinefestival.com'},
}

GRAPEFEST_REFUSED = {
    'key': 'r4-grapefest-refused',
    'prospect': {'name': 'GrapeFest', 'city': 'Grapevine', 'venue': 'Historic Main Street', 'start': '2027-09-16',
                 'end': '2027-09-19', 'urls': [f'{GV}/grapefest/'], 'summary': 'Wine festival on Main Street.'},
    'refuse': GV_REFUSE,
    'geo_refuse': {'places_text': 'day'},
    'site': {},
    'ai': {'fallback': _answer('GrapeFest', 'Historic Main Street, Grapevine, TX', '2027-09-16T00:00:00',
                               '2027-09-19T00:00:00')},
    'geo': [{'q': ['historic main street', 'grapevine'], 'only': 'geocode', 'pin': [32.9395, -97.0781]},
            GRAPEVINE_CITY],
    'truth': {'start': '2027-09-16', 'end': '2027-09-19', 'pin': [32.9395, -97.0781], 'places': [], 'items': [],
              'name': 'GrapeFest', 'unread': 'Google refused the search',
              'first_step': 'Couldn’t read grapevinetexasusa.com'},
}

# --- Section 3: dates -----------------------------------------------------------------------------------------------

RS = 'https://www.redsteagallcowboygathering.com'
_RS_PDF = f'{RS}/wp-content/uploads/2025/07/Tentative-RSCG-Schedule-9.3.26.pdf'

RED_STEAGALL = {
    'key': 'r4-red-steagall',
    'prospect': {'name': 'Red Steagall Cowboy Gathering', 'city': 'Fort Worth', 'start': '2027-10-22',
                 'end': '2027-10-24', 'urls': [f'{RS}/'], 'summary': 'Cowboy poetry, chuck wagons and western swing.'},
    'site': {
        f'{RS}/': {'body': html(
            'Red Steagall Cowboy Gathering', 'October 22-24, 2027 at the Fort Worth Stockyards.',
            links=[(_RS_PDF, 'Tentative Schedule')], wp=True)},
        _RS_PDF: {'body': _pdf(2), 'type': 'application/pdf'},
    },
    'ai': {'site_marker': 'Fort Worth Stockyards', 'site': _answer(
        'Red Steagall Cowboy Gathering', 'Fort Worth Stockyards, Fort Worth, TX', '2027-10-22T00:00:00',
        '2027-10-24T00:00:00', locations=[_loc('Cowtown Coliseum', '121 E Exchange Ave, Fort Worth, TX')],
        schedule=[_item('Chuck Wagon Camps open', '2026-10-23T12:00:00', None, 'Cowtown Coliseum',
                        _needs='pdf:tentative-rscg'),
                  _item('Western Swing Dance', '2026-10-23T21:30:00', '2026-10-24T00:00:00', 'Cowtown Coliseum',
                        _needs='pdf:tentative-rscg')],
        edition=_edition(2026, '2027-10-22', '2027-10-24', 'announced', 'October 22-24, 2027'))},
    'geo': [{'q': ['121 e exchange'], 'pin': [32.7891, -97.3480]},
            {'q': ['fort worth stockyards'], 'only': 'geocode', 'pin': [32.7893, -97.3470]}, FW_CITY],
    'truth': {'start': '2027-10-22', 'end': '2027-10-24', 'open': '12:00', 'pin': [32.7891, -97.3480],
              'places': _places(('Cowtown Coliseum', ['coliseum'])),
              'items': [{'name': 'Chuck Wagon', 'aliases': ['chuck wagon'], 'day': '2027-10-22', 'time': '12:00'},
                        {'name': 'Western Swing', 'aliases': ['western swing'], 'day': '2027-10-22', 'time': '21:30'}]},
}

DD = 'https://www.dentondayofthedead.com'

DAY_DEAD = {
    'key': 'r4-day-dead',
    'prospect': {'name': "Denton's Day of the Dead Festival", 'city': 'Denton', 'start': '2027-10-23',
                 'end': '2027-10-24', 'urls': [f'{DD}/'], 'summary': 'Parade, coffin races and a festival downtown.'},
    'site': {f'{DD}/': {'body': html(
        "Denton's Day of the Dead Festival", 'Saturday October 24 and Sunday October 25, 2026 at Industrial & '
        'Mulberry.', 'Gates open at 11 AM. Twilight Parade at 6 PM.')}},
    'ai': {'site_marker': 'Twilight Parade', 'site': _answer(
        "Denton's Day of the Dead Festival 2026", 'Industrial St & Mulberry St, Denton, TX', '2026-10-24T00:00:00',
        '2026-10-25T00:00:00', locations=[_loc('Main Stage', 'Industrial St & Mulberry St', 'Stage')],
        schedule=[_item('Gates open', '2026-10-24T11:00:00', None, 'Main Stage'),
                  _item('Twilight Parade', '2026-10-24T18:00:00', None, None)], edition=_edition(2026))},
    'geo': [{'q': ['industrial', 'mulberry'], 'only': 'geocode', 'pin': [33.2135, -97.1285], 'precision': 'corner'},
            DENTON_CITY],
    'truth': {'start': '2027-10-23', 'end': '2027-10-24', 'open': '11:00', 'pin': [33.2140, -97.1290],
              'places': _places(('Main Stage', ['main stage'])),
              'items': [{'name': 'Gates', 'aliases': ['gates'], 'day': '2027-10-23', 'time': '11:00'},
                        {'name': 'Parade', 'aliases': ['parade'], 'day': '2027-10-23', 'time': '18:00'}]},
}

FIXTURES = [THIN_LINE_PINS, THIN_LINE_QUOTA, MAYFEST_GROUNDS, STOCK_COMPLEX, MAIN_ST_GROUNDS, WEST_MAIN,
            CHRISTMAS_PALACE, LONE_STAR_CITY, GALLERY_SUBJECT, HARVEST_SUBJECT, FOOD_WINE_ALT, GRAPEFEST_REFUSED,
            RED_STEAGALL, DAY_DEAD]
