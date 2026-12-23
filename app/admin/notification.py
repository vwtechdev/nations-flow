from django.contrib import admin

from ..models import Notification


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
