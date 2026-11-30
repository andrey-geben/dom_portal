"""Формы реестра ключей."""
from django import forms

from .models import Key, KeyIssue, StoragePlace


class KeyForm(forms.ModelForm):
    class Meta:
        model = Key
        fields = ["code", "title", "kind", "copies", "storage_place", "responsible", "status", "comment"]
        widgets = {
            "code": forms.TextInput(attrs={"class": "input", "placeholder": "К-01"}),
            "title": forms.TextInput(attrs={"class": "input", "placeholder": "Подъезд 1, входная дверь"}),
            "kind": forms.Select(attrs={"class": "input"}),
            "copies": forms.NumberInput(attrs={"class": "input", "min": 1, "max": 99}),
            "storage_place": forms.Select(attrs={"class": "input"}),
            "responsible": forms.Select(attrs={"class": "input"}),
            "status": forms.Select(attrs={"class": "input"}),
            "comment": forms.TextInput(attrs={"class": "input"}),
        }

    def __init__(self, *args, house=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["storage_place"].queryset = StoragePlace.objects.filter(house=house) if house else StoragePlace.objects.none()
        from core.models import Person

        self.fields["responsible"].queryset = Person.objects.filter(is_active=True).order_by("full_name")


class StorageForm(forms.ModelForm):
    class Meta:
        model = StoragePlace
        fields = ["name", "location", "responsible", "is_locked", "notes"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input", "placeholder": "Сейф в офисе ТСЖ"}),
            "location": forms.TextInput(attrs={"class": "input", "placeholder": "ул. Садовая, 52, кв. 1"}),
            "responsible": forms.Select(attrs={"class": "input"}),
            "notes": forms.TextInput(attrs={"class": "input"}),
        }


class IssueForm(forms.ModelForm):
    class Meta:
        model = KeyIssue
        fields = ["issued_to", "person", "organization", "purpose", "planned_return_at", "comment"]
        widgets = {
            "issued_to": forms.TextInput(attrs={"class": "input", "placeholder": "Иванов Иван Иванович"}),
            "person": forms.Select(attrs={"class": "input"}),
            "organization": forms.TextInput(attrs={"class": "input", "placeholder": "Подрядчик, УК"}),
            "purpose": forms.TextInput(attrs={"class": "input", "placeholder": "Осмотр кровли"}),
            "planned_return_at": forms.DateTimeInput(attrs={"class": "input", "type": "datetime-local"}),
            "comment": forms.TextInput(attrs={"class": "input"}),
        }
