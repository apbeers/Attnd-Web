"""Store the platform graph this release ships (docs/system/platform-graph.md → Releases): the release phase (Procfile)
runs it after the migrations, so each deploy's graph is kept (`GraphSnapshot`, the last KEEP per server) for the
Changes view, the diff overlay and the deprecation link.

    python manage.py store_graph            # platform-graph.json (PLATFORM_GRAPH_FILE) → a snapshot
    python manage.py store_graph --file x.json

It never fails a release: a missing or unreadable graph, or any error storing it, is reported and the command exits 0.
"""

import json

from django.core.management.base import BaseCommand

from diagnostics import log
from platform_admin import graph as G


class Command(BaseCommand):
    help = "Store this release's platform graph (a snapshot for the Changes view); never fails the release."

    def add_arguments(self, parser):
        parser.add_argument('--file', default='', help='The graph file (default: the one the pages read)')

    def handle(self, *args, **options):
        from platform_admin import graph_history
        file = options['file'] or G.path()
        try:
            with open(file, encoding='utf-8') as fh:
                data = json.load(fh)
        except OSError:  # Not logged: a release without a graph (CI's graph step failed or a local deploy)
            self.stdout.write(f'store_graph: no platform graph at {file}; nothing stored')
            return
        except ValueError as exc:
            log.caught(exc, where='store_graph: unreadable platform graph', level='warning')
            self.stdout.write('store_graph: the platform graph is unreadable; nothing stored')
            return
        try:
            snap = graph_history.store(data)
        except Exception as exc:  # the release goes on without a snapshot
            log.caught(exc, where='store_graph', level='warning')
            self.stdout.write(f'store_graph: not stored ({type(exc).__name__}); the release goes on')
            return
        counts = data.get('counts') or {}
        self.stdout.write(f"store_graph: stored {snap} ({counts.get('total_nodes', 0)} nodes, "
                          f"{counts.get('total_edges', 0)} edges, {len(bytes(snap.data)) // 1024} KB)")
