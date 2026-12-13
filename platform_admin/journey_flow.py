"""A visitor journey as a flow chart (owner, Dec 12, 2026: "click a session and see a flow chart of the pages it went
through, step by step, ending where the visitor dropped off"; docs/web/platform-and-billing.md → Journeys → Flow).
One builder for every surface: the `journey_timeline` component draws `build(...)` (components/_journey_flow.html,
the page, the Ask Attnd chat and the MCP card), the `journey_session` read returns `compact(...)` and the
`journey_flows` read summarizes the most common paths with `common(...)`. Every journey at once: `aggregate(...)`
(the `journey_flow_all` component and read; its tokens filter the sessions list through `members(...)`), below.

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
import re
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


def _milestone(step, best):
    """(the MILESTONES stage this step reaches first, else '', the furthest stage index so far)."""
    stage = journeys.STEPS.get(step, ('', 'visit'))[1]
    index = journeys.STAGE_INDEX.get(stage, 0)
    return (stage if stage in MILESTONES and index > best else ''), max(best, index)


MILESTONE_STEPS = {step for step, (_, stage) in journeys.STEPS.items() if stage in MILESTONES}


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
        milestone, best = _milestone(s.step, best)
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


def _walk(f, pages):
    """The cohort's journeys (journey_stats filters, `who` respected; the latest COMMON_JOURNEYS) as page paths:
    ({id: (reached, last_step, last_path)}, {id: (keys, milestones)}) with at most `pages` keys (`_key`, a page
    repeated right after itself once, as `nodes_of` collapses it) and, per key, the milestone stages first reached
    there (as `nodes_of` marks them; a key moment before the first page is left out). Two queries, whatever the size."""
    from django.db.models import Q

    from platform_admin import journey_stats as S
    from platform_admin.models import JourneyStep
    journeys_in = list(S.cohort(f).order_by('-started_at').values_list('pk', 'reached', 'last_step', 'last_path')
                       [:COMMON_JOURNEYS])
    info = {pk: (reached, last_step, last_path) for pk, reached, last_step, last_path in journeys_in}
    paths, best, full = {}, {}, set()
    rows = (JourneyStep.objects.filter(Q(step__in=PAGE_NAMES, detail='') | Q(step__in=MILESTONE_STEPS),
                                       journey_id__in=list(info))
            .order_by('journey_id', 'at', 'id').values_list('journey_id', 'step', 'path', 'detail'))
    for jid, step, path, detail in rows.iterator(chunk_size=2000):
        if jid in full:
            continue
        keys, stages = paths.setdefault(jid, ([], []))
        milestone, best[jid] = _milestone(step, best.get(jid, -1))
        if is_page(step, detail):
            key = _key(step, path)
            if not keys or keys[-1] != key:
                if len(keys) == pages:
                    full.add(jid)
                    continue
                keys.append(key)
                stages.append([])
        if milestone and stages:
            stages[-1].append(milestone)
    return info, {jid: p for jid, p in paths.items() if p[0]}


def common(f, top=10, pages=COMMON_PAGES):
    """The most common paths through the first `pages` pages (repeats collapsed) among the cohort (journey_stats
    filters, `who` respected), with counts, how many converted and where they ended (their last page)."""
    from platform_admin import journey_stats as S
    info, walked = _walk(f, pages)
    groups = {}
    for jid, (keys, _) in walked.items():
        groups.setdefault(tuple(keys), []).append(jid)
    total = len(walked)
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
            'read': len(info), 'pages': pages, 'paths': out}


# The aggregate flow (owner, Dec 13, 2026: "make it also work so it aggregates all sessions too"): every journey's
# first ALL_STEPS pages (the same keys and collapsing as `common`) as columns of pages, Sankey-like. Each column
# shows its ALL_TOP most common pages, the rest one "Other" node; links count who went from a page to the next;
# "left here" counts journeys with no page after it. Tokens name a node ("2:pricing"), a link ("2:home>pricing") or
# a drop-off ("2:pricing|") for the sessions list's `flow` filter; OTHER is the "Other" node.
ALL_STEPS = 6
ALL_TOP = 5
OTHER = '*'
TOKEN = re.compile(r'^(\d{1,2}):([^>|]+)(?:>([^>|]+)|(\|))?$')


def _name(key):
    """A `_key` as a token: the path of a plain page, else the step's name."""
    step, path = key
    return path if step == 'page' and path else step


def _label(name):
    return name if name.startswith('/') else journeys.label(name)


def _tops(walked, column, top):
    """The `top` most common pages at a column (0-based): {name: count} of all, and the shown names."""
    seen = Counter(_name(keys[column]) for keys, _ in walked.values() if len(keys) > column)
    ranked = [n for n, _ in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))]
    shown = ranked if len(ranked) <= top + 1 else ranked[:top]  # an "Other" of one page is just that page
    return seen, set(shown)


def aggregate(f, steps=ALL_STEPS, top=ALL_TOP):
    """Every journey of the cohort as one flow: `columns` (step 1…`steps`, each with its nodes: count, share of the
    journeys, left here and its %, went on past the last column, milestones first reached there) and `links` (from
    a node to one in the next column, with counts). Reads the latest COMMON_JOURNEYS journeys, in two queries."""
    from platform_admin import journey_stats as S
    info, walked = _walk(f, steps + 1)  # one page more: did they go on past the last column?
    total = len(walked)
    columns, links, shown = [], [], []
    for c in range(steps):
        seen, names = _tops(walked, c, top)
        if not seen:
            break
        shown.append(names)
    for c, names in enumerate(shown):
        nodes, others = {}, set()
        for keys, stages in walked.values():
            if len(keys) <= c:
                continue
            name = _name(keys[c])
            node_name = name if name in names else OTHER
            if node_name == OTHER:
                others.add(name)
            n = nodes.setdefault(node_name, {'count': 0, 'left': 0, 'on': 0, 'milestones': Counter()})
            n['count'] += 1
            n['milestones'].update(stages[c])
            if len(keys) == c + 1:
                n['left'] += 1
            elif c + 1 == len(shown):
                n['on'] += 1
        out = []
        for name, n in sorted(nodes.items(), key=lambda kv: (kv[0] == OTHER, -kv[1]['count'], kv[0])):
            stage = next((m for m in reversed(MILESTONES) if n['milestones'][m]), '')
            label = f'Other ({len(others)} pages)' if name == OTHER else _label(name)
            out.append({'step': c + 1, 'name': name, 'label': label,
                        'path': name if name.startswith('/') else '', 'other': len(others) if name == OTHER else 0,
                        'count': n['count'], 'share': S._pct(n['count'], total), 'left': n['left'],
                        'left_pct': S._pct(n['left'], n['count']), 'on': n['on'],
                        'milestones': {m: n['milestones'][m] for m in MILESTONES if n['milestones'][m]},
                        'stage': stage, 'stage_label': dict(journeys.STAGES)[stage] if stage else '',
                        'flow': f'{c + 1}:{name}'})
        count = sum(n['count'] for n in out)
        left = sum(n['left'] for n in out)
        columns.append({'step': c + 1, 'count': count, 'share': S._pct(count, total), 'left': left,
                        'left_pct': S._pct(left, count), 'nodes': out})
    for c in range(len(shown) - 1):
        moved = Counter()
        for keys, _ in walked.values():
            if len(keys) > c + 1:
                a, b = _name(keys[c]), _name(keys[c + 1])
                moved[(a if a in shown[c] else OTHER, b if b in shown[c + 1] else OTHER)] += 1
        for (a, b), n in sorted(moved.items(), key=lambda kv: (-kv[1], kv[0])):
            links.append({'step': c + 1, 'from': a, 'to': b, 'count': n, 'flow': f'{c + 1}:{a}>{b}'})
    return {'filters': S.describe(f), 'who': f.get('who') or 'humans', 'journeys': total, 'read': len(info),
            'steps': len(columns), 'columns': columns, 'links': links}


def compact_all(flow):
    """The aggregate for Claude (the journey_flow_all read): per step its nodes (page, count, left, left %, went on,
    milestones) and the links between steps; `flow` tokens filter journey_sessions to the visitors behind one."""
    def node(n):
        out = {'page': n['label'], 'flow': n['flow'], 'count': n['count'], 'left': n['left'],
               'left_pct': n['left_pct']}
        if n['on']:
            out['went_on'] = n['on']
        if n['milestones']:
            out['milestones'] = n['milestones']
        return out
    return {'filters': flow['filters'], 'who': flow['who'], 'journeys': flow['journeys'], 'read': flow['read'],
            'steps': [{'step': c['step'], 'visitors': c['count'], 'left': c['left'], 'left_pct': c['left_pct'],
                       'nodes': [node(n) for n in c['nodes']]} for c in flow['columns']],
            'links': [{'step': link['step'], 'from': link['from'], 'to': link['to'], 'count': link['count']}
                      for link in flow['links']]}


def parse(token):
    """A flow token as (column 1-based, page name, next page name or None, left here) or None."""
    m = TOKEN.match(str(token or '').strip())
    if not m or not 1 <= int(m.group(1)) <= 10:
        return None
    return int(m.group(1)), m.group(2), m.group(3), bool(m.group(4))


def describe_token(token):
    parsed = parse(token)
    if parsed is None:
        return ''
    step, name, to, left = parsed

    def label(n):
        return 'another page' if n == OTHER else _label(n)
    if to:
        return f'went from “{label(name)}” to “{label(to)}” at step {step}'
    return f'{"left at" if left else "went through"} “{label(name)}” at step {step}'


def members(f, token, top=ALL_TOP):
    """The ids of the cohort's journeys behind a node, a link or a drop-off of `aggregate` (the same cap, keys and
    "Other"), for the sessions list."""
    parsed = parse(token)
    if parsed is None:
        return []
    step, name, to, left = parsed
    c = step - 1
    _, walked = _walk(f, step + 1)
    shown = [_tops(walked, c, top)[1], _tops(walked, c + 1, top)[1]]

    def match(keys, i, want):
        if len(keys) <= i:
            return False
        got = _name(keys[i])
        return got not in shown[i - c] if want == OTHER else got == want
    return [jid for jid, (keys, _) in walked.items()
            if match(keys, c, name) and (not to or match(keys, c + 1, to)) and (not left or len(keys) == step)]


# The aggregate drawn as inline SVG (components/journey_flow_all.html): columns COL apart, bars BAR wide whose height
# is the count, PLOT high for the busiest column; a node's slot is at least SLOT high so its two label lines fit.
COL, BAR, LABEL, PLOT, SLOT, GAP, TOP_Y = 210, 12, 160, 320, 36, 12, 40


def chart(flow, url):
    """Geometry for the SVG: nodes (x, y, h, the part that left) and links (a curve and its width), every one with a
    link (`url(token)`) to the sessions behind it."""
    columns = flow['columns']
    if not columns:
        return {}
    scale = PLOT / max(c['count'] for c in columns)
    at, nodes, height = {}, [], 0
    for i, column in enumerate(columns):
        y = TOP_Y
        for n in column['nodes']:
            h = max(n['count'] * scale, 2)
            left_h = n['left'] * scale
            box = {**n, 'x': i * COL, 'y': round(y, 1), 'h': round(h, 1), 'left_y': round(y + h - left_h, 1),
                   'left_h': round(left_h, 1), 'tx': i * COL + BAR + 6, 'ty': round(y + 12, 1),
                   'ty2': round(y + 27, 1), 'url': url(n['flow']),
                   'left_url': url(n['flow'] + '|') if n['left'] else '',
                   'out': y, 'in': y}
            at[(i, n['name'])] = box
            nodes.append(box)
            y += max(h, SLOT) + GAP
        height = max(height, y)
    links = []
    order = sorted(flow['links'], key=lambda k: (k['step'], at[(k['step'] - 1, k['from'])]['y'],
                                                 at[(k['step'], k['to'])]['y']))
    for link in order:  # in order down both columns, so the curves don't cross at their ends
        a, b = at[(link['step'] - 1, link['from'])], at[(link['step'], link['to'])]
        w = max(link['count'] * scale, 1)
        y0, y1 = a['out'] + w / 2, b['in'] + w / 2
        a['out'] += w
        b['in'] += w
        x0, x1 = a['x'] + BAR, b['x']
        mid = (x0 + x1) / 2
        links.append({**link, 'w': round(w, 1), 'url': url(link['flow']), 'from_label': a['label'],
                      'to_label': b['label'],
                      'd': f'M{x0} {y0:.1f}C{mid:.0f} {y0:.1f} {mid:.0f} {y1:.1f} {x1} {y1:.1f}'})
    for n in nodes:
        n.pop('out')
        n.pop('in')
    heads = [{'x': i * COL, 'step': c['step'], 'count': c['count']} for i, c in enumerate(columns)]
    return {'width': (len(columns) - 1) * COL + BAR + LABEL, 'height': round(height), 'nodes': nodes,
            'links': links, 'heads': heads}
