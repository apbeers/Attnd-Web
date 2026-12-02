from django.apps import AppConfig


class ConsoleConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'console'

    def ready(self):
        from django.db.models.signals import post_migrate
        from attnd.permissions import sync_roles
        post_migrate.connect(sync_roles, dispatch_uid='attnd.sync_roles')
        from console import email_confirm, recent_auth, session_expiry, signals, twofactor, user_sessions  # noqa: F401  (signal receivers)
        # What the core asks of the console (events/hooks.py): History and the email-confirmed gate.
        from console import history
        from events import hooks
        hooks.record_history.provide(lambda user, operations, via='': history.record(user, operations, via=via))
        hooks.email_confirmed.provide(lambda user: email_confirm.is_confirmed(user))
