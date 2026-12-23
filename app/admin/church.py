from django.contrib import admin

from ..models import Church


@admin.register(Church)
class ChurchAdmin(admin.ModelAdmin):
    list_display = ['name', 'shepherd', 'field', 'created_at']
    search_fields = ['name', 'shepherd__name', 'address']
    list_filter = ['field', 'shepherd', 'created_at']
    date_hierarchy = 'created_at'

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
