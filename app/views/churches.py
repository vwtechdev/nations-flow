from datetime import date

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..decorators import admin_required, password_changed_required
from ..forms import ChurchForm
from ..models import Church, Field, Shepherd, ShepherdHistory, log_action
from ..search import search_q
from .helpers import _paginate_queryset


@password_changed_required
@admin_required
def church_list(request):
    """Lista de igrejas"""
    churches = Church.objects.all().order_by('-is_active', 'name')

    # Busca por nome ou pastor
    search_query = request.GET.get('search', '').strip()
    if search_query:
        churches = churches.filter(search_q(search_query, 'name', 'shepherd__name'))

    # Filtro por campo
    field_filter = request.GET.get('field')
    selected_field_obj = None

    if field_filter:
        churches = churches.filter(field_id=field_filter)
        # Buscar o objeto do campo selecionado para mostrar o nome
        try:
            selected_field_obj = Field.objects.get(id=field_filter)
        except Field.DoesNotExist:
            pass

    # Buscar todos os campos para o filtro
    fields = Field.objects.all().order_by('name')

    context = {
        'title': 'Igrejas',
        'churches': churches,
        'fields': fields,
        'selected_field': field_filter,
        'selected_field_obj': selected_field_obj,
        'search_query': search_query,
    }

    return render(request, 'pages/church_list.html', context)


@password_changed_required
@admin_required
def church_create(request):
    """Criar nova igreja"""
    if request.method == 'POST':
        form = ChurchForm(request.POST, request.FILES)
        if form.is_valid():
            church = form.save()
            log_action(request.user, 'create', church, f'Criou igreja {church.name}', request)
            ShepherdHistory.objects.create(
                church=church,
                shepherd=church.shepherd,
                start_date=date.today(),
            )
            messages.success(request, 'Igreja criada com sucesso!')
            return redirect('church_list')
    else:
        form = ChurchForm()

    context = {
        'title': 'Nova Igreja',
        'form': form,
        'shepherds': Shepherd.objects.all().order_by('name'),
        'fields': Field.objects.all().order_by('name'),
    }

    return render(request, 'pages/church_form.html', context)


@password_changed_required
@admin_required
def church_edit(request, pk):
    """Editar igreja"""
    church = get_object_or_404(Church, pk=pk)
    old_shepherd = church.shepherd

    if request.method == 'POST':
        form = ChurchForm(request.POST, request.FILES, instance=church)
        if form.is_valid():
            church = form.save()
            log_action(request.user, 'update', church, f'Editou igreja {church.name}', request)
            if old_shepherd != church.shepherd:
                ShepherdHistory.objects.filter(
                    church=church, end_date__isnull=True).update(end_date=date.today())
                ShepherdHistory.objects.create(
                    church=church,
                    shepherd=church.shepherd,
                    start_date=date.today(),
                )
            messages.success(request, 'Igreja atualizada com sucesso!')
            return redirect('church_list')
    else:
        form = ChurchForm(instance=church)

    context = {
        'title': 'Editar Igreja',
        'form': form,
        'church': church,
        'shepherds': Shepherd.objects.all().order_by('name'),
        'fields': Field.objects.all().order_by('name'),
    }

    return render(request, 'pages/church_form.html', context)


@password_changed_required
@admin_required
def church_delete(request, pk):
    """Ativar/Inativar igreja"""
    church = get_object_or_404(Church, pk=pk)

    if request.method == 'POST':
        church.is_active = not church.is_active
        church.save()
        status = 'ativada' if church.is_active else 'inativada'
        log_action(request.user, 'update', church,
                   f'{status.capitalize()} igreja {church.name}', request)
        messages.success(request, f'Igreja {status} com sucesso!')
        return redirect('church_list')

    context = {
        'title': 'Inativar Igreja' if church.is_active else 'Ativar Igreja',
        'church': church,
    }

    return render(request, 'pages/church_confirm_delete.html', context)


@password_changed_required
@admin_required
def church_list_api(request):
    """API para listar igrejas com paginação AJAX"""
    churches = Church.objects.select_related('shepherd', 'field').order_by('-is_active', 'name')
    search = request.GET.get('search', '').strip()
    if search:
        churches = churches.filter(search_q(search, 'name', 'shepherd__name'))
    field_filter = request.GET.get('field')
    if field_filter:
        churches = churches.filter(field_id=field_filter)
    page_items, pagination = _paginate_queryset(request, churches)
    items_data = [{
        'id': c.pk,
        'name': c.name,
        'shepherd_name': c.shepherd.name if c.shepherd else None,
        'field_name': c.field.name if c.field else None,
        'address': c.address or None,
        'is_active': c.is_active,
    } for c in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})
