"""Prospects as plain data for tools (MCP `list_prospects`, owner Nov 26, 2026): each prospect's id (the pk the
prospect tools take), name, status, fit, test event (and whether it is featured on / can show on the attnd.app home
page) and contacts with their do-not-contact flag. Contact details of a
do-not-contact entry are never included (as on the prospect page and in the CSV)."""

from django.db.models import Q

from prospects.models import Prospect

STATUSES = {value for value, _ in Prospect.STATUS_CHOICES}


def _iso(dt):
    return dt.isoformat(timespec='minutes') if dt else None


def _home(prospect, claimed):
    from prospects.gallery import card_city, gallery_status
    status = gallery_status(prospect.event, claimed=claimed)
    city, source = card_city(prospect.event, prospects=[prospect])  # the card's city label
    return {'featured': status['featured'], 'qualifies': status['qualifies'], 'why_not': status['why_not'],
            'card_city': city, 'city_source': source}


def rows(user, q='', status='', limit=50, organizer='', due=False):
    if not user.has_perm('prospects.view_prospect'):
        raise PermissionError('Prospects are for staff only.')
    qs = Prospect.objects.select_related('event', 'ingest_job').prefetch_related('contacts', 'pitch_drafts').order_by('-fit_score', 'name')
    if status == 'open':
        qs = qs.exclude(status__in=['lost', 'dismissed'])
    elif status in STATUSES:
        qs = qs.filter(status=status)
    if organizer:  # a partner / organizer grouping: all their events together
        qs = qs.filter(Q(organization__icontains=organizer) | Q(organizer__icontains=organizer))
    if due:
        from prospects import followups
        qs = qs.filter(next_follow_up__lte=followups.today())
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(organization__icontains=q) | Q(organizer__icontains=q) | Q(city__icontains=q) |
                       Q(contacts__name__icontains=q) | Q(contacts__organization__icontains=q)).distinct()
    total = qs.count()
    out = []
    page = list(qs[:max(1, min(limit, 200))])
    from prospects.models import ClaimRequest
    claimed = set(ClaimRequest.objects.filter(event_id__in=[p.event_id for p in page if p.event_id],
                                              status=ClaimRequest.APPROVED).values_list('event_id', flat=True))
    for p in page:
        contacts = []
        for c in p.contacts.all():
            row = {'id': c.pk, 'name': c.name or c.organization or 'Contact', 'role': c.role,
                   'do_not_contact': c.do_not_contact}
            if not c.do_not_contact:
                row['email'] = c.email
            contacts.append(row)
        pitches = [{'id': d.pk, 'to': d.to, 'status': d.status,
                    'date': (d.status_at or d.created_at).date().isoformat()} for d in p.pitch_drafts.all()[:5]]
        out.append({'pitches': pitches, 'pk': p.pk, 'name': p.name, 'organizer': p.organizer,
                    'organization': p.organization, 'city': p.city, 'status': p.status,
                    'fit': p.fit_score, 'test_event': p.event.event_code if p.event_id else None,
                    'test_event_id': p.event_id,
                    # The attnd.app home page gallery (feature_on_home): featured, and whether it can show now.
                    'home_page': _home(p, p.event_id in claimed) if p.event_id else None,
                    'start_date': p.start_date.isoformat() if p.start_date else None,
                    'end_date': p.end_date.isoformat() if p.end_date else None,
                    # The latest test event import (restart_import / stop_import / task_status take its task_id).
                    'import': {'task_id': str(p.ingest_job.pk), 'status': p.ingest_job.status,
                               'progress': p.ingest_job.progress, 'error': p.ingest_job.error[:300],
                               'created_at': _iso(p.ingest_job.created_at)} if p.ingest_job_id else None,
                    'contacts': contacts,
                    'next_follow_up': p.next_follow_up.isoformat() if p.next_follow_up else None,
                    'follow_up_note': p.follow_up_note,
                    'test_event_views': {'count': p.view_count, 'first': _iso(p.first_viewed_at),
                                         'last': _iso(p.last_viewed_at)},
                    'handed_over': {'email': p.handover_email, 'at': _iso(p.handed_over_at),
                                    'accepted': _iso(p.handover_accepted_at)} if p.handed_over_at else None,
                    'can_pitch': bool(p.event_id and p.status not in ('lost', 'dismissed') and
                                      any(c.email and not c.do_not_contact for c in p.contacts.all()))})
    return {'total': total, 'shown': len(out), 'prospects': out}


def block_email(email, user=None):
    """Mark every contact with this address do not contact; returns how many changed."""
    from prospects.models import ProspectActivity, ProspectContact
    changed = 0
    for c in ProspectContact.objects.filter(email__iexact=email.strip(), do_not_contact=False).select_related('prospect'):
        c.do_not_contact = True
        c.save(update_fields=['do_not_contact'])
        ProspectActivity.objects.create(prospect=c.prospect, user=user, text=f'{c} marked do not contact'[:512])
        from prospects import followups
        followups.after_do_not_contact(c.prospect, user)
        changed += 1
        _dnc_alert(c, user)
    return changed


def _dnc_alert(contact, user):
    """Kind `unsubscribe` (attnd/staff_alerts.py): a contact asked not to be contacted, recorded here; once per
    contact, so the pipeline and the owner's mailbox agree."""
    from django.urls import reverse

    from attnd import staff_alerts
    prospect = contact.prospect
    ref = staff_alerts.reference('unsubscribe', 0, contact.pk)
    return staff_alerts.send(
        'unsubscribe', ref, f'Do not contact: {contact.email} ({prospect.name})',
        [f'{contact.email} at “{prospect.name}” is now do not contact'
         + (f' (marked by {user.email})' if getattr(user, 'email', '') else '') + '. Attnd refuses pitch drafts and '
         'pitch pages for them; never email them again.'],
        f"{reverse('prospects:detail', args=[prospect.pk])}?ref={ref}", link_label='Open the prospect',
        context=[('Contact', f'#{contact.pk} {contact.name}'.strip()), ('Prospect', f'#{prospect.pk} {prospect.name}')],
        key=f'dnc:{contact.pk}')


def do_not_contact(user, email=''):
    """The one list to check before any send: every do-not-contact address (staff only), or whether one is on it."""
    from prospects.models import ProspectContact
    if not user.has_perm('prospects.view_prospect'):
        raise PermissionError('Prospects are for staff only.')
    blocked = ProspectContact.objects.filter(do_not_contact=True).exclude(email='')
    if email:
        hit = blocked.filter(email__iexact=email.strip()).exists()
        return {'email': email, 'do_not_contact': hit,
                'text': f'{email} is on the do-not-contact list: don\'t send.' if hit else
                        f'{email} is not on the do-not-contact list.'}
    rows = sorted({c.email.lower() for c in blocked})
    return {'count': len(rows), 'emails': rows}
