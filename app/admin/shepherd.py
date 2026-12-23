from django.contrib import admin

from ..models import Shepherd


@admin.register(Shepherd)
class ShepherdAdmin(admin.ModelAdmin):
    list_display = ['name', 'created_at', 'updated_at']
    search_fields = ['name']
    list_filter = ['created_at']
    date_hierarchy = 'created_at'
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
