from django.apps import AppConfig


class StudioConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'studio'
    verbose_name = 'Attnd Studio'

    def ready(self):
        # What the core and the AI import ask of Studio (events/hooks.py, scrape/hooks.py): they never import it.
        from events import hooks
        from studio import publishing
        hooks.website_url.provide(lambda event: publishing.website_url(event))
        hooks.published_site_files.provide(lambda event: publishing.published_files(event))
        from scrape import hooks as import_hooks
        from studio import importer
        import_hooks.studio_import_requested.connect(importer.on_studio_import_requested, dispatch_uid='studio.import')
