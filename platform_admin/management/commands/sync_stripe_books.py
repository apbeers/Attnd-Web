"""Read Stripe's balance transactions into the books now (Platform → Books; docs/web/bookkeeping.md). The scheduler
does the same every 6 hours. Prints the key's mode (test / live), never the key."""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Sync Stripe's balance transactions into the books (idempotent; read-only on Stripe)."

    def handle(self, *args, **options):
        from platform_admin import books_stripe
        self.stdout.write(f'Stripe key mode: {books_stripe.key_mode() or "none"}')
        run = books_stripe.sync(via='command')
        self.stdout.write(f'{run.status}: {run.message}')
