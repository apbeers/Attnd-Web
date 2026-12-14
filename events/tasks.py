"""Background tasks of the events app (django.tasks, stage F5); see background/__init__.py."""

from django.tasks import task


@task
def find_place_image(location_id):
    from events import place_images
    from events.models import Location
    location = Location.objects.select_related('event').filter(pk=location_id).first()
    if location is None:
        return 'gone'
    try:
        return place_images.find_for(location)
    except Location.NotUpdated:  # Not logged: the location was deleted while its photo was looked up
        return 'gone'


@task
def refresh_plan_suggestions(event_id):
    from events import plan_suggestions
    from events.models import Event
    event = Event.objects.filter(pk=event_id).exclude(status=Event.STATUS_DRAFT).first()
    if event is not None and plan_suggestions.due(event):
        plan_suggestions.generate(event)
        return 'generated'
    return 'not due'


@task
def refresh_about_summary(event_id):
    from events import about_summary
    from events.models import Event
    event = Event.objects.filter(pk=event_id).exclude(status=Event.STATUS_DRAFT).first()
    if event is not None and about_summary.due(event):
        about_summary.generate(event)
        return 'generated'
    return 'not due'
