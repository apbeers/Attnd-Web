from django.apps import AppConfig


class PlatformAdminConfig(AppConfig):
    name = 'platform_admin'
    verbose_name = 'Platform admin'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        # The core's free limit reads the owner's settings through events/hooks.py (events never imports this app).
        from events import hooks
        from platform_admin.models import EventOverride, PlatformSettings
        hooks.event_override.provide(lambda event: EventOverride.of(event))
        hooks.platform_settings.provide(lambda: PlatformSettings.load())
        from platform_admin.billing import delete_refusal
        hooks.delete_refusal.provide(delete_refusal)
        # Staff alerts: the shared sender (attnd/staff_alerts.py) keeps its log and switches here.
        from django.db.models.signals import post_save
        from attnd import staff_alerts
        from events.models import Event
        from platform_admin import alerts, visits
        staff_alerts.off_kinds.provide(alerts.off_kinds)
        staff_alerts.claim.provide(alerts.claim)
        staff_alerts.logged.provide(alerts.logged)
        post_save.connect(alerts.on_event_saved, sender=Event, dispatch_uid='staff_alerts_new_event')
        hooks.event_opened.connect(visits.on_app_open, dispatch_uid='staff_alerts_app_open')
