"""Extension points that keep the layering graph pointing down (docs/system/architecture-checks.md → The layering
graph): a lower app declares what it needs from above, and the app above plugs in from its `AppConfig.ready`, so the
lower app never imports it.

- A `Provider` is one function a higher app supplies (a value the lower app asks for: the event's Studio website, the
  owner's per-event override). Calling it before anything provides it is a configuration error, never a silent
  default: every app is in INSTALLED_APPS, so its `ready()` has run before the first request, command or test.
- For "this happened, whoever cares" the lower app sends a Django `Signal` (django.dispatch); receivers connect in
  their app's `ready()` (or at import of a module that is always loaded).

The declarations live next to their app: `events/hooks.py`, `scrape/hooks.py`.
"""

from django.core.exceptions import ImproperlyConfigured


class Provider:
    """One function a higher app provides: `provide(fn)` in its AppConfig.ready, then call the provider like `fn`."""

    def __init__(self, name):
        self.name = name
        self._fn = None

    def provide(self, fn):
        self._fn = fn
        return fn

    def __call__(self, *args, **kwargs):
        if self._fn is None:
            raise ImproperlyConfigured(f'Nothing provides {self.name} (its app registers it in AppConfig.ready).')
        return self._fn(*args, **kwargs)

    def __repr__(self):
        return f'<Provider {self.name}>'
