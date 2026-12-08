"""Round-5 fixtures for `manage.py import_eval` (prospects/import_eval.py): two cases the owner found on dev after
round 4 (develop 068dad6, Dec 5, 2026), as short stand-in pages written from the evidence, a recorded AI answer, a
gazetteer served as Google's HTTP answers and the truth.

- r5-gallery-shuttle: Fort Worth Gallery Night (dev prospect 399, event 200) built from the prospect's details: its one
  place, "Gallery shuttle" (Shuttle), has only "Fort Worth, TX" for an address and was pinned 1.6 km off by a Places
  search for its name. It stays unpinned and no Places call is spent on it (a real venue with a city-only address is
  still searched: prospects/tests_import_round5.py).
- r5-harvest-guess: Harvest Moon Festival of the Arts (dev prospect 414, event 199): the site shows the 2026 edition
  (Oct 23-25, Friday artist load-in), the prospect guesses Oct 22-24, 2027 and nothing announces 2027. The event keeps
  the guess, marked as estimated, and no attendee text says it as fact ("usually late October", from 2026's days).
- r5-harvest-facts: the same festival from the prospect's details only, the model writing "The next edition runs
  Friday, October 22, 2027 to Sunday, October 24, 2027." into the description (dev event 199's text).
- r5-harvest-announced: the site announces the 2027 dates as its own: they read as fact, nothing is estimated.
- r5-harvest-next: the site shows 2026 and announces 2027's dates (edition.next_status announced, with a quote).
- r5-dates-unknown: no date anywhere (no prospect dates either): the event stays `dates_unknown`, nothing estimated.
"""

from prospects.eval_fixtures import _answer, _edition, _item, _loc, html
from prospects.eval_fixtures_round3 import FW_CITY, _places
from prospects.eval_fixtures_round4 import GRANBURY_CITY

# --- Fix 1: a city-only amenity gets no made-up pin ---------------------------------------------------------------

GALLERY_SHUTTLE = {
    'key': 'r5-gallery-shuttle',
    'prospect': {'name': 'Fort Worth Gallery Night', 'city': 'Fort Worth', 'start': '2027-04-03', 'end': '2027-04-03',
                 'venue': 'About 30 galleries and museums citywide, with a shuttle',
                 'urls': ['https://fwada.com/gallerynight/'],
                 'summary': 'A gallery hop held twice a year across about 30 Fort Worth galleries and museums, with a '
                            'shuttle between stops.'},
    'refuse': {'fwada.com': 'all', 'www.fwada.com': 'all'},
    'ai': {'fallback': _answer(
        'Fort Worth Gallery Night', 'Fort Worth, TX', '2027-04-03T00:00:00', '2027-04-03T00:00:00',
        locations=[_loc('Gallery shuttle', 'Fort Worth, TX', 'Shuttle',
                        description='A shuttle connects the galleries and museums taking part.')])},
    # What Google answered on dev: a business 1.6 km from the city's pin.
    'geo': [{'q': ['gallery shuttle'], 'only': 'places', 'pin': [32.7415, -97.3278]}, FW_CITY],
    'truth': {'start': '2027-04-03', 'end': '2027-04-03', 'pin': [32.7555, -97.3308],
              'places': _places(('Gallery shuttle', ['shuttle'])), 'items': [], 'unpinned': ['Gallery shuttle'],
              'no_search': ['gallery shuttle'], 'job_says': ['Left Gallery shuttle unpinned'], 'estimated': True},
}

# --- Fix 2: guessed dates never read as announced -----------------------------------------------------------------

HM = 'https://www.granburyharvestmoon.com'
_HM_ADDR = 'Historic Granbury Square, Granbury, TX'
_HM_GEO = [{'q': ['historic granbury square'], 'only': 'geocode', 'pin': [32.4421, -97.7943]}, GRANBURY_CITY]
_HM_PROSPECT = {'name': 'Harvest Moon Festival of the Arts', 'city': 'Granbury', 'venue': 'Historic Granbury Square',
                'start': '2027-10-22', 'end': '2027-10-24', 'urls': [f'{HM}/'],
                'summary': 'An annual autumn arts festival on Granbury\'s historic square.'}
_HM_TRUTH = {'start': '2027-10-22', 'end': '2027-10-24', 'pin': [32.4421, -97.7943],
             'places': _places(('Historic Granbury Square', ['granbury square'])), 'name': 'Harvest Moon'}


def _harvest(key, page, answer, truth, **extra):
    return {'key': key, 'prospect': dict(_HM_PROSPECT), 'site': {f'{HM}/': {'body': page}},
            'ai': {'site_marker': 'Granbury Square', 'site': answer}, 'geo': _HM_GEO,
            'truth': {**_HM_TRUTH, **truth}, **extra}


HARVEST_GUESS = _harvest(
    'r5-harvest-guess',
    html('Harvest Moon Festival of the Arts', 'October 23-25, 2026 on the Historic Granbury Square. Friday, October '
         '23 is artist load-in; the festival is open Saturday 10 AM-6 PM and Sunday 11 AM-5 PM.',
         'The 2026 festival ran with 90 artists.'),
    _answer('Harvest Moon Festival of the Arts', _HM_ADDR, '2026-10-23T00:00:00', '2026-10-25T17:00:00',
            locations=[_loc('Historic Granbury Square', _HM_ADDR, 'Venue',
                            description='Artists line the Historic Granbury Square October 24-25.')],
            schedule=[_item('Artists on the square', '2026-10-24T10:00:00', '2026-10-24T18:00:00',
                            'Historic Granbury Square'),
                      _item('Sunday artists', '2026-10-25T11:00:00', '2026-10-25T17:00:00', 'Historic Granbury Square')],
            edition=_edition(2026),
            description='Harvest Moon Festival of the Arts returns to the Historic Granbury Square October 23-25, 2026. '
                        'The 2026 festival ran with 90 artists.',
            context={'faq': [{'q': 'When is it?', 'a': 'Friday, October 23 is artist load-in. Open Saturday, '
                                                       'October 24, 10 AM-6 PM.'}]}),
    {'items': [{'name': 'Artists', 'aliases': ['artists on the square'], 'day': '2027-10-23', 'time': '10:00'}],
     'estimated': True, 'job_says': ['Dates not announced yet (estimated)', 'usually late October'],
     'text_has': ["2027 dates aren't announced yet; usually late october", 'saturday, 10 am-6 pm',
                  'the 2026 festival ran with 90 artists'],
     'stale': ['october 22', 'october 23', 'october 24', 'october 25', 'oct 22']})

HARVEST_FACTS = {
    'key': 'r5-harvest-facts',
    'prospect': {**_HM_PROSPECT, 'urls': ['https://www.visitgranbury.com/blog/post/harvest-moon-festival-of-the-arts/']},
    'refuse': {'www.visitgranbury.com': 'all', 'visitgranbury.com': 'all'},
    'ai': {'fallback': _answer(
        'Harvest Moon Festival of the Arts', "Granbury's historic square, Granbury, TX", None, None,
        locations=[_loc("Granbury's historic square", "Granbury's historic square, Granbury, TX", 'Venue')],
        description='An annual autumn arts festival on Granbury\'s historic square. The next edition runs Friday, '
                    'October 22, 2027 to Sunday, October 24, 2027.')},
    'geo': [{'q': ["granbury's historic square"], 'only': 'geocode', 'pin': [32.4425, -97.7870]}, GRANBURY_CITY],
    'truth': {'start': '2027-10-22', 'end': '2027-10-24', 'pin': [32.4425, -97.7870],
              'places': _places(('Historic square', ['historic square'])), 'items': [], 'name': 'Harvest Moon',
              'estimated': True, 'job_says': ['Dates not announced yet (estimated)'],
              'text_has': ["2027 dates aren't announced yet.", 'annual autumn arts festival'],
              'stale': ['october 22', 'october 24']},
}

HARVEST_ANNOUNCED = _harvest(
    'r5-harvest-announced',
    html('Harvest Moon Festival of the Arts 2027', 'October 22-24, 2027 on the Historic Granbury Square. Open Saturday '
         '10 AM-6 PM and Sunday 11 AM-5 PM.'),
    _answer('Harvest Moon Festival of the Arts 2027', _HM_ADDR, '2027-10-22T00:00:00', '2027-10-24T17:00:00',
            locations=[_loc('Historic Granbury Square', _HM_ADDR, 'Venue')],
            schedule=[_item('Artists on the square', '2027-10-23T10:00:00', '2027-10-23T18:00:00',
                            'Historic Granbury Square')],
            edition=_edition(2027), description='The 2027 festival runs October 22-24, 2027 on the square.'),
    {'items': [{'name': 'Artists', 'aliases': ['artists on the square'], 'day': '2027-10-23', 'time': '10:00'}],
     'estimated': False, 'text_has': ['october 22-24, 2027'], 'text_lacks': ["aren't announced"]})

HARVEST_NEXT = _harvest(
    'r5-harvest-next',
    html('Harvest Moon Festival of the Arts', 'October 23-25, 2026 on the Historic Granbury Square. Save the date: '
         'next year\'s festival is October 22-24, 2027.'),
    _answer('Harvest Moon Festival of the Arts', _HM_ADDR, '2026-10-23T00:00:00', '2026-10-25T17:00:00',
            locations=[_loc('Historic Granbury Square', _HM_ADDR, 'Venue')],
            edition=_edition(2026, '2027-10-22', '2027-10-24', 'announced',
                             "Save the date: next year's festival is October 22-24, 2027."),
            description='Harvest Moon Festival of the Arts fills the Historic Granbury Square October 23-25.'),
    {'items': [], 'estimated': False, 'text_has': ['october 22-24'], 'text_lacks': ["aren't announced"]})

DATES_UNKNOWN = {
    'key': 'r5-dates-unknown',
    'prospect': {**_HM_PROSPECT, 'start': None, 'end': None},
    'site': {f'{HM}/': {'body': html('Harvest Moon Festival of the Arts', 'An autumn arts festival on the Historic '
                                     'Granbury Square. Dates coming soon.')}},
    'ai': {'site_marker': 'Granbury Square', 'site': _answer(
        'Harvest Moon Festival of the Arts', _HM_ADDR, None, None,
        locations=[_loc('Historic Granbury Square', _HM_ADDR, 'Venue')])},
    'geo': _HM_GEO,
    'truth': {**_HM_TRUTH, 'start': None, 'end': None, 'dates_unknown': True, 'items': [], 'estimated': False,
              'job_says': ['The sources give no date'], 'text_lacks': ["aren't announced"]},
}

FIXTURES = [GALLERY_SHUTTLE, HARVEST_GUESS, HARVEST_FACTS, HARVEST_ANNOUNCED, HARVEST_NEXT, DATES_UNKNOWN]
