from django.contrib import admin

from ..models import AccessLog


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
