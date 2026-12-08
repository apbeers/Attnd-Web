from django.apps import AppConfig


class JourneyConfig(AppConfig):
    """The customer-journey pipeline's meeting point on dev (docs/system/journey.md): run records, participant marks,
    the test festival website and the run's cleanup. Off (every URL a 404) unless JOURNEY_CI_KEY is set."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'journey'
    verbose_name = 'Customer journey (dev CI)'
