"""Download the DB-IP Lite databases (attnd/geoip.py): the city file to GEOIP_PATH and the ASN file to GEOIP_ASN_PATH,
this month's or `--month YYYY-MM`; `--only city|asn` for one, `--to` a path for it. Locally and in a one-off dyno; the
build does the same (bin/post_compile)."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from attnd import geoip


class Command(BaseCommand):
    help = "Download DB-IP's IP to City Lite and IP to ASN Lite databases (CC BY 4.0) for rough visitor locations."

    def add_arguments(self, parser):
        parser.add_argument('--month', default='', help='YYYY-MM (default: this month, UTC)')
        parser.add_argument('--only', choices=sorted(geoip.KINDS), default='', help='Only this file (city or asn)')
        parser.add_argument('--to', default='', help='Where to write it (with --only; default: its setting)')

    def handle(self, *args, **options):
        month = options['month'] or geoip.month_now()
        kinds = [options['only']] if options['only'] else list(geoip.KINDS)
        if options['to'] and len(kinds) > 1:
            raise CommandError('--to needs --only city or --only asn')
        paths = {}
        for kind in kinds:
            dest = options['to'] or getattr(settings, geoip.KINDS[kind][0])
            try:
                geoip.download(dest, month, kind=kind)
            except Exception as exc:
                raise CommandError(f'Could not download DB-IP Lite {kind} {month}: {exc}') from exc
            paths[kind] = dest
            self.stdout.write(f'DB-IP Lite {kind} {month} → {dest}')
        geoip.reset(paths.get('city'), paths.get('asn'))
