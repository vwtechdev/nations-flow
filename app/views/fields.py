from django.contrib import messages
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..decorators import admin_required, password_changed_required
from ..forms import FieldForm
from ..models import Field, log_action
from ..search import search_q
from .helpers import _paginate_queryset


@password_changed_required
@admin_required
def field_list(request):
    """Lista de campos"""

    fields = Field.objects.annotate(
        church_count=Count('church', distinct=True)
    ).order_by('-is_active', 'name')

    # Busca por nome
    search_query = request.GET.get('search', '').strip()
    if search_query:
        fields = fields.filter(search_q(search_query, 'name'))

    context = {
        'title': 'Campos',
        'fields': fields,
        'search_query': search_query,
    }

    return render(request, 'pages/field_list.html', context)


@password_changed_required
@admin_required
def field_create(request):
    """Criar novo campo"""
    if request.method == 'POST':
        form = FieldForm(request.POST)
        if form.is_valid():
            form.save()
            log_action(request.user, 'create', form.instance,
                       f'Criou campo {form.instance.name}', request)
            messages.success(request, 'Campo criado com sucesso!')
            return redirect('field_list')
    else:
        form = FieldForm()

    context = {
        'title': 'Novo Campo',
        'form': form,
    }

    return render(request, 'pages/field_form.html', context)


@password_changed_required
@admin_required
def field_edit(request, pk):
    """Editar campo"""
    field = get_object_or_404(Field, pk=pk)

    if request.method == 'POST':
        form = FieldForm(request.POST, instance=field)
        if form.is_valid():
            form.save()
            log_action(request.user, 'update', field, f'Editou campo {field.name}', request)
            messages.success(request, 'Campo atualizado com sucesso!')
            return redirect('field_list')
    else:
        form = FieldForm(instance=field)

    context = {
        'title': 'Editar Campo',
        'form': form,
        'field': field,
    }

    return render(request, 'pages/field_form.html', context)


@password_changed_required
@admin_required
def field_delete(request, pk):
    """Ativar/Inativar campo"""
    field = get_object_or_404(Field, pk=pk)

    if request.method == 'POST':
        field.is_active = not field.is_active
        field.save()
        status = 'ativado' if field.is_active else 'inativado'
        log_action(request.user, 'update', field,
                   f'{status.capitalize()} campo {field.name}', request)
        messages.success(request, f'Campo {status} com sucesso!')
        return redirect('field_list')

    context = {
        'title': 'Inativar Campo' if field.is_active else 'Ativar Campo',
        'field': field,
    }

    return render(request, 'pages/field_confirm_delete.html', context)


@password_changed_required
@admin_required
def field_list_api(request):
    """API para listar campos com paginação AJAX"""
    fields = Field.objects.annotate(
        church_count=Count('church', distinct=True)
    ).order_by('-is_active', 'name')
    search = request.GET.get('search', '').strip()
    if search:
        fields = fields.filter(search_q(search, 'name'))
    page_items, pagination = _paginate_queryset(request, fields)
    items_data = [{
        'id': f.pk,
        'name': f.name,
        'church_count': f.church_count,
        'created_at': f.created_at.strftime('%d/%m/%Y %H:%M'),
        'updated_at': f.updated_at.strftime('%d/%m/%Y %H:%M'),
        'is_active': f.is_active,
    } for f in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})
