from django.apps import AppConfig


class ProspectsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'prospects'
    verbose_name = 'Prospects (staff sales pipeline)'

    def ready(self):
        # Opens of a prospect's test event (events/hooks.py event_opened: the join page, app joins).
        from events import hooks
        from prospects import looked
        hooks.event_opened.connect(looked.on_event_opened, dispatch_uid='prospects.looked')
