"""The table and list components (console/data_tables.py): {% data_table %} / {% row %}, {% item_list %} / {% item %},
{% text_list %}."""
from django.template import Context, Template, TemplateSyntaxError
from django.test import SimpleTestCase


def render(source, **context):
    return Template('{% load console_tags %}' + source).render(Context(context))


TABLE = ('{% data_table "Event" "Opens:num" "Actions:hidden" empty="No activity yet." %}'
         '{% for r in rows %}{% row %}<td>{{ r }}</td><td class="num">1</td><td></td>{% endrow %}{% endfor %}'
         '{% enddata_table %}')


class DataTableTests(SimpleTestCase):
    def test_shell_header_and_rows(self):
        html = render(TABLE, rows=['A', 'B'])
        self.assertEqual(html, '<div class="scroll-x"><table class="data-table"><thead><tr>'
                               '<th scope="col">Event</th><th scope="col" class="num">Opens</th>'
                               '<th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead><tbody>'
                               '<tr><td>A</td><td class="num">1</td><td></td></tr>'
                               '<tr><td>B</td><td class="num">1</td><td></td></tr></tbody></table></div>')

    def test_empty_state_spans_every_column(self):
        html = render(TABLE, rows=[])
        self.assertIn('<tbody><tr><td colspan="3" class="muted">No activity yet.</td></tr></tbody>', html)

    def test_no_empty_option_no_empty_row(self):
        html = render('{% data_table "A" "B" %}{% enddata_table %}')
        self.assertIn('<tbody></tbody>', html)

    def test_empty_text_is_escaped(self):
        html = render('{% data_table "A" empty=e %}{% enddata_table %}', e='<b>none</b> & more')
        self.assertIn('<td class="muted">&lt;b&gt;none&lt;/b&gt; &amp; more</td>', html)

    def test_no_columns_no_header(self):
        html = render('{% data_table empty="None yet." %}{% enddata_table %}')
        self.assertEqual(html, '<div class="scroll-x"><table class="data-table"><tbody>'
                               '<tr><td class="muted">None yet.</td></tr></tbody></table></div>')

    def test_conditional_and_list_columns(self):
        html = render('{% data_table "When" manage|yesno:"Person," cols %}{% enddata_table %}', manage=False,
                      cols=['Tool', 'Count:num'])
        self.assertIn('<th scope="col">When</th><th scope="col">Tool</th><th scope="col" class="num">Count</th>', html)
        self.assertNotIn('Person', html)
        html = render('{% data_table "When" manage|yesno:"Person," %}{% enddata_table %}', manage=True)
        self.assertIn('<th scope="col">Person</th>', html)

    def test_select_all_column_and_label_with_colon(self):
        html = render('{% data_table "Select all:select" "Time: UTC" %}{% enddata_table %}')
        self.assertIn('<th scope="col"><input type="checkbox" data-select-all aria-label="Select all"></th>', html)
        self.assertIn('<th scope="col">Time: UTC</th>', html)

    def test_options(self):
        html = render('{% data_table "A" compact=True class="small log-table" scroll=False caption="Runs" '
                      'caption_hidden=True id="t" data_kind="x" body_data_diag_rows=True %}{% enddata_table %}')
        self.assertEqual(html, '<table class="data-table data-table--compact small log-table" id="t" data-kind="x">'
                               '<caption class="visually-hidden">Runs</caption>'
                               '<thead><tr><th scope="col">A</th></tr></thead><tbody data-diag-rows></tbody></table>')

    def test_row_attributes(self):
        html = render('{% data_table "A" %}{% for r in rows %}{% row class=r.crumb|yesno:"log-row--crumb," data_id=r.id data_open=r.crumb %}'
                      '<td></td>{% endrow %}{% endfor %}{% enddata_table %}',
                      rows=[{'crumb': True, 'id': 7}, {'crumb': False, 'id': 8}])
        self.assertIn('<tr class="log-row--crumb" data-id="7" data-open><td></td></tr><tr data-id="8"><td></td></tr>',
                      html)

    def test_static_rows_count_as_rows(self):
        html = render('{% data_table empty="None" %}{% row %}<td>Searches</td>{% endrow %}{% enddata_table %}')
        self.assertNotIn('None', html)

    def test_unknown_option_and_stray_row(self):
        with self.assertRaises(TemplateSyntaxError):
            render('{% data_table "A" colour="red" %}{% enddata_table %}')
        with self.assertRaises(TemplateSyntaxError):
            render('{% row %}<td></td>{% endrow %}')

    def test_nested_list_counts_its_own_items(self):
        html = render('{% data_table "A" empty="No rows" %}{% enddata_table %}'
                      '{% item_list empty="No items" %}{% item %}x{% enditem %}{% enditem_list %}')
        self.assertIn('No rows', html)
        self.assertNotIn('No items', html)


class ItemListTests(SimpleTestCase):
    def test_items_and_empty_state(self):
        source = ('{% item_list class="list list--roomy" empty="Nothing yet." empty_class="list__empty" %}'
                  '{% for x in xs %}{% item class="cluster" %}{{ x }}{% enditem %}{% endfor %}{% enditem_list %}')
        self.assertEqual(render(source, xs=['a', '<b>']),
                         '<ul class="list list--roomy"><li class="cluster">a</li><li class="cluster">&lt;b&gt;</li></ul>')
        self.assertEqual(render(source, xs=[]),
                         '<ul class="list list--roomy"><li class="list__empty">Nothing yet.</li></ul>')

    def test_ordered_without_empty(self):
        self.assertEqual(render('{% item_list ordered=True %}{% enditem_list %}'), '<ol></ol>')


class TextListTests(SimpleTestCase):
    def test_strings_are_escaped(self):
        self.assertEqual(render('{% text_list codes class="recovery-codes" %}', codes=['abcd-1234', '<i>x</i>']),
                         '<ul class="recovery-codes"><li>abcd-1234</li><li>&lt;i&gt;x&lt;/i&gt;</li></ul>')

    def test_pairs_and_ordered(self):
        self.assertEqual(render('{% text_list rows ordered=True %}', rows=[('Hero', 'big <title>')]),
                         '<ol><li><strong>Hero</strong>: big &lt;title&gt;</li></ol>')

    def test_empty(self):
        self.assertEqual(render('{% text_list rows empty="None." %}', rows=[]), '<ul><li class="muted">None.</li></ul>')
