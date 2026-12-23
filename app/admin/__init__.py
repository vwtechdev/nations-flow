from django.contrib import admin

from ..models import AccessLog, Notification
from .cash_register import CashRegisterAdmin
from .category import CategoryAdmin
from .church import ChurchAdmin
from .field import FieldAdmin
from .shepherd import ShepherdAdmin
from .transaction import TransactionAdmin, TransactionAdminForm
from .user import CustomUserAdmin


@admin.register(AccessLog)
class AccessLogAdmin(admin.ModelAdmin):
    list_display = ['user', 'action', 'description', 'created_at']
    list_filter = ['action', 'created_at', 'user__role']
    search_fields = ['user__first_name', 'user__last_name', 'user__email', 'description']
    date_hierarchy = 'created_at'
    readonly_fields = ['user', 'action', 'description', 'content_type', 'object_id', 'created_at']

    def has_module_permission(self, request):
        """Verifica se o usuário tem permissão para acessar o módulo admin"""
        # Apenas superusuários têm acesso
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        """Apenas superusuários podem adicionar logs manualmente"""
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        """Apenas superusuários podem editar logs"""
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        """Apenas superusuários podem deletar logs"""
        return request.user.is_superuser

    def get_queryset(self, request):
        """Apenas superusuários podem ver os logs"""
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        # Apenas superusuários podem ver logs
        return qs.none()


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = [
        'title', 'date', 'is_read',
        'created_by', 'created_at'
    ]
    list_filter = [
        'is_read', 'created_at'
    ]
    search_fields = [
        'title', 'body', 'created_by__email'
    ]
    date_hierarchy = 'created_at'
    readonly_fields = ['created_by', 'created_at', 'updated_at']

    fieldsets = (
        ('Informações Básicas', {
            'fields': ('title', 'body', 'date')
        }),
        ('Status', {
            'fields': ('is_read',)
        }),
        ('Informações do Sistema', {
            'fields': ('created_by', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def has_module_permission(self, request):
        """Verifica se o usuário tem permissão para acessar o módulo admin"""
        # Apenas superusuários têm acesso
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def save_model(self, request, obj, form, change):
        """Define automaticamente o usuário que criou a notificação"""
        if not change:  # Nova notificação
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


__all__ = [
    'AccessLogAdmin',
    'CashRegisterAdmin',
    'CategoryAdmin',
    'ChurchAdmin',
    'CustomUserAdmin',
    'FieldAdmin',
    'NotificationAdmin',
    'ShepherdAdmin',
    'TransactionAdmin',
    'TransactionAdminForm',
]
