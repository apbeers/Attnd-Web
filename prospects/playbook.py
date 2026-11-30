"""The sales playbook for the sales agent (owner, Nov 30, 2026): the text of docs/ops/go-to-market.md as the deployed
code has it, without its front matter. One source: the doc in the repo (it ships with the slug; no .slugignore
drops docs/). Served to staff only: the MCP tool `sales_playbook` and the Prospects → Playbook page Ask Attnd reads.
"""

from pathlib import Path

from django.conf import settings

PATH = Path(settings.BASE_DIR) / 'docs' / 'ops' / 'go-to-market.md'


def text():
    raw = PATH.read_text(encoding='utf-8')
    if raw.startswith('---\n'):
        end = raw.find('\n---\n', 4)
        if end != -1:
            raw = raw[end + 5:]
    return raw.strip() + '\n'


def tool(user):
    if not user.has_perm('prospects.view_prospect'):
        raise PermissionError('The sales playbook is for staff only.')
    return {'source': 'docs/ops/go-to-market.md', 'text': text()}
