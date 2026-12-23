import re

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django_recaptcha.fields import ReCaptchaField
from django_recaptcha.widgets import ReCaptchaV3

from ..models import User
from .widgets import CheckboxTableWidget


class UserForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'role', 'fields']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-control'}),
            'fields': CheckboxTableWidget(),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Tornar campos obrigatórios
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
        self.fields['email'].required = True
        self.fields['role'].required = True

        # Adicionar asterisco para campos obrigatórios
        self.fields['first_name'].label = 'Nome *'
        self.fields['last_name'].label = 'Sobrenome *'
        self.fields['email'].label = 'Email *'
        self.fields['role'].label = 'Função *'

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            # Verificar se o email já existe (exceto para o usuário atual em edição)
            existing_user = User.objects.filter(email=email).exclude(
                pk=self.instance.pk if self.instance.pk else None)
            if existing_user.exists():
                raise ValidationError('Este email já está em uso por outro usuário.')
        return email

    def clean(self):
        cleaned_data = super().clean()

        # Se for um novo usuário, gerar username automaticamente
        if not self.instance.pk:
            first_name = cleaned_data.get('first_name', '')
            last_name = cleaned_data.get('last_name', '')

            if first_name and last_name:
                # Gera o username baseado no primeiro nome + último nome (lowercase, sem espaços)
                base_username = f"{first_name.lower()}{last_name.lower()}".replace(' ', '')

                # Verificar se o username já existe e gerar um único
                username = base_username
                counter = 1

                while User.objects.filter(username=username).exists():
                    username = f"{base_username}{counter}"
                    counter += 1

                cleaned_data['username'] = username

        # Usuários não-admin precisam de pelo menos um campo associado
        role = cleaned_data.get('role')
        fields = cleaned_data.get('fields') or []
        if role and role != 'admin' and not fields:
            self.add_error(
                'fields',
                'Usuários que não são administradores devem ter pelo menos um campo associado.'
            )

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)

        # Capturar os campos selecionados antes de salvar (apenas se existir)
        selected_fields = self.cleaned_data.get(
            'fields', []) if 'fields' in self.cleaned_data else []

        # Define a senha padrão apenas para novos usuários
        if not user.pk:
            user.password = make_password(settings.DEFAULT_USER_PASSWORD)
            user.password_changed = False  # Força troca de senha no primeiro login

            # Garantir que o username seja definido para novos usuários
            if not user.username and 'username' in self.cleaned_data:
                user.username = self.cleaned_data['username']

        if commit:
            # Salvar o usuário primeiro para obter o ID
            user.save()

            # Aplicar campos apenas se existirem (edição)
            if selected_fields:
                user.fields.set(selected_fields)
            elif 'fields' in self.cleaned_data:
                # Se o campo fields foi enviado mas está vazio, limpar
                user.fields.clear()
        else:
            # Se não estiver commitando, armazenar os campos para uso posterior
            if selected_fields:
                user._selected_fields = selected_fields

        return user

    def save_m2m(self):
        """Salva os campos many-to-many após o usuário ser salvo"""
        super().save_m2m()

        # Aplicar campos selecionados se existirem
        if hasattr(self.instance, '_selected_fields'):
            selected_fields = self.instance._selected_fields
            if selected_fields:
                self.instance.fields.set(selected_fields)
            else:
                self.instance.fields.clear()
            # Limpar o atributo temporário
            delattr(self.instance, '_selected_fields')


class ChangePasswordForm(forms.Form):
    new_password1 = forms.CharField(
        label="Nova senha",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        strip=False,
        min_length=8,
        help_text="A senha deve ter pelo menos 8 caracteres, incluindo letras "
                  "maiúsculas, minúsculas, números e símbolos."
    )
    new_password2 = forms.CharField(
        label="Confirme a nova senha",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        strip=False,
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_new_password1(self):
        password = self.cleaned_data.get('new_password1')
        if password:
            # Verificar se a senha não é muito simples
            weak_passwords = [
                '123', '123456', 'password', 'senha', 'admin', 'user', 'teste', 'test'
            ]
            if password.lower() in weak_passwords:
                raise ValidationError("Esta senha é muito simples. Escolha uma senha mais segura.")

            # Verificar se a senha não é a senha padrão
            if password == settings.DEFAULT_USER_PASSWORD:
                raise ValidationError("Não é possível usar a senha padrão. Escolha uma nova senha.")

            # Verificar se a senha não contém apenas números
            if password.isdigit():
                raise ValidationError("A senha não pode conter apenas números.")

            # Verificar se a senha não contém apenas letras
            if password.isalpha():
                raise ValidationError("A senha deve conter pelo menos um número.")

            # Verificar se a senha tem pelo menos 8 caracteres
            if len(password) < 8:
                raise ValidationError("A senha deve ter pelo menos 8 caracteres.")

            # Verificar se a senha contém pelo menos uma letra maiúscula
            if not re.search(r'[A-Z]', password):
                raise ValidationError("A senha deve conter pelo menos uma letra maiúscula.")

            # Verificar se a senha contém pelo menos uma letra minúscula
            if not re.search(r'[a-z]', password):
                raise ValidationError("A senha deve conter pelo menos uma letra minúscula.")

            # Verificar se a senha contém pelo menos um número
            if not re.search(r'\d', password):
                raise ValidationError("A senha deve conter pelo menos um número.")

            # Verificar se a senha contém pelo menos um símbolo
            if not re.search(r'[!@#$%^&*(),.?":{}|<>]', password):
                raise ValidationError(
                    "A senha deve conter pelo menos um símbolo (!@#$%^&*(),.?\":{}|<>).")

        return password

    def clean_new_password2(self):
        password1 = self.cleaned_data.get('new_password1')
        password2 = self.cleaned_data.get('new_password2')
        if password1 and password2:
            if password1 != password2:
                raise forms.ValidationError("As senhas não coincidem.")
        return password2

    def save(self, commit=True):
        password = self.cleaned_data["new_password1"]
        self.user.set_password(password)
        self.user.password_changed = True
        if commit:
            self.user.save(update_fields=['password', 'password_changed'])
        return self.user


class EmailAuthenticationForm(AuthenticationForm):
    """Formulário de autenticação usando email em vez de username"""
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'Digite seu email'
        })
    )
    password = forms.CharField(
        label="Senha",
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Digite sua senha'
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Usar email como campo de autenticação
        self.fields['username'].label = 'Email'
        self.fields['username'].widget.attrs['placeholder'] = 'Digite seu email'

        # reCAPTCHA apenas em produção (DEBUG=False)
        if not settings.DEBUG:
            # action='login' é obrigatório: sem ela o Google retorna action vazia
            # e o django-recaptcha 4.1.0 falha com "mismatched action".
            self.fields['captcha'] = ReCaptchaField(widget=ReCaptchaV3(action='login'))

    def clean_username(self):
        email = self.cleaned_data.get('username')
        # Não revelar se o email existe (prevenção de enumeração de usuários)
        return email
