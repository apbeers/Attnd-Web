"""App versions in use and the deprecation check (the Platform usage page, the `deprecation_check` MCP tool;
docs/web/platform-and-billing.md → App versions).

- `version_key` compares versions semantically: 2.0.189 < 2.0.205 < 2.1.0, `2.1` = `2.1.0`, a suffix (`-debug`,
  ` (44)`) is ignored, a string without a leading number is unknown (None) and never counted as below.
- `snapshot()` (the scheduler, every run): today's and yesterday's active devices per platform, App / App Clip and app
  version into DeviceVersionDay, from Device.last_seen. Idempotent: a row only grows (GREATEST), because a device
  seen yesterday and again today has moved its last_seen to today. `purge()` keeps VERSION_DAYS_KEPT days of it and
  of ApiRequestDay.
- `versions_table`, `share_chart`, `deprecation_check`: what the page and the tool show.
"""
import re
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.db import connection
from django.db.models import Count, Sum
from django.utils import timezone

from events.models import ApiRequestDay, Device, DeviceVersionDay, Event

VERSION_DAYS_KEPT = 400
PLATFORM_LABELS = {'ios': 'iOS', 'android': 'Android'}
_PART = re.compile(r'^(\d+)')


def version_key(value):
    """A comparable tuple for an app version string, or None when it has no leading number."""
    text = str(value or '').strip().lstrip('vV')
    parts = []
    for piece in text.split('.'):
        match = _PART.match(piece)
        if not match:
            break
        parts.append(int(match[1]))
        if match[1] != piece:  # `205-debug`: the number ends this version
            break
    if not parts:
        return None
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_below(value, minimum):
    """True / False, or None when either side is not a version."""
    key, floor = version_key(value), version_key(minimum)
    if key is None or floor is None:
        return None
    return key < floor


def _sort_key(version):
    key = version_key(version)
    return (0, ()) if key is None else (1, key)


def label(platform, app_clip, app_version):
    name = PLATFORM_LABELS.get(platform, platform or '?')
    return f'{name}{" App Clip" if app_clip else ""} {app_version or "(no version)"}'


# ---------------------------------------------------------------------------
# The daily snapshot (scheduler)
# ---------------------------------------------------------------------------

def _day_bounds(day):
    start = datetime.combine(day, time.min, tzinfo=dt_timezone.utc)
    return start, start + timedelta(days=1)


def snapshot(now=None):
    """Write today's and yesterday's active devices per version (UTC days). Returns the rows written."""
    now = now or timezone.now()
    today = now.astimezone(dt_timezone.utc).date()
    rows = []
    for day in (today - timedelta(days=1), today):
        start, end = _day_bounds(day)
        for r in (Device.objects.real().filter(last_seen__gte=start, last_seen__lt=end)
                  .values('platform', 'app_clip', 'app_version').annotate(n=Count('id'))):
            rows.append((day, r['platform'][:12], r['app_clip'], r['app_version'][:32], r['n']))
    if not rows:
        return 0
    table = connection.ops.quote_name(DeviceVersionDay._meta.db_table)
    values = ', '.join(['(%s, %s, %s, %s, %s)'] * len(rows))
    with connection.cursor() as cursor:
        cursor.execute(
            f'INSERT INTO {table} (day, platform, app_clip, app_version, devices) VALUES {values} '
            f'ON CONFLICT ON CONSTRAINT device_version_day_unique '
            f'DO UPDATE SET devices = GREATEST({table}.devices, EXCLUDED.devices)',
            [p for row in rows for p in row])
    return len(rows)


def purge(now=None):
    """Drop version snapshots and API request counts older than VERSION_DAYS_KEPT days."""
    cutoff = (now or timezone.now()).astimezone(dt_timezone.utc).date() - timedelta(days=VERSION_DAYS_KEPT)
    a, _ = DeviceVersionDay.objects.filter(day__lt=cutoff).delete()
    b, _ = ApiRequestDay.objects.filter(day__lt=cutoff).delete()
    return a + b


def daily(now=None):
    """The scheduler step: snapshot + purge. Returns a short summary for the task run."""
    written = snapshot(now)
    purged = purge(now)
    return f'{written} version rows' + (f', {purged} old rows purged' if purged else '')


# ---------------------------------------------------------------------------
# The usage page
# ---------------------------------------------------------------------------

def versions_table(days=30, now=None):
    """Active devices in the last `days` days per platform, App / App Clip, app version, build, API and catalogue
    version: newest version first within a platform."""
    since = (now or timezone.now()) - timedelta(days=days)
    rows = list(Device.objects.real().filter(last_seen__gte=since)
                .values('platform', 'app_clip', 'app_version', 'build', 'api_version', 'sections')
                .annotate(n=Count('id')))
    total = sum(r['n'] for r in rows) or 1
    for r in rows:
        r['platform_label'] = PLATFORM_LABELS.get(r['platform'], r['platform'] or '?')
        r['kind'] = 'App Clip' if r['app_clip'] else 'App'
        r['share'] = round(r['n'] * 100 / total)
    # stable sorts: platform A–Z, App before App Clip, newest version first, then most devices
    rows.sort(key=lambda r: -r['n'])
    rows.sort(key=lambda r: _sort_key(r['app_version']), reverse=True)
    rows.sort(key=lambda r: (r['platform'], r['app_clip']))
    return rows


def share_chart(tz, days=90, top=6, now=None):
    """Each version's share of the day's active devices over the last `days` days (line_chart data, percent): the
    `top` versions with the most device-days, the rest as "Older and other"."""
    from events.usage_summary import line_chart
    today = (now or timezone.now()).astimezone(dt_timezone.utc).date()
    rows = list(DeviceVersionDay.objects.filter(day__gt=today - timedelta(days=days))
                .values_list('day', 'platform', 'app_clip', 'app_version', 'devices'))
    if not rows:
        return None
    totals, per_day = defaultdict(int), defaultdict(int)
    for day, platform, clip, version, n in rows:
        totals[(platform, clip, version)] += n
        per_day[day] += n
    leaders = sorted(totals, key=lambda k: (-totals[k], k))[:top]
    points = {k: defaultdict(int) for k in leaders}
    other = defaultdict(int)
    for day, platform, clip, version, n in rows:
        key = (platform, clip, version)
        # noon UTC: the chart's day steps are local days, and noon lands on the same date in every US time zone
        (points[key] if key in points else other)[datetime.combine(day, time(12), tzinfo=dt_timezone.utc)] += n
    series = []
    for index, key in enumerate(leaders):
        series.append({'label': label(*key), 'cls': f's{index + 1}', 'points': points[key]})
    if other:
        series.append({'label': 'Older and other', 'cls': 'other', 'points': other})
    for s in series:  # counts → percent of that day's devices
        s['points'] = {t: round(n * 100 / per_day[t.date()]) for t, n in s['points'].items() if per_day[t.date()]}
    return line_chart(series, tz, end=datetime.combine(today, time(12), tzinfo=dt_timezone.utc), share=True)


# ---------------------------------------------------------------------------
# The deprecation check
# ---------------------------------------------------------------------------

def routes():
    """Every /api/v2/ route the counter has seen (for the page's picker)."""
    return sorted(set(ApiRequestDay.objects.values_list('route', flat=True).distinct()))


def deprecation_check(platform, min_version, route='', days=30, now=None, top_events=10):
    """Who would be cut off by requiring `min_version` on `platform` (and, with `route`, who still calls it).

    Returns {'platform', 'min_version', 'days', 'since', 'devices': {'active', 'below', 'unknown', 'share',
    'by_version': [{version, app, clip, total}], 'by_kind': {'app', 'clip'}}, 'events': [{id, name, code,
    devices}], 'requests': None | {'route', 'below', 'unknown', 'at_or_above', 'by_version', 'by_day',
    'tracked_since'}, 'verdict'} or {'error'}."""
    now = now or timezone.now()
    platform = str(platform or '').strip().lower()
    if platform not in PLATFORM_LABELS:
        return {'error': 'platform must be "ios" or "android".'}
    min_version = str(min_version or '').strip()[:32]
    if version_key(min_version) is None:
        return {'error': 'min_version must be a version such as 2.0.205.'}
    try:
        days = max(1, min(int(days or 30), VERSION_DAYS_KEPT))
    except (TypeError, ValueError):  # Not logged: a malformed window falls back to the default
        days = 30
    since = now - timedelta(days=days)
    devices = Device.objects.real().filter(platform=platform, last_seen__gte=since)

    by_version, kinds = defaultdict(lambda: {'app': 0, 'clip': 0}), {'app': 0, 'clip': 0}
    active = below = unknown = 0
    event_counts = defaultdict(int)
    for version, clip, event_id, n in (devices.values_list('app_version', 'app_clip', 'event_id')
                                       .annotate(n=Count('id')).values_list('app_version', 'app_clip', 'event_id', 'n')):
        active += n
        verdict = is_below(version, min_version)
        if verdict is None:
            unknown += n
            continue
        if not verdict:
            continue
        below += n
        kind = 'clip' if clip else 'app'
        by_version[version][kind] += n
        kinds[kind] += n
        if event_id:
            event_counts[event_id] += n
    names = {e.pk: e for e in Event.objects.filter(pk__in=event_counts).only('id', 'name', 'event_code')}
    events = sorted(({'id': i, 'name': names[i].name, 'code': names[i].event_code, 'devices': n}
                     for i, n in event_counts.items() if i in names), key=lambda r: (-r['devices'], r['name']))

    requests = None
    route = str(route or '').strip()[:160]
    if route:
        rows = (ApiRequestDay.objects.filter(route=route, platform=platform, day__gte=since.date())
                .values_list('day', 'app_version').annotate(n=Sum('count')).values_list('day', 'app_version', 'n'))
        req_version, req_day = defaultdict(int), defaultdict(int)
        r_below = r_unknown = r_ok = 0
        for day, version, n in rows:
            verdict = is_below(version, min_version)
            if verdict is None:
                r_unknown += n
            elif verdict:
                r_below += n
                req_version[version] += n
                req_day[day] += n
            else:
                r_ok += n
        first = ApiRequestDay.objects.order_by('day').values_list('day', flat=True).first()
        requests = {
            'route': route, 'below': r_below, 'unknown': r_unknown, 'at_or_above': r_ok,
            'by_version': [{'version': v, 'requests': n} for v, n in
                           sorted(req_version.items(), key=lambda kv: _sort_key(kv[0]), reverse=True)],
            'by_day': [{'day': d.isoformat(), 'requests': n} for d, n in sorted(req_day.items(), reverse=True)],
            'tracked_since': first.isoformat() if first else None,
        }

    if below:
        verdict = (f'{below} of {active} active {PLATFORM_LABELS[platform]} devices '
                   f'({round(below * 100 / active)}%) are below {min_version}.')
    else:
        verdict = f'No active {PLATFORM_LABELS[platform]} device is below {min_version} in the last {days} days.'
    if requests is not None:
        verdict += (f' {requests["below"]} requests to {route} came from versions below it.' if requests['below']
                    else f' No request to {route} came from a version below it.')
        if requests['unknown']:
            verdict += f' {requests["unknown"]} requests to it named no app version.'
    return {
        'platform': platform, 'min_version': min_version, 'days': days, 'since': since.isoformat(timespec='minutes'),
        'devices': {
            'active': active, 'below': below, 'unknown': unknown,
            'share': round(below * 100 / active) if active else 0,
            'by_version': [{'version': v, 'app': c['app'], 'clip': c['clip'], 'total': c['app'] + c['clip']}
                           for v, c in sorted(by_version.items(), key=lambda kv: _sort_key(kv[0]), reverse=True)],
            'by_kind': kinds,
        },
        'events': events[:top_events],
        'requests': requests,
        'verdict': verdict,
    }
