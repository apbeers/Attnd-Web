"""One-time conversion: LOG_EVENTS.md (record v1 tables) → diagnostics/log_catalogue.json (record v2).

Kept in the repo for the record; from now on log_catalogue.json is the source and LOG_EVENTS.md is generated
(scripts/logging/gen.py)."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
md = (ROOT / 'LOG_EVENTS.md').read_text()

events, cats, section, parked, h2 = {}, {}, None, False, ''
for line in md.splitlines():
    if line.startswith('## '):
        h2 = line[3:]
    if line.startswith('### ') and h2 == 'Events':
        section = line[4:].split(' ')[0]
        parked = False
    if 'Parked with ticketing' in line:
        parked = True
    m = re.match(r'^\| `([a-z_]+)` \| (.+?) \|$', line)
    if m and h2 == 'Categories':
        cats[m.group(1)] = m.group(2).strip()
        continue
    if not line.startswith('| `') or section is None:
        continue
    cols = [c.strip() for c in line.strip('|').split(' | ')]
    if len(cols) < 5:
        continue
    name = cols[0].strip('`')
    fields = cols[3]
    required = re.findall(r'\*\*`([a-z_]+)`\*\*', fields)
    optional = [f for f in re.findall(r'`([a-z_]+)`', fields) if f not in required]
    # values in backticks inside parentheses are enum values, not fields: keep only names followed by a field shape
    names = []
    for part in re.split(r',\s*(?![^()]*\))', fields):
        fm = re.match(r'\s*\*{0,2}`([a-z_]+)`', part)
        if fm:
            names.append(fm.group(1))
    optional = [f for f in names if f not in required]
    events[name] = {
        'category': cols[1].strip('`'), 'level': cols[2], 'required': required, 'optional': optional,
        'fields_doc': fields if fields != '—' else '', 'when': ' | '.join(cols[4:]),
        'sources': ['server'] if section == 'server' else ['ios', 'android'],
        **({'status': 'parked'} if parked else {}),
    }

json.dump({'events': events, 'categories': cats}, sys.stdout, indent=1, ensure_ascii=False)
