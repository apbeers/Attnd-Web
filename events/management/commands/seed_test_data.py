"""
Management command: seed_test_data

Creates (or updates) a stable set of test events used by the iOS integration
test suite and Apple App Review. All events are set to public=True with
start_times rolling forward from now so that time-filtered endpoints
(nearby_events, etc.) always return results.

Run once after each deployment or call from a Heroku release phase:
    python manage.py seed_test_data

Safe to run multiple times — it upserts by event_code.

LSPS2026 (API-034) is the schedule-only sample: a one-day conference in one hotel, its rooms without pins and the map
switched off, happening now (started 3 hours before the seed). `run_scheduled_tasks` re-seeds it when it is about to
end (`keep_schedule_only_current`), so a phone that joins it always finds something on now and next.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from events.models import Event, Location, Notification, ScheduledItem


class Command(BaseCommand):
    help = 'Upsert test fixture events for iOS integration tests and App Review.'

    # The test user that owns all fixture data.
    # Created if it doesn't exist (password is unusable — login disabled).
    FIXTURE_USERNAME = 'fixtureuser'

    EVENTS = [
        {
            'event_code': 'FWFM2026',
            'name': 'Fort Worth Food & Music Festival',
            'description': 'Annual food and music festival in Fort Worth.',
            'latitude': '32.75550000000000000000',
            'longitude': '-97.33080000000000000000',
            'address': 'Sundance Square, 420 Main St, Fort Worth, TX 76102',
            'paid': False,
            'public': True,
            'hours_from_now': 4,   # starts 4 hours from now
            'locations': [
                {
                    'name': "Cattlemen's Steakhouse",
                    'snippet': 'Award-winning steakhouse since 1947.',
                    'description': 'One of Fort Worth\'s most iconic steakhouses, serving prime cuts since 1947.',
                    'latitude': '32.75500000000000000000',
                    'longitude': '-97.33200000000000000000',
                    'address': '2458 N Main St, Fort Worth, TX 76106',
                    'scheduled_items': [
                        {'name': 'Opening Ceremony', 'description': 'Welcome to the festival.', 'hours_delta': 0},
                        {'name': 'Headliner Performance', 'description': 'Main act of the evening.', 'hours_delta': 4},
                    ],
                },
                {'name': 'Sundance Square Plaza', 'snippet': 'Open-air entertainment district.', 'description': 'Heart of downtown Fort Worth.', 'latitude': '32.75550000000000000000', 'longitude': '-97.33080000000000000000', 'address': '420 Main St, Fort Worth, TX 76102', 'scheduled_items': []},
                {'name': "Billy Bob's Texas", 'snippet': 'World\'s largest honky-tonk.', 'description': 'Live music and dancing every weekend.', 'latitude': '32.75200000000000000000', 'longitude': '-97.33500000000000000000', 'address': '2520 Rodeo Plaza, Fort Worth, TX 76164', 'scheduled_items': []},
                {'name': 'Kimbell Art Museum', 'snippet': 'World-class art collection.', 'description': 'One of the finest art museums in the US.', 'latitude': '32.74900000000000000000', 'longitude': '-97.36400000000000000000', 'address': '3333 Camp Bowie Blvd, Fort Worth, TX 76107', 'scheduled_items': []},
                {'name': 'Amon Carter Museum', 'snippet': 'American art and photography.', 'description': 'Dedicated to American art.', 'latitude': '32.74950000000000000000', 'longitude': '-97.36300000000000000000', 'address': '3501 Camp Bowie Blvd, Fort Worth, TX 76107', 'scheduled_items': []},
                {'name': 'Fort Worth Botanic Garden', 'snippet': 'Texas oldest botanic garden.', 'description': 'Beautiful gardens open year-round.', 'latitude': '32.74600000000000000000', 'longitude': '-97.36600000000000000000', 'address': '3220 Botanic Garden Blvd, Fort Worth, TX 76107', 'scheduled_items': []},
                {'name': 'Stockyards National Historic District', 'snippet': 'Historic cowboy culture.', 'description': 'Experience the Old West in Fort Worth.', 'latitude': '32.75200000000000000000', 'longitude': '-97.34800000000000000000', 'address': '131 E Exchange Ave, Fort Worth, TX 76164', 'scheduled_items': []},
                {'name': 'Trinity Park', 'snippet': 'Riverside park and trails.', 'description': 'Miles of trails along the Trinity River.', 'latitude': '32.74500000000000000000', 'longitude': '-97.36000000000000000000', 'address': 'University Dr, Fort Worth, TX 76107', 'scheduled_items': []},
                {'name': 'Modern Art Museum of Fort Worth', 'snippet': 'Contemporary art landmark.', 'description': 'One of the oldest and largest modern art museums in the US.', 'latitude': '32.74800000000000000000', 'longitude': '-97.36500000000000000000', 'address': '3200 Darnell St, Fort Worth, TX 76107', 'scheduled_items': []},
                {'name': 'Water Gardens', 'snippet': 'Iconic urban water park.', 'description': 'Stunning architectural water feature in downtown.', 'latitude': '32.74900000000000000000', 'longitude': '-97.32900000000000000000', 'address': '1502 Commerce St, Fort Worth, TX 76102', 'scheduled_items': []},
            ],
            'notifications': [
                {'title': 'Festival kicks off tomorrow!', 'body': 'Get ready for an amazing time.', 'sent': True},
                {'title': 'Lineup announced for Saturday night', 'body': 'Check the schedule tab.', 'sent': True},
            ],
        },
        {
            'event_code': 'ATIS2026',
            'name': 'Austin Tech & Innovation Summit',
            'description': 'Annual tech and innovation summit in Austin.',
            'latitude': '30.26720000000000000000',
            'longitude': '-97.74310000000000000000',
            'address': 'Palmer Events Center, 900 Barton Springs Rd, Austin, TX 78704',
            'paid': False,
            'public': True,
            'hours_from_now': 6,
            'locations': [
                {
                    'name': 'Palmer Events Center',
                    'snippet': 'Premier Austin event venue.',
                    'description': 'State-of-the-art convention center on Lady Bird Lake.',
                    'latitude': '30.26720000000000000000',
                    'longitude': '-97.74310000000000000000',
                    'address': '900 Barton Springs Rd, Austin, TX 78704',
                    'scheduled_items': [
                        {'name': 'Food Tasting', 'description': 'Sample local Austin cuisine.', 'hours_delta': 0},
                    ],
                },
                {'name': 'Capital Factory', 'snippet': 'Austin\'s startup hub.', 'description': 'Premier coworking and accelerator space.', 'latitude': '30.26840000000000000000', 'longitude': '-97.74060000000000000000', 'address': '701 Brazos St, Austin, TX 78701', 'scheduled_items': []},
                {'name': "Stubb's Amphitheater", 'snippet': 'Iconic outdoor music venue.', 'description': 'Live music under the Texas sky.', 'latitude': '30.26980000000000000000', 'longitude': '-97.73840000000000000000', 'address': '801 Red River St, Austin, TX 78701', 'scheduled_items': []},
                {'name': 'Austin Convention Center', 'snippet': 'Large-scale event space.', 'description': 'One of the largest convention centers in Texas.', 'latitude': '30.26330000000000000000', 'longitude': '-97.74080000000000000000', 'address': '500 E Cesar Chavez St, Austin, TX 78701', 'scheduled_items': []},
                {'name': 'Lady Bird Lake', 'snippet': 'Scenic urban waterway.', 'description': 'Beautiful reservoir on the Colorado River.', 'latitude': '30.25810000000000000000', 'longitude': '-97.74850000000000000000', 'address': 'Lady Bird Lake, Austin, TX 78704', 'scheduled_items': []},
                {'name': 'Zilker Park', 'snippet': 'Austin\'s beloved park.', 'description': 'Home of Austin City Limits Music Festival.', 'latitude': '30.26350000000000000000', 'longitude': '-97.76850000000000000000', 'address': '2100 Barton Springs Rd, Austin, TX 78746', 'scheduled_items': []},
                {'name': 'South Congress Avenue', 'snippet': 'Austin\'s eclectic main street.', 'description': 'Lined with shops, restaurants, and galleries.', 'latitude': '30.24800000000000000000', 'longitude': '-97.75000000000000000000', 'address': 'South Congress Ave, Austin, TX 78704', 'scheduled_items': []},
                {'name': 'Sixth Street', 'snippet': 'Legendary entertainment district.', 'description': 'Austin\'s famous nightlife and music strip.', 'latitude': '30.26750000000000000000', 'longitude': '-97.73900000000000000000', 'address': '6th St, Austin, TX 78701', 'scheduled_items': []},
                {'name': 'Texas State Capitol', 'snippet': 'Historic state government building.', 'description': 'Renaissance Revival architecture completed in 1888.', 'latitude': '30.27467000000000000000', 'longitude': '-97.74028000000000000000', 'address': '1100 Congress Ave, Austin, TX 78701', 'scheduled_items': []},
                {'name': 'Barton Springs Pool', 'snippet': 'Natural spring-fed pool.', 'description': 'Three-acre natural swimming pool in Zilker Park.', 'latitude': '30.26120000000000000000', 'longitude': '-97.77000000000000000000', 'address': '2201 Barton Springs Rd, Austin, TX 78746', 'scheduled_items': []},
            ],
            'notifications': [
                {'title': 'Early bird registration closes tonight', 'body': 'Last chance to register at the early rate.', 'sent': True},
                {'title': 'Speaker spotlight: keynote revealed', 'body': 'See who\'s headlining this year\'s summit.', 'sent': True},
            ],
        },
        {
            'event_code': 'DACN2026',
            'name': 'Dallas Arts & Culture Night',
            'description': 'An evening celebrating Dallas arts and culture.',
            'latitude': '32.77670000000000000000',
            'longitude': '-96.79700000000000000000',
            'address': 'Dallas Arts District, 2403 Flora St, Dallas, TX 75201',
            'paid': False,
            'public': True,
            'hours_from_now': 8,
            'locations': [
                {'name': 'Dallas Museum of Art', 'snippet': 'World-class art collection.', 'description': 'One of the largest art museums in the US.', 'latitude': '32.78780000000000000000', 'longitude': '-96.80050000000000000000', 'address': '1717 N Harwood St, Dallas, TX 75201', 'scheduled_items': []},
                {'name': 'Deep Ellum', 'snippet': 'Dallas arts and entertainment district.', 'description': 'Historic district known for live music and street art.', 'latitude': '32.78360000000000000000', 'longitude': '-96.78670000000000000000', 'address': 'Deep Ellum, Dallas, TX 75226', 'scheduled_items': []},
                {'name': 'The Bomb Factory', 'snippet': 'Premier live music venue.', 'description': 'Dallas\'s largest indoor music venue.', 'latitude': '32.78430000000000000000', 'longitude': '-96.78590000000000000000', 'address': '2713 Canton St, Dallas, TX 75226', 'scheduled_items': []},
                {'name': 'Nasher Sculpture Center', 'snippet': 'World-renowned sculpture collection.', 'description': 'Permanent collection of modern and contemporary sculpture.', 'latitude': '32.78880000000000000000', 'longitude': '-96.80150000000000000000', 'address': '2001 Flora St, Dallas, TX 75201', 'scheduled_items': []},
                {'name': 'AT&T Performing Arts Center', 'snippet': 'Dallas performing arts campus.', 'description': 'Multi-venue performing arts campus in the Arts District.', 'latitude': '32.78990000000000000000', 'longitude': '-96.80360000000000000000', 'address': '2403 Flora St, Dallas, TX 75201', 'scheduled_items': []},
                {'name': 'Crow Museum of Asian Art', 'snippet': 'Asian art and culture.', 'description': 'Free museum showcasing Asian art and culture.', 'latitude': '32.78810000000000000000', 'longitude': '-96.80220000000000000000', 'address': '2010 Flora St, Dallas, TX 75201', 'scheduled_items': []},
                {'name': 'Klyde Warren Park', 'snippet': 'Urban park over a highway.', 'description': 'Dallas\' living room — built over a freeway.', 'latitude': '32.78920000000000000000', 'longitude': '-96.80610000000000000000', 'address': '2012 Woodall Rodgers Fwy, Dallas, TX 75201', 'scheduled_items': []},
                {'name': 'Dallas Arboretum', 'snippet': 'Stunning botanical garden.', 'description': '66 acres of seasonal gardens on White Rock Lake.', 'latitude': '32.82480000000000000000', 'longitude': '-96.71670000000000000000', 'address': '8525 Garland Rd, Dallas, TX 75218', 'scheduled_items': []},
                {'name': 'Perot Museum of Nature and Science', 'snippet': 'Interactive science museum.', 'description': 'Eleven permanent halls covering everything from energy to space.', 'latitude': '32.78700000000000000000', 'longitude': '-96.80680000000000000000', 'address': '2201 N Field St, Dallas, TX 75201', 'scheduled_items': []},
                {'name': 'Dallas Contemporary', 'snippet': 'Contemporary art gallery.', 'description': 'Non-collecting contemporary art museum.', 'latitude': '32.78350000000000000000', 'longitude': '-96.78800000000000000000', 'address': '161 Glass St, Dallas, TX 75207', 'scheduled_items': []},
            ],
            'notifications': [
                {'title': 'Venue map now available', 'body': 'See the Locations tab for the full map.', 'sent': True},
                {'title': 'Free parking at Klyde Warren Park', 'body': 'Park free all evening at Klyde Warren.', 'sent': True},
            ],
        },
    ]

    def handle(self, *args, **options):
        user = self._get_or_create_fixture_user()
        now = timezone.now()
        event = seed_schedule_only(user, now)
        self.stdout.write(f'Seeded schedule-only event: {event.name} ({event.event_code})')

        for event_data in self.EVENTS:
            start_time = now + timedelta(hours=event_data['hours_from_now'])
            event, created = Event.objects.update_or_create(
                event_code=event_data['event_code'],
                defaults={
                    'name': event_data['name'],
                    'description': event_data['description'],
                    'latitude': event_data['latitude'],
                    'longitude': event_data['longitude'],
                    'address': event_data['address'],
                    'start_time': start_time,
                    # All three are in Texas (Nov 26, 2026: left at the model's UTC default, the apps and MCP cards
                    # showed their times six hours off).
                    'timezone': event_data.get('timezone', 'America/Chicago'),
                    'paid': event_data['paid'],
                    'public': event_data['public'],
                    'user': user,
                },
            )
            verb = 'Created' if created else 'Updated'
            self.stdout.write(f'{verb} event: {event.name} ({event.event_code}) — starts at {start_time.strftime("%Y-%m-%d %H:%M UTC")}')

            # Rebuild locations (delete and recreate to keep IDs stable-ish)
            existing_location_names = {loc.name: loc for loc in event.location_set.all()}
            seen_names = set()

            for loc_data in event_data['locations']:
                seen_names.add(loc_data['name'])
                loc, loc_created = Location.objects.get_or_create(
                    event=event,
                    name=loc_data['name'],
                    defaults={
                        'snippet': loc_data['snippet'],
                        'description': loc_data['description'],
                        'latitude': loc_data['latitude'],
                        'longitude': loc_data['longitude'],
                        'address': loc_data['address'],
                        'user': user,
                    },
                )
                if not loc_created:
                    loc.snippet = loc_data['snippet']
                    loc.description = loc_data['description']
                    loc.latitude = loc_data['latitude']
                    loc.longitude = loc_data['longitude']
                    loc.address = loc_data['address']
                    loc.save()

                # Rebuild scheduled items for this location
                loc.scheduleditem_set.all().delete()
                for item_data in loc_data.get('scheduled_items', []):
                    ScheduledItem.objects.create(
                        name=item_data['name'],
                        description=item_data['description'],
                        start_time=start_time + timedelta(hours=item_data['hours_delta']),
                        location=loc,
                        event=event,
                        user=user,
                    )

            # Remove locations that are no longer in the fixture
            for name, loc in existing_location_names.items():
                if name not in seen_names:
                    loc.delete()

            # Rebuild notifications
            event.notification_set.all().delete()
            for notif_data in event_data['notifications']:
                Notification.objects.create(
                    title=notif_data['title'],
                    body=notif_data['body'],
                    send_time=now - timedelta(hours=1),
                    sent=notif_data['sent'],
                    user=user,
                    event=event,
                )

        from events import drafts  # §4: the App Review samples' refresh goes straight to the phones
        for code in [e['event_code'] for e in self.EVENTS] + [SCHEDULE_ONLY_CODE]:
            ev = Event.objects.filter(event_code=code).first()
            if ev is not None and drafts.enabled(ev):
                drafts.publish(ev)
        self.stdout.write(self.style.SUCCESS('Test data seeded successfully.'))

    def _get_or_create_fixture_user(self):
        return fixture_user(self.FIXTURE_USERNAME, self.stdout)


def fixture_user(username='fixtureuser', stdout=None):
    user, created = User.objects.get_or_create(username=username)
    if created:
        user.set_unusable_password()
        user.save()
        if stdout is not None:
            stdout.write(f'Created fixture user: {username}')
    return user


# ---------------------------------------------------------------------------
# The schedule-only sample (API-034): one venue, rooms without pins, the map switched off
# ---------------------------------------------------------------------------

SCHEDULE_ONLY_CODE = 'LSPS2026'
SCHEDULE_ONLY_VENUE = 'Hyatt Regency Dallas, 300 Reunion Blvd E, Dallas, TX 75207'
SCHEDULE_ONLY_ROOMS = [
    # name, category, snippet
    ('Landmark Ballroom', 'Room', 'Keynotes, lunch and the reception (Lobby level)'),
    ('Cumberland A', 'Room', 'Strategy track (Atrium level)'),
    ('Cumberland B', 'Room', 'Research track (Atrium level)'),
    ('Reunion C', 'Room', 'Growth track (Ballroom level)'),
    ('Room 204', 'Room', 'Hands-on workshops (Level 2, bring a laptop)'),
    ('Exhibit Hall', 'Room', 'Sponsors, demos and coffee all day (Lobby level)'),
    ('Registration', 'Info', 'Badges, lost and found, help (Lobby)'),
]
_TRACKS = {'Cumberland A': 'strategy', 'Cumberland B': 'research', 'Reunion C': 'growth'}
# (start minutes after the event's start, length in minutes, room, name, tags, description, speaker)
SCHEDULE_ONLY_SESSIONS = [
    (0, 30, 'Registration', 'Registration and coffee', ['registration'], 'Pick up your badge in the lobby.', ''),
    # All day, so something is always on between the sessions (the gaps are the breaks).
    (30, 465, 'Exhibit Hall', 'Sponsor expo', ['expo'], 'Product demos, sponsor booths and coffee all day.', ''),
    (30, 45, 'Landmark Ballroom', 'Opening keynote: Products people keep', ['keynote'],
     'Why retention beats launch day, and what the best teams measure.', 'Dana Whitfield'),
    (90, 45, 'Cumberland A', 'Roadmaps without dates', ['talk'], 'Outcome roadmaps that leadership still trusts.',
     'Marcus Lee'),
    (90, 45, 'Cumberland B', 'Five interviews a week', ['talk'], 'A habit of continuous discovery, with templates.',
     'Priya Raman'),
    (90, 45, 'Reunion C', 'Pricing experiments that paid off', ['talk'], 'Three pricing tests and what they taught.',
     'Tom Alvarez'),
    (90, 90, 'Room 204', 'Workshop: Story mapping', ['workshop'], 'Map a release with sticky notes and real users.',
     'Jen Okafor'),
    (150, 45, 'Cumberland A', 'Saying no to the big customer', ['talk'], 'Keeping focus when revenue asks you not to.',
     'Alicia Moreno'),
    (150, 45, 'Cumberland B', 'Survey design for skeptics', ['talk'], 'Questions that give you answers you can use.',
     'Ben Carter'),
    (150, 45, 'Reunion C', 'Onboarding teardown', ['talk'], 'Live critique of five onboarding flows.', 'Sam Nguyen'),
    (210, 60, 'Landmark Ballroom', 'Lunch', ['meal'], 'Buffet lunch; vegetarian and gluten-free tables marked.', ''),
    (270, 45, 'Cumberland A', 'From strategy to sprint', ['talk'], 'Turning bets into a team\'s next two weeks.',
     'Laura Kim'),
    (270, 45, 'Cumberland B', 'Usability testing on a budget', ['talk'], 'Hallway tests that still hold up.',
     'Omar Haddad'),
    (270, 45, 'Reunion C', 'Activation metrics that matter', ['talk'], 'Find the moment users get it.', 'Chris Patel'),
    (270, 90, 'Room 204', 'Workshop: Writing a one-page spec', ['workshop'], 'Bring a feature; leave with a spec.',
     'Grace Liu'),
    (330, 45, 'Cumberland A', 'Platform or product?', ['talk'], 'When to build for other teams.', 'Ravi Shah'),
    (330, 45, 'Cumberland B', 'Data you already have', ['talk'], 'Support tickets and sales notes as research.',
     'Emma Rossi'),
    (330, 45, 'Reunion C', 'Pricing pages that convert', ['talk'], 'Layouts, anchors and plans, tested.',
     'Diego Fernandez'),
    (390, 45, 'Cumberland A', 'Panel: Leading product teams', ['panel'], 'Four leaders on hiring, rituals and focus.',
     ''),
    (390, 45, 'Cumberland B', 'Research ops for small teams', ['talk'], 'Recruiting, consent and a shared library.',
     'Hannah Brooks'),
    (390, 45, 'Reunion C', 'Growth loops in practice', ['talk'], 'Loops that worked and two that didn\'t.',
     'Kevin Zhao'),
    (450, 45, 'Landmark Ballroom', 'Closing keynote: The next ten years', ['keynote'],
     'What changes for product teams, and what doesn\'t.', 'Maya Johnson'),
    (495, 105, 'Landmark Ballroom', 'Reception', ['social'], 'Drinks and snacks; meet the speakers.', ''),
]
SCHEDULE_ONLY_UPDATES = [
    # (minutes after the start, title, body)
    (5, 'Welcome to the summit!', 'Badges are at Registration in the lobby. Coffee is on until the keynote.'),
    (85, 'Room change', 'Pricing experiments that paid off is in Reunion C (not Cumberland B).'),
    (170, 'Lunch at 12:30', 'Lunch is served in the Landmark Ballroom after the morning sessions.'),
]


def seed_schedule_only(user=None, now=None):
    """Upsert LSPS2026: a one-day product conference at one hotel, started 3 hours ago (rounded to the hour), its
    rooms without coordinates, the map switched off (display_config `map: false`), the event's own pin kept (nearby
    search). Rows are updated by name, so ids stay put and phones that joined keep their hearts."""
    from events.models import Event, Location, Notification, ScheduledItem
    user = user or fixture_user()
    now = now or timezone.now()
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    end = start + timedelta(minutes=max(m + length for m, length, *_ in SCHEDULE_ONLY_SESSIONS))
    event, _ = Event.objects.update_or_create(
        event_code=SCHEDULE_ONLY_CODE,
        defaults={
            'name': 'Lone Star Product Summit',
            'description': 'A one-day conference for product managers and designers: keynotes, three tracks and '
                           'hands-on workshops, all under one roof.',
            'latitude': '32.77450000000000000000', 'longitude': '-96.80850000000000000000',
            'address': SCHEDULE_ONLY_VENUE, 'start_time': start, 'end_time': end, 'timezone': 'America/Chicago',
            'paid': False, 'public': True, 'user': user,
            'display_config': {'map': False},  # API-034: schedule only
            'context': {
                'about': 'One day, one hotel: keynotes in the Landmark Ballroom, three tracks in Cumberland A, '
                         'Cumberland B and Reunion C, and workshops in Room 204.',
                'getting_there': 'The Hyatt Regency is next to Reunion Tower; the DART Union Station stop is across '
                                 'the street. Valet and self-parking at the hotel.',
                'faq': [{'q': 'Where do I get my badge?', 'a': 'At Registration in the lobby, from 30 minutes '
                                                                'before the opening keynote.'},
                        {'q': 'Is there Wi-Fi?', 'a': 'Yes: network LSPS, password product2026.'},
                        {'q': 'Are workshops first come, first served?', 'a': 'Yes, Room 204 seats 40.'}],
            },
        },
    )
    rooms = {}
    for i, (name, category, snippet) in enumerate(SCHEDULE_ONLY_ROOMS):
        rooms[name], _ = Location.objects.update_or_create(
            event=event, name=name,
            defaults={'category': category, 'snippet': snippet, 'description': snippet, 'address': '',
                      'latitude': None, 'longitude': None, 'sort_order': i, 'hidden': False, 'user': user,
                      'tags': [_TRACKS[name]] if name in _TRACKS else []})
    event.location_set.exclude(name__in=list(rooms)).delete()
    names = []
    for minutes, length, room, name, tags, description, speaker in SCHEDULE_ONLY_SESSIONS:
        names.append(name)
        context = {'performers': [{'name': speaker}]} if speaker else {}
        ScheduledItem.objects.update_or_create(
            event=event, name=name,
            defaults={'description': description, 'location': rooms[room], 'user': user, 'hidden': False,
                      'start_time': start + timedelta(minutes=minutes),
                      'end_time': start + timedelta(minutes=minutes + length),
                      'tags': tags + ([_TRACKS[room]] if room in _TRACKS else []), 'context': context})
    event.scheduleditem_set.exclude(name__in=names).delete()
    titles = []
    for minutes, title, body in SCHEDULE_ONLY_UPDATES:
        titles.append(title)
        at = min(start + timedelta(minutes=minutes), now)
        Notification.objects.update_or_create(
            event=event, title=title,
            defaults={'body': body, 'send_time': at, 'sent': True, 'sent_at': at, 'user': user})
    event.notification_set.exclude(title__in=titles).delete()
    return event


def keep_schedule_only_current(now=None):
    """Re-seed LSPS2026 when it has ended or ends within 2 hours (only where seed_test_data made it). True = done."""
    from events import drafts
    from events.models import Event
    now = now or timezone.now()
    event = Event.objects.filter(event_code=SCHEDULE_ONLY_CODE).first()
    if event is None or (event.end_time and event.end_time - now > timedelta(hours=2)):
        return False
    event = seed_schedule_only(event.user, now)
    if drafts.enabled(event):
        drafts.publish(event)
    return True
