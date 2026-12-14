"""Prospects dashboard (staff only): /console/prospects/. Everyone else gets a 404; the console's two-factor
middleware already requires a strong second factor for staff. Page text from the web is untrusted: templates
escape it. Attnd never emails prospects; outreach is done by a person (CAN-SPAM, do-not-contact)."""

import csv
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from agent import summaries as S
from agent.registry import agent_action, param as P

from attnd.csv_export import csv_safe
from attnd.permissions import requires
from console import paging

staff_required = requires('prospects.view_prospect')  # the Staff role (attnd.permissions)
from prospects import discover, manual, testing
from scrape import jobs
from prospects.models import Prospect, ProspectActivity, ProspectContact, ProspectRun, ProspectSettings

SORTS = {'fit': ('-fit_score', 'start_date', 'id'), 'date': ('start_date', '-fit_score', 'id'),
         'newest': ('-created_at', 'id')}


class SettingsForm(forms.ModelForm):
    class Meta:
        model = ProspectSettings
        fields = ['region', 'timezone', 'themes', 'horizon_days', 'max_candidates', 'schedule_enabled',
                  'interval_days']
        widgets = {'region': forms.Textarea(attrs={'rows': 3}), 'themes': forms.Textarea(attrs={'rows': 10})}
        labels = {'horizon_days': 'Look ahead (days)', 'max_candidates': 'New events read per run',
                  'schedule_enabled': 'Run on a schedule', 'interval_days': 'Every (days)'}

    def clean_timezone(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        value = self.cleaned_data['timezone'].strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise forms.ValidationError('Use an IANA time zone such as America/Chicago.')
        return value

    def clean_horizon_days(self):
        return min(max(self.cleaned_data['horizon_days'], 1), 365)

    def clean_max_candidates(self):
        return min(max(self.cleaned_data['max_candidates'], 1), 200)

    def clean_interval_days(self):
        return min(max(self.cleaned_data['interval_days'], 1), 90)


def _filtered(request):
    qs = Prospect.objects.all()
    f = {k: request.GET.get(k, '').strip() for k in ('q', 'status', 'min_fit', 'since', 'until', 'contacts', 'sort',
                                                     'org')}
    if f['q']:
        q = f['q']
        from attnd.search import ids  # F3: full text + typo-tolerant trigram match
        found = ids(Prospect.objects.all(), q, {'name': 'A', 'organizer': 'A', 'venue': 'B', 'city': 'B',
                                                'notes': 'D'})
        contacts = ids(ProspectContact.objects.all(), q, {'name': 'A', 'organization': 'B'})
        found += list(ProspectContact.objects.filter(pk__in=contacts).values_list('prospect_id', flat=True))
        qs = qs.filter(Q(pk__in=found) | Q(contacts__email__icontains=q)).distinct()
    if f['status'] == 'open':
        qs = qs.exclude(status__in=[Prospect.DISMISSED, Prospect.LOST])
    elif f['status']:
        qs = qs.filter(status=f['status'])
    if f['min_fit'].isdigit():
        qs = qs.filter(fit_score__gte=int(f['min_fit']))
    since, until = parse_date(f['since']), parse_date(f['until'])
    if since:
        qs = qs.filter(Q(end_date__gte=since) | Q(end_date__isnull=True, start_date__gte=since))
    if until:
        qs = qs.filter(start_date__lte=until)
    if f['contacts'] == '1':
        qs = qs.filter(contacts__isnull=False).distinct()
    if f['org']:
        qs = qs.filter(Q(organization__icontains=f['org']) | Q(organizer__icontains=f['org']))
    return qs.order_by(*SORTS.get(f['sort'], SORTS['fit'])), f


@agent_action('create_test_events', 'Import selected prospects as testing-only events (AI import).',
              help='Big batches queue: a few import at a time, the rest wait (task_status shows each). A website '
                   "that can't be read falls back to the prospect's own details by itself; the prospect's start date "
                   'is the next edition.',
              ask='page',
              summary=S.create_test_events, fixed={'action': 'create_test_events'},
              params={'ids': P('array', 'prospect ids', items={'type': 'integer'}),
                      'from_prospect_fields': P('boolean', "true = import from each prospect's own details (name, "
                                                'dates, city, venue, summary, notes) instead of its website',
                                                nullable=True)},
              title='Started test event imports',
              example={'ids': ['$prospect:Magnolia Night Market'], 'from_prospect_fields': True})
@agent_action('dismiss_prospect', 'Dismiss prospects (status Dismissed): not a fit, gone, or not interested.',
              help="They stay in the list (so discovery doesn't add them again); delete_prospect is for mistakes "
                   'only.',
              fixed={'action': 'dismiss'}, params={'ids': P('array', 'prospect ids', items={'type': 'integer'})},
              title='Dismissed prospects',
              example={'ids': ['$prospect:Magnolia Night Market']})
@agent_action('set_prospects_status', 'Set the pipeline status of selected prospects.', fixed={'action': 'status'},
              params={'ids': P('array', 'prospect ids', items={'type': 'integer'}),
                      'status': P('string', 'the new status', enum=['new', 'reviewing', 'test_event_created',
                                                                    'contacted', 'interested', 'won', 'lost',
                                                                    'dismissed'])},
              title='Set prospect statuses', exposure='core',
              example={'ids': ['$prospect', '$prospect:Magnolia Night Market'], 'status': 'reviewing'})
@agent_action('prospects_list', 'The prospects pipeline (filters as ?q=, ?status=, ?sort=).', kind='read')
@staff_required
def prospect_list(request):
    if request.method == 'POST':
        return _bulk(request)
    qs, filters = _filtered(request)
    pager = paging.page(request, qs.select_related('event', 'ingest_job')
                        .prefetch_related(Prefetch('contacts', queryset=ProspectContact.objects.order_by('id')))
                        .annotate(contact_count=Count('contacts', distinct=True)))
    prospects = list(pager)
    counts = dict(Prospect.objects.values_list('status').annotate(n=Count('id')))
    return render(request, 'prospects/list.html', {
        'tab': 'prospects', 'prospects': prospects, 'filters': filters, 'statuses': Prospect.STATUS_CHOICES,
        'status_counts': [(v, label, counts[v]) for v, label in Prospect.STATUS_CHOICES if counts.get(v)],
        'total': sum(counts.values()), 'running': discover.running_run(),
        'export_query': request.GET.urlencode(), 'pager': pager})


def _selected(request):
    ids = [int(i) for i in request.POST.getlist('ids') if i.isdigit()]
    return list(Prospect.objects.filter(pk__in=ids))


def _bulk(request):
    action = request.POST.get('action', '')
    chosen = _selected(request)
    back = reverse('prospects:list') + ('?' + request.POST['back'] if request.POST.get('back') else '')
    if not chosen:
        messages.error(request, 'Select at least one prospect.')
        return redirect(back)
    if action == 'create_test_events':
        tz = ProspectSettings.load().timezone
        started, problems = 0, []
        for prospect in chosen:
            try:
                job = testing.create_test_event(prospect, request.user, tz,
                                                from_prospect_fields=bool(request.POST.get('from_prospect_fields')))
                started += 1
                warned = testing.unread_before(prospect, job)
                if warned:
                    problems.append(f'{prospect.name}: {warned}')
            except testing.CannotCreate as exc:  # Not logged: each prospect's reason is listed on the page
                problems.append(str(exc))
        if started:
            messages.success(request, f'{started} test event import(s) started, {jobs.MAX_RUNNING} at a time (the '
                                      'rest wait their turn). They show up in Your events (Testing only) when done.')
        for p in problems[:5]:
            messages.warning(request, p)
    elif action in ('status', 'dismiss'):
        status = Prospect.DISMISSED if action == 'dismiss' else request.POST.get('status', '')
        if status not in dict(Prospect.STATUS_CHOICES):
            messages.error(request, 'Choose a status.')
            return redirect(back)
        label = dict(Prospect.STATUS_CHOICES)[status]
        for prospect in chosen:
            if prospect.status != status:
                prospect.status = status
                prospect.save(update_fields=['status', 'updated_at'])
                ProspectActivity.objects.create(prospect=prospect, user=request.user, text=f'Status: {label}')
        messages.success(request, f'{len(chosen)} prospect(s) set to {label}.')
    else:
        messages.error(request, 'Unknown action.')
    return redirect(back)


@agent_action('save_prospect', "Save a prospect's status, notes and organization (a partner or organizer grouping "
              'whose events list together).', fixed={'action': 'save'},
              params={'status': P('string', 'pipeline status', nullable=True,
                                  enum=['new', 'reviewing', 'test_event_created', 'contacted', 'interested', 'won',
                                        'lost', 'dismissed']),
                      'notes': P('string', 'notes (replaces them)', nullable=True),
                      'organization': P('string', 'partner organization / organizer grouping (e.g. a downtown '
                                                  'association); empty clears it', nullable=True)},
              title='Saved a prospect', exposure='core',
              example={'pk': '$prospect', 'status': 'contacted', 'notes': 'Sam asked for a call after the holidays.'})
@agent_action('set_prospect_follow_up', "Set a prospect's next follow-up date (and a short note), or clear it. "
              'log_pitch sets it by itself after a sent pitch.', fixed={'action': 'follow_up'},
              params={'date': P('string', 'YYYY-MM-DD; empty or null clears the follow-up', nullable=True),
                      'note': P('string', 'what to follow up on (≤ 200 characters)', nullable=True)},
              title='Set a follow-up', exposure='core',
              example={'pk': '$prospect', 'date': '2027-01-15', 'note': 'Call Sam after the holidays'})
@agent_action('hand_over_test_event', "Hand a prospect's testing-only event to its organizer.",
              help='Invites the email as the owner (the event becomes theirs when they sign up or sign in with it; '
                   'at once for an existing account), clears testing-only, keeps it unpaid with the free phone '
                   'limit, marks the prospect Claimed. Attnd emails nobody: send them the sign-up link yourself.',
              ask='always',
              summary=S.hand_over_test_event, fixed={'action': 'handover'},
              params={'email': P('string', "the organizer's email (the new owner)")},
              title='Handed over a test event', exposure='core',
              example={'pk': '$prospect', 'email': '$email:contributor'})
@agent_action('create_test_event', 'Import one prospect as a testing-only event (AI import).',
              help='Sources: its website (default), or source_url, pasted source_text, or from_prospect_fields (its '
                   "own name, dates, city, venue, summary, notes); a website that can't be read falls back to its "
                   "details by itself. The prospect's start date is the next edition (the event is moved to it). "
                   'replace = import again for a prospect that has a test event (the new one keeps the join code; '
                   'the old one is archived).',
              summary=S.create_test_event, fixed={'action': 'create_test_event'},
              params={'source_url': P('string', 'another page to import from instead of the website', nullable=True),
                      'source_text': P('string', 'pasted text about the event (schedule, places, dates)',
                                       nullable=True),
                      'from_prospect_fields': P('boolean', "true = import from the prospect's own details",
                                                nullable=True),
                      'replace': P('boolean', 'true = replace its existing test event (not once handed over)',
                                   nullable=True)},
              title='Started a test event import', exposure='core',
              example={'pk': '$prospect:Magnolia Night Market', 'from_prospect_fields': True})
@agent_action('align_test_event_dates', "Move a prospect's test event and its schedule to the prospect's start date.",
              help="Move a prospect's test event and its schedule to the prospect's start date (the next edition; "
                   "times of day kept, in the event's time zone), e.g. when the import found last year's dates. Undo "
                   'reverses it.',
              fixed={'action': 'align_dates'},
              title='Moved a test event to its next dates',
              example={'pk': '$prospect'})
@agent_action('toggle_prospect_contact_dnc', 'Mark a prospect contact do-not-contact (value "on"), or contactable '
              'again ("off"); without a value it flips.', fixed={'action': 'dnc'},
              params={'contact': P('integer', 'the contact id'),
                      'value': P('string', 'on = do not contact, off = contactable', nullable=True, enum=['on', 'off'])},
              title='Changed do-not-contact',
              example={'pk': '$prospect', 'contact': '$contact:Sam Lee', 'value': 'on'})
@agent_action('remove_prospect_contact', 'Remove a prospect contact (typos, wrong person). Refused for a '
              'do-not-contact contact: it is what keeps the address blocked.', ask='always',
              fixed={'action': 'delete_contact'}, params={'contact': P('integer', 'the contact id')},
              title='Removed a contact',
              example={'pk': '$prospect', 'contact': '$contact:Sam Lee'})
@agent_action('prospect_page', 'One prospect: details, contacts, activity.', kind='read')
@staff_required
def prospect_detail(request, pk):
    prospect = get_object_or_404(Prospect.objects.select_related('event', 'ingest_job', 'first_seen_run'), pk=pk)
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'save':
            status = request.POST.get('status', prospect.status)
            if status in dict(Prospect.STATUS_CHOICES) and status != prospect.status:
                prospect.status = status
                ProspectActivity.objects.create(prospect=prospect, user=request.user,
                                                text=f'Status: {prospect.get_status_display()}')
            notes = request.POST.get('notes', prospect.notes)[:10000]
            if notes != prospect.notes:
                prospect.notes = notes
                ProspectActivity.objects.create(prospect=prospect, user=request.user, text='Notes edited')
            organization = request.POST.get('organization', prospect.organization).strip()[:256]
            if organization != prospect.organization:
                prospect.organization = organization
                ProspectActivity.objects.create(prospect=prospect, user=request.user,
                                                text=f'Organization: {organization or "none"}'[:512])
            prospect.save()
            messages.success(request, 'Saved.')
        elif action == 'follow_up':
            from prospects import followups
            raw = (request.POST.get('date') or '').strip()
            day = parse_date(raw) if raw else None
            if raw and day is None:
                messages.error(request, 'The follow-up date must be YYYY-MM-DD.')
            else:
                followups.set_follow_up(prospect, day, request.POST.get('note', ''), request.user)
                messages.success(request, f'Follow up on {day:%b %-d, %Y}.' if day else 'Follow-up cleared.')
        elif action == 'handover':
            from prospects import handover
            try:
                _, text = handover.hand_over(prospect, request.POST.get('email', ''), request.user)
                messages.success(request, text)
            except handover.CannotHandOver as exc:
                messages.error(request, str(exc))
        elif action == 'create_test_event':
            try:
                job = testing.create_test_event(
                    prospect, request.user, ProspectSettings.load().timezone,
                    source_url=request.POST.get('source_url', ''), source_text=request.POST.get('source_text', ''),
                    from_prospect_fields=bool(request.POST.get('from_prospect_fields')),
                    replace=bool(request.POST.get('replace')))
                warned = testing.unread_before(prospect, job)
                messages.success(request, f'Test event import started (task {job.pk}).' + (f' {warned}' if warned else ''))
                return redirect('console:job', job_id=job.pk)
            except testing.CannotCreate as exc:
                messages.error(request, str(exc))
        elif action == 'align_dates':
            try:
                messages.success(request, testing.align_test_event(prospect, request.user))
            except testing.CannotCreate as exc:
                messages.error(request, str(exc))
        elif action == 'dnc':
            contact = get_object_or_404(ProspectContact, pk=request.POST.get('contact'), prospect=prospect)
            value = request.POST.get('value')
            contact.do_not_contact = (value == 'on') if value in ('on', 'off') else not contact.do_not_contact
            contact.save(update_fields=['do_not_contact'])
            ProspectActivity.objects.create(
                prospect=prospect, user=request.user,
                text=f'{contact} marked {"do not contact" if contact.do_not_contact else "contactable"}')
            from prospects import followups
            followups.after_do_not_contact(prospect, request.user)
        elif action == 'delete_contact':
            contact = get_object_or_404(ProspectContact, pk=request.POST.get('contact'), prospect=prospect)
            if contact.do_not_contact:  # the row is what keeps the address on the do-not-contact list
                messages.error(request, f'{contact} is do not contact: the contact stays so the address stays '
                                        'blocked (it never shows in lists or drafts). Mark it contactable first to '
                                        'remove it.')
            else:
                ProspectActivity.objects.create(prospect=prospect, user=request.user, text=f'Contact removed: {contact}')
                contact.delete()
        else:
            raise Http404
        return redirect('prospects:detail', pk=prospect.pk)
    return render(request, 'prospects/detail.html', {
        'tab': 'prospects', 'p': prospect, 'contacts': list(prospect.contacts.all()),
        'activity': list(prospect.activity.select_related('user')[:50]), 'statuses': Prospect.STATUS_CHOICES,
        'active_job': testing.active_job(prospect)})


# --- Prospects by hand (prospects/manual.py): create, edit, contacts, delete ------------------------------------

_STATUS = P('string', 'pipeline status', nullable=True, enum=[v for v, _ in Prospect.STATUS_CHOICES])
_CONTACT_FIELDS = {
    'name': 'person name', 'role': 'role or title', 'organization': 'organization', 'email': 'email address',
    'phone': 'phone number', 'website': 'organization website', 'profile_url': 'social or profile page',
    'source_url': 'where you found the contact (default: the prospect\'s website)'}
_CONTACT_PARAMS = {name: P('string', text, nullable=True) for name, text in _CONTACT_FIELDS.items()}
_CONTACT_ITEM = {'type': 'object', 'additionalProperties': False, 'required': list(_CONTACT_PARAMS),
                 'properties': _CONTACT_PARAMS}
_PROSPECT_PARAMS = {
    'name': P('string', 'the event name (required to create)', nullable=True),
    'organizer': P('string', 'organizing person or organization', nullable=True),
    'organization': P('string', 'partner organization / organizer grouping whose events list together',
                      nullable=True),
    'city': P('string', 'city', nullable=True),
    'venue': P('string', 'venue or area', nullable=True),
    'start_date': P('string', 'next occurrence, YYYY-MM-DD ("" clears)', nullable=True),
    'end_date': P('string', 'YYYY-MM-DD ("" clears)', nullable=True),
    'website': P('string', 'the official website (the duplicate check and test event import use it)', nullable=True),
    'fit_score': P('integer', 'fit 0-100 (outdoor, people walk between several stops, a schedule or map)',
                   nullable=True),
    'walkable': P('boolean', 'true = walkable, several venues or stops; false = one site; null = keep', nullable=True),
    'traits': P('array', 'traits (replaces them; null keeps)', nullable=True,
                items={'type': 'string', 'enum': manual.TRAITS}),
    'summary': P('string', 'two sentences: what it is, how big, what people do', nullable=True),
    'notes': P('string', 'notes (replaces them)', nullable=True),
    'status': _STATUS,
    'allow_duplicate': P('boolean', 'true only when a matching prospect is really another event (e.g. one '
                                    'organizer site for several events)', nullable=True),
}


def _wants_json(request):
    return 'application/json' in request.headers.get('Accept', '')


def _answer(request, payload, status=200, back=None):
    """JSON for Ask Attnd and MCP (json=True actions); a message and a redirect for the page's own forms."""
    if _wants_json(request):
        return JsonResponse(payload, status=status)
    text = payload.get('text') or payload.get('error') or ''
    (messages.success if status < 400 else messages.error)(request, text)
    return redirect(back or 'prospects:list')


def _duplicate_answer(request, found, back):
    names = '; '.join(f'{d["name"]} (pk {d["pk"]}, {d["status"]}, same {d["matched_by"]})' for d in found[:5])
    return _answer(request, {'error': f'Already a prospect: {names}. Not created: use edit_prospect on it, or pass '
                                      'allow_duplicate if it is really another event.',
                             'duplicate': True, 'existing': found}, status=409, back=back)


@agent_action('create_prospect', 'Add a prospect by hand (an event discovery missed).',
              help='Checks duplicates by website and name first and refuses a match (returns the existing one). '
                   'Contacts whose email is on the do-not-contact list are saved as do not contact. Then: '
                   'create_test_event, draft_prospect_pitch.',
              params={**_PROSPECT_PARAMS, 'contacts': P('array', 'organizer contacts', nullable=True,
                                                        items=_CONTACT_ITEM)},
              build=S.build_prospect, json=True, title='Added a prospect', exposure='core',
              example={'name': 'Cowtown Chili Cook-Off', 'organizer': 'Stockyards Events', 'city': 'Fort Worth',
                       'start_date': '2027-03-06', 'website': 'https://example.org/cowtown-chili', 'fit_score': 7})
@agent_action('prospect_new_page', 'The Add prospect form.', kind='read')
@staff_required
def prospect_new(request):
    if request.method == 'POST':
        back = reverse('prospects:new')
        try:
            values = manual.parse(request.POST)
            prospect, found, notes = manual.create(request.user, values,
                                                   allow_duplicate=bool(request.POST.get('allow_duplicate')))
        except manual.Invalid as exc:  # Not logged: the reason is shown on the form, answered 400
            return _answer(request, {'error': str(exc)}, status=400, back=back)
        if prospect is None:
            return _duplicate_answer(request, found, back)
        text = ' '.join([f'Added {prospect.name} (pk {prospect.pk}).', *notes,
                         'Next: create_test_event, then draft_prospect_pitch.' if prospect.primary_url else
                         'Add its website (edit_prospect) before create_test_event.'])
        return _answer(request, {'prospect': manual.as_data(prospect), 'text': text, 'similar': found},
                       back=reverse('prospects:detail', args=[prospect.pk]))
    return render(request, 'prospects/edit.html', {'tab': 'prospects', 'p': None, 'statuses': Prospect.STATUS_CHOICES,
                                                   'traits': manual.TRAITS})


@agent_action('edit_prospect', "Change a prospect's fields (null keeps a field).",
              help='A new name or website is checked for duplicates; the dedupe keys follow the name, website and '
                   'start year.',
              params=_PROSPECT_PARAMS, build=S.build_prospect, json=True, title='Edited a prospect', exposure='core',
              example={'pk': '$prospect', 'venue': 'Panther Island Pavilion'})
@agent_action('prospect_edit_page', "A prospect's edit form and contacts.", kind='read')
@staff_required
def prospect_edit(request, pk):
    prospect = get_object_or_404(Prospect.objects.select_related('event'), pk=pk)
    back = reverse('prospects:edit', args=[prospect.pk])
    if request.method == 'POST':
        try:
            values = manual.parse(request.POST)
            changed, found = manual.edit(prospect, values, request.user,
                                         allow_duplicate=bool(request.POST.get('allow_duplicate')))
        except manual.Invalid as exc:  # Not logged: the reason is shown on the form, answered 400
            return _answer(request, {'error': str(exc)}, status=400, back=back)
        if found:
            return _duplicate_answer(request, found, back)
        text = f'Saved {prospect.name}: {", ".join(changed)}.' if changed else 'Nothing changed.'
        return _answer(request, {'prospect': manual.as_data(prospect), 'changed': changed, 'text': text},
                       back=reverse('prospects:detail', args=[prospect.pk]))
    return render(request, 'prospects/edit.html', {
        'tab': 'prospects', 'p': prospect, 'statuses': Prospect.STATUS_CHOICES, 'traits': manual.TRAITS,
        'walkable': 'yes' if set(manual.WALKING) <= set(prospect.traits or []) else
                    'no' if manual.SINGLE_SITE in (prospect.traits or []) else '',
        'contacts': list(prospect.contacts.all()), 'cannot_delete': manual.cannot_delete(prospect)})


@agent_action('add_prospect_contact', 'Add an organizer contact to a prospect. An email on the do-not-contact list '
              'is saved as do not contact (never pitch it).', fixed={'action': 'add'}, params=_CONTACT_PARAMS,
              build=S.build_prospect, json=True, title='Added a contact', exposure='core',
              example={'pk': '$prospect', 'name': 'Dana Ruiz', 'role': 'Volunteer coordinator',
                       'email': 'dana@lanternfest.example.org'})
@agent_action('edit_prospect_contact', "Change a prospect contact's fields (null keeps a field). A new email on the "
              'do-not-contact list marks it do not contact.', fixed={'action': 'edit'},
              params={'contact': P('integer', 'the contact id'), **_CONTACT_PARAMS}, build=S.build_prospect,
              json=True, title='Edited a contact', exposure='core',
              example={'pk': '$prospect', 'contact': '$contact:Sam Lee', 'phone': '+1 817 555 0142'})
@staff_required
@require_POST
def prospect_contact(request, pk):
    prospect = get_object_or_404(Prospect, pk=pk)
    back = reverse('prospects:edit', args=[prospect.pk])
    raw = {k: request.POST[k] for k in _CONTACT_FIELDS if k in request.POST}
    try:
        if request.POST.get('action') == 'edit':
            contact = get_object_or_404(ProspectContact, pk=request.POST.get('contact') or 0, prospect=prospect)
            changed, note = manual.edit_contact(prospect, contact, raw, request.user)
            text = ' '.join([f'Saved {contact}: {", ".join(changed)}.' if changed else 'Nothing changed.', note])
        elif request.POST.get('action') == 'add':
            contact, note = manual.add_contact(prospect, raw, request.user)
            text = ' '.join([f'Added {contact} (contact {contact.pk}).', note])
        else:
            raise Http404
    except manual.Invalid as exc:  # Not logged: the reason is shown on the form, answered 400
        return _answer(request, {'error': str(exc)}, status=400, back=back)
    return _answer(request, {'contact': manual._contact_row(contact), 'text': text.strip()}, back=back)


@agent_action('delete_prospect', 'Delete a prospect for good (a mistake or a duplicate; dismiss_prospect otherwise).',
              help='Its test event stays. Refused once handed over, claimed, won or pitched, and while it has a '
                   'do-not-contact contact.',
              ask='always', summary=S.delete_prospect, json=True,
              title='Deleted a prospect',
              example={'pk': '$prospect:Magnolia Night Market'})
@staff_required
@require_POST
def prospect_delete(request, pk):
    prospect = get_object_or_404(Prospect.objects.select_related('event'), pk=pk)
    name = prospect.name
    try:
        kept = manual.delete(prospect)
    except manual.Invalid as exc:  # Not logged: the reason is shown on the page, answered 400
        return _answer(request, {'error': f'Not deleted: {exc}'}, status=400,
                       back=reverse('prospects:edit', args=[pk]))
    text = f'Deleted the prospect {name}.' + (f' Its test event {kept} stays.' if kept else '')
    return _answer(request, {'deleted': pk, 'test_event_kept': kept or None, 'text': text})


@agent_action('feature_on_home', 'Show prospect test events on the attnd.app home page gallery ("Happening near …", '
              'with Claim it) whatever their start date.',
              help='Show prospect test events on the attnd.app home page gallery ("Happening near …", with Claim it) '
                   'whatever their start date (featured: true), or stop featuring them (false). Unfeatured test '
                   'events show only when they start within 120 days, the 8 nearest. Featured ones still need: '
                   'published, known dates, not over, a map pin, not claimed; a visitor whose location is known sees '
                   "those within 150 miles. Refuses events that aren't prospect test events; the result says per "
                   'event whether it shows now and why not. One approval for the whole batch.',
              ask='always',
              summary=S.feature_on_home, build=S.build_feature_on_home,
              params={'event_ids': P('array', 'test event ids (list_prospects test_event_id)',
                                     items={'type': 'integer'}),
                      'featured': P('boolean', 'true = show on the home page, false = stop featuring')},
              json=True, title='Changed the home page gallery', idempotent=True,
              example={'event_ids': ['$test_event'], 'featured': True})
@staff_required
@require_POST
def feature_on_home(request):
    """The prospect detail card's Show on / Take off the home page, the list's bulk buttons (prospect ids), and the
    feature_on_home tool (event ids)."""
    from urllib.parse import urlsplit
    ids = testing.event_ids(request.POST.getlist('event_ids'))
    prospect_ids = [int(i) for i in request.POST.getlist('ids') if i.isdigit()]
    if prospect_ids:
        ids += [pk for pk in Prospect.objects.filter(pk__in=prospect_ids, event__isnull=False)
                .values_list('event_id', flat=True) if pk not in ids]
    featured = request.POST.get('featured', '').strip().lower() in testing.YES
    referer = urlsplit(request.headers.get('Referer', ''))
    back = None
    if referer.path.startswith(reverse('prospects:list')) and (not referer.netloc or
                                                              referer.netloc == request.get_host()):
        back = referer.path + (f'?{referer.query}' if referer.query else '')
    if not ids:
        return _answer(request, {'error': 'Give the test events (event_ids), or select prospects with a test '
                                          'event.'}, status=400, back=back)
    return _answer(request, testing.feature_on_home(ids[:testing.MAX_FEATURE_IDS], featured, request.user), back=back)


@agent_action('unpublish_events', 'Move several published events back to draft at once (attendees can no longer '
              'open them).',
              help='unpublish_event for a list, with one approval for all of them: the approval names every event '
                   '(name, code, id) and the ones left as they are. At most 50 ids. Each needs to be published and '
                   "yours to manage (owner or event admin); unknown ids, drafts, archived events and the "
                   'DEMO event are refused with the reason, and a call where none qualifies is refused before '
                   'asking. Only the status changes (all in one go): nothing is deleted, invoices, content, '
                   "prospects and the home page feature flag stay, and they leave the attnd.app home page at once. "
                   'publish_event brings one back.',
              ask='always', check=testing.unpublish_check,
              summary=S.unpublish_events, build=S.build_unpublish_events,
              params={'event_ids': P('array', f'event ids (list_events / list_prospects test_event_id), at most '
                                              f'{testing.MAX_UNPUBLISH_IDS}', items={'type': 'integer'})},
              json=True, title='Moved events back to draft',
              example={'event_ids': ['$test_event']})
@staff_required
@require_POST
def unpublish_events(request):
    """The unpublish_events tool (Ask Attnd, MCP): unpublish_event for a list of events, one approval for all."""
    ids = testing.event_ids(request.POST.getlist('event_ids'))
    if not ids or len(ids) > testing.MAX_UNPUBLISH_IDS:
        return _answer(request, {'error': testing.unpublish_check({'event_ids': ids}, request.user)}, status=400)
    return _answer(request, testing.unpublish_events(ids, request.user))


@agent_action('set_home_card_cities', 'Set the city a home page gallery card shows.',
              help='Set the city a home page gallery card shows ("Happening near <city>" and the card\'s place line) '
                   'when the automatic one is wrong or missing: labels is a list of {event_id, city}; an empty city '
                   "clears the override (back to the prospect's city or the parsed address). Only prospect test "
                   'events and showcase events. The result says per event the label the card shows now and its '
                   'source (override / locality / address). One approval for the whole batch.',
              ask='always',
              summary=S.set_home_card_cities, build=S.build_set_home_card_cities,
              params={'labels': P('array', 'one per event: event_id (list_prospects test_event_id or '
                                           'preview_home_page event_id) and city ("" clears)',
                                  items={'type': 'object', 'additionalProperties': False,
                                         'required': ['event_id', 'city'],
                                         'properties': {'event_id': {'type': 'integer'},
                                                        'city': {'type': 'string', 'maxLength': 60}}})},
              json=True, title='Changed home page card cities',
              example={'labels': [{'event_id': '$test_event', 'city': 'Fort Worth'}]})
@staff_required
@require_POST
def set_home_card_cities(request):
    """The prospect detail card's home page city field (event_id + city) and the set_home_card_cities tool
    (labels as JSON)."""
    if request.POST.get('labels'):
        labels = testing.city_labels(request.POST['labels'])
    else:
        labels = testing.city_labels([{'event_id': request.POST.get('event_id', ''),
                                       'city': request.POST.get('city', '')}])
    back = None
    prospect = request.POST.get('prospect', '')
    if prospect.isdigit():
        back = reverse('prospects:detail', args=[int(prospect)])
    if not labels:
        return _answer(request, {'error': 'Give labels: a list of {event_id, city}.'}, status=400, back=back)
    return _answer(request, testing.set_home_card_cities(labels, request.user), back=back)


@agent_action('draft_prospect_pitch', "Draft an outreach email to a prospect's organizer offering the free test "
              'event Attnd made (with its join QR code).',
              help='Only a draft: nothing is sent. CAN-SPAM: it names the sender, says it is promotional and has an '
                   'opt-out line (the mailing address once LEGAL_ADDRESS is set). Refused for do-not-contact '
                   'contacts and for prospects without a test event.',
              params={'contact': P('integer', 'the contact id (default: the first contact with an email who isn\'t '
                                              'do-not-contact)', nullable=True),
                      'sender_name': P('string', 'the name to sign with (default: yours)', nullable=True)},
              json=True, title='Drafted a pitch', exposure='core',
              example={'pk': '$prospect', 'contact': '$contact:Sam Lee'})
@staff_required
@require_POST
def pitch(request, pk):
    from prospects import pitch as pitches
    prospect = get_object_or_404(Prospect.objects.select_related('event'), pk=pk)
    contact = request.POST.get('contact') or None
    try:
        draft, links = pitches.draft(prospect, request.user, int(contact) if contact else None,
                                     request.POST.get('sender_name', ''))
    except (pitches.CannotDraft, ValueError) as exc:  # Not logged: the reason is shown on the page, answered 400
        return JsonResponse({'error': str(exc) or 'Not a contact id.'}, status=400)
    return JsonResponse({'draft': {'id': draft.pk, 'to': draft.to, 'subject': draft.subject, 'body': draft.body,
                                   **links, 'sent': False,
                                   'note': 'Draft only: send it yourself from your own email, then log it with '
                                           'log_pitch (status sent).'}})


@agent_action('pitch_page_link', "Make (or get) the prospect's pitch page link, attnd.app/for/<token>/.",
              help='A noindex page with their test event (name, dates, city, cover), a phone preview with its join '
                   'QR, the See it work steps, the clickable app prototype, the prices and Claim it. One live link '
                   'per prospect (an existing one is returned); the token is unguessable. The result has the link '
                   'and its anonymous counts (views, prototype taps, QR shown, CTA clicked). Refused without a test '
                   'event, for dismissed prospects and when every contact with an email is do not contact. Nothing '
                   'is sent: put the link in your own email.',
              fixed={'action': 'create'}, json=True, title='Made a pitch page link', exposure='core',
              example={'pk': '$prospect'})
@agent_action('revoke_pitch_page_link', "Revoke the prospect's pitch page link.",
              help='The public page answers a friendly 404 from then on (a new pitch_page_link makes a new link).',
              ask='always',
              summary=S.revoke_pitch_page_link, fixed={'action': 'revoke'}, json=True,
              title='Revoked a pitch page link',
              example={'pk': '$prospect'})
@staff_required
@require_POST
def pitch_link(request, pk):
    """The prospect card's Pitch page: Make link / Revoke (prospects/pitch_page.py), and the two tools."""
    from prospects import pitch_page as pages
    prospect = get_object_or_404(Prospect.objects.select_related('event'), pk=pk)
    back = reverse('prospects:detail', args=[pk])
    action = request.POST.get('action', '')
    if action == 'revoke':
        n = pages.revoke(prospect, request.user)
        text = ('Revoked the pitch page link: it now answers “This link has ended”.' if n else
                'This prospect has no live pitch page link.')
        return _answer(request, {'revoked': n, 'text': text, 'pitch_page': pages.summary(prospect)}, back=back)
    if action != 'create':
        raise Http404
    try:
        page, made = pages.create(prospect, request.user)
    except pages.CannotLink as exc:  # Not logged: the reason is shown on the page, answered 400
        return _answer(request, {'error': str(exc)}, status=400, back=back)
    link = pages.url(page)
    text = f'{"Made" if made else "Already has"} a pitch page link: {link}. Nothing was sent: put it in your own email.'
    return _answer(request, {'url': link, 'made': made, 'text': text, 'pitch_page': pages.summary(prospect)},
                   back=back)


@agent_action('mark_email_do_not_contact', 'Mark every prospect contact with this email address do not contact.',
              help='E.g. after an unsubscribe reply. Attnd keeps honouring it in every list and draft.',
              params={'email': P('string', 'the email address')}, json=True, title='Marked do not contact',
              exposure='core',
              example={'email': 'unsubscribe@lanternfest.example.org'})
@staff_required
@require_POST
def dnc_email(request):
    from prospects import summary
    email = (request.POST.get('email') or '').strip()
    if '@' not in email:
        return JsonResponse({'error': 'Give an email address.'}, status=400)
    marked = summary.block_email(email, request.user)
    return JsonResponse({'email': email, 'contacts_marked': marked,
                         'text': f'{email} is do not contact ({marked} contact{"s" if marked != 1 else ""}).'})


@agent_action('log_pitch', 'Log what happened to a pitch draft: sent (by hand), replied, declined or bounced, with '
              'the date (default now).',
              help='Sent sets the next follow-up (+4 days, +10 after a second); replied, declined or bounced clears '
                   'it.',
              params={'status': P('string', 'the new status', enum=['draft', 'sent', 'replied', 'declined', 'bounced']),
                      'date': P('string', 'YYYY-MM-DD (default today)', nullable=True)},
              json=True, title='Logged a pitch', exposure='core',
              example={'pitch_id': '$pitch', 'status': 'sent'})
@staff_required
@require_POST
def pitch_status(request, pitch_id):
    from prospects.models import PitchDraft
    draft = get_object_or_404(PitchDraft.objects.select_related('prospect'), pk=pitch_id)
    status = request.POST.get('status')
    if status not in dict(PitchDraft.STATUSES):
        return JsonResponse({'error': 'Pick draft, sent, replied, declined or bounced.'}, status=400)
    when = timezone.now()
    if request.POST.get('date'):
        day = parse_date(request.POST['date'])
        if day is None:
            return JsonResponse({'error': 'The date must be YYYY-MM-DD.'}, status=400)
        when = timezone.make_aware(timezone.datetime.combine(day, timezone.datetime.min.time().replace(hour=12)))
    draft.status, draft.status_at = status, (None if status == PitchDraft.DRAFT else when)
    draft.save(update_fields=['status', 'status_at'])
    ProspectActivity.objects.create(prospect=draft.prospect, user=request.user,
                                    text=f'Pitch to {draft.to or "contact"}: {draft.get_status_display()}'[:512])
    if status == PitchDraft.SENT and draft.prospect.status in ('new', 'reviewing', 'test_event_created'):
        draft.prospect.status = 'contacted'
        draft.prospect.save(update_fields=['status'])
    from prospects import followups
    followups.after_pitch(draft, request.user)
    follow = draft.prospect.next_follow_up
    return JsonResponse({'pitch': {'id': draft.pk, 'status': status,
                                   'date': draft.status_at.date().isoformat() if draft.status_at else None},
                         'next_follow_up': follow.isoformat() if follow else None})


@agent_action('prospect_pipeline', 'The sales funnel and the follow-ups due today or overdue.',
              help='The sales funnel (found → test event → pitched → replied → handed over → paid; last 30 / 90 days '
                   'and all time) and the follow-ups due today or overdue.',
              kind='read')
@staff_required
def pipeline(request):
    from prospects import followups
    due = list(Prospect.objects.filter(next_follow_up__lte=followups.today())
               .exclude(status__in=[Prospect.LOST, Prospect.DISMISSED]).select_related('event')
               .order_by('next_follow_up', 'name')[:100])
    looked = list(Prospect.objects.filter(last_viewed_at__isnull=False).select_related('event')
                  .order_by('-last_viewed_at')[:20])
    return render(request, 'prospects/pipeline.html', {'tab': 'pipeline', 'due': due, 'looked': looked,
                                                       'today': followups.today()})


@agent_action('sales_playbook', 'The sales playbook (docs/ops/go-to-market.md): who we sell to, the offer, the daily '
              'and weekly loop, the email rules.',
              help='Read it first for prospecting and sales.',
              kind='read')
@staff_required
def playbook(request):
    from prospects import playbook as book
    return render(request, 'prospects/playbook.html', {'tab': 'playbook', 'text': book.text()})


@agent_action('draft_event_recap', "Draft a post-event recap email to an ended event's owner / organizer with its "
              'real numbers.',
              help="Draft a post-event recap email to an ended event's owner / organizer with its real numbers "
                   '(phones joined, interactions, most liked, notifications and reach), a next-year line (copy / '
                   'roll over) and the Studio offer. Only a draft: nothing is sent. Refused before the event ends '
                   'and for do-not-contact addresses.',
              params={'event_id': P('integer', 'the event id'),
                      'to': P('string', 'send to this address (default: the owner, or the prospect contact for a '
                                        'test event)', nullable=True),
                      'sender_name': P('string', 'the name to sign with (default: yours)', nullable=True)},
              json=True, title='Drafted a recap',
              example={'event_id': '$event:past', 'to': 'organizer@example.org'})
@staff_required
@require_POST
def recap(request):
    from events.models import Event
    from prospects import recap as recaps
    raw = request.POST.get('event_id') or ''
    event = Event.objects.for_user(request.user, 'events.view_event').filter(
        pk=int(raw) if raw.isdigit() else 0).first()
    if event is None:
        return JsonResponse({'error': 'No such event, or you can\'t see it.'}, status=404)
    try:
        draft, links = recaps.draft(event, request.user, request.POST.get('to', ''),
                                    request.POST.get('sender_name', ''))
    except recaps.CannotDraft as exc:  # Not logged: the reason is shown on the page, answered 400
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({'draft': {'id': draft.pk, 'to': draft.to, 'subject': draft.subject, 'body': draft.body,
                                   'numbers': draft.numbers, **links, 'sent': False,
                                   'note': 'Draft only: send it yourself from your own email.'}})


@agent_action('run_prospect_discovery', 'Start a prospect discovery run now (AI web search; costs up to the daily cap).',
              title='Started prospect discovery',
              example={})
@agent_action('prospect_runs', 'Prospect discovery runs and today\'s spend.', kind='read')
@staff_required
def runs(request):
    if request.method == 'POST':
        running = discover.running_run()
        if running:
            messages.info(request, f'Run {running.pk} is already going.')
        elif discover.budget_left() <= 0:
            messages.error(request, f"Today's prospect AI budget (${discover._daily_cap():.2f}) is "
                                    'used up. It resets at midnight UTC.')
        else:
            run = discover.start_background(request.user)
            messages.success(request, 'Discovery started. This page updates while it runs.')
            return redirect('prospects:run', pk=run.pk)
        return redirect('prospects:runs')
    return render(request, 'prospects/runs.html', {
        'tab': 'runs', 'runs': ProspectRun.objects.select_related('started_by')[:100],
        'running': discover.running_run(), 'spent_today': discover.spent_today(),
        'cap': discover._daily_cap(), 'conf': ProspectSettings.load()})


@agent_action('prospect_run', 'One discovery run: log and events found.', kind='read')
@staff_required
def run_detail(request, pk):
    run = get_object_or_404(ProspectRun, pk=pk)
    return render(request, 'prospects/run.html', {
        'tab': 'runs', 'run': run, 'found': run.first_seen.order_by('-fit_score')[:200]})


@agent_action('save_prospect_settings', 'Prospect discovery settings (region, themes, schedule).',
              form=SettingsForm, prefill=True, title='Saved prospect settings',
              example={'region': 'Dallas-Fort Worth, TX', 'timezone': 'America/Chicago',
                       'themes': 'food festivals\nmusic festivals', 'horizon_days': 120, 'max_candidates': 10,
                       'interval_days': 7})
@agent_action('prospect_settings', 'Prospect discovery settings.', kind='read')
@staff_required
def settings_view(request):
    conf = ProspectSettings.load()
    form = SettingsForm(request.POST or None, instance=conf)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Settings saved.')
        return redirect('prospects:settings')
    from prospects.schedule import is_due
    next_run = None
    if conf.schedule_enabled:
        next_run = (conf.last_run_at + timedelta(days=conf.interval_days)) if conf.last_run_at else timezone.now()
    return render(request, 'prospects/settings.html', {
        'tab': 'settings', 'form': form, 'conf': conf, 'next_run': next_run, 'due': is_due(conf),
        'cap': discover._daily_cap(), 'model': settings.PROSPECT_MODEL,
        'max_minutes': settings.PROSPECT_RUN_MAX_MINUTES})


@agent_action('prospects_export', "The prospects and their organizer contacts as rows (the CSV export; staff).",
              kind='read', data='csv', help="Query: the list's filters (q, status…).")
@staff_required
def export_csv(request):
    qs, _ = _filtered(request)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="attnd-prospects-{timezone.localdate():%Y-%m-%d}.csv"'
    writer = csv.writer(response)
    writer.writerow(['prospect_id', 'event', 'organizer', 'status', 'fit', 'start', 'end', 'city', 'venue', 'url',
                     'test_event_code', 'contact_name', 'role', 'organization', 'email', 'phone', 'website',
                     'profile', 'found_on', 'do_not_contact'])
    for p in qs.select_related('event').prefetch_related('contacts'):
        base = [p.pk, p.name, p.organizer, p.get_status_display(), p.fit_score, p.start_date or '', p.end_date or '',
                p.city, p.venue, p.primary_url, p.event.event_code if p.event else '']
        contacts = list(p.contacts.all()) or [None]
        for c in contacts:
            # Do not contact: the row stays (so nobody adds the person again) without the ways to reach them.
            dnc = bool(c and c.do_not_contact)
            extra = ([c.name, c.role, c.organization, '' if dnc else c.email, '' if dnc else c.phone, c.website,
                      '' if dnc else c.profile_url, c.source_url, 'yes' if dnc else 'no'] if c else [''] * 9)
            writer.writerow([csv_safe(v) for v in base + extra])
    return response


@agent_action('approve_event_claim', 'Hand a prospect test event to the person who claimed it (owner = them; the '
              'free limit stays until paid).', ask='always', fixed={'action': 'approve'},
              params={'claim': P('integer', 'The claim id')}, title='Approved a claim',
              example={'claim': '$claim'})
@agent_action('decline_event_claim', 'Decline a claim of a prospect test event.', fixed={'action': 'decline'},
              params={'claim': P('integer', 'The claim id')}, title='Declined a claim',
              example={'claim': '$claim'})
@agent_action('prospect_claims', 'Claims of prospect test events from the home page, waiting first.', kind='read')
@staff_required
def claims_view(request):
    from prospects import claims
    from prospects.models import ClaimRequest
    if request.method == 'POST':
        claim = get_object_or_404(ClaimRequest, pk=request.POST.get('claim') or 0)
        if claim.status != ClaimRequest.PENDING:
            messages.info(request, 'That claim was already decided.')
        elif request.POST.get('action') == 'approve':
            claims.approve(claim, request.user)
            messages.success(request, f'{claim.event.name} now belongs to {claim.email}.')
        elif request.POST.get('action') == 'decline':
            claims.decline(claim, request.user)
            messages.info(request, 'Claim declined.')
        return redirect('prospects:claims')
    rows = ClaimRequest.objects.select_related('event', 'prospect', 'user', 'decided_by')
    from attnd import staff_alerts
    found = staff_alerts.parse(request.GET.get('ref'), 'claim')  # a staff alert's link: just that claim
    if found:
        rows = rows.filter(pk=found['ids'][0])
    pager = paging.page(request, rows.order_by('-status', '-created_at'))  # pending first ('pending' > 'declined' > 'approved')
    return render(request, 'prospects/claims.html', {'tab': 'claims', 'claims': pager, 'pager': pager,
                                                      'waiting': ClaimRequest.objects.filter(status='pending').count()})
