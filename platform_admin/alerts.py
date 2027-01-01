"""Staff alerts, the platform side (docs/web/emails.md → Staff alerts): the switches and the alert log that
attnd/staff_alerts.py asks for (provided from PlatformAdminConfig.ready), the alerts no single request makes (new
events, app opens) and the scheduler's `staff_alerts` step: the visitor digest, the weekly summary, published events
that started unpaid, the day's AI spend and the log's retention.

    off_kinds()                 kinds switched off on Platform → Staff alerts (PlatformSettings.staff_alerts_off)
    claim(kind, ref, key, …)    the StaffAlert row for a new key (None when that key was already used)
    scheduled(now)              the scheduler step: each digest once (its key is its day or week)
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone

from attnd import staff_alerts
from attnd.zones import tz_or_utc

DIGEST_HOUR = 7  # the owner's morning (STAFF_ALERT_TIME_ZONE): yesterday's visitors, Monday's weekly summary
COLLECT = timedelta(minutes=10)
SUMMARY_GAP = timedelta(hours=1)
SUMMARY_ROWS = 25
ALERTS_PER_HOUR = 3
WAIT_AT_MOST = timedelta(days=2)
LAST_SUMMARY = 'staff_alerts:summary'
UNPAID_LOOKBACK = timedelta(days=3)  # events that started in the last 3 days (older ones were never news)


# ---------------------------------------------------------------------------
# What attnd.staff_alerts asks for
# ---------------------------------------------------------------------------

def off_kinds():
    from platform_admin.models import PlatformSettings
    return set(PlatformSettings.load().staff_alerts_off or [])


def claim(kind, ref, key, subject):
    """The log row of a new alert; None when `key` was already claimed (that happening was emailed)."""
    from platform_admin.models import StaffAlert
    values = {'kind': kind, 'ref': ref[:80], 'subject': subject[:200]}
    if key is None:
        return StaffAlert.objects.create(**values)
    try:
        with transaction.atomic():
            return StaffAlert.objects.create(key=str(key)[:200], **values)
    except IntegrityError:  # Not logged: the key is taken, which is the point (the alert was sent once)
        return None


def has_room():
    """Whether an alert may go out by itself: under ALERTS_PER_HOUR, and Azure refused nothing lately. The limit is
    shared with the emails customers need, and with everything else in the subscription."""
    from console.mail import INTERNAL, KINDS
    from platform_admin import outbox
    from platform_admin.models import EmailLog
    internal = [k for k, (_, category) in KINDS.items() if category == INTERNAL]
    return not outbox.refused_lately() and EmailLog.objects.filter(
        kind__in=internal, created_at__gte=timezone.now() - timedelta(hours=1),
        status__in=(EmailLog.SENT, EmailLog.DELIVERED, EmailLog.LOGGED)).count() < ALERTS_PER_HOUR


def _due(kind):
    """When a waiting alert may go out: the next morning for `daily`, else after ten minutes of collecting."""
    now = timezone.now()
    if staff_alerts.KINDS[kind].when != staff_alerts.DAILY:
        return now + COLLECT
    zone = staff_alerts.time_zone()
    local = timezone.localtime(now, zone)
    day = local.date() + timedelta(days=1 if local.hour >= DIGEST_HOUR else 0)
    return datetime.combine(day, time(DIGEST_HOUR), zone)


def logged(row, summary, context, link, sent, wait=False):
    from platform_admin.models import StaffAlert
    StaffAlert.objects.filter(pk=row.pk).update(
        summary=[str(p)[:4000] for p in summary][:20], context=[[str(k), str(v)[:500]] for k, v in context][:20],
        link=str(link)[:500], sent=min(int(sent), 32767), due_at=_due(row.kind) if wait else None)


def send_waiting(now=None):
    """Email the alerts that are due: one by itself, several as one email per person. At most once an hour, and not
    while Azure refuses emails. Returns how many alerts went out."""
    from django.core.cache import cache

    from console import mail
    from platform_admin import outbox
    from platform_admin.models import StaffAlert
    now = now or timezone.now()
    waiting = StaffAlert.objects.filter(due_at__isnull=False)
    waiting.filter(created_at__lt=now - WAIT_AT_MOST).update(due_at=None)
    if not waiting.filter(due_at__lte=now).exists() or mail.quiet() or outbox.refused_lately():
        return 0
    if not cache.add(LAST_SUMMARY, 1, SUMMARY_GAP.total_seconds()):  # also keeps two processes apart
        return 0
    people, done = {}, []
    for row in waiting.filter(due_at__lte=now).order_by('created_at', 'id'):
        to = staff_alerts.recipients(row.kind) if staff_alerts.enabled(row.kind) else []
        if not to:
            StaffAlert.objects.filter(pk=row.pk).update(due_at=None)
        for address in to:
            people.setdefault(address, []).append(row)
    for address, rows in people.items():
        if len(rows) == 1:
            row = rows[0]
            sent = staff_alerts.email(row.kind, [address], row.ref, row.subject, row.summary, row.context, row.link)
        else:
            sent = _summary(mail, address, rows)
        if sent:
            done += [row.pk for row in rows]
    for pk in set(done):
        StaffAlert.objects.filter(pk=pk).update(due_at=None, sent=done.count(pk))
    if people and not done:
        cache.set(LAST_SUMMARY, 1, 900)  # refused: again in a quarter of an hour, or once Azure takes emails again
    return len(set(done))


def _summary(mail, address, rows):
    lines = []
    for row in rows[:SUMMARY_ROWS]:
        whole = row.kind in ('visitor_digest', 'weekly')
        lines += [f'{row.subject} [{row.ref}]', *(row.summary if whole else row.summary[:1]), row.link]
    if len(rows) > SUMMARY_ROWS:
        lines.append(f'… and {len(rows) - SUMMARY_ROWS} more on the Staff alerts page.')
    return mail.send('alert_summary', [address], f'{len(rows)} alerts: {rows[0].subject[:80]}, and more',
                     heading=f'{len(rows)} things happened on Attnd', paragraphs=lines,
                     button={'label': 'Open Platform → Staff alerts', 'url': mail.site_url(reverse('platform:staff_alerts'))})


def save_off(kinds, user):
    """Platform → Staff alerts: the kinds switched off (unknown names dropped). Returns (before, after)."""
    from platform_admin.models import PlatformSettings
    conf = PlatformSettings.load()
    if conf._state.adding:
        conf.save()
    before = sorted(conf.staff_alerts_off or [])
    conf.staff_alerts_off = sorted({k for k in kinds if k in staff_alerts.KINDS})
    conf.updated_by = user
    conf.save(update_fields=['staff_alerts_off', 'updated_by', 'updated_at'])
    return before, conf.staff_alerts_off


def kind_rows():
    """Every kind for the settings page and the read: name, label, group, prefix, who gets it, on / off and why."""
    from django.contrib.auth.models import Permission
    off, env_off = off_kinds(), staff_alerts.env_off()
    names = dict(((p.content_type.app_label + '.' + p.codename), p.name) for p in
                 Permission.objects.select_related('content_type').filter(
                     codename__in=[k.permission.split('.', 1)[1] for k in staff_alerts.KINDS.values()]))
    last = dict(_last_sent())
    return [{'kind': name, 'label': k.label, 'group': k.group, 'prefix': k.prefix, 'mail_kind': k.mail_kind,
             'permission': k.permission, 'permission_name': names.get(k.permission, k.permission),
             'on': name not in off and name not in env_off, 'switched_on': name not in off, 'env_off': name in env_off, 'last': last.get(name)}
            for name, k in sorted(staff_alerts.KINDS.items(),
                                  key=lambda kv: (staff_alerts.GROUPS.index(kv[1].group), kv[1].label))]


def _last_sent():
    from django.db.models import Max

    from platform_admin.models import StaffAlert
    return StaffAlert.objects.values_list('kind').annotate(at=Max('created_at'))


# ---------------------------------------------------------------------------
# New events by organizers (Event post_save, connected in ready)
# ---------------------------------------------------------------------------

def on_event_saved(sender, instance, created, **kwargs):
    """Kind `new_event`: an organizer who isn't staff created or imported an event (after its transaction commits,
    so an AI import's places and schedule are counted)."""
    if not created or kwargs.get('raw') or instance.testing_only:
        return
    event_id = instance.pk
    transaction.on_commit(lambda: new_event_alert(event_id))


def new_event_alert(event_id):
    from events.models import Event
    event = Event.objects.select_related('user').filter(pk=event_id).first()
    if event is None or not staff_alerts.is_customer(event.user):
        return 0
    ref = staff_alerts.reference('new_event', event.pk)
    imported = bool(event.source_urls or event.source_text)
    places, items = event.location_set.count(), event.scheduleditem_set.count()
    how = 'imported with AI' if imported else 'created'
    tz = event.timezone or 'UTC'
    start = timezone.localtime(event.start_time, tz_or_utc(tz)) if event.start_time else None
    return staff_alerts.send(
        'new_event', ref, f'New event: {event.name} by {event.user.email}',
        [f'{event.user.email} {how} “{event.name}” ({event.get_status_display().lower()}, {places} places, {items} '
         'schedule items).',
         'Their first event is the moment to help: the import notes and the free phone limit show on its Platform page.'],
        f"{reverse('platform:event', args=[event.pk])}?ref={ref}", link_label='Open the event in Platform',
        context=[('Event', f'{event.name} ({event.event_code}, id {event.pk})'), ('Owner', event.user.email),
                 ('Starts', f'{start:%b %-d, %Y %-I:%M %p} ({tz})' if start and not event.dates_unknown else
                  'dates unknown'),
                 ('Address', event.address[:200]), ('From', ', '.join(event.source_urls[:3]) if imported else ''),
                 ('Their events', event.user.event_set.count())])


# ---------------------------------------------------------------------------
# The scheduler step (events/management/commands/run_scheduled_tasks.py → staff_alerts)
# ---------------------------------------------------------------------------

def scheduled(now=None):
    """Each digest at most once (its key is its day / week / event), so running every 10 minutes is safe."""
    now = now or timezone.now()
    local = timezone.localtime(now, staff_alerts.time_zone())
    done = {}
    if local.hour >= DIGEST_HOUR:
        done['visitor_digest'] = visitor_digest(local.date() - timedelta(days=1))
        if local.weekday() == 0:
            done['weekly'] = weekly_summary(local.date() - timedelta(days=7))
    done['unpaid_started'] = unpaid_started(now)
    done['ai_spend'] = ai_spend(now)
    done['emailed'] = send_waiting()
    from platform_admin.models import GeoBlockDay, Journey, StaffAlert, VisitSession
    done['purged'] = StaffAlert.purge() + VisitSession.purge() + Journey.purge() + GeoBlockDay.purge()
    return {k: v for k, v in done.items() if v}


def _day_bounds(day):
    tz = staff_alerts.time_zone()
    start = datetime.combine(day, time.min, tz)
    return start, start + timedelta(days=1)


def visitor_digest(day):
    """Kind `visitor_digest`: one day's real visitor sessions (VisitSession: attnd.app, Studio sites, app opens)."""
    from collections import Counter

    from platform_admin.models import VisitSession
    if not staff_alerts.enabled('visitor_digest'):
        return 0
    rows = list(VisitSession.objects.filter(day=day).order_by('started_at'))
    if not rows:
        return 0  # nobody came: nothing to read
    stamp = int(day.strftime('%Y%m%d'))
    ref = staff_alerts.reference('visitor_digest', stamp)
    by_site = Counter(r.site for r in rows)
    labels = dict(VisitSession.SITES)
    pages = Counter(p for r in rows if r.site in (VisitSession.ATTND, VisitSession.STUDIO) for p in set(r.pages))
    cities = Counter(r.city for r in rows if r.city)
    refs = Counter(r.referrer for r in rows if r.referrer)
    summary = [
        f'{len(rows)} visitor sessions on {day:%A, %b %-d}: '
        + ', '.join(f'{n} on {labels[s]}' for s, n in by_site.most_common()) + '; '
        f'{sum(1 for r in rows if r.first_visit)} first visits, {sum(r.views for r in rows)} page views.',
        'Top pages: ' + (', '.join(f'{p} ({n})' for p, n in pages.most_common(8)) or '—') + '.',
        'Cities: ' + (', '.join(f'{c} ({n})' for c, n in cities.most_common(8)) or 'none known') + '.',
        'Referrers: ' + (', '.join(f'{h} ({n})' for h, n in refs.most_common(8)) or 'none (direct)') + '.',
    ]
    for r in rows[:15]:
        where = ', '.join(filter(None, [r.city, f'from {r.referrer}' if r.referrer else '', r.client]))
        summary.append(f'• {r.started_at.astimezone(staff_alerts.time_zone()):%-I:%M %p} {labels[r.site]} '
                       f'{r.label}{" (first visit)" if r.first_visit else ""}{f" · {where}" if where else ""}: '
                       + ' → '.join(r.pages[:6]) + (' …' if len(r.pages) > 6 else ''))
    if len(rows) > 15:
        summary.append(f'… and {len(rows) - 15} more on the Visitors page.')
    return staff_alerts.send(
        'visitor_digest', ref, f'Visitors {day:%a %b %-d}: {len(rows)} sessions', summary,
        f"{reverse('platform:visitors')}?day={day.isoformat()}&ref={ref}", link_label='Open Platform → Visitors',
        context=[('Day', f'{day.isoformat()} ({staff_alerts.time_zone().key})'),
                 *[(labels[s], n) for s, n in by_site.most_common()]],
        key=f'visitor_digest:{day.isoformat()}')


def weekly_summary(start_day):
    """Kind `weekly`: the week from `start_day` (a Monday) to Sunday: sign-ups, events, claims, revenue, refunds,
    disputes and the top errors."""
    from django.contrib.auth.models import User

    from diagnostics.models import ErrorGroup
    from events.models import Device, Event
    from platform_admin.models import Invoice, StaffAlert, UpgradeRequest, VisitSession
    from prospects.models import ClaimRequest
    if not staff_alerts.enabled('weekly'):
        return 0
    since, _ = _day_bounds(start_day)
    until = since + timedelta(days=7)
    week = Q(created_at__gte=since, created_at__lt=until)
    signups = [u for u in User.objects.filter(date_joined__gte=since, date_joined__lt=until).order_by('date_joined')
               if staff_alerts.is_customer(u)]
    events = Event.objects.filter(week, testing_only=False).select_related('user')
    customer_events = [e for e in events if staff_alerts.is_customer(e.user)]
    claims = ClaimRequest.objects.filter(week)
    paid = Invoice.objects.filter(status=Invoice.PAID, paid_at__gte=since, paid_at__lt=until)
    revenue = paid.aggregate(t=Sum('amount_usd'))['t'] or Decimal('0')
    charged = sum((i.charged_usd for i in paid), Decimal('0'))
    refunds = [r for i in Invoice.objects.filter(refunded_at__gte=since) for r in i.refunds
               if since.isoformat() <= str(r.get('at', '')) < until.isoformat()]
    refunded = sum((Decimal(str(r.get('amount_usd') or 0)) for r in refunds), Decimal('0'))
    disputes = StaffAlert.objects.filter(week, kind='dispute').count()
    requests = UpgradeRequest.objects.filter(week)
    joins = Device.objects.real().attendees().filter(joined_at__gte=since, joined_at__lt=until).count()
    visits = VisitSession.objects.filter(day__gte=start_day, day__lt=start_day + timedelta(days=7))
    errors = ErrorGroup.objects.filter(last_seen__gte=since).order_by('-count')[:5]
    stamp = int(start_day.strftime('%Y%m%d'))
    ref = staff_alerts.reference('weekly', stamp)
    end_day = start_day + timedelta(days=6)
    summary = [
        f'The week of {start_day:%b %-d}–{end_day:%b %-d}: {len(signups)} new organizers, {len(customer_events)} new '
        f'events by organizers, {claims.count()} claims ({claims.filter(status="approved").count()} approved), '
        f'{requests.count()} upgrade requests.',
        f'Revenue: ${revenue:,.2f} from {paid.count()} paid invoices (${charged:,.2f} charged with sales tax); '
        f'refunds: ${refunded:,.2f} ({len(refunds)}); disputes: {disputes}.',
        f'Attendees: {joins} phones joined events; visitors: {visits.count()} sessions '
        f'({visits.filter(first_visit=True).count()} first visits).',
        'New organizers: ' + (', '.join(u.email for u in signups[:10]) or 'none') + '.',
        'Top errors: ' + ('; '.join(f'#{g.pk} {g.title[:80]} ({g.count}×, {g.get_status_display().lower()})'
                                    for g in errors) or 'none') + '.',
    ]
    return staff_alerts.send(
        'weekly', ref, f'Attnd week of {start_day:%b %-d}: {len(signups)} sign-ups, ${revenue:,.0f} revenue', summary,
        f"{reverse('platform:staff_alerts')}?ref={ref}", link_label='Open it in Platform → Staff alerts',
        context=[('Week', f'{start_day.isoformat()} to {end_day.isoformat()} ({staff_alerts.time_zone().key})'),
                 ('Sign-ups', len(signups)), ('Events', len(customer_events)), ('Claims', claims.count()),
                 ('Revenue', f'${revenue:,.2f}'), ('Refunds', f'${refunded:,.2f}'), ('Disputes', disputes)],
        after=['Duet: whats_new with since = the week’s start has the rows behind these numbers.'],
        key=f'weekly:{start_day.isoformat()}')


def unpaid_started(now):
    """Kind `unpaid_started`: a published event (an organizer's, not a test copy) whose start passed while it is still
    unpaid: once per event."""
    from events.models import Device, Event
    if not staff_alerts.enabled('unpaid_started'):
        return 0
    sent = 0
    events = (Event.objects.filter(status=Event.STATUS_PUBLISHED, paid=False, testing_only=False, dates_unknown=False,
                                   start_time__lte=now, start_time__gte=now - UNPAID_LOOKBACK)
              .select_related('user').order_by('start_time')[:50])
    for event in events:
        if not staff_alerts.is_customer(event.user):
            continue
        ref = staff_alerts.reference('unpaid_started', event.pk)
        phones = Device.objects.real().filter(event_id=event.pk).count()
        sent += staff_alerts.send(
            'unpaid_started', ref, f'Started unpaid: {event.name}',
            [f'“{event.name}” ({event.user.email}) started {timezone.localtime(event.start_time, tz_or_utc(event.timezone)):%b %-d at %-I:%M %p} '
             f'({event.timezone}) and is still on Free: its attendees hit the free phone limit.',
             'Send the invoice, mark it paid if they paid another way, or give it an override.'],
            f"{reverse('platform:event', args=[event.pk])}?ref={ref}", link_label='Open the event in Platform',
            context=[('Event', f'{event.name} ({event.event_code}, id {event.pk})'), ('Owner', event.user.email),
                     ('Phones joined', phones), ('Open invoices', event.invoices.filter(status='open').count())],
            after=['Duet: send_invoice or mark_event_paid (both ask first).'])
    return sent


def ai_spend(now):
    """Kind `ai_spend`: all AI calls today (UTC, the ledger's day) passed AiLimits.daily_alert_usd; once a day."""
    from credit import ledger
    from credit.models import AiSpend
    if not staff_alerts.enabled('ai_spend'):
        return 0
    amount = Decimal(getattr(ledger.limits(), 'daily_alert_usd', 0) or 0)
    if not amount:
        return 0
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = AiSpend.objects.filter(created_at__gte=start)
    spent = today.aggregate(t=Sum('cost_usd'))['t'] or Decimal('0')
    if spent < amount:
        return 0
    by_feature = today.values('feature').annotate(t=Sum('cost_usd'), n=Count('id')).order_by('-t')[:6]
    by_event = today.exclude(event=None).values('event_id', 'event__name').annotate(t=Sum('cost_usd')).order_by('-t')[:5]
    stamp = int(start.strftime('%Y%m%d'))
    ref = staff_alerts.reference('ai_spend', stamp)
    return staff_alerts.send(
        'ai_spend', ref, f'AI spend today passed ${amount:,.0f}: ${spent:,.2f}',
        [f'All AI calls together have cost ${spent:,.2f} today (UTC), past the daily alert of ${amount:,.2f} '
         f'(this month: ${ledger.platform_total():,.2f}).',
         'By feature: ' + ', '.join(f'{r["feature"]} ${r["t"]:,.2f} ({r["n"]} calls)' for r in by_feature) + '.',
         'By event: ' + (', '.join(f'{r["event__name"]} (id {r["event_id"]}) ${r["t"]:,.2f}' for r in by_event)
                         or 'none') + '.'],
        f"{reverse('credit:spend')}?ref={ref}", link_label='Open AI spend in Platform',
        context=[('Day (UTC)', start.date().isoformat()), ('Spent', f'${spent:,.4f}'),
                 ('Alert at', f'${amount:,.2f} (AI spend → limits)')],
        key=f'ai_spend:{start.date().isoformat()}')


# ---------------------------------------------------------------------------
# Reads (platform_admin/reads.py: staff_alerts, visitors)
# ---------------------------------------------------------------------------

def _row(row, full=False):
    from django.conf import settings
    link = row.link if row.link.startswith('http') or not row.link else settings.SITE_URL + row.link
    out = {'ref': row.ref, 'kind': row.kind, 'subject': row.subject, 'at': row.created_at.isoformat(),
           'emailed': row.sent, 'link': link}
    if full:
        out.update(summary=row.summary, context=[{'label': c[0], 'value': c[1]} for c in row.context if len(c) == 2])
    return out


def tool(a):
    """`staff_alerts`: one alert by its reference, else the kinds and the latest alerts."""
    from platform_admin.models import StaffAlert
    ref = str(a.get('ref') or '').strip()
    if ref:
        found = staff_alerts.parse(ref)
        if not found:
            return {'error': f'{ref[:80]} is not a staff alert reference (ATTND-<PREFIX>-<ENV>-<ids>).'}
        rows = StaffAlert.objects.filter(ref=found['ref']).order_by('-created_at')[:5]
        if not rows:
            return {'ref': found['ref'], 'kind': found['kind'], 'env': found['env'],
                    'error': 'No alert with this reference here (it may be from another environment, or older than '
                             'the log keeps).'}
        return {'alerts': [_row(r, full=True) for r in rows]}
    try:
        limit = max(1, min(int(a.get('limit') or 30), 100))
    except (TypeError, ValueError):  # Not logged: a bad limit uses the default
        limit = 30
    rows = StaffAlert.objects.all()
    kind = str(a.get('kind') or '')
    if kind in staff_alerts.KINDS:
        rows = rows.filter(kind=kind)
    return {'off_on_server': sorted(staff_alerts.env_off()),
            'kinds': [{**{k: v for k, v in r.items() if k not in ('switched_on', 'mail_kind', 'last')},
                       'last': r['last'].isoformat() if r['last'] else None} for r in kind_rows()],
            'alerts': [_row(r) for r in rows[:limit]]}


def visitors_tool(a):
    """`visitors`: one day's real visitor sessions."""
    from datetime import date

    from platform_admin.models import VisitSession
    try:
        day = date.fromisoformat(str(a.get('day') or ''))
    except ValueError:  # Not logged: no or a bad day means today
        day = staff_alerts.today()
    labels = dict(VisitSession.SITES)
    rows = VisitSession.objects.filter(day=day).order_by('started_at')[:300]
    return {'day': day.isoformat(), 'time_zone': staff_alerts.time_zone().key,
            'sessions': [{'site': labels[r.site], 'where': r.label, 'started': r.started_at.isoformat(),
                          'first_visit': r.first_visit, 'views': r.views, 'pages': r.pages, 'referrer': r.referrer,
                          'city': r.city, 'device': r.client} for r in rows]}
