import os
from datetime import datetime, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import pre_delete, pre_save
from django.dispatch import receiver
from django.utils.text import slugify

from core.models import BaseModel


def transaction_proof_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    user = slugify(instance.user.get_full_name() or instance.user.username)[:60]
    return (
        f"proofs/{instance.date:%Y/%m/%d}/{user}_transacao_"
        f"{instance.date:%d_%m_%Y}_{datetime.now():%H_%M_%S}{ext}"
    )


def church_contract_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    name = slugify(instance.name)[:50]
    return (
        f"churches/{datetime.now():%Y/%m/%d}/{name}_igreja_"
        f"{datetime.now():%d_%m_%Y_%H_%M_%S}{ext}"
    )


def shepherd_contract_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    name = slugify(instance.name)[:50]
    return (
        f"shepherds/{datetime.now():%Y/%m/%d}/{name}_pastor_"
        f"{datetime.now():%d_%m_%Y_%H_%M_%S}{ext}"
    )


class Field(BaseModel):
    name = models.CharField(max_length=200, verbose_name="Nome do Campo")

    class Meta(BaseModel.Meta):
        verbose_name = "Campo"
        verbose_name_plural = "Campos"
        ordering = ['-updated_at', 'name']

    def __str__(self):
        return self.name


class Shepherd(BaseModel):
    name = models.CharField(max_length=200, verbose_name="Nome do Pastor")
    contract = models.FileField(
        upload_to=shepherd_contract_path,
        blank=True,
        null=True,
        verbose_name="Contrato do Pastor"
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Pastor"
        verbose_name_plural = "Pastores"
        ordering = ['-updated_at', 'name']

    def __str__(self):
        return self.name


class Church(BaseModel):
    name = models.CharField(max_length=200, verbose_name="Nome da Igreja")
    address = models.CharField(max_length=300, blank=True, null=True, verbose_name="Endereço")
    shepherd = models.ForeignKey(Shepherd, on_delete=models.CASCADE,
                                 verbose_name="Pastor Responsável")
    field = models.ForeignKey(Field, on_delete=models.CASCADE, verbose_name="Campo")
    contract = models.FileField(
        upload_to=church_contract_path,
        blank=True,
        null=True,
        verbose_name="Contrato da Igreja"
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Igreja"
        verbose_name_plural = "Igrejas"
        ordering = ['-updated_at', 'name']

    def __str__(self):
        return self.name


class User(AbstractUser):
    ROLE_CHOICES = [
        ('admin', 'Administrador'),
        ('treasurer', 'Tesoureiro'),
        ('supervisor', 'Supervisor'),
    ]

    role = models.CharField(max_length=20, choices=ROLE_CHOICES,
                            default='treasurer', verbose_name="Função")
    fields = models.ManyToManyField(Field, blank=True, verbose_name="Campos")
    is_owner = models.BooleanField(default=False, verbose_name="Administrador Principal")
    password_changed = models.BooleanField(default=False, verbose_name="Senha Alterada")

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'first_name', 'last_name']

    email = models.EmailField(unique=True, verbose_name="Email")

    class Meta:
        verbose_name = "Usuário"
        verbose_name_plural = "Usuários"
        ordering = ['-date_joined', 'first_name', 'last_name']

    def __str__(self):
        return f"{self.get_full_name()} ({self.get_role_display()})"

    def is_admin(self):
        return self.role == 'admin'

    def is_treasurer(self):
        return self.role == 'treasurer'

    def is_supervisor(self):
        return self.role == 'supervisor'

    def get_fields(self):
        return self.fields.all()

    def has_field(self, field):
        return self.fields.filter(id=field.id).exists()


class Category(BaseModel):
    name = models.CharField(max_length=100, verbose_name="Nome da Categoria")
    mandatory_proof = models.BooleanField(
        default=True, verbose_name="Anexo de Comprovante Obrigatório")
    is_pix = models.BooleanField(default=False, verbose_name="Categoria PIX")

    class Meta(BaseModel.Meta):
        verbose_name = "Categoria"
        verbose_name_plural = "Categorias"
        ordering = ['-updated_at', 'name']

    def __str__(self):
        return self.name


class CashRegister(BaseModel):
    name = models.CharField(max_length=100, unique=True, verbose_name="Nome do Caixa")
    start_date = models.DateField(
        blank=True,
        null=True,
        verbose_name="Início do Funcionamento",
        help_text="Deixe em branco para o caixa funcionar sem data de início.",
    )
    end_date = models.DateField(
        blank=True,
        null=True,
        verbose_name="Fim do Funcionamento",
        help_text="Deixe em branco para o caixa funcionar sem data de fim.",
    )
    categories = models.ManyToManyField(
        Category,
        related_name='cash_registers',
        verbose_name="Categorias",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Caixa"
        verbose_name_plural = "Caixas"
        ordering = ['-is_active', 'created_at', 'id']

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({
                'end_date': 'A data final não pode ser anterior à data inicial.'
            })

    def is_visible_in_period(self, date_from=None, date_to=None):
        """Indica se o caixa está dentro do período filtrado (interseção)."""
        if date_to is not None and self.start_date is not None and self.start_date > date_to:
            return False
        if date_from is not None and self.end_date is not None and self.end_date < date_from:
            return False
        return True


class Transaction(BaseModel):
    TYPE_CHOICES = [
        ('income', 'Entrada'),
        ('expense', 'Saída'),
    ]

    type = models.CharField(max_length=10, choices=TYPE_CHOICES, verbose_name="Tipo")
    desc = models.TextField(blank=True, null=True, verbose_name="Descrição")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, verbose_name="Categoria")
    value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name="Valor (R$)"
    )
    date = models.DateField(verbose_name="Data")
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="Usuário")
    church = models.ForeignKey(Church, on_delete=models.CASCADE, verbose_name="Igreja")
    proof = models.FileField(
        upload_to=transaction_proof_path,
        blank=True,
        null=True,
        verbose_name="Comprovante"
    )
    is_checked = models.BooleanField(default=False, verbose_name="Conferido")

    class Meta(BaseModel.Meta):
        verbose_name = "Transação"
        verbose_name_plural = "Transações"
        ordering = ['-updated_at', '-date', '-created_at']

    def __str__(self):
        return f"{self.get_type_display()} - {self.category.name} - R$ {self.value}"

    def get_formatted_value(self):
        return f"R$ {self.value:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')

    def clean(self):
        from django.core.exceptions import ValidationError
        super().clean()
        if self.category and self.category.mandatory_proof and not self.proof:
            raise ValidationError({
                'proof': 'Esta categoria requer anexo de comprovante obrigatório.'
            })


class AccessLog(BaseModel):
    ACTION_CHOICES = [
        ('login', 'Login'),
        ('logout', 'Logout'),
        ('create', 'Criação'),
        ('update', 'Edição'),
        ('delete', 'Exclusão'),
    ]

    created_at = models.DateTimeField(
        auto_now_add=True, verbose_name="Data e Hora", db_column='timestamp')
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="Usuário")
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, verbose_name="Ação")
    content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    object_id = models.PositiveIntegerField(null=True, blank=True)
    content_object = GenericForeignKey('content_type', 'object_id')
    description = models.TextField(blank=True, verbose_name="Descrição")

    class Meta(BaseModel.Meta):
        verbose_name = "Log de Auditoria"
        verbose_name_plural = "Logs de Auditoria"
        ordering = ['-created_at']

    def __str__(self):
        created_at = self.created_at.strftime('%d/%m/%Y %H:%M:%S')
        return f"{self.user.get_full_name()} - {self.get_action_display()} - {created_at}"

    def save(self, *args, **kwargs):
        if self.user and (
            self.user.is_superuser or self.user.email == settings.SYSTEM_HIDDEN_EMAIL
        ):
            return
        super().save(*args, **kwargs)


def log_action(user, action, obj=None, description='', request=None):
    if user and (user.is_superuser or user.email == settings.SYSTEM_HIDDEN_EMAIL):
        return
    kwargs = {
        'user': user,
        'action': action,
        'description': description,
    }
    if obj:
        kwargs['content_object'] = obj
        if not description:
            kwargs['description'] = f'{action} em {obj._meta.verbose_name}'
    try:
        AccessLog.objects.create(**kwargs)
    except Exception:
        pass


class Notification(BaseModel):
    REPEAT_CHOICES = [
        ('none', 'Não repetir'),
        ('daily', 'Diariamente'),
        ('weekly', 'Semanalmente'),
        ('monthly', 'Mensalmente'),
        ('annually', 'Anualmente'),
    ]

    title = models.CharField(max_length=200, verbose_name="Título")
    body = models.TextField(verbose_name="Mensagem")
    date = models.DateTimeField(verbose_name="Data e Hora")
    is_read = models.BooleanField(default=False, verbose_name="Lida")
    repeat_frequency = models.CharField(
        max_length=10,
        choices=REPEAT_CHOICES,
        default='none',
        verbose_name="Frequência de Repetição"
    )
    repeat = models.BooleanField(default=True, verbose_name="Repetir Notificação")

    class Meta(BaseModel.Meta):
        verbose_name = "Notificação"
        verbose_name_plural = "Notificações"
        ordering = ['-created_at', '-date']

    def __str__(self):
        status = "Lida" if self.is_read else "Não lida"
        repeat_info = f" ({self.get_repeat_frequency_display()})" if self.repeat else ""
        return f"{self.title} - {self.date.strftime('%d/%m/%Y %H:%M')} ({status}){repeat_info}"

    def schedule_next(self):
        if self.repeat_frequency == 'daily':
            self.date += timedelta(days=1)
        elif self.repeat_frequency == 'weekly':
            self.date += timedelta(weeks=1)
        elif self.repeat_frequency == 'monthly':
            self.date += relativedelta(months=1)
        elif self.repeat_frequency == 'annually':
            self.date += relativedelta(years=1)
        else:
            self.repeat = False

        self.is_read = False
        self.save()


class ShepherdHistory(BaseModel):
    church = models.ForeignKey(Church, on_delete=models.CASCADE, verbose_name="Igreja")
    shepherd = models.ForeignKey(Shepherd, on_delete=models.CASCADE, verbose_name="Pastor")
    start_date = models.DateField(verbose_name="Data Início")
    end_date = models.DateField(null=True, blank=True, verbose_name="Data Fim")

    class Meta(BaseModel.Meta):
        verbose_name = "Histórico de Pastor"
        verbose_name_plural = "Histórico de Pastores"
        ordering = ['-start_date']

    def __str__(self):
        end = self.end_date.strftime('%d/%m/%Y') if self.end_date else 'Atual'
        return (
            f"{self.shepherd.name} → {self.church.name} "
            f"({self.start_date.strftime('%d/%m/%Y')} - {end})"
        )


@receiver(pre_delete, sender=Transaction)
def delete_transaction_proof(sender, instance, **kwargs):
    if instance.proof:
        instance.proof.delete(save=False)


def _delete_old_file_field(instance, field_name):
    """Remove o arquivo antigo do storage quando um FileField é substituído no update."""
    if not instance.pk:
        return
    try:
        old = instance.__class__.objects.get(pk=instance.pk)
    except instance.__class__.DoesNotExist:
        return
    old_file = getattr(old, field_name)
    new_file = getattr(instance, field_name)
    if old_file and old_file != new_file:
        old_file.delete(save=False)


@receiver(pre_save, sender=Transaction)
def delete_old_transaction_proof(sender, instance, **kwargs):
    _delete_old_file_field(instance, 'proof')


@receiver(pre_save, sender=Church)
def delete_old_church_contract(sender, instance, **kwargs):
    _delete_old_file_field(instance, 'contract')


@receiver(pre_save, sender=Shepherd)
def delete_old_shepherd_contract(sender, instance, **kwargs):
    _delete_old_file_field(instance, 'contract')
