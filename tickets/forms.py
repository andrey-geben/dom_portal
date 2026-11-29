from django import forms

from core.models import Premise

from .models import Ticket


class TicketForm(forms.ModelForm):
    """Заявка от жителя: помещение, категория, тема, описание и фото."""

    photo = forms.ImageField(
        label="Фото (необязательно)",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "input", "accept": "image/*"}),
    )

    class Meta:
        model = Ticket
        fields = ["premise", "category", "title", "description"]
        widgets = {
            "premise": forms.Select(attrs={"class": "input"}),
            "category": forms.Select(attrs={"class": "input"}),
            "title": forms.TextInput(
                attrs={"class": "input", "placeholder": "Коротко: что случилось", "maxlength": 150}
            ),
            "description": forms.Textarea(
                attrs={"class": "input input-area", "rows": 4, "placeholder": "Где именно, как давно, что уже делали"}
            ),
        }

    def __init__(self, *args, person=None, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = Premise.objects.none()
        if person is not None:
            queryset = Premise.objects.filter(ownerships__person=person).distinct().order_by("number")

        self.fields["premise"].queryset = queryset
        self.fields["premise"].label = "Помещение"
        self.fields["premise"].empty_label = "Выберите квартиру"
        self.fields["premise"].help_text = ""

        if queryset.count() == 1:
            self.fields["premise"].initial = queryset.first()

    def clean_premise(self):
        premise = self.cleaned_data["premise"]
        allowed = self.fields["premise"].queryset
        if not allowed.filter(pk=premise.pk).exists():
            raise forms.ValidationError("Это помещение не закреплено за вами.")
        return premise
