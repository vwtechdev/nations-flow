from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..decorators import admin_required, password_changed_required
from ..forms import CashRegisterForm
from ..models import CashRegister, log_action
from ..search import search_q
from .helpers import _format_cash_register_period, _paginate_queryset


@password_changed_required
@admin_required
def cash_register_list(request):
    """Lista de caixas"""
    cash_registers = CashRegister.objects.prefetch_related('categories').order_by(
        '-is_active', 'created_at', 'id')

    search_query = request.GET.get('search', '').strip()
    if search_query:
        cash_registers = cash_registers.filter(search_q(search_query, 'name'))

    context = {
        'title': 'Caixas',
        'cash_registers': cash_registers,
        'search_query': search_query,
    }

    return render(request, 'pages/cash_register_list.html', context)


@password_changed_required
@admin_required
def cash_register_list_api(request):
    """API para listar caixas com paginação AJAX"""
    cash_registers = CashRegister.objects.prefetch_related('categories').order_by(
        '-is_active', 'created_at', 'id')
    search = request.GET.get('search', '').strip()
    if search:
        cash_registers = cash_registers.filter(search_q(search, 'name'))
    page_items, pagination = _paginate_queryset(request, cash_registers)
    items_data = [{
        'id': cash_register.pk,
        'name': cash_register.name,
        'start_date': (
            cash_register.start_date.strftime('%d/%m/%Y')
            if cash_register.start_date else None
        ),
        'end_date': (
            cash_register.end_date.strftime('%d/%m/%Y')
            if cash_register.end_date else None
        ),
        'period': _format_cash_register_period(cash_register),
        'categories': [
            {'id': category.pk, 'name': category.name, 'is_pix': category.is_pix}
            for category in cash_register.categories.all()
        ],
        'created_at': cash_register.created_at.strftime('%d/%m/%Y %H:%M'),
        'updated_at': cash_register.updated_at.strftime('%d/%m/%Y %H:%M'),
        'is_active': cash_register.is_active,
    } for cash_register in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})


@password_changed_required
@admin_required
def cash_register_create(request):
    """Criar novo caixa"""
    if request.method == 'POST':
        form = CashRegisterForm(request.POST)
        if form.is_valid():
            cash_register = form.save()
            log_action(request.user, 'create', cash_register,
                       f'Criou caixa {cash_register.name}', request)
            messages.success(request, 'Caixa criado com sucesso!')
            return redirect('cash_register_list')
    else:
        form = CashRegisterForm()

    context = {
        'title': 'Novo Caixa',
        'form': form,
    }

    return render(request, 'pages/cash_register_form.html', context)


@password_changed_required
@admin_required
def cash_register_edit(request, pk):
    """Editar caixa"""
    cash_register = get_object_or_404(CashRegister, pk=pk)

    if request.method == 'POST':
        form = CashRegisterForm(request.POST, instance=cash_register)
        if form.is_valid():
            form.save()
            log_action(request.user, 'update', cash_register,
                       f'Editou caixa {cash_register.name}', request)
            messages.success(request, 'Caixa atualizado com sucesso!')
            return redirect('cash_register_list')
    else:
        form = CashRegisterForm(instance=cash_register)

    context = {
        'title': 'Editar Caixa',
        'form': form,
        'cash_register': cash_register,
    }

    return render(request, 'pages/cash_register_form.html', context)


@password_changed_required
@admin_required
def cash_register_delete(request, pk):
    """Ativar/Inativar caixa"""
    cash_register = get_object_or_404(CashRegister, pk=pk)

    if request.method == 'POST':
        cash_register.is_active = not cash_register.is_active
        cash_register.save()
        status = 'ativado' if cash_register.is_active else 'inativado'
        log_action(request.user, 'update', cash_register,
                   f'{status.capitalize()} caixa {cash_register.name}', request)
        messages.success(request, f'Caixa {status} com sucesso!')
        return redirect('cash_register_list')

    context = {
        'title': 'Inativar Caixa' if cash_register.is_active else 'Ativar Caixa',
        'cash_register': cash_register,
    }

    return render(request, 'pages/cash_register_confirm_delete.html', context)
