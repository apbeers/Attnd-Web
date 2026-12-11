"""The forms of Platform → Books (docs/web/bookkeeping.md): an expense (with its receipt), an owner entry and a bank
statement upload. The same forms are Ask Attnd's and MCP's tool parameters (agent/registry.py)."""

from decimal import Decimal

from django import forms

from platform_admin import books
from platform_admin.models import Expense, OwnerEntry

RECEIPT_MAX_MB = 10
RECEIPT_TYPES = {'pdf': 'application/pdf', 'png': 'image/png', 'jpeg': 'image/jpeg', 'gif': 'image/gif',
                 'webp': 'image/webp', 'heic': 'image/heic'}


def sniff(head):
    """The receipt's real type from its first bytes (never the name or what the browser said), or None."""
    if head.startswith(b'%PDF'):
        return 'pdf'
    if head.startswith(b'\x89PNG'):
        return 'png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if head[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'webp'
    if head[4:8] == b'ftyp' and head[8:12] in (b'heic', b'heix', b'mif1', b'msf1', b'hevc'):
        return 'heic'
    return None


class DateInput(forms.DateInput):
    input_type = 'date'


class ExpenseForm(forms.ModelForm):
    category = forms.ChoiceField(label='Schedule C category', required=False,
                                 choices=[('', 'Not categorised yet (draft)')] + books.CHOICES,
                                 help_text='Meals count 50%. Home office (line 30) and vehicle (line 9): enter the '
                                           'year’s figure by hand.')
    receipt_file = forms.FileField(label='Receipt', required=False,
                                   help_text=f'An image or PDF, up to {RECEIPT_MAX_MB} MB (kept private).')
    remove_receipt = forms.BooleanField(label='Remove the receipt', required=False)

    class Meta:
        model = Expense
        fields = ['date', 'payee', 'amount_usd', 'category', 'description', 'paid_from', 'note']
        widgets = {'date': DateInput(), 'note': forms.Textarea(attrs={'rows': 2})}
        help_texts = {'description': 'What it was; required for Part V other expenses (e.g. “Heroku hosting”).',
                      'paid_from': 'Paid with the owner’s personal card: it also counts as an owner contribution.'}

    def clean_amount_usd(self):
        amount = self.cleaned_data.get('amount_usd')
        if amount is not None and amount <= 0:
            raise forms.ValidationError('Enter the amount paid, more than 0.')
        return amount

    def clean_receipt_file(self):
        upload = self.cleaned_data.get('receipt_file')
        if not upload:
            return upload
        if upload.size > RECEIPT_MAX_MB * 1024 * 1024:
            raise forms.ValidationError(f'Receipts must be under {RECEIPT_MAX_MB} MB.')
        head = upload.read(16)
        upload.seek(0)
        kind = sniff(head)
        if kind is None:
            raise forms.ValidationError('Attach the receipt as a PDF or an image (PNG, JPEG, GIF, WebP, HEIC).')
        upload.receipt_type = RECEIPT_TYPES[kind]
        return upload

    def clean(self):
        data = super().clean()
        if data.get('category') == 'other' and not (data.get('description') or '').strip():
            self.add_error('description', 'Part V other expenses need a description (what it was).')
        return data


class OwnerEntryForm(forms.ModelForm):
    class Meta:
        model = OwnerEntry
        fields = ['date', 'kind', 'amount_usd', 'note']
        widgets = {'date': DateInput()}
        help_texts = {'kind': 'A draw is money the owner takes out; a contribution is money the owner puts in. '
                              'Neither is on Schedule C.'}

    def clean_amount_usd(self):
        amount = self.cleaned_data.get('amount_usd')
        if amount is not None and amount <= Decimal('0'):
            raise forms.ValidationError('Enter the amount, more than 0.')
        return amount


class StatementForm(forms.Form):
    """A bank statement CSV. The column names are saved for the bank; leave them empty to use the saved ones (or,
    the first time, Attnd's guess from the column names)."""
    bank = forms.CharField(max_length=80, help_text='E.g. “Mercury” or “Chase business”: its column mapping is saved '
                                                    'under this name.')
    file = forms.FileField(label='Statement (CSV)')
    date_column = forms.CharField(max_length=80, required=False)
    description_column = forms.CharField(max_length=80, required=False)
    amount_column = forms.CharField(max_length=80, required=False,
                                    help_text='One column with money in positive and money out negative…')
    debit_column = forms.CharField(max_length=80, required=False, help_text='… or money out in its own column')
    credit_column = forms.CharField(max_length=80, required=False, help_text='and money in in its own column.')
    negate = forms.BooleanField(label='The bank writes money out as positive amounts', required=False)

    MAPPING = ('date_column', 'description_column', 'amount_column', 'debit_column', 'credit_column')

    def clean_bank(self):
        return ' '.join(self.cleaned_data['bank'].split())
