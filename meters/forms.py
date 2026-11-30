from django import forms

from core.models import Premise

from .models import Meter


class MeterSubmitForm(forms.ModelForm):
    """Заявка жителя на прибор учёта: данные прибора и фото."""

    photo = forms.ImageField(
        label="Фото прибора",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "input", "accept": "image/*"}),
    )

    class Meta:
        model = Meter
        fields = [
            "premise",
            "kind",
            "serial",
            "model_name",
            "installed_on",
            "verified_on",
            "mpi_months",
            "location",
            "is_two_tariff",
        ]
        widgets = {
            "premise": forms.Select(attrs={"class": "input"}),
            "kind": forms.Select(attrs={"class": "input", "id": "id_kind"}),
            "serial": forms.TextInput(attrs={"class": "input", "placeholder": "Как в паспорте прибора"}),
            "model_name": forms.TextInput(attrs={"class": "input", "placeholder": "Например СГВ-15"}),
            "installed_on": forms.DateInput(attrs={"class": "input", "type": "date"}),
            "verified_on": forms.DateInput(attrs={"class": "input", "type": "date"}),
            "mpi_months": forms.NumberInput(attrs={"class": "input", "min": 1, "max": 240}),
            "location": forms.TextInput(attrs={"class": "input", "placeholder": "Кухня, санузел, щиток"}),
            "is_two_tariff": forms.CheckboxInput(attrs={"class": "checkbox", "id": "id_is_two_tariff"}),
        }
        labels = {
            "is_two_tariff": "Двухтарифный счётчик (Т1/Т2)",
        }
        help_texts = {
            "is_two_tariff": "Только для электроэнергии: показания подаются отдельно по дню и ночи.",
        }

    def __init__(self, person, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["premise"].queryset = Premise.objects.filter(ownerships__person=person).distinct()
        self.fields["premise"].label = "Помещение"
