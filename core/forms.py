from django import forms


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
