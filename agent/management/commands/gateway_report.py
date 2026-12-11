"""The monthly report of the MCP gateway's most-run capabilities (docs/web/capabilities.md → Promotion): what Claude
ran through run_read / run_action, so the frequent ones can become tools of their own. Also a read for Duet
(``gateway_usage``, platform_admin/reads.py) and runnable as a Heroku one-off.

    uv run python manage.py gateway_report                 # the last full month
    uv run python manage.py gateway_report --month 2026-12 # one month
    uv run python manage.py gateway_report --json
"""
import json

from django.core.management.base import BaseCommand

from agent import mcp_history


class Command(BaseCommand):
    help = "The MCP gateway's most-run capabilities in a month (what to promote to a tool of its own)."

    def add_arguments(self, parser):
        parser.add_argument('--month', default='', help='YYYY-MM (default: the last full month)')
        parser.add_argument('--limit', type=int, default=25)
        parser.add_argument('--json', action='store_true')

    def handle(self, *args, month='', limit=25, json=False, **opts):
        data = mcp_history.gateway_usage(month, max(1, min(100, limit)))
        if json:
            self.stdout.write(_dumps(data))
            return
        self.stdout.write(f'MCP gateway, {data["month"]}: {data["all_calls"]} MCP calls; gateway '
                          + ', '.join(f'{k} {v}' for k, v in sorted(data['gateway_calls'].items())) + '\n')
        if not data['capabilities']:
            self.stdout.write('Nothing was run through the gateway.\n')
        for row in data['capabilities']:
            self.stdout.write(f'{row["calls"]:>5}  {row["capability"]:<40} {row["via"]:<10} {row["area"]:<12} '
                              f'people {row["people"]}, errors {row["errors"]}, waited {row["waited_for_approval"]}\n')


def _dumps(data):
    return json.dumps(data, indent=2, ensure_ascii=False)
