"""Examples of every write, on the DEMO event (docs/web/capabilities.md → Examples).

A write's ``example=`` names the fixture's objects by reference instead of ids, so it reads well in describe_action
and stays true on any database that has the DEMO event (``manage.py load_demo_event``):

* ``'$event'``: the DEMO event's id; ``'$location:Taco Row'``, ``'$item:Velvet Mesquite'``,
  ``'$notification:Headliner soon'``: its place, schedule item, notification by name or title.
* ``'$member:contributor'`` / ``'$member:admin'``, ``'$invite'``, ``'$changeset:pending'``, ``'$revision'``,
  ``'$job:failed'``, ``'$device'``, ``'$undo'``: its team, AI review, History, AI import, preview phone, Undo.
* Staff areas: ``'$prospect'``, ``'$contact'``, ``'$pitch'``, ``'$claim'``, ``'$upgrade'``, ``'$invoice'``,
  ``'$jobrun:failed'``, ``'$diagnostics'``, ``'$report'``, ``'$answer_report'``, ``'$symbols'``, ``'$error_group'``,
  ``'$override'``, ``'$grant'``, ``'$site'``, ``'$asset'``, ``'$entry'``, ``'$version'``, ``'$studio_run'``, ``'$attachment'``,
  ``'$test_event'``, ``'$email:helper'``.

``resolve(value)`` turns them into ids (lists and dicts too); ``build(owner)`` makes the fixture the contract test
runs every example on (agent/tests_capabilities.py ExampleTests): the DEMO event owned by `owner`, plus one object
of each kind above.
"""

from datetime import timedelta

CODE = 'DEMO'
HELPERS = ('helper.admin@example.org', 'helper.contributor@example.org')
PROSPECT = 'Trinity River Lantern Fest'  # with a test event, a contact, a pitch and a claim; 'Magnolia Night Market': none


def _event():
    from events.models import Event
    return Event.objects.get(event_code=CODE)


def _first(qs, what):
    obj = qs.order_by('pk').first()
    if obj is None:
        raise LookupError(f'the DEMO fixture has no {what}')
    return obj


def _kinds():
    """reference kind → function(label) → the value the tool takes."""
    from events.models import (Device, EventInvite, EventMember, EventRevision, Location, Notification,
                               ScheduledItem)
    from scrape.models import ChangeSet, IngestJob

    def event(label):
        """'$event': the DEMO event; '$event:draft': a draft event of the same owner (one that may be deleted);
        '$event:past': one that has ended; '$event:test': the prospect's test event."""
        from events.models import Event
        return Event.objects.get(event_code=CODE + label.upper()).pk if label else _event().pk

    def by(model, field, label, what, **extra):
        qs = model.objects.filter(event=_event(), **extra)
        if label:
            qs = qs.filter(**{field: label})
        return _first(qs, f'{what} {label}'.strip()).pk

    def member(label):
        return _first(EventMember.objects.filter(event=_event(), role=label or 'contributor'), f'{label} member').pk

    def job(label):
        qs = IngestJob.objects.filter(event=_event())
        if label:
            qs = qs.filter(status=label)
        return str(_first(qs, f'{label} job').pk)

    def device(label):
        return _first(Device.objects.filter(event=_event(), preview_until__isnull=False), 'preview phone').pk

    def undo(label):
        from console.models import UndoEntry
        return _first(UndoEntry.objects.filter(event=_event(), used_at=None), 'undo entry').pk

    def changeset(label):
        return _first(ChangeSet.objects.filter(event=_event(), status=label or ChangeSet.PENDING), 'changeset').pk

    def change(label):
        from scrape.models import Change
        return _first(Change.objects.filter(changeset__event=_event(), label=label), f'change {label}').pk

    def locations(label):
        ids = list(Location.objects.filter(event=_event()).order_by('sort_order', 'pk').values_list('pk', flat=True))
        first = by(Location, 'name', label, 'location') if label else None
        return ([first] if first else []) + [i for i in ids if i != first]

    def time(label):
        """'day2 18:00': that time on the event's second day, in its time zone, as YYYY-MM-DDTHH:MM."""
        from zoneinfo import ZoneInfo
        day, _, clock = label.partition(' ')
        ev = _event()
        start = ev.start_time.astimezone(ZoneInfo(ev.timezone))
        date = (start + timedelta(days=int(day.removeprefix('day') or 1) - 1)).date()
        return f'{date.isoformat()}T{clock or "12:00"}'

    kinds = {
        'event': event,
        'locations': locations,
        'time': time,
        'location': lambda label: by(Location, 'name', label, 'location'),
        'item': lambda label: by(ScheduledItem, 'name', label, 'schedule item'),
        'notification': lambda label: by(Notification, 'title', label, 'notification'),
        'member': member,
        'invite': lambda label: by(EventInvite, 'email', label, 'invitation'),
        'revision': lambda label: by(EventRevision, 'summary', label, 'revision'),
        'changeset': changeset,
        'change': change,
        'job': job,
        'device': device,
        'undo': undo,
        'email': lambda label: HELPERS[0] if label in ('', 'helper', 'admin') else HELPERS[1],
    }
    kinds.update(_staff_kinds())
    return kinds


def _staff_kinds():
    """The staff areas' objects (Prospects, Platform, Diagnostics, Studio, AI credit, MCP)."""

    def model_pk(path, what, **filters):
        def find(label):
            from django.apps import apps
            model = apps.get_model(path)
            return _first(model.objects.filter(**filters), what).pk
        return find

    def site(label):
        """'$site': the DEMO event's website; '$site:held': one held for review; '$site:suspended': one taken down."""
        from studio.models import Site
        qs = {'held': Site.objects.filter(review_status=Site.REVIEW_HELD),
              'suspended': Site.objects.filter(suspended=True)}.get(label) or Site.objects.filter(event=_event())
        return _first(qs, f'{label} website'.strip()).pk

    def version(label):
        from studio.models import SiteVersion
        qs = SiteVersion.objects.filter(site__event=_event())
        return _first(qs.filter(number=int(label)) if label else qs, f'website version {label}'.strip()).pk

    def attachment(label):
        from agent.models import AgentAttachment
        qs = AgentAttachment.objects.filter(user=_event().user)
        return _first(qs.filter(name=label) if label else qs, f'attached file {label}'.strip()).pk

    def site_obj(path, what, field='site__event'):
        def find(label):
            from django.apps import apps
            model = apps.get_model(path)
            return _first(model.objects.filter(**{field: _event()}), what).pk
        return find

    def asset(label):
        from studio.models import StudioAsset
        return str(_first(StudioAsset.objects.filter(event=_event()), 'website asset').pk)

    def diagnostics(label):
        from diagnostics.models import DiagnosticSession
        return _first(DiagnosticSession.objects.all(), 'diagnostics session').code

    def invoice(label):
        from platform_admin.models import Invoice
        return _first(Invoice.objects.filter(event=_event()), 'invoice').number

    def test_event(label):
        from prospects.models import Prospect
        return _first(Prospect.objects.exclude(event=None), 'test event').event_id

    def jobrun(label):
        from background.models import JobRun
        qs = JobRun.objects.all()
        if label:
            qs = qs.filter(status=label)
        return _first(qs, f'{label} job run').pk

    return {
        'prospect': lambda label: model_pk('prospects.Prospect', f'prospect {label}', name=label or PROSPECT)(label),
        'contact': lambda label: model_pk('prospects.ProspectContact', f'prospect contact {label}',
                                          name=label or 'Sam Lee')(label),
        'pitch': model_pk('prospects.PitchDraft', 'pitch'),
        'claim': model_pk('prospects.ClaimRequest', 'event claim', status='pending'),
        'test_event': test_event,
        'upgrade': model_pk('platform_admin.UpgradeRequest', 'upgrade request'),
        'invoice': invoice,
        'jobrun': jobrun,
        'diagnostics': diagnostics,
        'report': lambda label: model_pk('diagnostics.DiagnosticReport', f'{label} diagnostics report',
                                         platform=label or 'android')(label),
        'answer_report': model_pk('diagnostics.AnswerReport', 'Ask Attnd answer report'),
        'override': model_pk('credit.AiLimitOverride', 'AI limit override'),
        'grant': model_pk('mcp_server.McpGrant', 'connected app', revoked_at=None),
        'symbols': model_pk('diagnostics.SymbolFile', 'symbol file'),
        'error_group': model_pk('diagnostics.ErrorGroup', 'error group'),
        'site': site,
        'asset': asset,
        'entry': site_obj('studio.FormSubmission', 'form entry'),
        'version': version,
        'studio_run': site_obj('studio.StudioRun', 'studio run'),
        'attachment': attachment,
        'expense': model_pk('platform_admin.Expense', 'expense'),
        'owner_entry': model_pk('platform_admin.OwnerEntry', 'owner entry'),
        'statement_line': model_pk('platform_admin.StatementLine', 'bank statement line', status='suggested'),
    }


def resolve(value, kinds=None):
    """The example with its '$kind:label' references replaced by the fixture's ids (LookupError when one is missing)."""
    kinds = kinds or _kinds()
    if isinstance(value, dict):
        return {k: resolve(v, kinds) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, kinds) for v in value]
    if isinstance(value, str) and value.startswith('$') and len(value) > 1:
        kind, _, label = value[1:].partition(':')
        if kind not in kinds:
            raise LookupError(f'unknown example reference {value}')
        return kinds[kind](label)
    return value


def shown(value):
    """The example as describe_action shows it: references as placeholders ('<event id>', '<location id: Taco Row>'),
    so a model fills in its own ids instead of copying the DEMO event's."""
    if isinstance(value, dict):
        return {k: shown(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shown(v) for v in value]
    if isinstance(value, str) and value.startswith('$') and len(value) > 1:
        kind, _, label = value[1:].partition(':')
        if kind == 'time':
            day, _, clock = label.partition(' ')
            return f'<YYYY-MM-DDTHH:MM: {clock} on day {day.removeprefix("day")} of the event>'
        if kind == 'locations':
            return f'<every location id, {label} first>'
        if kind == 'email':
            return '<an account email>'
        return f'<{kind.replace("_", " ")} id{": " + label if label else ""}>'
    return value


def references(value):
    """Every '$…' reference in an example."""
    if isinstance(value, dict):
        return [r for v in value.values() for r in references(v)]
    if isinstance(value, list):
        return [r for v in value for r in references(v)]
    return [value] if isinstance(value, str) and value.startswith('$') and len(value) > 1 else []


def build(owner):
    """The DEMO event owned by `owner`, its two helpers on the team, and one object of each staff kind."""
    import os

    from django.contrib.auth.models import User
    from django.core.management import call_command
    for email in HELPERS:
        User.objects.get_or_create(username=email, defaults={'email': email})
    with open(os.devnull, 'w') as out:
        call_command('load_demo_event', '--owner', owner.email, '--devices', '3', stdout=out, stderr=out)
    event = _event()
    _extras(event, owner)
    _staff_extras(event, owner)
    return event


def _extras(event, owner):
    from django.utils import timezone

    from events import preview
    from events.models import Device
    from scrape.models import IngestJob
    now = timezone.now()
    phone = Device.objects.filter(event=event).order_by('pk').first()
    if phone:
        preview.mark(phone, event, owner, now)
    IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, status=IngestJob.FAILED, trigger=IngestJob.TRIGGER_CONSOLE,
                             event=event, created_by=owner, urls=[event.source_urls[0]],
                             created_at=now - timedelta(minutes=40), finished_at=now - timedelta(minutes=39),
                             error='The website timed out.')
    IngestJob.objects.create(kind=IngestJob.KIND_REFRESH, status=IngestJob.RUNNING, trigger=IngestJob.TRIGGER_CONSOLE,
                             event=event, created_by=owner, urls=[event.source_urls[0]],
                             created_at=now - timedelta(minutes=2))
    from events.models import Event, Location, ScheduledItem
    Event.objects.create(name='Demo: Rehearsal (draft)', event_code=CODE + 'DRAFT', user=owner,
                         timezone=event.timezone, start_time=event.start_time + timedelta(days=60),
                         end_time=event.start_time + timedelta(days=60, hours=8), status=Event.STATUS_DRAFT)
    Event.objects.create(name='Demo: Spring Fling (ended)', event_code=CODE + 'PAST', user=owner,
                         timezone=event.timezone, start_time=event.start_time - timedelta(days=200),
                         end_time=event.start_time - timedelta(days=199), status=Event.STATUS_PUBLISHED, paid=True)
    Location.objects.filter(event=event, name='Main Stage').update(image_url='https://example.org/fort-worth-food-and-music-festival/main-stage.jpg')
    Location.objects.filter(event=event, name='Taco Row').update(locked_fields=['snippet'])
    ScheduledItem.objects.filter(event=event, name='Velvet Mesquite').update(locked_fields=['description'])
    # Screen layouts: a custom Home and an order of its own for food places (reset / remove_screen_override).
    place = [{'type': 'header'}, {'type': 'about'}, {'type': 'walk_map'}, {'type': 'directions'}]
    Event.objects.filter(pk=event.pk).update(layout_config={'screens': {
        'home': {'sections': [{'type': 'header'}, {'type': 'status'}, {'type': 'urgent'}]},
        'place_detail': {'sections': place, 'overrides': [{'match': 'category:Food', 'sections': place[:2]}]}}})


MAPPING = """\
# compiler: R8
com.arcu.attnd.ui.EventViewModel -> a.b.c:
    1:4:void refresh(boolean):40:43 -> b
"""


def _staff_extras(event, owner):
    """One object of each staff kind: billing, background jobs, diagnostics, AI credit, a connected app, Undo."""
    import gzip
    import uuid
    from decimal import Decimal

    from django.contrib.auth.models import User
    from django.utils import timezone
    from oauth2_provider.models import get_application_model

    from background.models import JobRun
    from console import undo
    from credit.models import AiLimitOverride
    from diagnostics.models import AnswerReport, DiagnosticReport, DiagnosticSession, ErrorGroup, SymbolFile
    from events.models import Location
    from mcp_server import grants
    from platform_admin.models import Invoice, UpgradeRequest
    now = timezone.now()
    helper = User.objects.get(username=HELPERS[1])
    Invoice.objects.create(number='ATT-2026-0901', event=event, plan='standard', description='Standard plan',
                           amount_usd=Decimal('299'), status=Invoice.PAID, paid_at=now - timedelta(days=8),
                           billed_to=owner.email, created_by=owner)
    UpgradeRequest.objects.create(event=event, requested_by=owner, kind=UpgradeRequest.STUDIO,
                                  price_usd=Decimal('599'), message='We want the website too.')
    from scrape.models import IngestJob
    for status, ran in ((IngestJob.FAILED, JobRun.FAILED), (IngestJob.RUNNING, JobRun.RUNNING)):
        job = IngestJob.objects.get(event=event, status=status)
        JobRun.objects.create(name='ingest', key=f'ingest:{job.pk}', status=ran, started_at=job.created_at,
                              finished_at=job.finished_at, event_id=event.pk, user_id=owner.pk)
    DiagnosticSession.objects.create(code='DEMO42', platform='ios', reason='debug', last_entry_at=now, event_id=event.pk)
    DiagnosticReport.objects.create(platform='android', kind='crash', signature='demo-android', app_version='2.0.131',
                                    build='131000', summary='IllegalStateException: boom',
                                    stack='java.lang.IllegalStateException: boom\n\tat a.b.c.b(SourceFile:2)')
    DiagnosticReport.objects.create(platform='ios', kind='crash', signature='demo-ios', app_version='2.0',
                                    build='200', payload={'callStackTree': {'callStacks': [{'threadAttributed': True, 'callStackRootFrames': [
                                        {'binaryUUID': '9A1D7C1E-0B6F-4A55-8E1A-2B3C4D5E6F70', 'binaryName': 'Attnd',
                                         'offsetIntoBinaryTextSegment': 123456, 'address': 4295000000}]}]}})
    AnswerReport.objects.create(event_id=event.pk, event_name=event.name, platform='ios', app_version='2.0.180',
                                question='Where are the tacos?', answer='Taco Row is next to the Main Stage.',
                                reason='wrong')
    SymbolFile.objects.create(app_version='2.0.131', build='131000', data=gzip.compress(MAPPING.encode()),
                              size=len(MAPPING), sha256='0' * 64)
    ErrorGroup.objects.create(fingerprint='d' * 40, source='server', event='server.exception', title='KeyError: x',
                              first_seen=now - timedelta(days=1), last_seen=now, count=3)
    AiLimitOverride.objects.create(user=helper, monthly_usd=Decimal('20'), note='Runs three festivals',
                                   updated_by=owner)
    app = get_application_model().objects.create(
        name='Claude', client_type='public', redirect_uris='https://claude.ai/api/mcp/auth_callback',
        authorization_grant_type='authorization-code')
    grants.start(owner, app, uuid.uuid4(), 'https://claude.ai/api/mcp/auth_callback')
    _prospects(event, owner, helper)
    _studio(event, owner)
    _books(owner)
    with undo.recording(owner) as rec:
        booth = Location.objects.get(event=event, name='Info Booth')
        booth.snippet = 'Maps, lost & found, phone charging'
        booth.save()
    undo.finalize(rec, 'Edited Info Booth')


def _prospects(event, owner, helper):
    """Two prospects: one with a test event (a contact, a pitch, a pitch page, an organizer's claim), one without."""
    from django.utils import timezone

    from events.models import Event
    from prospects.models import ClaimRequest, PitchDraft, PitchPage, Prospect, ProspectContact
    now = timezone.now()
    start = (now + timedelta(days=75)).replace(hour=23, minute=0, second=0, microsecond=0)
    test = Event.objects.create(name=PROSPECT, event_code=CODE + 'TEST', user=owner, timezone='America/Chicago',
                                start_time=start, end_time=start + timedelta(hours=5), testing_only=True,
                                status=Event.STATUS_PUBLISHED, address='Panther Island, Fort Worth, TX')
    lantern = Prospect.objects.create(name=PROSPECT, organizer='Trinity Arts Council', city='Fort Worth',
                                      venue='Panther Island', urls=['https://example.org/lantern-fest'],
                                      start_date=start.date(), fit_score=8, status='test_event_created', event=test)
    sam = ProspectContact.objects.create(prospect=lantern, name='Sam Lee', role='Festival director',
                                         email='sam@lanternfest.example.org',
                                         source_url='https://example.org/lantern-fest/team')
    PitchDraft.objects.create(prospect=lantern, contact=sam, to=sam.email, subject='Your festival in the Attnd app',
                              body='Hi Sam, …', created_by=owner)
    PitchPage.objects.create(prospect=lantern, token='demo-pitch-page-token', created_by=owner)
    ClaimRequest.objects.create(event=test, prospect=lantern, user=helper, email=helper.email,
                                role='Volunteer coordinator', note='I run the volunteers.')
    Prospect.objects.create(name='Magnolia Night Market', organizer='Near Southside Inc.', city='Fort Worth',
                            venue='Magnolia Avenue', urls=['https://example.org/magnolia-night-market'],
                            start_date=(now + timedelta(days=40)).date(), fit_score=6, status='new')


PAGE = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Fort Worth Food & Music Festival</title>'
        '</head><body><h1>Fort Worth Food &amp; Music Festival</h1><p>Three days of Texas food, live music and local '
        'makers along the Trinity River.</p><a href="lineup.html">Lineup</a></body></html>')


def _png():
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (8, 6), (178, 58, 30)).save(buf, format='PNG')
    return buf.getvalue()


def _studio(event, owner):
    """The DEMO event on Studio: a published website (versions 1-3), a photo, a form entry, a report, a failed run, a
    file attached in the chat; plus a website held for review and one taken down (the test and draft events)."""
    from agent.models import AgentAttachment
    from events.models import Event
    from studio import publishing
    from studio.assets import create_asset
    from studio.models import FormSubmission, Site, SiteReport, StudioRun
    Event.objects.filter(pk=event.pk).update(plan=Event.PLAN_STUDIO)
    event.refresh_from_db()
    site = publishing.ensure_site(event, owner)
    lineup = PAGE.replace('<h1>', '<h1>Lineup: ')
    first = publishing.new_version(site, owner, files={'index.html': PAGE, 'lineup.html': lineup,
                                                       'styles.css': 'body{color:#B23A1E}'}, summary='First design')
    publishing.publish(site, first, owner)
    publishing.new_version(site, owner, files={**first.files, 'styles.css': 'body{color:#1F7A8C}'},
                           summary='River teal text')
    create_asset(event, _png(), 'sunset.png', user=owner, describe=False, description='Sunset over the river stage')
    FormSubmission.objects.create(site=site, form='volunteer', data={'name': 'Ana', 'email': 'ana@example.org'},
                                  page='index.html')
    SiteReport.objects.create(site=site, reason=SiteReport.REASONS[0][0], details='Looks like a copy of our site.')
    StudioRun.objects.create(site=site, created_by=owner, prompt='Make the lineup page bigger',
                             status=StudioRun.FAILED, error='The AI provider timed out.')
    AgentAttachment.objects.create(user=owner, name='flyer.png', content_type='image/png', size=len(_png()),
                                   data=_png())
    for code, fields in (('TEST', {'review_status': Site.REVIEW_HELD}),
                         ('DRAFT', {'suspended': True, 'suspended_reason': 'Reported as a scam'})):
        other = Event.objects.get(event_code=CODE + code)
        held = publishing.ensure_site(other, owner)
        version = publishing.new_version(held, owner, files={'index.html': PAGE}, summary='First design')
        Site.objects.filter(pk=held.pk).update(held_version=version if code == 'TEST' else None,
                                               published=version if code == 'DRAFT' else None, **fields)


STATEMENT = 'Date,Description,Amount\n2026-12-03,HEROKU*HOSTING,-25.00\n2026-12-04,CHECK DEPOSIT,500.00\n'


def _books(owner):
    """Platform → Books: an expense, an owner contribution, a bank statement line to decide and its CSV attached."""
    from datetime import date
    from decimal import Decimal

    from agent.models import AgentAttachment
    from platform_admin.models import BankStatement, Expense, OwnerEntry, StatementLine
    heroku = Expense.objects.create(date=date(2026, 12, 1), payee='Heroku', amount_usd=Decimal('25'),
                                    category='other', description='Heroku hosting', created_by=owner)
    OwnerEntry.objects.create(date=date(2026, 12, 1), kind='contribution', amount_usd=Decimal('500'),
                              note='Opening deposit', created_by=owner)
    statement = BankStatement.objects.create(bank='Mercury', filename='november.csv', uploaded_by=owner)
    StatementLine.objects.create(statement=statement, bank='Mercury', date=date(2026, 11, 30),
                                 description='FIGMA MONTHLY', amount_usd=Decimal('-15'), fingerprint='demo-figma',
                                 status=StatementLine.SUGGESTED, expense=heroku)
    AgentAttachment.objects.create(user=owner, name='statement.csv', content_type='text/csv',
                                   size=len(STATEMENT), data=STATEMENT.encode())
