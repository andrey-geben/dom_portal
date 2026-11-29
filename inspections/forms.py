from django import forms

from .models import Defect


class DefectForm(forms.ModelForm):
    class Meta:
        model = Defect
        fields = ["element", "severity", "title", "description"]
        widgets = {
            "element": forms.Select(attrs={"class": "input"}),
            "severity": forms.Select(attrs={"class": "input"}),
            "title": forms.TextInput(attrs={"class": "input", "placeholder": "Коротко: что выявлено"}),
            "description": forms.Textarea(
                attrs={"class": "input input-area", "rows": 3, "placeholder": "Где именно и насколько серьёзно"}
            ),
        }
