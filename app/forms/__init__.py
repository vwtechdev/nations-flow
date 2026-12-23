from datetime import date

from django import forms

from ..models import Church, Field, Notification, Transaction
from .cash_registers import CashRegisterForm
from .categories import CategoryForm
from .churches import ChurchForm
from .fields import FieldForm
from .shepherds import ShepherdForm
from .users import ChangePasswordForm, EmailAuthenticationForm, UserForm
from .widgets import CategoryCheckboxSelect, CheckboxTableWidget


class TransactionForm(forms.ModelForm):
    # Campo para seleção do campo (não é salvo no modelo Transaction)
    field = forms.ModelChoiceField(
        queryset=Field.objects.all(),
        empty_label="Selecione um campo",
        required=False,
        widget=forms.Select(attrs={'class': 'form-control', 'placeholder': ' '}),
        label="Campo"
    )

    # Campo para criar lembrete (não é salvo no modelo Transaction)
    create_reminder = forms.BooleanField(
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={
            'class': 'form-check-input',
            'id': 'create_reminder'
        }),
        label="Criar Lembrete",
        help_text="Marque esta opção para criar uma notificação de lembrete para esta transação"
    )

    class Meta:
        model = Transaction
        fields = ['type', 'desc', 'category', 'value', 'date', 'church', 'proof']
        widgets = {
            'type': forms.Select(attrs={'class': 'form-control', 'placeholder': ' '}),
            'desc': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': ' '}),
            'category': forms.Select(attrs={'class': 'form-control', 'placeholder': ' '}),
            'value': forms.NumberInput(attrs={
                'class': 'form-control', 'step': '0.01', 'min': '0.01', 'placeholder': ' '
            }),
            'date': forms.DateInput(attrs={
                'class': 'form-control', 'type': 'date', 'placeholder': ' '
            }),
            'church': forms.Select(attrs={'class': 'form-control', 'placeholder': ' '}),
            'proof': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.jpg,.jpeg,.png',
                'aria-describedby': 'proofHelp',
                'data-toggle': 'tooltip',
                'title': 'Selecione um arquivo para substituir o comprovante atual'
            }),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Configurar o campo de seleção de campo baseado no usuário
        if user:
            if user.is_treasurer():
                # Tesoureiros só podem ver seus campos
                if user.fields.exists():
                    self.fields['field'].queryset = user.fields.all()
                    # Configurar o campo inicial se for edição
                    if self.instance and self.instance.pk and self.instance.church:
                        self.fields['field'].initial = self.instance.church.field
                else:
                    self.fields['field'].queryset = Field.objects.none()

                # Remover o campo "Criar Lembrete" para tesoureiros
                if 'create_reminder' in self.fields:
                    del self.fields['create_reminder']
            else:
                # Administradores podem ver todos os campos
                self.fields['field'].queryset = Field.objects.all()
                # Configurar o campo inicial se for edição
                if self.instance and self.instance.pk and self.instance.church:
                    self.fields['field'].initial = self.instance.church.field

        # Configurar o campo church baseado no campo selecionado
        # Primeiro verificar se há dados no formulário (POST)
        if hasattr(self, 'data') and self.data:
            field_id = self.data.get('field')
            if field_id:
                try:
                    selected_field = Field.objects.get(id=field_id)
                    self.fields['church'].queryset = Church.objects.filter(field=selected_field)
                except Field.DoesNotExist:
                    self.fields['church'].queryset = Church.objects.none()
            else:
                self.fields['church'].queryset = Church.objects.none()
        # Se não há dados, verificar initial (para edição)
        elif self.instance and self.instance.pk and self.instance.church:
            # Para edição, configurar o campo church com as igrejas do campo da transação
            selected_field = self.instance.church.field
            self.fields['church'].queryset = Church.objects.filter(field=selected_field)
        else:
            # Inicialmente, church está desabilitado até que um campo seja selecionado
            self.fields['church'].queryset = Church.objects.none()

        # Garantir que o campo date use o formato correto
        if 'date' in self.fields:
            self.fields['date'].input_formats = ['%Y-%m-%d']

            # Definir data máxima como hoje (apenas para novas transações)
            if not self.instance or not self.instance.pk:
                # Para novas transações, limitar a data máxima ao dia atual
                today = date.today().strftime('%Y-%m-%d')
                self.fields['date'].widget.attrs['max'] = today

            # Se há uma instância (edição), formatar a data corretamente
            if self.instance and self.instance.pk and self.instance.date:
                # Formatar a data para o formato YYYY-MM-DD esperado pelo input type="date"
                formatted_date = self.instance.date.strftime('%Y-%m-%d')
                self.initial['date'] = formatted_date

        # Configurar o campo proof para mostrar o arquivo atual
        if 'proof' in self.fields and self.instance and self.instance.pk:
            # Adicionar informações sobre o arquivo atual
            if self.instance.proof:
                # O campo proof já tem o arquivo atual, mas vamos garantir que seja exibido
                self.fields['proof'].help_text = (
                    f"Arquivo atual: {self.instance.proof.name} "
                    f"(Tamanho: {self.instance.proof.size} bytes)"
                )
                # Garantir que o campo não seja obrigatório se já há um arquivo
                self.fields['proof'].required = False
                # Adicionar atributos para melhorar a experiência do usuário
                self.fields['proof'].widget.attrs.update({
                    'data-current-file': self.instance.proof.name,
                    'data-current-url': self.instance.proof.url if self.instance.proof else '',
                    'placeholder': f'Arquivo atual: {self.instance.proof.name}',
                })
                # Adicionar texto explicativo no widget
                self.fields['proof'].widget.attrs['title'] = (
                    f'Arquivo atual: {self.instance.proof.name}. '
                    'Selecione um novo arquivo para substituir.'
                )

                # Garantir que o campo seja exibido corretamente
                self.fields['proof'].widget.attrs['style'] = 'border: 2px solid #28a745;'
                self.fields['proof'].widget.attrs['class'] = 'form-control border-success'

    def clean_value(self):
        value = self.cleaned_data.get('value')
        if value and value <= 0:
            raise forms.ValidationError("O valor deve ser maior que zero.")
        return value

    def clean_date(self):
        date_value = self.cleaned_data.get('date')
        if date_value:
            # Validar que a data não seja maior que a data atual (apenas para novas transações)
            if not self.instance or not self.instance.pk:
                today = date.today()
                if date_value > today:
                    raise forms.ValidationError("A data não pode ser maior que a data atual.")
        return date_value

    def clean_proof(self):
        proof = self.cleaned_data.get('proof')
        if proof:
            # Limitar tamanho do arquivo para 1MB
            max_size = 1 * 1024 * 1024  # 1MB em bytes
            if proof.size > max_size:
                raise forms.ValidationError(
                    f"O arquivo é muito grande. Tamanho máximo permitido: 1MB. "
                    f"Seu arquivo tem {proof.size / (1024*1024):.1f}MB."
                )

            # Validar tipos de arquivo permitidos
            allowed_extensions = ['.pdf', '.jpg', '.jpeg', '.png']
            file_extension = proof.name.lower().split('.')[-1] if '.' in proof.name else ''
            if f'.{file_extension}' not in allowed_extensions:
                raise forms.ValidationError(
                    'Tipo de arquivo não permitido. Formatos aceitos: '
                    f"{', '.join(allowed_extensions)}"
                )

        return proof

    def clean(self):
        cleaned_data = super().clean()
        field = cleaned_data.get('field')
        church = cleaned_data.get('church')
        category = cleaned_data.get('category')
        proof = cleaned_data.get('proof')

        # Validar que um campo foi selecionado
        if not field:
            raise forms.ValidationError(
                "É necessário selecionar um campo antes de selecionar a igreja.")

        # Validar que a igreja foi selecionada
        if not church:
            raise forms.ValidationError("É necessário selecionar uma igreja.")

        # Validar que a igreja pertence ao campo selecionado
        if church and field and church.field != field:
            raise forms.ValidationError("A igreja selecionada não pertence ao campo selecionado.")

        # Validar comprovante apenas se for uma nova transação ou se um novo arquivo foi enviado
        if not self.instance or not self.instance.pk:
            # Nova transação - validar se comprovante é obrigatório
            if category and category.mandatory_proof and not proof:
                raise forms.ValidationError({
                    'proof': 'Esta categoria requer anexo de comprovante obrigatório.'
                })
        else:
            # Edição de transação existente
            if category and category.mandatory_proof:
                # Se a categoria requer comprovante, verificar se há um arquivo atual ou novo
                current_proof = self.instance.proof

                # Verificar se o comprovante foi "limpo" (campo vazio mas havia arquivo antes)
                # Isso pode acontecer quando o usuário usa o botão "Limpar" no frontend
                if not current_proof and not proof:
                    raise forms.ValidationError({
                        'proof': 'Esta categoria requer anexo de comprovante obrigatório.'
                    })

                # Verificar se há um arquivo atual mas o campo proof está vazio (indicando limpeza)
                # Para isso, precisamos verificar se o campo proof foi enviado mas está vazio
                if current_proof and not proof and hasattr(self, 'data') and self.data:
                    # Se há dados POST e o campo proof está vazio, pode indicar que foi limpo
                    proof_field_value = self.data.get('proof')
                    if proof_field_value == '' or proof_field_value is None:
                        raise forms.ValidationError({
                            'proof': 'Esta categoria requer anexo de comprovante '
                                     'obrigatório. Não é possível remover o comprovante.'
                        })

        return cleaned_data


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
