"""API-037: what the attendee had open when they opened Ask Attnd (`context`), checked against the event.

Owner, Dec 14, 2026: "The chatbot needs to be tied to the context of what's open when the user hits the AI … if they
have a selection clicked then hit the chatbot, it should know that that's what they may ask about for questions like
'when does it start'." The assistant runs on the phone (docs/shared/assistant.md), so the apps resolve it there; the
server sees the same object only where an app sends it, today with a reported answer (API-033), so staff read a
report with what the attendee was looking at.

    {"type": "schedule_item" | "location" | "update" | "tab", "id": 1001, "tab": "schedule"}

- `schedule_item` / `location` / `update`: `id` is a visible item / place / sent update of this event; `tab`
  (optional) the tab it was opened from.
- `tab`: `tab` is one of TABS (nothing was selected).
- Anything else (an unknown type, an id from another event, a hidden or missing one, a bad tab) is dropped, never
  refused: `clean` returns None and the request goes on without it.
"""

TYPES = ('schedule_item', 'location', 'update', 'tab')
TABS = ('home', 'map', 'locations', 'schedule', 'notifications', 'flyer', 'options')


def _id(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    return value if isinstance(value, int) and value > 0 else None


def clean(event, raw):
    """The checked context ({type, id?, tab?, name?}), or None. `name` is the server's own name for the target (for
    staff pages), never what the app sent."""
    if not isinstance(raw, dict) or raw.get('type') not in TYPES:
        return None
    kind = raw['type']
    tab = raw.get('tab') if raw.get('tab') in TABS else None
    if kind == 'tab':
        return {'type': 'tab', 'tab': tab} if tab else None
    pk = _id(raw.get('id'))
    if pk is None:
        return None
    if kind == 'schedule_item':
        row = event.scheduleditem_set.filter(pk=pk, hidden=False).only('name').first()
        name = row.name if row else None
    elif kind == 'location':
        row = event.location_set.filter(pk=pk, hidden=False).only('name').first()
        name = row.name if row else None
    else:
        row = event.notification_set.filter(pk=pk, sent=True).only('title').first()
        name = row.title if row else None
    if row is None:
        return None
    out = {'type': kind, 'id': pk, 'name': (name or '')[:200]}
    if tab:
        out['tab'] = tab
    return out

