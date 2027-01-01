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
        staff_alerts.has_room.provide(alerts.has_room)
        post_save.connect(alerts.on_event_saved, sender=Event, dispatch_uid='staff_alerts_new_event')
        hooks.event_opened.connect(visits.on_app_open, dispatch_uid='staff_alerts_app_open')
        # Visitor journeys (platform_admin/journeys.py): the key moments that happen without a page of their own.
        from console.models import ConsolePreference, SignInSecurity
        from platform_admin import journeys
        from scrape.models import IngestJob
        from studio.models import Site
        post_save.connect(journeys.on_event_saved, sender=Event, dispatch_uid='journeys_event')
        post_save.connect(journeys.on_ingest_saved, sender=IngestJob, dispatch_uid='journeys_import')
        post_save.connect(journeys.on_security_saved, sender=SignInSecurity, dispatch_uid='journeys_email')
        post_save.connect(journeys.on_preference_saved, sender=ConsolePreference, dispatch_uid='journeys_walkthrough')
        post_save.connect(journeys.on_site_saved, sender=Site, dispatch_uid='journeys_studio')
