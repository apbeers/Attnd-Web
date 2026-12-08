"""What the core asks of the apps above it (attnd/hooks.py): they plug in from their AppConfig.ready, so `events`
never imports Studio, the Platform admin, Prospects or the console.

Providers (one function each):
- `website_url(event)`: the event's live Attnd Studio website or None (API-016; studio.publishing.website_url).
- `published_site_files(event)`: {path: text} of the event's published Studio site, {} without one (the theme's
  colours, events/theme_ai.py; studio.publishing.published_files).
- `event_override(event)`: the owner's per-event override or None (platform_admin.models.EventOverride.of).
- `platform_settings()`: the Platform admin's settings row (platform_admin.models.PlatformSettings.load).
- `delete_refusal(event)`: why the event can't be deleted ('' when it can): its invoices and payments are kept
  (platform_admin.billing.delete_refusal; Ask Attnd's delete_event confirmation says it up front).
- `record_history(user, operations, via='')`: write changes made outside the Undo layer into the event's History
  (console.history.record: Studio's rights confirmation).
- `email_confirmed(user)`: does the account's email count (console.email_confirm.is_confirmed: accounts live in the
  console)? Prospects' handovers and claims and the home page's pending import go to an address only once it does.

Signals:
- `event_opened(sender=Event, event, request=None, device=None)`: someone opened the event: its join page / QR /
  App Clip page (join/views.py) or an app joined it (events.apis.register_device), already without bots and CI.
  Prospects counts opens of its test events ("the organizer looked", prospects/looked.py).
- `wholesale_change(sender=Event, event)`: a change that swaps whole rows back (restoring a revision, discarding a
  draft) is about to start; the console's Undo makes it an Undo step of its own (console.undo.own_step).
"""

from django.dispatch import Signal

from attnd.hooks import Provider

website_url = Provider('events.hooks.website_url')
published_site_files = Provider('events.hooks.published_site_files')
event_override = Provider('events.hooks.event_override')
platform_settings = Provider('events.hooks.platform_settings')
delete_refusal = Provider('events.hooks.delete_refusal')
record_history = Provider('events.hooks.record_history')
email_confirmed = Provider('events.hooks.email_confirmed')

event_opened = Signal()
wholesale_change = Signal()
