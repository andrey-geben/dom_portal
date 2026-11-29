from django import forms

from .models import House, Person, Premise, RegistrationRequest, normalize_phone


class PhoneLoginForm(forms.Form):
    phone = forms.CharField(
        label="Телефон",
        max_length=20,
        widget=forms.TextInput(
            attrs={
                "placeholder": "+7 900 000-00-00",
                "autofocus": True,
                "inputmode": "tel",
                "class": "input",
            }
        ),
    )


class RegistrationForm(forms.ModelForm):
    consent = forms.BooleanField(
        label="Согласен на обработку персональных данных",
        required=True,
        error_messages={"required": "Без согласия на обработку данных заявку принять нельзя."},
    )

    class Meta:
        model = RegistrationRequest
        fields = ["full_name", "phone", "email", "premise_number", "comment"]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "input", "placeholder": "Иванов Иван Иванович"}),
            "phone": forms.TextInput(attrs={"class": "input", "placeholder": "+7 900 000-00-00", "inputmode": "tel"}),
            "email": forms.EmailInput(attrs={"class": "input", "placeholder": "mail@example.ru"}),
            "premise_number": forms.TextInput(attrs={"class": "input", "placeholder": "42"}),
            "comment": forms.TextInput(attrs={"class": "input", "placeholder": "Необязательно"}),
        }

    def clean_phone(self):
        value = self.cleaned_data["phone"]
        normalized = normalize_phone(value)
        if len(normalized) != 12:
            raise forms.ValidationError("Укажите телефон в формате +7 900 000-00-00.")

        if Person.objects.filter(phone_normalized=normalized, user__isnull=False).exists():
            raise forms.ValidationError("Этот номер уже зарегистрирован — войдите по телефону.")

        if RegistrationRequest.objects.filter(
            phone_normalized=normalized, status=RegistrationRequest.Status.PENDING
        ).exists():
            raise forms.ValidationError("Заявка с этим номером уже на рассмотрении.")

        return value

    def clean_premise_number(self):
        number = (self.cleaned_data["premise_number"] or "").strip()
        house = House.objects.first()
        if not house or not Premise.objects.filter(house=house, number=number).exists():
            raise forms.ValidationError("Квартира с таким номером в доме не найдена.")
        return number

