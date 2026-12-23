from django import forms

from ..models import Category


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'is_pix', 'mandatory_proof']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'is_pix': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'mandatory_proof': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
