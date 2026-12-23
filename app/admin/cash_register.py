from django.contrib import admin

from ..models import CashRegister


@admin.register(CashRegister)
class CashRegisterAdmin(admin.ModelAdmin):
    list_display = ['name', 'created_at', 'updated_at', 'is_active']
    search_fields = ['name']
    list_filter = ['is_active', 'created_at']
    date_hierarchy = 'created_at'
    filter_horizontal = ['categories']
    readonly_fields = ['created_at', 'updated_at']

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
