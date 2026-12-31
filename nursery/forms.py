from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import (
    ZERO, Advance, Batch, BatchEvent, Customer, Location, Order, Payslip, Species, StaffMember, Stage, Supply, Task)

MAX_PLANTS = 1_000_000
CENT = Decimal("0.01")


def date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class SpeciesForm(forms.ModelForm):
    class Meta:
        model = Species
        fields = ["name", "botanical_name", "form", "bloom", "light", "water_every_days",
                  "price", "reorder_level", "care", "is_listed"]
        widgets = {"care": forms.Textarea(attrs={"rows": 4})}


class BatchForm(forms.ModelForm):
    field_order = ["species", "quantity"]
    quantity = forms.IntegerField(min_value=1, max_value=MAX_PLANTS, label="How many")

    class Meta:
        model = Batch
        fields = ["species", "location", "stage", "started_on", "unit_cost", "source"]
        widgets = {"started_on": date_input()}


class LossForm(forms.Form):
    quantity = forms.IntegerField(min_value=1, max_value=MAX_PLANTS, label="How many")
    reason = forms.ChoiceField(choices=BatchEvent.Reason)
    note = forms.CharField(max_length=200, required=False)


class SplitForm(forms.Form):
    quantity = forms.IntegerField(min_value=1, max_value=MAX_PLANTS, label="How many to split off")
    location = forms.ModelChoiceField(Location.objects.all(), label="Move them to")


class PlaceForm(forms.Form):
    stage = forms.ChoiceField(choices=Stage)
    location = forms.ModelChoiceField(Location.objects.all())


class CountForm(forms.Form):
    quantity = forms.IntegerField(min_value=0, max_value=MAX_PLANTS, label="Counted")
    note = forms.CharField(max_length=200, required=False)


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ["title", "due_on", "batch", "assignee"]
        widgets = {"due_on": date_input()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["batch"].queryset = Batch.objects.active().select_related("species")
        self.fields["assignee"].queryset = get_user_model().objects.filter(is_active=True)


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["name", "phone", "is_trade", "note"]


class SaleForm(forms.Form):
    token = forms.UUIDField(widget=forms.HiddenInput)
    customer = forms.ModelChoiceField(Customer.objects.all(), required=False, empty_label="Walk-in")
    payment = forms.ChoiceField(choices=Order.Payment, widget=forms.RadioSelect, initial=Order.Payment.CASH)
    discount = forms.DecimalField(min_value=ZERO, max_digits=10, decimal_places=2, required=False)

    def clean_discount(self):
        return self.cleaned_data["discount"] or ZERO


# --- Inventory ---------------------------------------------------------------

def amount_field(label="How much", **kwargs):
    return forms.DecimalField(label=label, max_digits=9, decimal_places=2, **kwargs)


class SupplyForm(forms.ModelForm):
    opening = amount_field("In stock now", min_value=ZERO, initial=0)

    class Meta:
        model = Supply
        fields = ["name", "category", "unit", "low_level", "unit_cost", "supplier"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # After the first save, stock only changes through use, receive and count.
            del self.fields["opening"]


class UseForm(forms.Form):
    quantity = amount_field(min_value=CENT)
    note = forms.CharField(max_length=200, required=False)


class ReceiveForm(UseForm):
    unit_cost = forms.DecimalField(
        label="Cost of one", min_value=ZERO, max_digits=10, decimal_places=2, required=False,
        help_text="Leave blank if the price hasn't changed.")

    def __init__(self, *args, manager=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not manager:
            del self.fields["unit_cost"]


class SupplyCountForm(forms.Form):
    quantity = amount_field("Counted", min_value=ZERO)
    note = forms.CharField(max_length=200, required=False)


# --- Staff and pay -----------------------------------------------------------

class StaffForm(forms.ModelForm):
    class Meta:
        model = StaffMember
        fields = ["name", "job", "phone", "pay_type", "rate", "started_on", "ended_on", "user"]
        widgets = {"started_on": date_input(), "ended_on": date_input()}

    def clean(self):
        data = super().clean()
        first, last = data.get("started_on"), data.get("ended_on")
        if first and last and last < first:
            self.add_error("ended_on", "The last day can't be before the first day.")
        return data


class AdvanceForm(forms.ModelForm):
    class Meta:
        model = Advance
        fields = ["amount", "given_on", "note"]
        widgets = {"given_on": date_input()}

    def clean_given_on(self):
        day = self.cleaned_data["given_on"]
        if day > timezone.localdate():
            raise forms.ValidationError("This can't be in the future.")
        return day


class PayForm(forms.Form):
    """`seen` is the earned figure on screen, so pay can't change unnoticed."""
    seen = forms.DecimalField(widget=forms.HiddenInput)
    bonus = forms.DecimalField(min_value=ZERO, max_digits=10, decimal_places=2, required=False)
    deduction = forms.DecimalField(min_value=ZERO, max_digits=10, decimal_places=2, required=False)
    advance_taken = forms.DecimalField(
        label="Advance taken back", min_value=ZERO, max_digits=10, decimal_places=2, required=False)
    method = forms.ChoiceField(label="Paid by", choices=Payslip.Method)
    note = forms.CharField(max_length=200, required=False)

    def clean(self):
        data = super().clean()
        for name in ("bonus", "deduction", "advance_taken"):
            if name in data:
                data[name] = data[name] or ZERO
        return data
