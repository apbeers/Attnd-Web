"""A visitor journey as a flow chart (owner, Dec 12, 2026: "click a session and see a flow chart of the pages it went
through, step by step, ending where the visitor dropped off"; docs/web/platform-and-billing.md → Journeys → Flow).
One builder for every surface: the `journey_timeline` component draws `build(...)` (components/_journey_flow.html,
the page, the Ask Attnd chat and the MCP card), the `journey_session` read returns `compact(...)` and the
`journey_flows` read summarizes the most common paths with `common(...)`.

- **Nodes** are pages (a page view: a step in PAGE_NAMES with no detail; beacons carry one). The same page again
  right after itself (a reload, a back-and-forth within it) is one node with `count` ×N.
- **What happened on a page** joins its node: sections scrolled to and taps (`marks`), key moments (`moments`:
  signed up, event made, paid…) and the first time a funnel milestone (MILESTONES: account, event, published, paid)
  was reached (`stage`, the highest). A key moment with no page before it in its visit (a payment from Stripe's
  webhook, an import finishing while away) is a node of its own.
- **Visits** split at journey_stats.VISIT_GAP (30 minutes), as on the timeline: a `pause` item between them.
- **Time**: a node's `seconds` run from its first step to the next node (time spent there); an edge's `gap` from the
  node's last step (a reload, a tap) to the next node. The last node of a visit has only its own steps' span.
- **The end**: `converted` (reached paid), `left` (quiet for ACTIVE_MINUTES) or `active` (still around).
- **Cap**: at most HEAD + TAIL nodes; the middle becomes one "+N more" item, so the end always shows.
Never form contents, query strings or IP addresses: only what JourneyStep already keeps (step, path, fixed detail)."""
from collections import Counter
from datetime import timedelta

from django.utils import timezone

from platform_admin import journeys

PAGE_NAMES = set(journeys.PAGE_STEPS.values()) | journeys.PAGE_KINDS | {'onboarding', 'console', 'page'}
BEACONS = {'section', 'cta', 'pricing'}
MILESTONES = ('account', 'event', 'published', 'paid')
HEAD, TAIL = 36, 12
COMMON_PAGES = 6  # journey_flows: the first pages of each journey that make its path
COMMON_JOURNEYS = 3000  # journey_flows reads at most this many journeys (the latest in the window)


def is_page(step, detail):
    return step in PAGE_NAMES and not detail


def _node(s, visit):
    return {'step': s.step, 'label': journeys.label(s.step), 'path': s.path, 'visit': visit, 'count': 1,
            'first': s.at, 'last': s.at, 'marks': [], 'moments': [], 'milestones': [], 'page': is_page(s.step, s.detail)}


def nodes_of(steps, reached_before=-1):
    """The steps (JourneyStep-like: step, path, detail, at; in order) as flow nodes and visit pauses."""
    from platform_admin import journey_stats
    from platform_admin.journey_stats import DETAILS
    out, node, visit, prev, best = [], None, 0, None, reached_before
    for s in steps:
        new_visit = prev is None or s.at - prev.at > journey_stats.VISIT_GAP
        if new_visit:
            visit += 1
            if prev is not None:
                out.append({'pause': True, 'visit': visit, 'seconds': int((s.at - prev.at).total_seconds()),
                            'at': s.at})
            node = None
        prev = s
        stage = journeys.STEPS.get(s.step, ('', 'visit'))[1]
        index = journeys.STAGE_INDEX.get(stage, 0)
        milestone = stage if stage in MILESTONES and index > best else ''
        best = max(best, index)
        if is_page(s.step, s.detail):
            if node is not None and node['page'] and (node['step'], node['path']) == (s.step, s.path):
                node['count'] += 1
                node['last'] = s.at
                continue
            node = _node(s, visit)
            out.append(node)
        elif node is None:
            node = _node(s, visit)
            out.append(node)
            if s.step not in BEACONS:
                node['moments'].append(journeys.label(s.step))
        else:
            node['last'] = s.at
            if s.step in BEACONS:
                text = f'{journeys.label(s.step)} {DETAILS.get(s.step, {}).get(s.detail, s.detail)}'.strip()
                if text not in node['marks']:
                    node['marks'].append(text)
            else:
                node['moments'].append(journeys.label(s.step))
        if milestone:
            node['milestones'].append(milestone)
    real = [n for n in out if not n.get('pause')]
    for i, n in enumerate(real):
        nxt = real[i + 1] if i + 1 < len(real) else None
        same = nxt is not None and nxt['visit'] == n['visit']
        n['seconds'] = int(((nxt['first'] if same else n['last']) - n['first']).total_seconds())
        n['gap'] = int((nxt['first'] - n['last']).total_seconds()) if same else None
        n['stage'] = n['milestones'][-1] if n['milestones'] else ''
    return out


def _end(journey):
    if journey.reached >= journeys.STAGE_INDEX['paid']:
        return 'converted'
    from platform_admin import journey_stats
    quiet = journey.last_at < timezone.now() - timedelta(minutes=journey_stats.ACTIVE_MINUTES)
    return 'left' if quiet else 'active'


def _cap(items):
    """At most HEAD + TAIL nodes: the first HEAD and the last TAIL, the middle one "+N more" item."""
    real = [i for i, n in enumerate(items) if not n.get('pause')]
    if len(real) <= HEAD + TAIL:
        return items, 0
    cut_from, cut_to = real[HEAD], real[-TAIL]
    hidden = items[cut_from:cut_to]
    more = {'more': True, 'hidden': sum(1 for n in hidden if not n.get('pause')),
            'steps': sum(n.get('count', 0) for n in hidden)}
    return items[:cut_from] + [more] + items[cut_to:], more['hidden']


def build(journey, steps=None, tz=None):
    """The flow chart of one journey: `items` in order (nodes, visit pauses, at most one "+N more"), the end, the
    totals. `steps` (in order) saves a query when the caller has them."""
    from platform_admin import journey_stats as S
    tz = tz or S._zone()
    steps = list(journey.journey_steps.order_by('at', 'id')) if steps is None else steps
    items = nodes_of(steps)
    end = _end(journey)
    nodes = [n for n in items if not n.get('pause')]
    total = len(nodes)
    items, hidden = _cap(items)
    shown = [n for n in items if not n.get('pause') and not n.get('more')]
    for n in items:
        if n.get('pause'):
            n['away'] = S._duration(n['seconds'])
            n['started'] = f'{timezone.localtime(n["at"], tz):%a %b %-d, %H:%M}'
        elif not n.get('more'):
            n['at'] = f'{timezone.localtime(n["first"], tz):%H:%M:%S}'
            n['at_iso'] = n['first'].isoformat()
            n['spent'] = S._duration(n['seconds']) if n['seconds'] else ''
            n['gap_text'] = S._duration(n['gap']) if n['gap'] is not None else ''
            n['things'] = len(n['moments']) + len(n['marks'])
            n['stage_label'] = dict(journeys.STAGES).get(n['stage'], '') if n['stage'] else ''
    if shown:
        shown[-1]['end'] = end
    for n in items:  # plain data only (the reads and cards serialize it)
        for key in ('first', 'last'):
            n.pop(key, None)
        if n.get('pause'):
            n.pop('at', None)
    for i, n in enumerate(items):  # an edge out of a node: the gap, or a visit pause / "+N more" right after it
        n['edge'] = bool(i + 1 < len(items) and not n.get('pause') and not n.get('more')
                         and not items[i + 1].get('pause') and not items[i + 1].get('more'))
    return {'items': items, 'nodes': total, 'hidden': hidden, 'end': end,
            'end_label': {'converted': 'Converted', 'left': 'Left here', 'active': 'Still here'}[end],
            'visits': max((n['visit'] for n in nodes), default=0),
            'steps': len(steps)}


def compact(flow):
    """The flow for Claude (the journey_session read): ordered nodes {step, path, seconds, count, stage, visit} (and
    marks / moments when there are any), the end and where they left."""
    out = []
    for n in flow['items']:
        if n.get('more'):
            out.append({'more': n['hidden'], 'steps': n['steps']})
        elif not n.get('pause'):
            node = {'step': n['step'], 'path': n['path'], 'seconds': n['seconds'], 'count': n['count'],
                    'stage': n['stage'] or None, 'visit': n['visit']}
            if n['marks']:
                node['marks'] = n['marks']
            if n['moments']:
                node['moments'] = n['moments']
            out.append(node)
    last = next((n for n in reversed(flow['items']) if not n.get('pause') and not n.get('more')), None)
    return {'nodes': out, 'visits': flow['visits'], 'hidden': flow['hidden'], 'converted': flow['end'] == 'converted',
            'end': flow['end'],
            'left_at': {'step': last['step'], 'label': last['label'], 'path': last['path']}
            if last and flow['end'] == 'left' else None}


def _key(step, path):
    """What makes two pages the same in a common path: the named step, the path for any other public page."""
    return (step, path if step == 'page' else '')


def common(f, top=10, pages=COMMON_PAGES):
    """The most common paths through the first `pages` pages (repeats collapsed) among the cohort (journey_stats
    filters, `who` respected), with counts, how many converted and where they ended (their last page)."""
    from platform_admin import journey_stats as S
    from platform_admin.models import JourneyStep
    journeys_in = list(S.cohort(f).order_by('-started_at').values_list('pk', 'reached', 'last_step', 'last_path')
                       [:COMMON_JOURNEYS])
    info = {pk: (reached, last_step, last_path) for pk, reached, last_step, last_path in journeys_in}
    paths = {}
    rows = (JourneyStep.objects.filter(journey_id__in=list(info), step__in=PAGE_NAMES, detail='')
            .order_by('journey_id', 'at', 'id').values_list('journey_id', 'step', 'path'))
    for jid, step, path in rows.iterator(chunk_size=2000):
        seq = paths.setdefault(jid, [])
        key = _key(step, path)
        if len(seq) < pages and (not seq or seq[-1] != key):
            seq.append(key)
    groups = {}
    for jid, seq in paths.items():
        groups.setdefault(tuple(seq), []).append(jid)
    total = len(paths)
    paid = journeys.STAGE_INDEX['paid']
    out = []
    for seq, ids in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]:
        ends = Counter(info[j][2] or '—' for j in ids)
        reached = Counter(journeys.STAGES[min(info[j][0], paid)][0] for j in ids)
        out.append({'pages': [journeys.label(s) + (f' {p}' if p else '') for s, p in seq],
                    'count': len(ids), 'share': S._pct(len(ids), total),
                    'converted': sum(1 for j in ids if info[j][0] >= paid),
                    'furthest': journeys.STAGES[max(info[j][0] for j in ids)][0],
                    'reached': dict(reached.most_common()),
                    'ended': [{'path': p, 'count': n} for p, n in ends.most_common(3)]})
    return {'filters': S.describe(f), 'who': f.get('who') or 'humans', 'journeys': total,
            'read': len(journeys_in), 'pages': pages, 'paths': out}
