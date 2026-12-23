
from django import forms

from ..models import Notification
from .cash_registers import CashRegisterForm
from .categories import CategoryForm
from .churches import ChurchForm
from .fields import FieldForm
from .shepherds import ShepherdForm
from .transactions import TransactionForm
from .users import ChangePasswordForm, EmailAuthenticationForm, UserForm
from .widgets import CategoryCheckboxSelect, CheckboxTableWidget


class NotificationForm(forms.ModelForm):
    """Formulário para criação/edição de notificações"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Garantir que o campo date seja formatado corretamente para datetime-local
        if self.instance and self.instance.pk:
            # Se é uma edição, formatar a data para o formato HTML5
            if self.instance.date:
                # Converter para o formato YYYY-MM-DDTHH:MM
                formatted_date = self.instance.date.strftime('%Y-%m-%dT%H:%M')
                self.initial['date'] = formatted_date

        # Configurar o campo repeat_frequency para ser condicional
        self.fields['repeat_frequency'].widget.attrs.update({
            'class': 'form-control',
            'id': 'id_repeat_frequency'
        })

        # Adicionar JavaScript para mostrar/ocultar o campo de frequência
        self.fields['repeat'].widget.attrs.update({
            'class': 'form-check-input',
            'id': 'id_repeat',
            'onchange': 'toggleRepeatFrequency()'
        })

    class Meta:
        model = Notification
        fields = ['title', 'body', 'date', 'is_read', 'repeat', 'repeat_frequency']
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Digite o título da notificação'
            }),
            'body': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Digite a mensagem da notificação'
            }),
            'date': forms.DateTimeInput(attrs={
                'class': 'form-control',
                'type': 'datetime-local'
            }),
            'is_read': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'repeat': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
                'id': 'id_repeat'
            }),
            'repeat_frequency': forms.Select(attrs={
                'class': 'form-control',
                'id': 'id_repeat_frequency'
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        repeat = cleaned_data.get('repeat')
        repeat_frequency = cleaned_data.get('repeat_frequency')

        # Se repeat está marcado, repeat_frequency deve ser diferente de 'none'
        if repeat and repeat_frequency == 'none':
            raise forms.ValidationError({
                'repeat_frequency': 'Selecione uma frequência de repetição quando a opção '
                                    '"Repetir Notificação" estiver marcada.'
            })

        # Se repeat não está marcado, repeat_frequency deve ser 'none'
        if not repeat and repeat_frequency != 'none':
            cleaned_data['repeat_frequency'] = 'none'

        return cleaned_data


__all__ = [
    'CashRegisterForm',
    'CategoryCheckboxSelect',
    'CategoryForm',
    'ChangePasswordForm',
    'CheckboxTableWidget',
    'ChurchForm',
    'EmailAuthenticationForm',
    'FieldForm',
    'NotificationForm',
    'ShepherdForm',
    'TransactionForm',
    'UserForm',
]
