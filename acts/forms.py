"""Формы актов и соглашения о ПЭП."""
from django import forms
from django.forms import inlineformset_factory

from core.models import Person
from core.permissions import DESK_ROLES

from .models import Act, ActItem, Agreement


class ActForm(forms.ModelForm):
    class Meta:
        model = Act
        fields = ["number", "period", "contractor_name", "contractor_inn", "representative", "comment"]
        widgets = {
            "number": forms.TextInput(attrs={"class": "input", "placeholder": "например 12/2026"}),
            "period": forms.DateInput(attrs={"class": "input", "type": "date"}),
            "contractor_name": forms.TextInput(attrs={"class": "input"}),
            "contractor_inn": forms.TextInput(attrs={"class": "input"}),
            "representative": forms.Select(attrs={"class": "input"}),
            "comment": forms.Textarea(attrs={"class": "input", "rows": 3}),
        }
        labels = {"period": "Отчётный месяц (первое число)"}

    def __init__(self, *args, house=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["representative"].queryset = Person.objects.filter(
            house=house, role__in=DESK_ROLES
        ).order_by("full_name") if house else Person.objects.none()
        self.fields["representative"].required = False
        self.fields["period"].help_text = "Укажите первое число отчётного месяца"


ActItemFormSet = inlineformset_factory(
    Act, ActItem, fields=["order", "title", "unit", "quantity", "price"], extra=3, can_delete=True
)


class AgreementForm(forms.ModelForm):
    class Meta:
        model = Agreement
        fields = ["number", "signed_on", "protocol", "representative", "is_active", "text"]
        widgets = {
            "number": forms.TextInput(attrs={"class": "input"}),
            "signed_on": forms.DateInput(attrs={"class": "input", "type": "date"}),
            "protocol": forms.TextInput(attrs={"class": "input", "placeholder": "№ 1 от 01.09.2026"}),
            "representative": forms.Select(attrs={"class": "input"}),
            "text": forms.Textarea(attrs={"class": "input", "rows": 14}),
        }

    def __init__(self, *args, house=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["representative"].queryset = Person.objects.filter(
            house=house, role__in=DESK_ROLES
        ).order_by("full_name") if house else Person.objects.none()
        self.fields["representative"].required = False
