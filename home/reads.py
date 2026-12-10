"""The public home page as a read (``@capability``, docs/web/capabilities.md; staff with Prospects)."""

from agent.registry import capability


@capability(
    'preview_home_page', 'The attnd.app home page gallery ("See it live") as a visitor there sees it.',
    'prospects.view_prospect',
    {'type': 'object', 'additionalProperties': False,
     'properties': {'latitude': {'type': 'number'}, 'longitude': {'type': 'number'}}},
    area='prospects', exposure='core',
    help='The "Happening near" cards in page order (name, dates, city with city_source: override / locality (the '
         "prospect's city) / address, miles, featured) and the showcase cards. A wrong or missing city: "
         'set_home_card_cities. Give latitude/longitude for a visitor there (Fort Worth: 32.75, -97.33; the page rounds '
         'to 0.1°, and only events within 150 miles show); leave them out for a visitor whose location is unknown (no '
         'distance filter).')
def preview_home_page(user, args):
    from home import onboarding
    lat, lng = args.get('latitude'), args.get('longitude')
    near = None
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return {'error': 'latitude must be -90..90 and longitude -180..180'}
        near = (round(float(lat), 1), round(float(lng), 1))
    return onboarding.preview(near)
