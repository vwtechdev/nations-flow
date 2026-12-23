from django import forms

from ..models import Shepherd


class ShepherdForm(forms.ModelForm):
    """Formulário para criação/edição de pastores"""

    class Meta:
        model = Shepherd
        fields = ['name', 'contract']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
        }
