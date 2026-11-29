from django.apps import AppConfig


class DesignConfig(AppConfig):
    """Attnd's one design system (docs/web/design-system.md): the shared CSS layers and the bundles pages load."""
    name = 'design'
    default_auto_field = 'django.db.models.BigAutoField'
