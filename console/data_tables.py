"""The table and list components for console pages (console_tags registers the tags).

    {% data_table "Event" "QR opens:num" "Joins:num" manage|yesno:"Owner," "Actions:hidden" compact=True
                  empty="No activity yet." %}
      {% for r in rows %}{% row %}<td><a href="…">{{ r.name }}</a></td><td class="num">{{ r.opens }}</td>…{% endrow %}{% endfor %}
    {% enddata_table %}

    {% item_list class="list list--roomy" empty="No AI suggestions yet." empty_class="list__empty" %}
      {% for cs in changesets %}{% item class="cluster" %}…{% enditem %}{% endfor %}
    {% enditem_list %}

    {% text_list recovery_codes class="recovery-codes" %}      {# plain strings; (term, text) pairs → <strong>term</strong>: text #}

`data_table` draws the table's shell once: the horizontal scroll wrapper (wide tables scroll inside their panel on a
phone instead of the page), `<table class="data-table …">`, an optional `<caption>`, the header row (`<th scope="col">`)
and the `<tbody>`, and the empty state as one muted row across every column when no `{% row %}` was drawn. Columns
are positional: "Label", or "Label:modifiers" with `num` (right-aligned, like the cells' `class="num"`), `nowrap`,
`hidden` (a visually hidden header, for an actions column) and `select` (a select-all checkbox,
`data-select-all`, labelled by the column's label). An empty string skips the column (`flag|yesno:"Person,"`), a list
from the view adds its columns. No columns = no header row (a key / value table). Options: `class=` (more table
classes: `small`, `log-table`), `compact=True` (`data-table--compact`), `scroll=False` (no wrapper), `caption=`,
`caption_hidden=True`, `empty=` (no empty row when not given), `empty_class=` (default `muted`), `id=`,
`data_<name>=` on the table and `body_<name>=` on the tbody (`body_data_diag_rows=True` for rows a script draws).

`row` is one `<tr>` (`class=`, `id=`, `data_<name>=`, `aria_<name>=`); its cells stay plain `<td>` / `<th scope="row">`
in the page's template. `item_list` / `item` are the same for `<ul>` / `<ol>` (`ordered=True`) and their `<li>`;
`text_list` is a whole list of plain strings (escaped, never markup) in one tag.
"""

from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

MODIFIERS = {'num', 'nowrap', 'hidden', 'select'}
STATE_KEY = '_console_rows'  # the innermost data_table / item_list counts the rows drawn inside it


def attrs_html(attrs):
    out = []
    for key, value in attrs.items():
        if value is False or value is None or value == '':
            continue
        out.append(format_html(' {}', key) if value is True else format_html(' {}="{}"', key, value))
    return mark_safe(''.join(out))


def prefixed(options, prefix, keep=''):
    """`body_data_diag_rows=True` → {'data-diag-rows': True} (the prefix dropped unless `keep`, `_` → `-`)."""
    return {(keep + key[len(prefix):]).replace('_', '-'): options.pop(key)
            for key in [k for k in options if k.startswith(prefix)]}


def columns(specs):
    """Positional column specs → [(label, {modifiers})]: strings, lists of strings; empty strings are skipped."""
    out = []
    for spec in specs:
        if isinstance(spec, (list, tuple)):
            out += columns(spec)
            continue
        spec = '' if spec is None else str(spec)
        if not spec.strip():
            continue
        label, mods = spec, set()
        if ':' in spec:
            head, _, tail = spec.rpartition(':')
            words = set(tail.split())
            if words and words <= MODIFIERS:
                label, mods = head, words
        out.append((label.strip(), mods))
    return out


def header_cell(label, mods):
    classes = ' '.join(c for c in ('num', 'nowrap') if c in mods)
    if 'select' in mods:
        inner = format_html('<input type="checkbox" data-select-all aria-label="{}">', label)
    elif 'hidden' in mods:
        inner = format_html('<span class="visually-hidden">{}</span>', label)
    else:
        inner = format_html('{}', label)
    return format_html('<th scope="col"{}>{}</th>', attrs_html({'class': classes}), inner)


def table(cols, body, rows_drawn, *, css_class='', compact=False, scroll=True, caption='', caption_hidden=False,
          empty=None, empty_class='muted', table_id='', table_attrs=None, body_attrs=None):
    classes = ' '.join(c for c in ('data-table', 'data-table--compact' if compact else '', css_class) if c)
    parts = [format_html('<table{}>', attrs_html({'class': classes, 'id': table_id or None, **(table_attrs or {})}))]
    if caption:
        parts.append(format_html('<caption{}>{}</caption>',
                                 attrs_html({'class': 'visually-hidden' if caption_hidden else None}), caption))
    if cols:
        parts.append(format_html('<thead><tr>{}</tr></thead>',
                                 format_html_join('', '{}', ((header_cell(label, mods),) for label, mods in cols))))
    parts.append(format_html('<tbody{}>', attrs_html(body_attrs or {})))
    parts.append(body)
    if not rows_drawn and empty is not None and str(empty) != '':
        span = len(cols) if len(cols) > 1 else None
        parts.append(format_html('<tr><td{}>{}</td></tr>', attrs_html({'colspan': span, 'class': empty_class}), empty))
    parts.append(mark_safe('</tbody></table>'))
    html = mark_safe(''.join(str(p) for p in parts))
    return format_html('<div class="scroll-x">{}</div>', html) if scroll else html


def item_list(body, rows_drawn, *, css_class='', ordered=False, empty=None, empty_class='muted', list_id='',
              list_attrs=None):
    tag = 'ol' if ordered else 'ul'
    html = [format_html('<{}{}>', tag, attrs_html({'class': css_class, 'id': list_id or None, **(list_attrs or {})})),
            body]
    if not rows_drawn and empty is not None and str(empty) != '':
        html.append(format_html('<li{}>{}</li>', attrs_html({'class': empty_class}), empty))
    html.append(format_html('</{}>', tag))
    return mark_safe(''.join(str(h) for h in html))


def text_list(items, *, css_class='', ordered=False, empty=None, empty_class='muted'):
    rows = []
    for item in items or ():
        if isinstance(item, (list, tuple)) and len(item) == 2:
            rows.append(format_html('<li><strong>{}</strong>: {}</li>', item[0], item[1]))
        else:
            rows.append(format_html('<li>{}</li>', item))
    return item_list(mark_safe(''.join(rows)), bool(rows), css_class=css_class, ordered=ordered, empty=empty,
                     empty_class=empty_class)
