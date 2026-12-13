"""What the visitor journeys say (platform_admin/journeys.py records them; docs/web/platform-and-billing.md →
Journeys): the funnel, the drop-offs, the sessions list, one session's timeline and a short "insights" summary. The
Platform → Journeys page, its components (platform_admin/journey_components.py) and the MCP / chat reads
(platform_admin/reads.py) all call these, so every surface says the same.

A **cohort** is the journeys that *started* (landed on attnd.app) in the window, filtered by source, device and
country; their progress counts whenever it happened (someone who landed on the 1st and paid on the 20th is in the
1st's cohort as paid). A stage counts journeys that reached it or a later one (`Journey.reached`), so a skipped
stage (no email confirmation, a payment without publishing) never makes the funnel go up. A journey with no step in
the last ACTIVE_MINUTES (30) has stopped; its last page and step are where it dropped off.

**Who** (`who`): `humans` (the default: journeys under the bot score's threshold, platform_admin/bot_score.py),
`bots` (likely bots only) or `all`. Every view, component and read says which it counted.
"""
from collections import Counter
from datetime import date, datetime, time, timedelta
from statistics import median

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from platform_admin import bot_score, journey_flow, journeys

DEFAULT_DAYS = 30
MAX_DAYS = 90
ACTIVE_MINUTES = 30
VISIT_GAP = timedelta(minutes=30)  # a pause this long starts a new visit on the timeline
DEVICES = ('desktop', 'ios', 'android')
WHO = {'humans': 'likely humans', 'bots': 'likely bots', 'all': 'humans and bots'}
PAGE_SIZE = 50


def _zone():
    from attnd import staff_alerts
    return staff_alerts.time_zone()


def _day(value):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or '').strip())
    except ValueError:  # Not logged: no or a bad date means the default window
        return None


def window(days=None, start=None, end=None):
    """(first day, last day, label) in the owner's time zone: `start`–`end`, else the last `days` (30) days."""
    from attnd import staff_alerts
    today = staff_alerts.today()
    first, last = _day(start), _day(end)
    if first and last and first <= last:
        first = max(first, today - timedelta(days=MAX_DAYS))
        return first, min(last, today), f'{first:%b %-d} – {min(last, today):%b %-d, %Y}'
    try:
        n = max(1, min(int(days or DEFAULT_DAYS), MAX_DAYS))
    except (TypeError, ValueError):  # Not logged: a bad number means the default
        n = DEFAULT_DAYS
    return today - timedelta(days=n - 1), today, f'Last {n} days'


def filters_of(data):
    """The filters a page's GET, a component's kwargs or a read's args give (all optional)."""
    data = data or {}
    device = str(data.get('device') or '').lower()
    who = str(data.get('who') or '').lower()
    return {'days': data.get('days') or '', 'start': data.get('start') or '', 'end': data.get('end') or '',
            'who': who if who in WHO else 'humans',
            'source': str(data.get('source') or '').strip().lower()[:60],
            'device': device if device in DEVICES else '',
            'country': str(data.get('country') or '').strip().upper()[:2],
            'stage': str(data.get('stage') or '') if str(data.get('stage') or '') in journeys.STAGE_INDEX else '',
            'flow': str(data.get('flow') or '')[:240] if journey_flow.parse(str(data.get('flow') or '')[:240]) else ''}


def cohort(f):
    from platform_admin.models import Journey
    first, last, _ = window(f.get('days'), f.get('start'), f.get('end'))
    tz = _zone()
    rows = Journey.objects.filter(started_at__gte=datetime.combine(first, time.min, tz),
                                  started_at__lt=datetime.combine(last + timedelta(days=1), time.min, tz))
    if f.get('source') == 'direct':
        rows = rows.filter(source='')
    elif f.get('source'):
        rows = rows.filter(source=f['source'])
    if f.get('device'):
        rows = rows.filter(client=f['device'])
    if f.get('country'):
        rows = rows.filter(country=f['country'])
    who = f.get('who') or 'humans'
    if who != 'all':
        rows = rows.filter(likely_bot=who == 'bots')
    return rows


def describe(f):
    _, _, label = window(f.get('days'), f.get('start'), f.get('end'))
    bits = [label, WHO.get(f.get('who') or 'humans', WHO['humans'])]
    if f.get('source'):
        bits.append(f'from {f["source"]}')
    if f.get('device'):
        bits.append(f['device'])
    if f.get('country'):
        bits.append(f['country'])
    return ' · '.join(bits)


def _pct(part, whole):
    return round(100 * part / whole) if whole else 0


def funnel(f):
    """Each stage: how many journeys reached it (or later), of all, from the stage before, and lost before it."""
    exact = dict(cohort(f).values_list('reached').annotate(n=Count('id')))
    reached, running = [], 0
    for i in range(len(journeys.STAGES) - 1, -1, -1):
        running += exact.get(i, 0)
        reached.append(running)
    reached.reverse()
    total = reached[0] if reached else 0
    stages = []
    for i, (key, label) in enumerate(journeys.STAGES):
        before = reached[i - 1] if i else reached[i]
        stages.append({'key': key, 'label': label, 'count': reached[i], 'of_all': _pct(reached[i], total),
                       'from_previous': _pct(reached[i], before) if i else 100,
                       'lost': before - reached[i] if i else 0,
                       'stopped_here': exact.get(i, 0)})
    return {'visitors': total, 'stages': stages, 'filters': describe(f), 'who': f.get('who') or 'humans',
            'split': split(f)}


def _stopped(f):
    """The cohort's journeys that stopped before paying and haven't been seen for ACTIVE_MINUTES."""
    quiet = timezone.now() - timedelta(minutes=ACTIVE_MINUTES)
    return cohort(f).filter(last_at__lt=quiet, reached__lt=len(journeys.STAGES) - 1)


def dropoffs(f, limit=10):
    """Where people stop: their last page and last step, overall and per funnel stage."""
    stopped = _stopped(f)
    pages = stopped.values_list('last_path').annotate(n=Count('id')).order_by('-n')[:limit]
    steps = stopped.values_list('last_step').annotate(n=Count('id')).order_by('-n')[:limit]
    by_stage = []
    rows = stopped.values_list('reached', 'last_path').annotate(n=Count('id')).order_by('reached', '-n')
    grouped = {}
    for reached, path, n in rows:
        grouped.setdefault(reached, []).append((path, n))
    for i, (key, label) in enumerate(journeys.STAGES[:-1]):
        found = grouped.get(i, [])
        if found:
            by_stage.append({'stage': key, 'label': label, 'count': sum(n for _, n in found),
                             'pages': [{'path': p or '—', 'count': n} for p, n in found[:5]]})
    total = stopped.count()
    return {'stopped': total, 'filters': describe(f), 'who': f.get('who') or 'humans',
            'pages': [{'path': p or '—', 'count': n, 'share': _pct(n, total)} for p, n in pages],
            'steps': [{'step': s, 'label': journeys.label(s), 'count': n, 'share': _pct(n, total)} for s, n in steps],
            'by_stage': by_stage}


def _place(j):
    return ', '.join(x for x in (j.city, j.region, j.country) if x)


def _duration(seconds):
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f'{seconds}s'
    if seconds < 3600:
        return f'{seconds // 60}m {seconds % 60:02d}s'
    if seconds < 86400:
        return f'{seconds // 3600}h {seconds % 3600 // 60:02d}m'
    return f'{seconds // 86400}d {seconds % 86400 // 3600}h'


def row(j, tz=None):
    tz = tz or _zone()
    started = timezone.localtime(j.started_at, tz)
    return {'id': j.pk, 'started': f'{started:%b %-d, %H:%M}', 'started_iso': j.started_at.isoformat(),
            'last_seen': f'{timezone.localtime(j.last_at, tz):%b %-d, %H:%M}', 'last_iso': j.last_at.isoformat(),
            'duration': _duration((j.last_at - j.started_at).total_seconds()), 'landing': j.landing,
            'source': j.source or 'direct', 'medium': j.medium, 'campaign': j.campaign, 'device': j.client,
            'place': _place(j), 'city': j.city, 'region': j.region, 'country': j.country, 'steps': j.steps,
            'reached': journeys.STAGES[min(j.reached, len(journeys.STAGES) - 1)][1],
            'reached_key': journeys.STAGES[min(j.reached, len(journeys.STAGES) - 1)][0],
            'last_step': journeys.label(j.last_step), 'last_path': j.last_path,
            'account': j.user.email if j.user_id and j.user else '', 'account_id': j.user_id,
            'bot_score': j.bot_score, 'likely_bot': j.likely_bot, 'bot_reasons': list(j.bot_reasons or []),
            'network': j.network, 'asn': j.asn, 'pages': j.pages, 'beacons': j.beacons,
            'url': reverse('platform:journey', args=[j.pk])}


def sessions(f, limit=PAGE_SIZE, offset=0):
    """The cohort's journeys, the latest first (`stage`: only those that stopped at that stage; `flow`: only those
    behind a node, link or drop-off of the aggregate flow)."""
    rows = cohort(f).select_related('user')
    if f.get('stage'):
        rows = rows.filter(reached=journeys.STAGE_INDEX[f['stage']])
    if f.get('flow'):  # through a node or link of the aggregate flow (journey_flow.members: the same cap and pages)
        rows = rows.filter(pk__in=journey_flow.members(f, f['flow']))
    total = rows.count()
    tz = _zone()
    return {'total': total, 'who': f.get('who') or 'humans', 'filters': describe(f) + (f' · stopped at “{dict(journeys.STAGES)[f["stage"]]}”'
                                                     if f.get('stage') else '')
            + (f' · {journey_flow.describe_token(f["flow"])}' if f.get('flow') else ''),
            'rows': [row(j, tz) for j in rows.order_by('-last_at', '-id')[offset:offset + limit]]}


DETAILS = {'section': {'try': 'the top (composer)', 'features': 'Features', 'how': 'How it works',
                       'download': 'Download', 'see-it-live': 'See it live (gallery)', 'going': 'Going to an event',
                       'running': 'Running an event', 'build': 'Watch us build yours', 'remote': 'The remote control',
                       'prototype': 'The clickable prototype', 'yours': 'It’s yours', 'steps': 'The story steps'}}


def timeline(journey):
    """One journey step by step: when, what, where, how long until the next step, split into visits."""
    tz = _zone()
    steps = list(journey.journey_steps.order_by('at', 'id'))
    visits, current = [], None
    for i, s in enumerate(steps):
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        gap = (nxt.at - s.at) if nxt else None
        if current is None or (i and s.at - steps[i - 1].at > VISIT_GAP):
            current = {'started': f'{timezone.localtime(s.at, tz):%a %b %-d, %H:%M}', 'steps': []}
            visits.append(current)
        stage = journeys.STEPS.get(s.step, ('', 'visit'))[1]
        current['steps'].append({
            'at': f'{timezone.localtime(s.at, tz):%H:%M:%S}', 'at_iso': s.at.isoformat(), 'step': s.step,
            'label': journeys.label(s.step), 'path': s.path,
            'detail': DETAILS.get(s.step, {}).get(s.detail, s.detail), 'stage': stage,
            'key_moment': journeys.STAGE_INDEX.get(stage, 0) >= journeys.STAGE_INDEX['account']
            and s.step not in journeys.PAGE_KINDS,
            'spent': _duration(gap.total_seconds()) if gap is not None and gap <= VISIT_GAP else '',
            'left': gap is None or gap > VISIT_GAP})
    for v in visits:
        first, last = v['steps'][0]['at_iso'], v['steps'][-1]['at_iso']
        v['length'] = _duration((datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds())
        v['count'] = len(v['steps'])
    user = journey.user if journey.user_id else None
    stopped = journey.last_at < timezone.now() - timedelta(minutes=ACTIVE_MINUTES)
    return {**row(journey, tz), 'visits': visits, 'stopped': stopped, 'bot_threshold': bot_score.THRESHOLD,
            'bot_verdict': 'Likely a bot' if journey.likely_bot else 'Likely a person',
            'medium_campaign': ' · '.join(x for x in (journey.medium, journey.campaign) if x),
            'referrer': journey.referrer,
            'account_url': reverse('platform:customer', args=[user.pk]) if user else '',
            'stages': [{'key': k, 'label': lbl, 'done': i <= journey.reached}
                       for i, (k, lbl) in enumerate(journeys.STAGES)],
            'flow': journey_flow.build(journey, steps, tz), 'zone': tz.key}


def options(f):
    """The filter choices that have journeys in the window (sources, devices, countries)."""
    base = cohort({**{k: v for k, v in f.items() if k in ('days', 'start', 'end')}, 'who': 'all'})
    split = dict(base.values_list('likely_bot').annotate(n=Count('id')))
    counts = {'humans': split.get(False, 0), 'bots': split.get(True, 0), 'all': sum(split.values())}
    sources = [s or 'direct' for s, _ in base.values_list('source').annotate(n=Count('id')).order_by('-n')[:30]]
    countries = [c for c, _ in base.exclude(country='').values_list('country').annotate(n=Count('id'))
                 .order_by('-n')[:40]]
    return {'sources': sources, 'devices': list(DEVICES), 'countries': countries,
            'stages': [{'key': k, 'label': lbl} for k, lbl in journeys.STAGES],
            'who': [{'key': k, 'label': f'{lbl[0].upper()}{lbl[1:]} ({counts[k]})', 'count': counts[k]}
                    for k, lbl in WHO.items()]}


def split(f):
    """How many of the window's journeys (with the other filters) are likely humans and likely bots."""
    found = dict(cohort({**f, 'who': 'all'}).values_list('likely_bot').annotate(n=Count('id')))
    return {'humans': found.get(False, 0), 'bots': found.get(True, 0), 'threshold': bot_score.THRESHOLD}


def _left_out(fun):
    sp = fun['split']
    if fun['who'] == 'humans' and sp['bots']:
        return (f' {sp["bots"]} likely bot{"s" if sp["bots"] != 1 else ""} (bot score ≥ {sp["threshold"]}) left out: '
                'who=bots shows them.')
    return ''


def insights(f):
    """A few sentences on where people drop off and what to look at next (for the owner and for Claude)."""
    from platform_admin.models import JourneyStep
    fun = funnel(f)
    total = fun['visitors']
    out = []
    if not total:
        return {'filters': fun['filters'], 'visitors': 0, 'who': fun['who'], 'split': fun['split'],
                'insights': [f'No journeys of {WHO[fun["who"]]} in this window yet (never self-declared bots, staff, '
                             'our CI or browsers that ask not to be tracked).' + _left_out(fun)], 'numbers': {}}
    stages = fun['stages']
    worst = max(stages[1:], key=lambda s: (s['lost'] / max(1, s['lost'] + s['count']), s['lost']))
    before = stages[stages.index(worst) - 1]
    out.append(f'{total} visitors started a journey ({fun["filters"]}); {stages[3]["count"]} made an account '
               f'({stages[3]["of_all"]}%), {stages[5]["count"]} made an event, {stages[6]["count"]} published, '
               f'{stages[7]["count"]} paid.' + _left_out(fun))
    if worst['lost']:
        out.append(f'Biggest drop: “{before["label"]}” → “{worst["label"]}”: {worst["lost"]} of {before["count"]} '
                   f'({100 - worst["from_previous"]}%) went no further.')
    drops = dropoffs(f, limit=5)
    if drops['pages']:
        out.append('Most stopped on ' + ', '.join(f'{p["path"]} ({p["count"]})' for p in drops['pages'][:4]) + '.')
    rows = list(cohort(f).values_list('source', 'client', 'reached'))
    account = journeys.STAGE_INDEX['account']
    by_source = Counter(s or 'direct' for s, _, _ in rows)
    made = Counter(s or 'direct' for s, _, r in rows if r >= account)
    if by_source:
        out.append('By source (visitors → accounts): ' + ', '.join(
            f'{s} {n} → {made.get(s, 0)}' for s, n in by_source.most_common(5)) + '.')
    by_device = Counter(c or '?' for _, c, _ in rows)
    made_device = Counter(c or '?' for _, c, r in rows if r >= account)
    if len(by_device) > 1:
        out.append('By device (visitors → accounts): ' + ', '.join(
            f'{d} {n} → {made_device.get(d, 0)}' for d, n in by_device.most_common()) + '.')
    ids = cohort(f).values('pk')
    steps = JourneyStep.objects.filter(journey__in=ids)
    homes = steps.filter(step='home').values('journey').distinct().count()
    if homes:
        seen = Counter(dict(steps.filter(step='section').values_list('detail').annotate(n=Count('journey', distinct=True))))
        parts = [f'{DETAILS["section"].get(k, k)} {_pct(seen.get(k, 0), homes)}%'
                 for k in ('features', 'how', 'see-it-live', 'download') if k in DETAILS['section']]
        out.append(f'Of {homes} who opened the home page, scrolled to: ' + ', '.join(parts) + '.')
    imports = Counter(d.split(' ')[0] for d in steps.filter(step='import_finished').values_list('detail', flat=True))
    started = steps.filter(step='import_started').count()
    if started:
        out.append(f'AI imports: {started} started, {imports.get("ok", 0)} finished, {imports.get("failed", 0)} '
                   'failed.')
    firsts = {}
    for jid, step, at in steps.filter(step__in=('signup_complete', 'composer', 'signup_start')).values_list(
            'journey_id', 'step', 'at').order_by('at'):
        firsts.setdefault((jid, step), at)
    starts = dict(cohort(f).values_list('pk', 'started_at'))
    to_signup = [(at - starts[jid]).total_seconds() for (jid, step), at in firsts.items()
                 if step == 'signup_complete' and jid in starts]
    if to_signup:
        out.append(f'Median time from landing to signing up: {_duration(median(to_signup))}.')
    day_ago = timezone.now() - timedelta(days=1)
    stuck = (cohort(f).filter(reached__gte=account, reached__lt=journeys.STAGE_INDEX['event'], last_at__lt=day_ago)
             .select_related('user')[:10])
    stuck = list(stuck)
    if stuck:
        out.append(f'{len(stuck)} made an account but no event and haven’t been back for a day: '
                   + ', '.join(f'#{j.pk}' + (f' ({j.user.email})' if j.user_id and j.user else '') for j in stuck)
                   + ' (journey ids: read journey_session).')
    return {'filters': fun['filters'], 'visitors': total, 'insights': out, 'who': fun['who'], 'split': fun['split'],
            'numbers': {s['key']: s['count'] for s in stages},
            'top_exit_pages': drops['pages'][:5]}
