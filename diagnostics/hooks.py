"""What diagnostics (a kit app) asks of the core (attnd/hooks.py): events plugs in from its AppConfig.ready, so the
staff diagnostics pages and the log queries never import events.

Providers (one function each, events/apps.py):
- `event_labels(ids)`: {event id: (name, event code)} of the events that exist.
- `event_ids_with_code(code)`: the ids of the events with that code, case-insensitive (a lazy queryset of ids).
- `may_change_event(user, event_id)`: may the person edit that event (`events.change_event`, Event.objects.for_user)?
- `perf_table(days)`: the apps' API-014 performance counts of the last days (events.usage.perf_table).
- `music_usage()`: the Apple Music lookups per UTC day (events.music.usage_rows).
"""

from attnd.hooks import Provider

event_labels = Provider('diagnostics.hooks.event_labels')
event_ids_with_code = Provider('diagnostics.hooks.event_ids_with_code')
may_change_event = Provider('diagnostics.hooks.may_change_event')
perf_table = Provider('diagnostics.hooks.perf_table')
music_usage = Provider('diagnostics.hooks.music_usage')
