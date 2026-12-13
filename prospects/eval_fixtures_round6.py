"""Round-6 fixtures for `manage.py import_eval` (prospects/import_eval.py): Third Thursday, the bi-monthly art crawl in
Fort Worth's South Main Village (production prospect 34, event 238, Dec 13, 2026), from its real website.

The pages are thirdthursdayftw.org's own (home, venue info, artist info, read by the platform's crawler on dev on
Dec 13, 2026), saved in prospects/fixtures/third_thursday/ without scripts, styles and tracking links, as `.htm` so
the template checks that scan `*.html` leave the site's own markup alone. The site says the crawl runs
"every-other-month", 5:00pm to 8:00pm, thanks the "NOVEMBER 19, 2026 PARTICIPATING VENUES AND ARTISTS" and says
"STAY TUNED FOR 2027 SCHEDULE!". The recorded extraction is what production's model gave (its venues, their
"hosting artist …" descriptions, the parking and T&P Station amenities), with round 6's new fields.

- r6-third-thursday: the prospect has no dates. Production left the event on the past edition (off the home page)
  until a person typed in a guess; now its rhythm (every other month, the third Thursday) places the next edition on
  Thursday, January 21, 2027, marked estimated, and every attendee text says the rhythm, not "usually mid-November".
  The venues' November artists leave their descriptions and are kept labelled with the edition; the area-wide free
  parking stays unpinned and the job says why.
- r6-third-thursday-guess: the same with the prospect's hand-typed guess (production's case): the line says the
  rhythm.
- r6-third-thursday-words: the model leaves `edition.recurrence` empty (an answer before round 6): the event's name
  and description still give the rhythm.
"""

from pathlib import Path

from prospects.eval_fixtures import _answer, _edition, _item, _loc
from prospects.eval_fixtures_round3 import FW_CITY, _places

PAGES = Path(__file__).resolve().parent / 'fixtures' / 'third_thursday'
TT = 'https://thirdthursdayftw.org'


def _page(name):
    return (PAGES / name).read_text(encoding='utf-8')


SITE = {f'{TT}/': {'body': _page('home.htm')}, f'{TT}/venue-info': {'body': _page('venue-info.htm')},
        f'{TT}/artist-info': {'body': _page('artist-info.htm')}}

# Production's venues (a third of them), as its model wrote them: who each hosted on November 19, 2026 in the
# description and snippet.
_VENUES = [
    ('Our Taphouse', '1001 Bryan Ave, Fort Worth, TX', 'Enchanted Cottage', 'artist', [32.7340991, -97.3248943],
     'Our Taphouse is a participating Third Thursday venue on Bryan Ave, hosting artist Enchanted Cottage.',
     'Venue hosting artist Enchanted Cottage on Third Thursday.'),
    ('The Nobleman Hotel', '503 Bryan Ave, Fort Worth, TX 76104', 'Allyn Fincher', 'artist', [32.739009, -97.3248432],
     'The Nobleman Hotel is a Third Thursday venue on Bryan Ave hosting artist Allyn Fincher.',
     'Hotel venue hosting artist Allyn Fincher.'),
    ('Gallery 440', '440 S Main St., Fort Worth, TX', 'No Signature Required', 'exhibit', [32.7407142, -97.3261658],
     'Gallery 440 is a Third Thursday venue on S Main St featuring the "No Signature Required" exhibit.',
     'Gallery showing the "No Signature Required" exhibit.'),
    ('South Barbershop', '121 S Main St. #3, Fort Worth, TX', 'Sheena Dorton', 'artist', [32.7427363, -97.3257525],
     'South Barbershop is a Third Thursday venue on S Main St hosting artist Sheena Dorton.',
     'Barbershop venue hosting artist Sheena Dorton.'),
    ('Amphibian Stage', '120 S Main St., Fort Worth, TX, 76104', 'Pam Powell', 'artist', [32.7428718, -97.3260089],
     'Amphibian Stage is a Third Thursday venue on S Main St hosting artist Pam Powell.',
     'Stage venue hosting artist Pam Powell.'),
    ('Robert Kelly, Artist', '120 St Louis Ave., STE 112 Fort Worth, TX', 'Robert Kelly', 'artist',
     [32.7425286, -97.3291208],
     'Robert Kelly, Artist, is a Third Thursday venue at 120 St Louis Ave, Suite 112, showing the work of Robert Kelly.',
     'Artist studio of Robert Kelly on St Louis Ave.'),
    ('The Vickery', '700 W Vickery Blvd., Fort Worth, TX', 'SGCG Design Studios', 'artist', [32.7438297, -97.3329656],
     'The Vickery is a Third Thursday venue on W Vickery Blvd hosting SGCG Design Studios.',
     'Venue hosting artist group SGCG Design Studios.'),
]
_PARKING = 'Free parking throughout South Main Village'
_STATION = 'Trinity Metro T&P Station'
_ADDR = 'South Main Village, S Main St, Fort Worth, TX 76104'
_DESCRIPTION = ("Third Thursday is a free, casual community art crawl held every other month in South Main Village, in "
                "Fort Worth's Near Southside Cultural District. Local businesses open their doors to artists who "
                "display and discuss their work. Visitors can pop in and out of participating venues from 5:00pm to "
                "8:00pm on event day.")


def _venue(name, address, artist, role, _pin, description, snippet):
    # Production's place details said the edition's date in the present tense too (each became the dates line).
    return _loc(name, address, 'Venue', description=description, snippet=snippet,
                context={'about': f'{name} takes part in Third Thursday on November 19, 2026. On November 19, 2026 it '
                                  f'hosted {role} {artist}.'},
                edition_lineup=[{'name': artist, 'role': role}])


def _recurrence(frequency='every_other_month', weekday='thursday', ordinal='third', evidence='every-other-month'):
    return {'frequency': frequency, 'weekday': weekday, 'ordinal': ordinal, 'evidence': evidence}


def _tt_answer(recurrence):
    return _answer(
        'Third Thursday', _ADDR, '2026-11-19T17:00:00', '2026-11-19T20:00:00',
        locations=[_venue(*v) for v in _VENUES] + [
            _loc(_PARKING, 'South Main Village, Fort Worth, TX', 'Parking',
                 description='Free parking is located throughout South Main Village, just south of downtown Fort '
                             'Worth.', snippet='Free public parking spread across the village.'),
            _loc(_STATION, 'South Main Village, Fort Worth, TX', 'Transit',
                 description="Trinity Metro's T&P Station is located just blocks from the Third Thursday action.")],
        schedule=[_item('Third Thursday art crawl', '2026-11-19T17:00:00', '2026-11-19T20:00:00',
                        description='Community members visit participating South Main Village venues to see local '
                                    "artists' work.")],
        edition={**_edition(2026), 'recurrence': recurrence},
        description=_DESCRIPTION,
        context={'about': 'Third Thursday is organized by volunteers and promoted by Near Southside, Inc. and the '
                          'participating businesses.',
                 'faq': [{'q': 'Where is parking?', 'a': 'Free parking is located throughout the village.'}],
                 'amenities': [{'kind': 'parking', 'name': _PARKING, 'location_name': _PARKING, 'note': 'Free'}]},
        notes='Event data reflects the November 19, 2026 edition listed on the site. The site says "Stay tuned for '
              '2027 schedule" with no dates.')


_GEO = [{'q': [v[1].split(',')[0].lower()], 'only': 'geocode', 'pin': v[4]} for v in _VENUES] + [
    {'q': ['trinity metro t&p station'], 'only': 'places', 'pin': [32.7453226, -97.3279067]},
    {'q': ['south main village'], 'only': 'geocode', 'pin': [32.7360, -97.3260], 'precision': 'street'},
    FW_CITY]

_PROSPECT = {'name': 'Third Thursday', 'city': 'Fort Worth', 'venue': 'South Main Village, Near Southside',
             'urls': [f'{TT}'],
             'summary': 'Free community art crawl every other month on a Thursday, 5-8 pm: businesses in South Main '
                        'Village (Near Southside Cultural District, Fort Worth) host local artists.'}

LINE = "2027 dates aren't announced yet; it runs every other month, on the third Thursday."
_TRUTH = {
    'start': '2027-01-21', 'end': '2027-01-21', 'pin': [32.7415, -97.3265], 'name': 'Third Thursday',
    'places': _places(*[(v[0], [v[0].lower().split(',')[0]]) for v in _VENUES], ('Parking', ['parking']),
                      ('T&P Station', ['t&p station'])),
    'items': [{'name': 'Art crawl', 'aliases': ['art crawl'], 'day': '2027-01-21', 'time': '17:00'}],
    'estimated': True, 'unpinned': [_PARKING], 'pinned': ['Our Taphouse', 'Gallery 440', _STATION],
    'job_says': ['Dates not announced yet (estimated): Thursday, January 21, 2027; it runs every other month, on the '
                 'third Thursday', f'Left {_PARKING} unpinned'],
    'text_has': [LINE, 'Hosted at the November 19, 2026 edition: artist Enchanted Cottage',
                 'Hosted at the November 19, 2026 edition: exhibit No Signature Required',
                 'Our Taphouse is a participating Third Thursday venue on Bryan Ave.', 'showing the work of Robert Kelly'],
    'text_lacks': ['usually mid-November', 'hosting artist', 'featuring the "No Signature Required"'],
}


def _tt(key, recurrence, prospect=None, **truth):
    return {'key': key, 'prospect': {**_PROSPECT, **(prospect or {})}, 'site': SITE,
            'ai': {'site_marker': 'South Main Village', 'site': _tt_answer(recurrence)}, 'geo': _GEO,
            'truth': {**_TRUTH, **truth}, 'today': '2026-12-13'}


THIRD_THURSDAY = _tt('r6-third-thursday', _recurrence())
THIRD_THURSDAY_GUESS = _tt('r6-third-thursday-guess', _recurrence(), {'start': '2027-01-21', 'end': '2027-01-21'})
THIRD_THURSDAY_WORDS = _tt('r6-third-thursday-words', _recurrence('none', '', '', ''))

FIXTURES = [THIRD_THURSDAY, THIRD_THURSDAY_GUESS, THIRD_THURSDAY_WORDS]
