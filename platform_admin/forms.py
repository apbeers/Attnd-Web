from decimal import Decimal

from django import forms

from platform_admin.models import EventOverride, PlatformSettings


class PricingForm(forms.ModelForm):
    new_account_daily_imports = forms.IntegerField(label='AI imports a day for new accounts', min_value=0)

    class Meta:
        model = PlatformSettings
        fields = ['standard_price_usd', 'studio_price_usd', 'free_device_limit']

    def clean(self):
        data = super().clean()
        for name in ('standard_price_usd', 'studio_price_usd'):
            if data.get(name) is not None and data[name] < 0:
                self.add_error(name, 'Use 0 or more.')
        return data


class OverrideForm(forms.ModelForm):
    PLANS = [('free', 'Free'), ('standard', 'Standard'), ('studio', 'Studio')]
    plan = forms.ChoiceField(choices=PLANS)
    listed = forms.BooleanField(label='Listed in nearby events', required=False)
    watching = forms.BooleanField(label='Website watching on', required=False)
    owner_ai_monthly_usd = forms.DecimalField(label="Owner's monthly AI credit (USD, empty = default)", required=False,
                                              min_value=0, max_digits=8, decimal_places=2)
    owner_ai_unlimited = forms.BooleanField(label="Owner's AI: no limit", required=False)

    class Meta:
        model = EventOverride
        fields = ['free_device_limit', 'no_free_limit', 'allow_publishing', 'studio_daily_cap_usd', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}


class EventPriceForm(forms.Form):
    """One plan's price for one event (set_event_price): at least Stripe's card minimum; empty = the platform price."""
    plan = forms.ChoiceField(choices=[('standard', 'Standard'), ('studio', 'Studio')])
    price = forms.DecimalField(label='Price (USD, empty = the platform price)', required=False, max_digits=8,
                               decimal_places=2, max_value=Decimal('999999.99'),
                               help_text='At least $0.50 (Stripe\'s card minimum). To make an event free, set its plan '
                                         'in its overrides instead.')

    def clean_price(self):
        from platform_admin.plans import MIN_EVENT_PRICE
        value = self.cleaned_data.get('price')
        if value is not None and value < MIN_EVENT_PRICE:
            raise forms.ValidationError('Use $0.50 or more (Stripe\'s card minimum), or leave it empty for the '
                                        'platform price.')
        return value


DATE_FORMATS = ['%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d']


class StaffEventForm(forms.Form):
    """A regular (not testing-only) draft event made by staff (create_event / create_event_for_owner): the owner
    finds it on Your events, can edit, publish and pay for it like one they made."""
    name = forms.CharField(max_length=200)
    start = forms.DateTimeField(input_formats=DATE_FORMATS, help_text='YYYY-MM-DD or YYYY-MM-DDTHH:MM, in the '
                                                                      "event's time zone")
    end = forms.DateTimeField(input_formats=DATE_FORMATS, required=False,
                              help_text='YYYY-MM-DD (the end of that day) or YYYY-MM-DDTHH:MM; empty = none')
    timezone = forms.CharField(max_length=64, initial='America/Chicago', help_text='An IANA zone, e.g. America/Chicago')
    address = forms.CharField(max_length=500, required=False)
    owner_email = forms.EmailField(required=False, help_text="The owner's account email (they must have signed up "
                                                             'and confirmed it); empty = you own it')

    def clean_timezone(self):
        from zoneinfo import available_timezones
        value = (self.cleaned_data.get('timezone') or '').strip()
        if value not in available_timezones():
            raise forms.ValidationError('Use an IANA time zone such as America/Chicago.')
        return value

    def clean(self):
        data = super().clean()
        end_raw = (self.data.get(self.add_prefix('end')) or '').strip()
        if data.get('end') and len(end_raw) == 10:  # a date alone: the end of that day
            data['end'] = data['end'].replace(hour=23, minute=59)
        if data.get('start') and data.get('end') and data['end'] < data['start']:
            self.add_error('end', 'The end is before the start.')
        return data


PLAN_CHOICES = [('standard', 'Standard'), ('studio', 'Studio')]


class RecordPaymentForm(forms.Form):
    """A payment made by hand (record_payment; the view reads the same names)."""
    plan = forms.ChoiceField(choices=PLAN_CHOICES)
    amount = forms.DecimalField(label='Amount (USD)', min_value=0, max_digits=8, decimal_places=2)
    note = forms.CharField(max_length=200, required=False, help_text='Cheque, bank transfer…')


class RefundForm(forms.Form):
    """A refund of one of the event's paid invoices (refund_invoice; the view reads the same names)."""
    invoice = forms.ChoiceField(choices=[], help_text='Paid invoices with money left to refund')
    amount = forms.DecimalField(label='Amount (USD)', required=False, min_value=Decimal('0.01'), max_digits=8,
                                decimal_places=2, help_text='Empty = everything left (what Stripe charged, tax included)')
    note = forms.CharField(max_length=200, required=False, help_text='Why (kept on the invoice)')
    back_to_free = forms.BooleanField(label='Back to Free (full refunds)', required=False)

    def __init__(self, *args, invoices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['invoice'].choices = [(i.number, f'{i.number} (${i.refundable_usd:,.2f} left)') for i in invoices]


class SendInvoiceForm(forms.Form):
    """Email an invoice for a plan (send_invoice; the view reads the same names)."""
    plan = forms.ChoiceField(choices=PLAN_CHOICES)
    to = forms.EmailField(label='Send to')
    amount = forms.DecimalField(label='Amount (USD)', required=False, min_value=0, max_digits=8, decimal_places=2,
                                help_text="Empty = the plan's price for this event")
