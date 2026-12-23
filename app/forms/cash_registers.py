from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from ..models import CashRegister, Category
from .widgets import CategoryCheckboxSelect


class CashRegisterForm(forms.ModelForm):
    class Meta:
        model = CashRegister
        fields = ['name', 'start_date', 'end_date', 'categories']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': ' '}),
            'start_date': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date', 'class': 'form-control', 'placeholder': ' '},
            ),
            'end_date': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date', 'class': 'form-control', 'placeholder': ' '},
            ),
            'categories': CategoryCheckboxSelect(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categories = Category.objects.all()
        if self.instance.pk:
            categories = categories.filter(
                Q(is_active=True) | Q(pk__in=self.instance.categories.values('pk'))
            )
        else:
            categories = categories.filter(is_active=True)
        self.fields['categories'].queryset = categories.distinct().order_by('name')
        self.fields['name'].label = 'Nome do Caixa *'
        self.fields['start_date'].label = 'Início do Funcionamento'
        self.fields['end_date'].label = 'Fim do Funcionamento'
        self.fields['categories'].label = 'Categorias *'

    def clean_name(self):
        name = self.cleaned_data.get('name')
        if name:
            existing = CashRegister.objects.filter(name__iexact=name)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                raise ValidationError('Já existe um caixa com este nome.')
        return name

    def clean_categories(self):
        categories = self.cleaned_data.get('categories')
        if not categories:
            raise ValidationError('Selecione pelo menos uma categoria.')
        return categories
