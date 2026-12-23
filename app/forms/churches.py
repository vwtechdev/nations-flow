from django import forms

from ..models import Church


class ChurchForm(forms.ModelForm):
    class Meta:
        model = Church
        fields = ['name', 'address', 'shepherd', 'field', 'contract']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'address': forms.TextInput(attrs={'class': 'form-control'}),
        }
