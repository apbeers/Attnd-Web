"""Download the DB-IP Lite city database (attnd/geoip.py): this month's, or `--month YYYY-MM`, to GEOIP_PATH or
`--to`. Locally and in a one-off dyno; the build does the same (bin/post_compile)."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from attnd import geoip


class Command(BaseCommand):
    help = "Download DB-IP's IP to City Lite database (CC BY 4.0) for rough visitor locations."

    def add_arguments(self, parser):
        parser.add_argument('--month', default='', help='YYYY-MM (default: this month, UTC)')
        parser.add_argument('--to', default='', help='Where to write it (default: GEOIP_PATH)')

    def handle(self, *args, **options):
        dest = options['to'] or settings.GEOIP_PATH
        month = options['month'] or geoip.month_now()
        try:
            geoip.download(dest, month)
        except Exception as exc:
            raise CommandError(f'Could not download DB-IP Lite {month}: {exc}') from exc
        geoip.reset(dest)
        self.stdout.write(f'DB-IP Lite {month} → {dest} ({geoip.status()["built"]})')
