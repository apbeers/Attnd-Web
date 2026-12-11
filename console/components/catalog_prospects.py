"""Prospects as console components (staff only, A19): drawn once for the Prospects pages' rows and the full-screen
canvas / chat. Access is unchanged: `audience='staff', permission='prospects.view_prospect'` keeps every one of them (and their tools) away from everyone
else (Http404, absent from the show tool and the canvas). Contact rules are kept: every contact shows its source
page, do-not-contact contacts never show an email or phone here, Attnd never emails prospects.
"""

from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from console.components import component, form_json
from console.components.catalog import fmt

PK = {'pk': 'prospect_id'}


def _staff(user):
    if not (getattr(user, 'is_authenticated', False) and user.has_perm('prospects.view_prospect')):
        raise Http404


def _expand_prospects(user, **_):
    from prospects.models import Prospect
    _staff(user)
    from django.db.models import Count
    qs = (Prospect.objects.exclude(status__in=[Prospect.DISMISSED, Prospect.LOST]).select_related('event')
          .annotate(n_contacts=Count('contacts')).order_by('-fit_score', 'start_date', 'id')[:300])
    return [{'prospect_id': p.pk, 'prospect': p} for p in qs]


def fmt_day(day):
    return f'{day:%a %b %-d, %Y}' if day else ''


def _dates(p):
    if not p.start_date:
        return ''
    if p.end_date and p.end_date != p.start_date:
        return f'{p.start_date:%b %-d} – {p.end_date:%b %-d, %Y}'
    return f'{p.start_date:%b %-d, %Y}'


@component('prospect_row', 'Prospect', 'A prospect (an upcoming event that suits the app, staff only).',
           help='Name, dates, city, fit score, pipeline status, contacts; Create test event (asks to confirm). With '
                'no ids: the open prospects by fit.',
           ids=('prospect_id',), expand=_expand_prospects, detail='prospect_detail',
           audience='staff', permission='prospects.view_prospect', kwarg_map=PK, actions=(('create_test_event', 'Create test event'),),
           page=lambda ids: reverse('prospects:detail', args=[ids['prospect_id']]),
           chat_only='The Prospects page is a bulk-select table; the canvas lists rows.')
def prospect_row(user, prospect_id=None, prospect=None):
    from prospects.models import Prospect
    _staff(user)
    p = prospect or Prospect.objects.filter(pk=prospect_id).select_related('event').first()
    if p is None:
        raise Http404
    actions = [] if p.event_id else [{'name': 'create_test_event', 'style': 'outline'}]
    home = {}
    if p.event_id and p.event.home_featured:  # the attnd.app home page gallery (feature_on_home)
        from home import onboarding
        status = onboarding.gallery_status(p.event)
        home = {'home_featured': True, 'home_showing': status['qualifies'], 'home_why_not': '; '.join(status['why_not'])}
    return {'id': p.pk, 'name': p.name, 'organizer': p.organizer, 'dates': _dates(p), 'city': p.city,
            'venue': p.venue, 'fit': p.fit_score, 'status': p.get_status_display(), 'status_key': p.status,
            'contacts': p.n_contacts if hasattr(p, 'n_contacts') else p.contacts.count(), 'event_name': p.event.name if p.event_id else '',
            'organization': p.organization, 'follow_up': fmt_day(p.next_follow_up), 'follow_up_note': p.follow_up_note,
            'views': p.view_count, **home,
            'url': reverse('prospects:detail', args=[p.pk]), 'actions': actions}


@component('prospect_detail', 'Prospect detail', 'One prospect (staff only).',
           help='Summary, why it fits, links, contacts (each with the page it came from; do-not-contact honoured), '
                'activity, status and notes, Create test event.',
           ids=('prospect_id',), audience='staff', permission='prospects.view_prospect', kwarg_map=PK,
           actions=(('save_prospect', 'Save'), ('create_test_event', 'Create test event'),
                    ('toggle_prospect_contact_dnc', 'Do not contact'), ('remove_prospect_contact', 'Remove'),
                    ('set_prospect_follow_up', 'Save follow-up'), ('hand_over_test_event', 'Hand over'),
                    ('feature_on_home', 'Show on the home page'), ('set_home_card_cities', 'Save city'),
                    ('pitch_page_link', 'Make pitch page link'), ('revoke_pitch_page_link', 'Revoke link')),
           page=lambda ids: reverse('prospects:detail', args=[ids['prospect_id']]))
def prospect_detail(user, prospect_id=None, prospect=None):
    from console.components import get, resolve_actions
    from prospects.models import Prospect
    _staff(user)
    p = prospect or Prospect.objects.filter(pk=prospect_id).select_related('event').first()
    if p is None:
        raise Http404
    from prospects import followups, testing
    job = testing.active_job(p)
    ids = {'prospect_id': p.pk}
    contacts = []
    for c in p.contacts.order_by('id'):
        row = {'id': c.pk, 'name': c.name or c.organization or 'Contact', 'role': c.role, 'organization': c.organization,
               'email': '' if c.do_not_contact else c.email, 'phone': '' if c.do_not_contact else c.phone,
               'website': '' if c.do_not_contact else c.website, 'profile': '' if c.do_not_contact else c.profile_url,
               'source': c.source_url, 'dnc': c.do_not_contact,
               'actions': [{'name': 'toggle_prospect_contact_dnc', 'style': 'outline',
                            'label': 'Contactable again' if c.do_not_contact else 'Do not contact',
                            'fields': {'contact': c.pk}}]}
        if not c.do_not_contact:  # a do-not-contact contact stays: it keeps the address blocked
            row['actions'].append({'name': 'remove_prospect_contact', 'style': 'danger', 'fields': {'contact': c.pk},
                                   'confirm_text': 'Remove this contact?'})
        row['actions'] = [dict(a, **{k: v for k, v in r.items() if k != 'name'}) for a, r in
                          zip(row['actions'], resolve_actions(get('prospect_detail'), ids, row['actions']))]
        contacts.append(row)
    actions = [a for c in contacts for a in c['actions']]
    if not p.event_id and not job and p.urls:
        actions.append({'name': 'create_test_event', 'style': 'secondary', 'icon': 'plus'})
    actions.append({'name': 'set_prospect_follow_up', 'style': 'outline'})
    handover_to = next((c for c in contacts if c['email'] and not c['dnc']), None)
    if p.event_id and p.event.testing_only and handover_to and p.status not in ('lost', 'dismissed'):
        actions.append({'name': 'hand_over_test_event', 'style': 'primary', 'label': f'Hand over to {handover_to["email"]}',
                        'fields': {'email': handover_to['email']},
                        'confirm_text': f'Hand this event to {handover_to["email"]} as its owner? It stops being a '
                                        'test copy; the free phone limit stays. Attnd emails nobody.'})
    home = None
    if p.event_id and (p.event.testing_only or p.event.home_featured):
        from home import onboarding
        home = onboarding.gallery_status(p.event)
        on = not p.event.home_featured
        actions.append({'name': 'feature_on_home', 'style': 'outline', 'icon': 'globe' if on else 'close',
                        'label': 'Show on the home page' if on else 'Take off the home page',
                        'fields': {'event_ids': p.event_id, 'featured': 'yes' if on else 'no'},
                        'confirm_text': ('Show this test event on the attnd.app home page (public, with Claim it), '
                                         'whatever its start date?' if on else
                                         'Stop featuring this test event on the attnd.app home page?')})
        city, source = onboarding.card_city(p.event)  # the card's city (set_home_card_cities overrides it)
        home = {**home, 'city': city, 'city_source': source, 'city_override': p.event.home_city}
        actions.append({'name': 'set_home_card_cities', 'style': 'outline', 'fields': {'event_id': p.event_id}})
    from prospects import pitch_page
    pitch_link = pitch_page.summary(p)  # the pitch page, attnd.app/for/<token>/ (pitch_page_link)
    if pitch_link and pitch_link['url']:
        actions.append({'name': 'revoke_pitch_page_link', 'style': 'danger',
                        'confirm_text': 'Revoke this pitch page link? Anyone who opens it sees “This link has ended”.'})
    elif pitch_link and pitch_link['can_create']:
        actions.append({'name': 'pitch_page_link', 'style': 'outline', 'icon': 'globe'})
    with timezone.override(timezone.get_current_timezone()):
        activity = [{'when': fmt(a.created_at, 'M j, g:i A'), 'text': a.text, 'who': a.user.email if a.user_id else 'Attnd'}
                    for a in p.activity.select_related('user')[:12]]
        pitches = [{'when': fmt(d.created_at, 'M j, g:i A'), 'to': d.to, 'subject': d.subject, 'body': d.body}
                   for d in p.pitch_drafts.all()[:3]]
    return {
        'event_code': p.event.event_code if p.event_id else '', 'can_see_qr': bool(p.event_id and (
            p.event.user_id == user.pk or user.is_superuser)),
        'qr_url': reverse('console:event_qr', args=[p.event_id]) if p.event_id else '',
        'importing_url': reverse('console:job', args=[job.pk]) if job else '',
        'import_error': p.ingest_job.error if p.ingest_job_id and p.ingest_job.status == 'failed' else '',
        'link_count': len(p.urls or []),
        'first_run': p.first_seen_run_id, 'first_run_url': reverse('prospects:run', args=[p.first_seen_run_id]) if p.first_seen_run_id else '',
        'id': p.pk, 'name': p.name, 'organizer': p.organizer, 'summary': p.summary, 'dates': _dates(p), 'city': p.city,
        'venue': p.venue, 'fit': p.fit_score, 'reasons': list(p.fit_reasons or [])[:6], 'traits': list(p.traits or [])[:8],
        'links': list(p.urls or [])[:5], 'status': p.status, 'statuses': [{'value': v, 'label': lbl} for v, lbl in
                                                                          Prospect.STATUS_CHOICES],
        'notes': p.notes, 'event_name': p.event.name if p.event_id else '',
        'event_url': reverse('console:event', args=[p.event_id]) if p.event_id else '',
        'save_url': reverse('prospects:detail', args=[p.pk]), 'contacts': contacts, 'activity': activity,
        'pitches': pitches, 'organization': p.organization,
        'follow_up': p.next_follow_up.isoformat() if p.next_follow_up else '',
        'follow_up_label': fmt_day(p.next_follow_up), 'follow_up_note': p.follow_up_note,
        'follow_up_due': bool(p.next_follow_up and p.next_follow_up <= followups.today()),
        'views': {'count': p.view_count, 'first': fmt(p.first_viewed_at, 'M j, g:i A') if p.first_viewed_at else '',
                  'last': fmt(p.last_viewed_at, 'M j, g:i A') if p.last_viewed_at else ''},
        'handover': {'email': p.handover_email, 'when': fmt(p.handed_over_at, 'M j, g:i A'),
                     'accepted': bool(p.handover_accepted_at)} if p.handed_over_at else None,
        'home': home, 'pitch_page': pitch_link, 'actions': actions,
    }


def _expand_runs(user, **_):
    from prospects.models import ProspectRun
    _staff(user)
    return [{'prospect_run_id': r.pk, 'run': r} for r in ProspectRun.objects.order_by('-created_at')[:10]]


@component('prospect_run_row', 'Discovery run', 'A prospect discovery run (staff only): when, status, found / new / '
           'updated, cost. With no ids: the latest runs.', ids=('prospect_run_id',), expand=_expand_runs,
           audience='staff', permission='prospects.view_prospect', page=lambda ids: reverse('prospects:run', args=[ids['prospect_run_id']]),
           chat_only='The Runs page is a table with more columns; the canvas lists rows.')
def prospect_run_row(user, prospect_run_id=None, run=None):
    from prospects.models import ProspectRun
    _staff(user)
    r = run or ProspectRun.objects.filter(pk=prospect_run_id).first()
    if r is None:
        raise Http404
    return {'id': r.pk, 'name': f'Run {r.pk}', 'when': fmt(r.created_at, 'M j, g:i A'), 'status': r.get_status_display(),
            'running': r.status in (ProspectRun.QUEUED, ProspectRun.RUNNING), 'found': r.found, 'new': r.new,
            'updated': r.updated, 'cost': f'{r.cost_usd:.2f}', 'error': r.error[:200],
            'url': reverse('prospects:run', args=[r.pk])}


@component('prospect_settings_form', 'Prospect settings', 'Prospect discovery settings (staff only): region, time '
           'zone, themes, how far ahead, events per run, the schedule; Run now.', ids=(), audience='staff', permission='prospects.view_prospect',
           actions=(('run_prospect_discovery', 'Run now'),), page=lambda ids: reverse('prospects:settings'),
           renders=('save_prospect_settings',))
def prospect_settings_form(user, form=None):
    from django.conf import settings

    from prospects import discover
    from prospects.models import ProspectSettings
    from prospects.views import SettingsForm
    _staff(user)
    conf = ProspectSettings.load()
    form = form or SettingsForm(instance=conf)
    data = form_json(form, ['region', ('grid', 'timezone', 'horizon_days'), 'themes', 'max_candidates',
                            ('grid', 'schedule_enabled', 'interval_days')],
                     action=reverse('prospects:settings'), submit=[{'label': 'Save', 'style': 'primary'}])
    return {'name': 'Prospect settings', 'form': data, 'running': bool(discover.running_run()),
            'spent': f'{discover.spent_today():.2f}', 'cap': f'{discover._daily_cap():.2f}',
            'actions': [] if discover.running_run() else [{'name': 'run_prospect_discovery', 'style': 'primary'}]}


@component('prospect_funnel', 'Sales funnel', 'The prospects funnel (staff only).',
           help='Found → test event → pitched → replied → handed over → paid, as counts and conversion, for the last '
                '30 days, 90 days and all time, and the pipeline statuses.',
           ids=(), audience='staff', permission='prospects.view_prospect',
           page=lambda ids: reverse('prospects:pipeline'))
def prospect_funnel(user):
    from prospects import funnel
    _staff(user)
    data = funnel.stats(user)
    labels = {'last_30_days': 'Last 30 days', 'last_90_days': 'Last 90 days', 'all_time': 'All time'}
    windows = [{'key': k, 'label': labels[k], **w} for k, w in data['windows'].items()]
    for w in windows:
        top = max((s['count'] for s in w['stages']), default=0) or 1
        for s in w['stages']:
            s['bar'] = round(100 * s['count'] / top)
        w['statuses'] = [x for x in w['statuses'] if x['count']]
    return {'name': 'Sales funnel', 'windows': windows, 'note': data['note'], 'url': reverse('prospects:pipeline')}
