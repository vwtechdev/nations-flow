import json
from datetime import date

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..decorators import admin_or_treasurer_required, admin_required, password_changed_required
from ..forms import NotificationForm
from ..models import Notification
from ..search import search_q
from .helpers import _paginate_queryset


@password_changed_required
@admin_required
def notification_list(request):
    """Lista de notificações - apenas as criadas pelo usuário logado"""
    notifications = Notification.objects.filter(
        created_by=request.user
    ).select_related('created_by').order_by('-created_at')

    # Busca por título ou mensagem
    search_query = request.GET.get('search', '').strip()
    if search_query:
        notifications = notifications.filter(search_q(search_query, 'title', 'body'))

    context = {
        'title': 'Minhas Notificações',
        'notifications': notifications,
        'search_query': search_query,
    }

    return render(request, 'pages/notification_list.html', context)


@password_changed_required
@admin_required
def notification_create(request):
    """Criar nova notificação"""
    if request.method == 'POST':
        form = NotificationForm(request.POST)
        if form.is_valid():
            notification = form.save(commit=False)
            notification.created_by = request.user
            notification.save()

            messages.success(request, 'Notificação criada com sucesso!')
            return redirect('notification_list')
    else:
        form = NotificationForm()

    context = {
        'title': 'Nova Notificação',
        'form': form,
    }

    return render(request, 'pages/notification_form.html', context)


@password_changed_required
@admin_required
def notification_edit(request, pk):
    """Editar notificação - apenas as criadas pelo usuário logado"""
    notification = get_object_or_404(Notification, pk=pk, created_by=request.user)

    if request.method == 'POST':
        form = NotificationForm(request.POST, instance=notification)
        if form.is_valid():
            updated_notification = form.save(commit=False)
            updated_notification.save()
            messages.success(request, 'Notificação atualizada com sucesso!')
            return redirect('notification_list')
    else:
        form = NotificationForm(instance=notification)

    context = {
        'title': 'Editar Notificação',
        'form': form,
        'notification': notification,
    }

    return render(request, 'pages/notification_form.html', context)


@password_changed_required
@admin_required
def notification_delete(request, pk):
    """Excluir notificação - apenas as criadas pelo usuário logado"""
    notification = get_object_or_404(Notification, pk=pk, created_by=request.user)

    if request.method == 'POST':
        notification.delete()
        messages.success(request, 'Notificação excluída com sucesso!')
        return redirect('notification_list')

    context = {
        'title': 'Excluir Notificação',
        'notification': notification,
    }

    return render(request, 'pages/notification_confirm_delete.html', context)


@password_changed_required
@admin_required
def notification_mark_read(request, pk):
    """Marcar notificação como lida/não lida via AJAX"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            is_read = data.get('is_read', False)

            notification = get_object_or_404(Notification, pk=pk, created_by=request.user)
            notification.is_read = is_read
            notification.save()

            return JsonResponse({
                'success': True,
                'message': 'Status atualizado com sucesso',
                'is_read': is_read
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'error': str(e)
            }, status=400)

    return JsonResponse({
        'success': False,
        'error': 'Método não permitido'
    }, status=405)


@password_changed_required
@admin_or_treasurer_required
def get_today_notifications(request):
    """Buscar notificações vencidas ou do dia atual que não foram lidas via AJAX.

    Apenas do usuário logado.
    """
    if request.method == 'GET':
        try:
            today = date.today()

            # Buscar notificações vencidas ou com data igual a atual e que não foram lidas
            # Compara apenas a data, ignorando a hora
            notifications = Notification.objects.filter(
                date__date__lte=today,  # Data menor ou igual ao dia atual (vencidas ou hoje)
                is_read=False,  # Apenas não lidas
                created_by=request.user
            ).select_related('created_by').order_by('-date')[:10]

            notifications_data = []
            for notification in notifications:
                notifications_data.append({
                    'id': notification.id,
                    'title': notification.title,
                    'body': notification.body,
                    'date': notification.date.strftime('%d/%m/%Y %H:%M'),
                    'created_by': (
                        notification.created_by.get_full_name()
                        or notification.created_by.username
                    ),
                    'repeat': notification.repeat,
                    'repeat_frequency': (
                        notification.get_repeat_frequency_display()
                        if notification.repeat else None
                    ),
                })

            return JsonResponse({
                'success': True,
                'notifications': notifications_data,
                'count': len(notifications_data)
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'error': str(e)
            }, status=500)

    return JsonResponse({
        'success': False,
        'error': 'Método não permitido'
    }, status=405)


@password_changed_required
@admin_required
def notification_list_api(request):
    """API para listar notificações com paginação AJAX"""
    notifications = Notification.objects.filter(
        created_by=request.user
    ).select_related('created_by').order_by('-created_at')
    search = request.GET.get('search', '').strip()
    if search:
        notifications = notifications.filter(search_q(search, 'title', 'body'))
    page_items, pagination = _paginate_queryset(request, notifications)
    items_data = [{
        'id': n.pk,
        'title': n.title,
        'body': n.body,
        'date': n.date.strftime('%d/%m/%Y %H:%M'),
        'is_read': n.is_read,
        'repeat': n.repeat,
        'repeat_frequency_display': n.get_repeat_frequency_display() if n.repeat else None,
        'created_by_name': n.created_by.get_full_name() if n.created_by else None,
        'created_at': n.created_at.strftime('%d/%m/%Y %H:%M'),
    } for n in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})
