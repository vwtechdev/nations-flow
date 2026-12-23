from datetime import date

from django.contrib import messages
from django.db.models import Count, Max, Min, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..decorators import admin_required, password_changed_required
from ..forms import ShepherdForm
from ..models import Church, Shepherd, ShepherdHistory, Transaction, log_action
from ..search import search_q
from .helpers import _paginate_queryset


@password_changed_required
@admin_required
def shepherd_list(request):
    """Lista de pastores"""
    from django.db.models import Count, Max, Min

    shepherds = Shepherd.objects.annotate(
        church_count=Count('shepherdhistory__church', distinct=True),
        first_start_date=Min('shepherdhistory__start_date'),
        last_end_date=Max('shepherdhistory__end_date'),
    ).order_by('-is_active', 'name')

    # Busca por nome
    search_query = request.GET.get('search', '').strip()
    if search_query:
        shepherds = shepherds.filter(search_q(search_query, 'name'))

    context = {
        'title': 'Pastores',
        'shepherds': shepherds,
        'search_query': search_query,
    }

    return render(request, 'pages/shepherd_list.html', context)


@password_changed_required
@admin_required
def shepherd_create(request):
    """Criar novo pastor"""
    if request.method == 'POST':
        form = ShepherdForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            log_action(request.user, 'create', form.instance,
                       f'Criou pastor {form.instance.name}', request)
            messages.success(request, 'Pastor criado com sucesso!')
            return redirect('shepherd_list')
    else:
        form = ShepherdForm()

    context = {
        'title': 'Novo Pastor',
        'form': form,
    }

    return render(request, 'pages/shepherd_form.html', context)


def _shepherd_history_data(records):
    """Agrega transações por período do histórico de pastores (igreja × pastor)."""
    data = []
    for record in records:
        end = record.end_date or date.today()
        tx = Transaction.objects.filter(
            church=record.church,
            date__gte=record.start_date,
            date__lte=end,
        )
        income = tx.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
        expense = tx.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
        data.append({
            'record': record,
            'church_name': record.church.name,
            'shepherd_name': record.shepherd.name,
            'start_date': record.start_date,
            'end_date': record.end_date,
            'transactions_count': tx.count(),
            'income': income,
            'expense': expense,
            'balance': income - expense,
        })
    return data


@password_changed_required
@admin_required
def shepherd_edit(request, pk):
    """Editar pastor"""
    shepherd = get_object_or_404(Shepherd, pk=pk)

    if request.method == 'POST':
        form = ShepherdForm(request.POST, request.FILES, instance=shepherd)
        if form.is_valid():
            form.save()
            log_action(request.user, 'update', shepherd, f'Editou pastor {shepherd.name}', request)
            messages.success(request, 'Pastor atualizado com sucesso!')
            return redirect('shepherd_list')
    else:
        form = ShepherdForm(instance=shepherd)

    # Calcular estatísticas
    churches = shepherd.church_set.all()
    unique_fields = churches.values('field').distinct().count()

    context = {
        'title': 'Editar Pastor',
        'form': form,
        'shepherd': shepherd,
        'church_count': churches.count(),
        'unique_fields_count': unique_fields,
    }

    return render(request, 'pages/shepherd_form.html', context)


@password_changed_required
@admin_required
def shepherd_delete(request, pk):
    """Ativar/Inativar pastor"""
    shepherd = get_object_or_404(Shepherd, pk=pk)

    if request.method == 'POST':
        shepherd.is_active = not shepherd.is_active
        shepherd.save()
        status = 'ativado' if shepherd.is_active else 'inativado'
        log_action(request.user, 'update', shepherd,
                   f'{status.capitalize()} pastor {shepherd.name}', request)
        messages.success(request, f'Pastor {shepherd.name} {status} com sucesso!')
        return redirect('shepherd_list')

    context = {
        'title': 'Inativar Pastor' if shepherd.is_active else 'Ativar Pastor',
        'shepherd': shepherd,
    }

    return render(request, 'pages/shepherd_confirm_delete.html', context)


@password_changed_required
@admin_required
def shepherd_history(request, church_id):
    """Histórico de pastores por igreja"""
    church = get_object_or_404(Church, pk=church_id)
    records = ShepherdHistory.objects.filter(
        church=church).select_related('shepherd').order_by('-start_date')

    context = {
        'title': 'Histórico de Pastores',
        'entity_name': church.name,
        'history_mode': 'church',
        'history_data': _shepherd_history_data(records),
        'back_url': 'church_list',
        'page_title': 'Histórico de Pastores',
    }
    return render(request, 'pages/shepherd_history.html', context)


@password_changed_required
@admin_required
def shepherd_history_by_shepherd(request, pk):
    """Histórico de um pastor em todas as igrejas"""
    shepherd = get_object_or_404(Shepherd, pk=pk)
    records = ShepherdHistory.objects.filter(
        shepherd=shepherd).select_related('church').order_by('-start_date')

    context = {
        'title': 'Histórico do Pastor',
        'entity_name': shepherd.name,
        'history_mode': 'shepherd',
        'history_data': _shepherd_history_data(records),
        'back_url': 'shepherd_list',
        'page_title': 'Histórico do Pastor',
    }
    return render(request, 'pages/shepherd_history.html', context)


@password_changed_required
@admin_required
def shepherd_list_api(request):
    """API para listar pastores com paginação AJAX"""
    shepherds = Shepherd.objects.annotate(
        church_count=Count('shepherdhistory__church', distinct=True),
        first_start_date=Min('shepherdhistory__start_date'),
        last_end_date=Max('shepherdhistory__end_date'),
    ).order_by('-is_active', 'name')
    search = request.GET.get('search', '').strip()
    if search:
        shepherds = shepherds.filter(search_q(search, 'name'))
    page_items, pagination = _paginate_queryset(request, shepherds)
    items_data = [{
        'id': s.pk,
        'name': s.name,
        'church_count': s.church_count,
        'first_start_date': s.first_start_date.strftime('%d/%m/%Y') if s.first_start_date else None,
        'last_end_date': s.last_end_date.strftime('%d/%m/%Y') if s.last_end_date else None,
        'is_active': s.is_active,
        'has_contract': bool(s.contract),
    } for s in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})
