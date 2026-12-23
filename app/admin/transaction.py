from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError

from ..models import Transaction


# Formulário personalizado para Transaction com validação de tamanho
class TransactionAdminForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = '__all__'

    def clean_proof(self):
        proof = self.cleaned_data.get('proof')
        if proof:
            # Limitar tamanho do arquivo para 1MB
            max_size = 1 * 1024 * 1024  # 1MB em bytes
            if proof.size > max_size:
                raise ValidationError(
                    f"O arquivo é muito grande. Tamanho máximo permitido: 1MB. "
                    f"Seu arquivo tem {proof.size / (1024*1024):.1f}MB."
                )
        return proof


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    form = TransactionAdminForm
    list_display = ['type', 'category', 'value', 'date', 'user',
                    'church', 'shepherd', 'is_checked', 'proof', 'created_at']
    list_filter = ['type', 'category', 'date', 'user', 'is_checked',
                   'church__name', 'church__field', 'church__shepherd', 'created_at']
    search_fields = ['desc', 'category__name', 'user__email',
                     'church__name', 'church__shepherd__name']
    date_hierarchy = 'date'
    readonly_fields = ['created_at', 'updated_at']

    def shepherd(self, obj):
        return obj.church.shepherd.name if obj.church and obj.church.shepherd else '-'
    shepherd.short_description = 'Pastor'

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

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        # Apenas superusuários podem ver transações no admin
        return qs.none()
