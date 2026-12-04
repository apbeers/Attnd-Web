"""Fixtures for `manage.py import_eval` (prospects/import_eval.py): four of the 21 DFW prospects the event creator was
evaluated on (handoff/event-creator, Dec 2026), as saved pages, a recorded AI extraction, a gazetteer and the truth.

The pages are short stand-ins written from the evaluation's notes (the facts, the page layout and the pitfalls each
site has), not copies of the sites. Each fixture picks failures the scorecard found:

- food-wine: the site gave the old fetcher nothing (modelled as a 403 to requests without browser headers); the site
  announces 2027 while the prospect has 2026's dates; places only on the FAQ.
- grapefest: a tourism portal's section; the only street address is the Visitors Bureau's; place addresses without a
  city geocode to Dallas; a tourism page full of attractions that aren't festival places.
- gallery-night: JS-only member pages, a PO Box, and a "save the date" for the next edition.
- arts-jazz: the address and the timed schedule only in a PDF; no end time from the model.
"""

PDF = b'%PDF-1.4\n1 0 obj << /Type /Pages /Count 2 >> endobj\n2 0 obj << /Type /Page >> endobj\n' \
      b'3 0 obj << /Type /Page >> endobj\n%%EOF\n'


def html(title, *paras, links=(), wp=False, script_only=False):
    head = f'<title>{title}</title>' + ('<link rel="stylesheet" href="/wp-content/themes/x/style.css">' if wp else '')
    if script_only:
        return f'<html><head>{head}</head><body><div id="app"></div><script>load()</script></body></html>'
    nav = ''.join(f'<li><a href="{href}">{text}</a></li>' for href, text in links)
    body = ''.join(f'<p>{p}</p>' for p in paras)
    return f'<html><head>{head}</head><body><nav><ul>{nav}</ul></nav><main><h1>{title}</h1>{body}</main></body></html>'


def _loc(name, address='', category='Venue', **extra):
    return {'existing_id': None, 'name': name, 'snippet': '', 'description': '', 'category': category,
            'website': None, 'image_url': None, 'address': address, 'latitude': None, 'longitude': None,
            'tags': [], 'context': {}, **extra}


def _item(name, start=None, end=None, place=None, day=None, **extra):
    return {'existing_id': None, 'name': name, 'description': '', 'start_time': start, 'end_time': end, 'day': day,
            'location_name': place, 'tags': [], 'context': {}, **extra}


def _answer(name, address, start, end=None, locations=(), schedule=(), hours=(), edition=None, **extra):
    return {'name': name, 'description': f'{name}.', 'address': address, 'latitude': None, 'longitude': None,
            'timezone': 'America/Chicago', 'start_time': start, 'end_time': end,
            'daily_hours': [{'date': d, 'opens': o, 'closes': c, 'note': ''} for d, o, c in hours],
            'edition': edition or {'year_shown': None, 'next_start_date': '', 'next_end_date': '',
                                   'next_status': 'unknown', 'evidence': ''},
            'context': {}, 'locations': list(locations), 'schedule': list(schedule), 'removed_location_ids': [],
            'removed_item_ids': [], 'notes': '', 'tag_vocabulary': [], **extra}


def _edition(year, start='', end='', status='unknown', evidence=''):
    return {'year_shown': year, 'next_start_date': start, 'next_end_date': end, 'next_status': status,
            'evidence': evidence}


# --- Fort Worth Food + Wine Festival -----------------------------------------------------------------------------

FW = 'https://fwfoodandwinefestival.com'
_FW_NAV = [(f'{FW}/festival/', 'The Festival'), (f'{FW}/events/tacos-tequila/', 'Tacos + Tequila'),
           (f'{FW}/events/the-main-event/', 'The Main Event'), (f'{FW}/events/fork-fire/', 'Fork + Fire'),
           (f'{FW}/events/the-big-brunch/', 'The Big Brunch'), (f'{FW}/faqs/', 'FAQs'), (f'{FW}/blog/', 'Blog'),
           (f'{FW}/night-market/', 'Night Market'), (f'{FW}/sponsors/', 'Read Our FAQs')]


def _fw_event(title, day, ga, early, price):
    return html(title, f'{title}: {day}, 2027. Early Entrance {early}, General Admission {ga}.',
                'Heart of the Ranch at Clearfork, 5000 Clearfork Main St, Fort Worth, TX 76109.', price,
                links=_FW_NAV, wp=True)


FOOD_WINE = {
    'key': 'food-wine',
    'prospect': {'name': 'Fort Worth Food + Wine Festival', 'city': 'Fort Worth', 'start': '2026-04-09',
                 'end': '2026-04-12', 'urls': [f'{FW}/'],
                 'summary': 'Four nights of signature tasting events with local chefs, wine and spirits.'},
    'refuse': {'fwfoodandwinefestival.com': 'old-headers'},
    'site': {
        f'{FW}/': {'body': html('Fort Worth Food + Wine Festival', 'Celebrating the chefs of Fort Worth.',
                                'Support the Fort Worth Food + Wine Foundation scholarships.', links=_FW_NAV, wp=True)},
        f'{FW}/festival/': {'body': html('The Festival', 'Fort Worth Food + Wine Festival 2027: 4/1/2027 - 4/4/2027.',
                                         'Four signature events at Heart of the Ranch at Clearfork.', links=_FW_NAV,
                                         wp=True)},
        f'{FW}/events/tacos-tequila/': {'body': _fw_event('Tacos + Tequila', 'Thursday, April 1', '6:30 PM to 9 PM',
                                                          '5:30 PM', '$75 GA, $129 Early Entrance.')},
        f'{FW}/events/the-main-event/': {'body': _fw_event('The Main Event', 'Friday, April 2', '6 PM to 9 PM',
                                                           '5 PM', '$145 GA, $229 Early Entrance.')},
        f'{FW}/events/fork-fire/': {'body': _fw_event('Fork + Fire', 'Saturday, April 3', '6 PM to 9 PM', '5 PM',
                                                      '$105 GA, $159 Early Entrance.')},
        f'{FW}/events/the-big-brunch/': {'body': _fw_event('The Big Brunch', 'Sunday, April 4', '12:30 PM to 3 PM',
                                                           '11:30 AM', '$75 GA, $129 Early Entrance.')},
        f'{FW}/faqs/': {'body': html('FAQs', 'The festival is 21+. Rain or shine.',
                                     'BMW shuttle pickup: 5600 Clearfork Main St, from 30 minutes before to 30 '
                                     'minutes after each event. Free on-site parking at Heart of the Ranch (limited). '
                                     'No festival parking at The Shops at Clearfork. Rideshare is encouraged.',
                                     links=_FW_NAV, wp=True)},
        f'{FW}/blog/': {'body': html('Blog', 'Chef spotlight: ten years of the festival.', links=_FW_NAV, wp=True)},
        f'{FW}/night-market/': {'body': html('Night Market', 'Night Market, November 12, 2026, The Shack at Panther '
                                             'Island Pavilion, 395 Purcey St. Sold out.', links=_FW_NAV, wp=True)},
        f'{FW}/sponsors/': {'body': html('Sponsors', 'Thank you to our sponsors.', links=_FW_NAV, wp=True)},
    },
    'ai': {
        'site_marker': 'Heart of the Ranch',
        'site': _answer(
            'Fort Worth Food + Wine Festival', 'Heart of the Ranch at Clearfork, 5000 Clearfork Main St, Fort Worth, '
            'TX 76109', '2027-04-01T17:30:00', None,
            locations=[_loc('Heart of the Ranch at Clearfork', '5000 Clearfork Main St, Fort Worth, TX 76109'),
                       _loc('BMW shuttle pickup', '5600 Clearfork Main St', 'Shuttle', _needs='BMW shuttle'),
                       _loc('Festival parking', '', 'Parking', _needs='on-site parking'),
                       _loc('Live-fire area', '', 'Food', _needs='Fork + Fire: Saturday')],
            schedule=[_item('Tacos + Tequila', '2027-04-01T18:30:00', '2027-04-01T21:00:00',
                            'Heart of the Ranch at Clearfork', _needs='Tacos + Tequila: Thursday'),
                      _item('The Main Event', '2027-04-02T18:00:00', '2027-04-02T21:00:00',
                            'Heart of the Ranch at Clearfork', _needs='The Main Event: Friday'),
                      _item('Fork + Fire', '2027-04-03T18:00:00', '2027-04-03T21:00:00',
                            'Heart of the Ranch at Clearfork', _needs='Fork + Fire: Saturday'),
                      _item('The Big Brunch', '2027-04-04T12:30:00', '2027-04-04T15:00:00',
                            'Heart of the Ranch at Clearfork', _needs='The Big Brunch: Sunday')],
            hours=[('2027-04-01', '17:30', '21:00'), ('2027-04-02', '17:00', '21:00'),
                   ('2027-04-03', '17:00', '21:00'), ('2027-04-04', '11:30', '15:00')],
            edition=_edition(2027, '2027-04-01', '2027-04-04', 'announced', '4/1/2027 - 4/4/2027')),
        'fallback': _answer('Fort Worth Food + Wine Festival', 'Fort Worth, TX', '2026-04-09T18:00:00'),
    },
    'geo': [
        {'q': ['5000 clearfork'], 'pin': [32.6950, -97.3990]},
        {'q': ['heart of the ranch'], 'pin': [32.6950, -97.3990]},
        {'q': ['5600 clearfork'], 'pin': [32.6938, -97.4010]},
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308]},
    ],
    'truth': {
        'start': '2027-04-01', 'end': '2027-04-04', 'pin': [32.6950, -97.3990],
        'places': [{'name': 'Heart of the Ranch', 'aliases': ['heart of the ranch']},
                   {'name': 'shuttle', 'aliases': ['shuttle']},
                   {'name': 'parking', 'aliases': ['parking']}],
        'items': [{'name': 'Tacos + Tequila', 'aliases': ['tacos'], 'day': '2027-04-01', 'time': '18:30'},
                  {'name': 'The Main Event', 'aliases': ['main event'], 'day': '2027-04-02', 'time': '18:00'},
                  {'name': 'Fork + Fire', 'aliases': ['fork'], 'day': '2027-04-03', 'time': '18:00'},
                  {'name': 'The Big Brunch', 'aliases': ['brunch'], 'day': '2027-04-04', 'time': '12:30'}],
    },
}


# --- GrapeFest ---------------------------------------------------------------------------------------------------

GV = 'https://www.grapevinetexasusa.com'
_GV_NAV = [(f'{GV}/grapefest/general-information/', 'General Information'),
           (f'{GV}/grapefest/general-information/parking-directions/', 'Parking & Directions'),
           (f'{GV}/grapefest/entertainment/', 'Entertainment'), (f'{GV}/grapefest/general-information/faq/', 'FAQ'),
           (f'{GV}/things-to-do/', 'Things to Do'), (f'{GV}/blog/top-wineries/', 'Blog: top wineries'),
           (f'{GV}/meow-wolf/', 'Meow Wolf'), (f'{GV}/legoland/', 'LEGOLAND Discovery Center')]
_GV_FOOT = 'Grapevine Convention & Visitors Bureau, 636 S Main St, Grapevine, TX 76051.'

GRAPEFEST = {
    'key': 'grapefest',
    'prospect': {'name': 'GrapeFest', 'city': 'Grapevine', 'venue': 'Historic Main Street', 'start': '2027-09-16',
                 'end': '2027-09-19', 'urls': [f'{GV}/grapefest/'],
                 'summary': 'The 41st annual wine festival on Historic Main Street in Grapevine.'},
    'site': {
        f'{GV}/grapefest/': {'body': html('GrapeFest 2027', 'The 41st annual GrapeFest, September 16-19, 2027, on '
                                          'Historic Main Street. GrapeStomp, the People\'s Choice Wine Tasting '
                                          'Classic and four stages of music.', _GV_FOOT, links=_GV_NAV)},
        f'{GV}/grapefest/general-information/': {'body': html(
            'General Information', 'Thursday September 16: 11am-10pm (free all day). Friday: 11am-11pm. Saturday: '
            '11am-11pm. Sunday September 29: 11am-6pm.', 'Weekend pass $25, adult day $12. No pets.',
            'South Admission Gate 15 on Dallas Rd by the TEXRail Grapevine/Main Street Station. Rest Station at The '
            'Post, 113 E Texas St.', _GV_FOOT, links=_GV_NAV)},
        f'{GV}/grapefest/general-information/parking-directions/': {'body': html(
            'Parking & Directions 2026', 'Free lots: F1 410 W Dallas Rd (also rideshare pickup); F3 Grapevine Public '
            'Library, 1201 Municipal Way, shuttle to Gate 15; F4 Gaylord Texan Lot R, 5 Turner Rd, shuttle to Gate 6. '
            'Paid: P5 Main Street Garage, 255 E Dallas Rd ($15).', _GV_FOOT, links=_GV_NAV)},
        f'{GV}/grapefest/entertainment/': {'body': html(
            'Entertainment', 'Main Stage at Liberty Park Plaza, the Gazebo Stage and the Champagne Terrace. The full '
            'music lineup will be announced soon.', 'Carnival at E Wall St & Jenkins St.', _GV_FOOT,
            links=_GV_NAV)},
        f'{GV}/grapefest/general-information/faq/': {'body': html('FAQ', 'Shuttles run from 1 hour before opening.',
                                                                  _GV_FOOT, links=_GV_NAV)},
        f'{GV}/things-to-do/': {'body': html('Things to Do in Grapevine', 'Meow Wolf The Real Unreal, LEGOLAND '
                                             'Discovery Center, SEA LIFE Aquarium.', _GV_FOOT, links=_GV_NAV)},
        f'{GV}/meow-wolf/': {'body': html('Meow Wolf Grapevine', 'The Real Unreal at Grapevine Mills.', _GV_FOOT,
                                          links=_GV_NAV)},
        f'{GV}/legoland/': {'body': html('LEGOLAND Discovery Center', 'At Grapevine Mills.', _GV_FOOT,
                                         links=_GV_NAV)},
        f'{GV}/blog/top-wineries/': {'body': html('Top wineries', 'Our favourite tasting rooms.', _GV_FOOT,
                                                  links=_GV_NAV)},
    },
    'ai': {
        'site_marker': 'Liberty Park Plaza',
        'site': _answer(
            'GrapeFest 2027', 'Grapevine Convention & Visitors Bureau, 636 S Main St, Grapevine, TX 76051',
            '2027-09-16T11:00:00', None,
            locations=[_loc('Main Stage at Liberty Park Plaza', '', 'Stage'), _loc('Gazebo Stage', '', 'Stage'),
                       _loc('Champagne Terrace', '', 'Stage'),
                       _loc('Carnival', 'E Wall St & Jenkins St', 'Ride'),
                       _loc('Rest Station at The Post', '113 E Texas St', 'Restroom', _needs='Rest Station'),
                       _loc('South Admission Gate 15', 'Dallas Rd', 'Entrance', _needs='Gate 15'),
                       _loc('TEXRail Grapevine/Main Street Station', '', 'Transit', _needs='TEXRail'),
                       _loc('F1 free parking and rideshare', '410 W Dallas Rd', 'Parking', _needs='F1 410'),
                       _loc('F3 Grapevine Public Library lot', '1201 Municipal Way', 'Parking', _needs='F3'),
                       _loc('F4 Gaylord Texan Lot R', '5 Turner Rd', 'Parking', _needs='F4'),
                       _loc('P5 Main Street Garage', '255 E Dallas Rd', 'Parking', _needs='P5'),
                       _loc('Meow Wolf Grapevine', '', 'Attraction', _needs='The Real Unreal'),
                       _loc('LEGOLAND Discovery Center', '', 'Attraction', _needs='LEGOLAND Discovery Center')],
            hours=[('2027-09-16', '11:00', '22:00'), ('2027-09-17', '11:00', '23:00'),
                   ('2027-09-18', '11:00', '23:00'), ('2027-09-19', '11:00', '18:00')],
            edition=_edition(2027, '2027-09-16', '2027-09-19', 'announced', 'September 16-19, 2027')),
        'fallback': _answer('GrapeFest', 'Historic Main Street, Grapevine, TX', '2027-09-16T11:00:00'),
    },
    'geo': [
        {'q': ['636 s main'], 'pin': [32.9365, -97.0780]},
        {'q': ['historic main street', 'grapevine'], 'pin': [32.9390, -97.0780]},
        {'q': ['liberty park', 'grapevine'], 'pin': [32.9395, -97.0775]},
        {'q': ['gazebo', 'grapevine'], 'pin': [32.9405, -97.0782]},
        {'q': ['champagne terrace', 'grapevine'], 'pin': [32.9410, -97.0779]},
        {'q': ['wall st', 'jenkins', 'grapevine'], 'pin': [32.9420, -97.0770]},
        {'q': ['113 e texas', 'grapevine'], 'pin': [32.9412, -97.0776]},
        {'q': ['texrail', 'grapevine'], 'pin': [32.9368, -97.0785]},
        {'q': ['gate 15', 'grapevine'], 'pin': [32.9372, -97.0783]},
        {'q': ['410 w dallas', 'grapevine'], 'pin': [32.9370, -97.0810]},
        {'q': ['1201 municipal', 'grapevine'], 'pin': [32.9330, -97.0850]},
        {'q': ['5 turner', 'grapevine'], 'pin': [32.9540, -97.0640]},
        {'q': ['255 e dallas', 'grapevine'], 'pin': [32.9375, -97.0760]},
        {'q': ['meow wolf'], 'pin': [32.9690, -97.0410]},
        {'q': ['legoland'], 'pin': [32.9680, -97.0420]},
        {'q': ['grapevine'], 'pin': [32.9343, -97.0781]},
        # Without the city, Google's best match for a bare street or name is in Dallas.
        {'q': [], 'pin': [32.7767, -96.7970]},
    ],
    'truth': {
        'start': '2027-09-16', 'end': '2027-09-19', 'open': '11:00', 'pin': [32.9390, -97.0780],
        'not_venue': ['636 S Main', 'Visitors Bureau'],
        'places': [{'name': 'Main Stage', 'aliases': ['main stage', 'liberty park']},
                   {'name': 'Gazebo Stage', 'aliases': ['gazebo']},
                   {'name': 'Champagne Terrace', 'aliases': ['champagne']},
                   {'name': 'Carnival', 'aliases': ['carnival']},
                   {'name': 'Rest Station', 'aliases': ['rest station', 'the post']},
                   {'name': 'Gate 15', 'aliases': ['gate 15']},
                   {'name': 'TEXRail', 'aliases': ['texrail']},
                   {'name': 'F1', 'aliases': ['f1 ', 'rideshare']},
                   {'name': 'Library lot', 'aliases': ['library']},
                   {'name': 'Gaylord', 'aliases': ['gaylord']},
                   {'name': 'Main Street Garage', 'aliases': ['garage']},
                   {'name': 'GrapeStomp', 'aliases': ['grapestomp']}],
        'items': [],
    },
}


# --- Fort Worth Gallery Night ------------------------------------------------------------------------------------

GN = 'https://fwada.com'
_GN_NAV = [(f'{GN}/gallery-night', 'Gallery Night'), (f'{GN}/members', 'Members'),
           (f'{GN}/news--events', 'News & Events'),
           ('https://drive.google.com/file/d/guide/view', '2026 Fall Gallery Night Guide')]
_GN_FOOT = 'Fort Worth Art Dealers Association, PO Box 471391, Fort Worth, TX 76147.'

GALLERY_NIGHT = {
    'key': 'gallery-night',
    'prospect': {'name': 'Fort Worth Gallery Night', 'city': 'Fort Worth', 'start': '2026-09-19',
                 'end': '2026-09-19', 'urls': [f'{GN}/gallerynight/'],
                 'summary': 'Twice-yearly open house of galleries and museums across Fort Worth.'},
    'site': {
        f'{GN}/gallerynight/': {'body': html('Gallery Night', 'SAVE THE DATE: Spring Gallery Night, Saturday April 3, '
                                             '2027. Most participants open noon to 9 PM. Free and open to the public.',
                                             'See the Members page and the Gallery Guide for venues.', _GN_FOOT,
                                             links=_GN_NAV)},
        f'{GN}/gallery-night': {'body': html('Gallery Night', 'SAVE THE DATE: Spring Gallery Night, Saturday April 3, '
                                             '2027, noon to 9 PM.', _GN_FOOT, links=_GN_NAV)},
        f'{GN}/members': {'body': html('Members', script_only=True)},
        f'{GN}/news--events': {'body': html('News & Events', script_only=True)},
    },
    'ai': {
        'site_marker': 'SAVE THE DATE',
        'site': _answer('Fort Worth Gallery Night', 'PO Box 471391, Fort Worth, TX 76147', '2027-04-03T12:00:00',
                        None, hours=[('2027-04-03', '12:00', '21:00')],
                        edition=_edition(2026, '2027-04-03', '2027-04-03', 'announced',
                                         'SAVE THE DATE: Spring Gallery Night, Saturday April 3, 2027')),
        'fallback': _answer('Fort Worth Gallery Night', 'Fort Worth, TX', '2026-09-19T12:00:00'),
    },
    'geo': [
        {'q': ['po box'], 'pin': [32.7612, -97.4025]},
        {'q': ['cultural district', 'fort worth'], 'pin': [32.7490, -97.3650]},
        {'q': ['fort worth'], 'pin': [32.7555, -97.3308]},
    ],
    'truth': {
        'start': '2027-04-03', 'end': '2027-04-03', 'open': '12:00', 'pin': [32.7490, -97.3650],
        'not_venue': ['PO Box'], 'places': [], 'items': [],
    },
}


# --- Denton Arts & Jazz Festival ---------------------------------------------------------------------------------

DJ = 'https://dentonjazzfest.com'
_DJ_PDF = f'{DJ}/documents/2026/DAJF-2026-At-A-Glance-and-Overview-Map.pdf'
_DJ_NAV = [(f'{DJ}/stages/', 'Stages'), (f'{DJ}/events/festival-at-a-glance/', 'Festival at a Glance'),
           (_DJ_PDF, '2026 At a Glance and Overview Map'), (f'{DJ}/hotels/', 'Hotels')]


def _jazz_place(name, category='Stage'):
    return _loc(name, '', category, _needs='pdf:DAJF-2026')


ARTS_JAZZ = {
    'key': 'arts-jazz',
    'prospect': {'name': 'Denton Arts & Jazz Festival', 'city': 'Denton', 'start': '2026-09-11', 'end': '2026-09-13',
                 'urls': [f'{DJ}/'], 'summary': 'The 35th annual free arts and jazz festival in Denton.'},
    'site': {
        f'{DJ}/': {'body': html('Denton Arts & Jazz Festival', 'September 11-13, 2026 at the North Texas Fairgrounds. '
                                'Friday 3-11 PM, Saturday 10 AM-11 PM, Sunday 11 AM-9 PM. Free admission.',
                                'Headliners: Tom Braxton & Lin Rountree, The Grant Sabin Trio, Brave Combo.',
                                links=_DJ_NAV)},
        f'{DJ}/stages/': {'body': html('Stages', 'Jazz Stage, Festival Stage, River Stage, Courtyard Stage, UNT '
                                       'Showcase Stage.', links=_DJ_NAV)},
        f'{DJ}/events/festival-at-a-glance/': {'body': html('Festival at a Glance 2025', 'Quakertown Park, October '
                                                            '3-5, 2025.', links=_DJ_NAV)},
        f'{DJ}/hotels/': {'body': html('Hotels', 'Hilton Garden Inn, 3110 Colorado Blvd.', links=_DJ_NAV)},
        _DJ_PDF: {'body': PDF, 'type': 'application/pdf'},
    },
    'ai': {
        'site_marker': 'North Texas Fairgrounds',
        'site': _answer(
            'Denton Arts & Jazz Festival', 'North Texas Fairgrounds, 2217 N Carroll Blvd, Denton, TX 76201',
            '2026-09-11T15:00:00', None,
            locations=[_jazz_place('Jazz Stage'), _jazz_place('Festival Stage'), _jazz_place('River Stage'),
                       _jazz_place('Courtyard Stage'), _jazz_place('UNT Showcase Stage'),
                       _jazz_place('Kid Zone', 'Kids'), _jazz_place('First Aid', 'First aid'),
                       _jazz_place('North Gate', 'Entrance')],
            schedule=[_item('Tom Braxton & Lin Rountree', '2026-09-11T21:00:00', None, 'Jazz Stage',
                            _needs='pdf:DAJF-2026'),
                      _item('Denton Community Band', '2026-09-12T10:00:00', None, 'Festival Stage',
                            _needs='pdf:DAJF-2026'),
                      _item('Trinity River Jazz Kings', '2026-09-13T14:00:00', None, 'River Stage',
                            _needs='pdf:DAJF-2026'),
                      _item("One O'Clock Lab Band", '2026-09-11T21:00:00', None, 'UNT Showcase Stage',
                            _needs='pdf:DAJF-2026')],
            hours=[('2026-09-11', '15:00', '23:00'), ('2026-09-12', '10:00', '23:00'),
                   ('2026-09-13', '11:00', '21:00')],
            edition=_edition(2026)),
        'fallback': _answer('Denton Arts & Jazz Festival', 'Denton, TX', '2026-09-11T15:00:00'),
    },
    'geo': [
        {'q': ['2217 n carroll'], 'pin': [33.2340, -97.1410]},
        {'q': ['north texas fairgrounds'], 'pin': [33.2340, -97.1410]},
        {'q': ['quakertown'], 'pin': [33.2180, -97.1300]},
        {'q': ['denton'], 'only': 'geocode', 'pin': [33.2148, -97.1331]},
    ],
    'truth': {
        'start': '2026-09-11', 'end': '2026-09-13', 'open': '15:00', 'pin': [33.2340, -97.1410],
        'places': [{'name': n, 'aliases': [a]} for n, a in (
            ('Jazz Stage', 'jazz stage'), ('Festival Stage', 'festival stage'), ('River Stage', 'river stage'),
            ('Courtyard Stage', 'courtyard'), ('UNT Showcase Stage', 'unt'), ('Kid Zone', 'kid zone'),
            ('First Aid', 'first aid'), ('North Gate', 'north gate'))],
        'items': [{'name': 'Tom Braxton', 'aliases': ['braxton'], 'day': '2026-09-11', 'time': '21:00'},
                  {'name': 'Denton Community Band', 'aliases': ['community band'], 'day': '2026-09-12',
                   'time': '10:00'},
                  {'name': 'Trinity River Jazz Kings', 'aliases': ['jazz kings'], 'day': '2026-09-13',
                   'time': '14:00'},
                  {'name': "One O'Clock Lab Band", 'aliases': ["one o'clock"], 'day': '2026-09-11',
                   'time': '21:00'}],
    },
}

FIXTURES = [FOOD_WINE, GRAPEFEST, GALLERY_NIGHT, ARTS_JAZZ]
