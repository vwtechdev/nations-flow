from datetime import date, datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache

from ..decorators import admin_required, password_changed_required
from ..forms import ChangePasswordForm, EmailAuthenticationForm, UserForm
from ..models import AccessLog, User, log_action
from ..search import search_q
from .helpers import _paginate_queryset


@never_cache
def login_view(request):
    if request.user.is_authenticated:
        # Redirecionar tesoureiros e supervisores para a lista de transações
        if not request.user.is_admin():
            return redirect('transaction_list')
        # Admin vai para o dashboard
        return redirect('index')

    if request.method == 'POST':
        form = EmailAuthenticationForm(request, data=request.POST)
        if form.is_valid():
            email = form.cleaned_data.get('username')  # O campo username agora é email
            password = form.cleaned_data.get('password')
            user = authenticate(request, username=email, password=password)
            if user is not None:
                login(request, user)

                # Registrar o login no AccessLog
                try:
                    AccessLog.objects.create(
                        user=user,
                        action='login',
                        description='Entrou no Sistema',
                    )
                except Exception:
                    pass

                messages.success(request, f'Bem-vindo, {user.get_full_name()}!')
                # Verifica se o usuário precisa trocar a senha
                if not user.password_changed:
                    return render(request, 'registration/redirect_to_change_password.html', {
                        'title': 'Redirecionando...',
                        'user': user
                    })
                # Se há um parâmetro next, redireciona para ele
                next_url = request.GET.get('next')
                if next_url and next_url != '/change-password/':
                    return redirect(next_url)
                # Redirecionar tesoureiros e supervisores para a lista de transações
                if not user.is_admin():
                    return redirect('transaction_list')
                # Admin vai para o dashboard
                return redirect('index')
    else:
        form = EmailAuthenticationForm()

    return render(request, 'registration/login.html', {'form': form, 'title': 'Login'})


def logout_view(request):
    """View para fazer logout do usuário"""
    # Registrar o logout no AccessLog antes de fazer logout
    if request.user.is_authenticated:
        try:
            AccessLog.objects.create(
                user=request.user,
                action='logout',
                description='Saiu do Sistema',
            )
        except Exception:
            pass

    # Fazer logout do usuário
    logout(request)

    # Adicionar mensagem de sucesso
    messages.success(request, 'Você saiu do sistema com sucesso!')

    # Redirecionar para a página de login
    return redirect('login')


@login_required
def change_password(request):
    """Força o usuário a trocar a senha no primeiro login"""
    if request.user.password_changed:
        # Redirecionar tesoureiros e supervisores para a lista de transações
        if not request.user.is_admin():
            return redirect('transaction_list')
        return redirect('index')

    if request.method == 'POST':
        form = ChangePasswordForm(request.user, request.POST)
        if form.is_valid():
            form.save()
            # Fazer logout do usuário após trocar a senha
            logout(request)
            messages.success(
                request, 'Senha alterada com sucesso! Faça login novamente com sua nova senha.')
            return render(request, 'registration/redirect_to_login.html', {
                'title': 'Redirecionando...'
            })
    else:
        form = ChangePasswordForm(request.user)

    context = {
        'title': 'Alterar Senha',
        'form': form,
        'force_change': True,
    }

    return render(request, 'registration/change_password.html', context)


def _can_manage_user(request_user, target, action):
    """Verifica se o usuário logado pode gerenciar o usuário alvo.
    - Superuser: controle total
    - Editar a si mesmo: permitido
    - Inativar/reativar a si mesmo: bloqueado
    - Admin principal (is_owner): só superuser gerencia
    - Outro admin: só o admin principal (is_owner) gerencia
    - Tesoureiro/supervisor: qualquer admin gerencia
    """
    if request_user.is_superuser:
        return True

    if request_user == target:
        return action != 'toggle_active'

    if target.is_owner:
        return False

    if target.role == 'admin':
        return request_user.is_owner

    return True


@password_changed_required
@admin_required
def user_list(request):
    """Lista de usuários"""
    users = User.objects.all().exclude(email=settings.SYSTEM_HIDDEN_EMAIL).order_by(
        '-is_active', 'first_name', 'last_name')

    # Busca por nome, email ou função
    search_query = request.GET.get('search', '').strip()
    if search_query:
        users = users.filter(search_q(search_query, 'first_name', 'last_name', 'email', 'role'))

    context = {
        'title': 'Usuários',
        'users': users,
        'search_query': search_query,
    }

    return render(request, 'pages/user_list.html', context)


@password_changed_required
@admin_required
def user_create(request):
    """Criar novo usuário"""
    if request.method == 'POST':
        form = UserForm(request.POST, user=request.user)
        if form.is_valid():
            user = form.save(commit=False)
            user.save()

            # Salvar o formulário para processar campos many-to-many se houver
            form.save()
            log_action(request.user, 'create', user,
                       f'Criou usuário {user.get_full_name()}', request)

            messages.success(request, f'Usuário {user.get_full_name()} criado com sucesso!')
            return redirect('user_list')
    else:
        form = UserForm(user=request.user)

    context = {
        'title': 'Novo Usuário',
        'form': form,
    }

    return render(request, 'pages/user_form.html', context)


@password_changed_required
@admin_required
def user_edit(request, pk):
    """Editar usuário"""
    user = get_object_or_404(User, pk=pk)

    if user.email == settings.SYSTEM_HIDDEN_EMAIL:
        messages.error(request, 'Este usuário não pode ser editado.')
        return redirect('user_list')

    if not _can_manage_user(request.user, user, 'edit'):
        messages.error(request, 'Você não tem permissão para editar este usuário.')
        return redirect('user_list')

    if request.method == 'POST':
        form = UserForm(request.POST, instance=user, user=request.user)
        if form.is_valid():
            form.save()
            log_action(request.user, 'update', user,
                       f'Editou usuário {user.get_full_name()}', request)
            messages.success(request, 'Usuário atualizado com sucesso!')
            return redirect('user_list')
    else:
        form = UserForm(instance=user, user=request.user)

    context = {
        'title': 'Editar Usuário',
        'form': form,
        'user_obj': user,
    }

    return render(request, 'pages/user_form.html', context)


@password_changed_required
@admin_required
def user_delete(request, pk):
    """Ativar/Desativar usuário"""
    user = get_object_or_404(User, pk=pk)

    if user.email == settings.SYSTEM_HIDDEN_EMAIL:
        messages.error(request, 'Este usuário não pode ser alterado.')
        return redirect('user_list')

    if not _can_manage_user(request.user, user, 'toggle_active'):
        messages.error(request, 'Você não tem permissão para inativar ou ativar este usuário.')
        return redirect('user_list')

    if request.method == 'POST':
        user.is_active = not user.is_active
        user.save()
        status = 'ativado' if user.is_active else 'desativado'
        log_action(request.user, 'update', user,
                   f'{status.capitalize()} usuário {user.get_full_name()}', request)
        messages.success(request, f'Usuário {status} com sucesso!')
        return redirect('user_list')

    context = {
        'title': 'Desativar Usuário' if user.is_active else 'Ativar Usuário',
        'user_obj': user,
    }

    return render(request, 'pages/user_confirm_delete.html', context)


@admin_required
@password_changed_required
def user_reset_password(request, pk):
    """Resetar senha do usuário para a senha padrão"""
    if request.method == 'POST':
        user = get_object_or_404(User, pk=pk)

        if user.email == settings.SYSTEM_HIDDEN_EMAIL:
            return JsonResponse({
                'success': False,
                'error': 'Este usuário não pode ter a senha resetada.'
            })

        if not _can_manage_user(request.user, user, 'edit'):
            return JsonResponse({
                'success': False,
                'error': 'Você não tem permissão para resetar a senha deste usuário.'
            })

        try:
            user.password = make_password(settings.DEFAULT_USER_PASSWORD)
            user.password_changed = False  # Força o usuário a trocar a senha novamente
            user.save()
            return JsonResponse({'success': True})
        except Exception:
            return JsonResponse({
                'success': False,
                'error': 'Erro ao resetar senha. Tente novamente.'
            })
    return JsonResponse({'success': False, 'error': 'Método não permitido'})


@password_changed_required
@admin_required
def user_activate(request, pk):
    """Reativar usuário"""
    user = get_object_or_404(User, pk=pk)

    if user.email == settings.SYSTEM_HIDDEN_EMAIL:
        messages.error(request, 'Este usuário não pode ser reativado.')
        return redirect('user_list')

    if not _can_manage_user(request.user, user, 'toggle_active'):
        messages.error(request, 'Você não tem permissão para ativar este usuário.')
        return redirect('user_list')

    if request.method == 'POST':
        user.is_active = True
        user.save()
        messages.success(request, 'Usuário reativado com sucesso!')
        return redirect('user_list')

    context = {
        'title': 'Reativar Usuário',
        'user_obj': user,
    }

    return render(request, 'pages/user_confirm_delete.html', context)


@password_changed_required
@admin_required
def access_log_list(request):
    """Lista de logs de acesso.

    Padrão no mês atual, mas permite filtrar por qualquer mês via
    date_from/date_to.
    """
    import calendar
    from datetime import date

    # Calcular primeiro e último dia do mês atual
    today = date.today()
    first_day_of_month = today.replace(day=1)
    last_day_of_month = today.replace(day=calendar.monthrange(today.year, today.month)[1])

    # Base: logs sem filtro de data inicial (aplicado abaixo conforme datas informadas)
    logs = AccessLog.objects.select_related('user').exclude(
        user__email=settings.SYSTEM_HIDDEN_EMAIL
    ).order_by('-created_at')

    # Busca por nome ou email do usuário
    search_query = request.GET.get('search', '').strip()
    if search_query:
        logs = logs.filter(search_q(search_query, 'user__first_name',
                           'user__last_name', 'user__email'))

    # Filtro por data: padrão = mês atual; com datas explícitas, usa o range
    # informado (sem clamp ao mês atual)
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    date_from_obj = first_day_of_month
    date_to_obj = last_day_of_month

    if date_from:
        try:
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
        except ValueError:
            pass  # mantém default (primeiro dia do mês atual)

    if date_to:
        try:
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
        except ValueError:
            pass  # mantém default (último dia do mês atual)

    logs = logs.filter(
        created_at__date__gte=date_from_obj,
        created_at__date__lte=date_to_obj,
    )

    # Indicador de filtro de data ativo (diferente do mês corrente)
    date_filter_active = (
        date_from_obj != first_day_of_month or
        date_to_obj != last_day_of_month
    )

    # Mês selecionado (para o seletor de mês)
    selected_month = date_from_obj.month if date_from_obj else today.month

    context = {
        'title': 'Logs de Acesso',
        'logs': logs,
        'search_query': search_query,
        'date_from': date_from,
        'date_to': date_to,
        'date_from_obj': date_from_obj,
        'date_to_obj': date_to_obj,
        'date_filter_active': date_filter_active,
        'first_day_of_month': first_day_of_month,
        'last_day_of_month': last_day_of_month,
        'current_month': today.strftime('%B de %Y'),
        'selected_month': selected_month,
    }

    return render(request, 'pages/access_log_list.html', context)


@password_changed_required
@admin_required
def user_list_api(request):
    """API para listar usuários com paginação AJAX"""
    users = User.objects.prefetch_related('fields').exclude(
        email=settings.SYSTEM_HIDDEN_EMAIL
    ).order_by('-is_active', 'first_name', 'last_name')
    search = request.GET.get('search', '').strip()
    if search:
        users = users.filter(search_q(search, 'first_name', 'last_name', 'email', 'role'))
    page_items, pagination = _paginate_queryset(request, users)
    items_data = [{
        'id': u.pk,
        'full_name': u.get_full_name(),
        'email': u.email,
        'role': u.role,
        'role_display': u.get_role_display(),
        'fields': [{'id': f.id, 'name': f.name} for f in u.fields.all()],
        'is_active': u.is_active,
        'is_admin': u.role == 'admin',
        'is_self': u.pk == request.user.pk,
        'can_manage': _can_manage_user(request.user, u, 'edit'),
        'can_toggle_active': _can_manage_user(request.user, u, 'toggle_active'),
    } for u in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})


@password_changed_required
@admin_required
def access_log_list_api(request):
    """API para listar logs de acesso com paginação AJAX"""
    import calendar
    today = date.today()
    first_day_of_month = today.replace(day=1)
    last_day_of_month = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    logs = AccessLog.objects.select_related('user').exclude(
        user__email=settings.SYSTEM_HIDDEN_EMAIL
    ).order_by('-created_at')
    search = request.GET.get('search', '').strip()
    if search:
        logs = logs.filter(search_q(search, 'user__first_name', 'user__last_name', 'user__email'))
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    date_from_obj = first_day_of_month
    date_to_obj = last_day_of_month
    if date_from:
        try:
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
        except ValueError:
            pass
    if date_to:
        try:
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
        except ValueError:
            pass
    logs = logs.filter(
        created_at__date__gte=date_from_obj,
        created_at__date__lte=date_to_obj,
    )
    page_items, pagination = _paginate_queryset(request, logs)
    items_data = [{
        'id': log.pk,
        'created_at': log.created_at.strftime('%d/%m/%Y %H:%M:%S'),
        'user_name': log.user.get_full_name() or log.user.email,
        'description': log.description or '-',
        'action': log.action,
        'action_display': log.get_action_display(),
    } for log in page_items]
    return JsonResponse({'items': items_data, 'pagination': pagination})
