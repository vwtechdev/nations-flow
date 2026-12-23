from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..decorators import admin_required, password_changed_required
from ..forms import CategoryForm
from ..models import Category, log_action
from ..search import search_q
from .helpers import _paginate_queryset


@password_changed_required
@admin_required
def category_list(request):
    """Lista de categorias"""
    categories = Category.objects.all().order_by('-is_active', 'name')

    # Busca por nome
    search_query = request.GET.get('search', '').strip()
    if search_query:
        categories = categories.filter(search_q(search_query, 'name'))

    context = {
        'title': 'Categorias',
        'categories': categories,
        'search_query': search_query,
    }

    return render(request, 'pages/category_list.html', context)


@password_changed_required
@admin_required
def category_create(request):
    """Criar nova categoria"""
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            form.save()
            log_action(request.user, 'create', form.instance,
                       f'Criou categoria {form.instance.name}', request)
            messages.success(request, 'Categoria criada com sucesso!')
            return redirect('category_list')
    else:
        form = CategoryForm()

    context = {
        'title': 'Nova Categoria',
        'form': form,
    }

    return render(request, 'pages/category_form.html', context)


@password_changed_required
@admin_required
def category_edit(request, pk):
    """Editar categoria"""
    category = get_object_or_404(Category, pk=pk)

    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            log_action(request.user, 'update', category,
                       f'Editou categoria {category.name}', request)
            messages.success(request, 'Categoria atualizada com sucesso!')
            return redirect('category_list')
    else:
        form = CategoryForm(instance=category)

    context = {
        'title': 'Editar Categoria',
        'form': form,
        'category': category,
    }

    return render(request, 'pages/category_form.html', context)


@password_changed_required
@admin_required
def category_delete(request, pk):
    """Ativar/Inativar categoria"""
    category = get_object_or_404(Category, pk=pk)

    if request.method == 'POST':
        category.is_active = not category.is_active
        category.save()
        status = 'ativada' if category.is_active else 'inativada'
        log_action(request.user, 'update', category,
                   f'{status.capitalize()} categoria {category.name}', request)
        messages.success(request, f'Categoria {status} com sucesso!')
        return redirect('category_list')

    context = {
        'title': 'Inativar Categoria' if category.is_active else 'Ativar Categoria',
        'category': category,
    }

    return render(request, 'pages/category_confirm_delete.html', context)


@password_changed_required
@admin_required
def category_list_api(request):
    """API para listar categorias com paginação AJAX"""
    categories = Category.objects.all().order_by('-is_active', 'name')
    search = request.GET.get('search', '').strip()
    if search:
        categories = categories.filter(search_q(search, 'name'))
    page_items, pagination = _paginate_queryset(request, categories)
    items_data = [{
        'id': c.pk,
        'name': c.name,
        'is_pix': c.is_pix,
        'mandatory_proof': c.mandatory_proof,
        'created_at': c.created_at.strftime('%d/%m/%Y %H:%M'),
        'updated_at': c.updated_at.strftime('%d/%m/%Y %H:%M'),
        'is_active': c.is_active,
    } for c in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})
