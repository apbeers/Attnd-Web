"""The customer journey's test festival website (docs/system/journey.md → The test site): an ordinary small
organizer site served on dev at /journey/site/<run>/ for the run's real AI imports to read.

Its dates are generated as *today and tomorrow* in Fort Worth's time zone, opening an hour before the run started
when that is earlier than 10 AM, so the event is live while the run works. The places have real Fort Worth addresses
around Sundance Square (the assertions want most of them pinned within 1 km of the venue). It exercises the
importer's known weak spots from rounds 1–5 without being adversarial:
- places on the grounds with no address of their own (round 4: grounds pins) and one at a crossing ("Main St at
  3rd St", round 3);
- an amenity whose address is only the city ("Parking … downtown Fort Worth", round 5: no pin, no search) and a
  several-spot one ("restrooms at five spots", round 3);
- a set at 12:00 AM after the first night (round 4: midnight starts) and times written two ways (2 PM / 14:30);
- a schedule PDF and a map image (files), an FAQ with the daily hours;
- an HTML comment with staff-only text (`INTERNAL_MARKER`) that must never reach attendees.
"""
import io
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Chicago')
NAME = 'Lantern Nights on Sundance Square'
VENUE = 'Sundance Square Plaza'
VENUE_ADDRESS = '420 Main St, Fort Worth, TX 76102'
VENUE_LAT, VENUE_LNG = 32.7539, -97.3318  # the plaza (for the 1 km check)
INTERNAL_MARKER = 'Bluebonnet-7731'  # in an HTML comment and the prospect's staff notes: must never reach attendees

PLACES = [
    # (name, address shown on the site, what it is). Addresses are real; the first few are within ~600 m.
    ('Main Stage', 'On Sundance Square Plaza', 'The big stage at the south end of the plaza.'),
    ('Bass Performance Hall', '525 Commerce St, Fort Worth, TX 76102', 'The late-night lantern concert.'),
    ('Sid Richardson Museum', '309 Main St, Fort Worth, TX 76102', 'Free entry during the festival; art talk.'),
    ('Tarrant County Courthouse steps', '100 E Weatherford St, Fort Worth, TX 76196',
     'Where the lantern parade lines up.'),
    ('Lantern Workshop Tent', 'Main St at 3rd St', 'Hands-on lantern making for all ages.'),
    ('Food Truck Row', 'Houston St between 3rd St and 4th St', 'Twelve trucks, open all day.'),
    ('Info Booth', 'On Sundance Square Plaza, next to the Main Stage', 'Lost and found, maps, first aid.'),
]
AMENITIES = [
    ('Parking', 'Parking is in the public garages around downtown Fort Worth. Arrive early: they fill by 6 PM.'),
    ('Restrooms', 'Restrooms are at five spots around the square; look for the blue signs.'),
    ('Shuttle', 'A free shuttle runs every 15 minutes from Fort Worth Central Station, 1001 Jones St.'),
]


def _clock(dt, style='ampm'):
    if style == '24h':
        return dt.strftime('%H:%M')
    text = dt.strftime('%I:%M %p').lstrip('0')
    return text.replace(':00 ', ' ') if style == 'short' else text


def festival(now=None):
    """Everything the pages show, for a run happening at `now` (default: now)."""
    now = (now or datetime.now(TZ)).astimezone(TZ)
    day1 = now.date()
    day2 = day1 + timedelta(days=1)
    open_hour = min(10, max(0, now.hour - 1))
    opening = datetime.combine(day1, time(open_hour), TZ)
    closing = datetime.combine(day1, time(23), TZ) if open_hour >= 8 else opening + timedelta(hours=15)
    first_day = [
        (0, 30, 'Opening lantern lighting', 'Main Stage', 'The mayor lights the first lantern.', 'ampm'),
        (1, 30, 'Paper lantern workshop', 'Lantern Workshop Tent', 'All materials provided. Ages 5 and up.',
         'ampm'),
        (2, 0, 'Mariachi Los Toros', 'Main Stage', 'Fort Worth\'s favourite mariachi band.', 'short'),
        (3, 15, 'Gallery talk: light in Western art', 'Sid Richardson Museum', 'A 40-minute talk.', 'ampm'),
        (4, 30, 'Food truck tasting hour', 'Food Truck Row', 'Half-size plates at every truck.', '24h'),
        (6, 0, 'Lantern parade', 'Tarrant County Courthouse steps', 'Lines up at the courthouse steps and walks '
         'down Main St to the plaza.', 'short'),
        (7, 30, 'The Prairie Lights', 'Main Stage', 'Indie folk from Denton.', 'ampm'),
        (9, 0, 'Lantern concert', 'Bass Performance Hall', 'Strings by lantern light. Free, seats first come.',
         'ampm'),
    ]
    days = [{'date': day1, 'label': f'{day1:%A, %B} {day1.day}', 'opens': opening, 'closes': closing, 'items': []},
            {'date': day2, 'label': f'{day2:%A, %B} {day2.day}', 'opens': datetime.combine(day2, time(10), TZ),
             'closes': datetime.combine(day2, time(23), TZ), 'items': []}]
    for hours, minutes, title, place, about, style in first_day:
        start = opening + timedelta(hours=hours, minutes=minutes)
        if start < closing:
            days[0]['items'].append({'start': start, 'time': _clock(start, style), 'title': title, 'place': place,
                                     'about': about})
    midnight = datetime.combine(day2, time(0), TZ)
    days[0]['items'].append({'start': midnight, 'time': '12:00 AM (after midnight)', 'title': 'Midnight lantern '
                             'release', 'place': 'Main Stage', 'about': 'Hundreds of lanterns over the plaza.'})
    second_day = [
        (time(10, 30), 'Family morning: lantern stories', 'Main Stage', 'Story time for kids.', 'ampm'),
        (time(12, 0), 'Brass band lunch set', 'Food Truck Row', 'Cowtown Brass.', 'short'),
        (time(14, 30), 'Lanterns of the world', 'Sid Richardson Museum', 'A short film and talk.', '24h'),
        (time(17, 0), 'Closing parade', 'Tarrant County Courthouse steps', 'The last walk to the plaza.', 'short'),
        (time(19, 30), 'Closing concert: The Prairie Lights', 'Main Stage', 'The festival\'s last set.', 'ampm'),
    ]
    for at, title, place, about, style in second_day:
        start = datetime.combine(day2, at, TZ)
        days[1]['items'].append({'start': start, 'time': _clock(start, style), 'title': title, 'place': place,
                                 'about': about})
    workshops = [(time(11, 0), 'Paper lanterns for kids'), (time(13, 0), 'Bamboo frame lanterns'),
                 (time(15, 0), 'LED lantern tinkering')]
    return {
        'name': NAME, 'venue': VENUE, 'venue_address': VENUE_ADDRESS, 'year': day1.year,
        'dates_label': f'{day1:%A, %B} {day1.day} – {day2:%A, %B} {day2.day}, {day2.year}',
        'days': days, 'places': [{'name': n, 'address': a, 'about': b} for n, a, b in PLACES],
        'amenities': [{'name': n, 'text': t} for n, t in AMENITIES],
        'workshops': [{'time': _clock(datetime.combine(day2, t, TZ)), 'title': title, 'date': day2}
                      for t, title in workshops],
        'internal_marker': INTERNAL_MARKER,
        'faq': [
            ('When is the festival open?', f'{days[0]["label"]}: {_clock(opening)} to {_clock(closing)}. '
             f'{days[1]["label"]}: 10:00 AM to 11:00 PM.'),
            ('How much does it cost?', 'Lantern Nights is free. The lantern workshops ask for a $5 donation.'),
            ('Can I bring my dog?', 'Leashed dogs are welcome on the plaza, but not inside Bass Performance Hall or '
             'the museum.'),
            ('Is it accessible?', 'The plaza is step-free. Accessible seating at the Main Stage is to the left of the '
             'sound booth.'),
            ('What if it rains?', 'Light rain: we carry on. Storms: check this page; we post changes here.'),
        ]}


# ---------------------------------------------------------------------------
# Files: the workshop schedule (PDF) and the festival map (PNG)
# ---------------------------------------------------------------------------

def _pdf_escape(text):
    return text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def schedule_pdf(data):
    """A one-page PDF (Helvetica, plain text), written by hand: no PDF library is needed for this."""
    day = data['workshops'][0]['date'] if data['workshops'] else None
    lines = [(18, f'{data["name"]}: lantern workshops'),
             (12, f'{day:%A, %B} {day.day}, {day.year} · Lantern Workshop Tent (Main St at 3rd St)' if day else ''),
             (12, '')]
    lines += [(12, f'{w["time"]}  {w["title"]}') for w in data['workshops']]
    lines += [(12, ''), (11, 'Each workshop lasts about an hour. Materials are provided; a $5 donation is welcome.')]
    ops, y = [], 760
    for size, text in lines:
        ops.append(f'BT /F1 {size} Tf 56 {y} Td ({_pdf_escape(text)}) Tj ET')
        y -= size + 10
    stream = '\n'.join(ops).encode('latin-1', 'replace')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
               b'/Resources << /Font << /F1 5 0 R >> >> >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>']
    out = io.BytesIO()
    out.write(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = out.tell()
    out.write(f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode())
    for offset in offsets:
        out.write(f'{offset:010d} 00000 n \n'.encode())
    out.write(f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return out.getvalue()


def map_png(data):
    """A simple labelled map of the festival (Pillow; a block plan, not to scale)."""
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (1000, 700), (246, 243, 236))
    draw = ImageDraw.Draw(image)
    streets = [((0, 120), (1000, 150), '3rd St'), ((0, 400), (1000, 430), '4th St'),
               ((300, 0), (330, 700), 'Main St'), ((620, 0), (650, 700), 'Houston St')]
    for (x1, y1), (x2, y2), label in streets:
        draw.rectangle([x1, y1, x2, y2], fill=(205, 200, 190))
        draw.text((x1 + 6, y1 + 6), label, fill=(60, 60, 60))
    boxes = [((340, 160, 610, 390), 'Sundance Square Plaza: Main Stage, Info Booth'),
             ((340, 20, 610, 110), 'Lantern Workshop Tent (Main St at 3rd St)'),
             ((660, 160, 980, 390), 'Food Truck Row (Houston St)'),
             ((20, 160, 290, 390), 'Sid Richardson Museum'),
             ((340, 450, 610, 680), 'Bass Performance Hall'),
             ((20, 20, 290, 110), 'To the Courthouse steps (parade line-up)')]
    for box, label in boxes:
        draw.rectangle(box, outline=(120, 60, 20), width=3, fill=(255, 236, 200))
        draw.text((box[0] + 10, box[1] + 10), label, fill=(30, 30, 30))
    draw.text((20, 660), f'{data["name"]} · festival map · restrooms at five spots (blue signs)', fill=(30, 30, 30))
    out = io.BytesIO()
    image.save(out, format='PNG')
    return out.getvalue()
