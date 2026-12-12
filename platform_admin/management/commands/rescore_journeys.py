"""Recount and rescore every visitor journey's bot score (platform_admin/bot_score.py), e.g. after its weights or
hosting list change. The migration that added the score ran the same backfill."""
from django.core.management.base import BaseCommand

from platform_admin import bot_score
from platform_admin.models import Journey, JourneyStep


class Command(BaseCommand):
    help = "Recompute the visitor journeys' bot scores from their steps and stored signals."

    def handle(self, *args, **options):
        done = bot_score.rescore_all(Journey, JourneyStep)
        bots = Journey.objects.filter(likely_bot=True).count()
        self.stdout.write(f'Rescored {done} journeys: {bots} likely bots (score ≥ {bot_score.THRESHOLD}).')
