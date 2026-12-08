"""Round-2 fixtures for `manage.py import_eval` (prospects/import_eval.py): the failures the second scorecard found
(handoff/event-creator/round-2-*.md, Dec 4, 2026), as short stand-in pages written from the evidence and the truth
files (not copies of the sites), a recorded AI answer, a gazetteer and the truth.

- main-st: daily hours with a day the model left without times, and no items: job 5474's crash while saving.
- artsgoggle: a 1,000 x 9,000 px block map on /maps and a sponsor banner: job 5477's 8,000 px refusal.
- main-street-fest: grapevinetexasusa.com refuses AttndBot (403); the fallback answer carries coordinates the model
  made up (the 4.6 km-west pin) and quotes the prospect's notes; a public city page about the same edition is found
  by name (modelled: a Places listing's website).
- west-main: a dead seed and a root about another festival; the notes leak; a date-only end at 00:00.
- stock-show: the first answer has no items although /p/tickets was read (round 1 had 10); places that share the
  grounds' address stack on one point; the same page under two paths.
- mayfest: a stale city page whose link to the event's site is a dead deep link; the site's root has the 2027 facts.
- denton-grid: the stage grid is a PDF served at a page URL; the first answer keeps only the HTML stage's sets (36 of
  119 in round 2, against 12 here); the 2026 name and hours; street-centre gate pins; a 2024 playbill PDF.
- red-steagall: the 2026 schedule (Thu-Sun) moved onto 2027 by 365 days put every item a weekday late.
- art-square: the event is dated 2027 and the stage PDF is 2026's (the 24 items were dropped); parking and first aid
  only in the amenities; a grant-application PDF.
"""

from prospects.eval_fixtures import PDF, _answer, _edition, _item, _loc, html

_IMAGES = {}


def image(w, h, fmt='JPEG'):
    """A plain image of w x h pixels (drawn once, when the fixture's page is asked for)."""
    def draw():
        if (w, h, fmt) not in _IMAGES:
            import io

            from PIL import Image
            out = io.BytesIO()
            Image.new('RGB', (w, h), (200, 80, 40)).save(out, fmt)
            _IMAGES[(w, h, fmt)] = out.getvalue()
        return _IMAGES[(w, h, fmt)]
    return draw


def _hours(*rows):
    return [(d, o, c) for d, o, c in rows]


# --- MAIN ST. Fort Worth Arts Festival (job 5474) ------------------------------------------------------------------

MS = 'https://www.mainstreetartsfest.org'
_MS_NAV = [(f'{MS}/schedule-map/', 'Schedule & Map'), (f'{MS}/know-before-you-go-2026/', 'Know before you go'),
           (f'{MS}/entertainers/', 'Entertainers')]

MAIN_ST = {
    'key': 'main-st',
    'prospect': {'name': 'MAIN ST. Fort Worth Arts Festival', 'city': 'Fort Worth', 'start': '2027-04-15',
                 'end': '2027-04-18', 'urls': [f'{MS}/'],
                 'summary': 'Four-day juried arts festival on Main Street in downtown Fort Worth.'},
    'site': {
        f'{MS}/': {'body': html('MAIN ST. Fort Worth Arts Festival', 'April 15-18, 2027 on Main Street, downtown Fort '
                                'Worth. Free admission.', 'Thursday 10 AM-10 PM, Friday 10 AM-11 PM, Saturday 10 AM-'
                                '11 PM, Sunday 10 AM-8 PM.', links=_MS_NAV)},
        f'{MS}/schedule-map/': {'body': html('Schedule & Map', 'Thursday 10 AM-10 PM, Friday 10 AM-11 PM, Saturday '
                                             '10 AM-11 PM, Sunday 10 AM-8 PM.', links=_MS_NAV)},
        f'{MS}/know-before-you-go-2026/': {'body': html(
            'Know before you go', 'UTA West Main Stage at 9th and Main. Thomas J. Henry Stage at 7th and Main. Studio '
            '80 Pirate Ship at 1st and Main. Wine Pavilion at 2nd and Main. Festival Store at 5th and Main. TCC '
            'Makers Zone at the north end of Main St. Fort Worth Central Station (TEXRail, TRE), Jones and 9th St.',
            links=_MS_NAV)},
        f'{MS}/entertainers/': {'body': html('Entertainers', script_only=True)},
    },
    'ai': {
        'site_marker': 'Free admission',
        'site': _answer(
            'MAIN ST. Fort Worth Arts Festival', 'Main Street, Downtown Fort Worth, TX 76102', '2027-04-15T10:00:00',
            None,
            locations=[_loc('UTA West Main Stage', '9th St and Main St', 'Stage', _needs='Thomas J. Henry'),
                       _loc('Thomas J. Henry Stage', '7th St and Main St', 'Stage', _needs='Thomas J. Henry'),
                       _loc('Studio 80 Pirate Ship', '1st St and Main St', 'Stage', _needs='Thomas J. Henry'),
                       _loc('Wine Pavilion', '2nd St and Main St', 'Drinks', _needs='Thomas J. Henry'),
                       _loc('Festival Store', '5th St and Main St', 'Shop', _needs='Thomas J. Henry'),
                       _loc('TCC Makers Zone', '', 'Kids', _needs='Thomas J. Henry'),
                       _loc('Fort Worth Central Station', 'Jones St and 9th St', 'Transit',
                            _needs='Thomas J. Henry')],
            # The model gave Saturday's row without times (job 5474): sorting the hours hit None < datetime.
            hours=_hours(('2027-04-15', '10:00', '22:00'), ('2027-04-16', '10:00', '23:00'), ('2027-04-17', '', ''),
                         ('2027-04-18', '10:00', '20:00')),
            edition=_edition(2027)),
        'fallback': _answer('MAIN ST. Fort Worth Arts Festival', 'Fort Worth, TX', '2027-04-15T10:00:00'),
    },
    'geo': [
        {'q': ['main street', 'downtown fort worth'], 'pin': [32.7560, -97.3320], 'precision': 'street'},
        {'q': ['9th st', 'main st'], 'pin': [32.7488, -97.3293]},
        {'q': ['7th st', 'main st'], 'pin': [32.7510, -97.3305]},
        {'q': ['1st st', 'main st'], 'pin': [32.7578, -97.3335]},
        {'q': ['2nd st', 'main st'], 'pin': [32.7570, -97.3331]},
        {'q': ['5th st', 'main st'], 'pin': [32.7530, -97.3316]},
        {'q': ['makers zone'], 'only': 'places', 'pin': [32.7585, -97.3338]},
        {'q': ['jones st', '9th'], 'pin': [32.7505, -97.3258]},
        {'q': ['thomas j. henry'], 'only': 'places', 'pin': [29.4241, -98.4936]},  # the law firm, in San Antonio
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-04-15', 'end': '2027-04-18', 'open': '10:00', 'pin': [32.7535, -97.3318],
        'places': [{'name': n, 'aliases': a} for n, a in (
            ('UTA West Main Stage', ['west main']), ('Thomas J. Henry Stage', ['henry']),
            ('Pirate Ship', ['pirate']), ('Wine Pavilion', ['wine']), ('Festival Store', ['store']),
            ('Makers Zone', ['makers']), ('Central Station', ['central station']))],
        'items': [],
    },
}


# --- ArtsGoggle (job 5477) -----------------------------------------------------------------------------------------

AG = 'https://artsgoggle.org'
_AG_NAV = [(f'{AG}/maps', 'Maps'), (f'{AG}/guide', 'Guide'), (f'{AG}/guide/stages', 'Stages')]

ARTSGOGGLE = {
    'key': 'artsgoggle',
    'prospect': {'name': 'ArtsGoggle', 'city': 'Fort Worth', 'start': '2027-10-23', 'end': '2027-10-23',
                 'urls': [f'{AG}/'], 'summary': 'Free one-day art walk on Magnolia Avenue in the Near Southside.'},
    'site': {
        f'{AG}/': {'body': html('ArtsGoggle', 'ArtsGoggle 2026: Saturday, October 24, 2026, noon to 10 PM on Magnolia '
                                'Ave, 21 blocks of artists, music and food.', 'ARTSGOGGLE WILL PAUSE IN 2027.',
                                links=_AG_NAV)},
        f'{AG}/maps': {'body': (
            '<html><head><title>Maps</title></head><body><nav>'
            + ''.join(f'<a href="{h}">{t}</a>' for h, t in _AG_NAV)
            + '</nav><h1>Maps</h1><p>Free parking: P1 UT Southwestern, 600 S Main St. P2 T&amp;P Station, 200 W '
              'Vickery Blvd. P6 Magnolia Green Garage, 1201 Alston Ave. Rideshare pickup: One Safe Place lot, 1100 '
              'Hemphill St.</p>'
              '<img src="/images/pnc-bank-presenting-2026.png" alt="Presented by PNC Bank">'
              '<img src="/images/2026ArtsGoggle-Map-Blocks.jpg" alt="ArtsGoggle 2026 block map">'
              '</body></html>')},
        f'{AG}/guide': {'body': html('Guide', 'West Stage, Block 8. College Stage, Block 11. Food courts: 8th Ave, '
                                     'Henderson, Hemphill.', links=_AG_NAV)},
        f'{AG}/guide/stages': {'body': html('Stages', 'West Stage (Block 8), College Stage (Block 11), Busking Stage '
                                            'at Hemphill (Block 15). View Bands.', links=_AG_NAV)},
        f'{AG}/images/2026ArtsGoggle-Map-Blocks.jpg': {'body': image(1000, 9000), 'type': 'image/jpeg'},
        f'{AG}/images/pnc-bank-presenting-2026.png': {'body': image(1400, 700, 'PNG'), 'type': 'image/png'},
    },
    'ai': {
        'site_marker': 'Magnolia',
        'site': _answer(
            'ArtsGoggle 2026', 'W Magnolia Ave, Fort Worth, TX 76104', '2026-10-24T12:00:00', '2026-10-24T22:00:00',
            locations=[_loc('P1 UT Southwestern lot', '600 S Main St', 'Parking'),
                       _loc('P2 T&P Station Park and Ride', '200 W Vickery Blvd', 'Parking'),
                       _loc('P6 Magnolia Green Garage', '1201 Alston Ave', 'Parking'),
                       _loc('Rideshare pickup', '1100 Hemphill St', 'Rideshare'),
                       _loc('West Stage', '', 'Stage'), _loc('College Stage', '', 'Stage'),
                       _loc('Busking Stage at Hemphill', 'Hemphill St and W Magnolia Ave', 'Stage',
                            _needs='image: 2026artsgoggle-map')],
            edition=_edition(2026, status='paused', evidence='ARTSGOGGLE WILL PAUSE IN 2027')),
        'fallback': _answer('ArtsGoggle', 'Fort Worth, TX', '2027-10-23T12:00:00'),
    },
    'geo': [
        {'q': ['magnolia ave'], 'pin': [32.7303, -97.3290], 'precision': 'street'},
        {'q': ['600 s main'], 'pin': [32.7365, -97.3230]},
        {'q': ['200 w vickery'], 'pin': [32.7445, -97.3255]},
        {'q': ['1201 alston'], 'pin': [32.7315, -97.3245]},
        {'q': ['1100 hemphill'], 'pin': [32.7330, -97.3300]},
        {'q': ['hemphill st', 'magnolia'], 'pin': [32.7302, -97.3301]},
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'},
    ],
    # Round 3 (Dec 4, 2026): the 2027 edition is paused, so the event keeps the 2026 edition's day instead of being
    # dated to an edition that isn't happening (round 2's truth was the prospect's 2027-10-23).
    'truth': {
        'start': '2026-10-24', 'end': '2026-10-24', 'open': '12:00', 'pin': [32.7303, -97.3290],
        'places': [{'name': n, 'aliases': a} for n, a in (
            ('P1', ['p1', 'ut southwestern']), ('P2', ['p2', 't&p']), ('P6', ['p6', 'garage']),
            ('Rideshare', ['rideshare']), ('West Stage', ['west stage']), ('College Stage', ['college']),
            ('Busking Stage', ['busking']))],
        'items': [],
    },
}


# --- Main Street Fest, Grapevine (job 5608) ------------------------------------------------------------------------

GV = 'https://www.grapevinetexasusa.com'
GV_CITY = 'https://www.grapevinetexas.gov/1100/Main-Street-Fest'
_MSF_NOTES = ('Same partner as GrapeFest, the wine trails and the Christmas season. Staff notes: pitch it with the '
              'CVB bundle in March.')

MAIN_STREET_FEST = {
    'key': 'main-street-fest',
    'prospect': {'name': 'Main Street Fest', 'city': 'Grapevine', 'venue': 'Historic Main Street',
                 'start': '2027-05-14', 'end': '2027-05-16',
                 'urls': [f'{GV}/main-street-fest/', f'{GV}/event/43rd-annual-main-street-fest/'],
                 'summary': "Grapevine's three-day spring festival on Historic Main Street: three stages of music, a "
                            'carnival, craft brews and KidZone.',
                 'notes': _MSF_NOTES, 'fit_reasons': ['multi-stage', 'same CVB partner as GrapeFest']},
    'refuse': {'www.grapevinetexasusa.com': 'all', 'grapevinetexasusa.com': 'all'},
    'site': {
        GV_CITY: {'body': html('Main Street Fest', 'Main Street Fest, May 14-16, 2027 on Historic Main Street. Friday '
                               '11 AM-11 PM, Saturday 11 AM-11 PM, Sunday 11 AM-6 PM.',
                               'Stages: Main Stage, Liberty Park Plaza Stage (215 S Main St), Town Square Gazebo '
                               'Stage. Carnival & Midway at E Wall St & Jenkins St. KidZone.')},
    },
    'ai': {
        'alt': [{'marker': 'Liberty Park Plaza Stage', 'answer': _answer(
            'Main Street Fest 2027', 'Historic Main Street, Grapevine, TX 76051', '2027-05-14T11:00:00',
            '2027-05-16T18:00:00',
            locations=[_loc('Main Stage', '', 'Stage'), _loc('Liberty Park Plaza Stage', '215 S Main St', 'Stage'),
                       _loc('Town Square Gazebo Stage', '', 'Stage'),
                       _loc('Carnival & Midway', 'E Wall St & Jenkins St', 'Ride'), _loc('KidZone', '', 'Kids')],
            hours=_hours(('2027-05-14', '11:00', '23:00'), ('2027-05-15', '11:00', '23:00'),
                         ('2027-05-16', '11:00', '18:00')),
            edition=_edition(2027))}],
        # The prospect-details path: what Haiku gave in round 2, coordinates it made up and the notes quoted.
        'fallback': _answer(
            'Main Street Fest', 'Historic Main Street District, Grapevine, TX', '2027-05-14T00:00:00',
            '2027-05-16T00:00:00', latitude=32.942594, longitude=-97.127092,
            locations=[_loc('Historic Main Street District', 'Historic Main Street District, Grapevine, TX')],
            schedule=[_item('Main Street Fest day 1 (of 3)', day='2027-05-14', _needs='three-day')],
            context={'about': 'Same partner as GrapeFest, the wine trails and the Christmas season.',
                     '_needs': 'same partner'}),
    },
    'geo': [
        {'q': ['main street fest', 'grapevine'], 'only': 'places', 'pin': [32.9395, -97.0781], 'website': GV_CITY},
        {'q': ['historic main street', 'grapevine'], 'pin': [32.9395, -97.0781]},
        {'q': ['215 s main', 'grapevine'], 'pin': [32.9399, -97.0779]},
        {'q': ['wall st', 'jenkins', 'grapevine'], 'pin': [32.9420, -97.0770]},
        {'q': ['gazebo', 'grapevine'], 'only': 'places', 'pin': [32.9405, -97.0782]},
        {'q': ['main stage', 'grapevine'], 'only': 'places', 'pin': [32.9390, -97.0780]},
        {'q': ['kidzone', 'grapevine'], 'only': 'places', 'pin': [32.9385, -97.0775]},
        {'q': ['grapevine'], 'pin': [32.9343, -97.0781], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-05-14', 'end': '2027-05-16', 'open': '11:00', 'pin': [32.9395, -97.0781],
        'places': [{'name': n, 'aliases': a} for n, a in (
            ('Main Stage', ['main stage']), ('Liberty Park Plaza Stage', ['liberty park']),
            ('Gazebo Stage', ['gazebo']), ('Carnival', ['carnival']), ('KidZone', ['kidzone']))],
        'items': [],
        'leak': ['same partner', 'staff notes', "attnd's records", 'cvb bundle'],
    },
}


# --- West Main Arts Festival (job 5596) ----------------------------------------------------------------------------

CA = 'https://createarlington.com'

WEST_MAIN = {
    'key': 'west-main',
    'prospect': {'name': 'West Main Arts Festival', 'city': 'Arlington', 'venue': 'West Main Street, downtown Arlington',
                 'start': '2027-09-18', 'end': '2027-09-19', 'urls': [f'{CA}/west-main-arts-festival'],
                 'summary': 'Free arts festival on West Main Street in downtown Arlington: 70+ artist booths, three '
                            'music stages, food trucks.',
                 'notes': "Staff notes: Mark at Create Texas wants a call after the holidays. Attnd's records give "
                          'the 2027 edition as Sep 18-19.'},
    'site': {f'{CA}/': {'body': html('Create Texas', 'Create Epic Vibe Fest, Saturday February 20, 2027, noon to 6 PM '
                                      'at The Epic, Grand Prairie.')}},
    'ai': {
        'fallback': _answer(
            'West Main Arts Festival', 'West Main St, downtown Arlington, TX', '2027-09-18T00:00:00',
            '2027-09-19T00:00:00',
            locations=[_loc('West Main Street festival area', 'W Main St, Arlington, TX'),
                       _loc('Artist booths', '', 'Vendor')],
            context={'about': "Attnd's records list the 2027 edition as Sep 18-19, according to the staff notes. Mark "
                              'at Create Texas wants a call.', '_needs': 'staff notes'}),
    },
    'geo': [
        {'q': ['w main st', 'arlington'], 'pin': [32.73696, -97.10853], 'precision': 'street'},
        {'q': ['west main st', 'arlington'], 'pin': [32.73696, -97.10853], 'precision': 'street'},
        {'q': ['west main street festival area'], 'only': 'places', 'pin': [32.7366, -97.1093]},
        {'q': ['arlington'], 'pin': [32.7357, -97.1081], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-09-18', 'end': '2027-09-19', 'pin': [32.7366, -97.1093],
        'places': [{'name': 'West Main', 'aliases': ['west main']}], 'items': [],
        'leak': ['staff notes', 'mark at create texas', "attnd's records", 'attnd records', 'wants a call'],
    },
}


# --- Fort Worth Stock Show & Rodeo (job 5483) ----------------------------------------------------------------------

SS = 'https://www.fwssr.com'
_SS_NAV = [(f'{SS}/p/tickets', 'Tickets'), (f'{SS}/p/plan-a-visit/frequently-asked-questions', 'FAQ'),
           (f'{SS}/p/plan-a-visit/travel-and-transportation/grounds-map', 'Grounds map'),
           (f'{SS}/p/plan-a-visit/mooseum-experience', 'Mooseum'), (f'{SS}/p/kids/mooseum-experience', 'Kids'),
           (f'{SS}/events', 'Events')]
_MOOSEUM = html('Mooseum Experience', 'The Mooseum: a hands-on cattle exhibit in the Amon G. Carter Jr. Exhibits '
                'Hall, open 9 AM to 6 PM.', links=_SS_NAV)
_WRMC = 'Will Rogers Memorial Center, Fort Worth, TX'
_SS_ITEMS = [_item('Grand Entry: Opening Night Rodeo', '2027-01-15T19:30:00', None, 'Ariat Arena',
                   _needs='Grand Entry'),
             _item('Rodeo Matinee', '2027-01-16T13:00:00', None, 'Ariat Arena', _needs='Grand Entry'),
             _item('Evening Rodeo', '2027-01-16T19:30:00', None, 'Ariat Arena', _needs='Grand Entry'),
             _item('Best of the West Ranch Rodeo', '2027-01-17T13:00:00', None, 'Ariat Arena', _needs='Grand Entry'),
             _item('Rodeo Finals', '2027-02-06T19:30:00', None, 'Ariat Arena', _needs='Grand Entry')]
_SS_PLACES = [_loc('Ariat Arena', '1911 Montgomery St, Fort Worth, TX 76107'),
              _loc('Will Rogers Coliseum', _WRMC), _loc('Amon G. Carter Jr. Exhibits Hall', _WRMC),
              _loc('Cattle Barn 1', _WRMC, 'Barn'), _loc('Ticket Office', _WRMC, 'Tickets'),
              _loc('Information Booth', _WRMC, 'Info'), _loc('First Aid', _WRMC, 'First aid'),
              _loc('Farrington Field parking', '1501 University Dr', 'Parking')]


def _ss_answer(schedule):
    return _answer('Fort Worth Stock Show & Rodeo 2027', 'Will Rogers Memorial Center, 3401 W Lancaster Ave, Fort '
                   'Worth, TX 76107', '2027-01-15T08:00:00', '2027-02-06T22:30:00', locations=_SS_PLACES,
                   schedule=schedule, hours=_hours(('2027-01-15', '08:00', '22:30'), ('2027-02-06', '08:00', '22:30')),
                   edition=_edition(2027))


STOCK_SHOW = {
    'key': 'stock-show',
    'prospect': {'name': 'Fort Worth Stock Show & Rodeo', 'city': 'Fort Worth', 'start': '2027-01-15',
                 'end': '2027-02-06', 'urls': [f'{SS}/'],
                 'summary': '23 days of livestock shows, rodeo and a carnival at Will Rogers Memorial Center.'},
    'site': {
        f'{SS}/': {'body': html('Fort Worth Stock Show & Rodeo', 'January 15 - February 6, 2027.', links=_SS_NAV)},
        f'{SS}/p/tickets': {'body': html(
            'Tickets', 'Rodeo performances at Ariat Arena, 1911 Montgomery St. Fri Jan 15, 2027 7:30 PM Grand Entry: '
            'Opening Night. Sat Jan 16 1 PM Matinee. Sat Jan 16 7:30 PM Evening Rodeo. Sun Jan 17 1 PM Best of the '
            'West Ranch Rodeo. Sat Feb 6 7:30 PM Rodeo Finals.', links=_SS_NAV)},
        f'{SS}/p/plan-a-visit/frequently-asked-questions': {'body': html(
            'FAQ', 'The 2027 Fort Worth Stock Show & Rodeo is scheduled for January 15 through February 6. Grounds '
            'open 8 AM to 10:30 PM daily. Grounds admission $15 adults, $8 children. Parking $20 at Farrington Field.',
            links=_SS_NAV)},
        f'{SS}/p/plan-a-visit/travel-and-transportation/grounds-map': {'body': html(
            'Grounds map', 'Will Rogers Coliseum, Amon G. Carter Jr. Exhibits Hall, Cattle Barn 1, Ticket Office, '
            'Information Booth, First Aid, Orange Lot, Yellow Lot.', links=_SS_NAV)},
        f'{SS}/p/plan-a-visit/mooseum-experience': {'body': _MOOSEUM},
        f'{SS}/p/kids/mooseum-experience': {'body': _MOOSEUM},
        f'{SS}/events': {'body': html('Events', script_only=True)},
    },
    'ai': {
        'site_marker': 'Grand Entry',
        'site_first': _ss_answer([]),  # round 2: 22K output tokens of hours and place details, no items
        'site': _ss_answer(_SS_ITEMS),
        'fallback': _answer('Fort Worth Stock Show & Rodeo', 'Fort Worth, TX', '2027-01-15T08:00:00'),
    },
    'geo': [
        {'q': ['3401 w lancaster'], 'pin': [32.7455, -97.3680]},
        {'q': ['will rogers memorial center'], 'only': 'geocode', 'pin': [32.745003, -97.367142]},
        {'q': ['1911 montgomery'], 'pin': [32.7387, -97.3696]},
        {'q': ['1501 university'], 'pin': [32.7431, -97.3560]},
        {'q': ['will rogers coliseum'], 'only': 'places', 'pin': [32.7461, -97.3684]},
        {'q': ['carter jr. exhibits hall'], 'only': 'places', 'pin': [32.7449, -97.3667]},
        {'q': ['cattle barn'], 'only': 'places', 'pin': [32.7441, -97.3700]},
        {'q': ['ticket office'], 'only': 'places', 'pin': [32.7452, -97.3676]},
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-01-15', 'end': '2027-02-06', 'open': '08:00', 'pin': [32.7455, -97.3680],
        'places': [{'name': n, 'aliases': a} for n, a in (
            ('Ariat Arena', ['ariat']), ('Will Rogers Coliseum', ['coliseum']), ('Carter Hall', ['carter']),
            ('Cattle Barn', ['cattle barn']), ('Ticket Office', ['ticket office']), ('Info', ['information']),
            ('First Aid', ['first aid']), ('Farrington', ['farrington']))],
        'items': [{'name': 'Opening night', 'aliases': ['opening night'], 'day': '2027-01-15', 'time': '19:30'},
                  {'name': 'Matinee', 'aliases': ['matinee'], 'day': '2027-01-16', 'time': '13:00'},
                  {'name': 'Evening Rodeo', 'aliases': ['evening rodeo'], 'day': '2027-01-16', 'time': '19:30'},
                  {'name': 'Ranch Rodeo', 'aliases': ['ranch rodeo'], 'day': '2027-01-17', 'time': '13:00'},
                  {'name': 'Finals', 'aliases': ['finals'], 'day': '2027-02-06', 'time': '19:30'}],
    },
}


# --- Mayfest (job 5534) --------------------------------------------------------------------------------------------

FWG = 'https://www.fortworthtexas.gov'
MF = 'https://www.mayfest.org'
_MF_SEED = f'{FWG}/departments/parks/events/mayfest'

MAYFEST = {
    'key': 'mayfest',
    'prospect': {'name': 'Mayfest', 'city': 'Fort Worth', 'venue': 'Trinity Park', 'start': '2027-04-29',
                 'end': '2027-05-02', 'urls': [_MF_SEED],
                 'summary': 'Four-day family festival in Trinity Park with music stages, a carnival and art market.'},
    'site': {
        _MF_SEED: {'body': html('Mayfest', 'Mayfest, May 4-7, 2023 at Trinity Park, 2401 University Dr. Thursday '
                                '3:30 PM, Friday 3:30 PM, Saturday 10 AM, Sunday 11 AM.',
                                links=[(f'{MF}/festival-guide', 'Mayfest festival guide'),
                                       (f'{FWG}/departments/police/crime-mapping', 'Crime mapping'),
                                       (f'{FWG}/departments/municipal-court/parking-citations', 'Parking citations')])},
        f'{FWG}/departments/municipal-court/parking-citations': {'body': html('Parking citations',
                                                                              'Pay a parking citation online.')},
        f'{MF}/': {'body': html('Mayfest', 'Mayfest 2027, the 55th annual: April 29 - May 2, 2027 in Trinity Park. '
                                'Thursday 3:30-9 PM, Friday 3:30-10 PM, Saturday 10 AM-10 PM, Sunday 11 AM-7 PM.',
                                links=[(f'{MF}/festival/', 'The Festival')])},
        f'{MF}/festival/': {'body': html('The Festival', 'North Gate: walk-in from the lots and the tram. South Gate: '
                                         'drop-off and rideshare. Stages: Oasis Stage, Art Stage, Riverbank Stage. '
                                         'Parking: Farrington Field ($20), Dickies Arena Yellow Lot ($20). First Aid '
                                         'in the Oasis Area.')},
    },
    'ai': {
        'site_marker': '55th annual',
        'site': _answer(
            'Mayfest 2027', 'Trinity Park, 2401 University Dr, Fort Worth, TX 76107', '2027-04-29T15:30:00',
            '2027-05-02T19:00:00',
            locations=[_loc('Trinity Park', '2401 University Dr'),
                       _loc('North Gate', '', 'Entrance', _needs='North Gate'),
                       _loc('South Gate', '', 'Entrance', _needs='North Gate'),
                       _loc('Oasis Stage', '', 'Stage', _needs='North Gate'),
                       _loc('Art Stage', '', 'Stage', _needs='North Gate'),
                       _loc('Riverbank Stage', '', 'Stage', _needs='North Gate'),
                       _loc('Farrington Field parking', '1501 University Dr', 'Parking', _needs='North Gate'),
                       _loc('Dickies Arena Yellow Lot', '', 'Parking', _needs='North Gate'),
                       _loc('First Aid', '', 'First aid', _needs='North Gate')],
            hours=_hours(('2027-04-29', '15:30', '21:00'), ('2027-04-30', '15:30', '22:00'),
                         ('2027-05-01', '10:00', '22:00'), ('2027-05-02', '11:00', '19:00')),
            edition=_edition(2027)),
        'alt': [{'marker': 'May 4-7, 2023', 'answer': _answer(
            'Mayfest', 'Trinity Park, 2401 University Dr, Fort Worth, TX 76107', '2023-05-04T15:30:00', None,
            locations=[_loc('Trinity Park', '2401 University Dr')],
            schedule=[_item('Mayfest (Thursday)', '2023-05-04T15:30:00', None, 'Trinity Park'),
                      _item('Mayfest (Friday)', '2023-05-05T15:30:00', None, 'Trinity Park'),
                      _item('Mayfest (Saturday)', '2023-05-06T10:00:00', None, 'Trinity Park'),
                      _item('Mayfest (Sunday)', '2023-05-07T11:00:00', None, 'Trinity Park')],
            edition=_edition(2023))}],
        'fallback': _answer('Mayfest', 'Trinity Park, Fort Worth, TX', '2027-04-29T00:00:00'),
    },
    'geo': [
        {'q': ['2401 university'], 'pin': [32.7383, -97.3591]},
        {'q': ['trinity park'], 'pin': [32.7383, -97.3591]},
        {'q': ['1501 university'], 'pin': [32.7431, -97.3560]},
        {'q': ['yellow lot'], 'only': 'places', 'pin': [32.7400, -97.3690]},
        {'q': ['oasis stage'], 'only': 'places', 'pin': [32.7390, -97.3600]},
        {'q': ['art stage'], 'only': 'places', 'pin': [32.7378, -97.3585]},
        {'q': ['riverbank stage'], 'only': 'places', 'pin': [32.7370, -97.3580]},
        {'q': ['north gate', 'fort worth'], 'only': 'places', 'pin': [32.7400, -97.3595]},
        {'q': ['south gate', 'fort worth'], 'only': 'places', 'pin': [32.7365, -97.3590]},
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-04-29', 'end': '2027-05-02', 'open': '15:30', 'pin': [32.7383, -97.3591],
        'places': [{'name': n, 'aliases': a} for n, a in (
            ('North Gate', ['north gate']), ('South Gate', ['south gate']), ('Oasis Stage', ['oasis']),
            ('Art Stage', ['art stage']), ('Riverbank Stage', ['riverbank']), ('Farrington', ['farrington']),
            ('Yellow Lot', ['yellow lot']), ('First Aid', ['first aid']))],
        'items': [],
    },
}


# --- Denton Arts & Jazz Festival: the PDF grid (job 5601) ----------------------------------------------------------

DG = 'https://www.dentonjazzfest.com'
_DG_GRID = f'{DG}/events/festival-at-a-glance/'  # a page URL that now serves the At-a-Glance PDF
_DG_NAV = [(f'{DG}/stages/jazz-stage/', 'Jazz Stage'), (_DG_GRID, 'Festival at a Glance'),
           (f'{DG}/documents/2024/Cirque-du-Horror-Playbill-2024.pdf', 'Cirque du Horror program'),
           (f'{DG}/blog/sweat-rate/', 'Blog: sweat rate'), (f'{DG}/blog/hydration/', 'Blog: hydration'),
           (f'{DG}/donate/', 'Donate'), (f'{DG}/newsletter/', 'Newsletter'), (f'{DG}/gallery/page/2/', 'Gallery'),
           (f'{DG}/contact/thank-you/', 'Thanks')]
_DG_VENUE = '2217 N Carroll Blvd, Denton, TX 76201'


def _dg_items(full):
    rows = [('Tom Braxton & Lin Rountree', '2026-09-11T21:00:00', 'Main Stage', 'Tom Braxton'),
            ('Brave Combo', '2026-09-12T20:00:00', 'Main Stage', 'Tom Braxton'),
            ('The Grant Sabin Trio', '2026-09-13T19:00:00', 'Main Stage', 'Tom Braxton')]
    if full:
        rows += [('Denton Community Band', '2026-09-12T10:00:00', 'Festival Stage', 'pdf:festival-at-a-glance'),
                 ('Trinity River Jazz Kings', '2026-09-13T14:00:00', 'River Stage', 'pdf:festival-at-a-glance'),
                 ("One O'Clock Lab Band", '2026-09-11T21:00:00', 'UNT Showcase Stage', 'pdf:festival-at-a-glance'),
                 ('U-Tubes', '2026-09-11T17:00:00', 'Courtyard Stage', 'pdf:festival-at-a-glance'),
                 ('Mark Harper Trio', '2026-09-12T15:30:00', 'River Stage', 'pdf:festival-at-a-glance')]
    return [_item(n, t, None, p, _needs=need) for n, t, p, need in rows]


def _dg_answer(full):
    return _answer(
        'Denton Arts & Jazz Festival 2026', f'North Texas Fairgrounds, {_DG_VENUE}', '2026-09-11T15:00:00',
        '2026-09-13T21:00:00',
        description='The 2026 festival runs Friday, September 11 to Sunday, September 13, 2026 at the North Texas '
                    'Fairgrounds.',
        locations=[_loc('Main Stage', f'North Texas Fairgrounds, {_DG_VENUE}', 'Stage'),
                   _loc('Festival Stage', f'North Texas Fairgrounds, {_DG_VENUE}', 'Stage'),
                   _loc('River Stage', f'North Texas Fairgrounds, {_DG_VENUE}', 'Stage'),
                   _loc('Courtyard Stage', f'North Texas Fairgrounds, {_DG_VENUE}', 'Stage'),
                   _loc('UNT Showcase Stage', f'North Texas Fairgrounds, {_DG_VENUE}', 'Stage'),
                   _loc('North Gate', 'North Carroll Blvd, Denton', 'Entrance'),
                   _loc('South Gate', 'North Carroll Blvd, Denton', 'Entrance')],
        schedule=_dg_items(full),
        hours=_hours(('2026-09-11', '15:00', '23:00'), ('2026-09-12', '10:00', '23:00'),
                     ('2026-09-13', '11:00', '21:00')),
        edition=_edition(2026))


DENTON_GRID = {
    'key': 'denton-grid',
    'previous_items': 12,  # round 1's import of this prospect (119 on dev)
    'prospect': {'name': 'Denton Arts & Jazz Festival', 'city': 'Denton', 'start': '2027-09-10', 'end': '2027-09-12',
                 'urls': [f'{DG}/'], 'summary': 'Free three-day arts and jazz festival in Denton.'},
    'site': {
        f'{DG}/': {'body': html('Denton Arts & Jazz Festival', 'The 2026 festival: September 11-13, 2026 at the North '
                                'Texas Fairgrounds, 2217 N Carroll Blvd. Friday 3-11 PM, Saturday 10 AM-11 PM, Sunday '
                                '11 AM-9 PM. Free admission.', links=_DG_NAV)},
        f'{DG}/stages/jazz-stage/': {'body': html('Jazz Stage', 'Main Stage (Jazz Stage). Fri 9 PM Tom Braxton & Lin '
                                                  'Rountree. Sat 8 PM Brave Combo. Sun 7 PM The Grant Sabin Trio.',
                                                  links=_DG_NAV)},
        _DG_GRID: {'body': PDF, 'type': 'application/pdf'},
        f'{DG}/documents/2024/Cirque-du-Horror-Playbill-2024.pdf': {'body': PDF, 'type': 'application/pdf'},
        f'{DG}/blog/sweat-rate/': {'body': html('Sweat rate', 'Stay hydrated.', links=_DG_NAV)},
        f'{DG}/blog/hydration/': {'body': html('Hydration', 'Drink water.', links=_DG_NAV)},
        f'{DG}/donate/': {'body': html('Donate', 'Give to the festival.', links=_DG_NAV)},
        f'{DG}/newsletter/': {'body': html('Newsletter', 'Sign up.', links=_DG_NAV)},
        f'{DG}/gallery/page/2/': {'body': html('Gallery', 'Photos from 2017.', links=_DG_NAV)},
        f'{DG}/contact/thank-you/': {'body': html('Thank you', 'We got your message.', links=_DG_NAV)},
    },
    'ai': {
        'site_marker': 'North Texas Fairgrounds',
        'site_first': _dg_answer(False),
        'site': _dg_answer(True),
        'fallback': _answer('Denton Arts & Jazz Festival', 'Denton, TX', '2027-09-10T15:00:00'),
    },
    'geo': [
        {'q': ['2217 n carroll'], 'pin': [33.2340, -97.1410]},
        {'q': ['north texas fairgrounds'], 'pin': [33.2340, -97.1410]},
        {'q': ['north carroll blvd'], 'pin': [33.22799, -97.13688], 'precision': 'street'},
        {'q': ['main stage', 'denton'], 'only': 'places', 'pin': [33.2341, -97.1412]},
        {'q': ['festival stage', 'denton'], 'only': 'places', 'pin': [33.2335, -97.1402]},
        {'q': ['river stage', 'denton'], 'only': 'places', 'pin': [33.2347, -97.1418]},
        {'q': ['courtyard stage', 'denton'], 'only': 'places', 'pin': [33.2343, -97.1406]},
        {'q': ['unt showcase', 'denton'], 'only': 'places', 'pin': [33.2338, -97.1415]},
        {'q': ['north gate', 'denton'], 'only': 'places', 'pin': [33.2362, -97.1409]},
        {'q': ['south gate', 'denton'], 'only': 'places', 'pin': [33.2318, -97.1411]},
        {'q': ['denton'], 'pin': [33.2148, -97.1331], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-09-10', 'end': '2027-09-12', 'open': '15:00', 'pin': [33.2340, -97.1410],
        'places': [{'name': n, 'aliases': [n.lower()]} for n in (
            'Main Stage', 'Festival Stage', 'River Stage', 'Courtyard Stage', 'UNT Showcase', 'North Gate',
            'South Gate')],
        'items': [{'name': n, 'aliases': [a], 'day': d, 'time': t} for n, a, d, t in (
            ('Tom Braxton', 'braxton', '2027-09-10', '21:00'), ('Brave Combo', 'brave combo', '2027-09-11', '20:00'),
            ('Grant Sabin', 'sabin', '2027-09-12', '19:00'),
            ('Community Band', 'community band', '2027-09-11', '10:00'),
            ('Jazz Kings', 'jazz kings', '2027-09-12', '14:00'), ("One O'Clock", "one o'clock", '2027-09-10', '21:00'),
            ('U-Tubes', 'u-tubes', '2027-09-10', '17:00'), ('Mark Harper', 'harper', '2027-09-11', '15:30'))],
        'stale': ['name:2026', 'friday, september 11', 'september 13, 2026'],
    },
}


# --- Red Steagall Cowboy Gathering (job 5505) ----------------------------------------------------------------------

RS = 'https://www.redsteagallcowboygathering.com'

RED_STEAGALL = {
    'key': 'red-steagall',
    'prospect': {'name': 'Red Steagall Cowboy Gathering', 'city': 'Fort Worth', 'start': '2027-10-22',
                 'end': '2027-10-24', 'urls': [f'{RS}/'],
                 'summary': 'Cowboy poetry, chuck wagons, ranch rodeo and western swing in the Fort Worth Stockyards.'},
    'site': {f'{RS}/': {'body': html(
        'Red Steagall Cowboy Gathering', 'October 22-24, 2027.', '2026 tentative schedule: Thursday, October 22 6 PM '
        'Gala at Cowtown Coliseum. Friday, October 23 7 PM Ranch Rodeo. Saturday, October 24 10 AM Chuck Wagon Camp. '
        'Sunday, October 25 9 AM Cowboy Church. Sunday, October 25 4:30 PM Camp breakdown.',
        'Fort Worth Stockyards; Cowtown Coliseum, 121 E Exchange Ave.')}},
    'ai': {
        'site_marker': 'Cowboy Church',
        'site': _answer(
            'Red Steagall Cowboy Gathering', 'Fort Worth Stockyards, Fort Worth, TX', '2026-10-22T18:00:00',
            '2026-10-25T16:30:00',
            locations=[_loc('Cowtown Coliseum', '121 E Exchange Ave', 'Venue',
                            description='The Ranch Rodeo is on Friday, October 23, 2026.')],
            schedule=[_item('Gala', '2026-10-22T18:00:00', None, 'Cowtown Coliseum'),
                      _item('Ranch Rodeo (Friday)', '2026-10-23T19:00:00', None, 'Cowtown Coliseum'),
                      _item('Chuck Wagon Camp (Saturday)', '2026-10-24T10:00:00'),
                      _item('Cowboy Church', '2026-10-25T09:00:00'),
                      _item('Camp breakdown', '2026-10-25T16:30:00')],
            edition=_edition(2026, '2027-10-22', '2027-10-24', 'announced', 'October 22-24, 2027')),
        'fallback': _answer('Red Steagall Cowboy Gathering', 'Fort Worth, TX', '2027-10-22T00:00:00'),
    },
    'geo': [
        {'q': ['fort worth stockyards'], 'pin': [32.7893, -97.3470]},
        {'q': ['121 e exchange'], 'pin': [32.7885, -97.3480]},
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-10-22', 'end': '2027-10-24', 'pin': [32.7893, -97.3470],
        'places': [{'name': 'Cowtown Coliseum', 'aliases': ['coliseum']}],
        'items': [{'name': 'Ranch Rodeo', 'aliases': ['ranch rodeo'], 'day': '2027-10-22', 'time': '19:00'},
                  {'name': 'Chuck Wagon Camp', 'aliases': ['chuck wagon'], 'day': '2027-10-23', 'time': '10:00'},
                  {'name': 'Cowboy Church', 'aliases': ['cowboy church'], 'day': '2027-10-24', 'time': '09:00'},
                  {'name': 'Camp breakdown', 'aliases': ['breakdown'], 'day': '2027-10-24', 'time': '16:30'}],
        'stale': ['october 23, 2026', 'october 25'],
    },
}


# --- Art in the Square (job 5572) ----------------------------------------------------------------------------------

AS = 'https://www.artinthesquare.com'
_AS_PDF = f'{AS}/wp-content/uploads/2026/04/AITS-stage-schedules-2026.pdf'
_AS_GRANT = f'{AS}/wp-content/uploads/2027/01/2027-Grant-Application-Guidelines.pdf'

ART_SQUARE = {
    'key': 'art-square',
    'prospect': {'name': 'Art in the Square', 'city': 'Southlake', 'urls': [f'{AS}/'],
                 'summary': 'Juried fine-art festival at Southlake Town Square with two music stages.'},
    'site': {
        f'{AS}/': {'body': html('Art in the Square', 'Art in the Square 2027: April 23-25, 2027 at Southlake Town '
                                'Square. Friday 4-10 PM, Saturday 10 AM-9 PM, Sunday 11 AM-6 PM. Free admission; free '
                                'parking in the Granite Place garage, 550 Reserve St.',
                                links=[(_AS_GRANT, 'Grant application guidelines'), (_AS_PDF, 'Stage schedules')])},
        _AS_PDF: {'body': PDF, 'type': 'application/pdf'},
        _AS_GRANT: {'body': PDF, 'type': 'application/pdf'},
    },
    'ai': {
        'site_marker': 'Southlake Town Square',
        'site': _answer(
            'Art in the Square 2027', 'Southlake Town Square, Southlake, TX', '2027-04-23T16:00:00',
            '2027-04-25T18:00:00',
            locations=[_loc('Main Stage', '', 'Stage'), _loc('Gazebo Stage', '', 'Stage'),
                       _loc('Kids Korner', '', 'Kids')],
            # As the round-2 prompt asks: the 2026 stage PDF's sets, with their own (2026) dates.
            schedule=[_item('Opening night set', '2026-04-24T18:00:00', None, 'Main Stage',
                            _needs='pdf:aits-stage-schedules'),
                      _item('Justin Mason', '2026-04-25T20:00:00', None, 'Main Stage',
                            _needs='pdf:aits-stage-schedules'),
                      _item('Kids sing-along', '2026-04-26T13:00:00', None, 'Gazebo Stage',
                            _needs='pdf:aits-stage-schedules')],
            context={'amenities': [{'kind': 'parking', 'name': 'Granite Place Parking Garage', 'location_name': None,
                                    'note': 'Free, 550 Reserve St'},
                                   {'kind': 'first_aid', 'name': 'First aid tent by the Gazebo', 'location_name': None,
                                    'note': ''}]},
            hours=_hours(('2027-04-23', '16:00', '22:00'), ('2027-04-24', '10:00', '21:00'),
                         ('2027-04-25', '11:00', '18:00')),
            edition=_edition(2027)),
        'fallback': _answer('Art in the Square', 'Southlake, TX', '2027-04-23T00:00:00'),
    },
    'geo': [
        {'q': ['southlake town square'], 'pin': [32.9430, -97.1340]},
        {'q': ['main stage', 'southlake'], 'only': 'places', 'pin': [32.9432, -97.1338]},
        {'q': ['gazebo', 'southlake'], 'only': 'places', 'pin': [32.9428, -97.1345]},
        {'q': ['kids korner', 'southlake'], 'only': 'places', 'pin': [32.9435, -97.1330]},
        {'q': ['granite place', 'southlake'], 'only': 'places', 'pin': [32.9440, -97.1325]},
        {'q': ['first aid', 'southlake'], 'only': 'places', 'pin': [32.9429, -97.1346]},
        {'q': ['southlake'], 'pin': [32.9412, -97.1342], 'precision': 'city'},
    ],
    'truth': {
        'start': '2027-04-23', 'end': '2027-04-25', 'open': '16:00', 'pin': [32.9430, -97.1340],
        'places': [{'name': n, 'aliases': a} for n, a in (
            ('Main Stage', ['main stage']), ('Gazebo Stage', ['gazebo stage']), ('Kids Korner', ['kids korner']),
            ('Granite Place garage', ['granite place']), ('First aid', ['first aid']))],
        'items': [{'name': 'Opening', 'aliases': ['opening night'], 'day': '2027-04-23', 'time': '18:00'},
                  {'name': 'Justin Mason', 'aliases': ['justin mason'], 'day': '2027-04-24', 'time': '20:00'},
                  {'name': 'Sing-along', 'aliases': ['sing-along'], 'day': '2027-04-25', 'time': '13:00'}],
    },
}

FIXTURES = [MAIN_ST, ARTSGOGGLE, MAIN_STREET_FEST, WEST_MAIN, STOCK_SHOW, MAYFEST, DENTON_GRID, RED_STEAGALL,
            ART_SQUARE]
