"""Prospects added and edited by hand (owner, Nov 30, 2026): the sales agent (Claude Duet over MCP), Ask Attnd and the
console's Add / Edit pages add events discovery missed (its look-ahead is 90 days) and manage their contacts.

* **Keys** as discovery makes them (``discover.url_key`` of the official website, ``discover.name_key`` of the name +
  the start year), so a later discovery run merges into a hand-made prospect instead of adding it again.
* **Duplicates**: ``duplicates()`` matches the website's key (or the website among a prospect's links) and the name
  key (the same year, or any year when either has no date). ``create`` refuses a match unless ``allow_duplicate``
  (e.g. one organizer site that hosts several events).
* **Walkable**: ``walkable`` yes adds the discovery traits ``multiple_stops`` + ``walking`` (and drops
  ``single_site``); no drops them and adds ``single_site`` (a hand-only trait discovery never sets).
* **Do not contact**: a contact whose email is already on the do-not-contact list (any contact with that address
  marked) is saved marked do-not-contact, so the address stays blocked everywhere; the reply says so. Removing a
  do-not-contact contact, or deleting a prospect that has one, is refused (the row is what keeps the address on the
  list).
* **Delete** is for mistakes and duplicates: refused once a prospect was handed over, claimed, won, or a pitch was
  sent (dismiss it instead). Its testing-only event stays (the foreign key is on the prospect).
"""

import json

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils.dateparse import parse_date

from prospects import discover
from prospects.models import PitchDraft, Prospect, ProspectActivity, ProspectContact

WALKING = ('multiple_stops', 'walking')
SINGLE_SITE = 'single_site'
TRAITS = [*discover.TRAITS, SINGLE_SITE]
STATUSES = [value for value, _ in Prospect.STATUS_CHOICES]
TEXT = {'name': 256, 'organizer': 256, 'organization': 256, 'city': 128, 'venue': 256, 'summary': 2000,
        'notes': 10000}
CONTACT_TEXT = {'name': 256, 'role': 256, 'organization': 256, 'phone': 64}
CONTACT_URLS = ('website', 'profile_url', 'source_url')
MAX_CONTACTS = 20


class Invalid(Exception):
    """Bad input: the message says what to fix."""


def _url(value, label):
    value = (value or '').strip()
    if not value:
        return ''
    if '://' not in value and '.' in value and ' ' not in value:
        value = 'https://' + value
    url = discover._http_url(value)
    if not url:
        raise Invalid(f'{label}: give a web address (https://…).')
    return url[:1024]


def _day(value, label):
    value = (value or '').strip()
    if not value:
        return None
    day = parse_date(value[:10])
    if day is None:
        raise Invalid(f'{label} must be YYYY-MM-DD.')
    return day


def parse(post):
    """The prospect fields present in a POST (QueryDict), cleaned. Absent = keep; '' clears a text or date."""
    out = {}
    for name, limit in TEXT.items():
        if name in post:
            out[name] = (post.get(name) or '').strip()[:limit]
    for name in ('start_date', 'end_date'):
        if name in post:
            out[name] = _day(post.get(name), name.replace('_', ' ').capitalize())
    if 'website' in post:
        out['website'] = _url(post.get('website'), 'Website')
    if (post.get('fit_score') or '').strip():
        try:
            out['fit_score'] = max(0, min(100, int(float(post['fit_score']))))
        except ValueError:
            raise Invalid('Fit score is a number from 0 to 100.')
    if 'walkable' in post:
        value = (post.get('walkable') or '').strip().lower()
        if value not in ('yes', 'no', '', 'unknown'):
            raise Invalid('Walkable is yes (people walk between several venues or stops), no (one site) or empty.')
        out['walkable'] = {'yes': True, 'no': False}.get(value)
    traits = [t.strip() for t in post.getlist('traits') if t.strip()]
    if traits:
        unknown = [t for t in traits if t not in TRAITS]
        if unknown:
            raise Invalid(f'Unknown trait(s) {", ".join(unknown)}; use {", ".join(TRAITS)}.')
        out['traits'] = list(dict.fromkeys(traits))
    if (post.get('status') or '').strip():
        if post['status'] not in STATUSES:
            raise Invalid(f'Status is one of {", ".join(STATUSES)}.')
        out['status'] = post['status']
    if (post.get('contacts') or '').strip():
        try:
            rows = json.loads(post['contacts'])
        except ValueError:
            raise Invalid('contacts must be a JSON list of contacts.')
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise Invalid('contacts must be a list of objects (name, role, organization, email, phone, website).')
        out['contacts'] = rows[:MAX_CONTACTS]
    if 'name' in out and not out['name']:
        raise Invalid('A prospect needs a name.')
    if out.get('start_date') and out.get('end_date') and out['end_date'] < out['start_date']:
        raise Invalid('The end date is before the start date.')
    return out


def _apply(prospect, values):
    """Set the parsed values on a prospect (not saved). Returns the names of the fields that changed."""
    changed = []
    for name in (*TEXT, 'start_date', 'end_date', 'fit_score', 'status'):
        if name in values and getattr(prospect, name) != values[name]:
            setattr(prospect, name, values[name])
            changed.append(name)
    if 'website' in values:
        website = values['website']
        # The official website is the first link (primary_url, url_key); '' drops it and keeps the other links.
        urls = [website, *[u for u in prospect.urls or [] if u != website]] if website else list(prospect.urls or [])[1:]
        if urls != list(prospect.urls or []):
            prospect.urls = urls[:discover.MAX_URLS]
            changed.append('website')
    traits = list(values.get('traits', prospect.traits or []))
    if 'walkable' in values:
        traits = [t for t in traits if t not in (*WALKING, SINGLE_SITE)]
        if values['walkable'] is True:
            traits += list(WALKING)
        elif values['walkable'] is False:
            traits.append(SINGLE_SITE)
    if traits != list(prospect.traits or []):
        prospect.traits = traits
        changed.append('traits')
    prospect.url_key = discover.url_key(prospect.primary_url)
    prospect.name_key = discover.name_key(prospect.name, prospect.start_date.year if prospect.start_date else None)
    return changed


def duplicates(name='', website='', start_date=None, exclude=None):
    """Prospects that look like the same event: [{pk, name, status, start_date, city, website, matched_by}]."""
    website = _url(website, 'Website') if website else ''
    found = {}
    if website:
        key = discover.url_key(website)
        for p in Prospect.objects.filter(Q(url_key=key) | Q(urls__contains=[website])).exclude(pk=exclude):
            found.setdefault(p.pk, (p, 'website'))
    base = discover.name_key(name).removesuffix('|') if name else ''
    if base and name.strip():
        q = Q(name_key__startswith=base + '|')
        if start_date:  # the same year, or a prospect without a date
            q = Q(name_key=f'{base}|{start_date.year}') | Q(name_key=f'{base}|')
        q |= Q(name__iexact=name.strip())  # also prospects made before the keys (no name_key)
        for p in Prospect.objects.filter(q).exclude(pk=exclude):
            found.setdefault(p.pk, (p, 'name'))
    return [{'pk': p.pk, 'name': p.name, 'status': p.status,
             'start_date': p.start_date.isoformat() if p.start_date else None, 'city': p.city,
             'website': p.primary_url, 'test_event': p.event.event_code if p.event_id else None, 'matched_by': how}
            for p, how in sorted(found.values(), key=lambda pair: pair[0].pk)]


def find(user, name='', website='', start_date=''):
    """`find_prospect_duplicates` (MCP): check before create_prospect."""
    if not user.has_perm('prospects.view_prospect'):
        raise PermissionError('Prospects are for staff only.')
    if not (name or '').strip() and not (website or '').strip():
        return {'error': 'Give a name, a website or both.'}
    try:
        rows = duplicates(str(name)[:256], str(website)[:1024], _day(str(start_date or ''), 'start_date'))
    except Invalid as exc:  # Not logged: the reason is returned to the caller
        return {'error': str(exc)}
    return {'duplicates': rows, 'text': (f'{len(rows)} existing prospect(s) look like this event: use them '
                                         '(edit_prospect) instead of create_prospect.' if rows else
                                         'No existing prospect matches: create_prospect is safe.')}


def blocked(email):
    """Is this address on the do-not-contact list?"""
    return bool(email) and ProspectContact.objects.filter(do_not_contact=True, email__iexact=email.strip()).exists()


def _contact_values(raw, partial=False):
    """A contact's fields from a dict (agent JSON or a POST), cleaned. partial = only the keys present."""
    out = {}
    for name, limit in CONTACT_TEXT.items():
        if name in raw and raw[name] is not None:
            out[name] = str(raw[name]).strip()[:limit]
    if 'email' in raw and raw['email'] is not None:
        email = str(raw['email']).strip().removeprefix('mailto:')
        if email:
            try:
                validate_email(email)
            except ValidationError:
                raise Invalid(f'{email!r} is not an email address.')
        out['email'] = email[:254]
    for name in CONTACT_URLS:
        if name in raw and raw[name] is not None:
            out[name] = _url(str(raw[name]), name.replace('_', ' ').capitalize())
    if not partial and not (out.get('name') or out.get('organization') or out.get('email')):
        raise Invalid('A contact needs a name, an organization or an email.')
    return out


def _contact_label(c):
    return str(c) or 'Contact'


def _contact_row(c):
    return {'id': c.pk, 'name': c.name, 'role': c.role, 'organization': c.organization,
            'email': '' if c.do_not_contact else c.email, 'do_not_contact': c.do_not_contact}


def add_contact(prospect, raw, user):
    """Add one contact; returns (contact, note). The email's do-not-contact status carries over."""
    values = _contact_values(raw)
    if not values.get('source_url'):  # where the contact was found: required on the model
        values['source_url'] = prospect.primary_url or values.get('website') or values.get('profile_url') or ''
    if not values['source_url']:
        raise Invalid('Say where the contact was found (source_url), or give the prospect a website first.')
    for c in prospect.contacts.all():
        same_email = values.get('email') and c.email.lower() == values['email'].lower()
        same_person = (not values.get('email') and c.name.lower() == values.get('name', '').lower()
                       and c.organization.lower() == values.get('organization', '').lower())
        if same_email or same_person:
            raise Invalid(f'{_contact_label(c)} is already a contact of this prospect (contact {c.pk}).')
    dnc = blocked(values.get('email'))
    contact = ProspectContact.objects.create(prospect=prospect, do_not_contact=dnc, **values)
    note = (f'{values["email"]} is on the do-not-contact list: saved as do not contact (never pitch it).'
            if dnc else '')
    ProspectActivity.objects.create(prospect=prospect, user=user, text=(
        f'Contact added by hand: {_contact_label(contact)}' + (' (do not contact)' if dnc else ''))[:512])
    return contact, note


def edit_contact(prospect, contact, raw, user):
    values = _contact_values(raw, partial=True)
    if not values:
        raise Invalid('Nothing to change.')
    if 'source_url' in values and not values['source_url']:
        del values['source_url']  # stays required
    changed = [k for k, v in values.items() if getattr(contact, k) != v]
    for key in changed:
        setattr(contact, key, values[key])
    if not (contact.name or contact.organization or contact.email):
        raise Invalid('A contact needs a name, an organization or an email.')
    note = ''
    if 'email' in changed and blocked(contact.email) and not contact.do_not_contact:
        contact.do_not_contact = True
        changed.append('do_not_contact')
        note = f'{contact.email} is on the do-not-contact list: marked do not contact (never pitch it).'
    if changed:
        contact.save()
        ProspectActivity.objects.create(prospect=prospect, user=user, text=(
            f'Contact edited: {_contact_label(contact)} ({", ".join(changed)})')[:512])
    return changed, note


def create(user, values, allow_duplicate=False):
    """(prospect, duplicates, notes). Refused (prospect None) when duplicates exist and not allow_duplicate."""
    if not values.get('name'):
        raise Invalid('A prospect needs a name.')
    found = duplicates(values['name'], values.get('website', ''), values.get('start_date'))
    if found and not allow_duplicate:
        return None, found, []
    notes = []
    with transaction.atomic():
        prospect = Prospect(name=values['name'])
        _apply(prospect, values)
        prospect.save()
        ProspectActivity.objects.create(prospect=prospect, user=user, text='Added by hand')
        for raw in values.get('contacts', []):
            _, note = add_contact(prospect, raw, user)
            if note:
                notes.append(note)
    return prospect, found, notes


def edit(prospect, values, user, allow_duplicate=False):
    """(changed fields, duplicates). A new name or website that matches another prospect is refused unless
    allow_duplicate."""
    if values.get('contacts'):
        raise Invalid('Contacts change with add_prospect_contact / edit_prospect_contact.')
    before = (prospect.name, prospect.primary_url, prospect.start_date)
    changed = _apply(prospect, values)
    if (prospect.name, prospect.primary_url, prospect.start_date) != before and not allow_duplicate:
        found = duplicates(prospect.name if prospect.name != before[0] or prospect.start_date != before[2] else '',
                           prospect.primary_url if prospect.primary_url != before[1] else '',
                           prospect.start_date, exclude=prospect.pk)
        if found:
            return [], found
    if changed:
        prospect.save()
        if 'status' in changed:
            ProspectActivity.objects.create(prospect=prospect, user=user,
                                            text=f'Status: {prospect.get_status_display()}')
        rest = [c for c in changed if c != 'status']
        if rest:
            ProspectActivity.objects.create(prospect=prospect, user=user,
                                            text=f'Edited by hand: {", ".join(rest)}'[:512])
    return changed, []


def cannot_delete(prospect):
    """Why this prospect can't be deleted ('' = it can)."""
    if prospect.contacts.filter(do_not_contact=True).exists():
        return ('It has a do-not-contact contact, and deleting it would take that address off the do-not-contact '
                'list. Dismiss it instead.')
    if prospect.handed_over_at or prospect.status in (Prospect.CLAIMED, Prospect.WON):
        return 'Its test event was handed over or claimed, or it was won. Dismiss it instead to keep the history.'
    if prospect.pitch_drafts.exclude(status=PitchDraft.DRAFT).exists():
        return 'A pitch to it was sent. Dismiss it instead to keep the history.'
    return ''


def delete(prospect):
    """Delete a prospect (its contacts, activity and drafts go with it; its test event stays). Returns the event
    code it kept ('' when none)."""
    reason = cannot_delete(prospect)
    if reason:
        raise Invalid(reason)
    code = prospect.event.event_code if prospect.event_id else ''
    prospect.delete()
    return code


def as_data(prospect):
    return {'pk': prospect.pk, 'name': prospect.name, 'status': prospect.status, 'organizer': prospect.organizer,
            'organization': prospect.organization, 'city': prospect.city, 'venue': prospect.venue,
            'start_date': prospect.start_date.isoformat() if prospect.start_date else None,
            'end_date': prospect.end_date.isoformat() if prospect.end_date else None,
            'website': prospect.primary_url, 'fit_score': prospect.fit_score, 'traits': list(prospect.traits or []),
            'url_key': prospect.url_key, 'name_key': prospect.name_key,
            'test_event': prospect.event.event_code if prospect.event_id else None,
            'contacts': [_contact_row(c) for c in prospect.contacts.all()]}
