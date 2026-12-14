"""Parking the event's text mentions becomes a location (owner, Dec 14, 2026: "If there is parking at an event, add it
as a location"), and the pages' off-site links reach the extraction (API-036). Realistic cases from real imports."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from scrape import crawler, service


def place(name, category='Venue', address=''):
    return {'name': name, 'category': category, 'address': address}


class ParkingFromContextTests(TestCase):
    def test_third_thursday_area_wide_parking_said_only_in_getting_there(self):
        # Production event 238's text (thirdthursdayftw.org): the model put parking in getting_there and the FAQ only.
        data = {'name': 'Third Thursday', 'locations': [place('Our Taphouse'), place('Gallery 440')],
                'context': {'getting_there': "Free parking is located throughout the village. Trinity Metro's T&P "
                                             "Station is located just blocks from the action.",
                            'faq': [{'q': 'Where is parking?', 'a': 'Free parking is located throughout the village.'}]}}
        self.assertEqual(service.parking_from_context(data), 1)
        lot = data['locations'][-1]
        self.assertEqual((lot['name'], lot['category'], lot['snippet']),
                         ('Parking', 'Parking', 'Free parking is located throughout the village.'))
        self.assertIsNone(lot['latitude'])  # never made up; "throughout" keeps it unpinned in the places step
        self.assertIsNone(lot['longitude'])
        self.assertIn('throughout', lot['description'])
        self.assertEqual(service.parking_from_context(data), 0)  # once

    def test_artsgoggle_named_lots_with_addresses(self):
        # ArtsGoggle's maps page (round 2 fixture): three lots and a rideshare lot that is not parking.
        data = {'name': 'ArtsGoggle', 'locations': [place('West Stage', 'Stage')], 'context': {
            'getting_there': 'Free parking: P1 UT Southwestern, 600 S Main St. P2 T&P Station, 200 W Vickery Blvd. '
                             'P6 Magnolia Green Garage, 1201 Alston Ave. Rideshare pickup: One Safe Place lot, 1100 '
                             'Hemphill St.'}}
        self.assertEqual(service.parking_from_context(data), 3)
        lots = [(loc['name'], loc['address'], loc['category']) for loc in data['locations'][1:]]
        self.assertEqual(lots, [('P1 UT Southwestern', '600 S Main St', 'Parking'),
                                ('P2 T&P Station', '200 W Vickery Blvd', 'Parking'),
                                ('P6 Magnolia Green Garage', '1201 Alston Ave', 'Parking')])

    def test_a_garage_in_a_sentence_and_its_amenity_points_at_it(self):
        data = {'locations': [], 'context': {
            'amenities': [{'kind': 'parking', 'name': 'Free parking', 'location_name': None, 'note': ''}],
            'getting_there': 'Free admission; free parking in the Granite Place garage, 550 Reserve St.'}}
        self.assertEqual(service.parking_from_context(data), 1)
        self.assertEqual(data['locations'][0]['name'], 'Granite Place garage')
        self.assertEqual(data['locations'][0]['snippet'], 'Free parking in the Granite Place garage, 550 Reserve St.')

    def test_no_parking_and_existing_parking_add_nothing(self):
        none = {'locations': [], 'context': {'getting_there': 'There is no parking at the venue; take the train.'}}
        self.assertEqual(service.parking_from_context(none), 0)
        have = {'locations': [place('Overflow Parking', 'Parking')],
                'context': {'faq': [{'q': 'Parking?', 'a': 'Park in the overflow lot, $10.'}]}}
        self.assertEqual(service.parking_from_context(have), 0)
        # A refresh whose output left the lot out: CURRENT DATA has it, so it is not made twice.
        refresh = {'locations': [], 'context': {'getting_there': 'Parking is $10 in the overflow lot.'}}
        current = {'locations': [{'id': 9, 'name': 'Overflow Parking', 'category': 'Parking'}]}
        self.assertEqual(service.parking_from_context(refresh, current), 0)

    def test_demo_text_keeps_the_named_lot_but_not_twice(self):
        data = {'locations': [place('Overflow Parking', 'Parking', 'Henderson St')], 'context': {
            'getting_there': 'There is no parking on Panther Island itself. Park at Overflow Parking, 1200 Henderson '
                             'St ($10) and take the shuttle.'}}
        self.assertEqual(service.parking_from_context(data), 0)


class ReadinessParkingTests(TestCase):
    def test_the_check_nudges_until_parking_is_a_place(self):
        from console.components.catalog_chat import checks
        from events.models import Event, Location
        user = User.objects.create_user('p', 'p@example.com', 'pw-long-enough-1')
        event = Event.objects.create(name='Fair', event_code='PARKCHK', user=user, start_time=timezone.now(),
                                     context={'getting_there': 'Free parking in the north lot.'})
        Location.objects.create(event=event, name='Main Stage', category='Stage')
        found = {c['key']: c for c in checks(event)}
        self.assertEqual(found['parking']['link'], 'Add parking')
        self.assertTrue(found['parking']['url'].endswith('?category=Parking'))
        Location.objects.create(event=event, name='North lot', category='Parking')
        self.assertNotIn('parking', {c['key'] for c in checks(event)})
        event.context = {'getting_there': 'There is no parking; take the bus.'}
        event.save()
        Location.objects.filter(category='Parking').delete()
        self.assertNotIn('parking', {c['key'] for c in checks(event)})
        from console.testing import TwoFactorClient
        client = TwoFactorClient()
        client.force_login(user)
        page = client.get(reverse('console:location_new', args=[event.pk]) + '?category=Parking', secure=True)
        self.assertContains(page, 'value="Parking"')


class PageLinksTests(TestCase):
    PAGE = ('<html><body><nav><a href="/schedule">Schedule</a></nav>'
            '<h3>Enchanted Cottage</h3><p>Folk duo.</p>'
            '<a href="https://www.instagram.com/enchantedcottage/" aria-label="Instagram"><svg></svg></a>'
            '<a href="https://www.facebook.com/sharer/sharer.php?u=https://tt.example/">Share</a>'
            '<h2>Sponsors</h2><a href="https://www.pnc.com/"><img src="/pnc.png" alt="PNC Bank"></a>'
            '<a href="mailto:hi@tt.example">Email us</a>'
            '<footer><a href="https://www.instagram.com/thirdthursdayftw">Follow us</a></footer></body></html>')

    def test_off_site_links_with_their_label_and_heading(self):
        seen = set()
        text = crawler.page_links(self.PAGE, 'https://tt.example/artists', seen)
        self.assertIn('[Links on this page]', text)
        self.assertIn('- Instagram (under “Enchanted Cottage”): https://www.instagram.com/enchantedcottage/', text)
        self.assertIn('- PNC Bank (under “Sponsors”): https://www.pnc.com/', text)
        self.assertIn('https://www.instagram.com/thirdthursdayftw', text)
        self.assertNotIn('sharer', text)
        self.assertNotIn('mailto', text)
        self.assertNotIn('/schedule', text)
        self.assertEqual(crawler.page_links(self.PAGE, 'https://tt.example/other', seen), '')  # listed once

    def test_links_the_sources_dont_have_are_dropped(self):
        content = ('## Source: https://tt.example/artists\n\nEnchanted Cottage\n[Links on this page]\n'
                   '- Instagram (under “Enchanted Cottage”): https://www.instagram.com/enchantedcottage/')
        data = {'context': {'involved': [{'name': 'PNC Bank', 'role': 'sponsor',
                                          'links': [{'title': 'Site', 'url': 'https://www.pnc.com/'}]}]},
                'schedule': [{'name': 'Live set', 'context': {'performers': [{'name': 'Enchanted Cottage', 'links': [
                    {'title': 'Instagram', 'url': 'https://instagram.com/enchantedcottage'},
                    {'title': 'Spotify', 'url': 'https://open.spotify.com/artist/made-up'}]}]}}]}
        self.assertEqual(service.links_in_sources(data, content), 2)
        self.assertEqual(data['schedule'][0]['context']['performers'][0]['links'],
                         [{'title': 'Instagram', 'url': 'https://instagram.com/enchantedcottage'}])
        self.assertEqual(data['context']['involved'][0]['links'], [])


class ImportPipelineTests(TestCase):
    def test_a_pasted_import_gets_the_parking_place_and_keeps_only_sourced_people_links(self):
        # Third Thursday's own text pasted as notes; the model (stubbed) left parking in getting_there only and gave
        # the organizer a made-up Facebook page next to the real Instagram one.
        text = ("Third Thursday: a free art crawl in South Main Village, 5-8 PM. Free parking is located throughout "
                "the village. Presented by Near Southside, Inc. https://www.instagram.com/nearsouthside/")
        extraction = service._normalize({
            'name': 'Third Thursday', 'locations': [{'name': 'Gallery 440', 'category': 'Gallery'}],
            'context': {'getting_there': 'Free parking is located throughout the village.',
                        'involved': [{'name': 'Near Southside, Inc.', 'role': 'organizer', 'note': '', 'links': [
                            {'title': 'Instagram', 'url': 'https://www.instagram.com/nearsouthside/'},
                            {'title': 'Facebook', 'url': 'https://www.facebook.com/nearsouthside'}]}]}})
        from unittest.mock import patch
        with patch.object(service, '_extract', return_value=extraction):
            data = service.scrape_event(text=text, enrich=False, crawl=False, details=False)
        parking = [loc for loc in data['locations'] if loc['category'] == 'Parking']
        self.assertEqual([loc['name'] for loc in parking], ['Parking'])
        self.assertEqual([link['url'] for link in data['context']['involved'][0]['links']],
                         ['https://www.instagram.com/nearsouthside/'])
