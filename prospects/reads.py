"""The prospects pipeline as reads (``@capability``, docs/web/capabilities.md; staff with Prospects): the chat, MCP and
the gateway run them as the person. Every change still goes through the registered console actions.

list_prospects · list_do_not_contact · find_prospect_duplicates · sales_playbook · prospect_follow_ups ·
prospect_funnel
"""

from agent.registry import capability

PERM = 'prospects.view_prospect'
AREA = 'prospects'


def _obj(props=None, required=()):
    return {'type': 'object', 'additionalProperties': False, 'properties': props or {}, 'required': list(required)}


@capability(
    'list_prospects', "The prospects pipeline as data: each prospect's pk, status, test event, home page card, "
                      'contacts and follow-up.', PERM,
    _obj({'q': {'type': 'string', 'description': 'Search name, organizer, organization, city or contact'},
          'organizer': {'type': 'string', 'description': 'Only this partner organization / organizer (all its events)'},
          'due': {'type': 'boolean', 'description': 'Only prospects whose follow-up is due today or overdue'},
          'status': {'type': 'string', 'description': 'A pipeline status, or "open" (not lost or dismissed)'},
          'limit': {'type': 'integer', 'description': 'At most this many (default 50, max 200)'}}),
    title='Prospects', area=AREA, exposure='core',
    help="Staff. The pk is what the prospect tools such as draft_prospect_pitch and save_prospect take; also name, "
         'organizer, city, fit, its test event code and id (test_event_id: what feature_on_home takes), home_page '
         '(featured on the attnd.app home page, whether it can show there now and why not, card_city: the city its '
         'card shows and city_source; set_home_card_cities overrides it), contacts (id, name, role, email; '
         'do-not-contact ones without their details), can_pitch, organization, next follow-up, test event opens ("the '
         'organizer looked") and the handover.')
def list_prospects(user, a):
    from prospects import summary
    limit = a.get('limit') if isinstance(a.get('limit'), int) else 50
    return summary.rows(user, str(a.get('q') or '')[:100], str(a.get('status') or ''), limit,
                        organizer=str(a.get('organizer') or '')[:100], due=a.get('due') is True)


@capability('list_do_not_contact', 'The do-not-contact list to check before any outreach email.', PERM,
            _obj({'email': {'type': 'string', 'description': 'Check this address'}}),
            help='Every blocked address, or with `email` whether that one is blocked.', area=AREA, exposure='core')
def list_do_not_contact(user, a):
    from prospects import summary
    return summary.do_not_contact(user, str(a.get('email') or ''))


@capability('find_prospect_duplicates', 'Before create_prospect: existing prospects that look like this event.', PERM,
            _obj({'name': {'type': 'string', 'description': 'The event name'},
                  'website': {'type': 'string', 'description': 'The official website'},
                  'start_date': {'type': 'string', 'description': 'YYYY-MM-DD of the next occurrence (narrows the name '
                                                                  'match to that year)'}}),
            help='Matched by website (normalized, as discovery does) or by name (+ start year). Each with its pk, '
                 'status, dates, website and what matched.', area=AREA, exposure='core')
def find_prospect_duplicates(user, a):
    from prospects import manual
    return manual.find(user, str(a.get('name') or ''), str(a.get('website') or ''), str(a.get('start_date') or ''))


@capability('sales_playbook', 'Read this first for prospecting and sales: the sales playbook, as the deployed code has '
                              'it.', PERM, _obj(),
            help='Who we sell to, the offer and pricing, the daily and weekly loop, the email rules.', area=AREA,
            exposure='core')
def sales_playbook(user, a):
    from prospects import playbook
    return playbook.tool(user)


@capability('prospect_follow_ups', 'Sales follow-ups due today or overdue (oldest first).', PERM, _obj(),
            help="Each prospect's pk, due date, note, last pitch, test event opens and whether anyone is still "
                 'contactable. Check list_do_not_contact before writing; log what you send with log_pitch.', area=AREA,
            exposure='core')
def prospect_follow_ups(user, a):
    from prospects import followups
    return followups.due(user)


@capability('prospect_funnel', 'The sales funnel: found → test event → pitched → replied → handed over → paid.', PERM,
            _obj(), help='Counts and conversion for the last 30 days, 90 days and all time (prospects found in the '
                         'window), and the pipeline statuses. As a card: show_component prospect_funnel.', area=AREA,
            exposure='core')
def prospect_funnel(user, a):
    from prospects import funnel
    return funnel.stats(user)
