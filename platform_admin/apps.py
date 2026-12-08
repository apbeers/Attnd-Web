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
