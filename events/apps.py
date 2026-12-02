from django.apps import AppConfig


def _event_labels(ids):
    from events.models import Event
    return {pk: (name, code) for pk, name, code in
            Event.objects.filter(pk__in=ids).values_list('pk', 'name', 'event_code')} if ids else {}


def _event_ids_with_code(code):
    from events.models import Event
    return Event.objects.filter(event_code__iexact=code).values_list('pk', flat=True)


def _may_change_event(user, event_id):
    from events.models import Event
    return Event.objects.for_user(user, 'events.change_event').filter(pk=event_id).exists()


def _perf_table(days=7):
    from events import usage
    return usage.perf_table(days)


def _music_usage():
    from events import music
    return music.usage_rows()


class EventsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'events'

    def ready(self):
        from events import checks, signals  # noqa: F401
        # What the kit asks of the core (attnd/hooks.py): it never imports events.
        from attnd import permissions
        from events.models import event_of
        permissions.event_of.provide(event_of)
        # The staff diagnostics pages and log queries (diagnostics/hooks.py).
        from diagnostics import hooks as diagnostics_hooks
        diagnostics_hooks.event_labels.provide(_event_labels)
        diagnostics_hooks.event_ids_with_code.provide(_event_ids_with_code)
        diagnostics_hooks.may_change_event.provide(_may_change_event)
        diagnostics_hooks.perf_table.provide(_perf_table)
        diagnostics_hooks.music_usage.provide(_music_usage)
