from django import forms

from infra.models import TreatmentSpace


class TreatmentSpaceForm(forms.ModelForm):
    class Meta:
        model = TreatmentSpace
        fields = ["name", "location"]
        labels = {"name": "Room name", "location": "Location (optional)"}
