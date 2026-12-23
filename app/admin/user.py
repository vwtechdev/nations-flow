from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from ..models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ['email', 'first_name', 'last_name',
                    'role', 'is_owner', 'get_fields_display', 'is_active']
    list_filter = ['role', 'is_owner', 'fields', 'is_active']
    search_fields = ['first_name', 'last_name', 'email']
    ordering = ['email']

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Informações Pessoais', {'fields': ('first_name', 'last_name')}),
        ('Permissões', {'fields': ('role', 'fields', 'is_owner', 'is_active',
         'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Datas importantes', {'fields': ('last_login', 'date_joined')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password1', 'password2', 'first_name', 'last_name',
                       'role', 'fields'),
        }),
    )

    def get_fields_display(self, obj):
        """Exibe os campos do usuário na lista"""
        return ", ".join([field.name for field in obj.fields.all()])
    get_fields_display.short_description = 'Campos'

    def has_module_permission(self, request):
        """Verifica se o usuário tem permissão para acessar o módulo admin"""
        # Apenas superusuários têm acesso
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        """Verifica se o usuário tem permissão para visualizar objetos"""
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        """Verifica se o usuário tem permissão para adicionar objetos"""
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        """Verifica se o usuário tem permissão para alterar objetos"""
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        """Verifica se o usuário tem permissão para deletar objetos"""
        return self.has_module_permission(request)
