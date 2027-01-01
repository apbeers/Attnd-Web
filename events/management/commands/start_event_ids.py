"""FIRST_EVENT_ID: a new database numbers its events from there (docs/ops/azure.md). Phones remember an event by its
id, so a server that starts empty must not give an old id to somebody else's event. Does nothing once an event has
reached that id, or without the setting."""
import os

from django.core.management.base import BaseCommand
from django.db import connection
from django.db.models import Max

from events.models import Event


class Command(BaseCommand):
    help = 'Number new events from FIRST_EVENT_ID.'

    def handle(self, *args, **options):
        first = int(os.getenv('FIRST_EVENT_ID') or 0)
        if not first or (Event.objects.aggregate(top=Max('pk'))['top'] or 0) >= first:
            return
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(pg_get_serial_sequence(%s, 'id'), %s, false)", [Event._meta.db_table, first])
        self.stdout.write(f'New events are numbered from {first}')
