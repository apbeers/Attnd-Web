"""Page ↔ chat parity (batch 7 Track B): every console feature exists both on the classic pages and in the Ask Attnd
chat, through the shared components (console/components) and registered actions (agent/registry.py), never copied
code. `table(user, event)` builds the table from the code itself: for every console URL, the page's read action, its
write tools, the components a page or the canvas draws for it and how the chat reaches each write (a component's
button or form). `docs/web/parity.md` is that table; the console-parity rule of scripts/arch/check.py (attnd/arch_rules.py) reports a
write with no way in from the chat (and not in TOOL_ONLY with its reason), a page neither drawn by a component nor in
BESPOKE, and a stale doc (refresh: UPDATE_PARITY=1 uv run python scripts/arch/check.py --rule console-parity)."""

import re

from django.urls import NoReverseMatch, Resolver404, resolve

# Writes the chat reaches only by asking (the model calls the registered tool); no card has a button for them, on
# purpose. Each needs its reason.
TOOL_ONLY = {
    'draft_prospect_pitch': 'Asked for in Ask Attnd or over MCP ("draft a pitch for this prospect"); the drafts show '
                            'on prospect_detail.',
    'draft_event_recap': 'Asked for in Ask Attnd or over MCP ("draft the recap for this event") once an event has '
                         'ended; Attnd never sends it.',
    'design_website': 'Website changes are asked for in the chat (no design box on the card); Ask Attnd '
                      'calls this tool.',
    'retry_studio_run': "The live task card's Retry for a failed Studio run (agent.js, from the task feed).",
    'retry_background_task': "The live task card's Retry for a failed import (agent.js, from the task feed).",
    'restart_import': 'Asked for in Ask Attnd or over MCP for a stuck or failed import ("restart the import of '
                      'X"); the task card\'s Retry covers failed ones, stuck ones recover by themselves.',
    'geocode_event_address': 'Asked for in Ask Attnd or over MCP when a pin is wrong ("move the pin to the '
                             'address"); on the page, saving a new address in the details form moves the pin.',
    'stop_import': 'Asked for in Ask Attnd or over MCP for a stuck import; stuck ones also fail by themselves.',
    'set_chat_default': "The top bar's chat switch on every page (base.html), not a card.",
    'undo_last_change': 'The Undo in every toast and next to every chat step (base.html, agent.js), not a card.',
    'undo_change': 'The Undo in every toast and next to every chat step (base.html, agent.js), not a card.',
    'import_into_event': 'Paste or drop text or a file onto the chat or the canvas (agent.js); no card for it.',
    'reorder_locations': 'Drag to reorder on the Locations page and the canvas tab (console.js, agent.js).',
    'edit_website_text': "Edit text inside the full screen preview (the preview's own editor), not a card button.",
}
# Buttons a component draws only in some states (the sample event doesn't show them): tool → where and when.
SHOWN_WHEN = {
    'billing_portal': 'event_billing: once Stripe is on and the event was paid by card',
    'request_limit_removal': 'event_lifecycle: while the free phone limit applies',
    'fill_in_details': 'event_readiness: when places or items have no details',
    'find_music_links': 'event_readiness: when performers have no Apple Music links',
    'translate_website': 'website_overview: once the website has a version',
}

# Pages that stay their own screen (not drawn by components), with the reason (CLAUDE.md → Components: bespoke
# screens are not shown in the chat). Ask Attnd still reads them with read_page and acts through their write tools.
_STUDIO = "Studio's code editor and site settings (a bespoke screen; Ask Attnd reads it and calls its tools)"
BESPOKE = {
    'studio:code': _STUDIO, 'studio:undo': _STUDIO, 'studio:preview_link': _STUDIO, 'studio:settings': _STUDIO,
    'studio:assets': _STUDIO, 'studio:asset': _STUDIO, 'studio:flyer': _STUDIO,
    'studio:form_csv': 'A CSV download of a form\'s entries (website_forms links to it).',
    'console:tasks': 'The background task feed: JSON for the tray and the chat\'s live task cards.',
    'console:job': "An AI import's progress page; the chat shows the same steps as a live task card.",
    'console:event_invoices_csv': 'A CSV download of the invoices (event_billing links to it).',
    'console:event_invoice_pdf': 'An invoice PDF download (event_billing links to it).',
    'console:admin_usage': 'Usage across every event (platform admins): a bespoke staff table.',
    'console:export': 'A CSV download of the schedule, locations, notifications or metrics (event_exports links to '
                      'it; a data read, event_export).',
    'console:event_qr': 'The join QR code PNG (live_on_phone shows it; a data read, event_qr_code).',
    'console:event_preview_qr': 'The Preview on my phone QR code PNG (live_on_phone shows it; event_preview_qr_code).',
    'console:event_phones': 'JSON for the preview phones list (live_on_phone draws it; a data read, event_phones).',
    'platform:connected_app_session': "One MCP session's calls (a bespoke staff table; connected_apps links to it).",
    'books:transactions_csv': 'A CSV download of the books transactions (books_report links to it).',
    'books:summary_csv': 'A CSV download of the Schedule C summary (books_report links to it).',
    'platform:customers_csv': 'A CSV download of the customers (the Customers tab links to it).',
    'credit:export': "A CSV download of a month's AI calls (the AI spend page links to it; ai_calls_export).",
}
# Whole areas that are bespoke staff / Studio screens: their pages and the buttons on them (url name prefix → reason).
BESPOKE_AREAS = {
    'diagnostics:': 'Diagnostics: reports, sessions, symbols and the other log views stay bespoke staff screens (raw '
                    'uploads, waterfalls, retrace); error groups and the log search are components.',
    'platform:architecture': 'Platform → Architecture: an interactive dependency graph, traces and app screenshots '
                             '(drawn on a canvas, not data a card shows).',
    'platform:app_options': 'Platform → App options: a generated reference of every option the apps read (no data '
                            'of the business, no actions).',
    'platform:brand': 'Platform → Brand: the logo, icons, colours and voice to look at and download (no actions).',
    'platform:components': 'Platform → Components: the gallery that draws every component itself (as a card it would '
                           'draw itself).',
    'platform:site_styles': "Platform → Site styles: live previews of Studio's site styles (whole rendered sites, "
                            'not a card).',
    'prospects:': 'Prospects: bespoke staff screens with a bulk-select table (rows and detail are components).',
    'studio:reports': 'Studio abuse reports: a bespoke staff screen.',
}

# Pages inside a bespoke area that components draw all the same (their writes count from the components).
DRAWN_IN_AREA = {'diagnostics:log_error', 'diagnostics:log_error_status', 'diagnostics:logs',
                 'platform:architecture_maintenance'}


def bespoke(url_name):
    if url_name in DRAWN_IN_AREA:
        return ''
    if url_name in BESPOKE:
        return BESPOKE[url_name]
    return next((reason for prefix, reason in BESPOKE_AREAS.items() if url_name.startswith(prefix)), '')


def _walk(value, found):
    """Collect (kind, value) pairs from a component's JSON: offered actions (resolved: name + url) and forms."""
    if isinstance(value, dict):
        if 'name' in value and 'url' in value and 'confirm' in value:
            found.add(('action', value['name']))
        if isinstance(value.get('form'), dict) and value['form'].get('action'):
            found.add(('form', value['form']['action']))
        if 'action' in value and 'fields' in value and isinstance(value.get('fields'), (dict, list)) \
                and isinstance(value.get('action'), str) and value['action'].startswith('/'):
            found.add(('form', value['action']))
        for v in value.values():
            _walk(v, found)
    elif isinstance(value, str) and value.startswith('/console/') and len(value) < 300:
        found.add(('form', value))  # a URL the card posts to or opens (a form's action, a check's fix button)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _walk(v, found)


def _url_name(path):
    try:
        match = resolve(path.split('?')[0].split('#')[0])
    except Resolver404:  # Not logged: a path outside the URLconf has no name (parity check)
        return ''
    return f'{match.namespace}:{match.url_name}' if match.namespace else match.url_name


def sample_ids(event):
    """One of each kind of row of the event (the first location, schedule item, a scheduled and a sent notification,
    the latest AI review), so components with those ids are drawn too."""
    from scrape.models import ChangeSet
    out = {'event_id': [event.pk]}
    for key, qs in (('location_id', event.location_set.order_by('pk')),
                    ('item_id', event.scheduleditem_set.order_by('pk')),
                    ('changeset_id', ChangeSet.objects.filter(event=event).order_by('-pk'))):
        first = qs.values_list('pk', flat=True).first()
        if first:
            out[key] = [first]
    notes = list(event.notification_set.order_by('sent', 'pk').values_list('pk', 'sent'))
    out['notification_id'] = ([pk for pk, sent in notes if not sent][:1] + [pk for pk, sent in notes if sent][:1])
    try:
        from prospects.models import Prospect, ProspectRun
        out['prospect_id'] = list(Prospect.objects.order_by('pk').values_list('pk', flat=True)[:1])
        out['prospect_run_id'] = list(ProspectRun.objects.order_by('pk').values_list('pk', flat=True)[:1])
    except Exception:  # Not logged: parity check samples: no prospects to sample is fine
        pass
    from platform_admin.models import UpgradeRequest
    out['customer_id'] = [event.user_id] if event.user_id else []
    out['upgrade_request_id'] = list(UpgradeRequest.objects.order_by('pk').values_list('pk', flat=True)[:1])
    from background.models import JobRun
    out['job_id'] = list(JobRun.objects.order_by('-pk').values_list('pk', flat=True)[:1])
    from platform_admin import hooks
    from diagnostics.models import ErrorGroup
    out['error_group_id'] = list(ErrorGroup.objects.order_by('pk').values_list('pk', flat=True)[:1])
    from platform_admin.models import StaffAlert
    out['staff_alert_id'] = list(StaffAlert.objects.order_by('-pk').values_list('pk', flat=True)[:1])
    from platform_admin.models import Expense, OwnerEntry, StatementLine
    out['expense_id'] = list(Expense.objects.order_by('pk').values_list('pk', flat=True)[:1])
    out['owner_entry_id'] = list(OwnerEntry.objects.order_by('pk').values_list('pk', flat=True)[:1])
    out['statement_line_id'] = list(StatementLine.objects.order_by('pk').values_list('pk', flat=True)[:1])
    from platform_admin.models import Journey
    out['journey_id'] = list(Journey.objects.order_by('pk').values_list('pk', flat=True)[:1])
    out['grant_id'] = list(hooks.mcp_grants().filter(revoked_at=None).order_by('pk').values_list('pk', flat=True)[:1])
    return {k: v for k, v in out.items() if v}


def _samples(comp, samples):
    """The id sets to draw a component with: its parent only (lists expand), then with each optional / required id."""
    base = {'event_id': samples['event_id'][0]} if 'event_id' in comp.all_ids else {}
    out = []
    if all(k in base for k in comp.ids) or comp.expand:
        out.append([base])
    for key in comp.all_ids:
        if key == 'event_id' or key not in samples:
            continue
        sets = [{**base, key: v} for v in samples[key]]
        if all(all(k in ids for k in comp.ids) for ids in sets):
            out.append(sets)
    return out


def chat_coverage(user, event):
    """{write tool: [how the chat reaches it]} from every component's declared actions and from what the
    components actually draw for `event` (buttons and forms, resolved to their write tools)."""
    from agent import registry
    from console import components as C
    writes = registry.registry()['writes']
    by_url = {}
    for name, action in writes.items():
        by_url.setdefault(action.url_name, []).append(name)
    out = {}
    pages = {}
    samples = sample_ids(event)
    for cname, comp in sorted(C.for_user(user).items()):
        for tool, _label in comp.actions:
            out.setdefault(tool, set()).add(f'{cname} (button)')
        for tool in comp.renders:  # a form (or a button) the component's template posts to
            out.setdefault(tool, set()).add(f'{cname} (form)')
        found_data = []
        for items in _samples(comp, samples):
            try:
                found_data += C.instances(user, cname, items, limit=3)
            except Exception:  # Not logged: needs other ids or data; its declared actions still count
                continue
        found = set()
        for ids, data in found_data:
            _walk(data, found)
            if comp.page:
                try:
                    pages.setdefault(_url_name(comp.page(ids)), set()).add(cname)
                except (KeyError, NoReverseMatch):  # Not logged: parity check: a page that needs other ids is skipped
                    pass
        for kind, value in found:
            if kind == 'action':
                out.setdefault(value, set()).add(f'{cname} (button)')
            else:
                for tool in by_url.get(_url_name(value), []):
                    out.setdefault(tool, set()).add(f'{cname} (form)')
    return {k: sorted(v) for k, v in out.items()}, {k: sorted(v) for k, v in pages.items() if k}


KWARG_SAMPLES = {'event_id': 'event_id', 'location_id': 'location_id', 'item_id': 'item_id',
                 'changeset_id': 'changeset_id', 'notification_id': 'notification_id', 'user_id': 'customer_id',
                 'job_id': 'job_id',
                 'group_id': 'error_group_id', 'expense_id': 'expense_id', 'entry_id': 'owner_entry_id',
                 'line_id': 'statement_line_id', 'journey_id': 'journey_id'}
COMPONENT_CLASS = re.compile(r'\bcomponent--([a-z_]+)\b')


def drawn(client, user, event, route_kwargs, url_name):
    """The components a page actually draws (their root class in its HTML), fetched as `user` through `client`."""
    from django.urls import reverse
    samples = sample_ids(event)
    kwargs = {}
    for key, _conv in route_kwargs:
        sample = KWARG_SAMPLES.get(key)
        if sample not in samples:
            return None
        kwargs[key] = samples[sample][0]
    try:
        url = reverse(url_name, kwargs=kwargs)
    except NoReverseMatch:  # Not logged: parity check: no sample for this URL's ids
        return None
    response = client.get(url + ('?page=1' if '?' not in url else ''), secure=True)
    if response.status_code != 200 or 'text/html' not in response.get('Content-Type', ''):
        return None
    return sorted(set(COMPONENT_CLASS.findall(response.content.decode())))


def table(user, event, client=None):
    """[{url, route, read, writes: [{tool, chat}], components, bespoke}] for every console URL, in URL order.
    With a signed-in `client` the pages are fetched and the components they draw read from their HTML."""
    from agent import registry
    reg = registry.registry()
    coverage, pages = chat_coverage(user, event)
    if client is not None:
        for route, name, _pattern in registry.console_patterns():
            if name in reg['reads'] and name not in registry.EXCLUDED:
                found = drawn(client, user, event, reg['reads'][name].kwargs, name)
                if found:
                    pages[name] = sorted(set(pages.get(name, [])) | set(found))
    writes_by_url = {}
    for name, action in reg['writes'].items():
        writes_by_url.setdefault(action.url_name, []).append(name)
    rows = []
    for route, name, _pattern in registry.console_patterns():
        if not name or name in registry.EXCLUDED:
            continue
        read = reg['reads'].get(name)
        rows.append({
            'url': name, 'route': '/' + route, 'read': read.name if read else '',
            'writes': [{'tool': t, 'chat': coverage.get(t) or ([f'tool only: {TOOL_ONLY[t]}'] if t in TOOL_ONLY else
                                                                [f'shown by {SHOWN_WHEN[t]}'] if t in SHOWN_WHEN else
                                                                ['its page\'s own button (bespoke)'] if bespoke(name) else [])}
                       for t in sorted(writes_by_url.get(name, []))],
            'components': pages.get(name, []), 'bespoke': bespoke(name),
        })
    return rows


def problems(rows):
    out = []
    for r in rows:
        for w in r['writes']:
            if not w['chat'] and not r['bespoke']:
                out.append(f"{r['url']}: the write {w['tool']} has no button or form in any component (add one, or "
                           'TOOL_ONLY with the reason)')
        if r['read'] and not r['components'] and not r['bespoke']:
            out.append(f"{r['url']}: the page is drawn by no component (draw it with components, or BESPOKE with "
                       'the reason)')
    return out


def markdown(rows):
    lines = ['---', 'kind: generated', 'summary: Every console URL, the components that draw it, and how the chat reaches '
             'each write.', 'read-when: adding a console page or write action (the console-parity architecture rule reports a gap)',
             'owns:', '  - "console/parity.py"', '---', '', '# Page ↔ chat parity', '',
             'Generated by `console/parity.py` (refresh: `UPDATE_PARITY=1 uv run python scripts/arch/check.py '
             '--rule console-parity`). Every console URL: the page Ask Attnd reads, the components that draw it, and '
             'for each write tool how the chat reaches it (a component\'s button or form; "tool only" = Ask Attnd '
             'calls it when asked, with the reason). URLs in `agent/registry.py` EXCLUDED are left out.', '',
             '| URL | Page (read) | Drawn by | Writes → in the chat via |', '|---|---|---|---|']
    areas = {reason: prefix for prefix, reason in BESPOKE_AREAS.items()}
    for r in rows:
        writes = '<br>'.join(f"`{w['tool']}` → {', '.join(w['chat']) or '**missing**'}" for w in r['writes']) or '—'
        # A whole bespoke area's reason is said once, under the table, not on each of its rows.
        reason = f"bespoke area `{areas[r['bespoke']]}`" if r['bespoke'] in areas else f"bespoke: {r['bespoke']}"
        drawn = ', '.join(f'`{c}`' for c in r['components']) or (reason if r['bespoke'] else '—')
        lines.append(f"| `{r['url']}`<br><span>{r['route']}</span> | {('`' + r['read'] + '`') if r['read'] else '—'} "
                     f"| {drawn} | {writes} |")
    lines += ['', 'Bespoke areas (`BESPOKE_AREAS`):', '']
    lines += [f'- `{prefix}` {reason}' for prefix, reason in BESPOKE_AREAS.items()]
    return '\n'.join(lines) + '\n'
