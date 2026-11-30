"""Формы собраний и повестки."""
from django import forms
from django.forms import inlineformset_factory

from .models import AgendaItem, Meeting


class MeetingForm(forms.ModelForm):
    class Meta:
        model = Meeting
        fields = ["title", "form", "initiator", "opens_at", "closes_at", "platform", "platform_name", "video_url", "video_note", "video_code", "decision_note"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "input"}),
            "form": forms.Select(attrs={"class": "input"}),
            "initiator": forms.TextInput(attrs={"class": "input", "placeholder": "Совет дома, собственник"}),
            "video_url": forms.URLInput(attrs={"class": "input", "placeholder": "https://..."}),
            "video_note": forms.TextInput(attrs={"class": "input", "placeholder": "Подключение в 19:00"}),
            "video_code": forms.TextInput(attrs={"class": "input", "placeholder": "Например 4821"}),
            "platform": forms.Select(attrs={"class": "input"}),
            "platform_name": forms.TextInput(attrs={"class": "input", "placeholder": "Контур.Толк, VK Звонки"}),
            "opens_at": forms.DateTimeInput(attrs={"class": "input", "type": "datetime-local"}),
            "closes_at": forms.DateTimeInput(attrs={"class": "input", "type": "datetime-local"}),
            "decision_note": forms.Textarea(attrs={"class": "input", "rows": 3}),
        }


AgendaFormSet = inlineformset_factory(
    Meeting, AgendaItem, fields=["order", "title", "description"], extra=3, can_delete=True,
    widgets={
        "order": forms.NumberInput(attrs={"class": "input input-small", "min": 1}),
        "title": forms.TextInput(attrs={"class": "input"}),
        "description": forms.Textarea(attrs={"class": "input", "rows": 2}),
    },
)
