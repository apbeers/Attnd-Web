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
        # The AI import of a prospect's test event (scrape/hooks.py).
        from prospects import testing
        from scrape import hooks as import_hooks
        import_hooks.test_import_dates.provide(
            lambda job, event, data=None: testing.align_job_dates(job, event, data))
        import_hooks.job_restarted.connect(testing.follow_restart, dispatch_uid='prospects.follow_restart')
        import_hooks.test_import_done.connect(testing.on_test_import_done, dispatch_uid='prospects.test_import_done')
