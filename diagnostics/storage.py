"""How much room diagnostics take (the 300 MB cap, docs/shared/logging.md §5).

`used_bytes()` asks Postgres for the allocated size of the diagnostics tables with their indexes and TOAST
(`pg_total_relation_size`, a catalogue lookup: cheap) and caches it for a minute, so uploads can check it on
every request. Rows deleted by the purge leave free space that new rows reuse; the purge runs VACUUM FULL
after trimming for the cap, so the number drops again.
"""
from django.conf import settings
from django.core.cache import caches

cache = caches['local']  # per process, 60 s: no database round trip
from django.db import connection

# Every diagnostics table but the R8 mappings (kept by count, DIAGNOSTICS_MAX_SYMBOL_FILES).
TABLES = ('diagnostics_logrecord', 'diagnostics_diagnosticsession', 'diagnostics_diagnosticreport',
          'diagnostics_requestlog', 'diagnostics_span', 'diagnostics_taskrun', 'diagnostics_errorgroup',
          'diagnostics_endpointtiming')
CACHE_KEY = 'diagnostics:used-bytes'


def measure():
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT COALESCE(SUM(pg_total_relation_size(to_regclass(t))), 0) FROM unnest(%s::text[]) AS t',
            [list(TABLES)])
        return int(cursor.fetchone()[0])


def used_bytes(fresh=False):
    if not fresh:
        cached = cache.get(CACHE_KEY)
        if cached is not None:
            return cached
    value = measure()
    cache.set(CACHE_KEY, value, 60)
    return value


def cap_bytes():
    return settings.DIAGNOSTICS_MAX_BYTES


def over_cap():
    return used_bytes() >= cap_bytes()


def forget():
    cache.delete(CACHE_KEY)
