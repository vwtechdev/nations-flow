import json
import os
from calendar import monthrange
from datetime import date, datetime, timedelta

import openpyxl
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.contrib.staticfiles.storage import staticfiles_storage
from django.db import connection
from django.db.models import Count, Max, Min, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
# Importações para PDF
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .decorators import admin_or_treasurer_required, admin_required, password_changed_required
from .forms import (CashRegisterForm, CategoryForm, ChangePasswordForm, ChurchForm,
                    EmailAuthenticationForm, FieldForm, NotificationForm, ShepherdForm,
                    TransactionForm, UserForm)
from .models import (AccessLog, CashRegister, Category, Church, Field, Notification, Shepherd,
                     ShepherdHistory, Transaction, User, log_action)
from .search import search_q


# Função helper para obter transações baseado no role do usuário
def get_transactions_for_user(user):
    """
    Retorna QuerySet de transações baseado no role do usuário.

    - Admin: Todas as transações
    - Tesoureiro: Apenas suas próprias transações
    - Supervisor: Suas próprias transações + transações de tesoureiros e
      supervisores que compartilham campos
    """
    if user.is_admin():
        return Transaction.objects.all()

    elif user.is_treasurer():
        return Transaction.objects.filter(user=user)

    elif user.is_supervisor():
        # Obter campos do supervisor
        supervisor_fields = user.fields.all()

        if not supervisor_fields.exists():
            # Se não tem campos, retorna apenas suas próprias transações
            return Transaction.objects.filter(user=user)

        # Obter igrejas dos campos do supervisor
        supervisor_churches = Church.objects.filter(field__in=supervisor_fields)

        # Obter tesoureiros que compartilham pelo menos um campo com o supervisor
        treasurer_ids = User.objects.filter(
            role='treasurer',
            fields__in=supervisor_fields
        ).distinct().values_list('id', flat=True)

        # Obter outros supervisores que compartilham pelo menos um campo
        supervisor_ids = User.objects.filter(
            role='supervisor',
            fields__in=supervisor_fields
        ).exclude(id=user.id).distinct().values_list('id', flat=True)

        # Retornar: transações próprias + transações de tesoureiros e
        # supervisores em igrejas dos campos do supervisor
        # Nota: Q já está importado no início do arquivo
        return Transaction.objects.filter(
            Q(user=user) |  # Suas próprias transações
            Q(
                user_id__in=treasurer_ids,
                church__in=supervisor_churches
            ) |  # Transações de tesoureiros dos mesmos campos
            Q(
                user_id__in=supervisor_ids,
                church__in=supervisor_churches
            )  # Transações de supervisores dos mesmos campos
        ).distinct()

    else:
        return Transaction.objects.none()


def filter_transactions_by_selected_users(queryset, request, selected_users):
    """Aplica o filtro por usuário respeitando o papel do usuário logado:
    - Admin: pode filtrar por qualquer usuário
    - Supervisor: apenas por ele mesmo, tesoureiros e supervisores dos mesmos campos
    - Tesoureiro: não filtra por usuário (vê apenas as próprias transações)
    """
    if not selected_users:
        return queryset

    if request.user.is_admin():
        return queryset.filter(user_id__in=selected_users)

    if request.user.is_supervisor():
        supervisor_fields = request.user.fields.all()
        if not supervisor_fields.exists():
            return queryset
        allowed_user_ids = list(User.objects.filter(
            Q(id=request.user.id) |  # O próprio supervisor
            Q(role='treasurer', fields__in=supervisor_fields) |  # Tesoureiros dos mesmos campos
            Q(role='supervisor', fields__in=supervisor_fields)  # Supervisores dos mesmos campos
        ).distinct().values_list('id', flat=True))
        valid_users = []
        for uid in selected_users:
            try:
                if int(uid) in allowed_user_ids:
                    valid_users.append(uid)
            except (TypeError, ValueError):
                continue
        if valid_users:
            return queryset.filter(user_id__in=valid_users)

    return queryset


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

# Views de Autenticação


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

# Views Principais


@password_changed_required
def index(request):
    """Dashboard principal - apenas para administradores"""
    # Redirecionar tesoureiros e supervisores para a lista de transações
    if not request.user.is_admin():
        return redirect('transaction_list')

    # Obter filtros da URL (agora usando getlist para múltiplas seleções)
    selected_start_date = request.GET.get('start_date', '')
    selected_end_date = request.GET.get('end_date', '')
    start_date_raw = selected_start_date
    end_date_raw = selected_end_date
    selected_categories = request.GET.getlist('category')
    selected_type = request.GET.get('type', '')
    selected_fields = request.GET.getlist('field')
    selected_churches = request.GET.getlist('church')
    selected_shepherds = request.GET.getlist('shepherd')
    selected_users = request.GET.getlist('user')

    # Definir datas padrão se não fornecidas (ano atual)
    today = date.today()
    if not selected_start_date:
        # Primeiro dia do ano atual
        selected_start_date = date(today.year, 1, 1).strftime('%Y-%m-%d')
    if not selected_end_date:
        # Último dia do ano atual
        selected_end_date = date(today.year, 12, 31).strftime('%Y-%m-%d')

    # Converter para objetos date para cálculos
    start_date = datetime.strptime(selected_start_date, '%Y-%m-%d').date()
    end_date = datetime.strptime(selected_end_date, '%Y-%m-%d').date()

    context = {
        'title': 'Dashboard',
        'user': request.user,
        'selected_start_date': selected_start_date,
        'selected_end_date': selected_end_date,
        'selected_categories': selected_categories,
        'selected_type': selected_type,
        'selected_fields': selected_fields,
        'selected_churches': selected_churches,
        'selected_shepherds': selected_shepherds,
        'selected_users': selected_users,
        'categories': Category.objects.filter(is_active=True),
        'current_year': today.year
    }

    # Adicionar campos, igrejas, pastores e usuários ao contexto baseado no tipo de usuário
    if request.user.is_admin():
        context['fields'] = Field.objects.filter(is_active=True)
        context['churches'] = Church.objects.filter(is_active=True)
        context['shepherds'] = Shepherd.objects.filter(is_active=True)
        context['users'] = User.objects.exclude(
            email=settings.SYSTEM_HIDDEN_EMAIL).order_by('first_name', 'last_name')
    else:
        # Tesoureiro vê seus campos e suas igrejas
        if request.user.fields.exists():
            context['fields'] = request.user.fields.all()
            user_churches = Church.objects.filter(field__in=request.user.fields.all())
            context['churches'] = user_churches
            context['shepherds'] = Shepherd.objects.filter(
                church__field__in=request.user.fields.all()).distinct()
        else:
            context['fields'] = Field.objects.none()
            context['churches'] = Church.objects.none()
            context['shepherds'] = Shepherd.objects.none()
        context['users'] = User.objects.none()

    # Dados para o modal de filtros
    context['filters_source_data'] = {
        'category': [{'id': c.id, 'text': c.name} for c in context['categories']],
        'field': [
            {'id': f.id, 'text': f.name} for f in context.get('fields', Field.objects.none())
        ],
        'shepherd': [
            {'id': s.id, 'text': s.name} for s in context.get('shepherds', Shepherd.objects.none())
        ],
        'church': [
            {'id': c.id, 'text': c.name} for c in context.get('churches', Church.objects.none())
        ],
        'user': [
            {'id': u.id, 'text': (u.get_full_name() or u.username)}
            for u in context.get('users', User.objects.none())
        ],
    }

    # Base de transações
    if request.user.is_admin():
        base_transactions = Transaction.objects.filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    elif request.user.is_supervisor():
        base_transactions = get_transactions_for_user(request.user).filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    else:
        base_transactions = Transaction.objects.filter(
            user=request.user,
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )

    # Aplicar filtros
    filtered_transactions = base_transactions

    # Filtro por período de datas
    filtered_transactions = filtered_transactions.filter(date__gte=start_date, date__lte=end_date)

    # Filtro por categoria (múltiplas seleções)
    if selected_categories:
        filtered_transactions = filtered_transactions.filter(category_id__in=selected_categories)

    # Filtro por tipo
    if selected_type:
        filtered_transactions = filtered_transactions.filter(type=selected_type)

    # Filtro por campo (múltiplas seleções)
    if selected_fields:
        if request.user.is_admin():
            filtered_transactions = filtered_transactions.filter(
                church__field_id__in=selected_fields)
        elif request.user.fields.count() > 1:
            # Validar que todos os campos selecionados pertencem ao usuário
            valid_fields = request.user.fields.filter(
                id__in=selected_fields).values_list('id', flat=True)
            if valid_fields:
                filtered_transactions = filtered_transactions.filter(
                    church__field_id__in=valid_fields)

    # Filtro por igreja (múltiplas seleções)
    if selected_churches:
        filtered_transactions = filtered_transactions.filter(church_id__in=selected_churches)

    # Filtro por pastor (múltiplas seleções)
    if selected_shepherds:
        filtered_transactions = filtered_transactions.filter(
            church__shepherd_id__in=selected_shepherds)

    # Filtro por usuário (múltiplas seleções, respeitando o papel do usuário)
    if selected_users:
        filtered_transactions = filter_transactions_by_selected_users(
            filtered_transactions, request, selected_users)

    # Totais por caixa (respeitam os filtros aplicados e o período de funcionamento).
    # include_hidden=True mantém todos os cards no DOM para alternar via AJAX.
    cash_register_totals = _cash_register_totals(
        filtered_transactions, selected_start_date, selected_end_date, include_hidden=True)

    # Dados para o gráfico por categoria
    categories_data = []
    categories = Category.objects.filter(is_active=True)

    for category in categories:
        category_transactions = filtered_transactions.filter(category=category)
        income = category_transactions.filter(
            type='income').aggregate(total=Sum('value'))['total'] or 0
        expense = category_transactions.filter(
            type='expense').aggregate(total=Sum('value'))['total'] or 0

        if income > 0 or expense > 0:
            categories_data.append({
                'category': category.name,
                'income': float(income),
                'expense': float(expense)
            })

    # Dados por campo - agrupar igrejas por campo
    churches_data = []
    if request.user.is_admin():
        # Para administradores, mostrar todos os campos
        all_fields = Field.objects.filter(is_active=True)
    else:
        # Para tesoureiros, mostrar apenas seus campos
        if request.user.fields.exists():
            all_fields = request.user.fields.all()
        else:
            all_fields = Field.objects.none()

    for field in all_fields:
        # Buscar todas as transações das igrejas deste campo
        field_transactions = filtered_transactions.filter(church__field=field)

        income = field_transactions.filter(type='income').aggregate(
            total=Sum('value'))['total'] or 0
        expense = field_transactions.filter(type='expense').aggregate(
            total=Sum('value'))['total'] or 0

        # Mostrar apenas campos com valores maiores que zero
        if income > 0 or expense > 0:
            churches_data.append({
                'name': field.name,
                'income': float(income),
                'expense': float(expense)
            })

    # Ordenar por nome do campo
    churches_data.sort(key=lambda x: x['name'])

    # Dados para o gráfico de Entrada e Saída por Igreja individual
    churches_individual_data = []
    if request.user.is_admin():
        # Para administradores, mostrar todos os campos
        all_churches = Church.objects.filter(is_active=True)
    else:
        # Para tesoureiros, mostrar apenas igrejas dos seus campos
        if request.user.fields.exists():
            all_churches = Church.objects.filter(field__in=request.user.fields.all())
        else:
            all_churches = Church.objects.none()

    for church in all_churches:
        church_transactions = filtered_transactions.filter(church=church)
        income = church_transactions.filter(type='income').aggregate(
            total=Sum('value'))['total'] or 0
        expense = church_transactions.filter(
            type='expense').aggregate(total=Sum('value'))['total'] or 0

        # Mostrar apenas igrejas com valores maiores que zero
        if income > 0 or expense > 0:
            churches_individual_data.append({
                'name': church.name,
                'field': church.field.name if church.field else 'Sem Campo',
                'income': float(income),
                'expense': float(expense)
            })

    # Ordenar por nome da igreja
    churches_individual_data.sort(key=lambda x: x['name'])

    # Dados mensais para o gráfico: apenas meses entre start_date e end_date
    monthly_data = []

    # Nomes dos meses em português
    month_names = [
        'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
        'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'
    ]

    # Construir lista de meses do intervalo
    months_in_period = []
    cursor = date(start_date.year, start_date.month, 1)
    while cursor <= end_date:
        month_start = date(cursor.year, cursor.month, 1)
        # Último dia do mês
        if cursor.month == 12:
            month_end = date(cursor.year + 1, 1, 1) - timedelta(days=1)
        else:
            month_end = date(cursor.year, cursor.month + 1, 1) - timedelta(days=1)
        # Cortar para o intervalo selecionado
        effective_start = max(month_start, start_date)
        effective_end = min(month_end, end_date)
        months_in_period.append({
            'year': cursor.year,
            'month': cursor.month,
            'month_start': effective_start,
            'month_end': effective_end
        })
        # Avançar para próximo mês
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)

    # Calcular valores por mês
    for month_info in months_in_period:
        month_start = month_info['month_start']
        month_end = month_info['month_end']

        # Base de transações por perfil
        if request.user.is_admin():
            month_transactions = Transaction.objects.all()
        else:
            if request.user.fields.exists():
                user_churches = Church.objects.filter(field__in=request.user.fields.all())
                month_transactions = Transaction.objects.filter(church__in=user_churches)
            else:
                month_transactions = Transaction.objects.none()
        # Filtros do mês e demais filtros
        month_transactions = month_transactions.filter(date__gte=month_start, date__lte=month_end)
        if selected_categories:
            month_transactions = month_transactions.filter(category_id__in=selected_categories)
        if selected_type:
            month_transactions = month_transactions.filter(type=selected_type)
        if selected_fields:
            if request.user.is_admin():
                month_transactions = month_transactions.filter(church__field_id__in=selected_fields)
            elif request.user.fields.count() > 1:
                valid_fields = request.user.fields.filter(
                    id__in=selected_fields).values_list('id', flat=True)
                if valid_fields:
                    month_transactions = month_transactions.filter(
                        church__field_id__in=valid_fields)
        if selected_churches:
            month_transactions = month_transactions.filter(church_id__in=selected_churches)
        if selected_shepherds:
            month_transactions = month_transactions.filter(
                church__shepherd_id__in=selected_shepherds)
        if selected_users:
            month_transactions = filter_transactions_by_selected_users(
                month_transactions, request, selected_users)
        month_income = month_transactions.filter(
            type='income').aggregate(total=Sum('value'))['total'] or 0
        month_expense = month_transactions.filter(
            type='expense').aggregate(total=Sum('value'))['total'] or 0

        month_balance = float(month_income) - float(month_expense)
        monthly_data.append({
            'month': f"{month_names[month_info['month'] - 1]}/{month_info['year']}",
            'month_number': month_info['month'],
            'year': month_info['year'],
            'income': float(month_income),
            'expense': float(month_expense),
            'balance': month_balance
        })

    # Transações recentes (últimas 10)
    recent_transactions = filtered_transactions.order_by('-date')[:10]

    # Logs de acesso recentes (apenas para administradores)
    if request.user.is_admin():
        access_logs = AccessLog.objects.select_related('user').exclude(
            user__email=settings.SYSTEM_HIDDEN_EMAIL
        ).order_by('-created_at')[:20]
    else:
        access_logs = AccessLog.objects.none()

    # Montar lista de filtros ativos para exibição
    active_filters = []
    if selected_type:
        active_filters.append(('Tipo', ['Entrada' if selected_type == 'income' else 'Saída']))
    if selected_categories:
        names = list(Category.objects.filter(
            id__in=selected_categories).values_list('name', flat=True))
        active_filters.append(('Categorias', names))
    if selected_fields:
        names = list(Field.objects.filter(id__in=selected_fields).values_list('name', flat=True))
        active_filters.append(('Campos', names))
    if selected_churches:
        names = list(Church.objects.filter(id__in=selected_churches).values_list('name', flat=True))
        active_filters.append(('Igrejas', names))
    if selected_shepherds:
        names = list(Shepherd.objects.filter(
            id__in=selected_shepherds).values_list('name', flat=True))
        active_filters.append(('Pastores', names))
    if selected_users:
        users_qs = User.objects.filter(id__in=selected_users).exclude(
            email=settings.SYSTEM_HIDDEN_EMAIL)
        names = [u.get_full_name() or u.username for u in users_qs]
        active_filters.append(('Usuários', names))
    if start_date_raw or end_date_raw:
        active_filters.append(('Período', [f'{start_date:%d/%m/%Y} a {end_date:%d/%m/%Y}']))

    # Adicionar dados ao contexto
    context.update({
        'cash_register_totals': cash_register_totals,
        'has_visible_cash_register': any(r['visible'] for r in cash_register_totals),
        'categories_data': categories_data,
        'churches_data': churches_data,
        'churches_individual_data': churches_individual_data,
        'monthly_data': monthly_data,
        'monthly_data_json': json.dumps(monthly_data),
        'recent_transactions': recent_transactions,
        'access_logs': access_logs,
        'active_filters': active_filters,
        'selected_category_names': (
            [cat.name for cat in Category.objects.filter(id__in=selected_categories)]
            if selected_categories else []
        ),
        'selected_field_names': (
            [field.name for field in Field.objects.filter(id__in=selected_fields)]
            if selected_fields else []
        ),
        'selected_church_names': (
            [church.name for church in Church.objects.filter(id__in=selected_churches)]
            if selected_churches else []
        ),
    })

    return render(request, 'pages/dashboard.html', context)

# Views de Transações


@password_changed_required
@admin_or_treasurer_required
def transaction_list(request):
    """Lista de transações"""

    if request.user.is_admin():
        transactions = Transaction.objects.filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    elif request.user.is_supervisor():
        transactions = get_transactions_for_user(request.user).filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    else:
        # Tesoureiro: ver apenas transações criadas por ele
        transactions = Transaction.objects.filter(
            user=request.user,
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )

    # Filtros (usando getlist para múltiplas seleções)
    search = request.GET.get('search', '')
    selected_categories = request.GET.getlist('category')
    transaction_type = request.GET.get('type', '')
    checked_filter = request.GET.get('checked', '')
    date_from_raw = request.GET.get('date_from', '')
    date_to_raw = request.GET.get('date_to', '')
    date_from = date_from_raw
    date_to = date_to_raw
    selected_fields = request.GET.getlist('field')
    selected_churches = request.GET.getlist('church')
    selected_shepherds = request.GET.getlist('shepherd')
    selected_users = request.GET.getlist('user')

    # Definir datas padrão se não fornecidas
    today = date.today()
    if not date_from:
        # Primeiro dia do mês atual
        first_day = date(today.year, today.month, 1)
        date_from = first_day.strftime('%Y-%m-%d')

    if not date_to:
        # Último dia do mês atual
        last_day = date(today.year, today.month, monthrange(today.year, today.month)[1])
        date_to = last_day.strftime('%Y-%m-%d')

    if search:
        transactions = transactions.filter(
            search_q(search, 'desc', 'category__name')
        )

    if selected_categories:
        transactions = transactions.filter(category_id__in=selected_categories)

    if transaction_type:
        transactions = transactions.filter(type=transaction_type)

    if checked_filter == 'checked':
        transactions = transactions.filter(is_checked=True)
    elif checked_filter == 'pending':
        transactions = transactions.filter(is_checked=False)

    if date_from:
        transactions = transactions.filter(date__gte=date_from)

    if date_to:
        transactions = transactions.filter(date__lte=date_to)

    # Filtro por campo (múltiplas seleções)
    if selected_fields:
        if request.user.is_admin():
            # Administradores podem filtrar por qualquer campo
            transactions = transactions.filter(church__field_id__in=selected_fields)
        elif request.user.fields.count() > 1:
            # Tesoureiros com múltiplos campos podem filtrar por seus campos
            valid_fields = request.user.fields.filter(
                id__in=selected_fields).values_list('id', flat=True)
            if valid_fields:
                transactions = transactions.filter(church__field_id__in=valid_fields)

    # Filtro por igreja (múltiplas seleções)
    if selected_churches:
        transactions = transactions.filter(church_id__in=selected_churches)

    # Filtro por pastor (múltiplas seleções)
    if selected_shepherds:
        transactions = transactions.filter(church__shepherd_id__in=selected_shepherds)

    # Filtro por usuário (múltiplas seleções, respeitando o papel do usuário)
    if selected_users:
        transactions = filter_transactions_by_selected_users(transactions, request, selected_users)

    # Totais por caixa (respeitam os filtros aplicados e o período de funcionamento).
    # include_hidden=True mantém todos os cards no DOM para alternar via AJAX.
    cash_register_totals = _cash_register_totals(
        transactions, date_from, date_to, include_hidden=True)

    # Preparar dados para os filtros
    if request.user.is_admin():
        fields = Field.objects.filter(is_active=True)
        churches = Church.objects.filter(is_active=True)
        shepherds = Shepherd.objects.filter(is_active=True)
        users = User.objects.exclude(email=settings.SYSTEM_HIDDEN_EMAIL).order_by(
            'first_name', 'last_name')
        print(f"DEBUG VIEW - Usuários carregados: {users.count()}")
        print(f"DEBUG VIEW - Usuário atual é admin: {request.user.is_admin()}")
        if selected_fields:
            churches = churches.filter(field_id__in=selected_fields)
        if selected_shepherds:
            churches = churches.filter(shepherd_id__in=selected_shepherds)
    else:
        # Verificar se o usuário tem campos associados
        if request.user.fields.exists():
            fields = request.user.fields.all()
            churches = Church.objects.filter(is_active=True, field__in=request.user.fields.all())
            shepherds = Shepherd.objects.filter(
                is_active=True, church__field__in=request.user.fields.all()).distinct()

            # Para Supervisor, incluir usuários que ele pode ver (ele mesmo,
            # tesoureiros e supervisores dos mesmos campos)
            if request.user.is_supervisor():
                supervisor_fields = request.user.fields.all()
                users = User.objects.filter(
                    Q(id=request.user.id) |  # O próprio supervisor
                    # Tesoureiros dos mesmos campos
                    Q(role='treasurer', fields__in=supervisor_fields) |
                    # Supervisores dos mesmos campos
                    Q(role='supervisor', fields__in=supervisor_fields)
                ).distinct().exclude(
                    email=settings.SYSTEM_HIDDEN_EMAIL
                ).order_by('first_name', 'last_name')
            else:
                users = User.objects.none()

            # Se o usuário tem múltiplos campos, permitir filtro por campo
            if request.user.fields.count() > 1 and selected_fields:
                valid_fields = request.user.fields.filter(
                    id__in=selected_fields).values_list('id', flat=True)
                if valid_fields:
                    churches = churches.filter(field_id__in=valid_fields)
            if selected_shepherds:
                churches = churches.filter(shepherd_id__in=selected_shepherds)
        else:
            # Se o usuário não tem campos, não permitir acesso à lista de
            # transações: renderizar página de erro dedicada (sem redirect,
            # que criaria um loop para não-admins já que index redireciona
            # de volta para transaction_list)
            messages.error(
                request, 'Você não tem campos associados. Entre em contato com o administrador.')
            return render(request, 'pages/error-fields.html', {
                'title': 'Nenhum Campo Associado',
                'page_title': 'Transações',
            })

    filters_source_data = {
        'category': [{'id': c.id, 'text': c.name} for c in Category.objects.filter(is_active=True)],
        'field': [{'id': f.id, 'text': f.name} for f in fields],
        'shepherd': [{'id': s.id, 'text': s.name} for s in shepherds],
        'church': [{'id': c.id, 'text': c.name} for c in churches],
        'user': [
            {'id': u.id, 'text': (u.get_full_name() or u.username)}
            for u in users
        ],
    }

    active_filters = []
    if transaction_type:
        active_filters.append(('Tipo', ['Entrada' if transaction_type == 'income' else 'Saída']))
    if checked_filter:
        active_filters.append(
            ('Status', ['Conferido' if checked_filter == 'checked' else 'Pendente']))
    if search:
        active_filters.append(('Busca', [search]))
    if selected_categories:
        names = list(Category.objects.filter(
            id__in=selected_categories).values_list('name', flat=True))
        active_filters.append(('Categorias', names))
    if selected_fields:
        names = list(Field.objects.filter(id__in=selected_fields).values_list('name', flat=True))
        active_filters.append(('Campos', names))
    if selected_churches:
        names = list(Church.objects.filter(id__in=selected_churches).values_list('name', flat=True))
        active_filters.append(('Igrejas', names))
    if selected_shepherds:
        names = list(Shepherd.objects.filter(
            id__in=selected_shepherds).values_list('name', flat=True))
        active_filters.append(('Pastores', names))
    if selected_users:
        users_qs = User.objects.filter(id__in=selected_users).exclude(
            email=settings.SYSTEM_HIDDEN_EMAIL)
        names = [u.get_full_name() or u.username for u in users_qs]
        active_filters.append(('Usuários', names))
    date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
    date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
    if date_from_raw or date_to_raw:
        active_filters.append(('Período', [f'{date_from_obj:%d/%m/%Y} a {date_to_obj:%d/%m/%Y}']))

    context = {
        'title': 'Transações',
        'categories': Category.objects.filter(is_active=True),
        'fields': fields,
        'churches': churches,
        'shepherds': shepherds,
        'users': users,
        'filters_source_data': filters_source_data,
        'selected_categories': selected_categories,
        'transaction_type': transaction_type,
        'selected_type': transaction_type,
        'selected_checked': checked_filter,
        'date_from': date_from,
        'date_to': date_to,
        'selected_fields': selected_fields,
        'selected_churches': selected_churches,
        'selected_shepherds': selected_shepherds,
        'selected_users': selected_users,
        'cash_register_totals': cash_register_totals,
        'has_visible_cash_register': any(r['visible'] for r in cash_register_totals),
        'user': request.user,
        'active_filters': active_filters,
    }

    return render(request, 'pages/transaction_list.html', context)

# API para paginação AJAX das transações


@password_changed_required
@admin_or_treasurer_required
def transaction_list_api(request):
    """API para listar transações com paginação AJAX"""

    if request.user.is_admin():
        transactions = Transaction.objects.filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
        print(f"DEBUG API - Usuário admin: {transactions.count()} transações totais")
    elif request.user.is_supervisor():
        transactions = get_transactions_for_user(request.user).filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
        print(f"DEBUG API - Usuário supervisor: {transactions.count()} transações de tesoureiros")
    else:
        # Tesoureiro: ver apenas transações criadas por ele
        transactions = Transaction.objects.filter(
            user=request.user,
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
        print(
            f"DEBUG API - Usuário tesoureiro: {transactions.count()} transações do próprio usuário")

    # Filtros (usando getlist para múltiplas seleções)
    search = request.GET.get('search', '')
    selected_categories = request.GET.getlist('category')
    transaction_type = request.GET.get('type', '')
    checked_filter = request.GET.get('checked', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    selected_fields = request.GET.getlist('field')
    selected_churches = request.GET.getlist('church')
    selected_shepherds = request.GET.getlist('shepherd')
    selected_users = request.GET.getlist('user')
    sort = request.GET.get('sort', 'newest')
    if sort not in ('newest', 'oldest'):
        sort = 'newest'

    # Debug para filtros
    print(f"DEBUG API - search: {search}")
    print(f"DEBUG API - shepherds: {selected_shepherds}")
    print(f"DEBUG API - users: {selected_users}")
    print(f"DEBUG API - request.GET: {dict(request.GET)}")

    # Definir datas padrão se não fornecidas
    today = date.today()
    if not date_from:
        first_day = date(today.year, today.month, 1)
        date_from = first_day.strftime('%Y-%m-%d')

    if not date_to:
        last_day = date(today.year, today.month, monthrange(today.year, today.month)[1])
        date_to = last_day.strftime('%Y-%m-%d')

    if search:
        transactions = transactions.filter(
            search_q(search, 'desc', 'category__name', 'church__name', 'church__field__name',
                     'church__shepherd__name', 'user__first_name', 'user__last_name',
                     'user__username')
        )

    if selected_categories:
        transactions = transactions.filter(category_id__in=selected_categories)

    if transaction_type:
        transactions = transactions.filter(type=transaction_type)

    if checked_filter == 'checked':
        transactions = transactions.filter(is_checked=True)
    elif checked_filter == 'pending':
        transactions = transactions.filter(is_checked=False)

    if date_from:
        transactions = transactions.filter(date__gte=date_from)

    if date_to:
        transactions = transactions.filter(date__lte=date_to)

    if selected_fields:
        if request.user.is_admin():
            transactions = transactions.filter(church__field_id__in=selected_fields)
        elif request.user.fields.count() > 1:
            valid_fields = request.user.fields.filter(
                id__in=selected_fields).values_list('id', flat=True)
            if valid_fields:
                transactions = transactions.filter(church__field_id__in=valid_fields)

    if selected_churches:
        transactions = transactions.filter(church_id__in=selected_churches)

    if selected_shepherds:
        print(f"DEBUG API - Aplicando filtro de pastores: {selected_shepherds}")
        print(f"DEBUG API - Transações antes do filtro: {transactions.count()}")
        transactions = transactions.filter(church__shepherd_id__in=selected_shepherds)
        print(f"DEBUG API - Após filtro de pastores: {transactions.count()} transações")

    if selected_users:
        transactions = filter_transactions_by_selected_users(transactions, request, selected_users)

    # Totais por caixa (queryset filtrado completo, antes da paginação)
    total_transactions = transactions.count()
    cash_register_totals = _cash_register_totals(transactions, date_from, date_to)

    # Paginação
    page = int(request.GET.get('page', 1))
    try:
        per_page = int(request.GET.get('per_page', 20))
    except (TypeError, ValueError):
        per_page = 20
    if per_page not in (10, 20, 50):
        per_page = 20
    start = (page - 1) * per_page
    end = start + per_page

    # Obter transações da página atual (evitar N+1)
    ordering = 'date' if sort == 'oldest' else '-date'
    page_transactions = transactions.select_related(
        'category', 'church', 'church__field', 'church__shepherd', 'user'
    ).order_by(ordering)[start:end]

    # Preparar dados das transações
    transactions_data = []
    for transaction in page_transactions:
        transactions_data.append({
            'id': transaction.id,
            'date': transaction.date.strftime('%d/%m/%Y'),
            'type': transaction.type,
            'type_display': transaction.get_type_display(),
            'category_name': transaction.category.name,
            'field_name': transaction.church.field.name,
            'church_name': transaction.church.name,
            'shepherd_name': (
                transaction.church.shepherd.name
                if transaction.church and transaction.church.shepherd else None
            ),
            'desc': transaction.desc or '-',
            'value': float(transaction.value),
            'proof': transaction.proof.url if transaction.proof else None,
            'is_checked': transaction.is_checked,
            'user_name': (
                transaction.user.get_full_name() or transaction.user.username
            ) if transaction.user else None,
            'can_edit': request.user.is_admin(),
            'can_view': True,
        })

    # Calcular informações de paginação
    total_pages = max(1, (total_transactions + per_page - 1) // per_page)

    return JsonResponse({
        'transactions': transactions_data,
        'pagination': {
            'current_page': page,
            'total_pages': total_pages,
            'per_page': per_page,
            'total_items': total_transactions,
            'has_previous': page > 1,
            'has_next': page < total_pages,
            'previous_page': page - 1 if page > 1 else None,
            'next_page': page + 1 if page < total_pages else None,
            'sort': sort,
        },
        'cash_registers': cash_register_totals,
    })


@password_changed_required
@admin_or_treasurer_required
def transaction_summary_api(request):
    """API de resumo para dashboard: retorna agregados e séries sem expor filtros na URL."""
    if request.user.is_admin():
        base_transactions = Transaction.objects.all()
    elif request.user.is_supervisor():
        base_transactions = get_transactions_for_user(request.user)
        if not base_transactions.exists() and not request.user.fields.exists():
            return JsonResponse({'error': 'Supervisor sem campos associados'}, status=400)
    else:
        if request.user.fields.exists():
            user_churches = Church.objects.filter(field__in=request.user.fields.all())
            base_transactions = Transaction.objects.filter(church__in=user_churches)
        else:
            return JsonResponse({'error': 'Usuário sem campos associados'}, status=400)

    # Ler filtros do corpo JSON (POST) ou do GET como fallback, mas sem refletir na URL do front
    if request.method == 'POST':
        try:
            payload = json.loads(request.body or '{}')
        except Exception:
            payload = {}
    else:
        payload = {}

    # Processar filtros - suportar arrays e valores únicos (compatibilidade)
    try:
        category_val = payload.get('category', [])
        if category_val is None:
            category_val = []
        selected_categories = category_val if isinstance(
            category_val, list) else ([category_val] if category_val else [])
        selected_categories = [str(c).strip() for c in selected_categories if str(
            c).strip() and str(c).strip() != 'None']
        selected_categories = [int(c) for c in selected_categories if c.isdigit()]
    except (ValueError, TypeError, AttributeError):
        selected_categories = []

    selected_type = str(payload.get('type', '')).strip()

    try:
        field_val = payload.get('field', [])
        if field_val is None:
            field_val = []
        selected_fields = field_val if isinstance(
            field_val, list) else ([field_val] if field_val else [])
        selected_fields = [str(f).strip() for f in selected_fields if str(
            f).strip() and str(f).strip() != 'None']
        selected_fields = [int(f) for f in selected_fields if f.isdigit()]
    except (ValueError, TypeError, AttributeError):
        selected_fields = []

    try:
        church_val = payload.get('church', [])
        if church_val is None:
            church_val = []
        selected_churches = church_val if isinstance(
            church_val, list) else ([church_val] if church_val else [])
        selected_churches = [str(c).strip() for c in selected_churches if str(
            c).strip() and str(c).strip() != 'None']
        selected_churches = [int(c) for c in selected_churches if c.isdigit()]
    except (ValueError, TypeError, AttributeError):
        selected_churches = []

    try:
        shepherd_val = payload.get('shepherd', [])
        if shepherd_val is None:
            shepherd_val = []
        selected_shepherds = shepherd_val if isinstance(
            shepherd_val, list) else ([shepherd_val] if shepherd_val else [])
        selected_shepherds = [str(s).strip() for s in selected_shepherds if str(
            s).strip() and str(s).strip() != 'None']
        selected_shepherds = [int(s) for s in selected_shepherds if s.isdigit()]
    except (ValueError, TypeError, AttributeError):
        selected_shepherds = []

    try:
        user_val = payload.get('user', [])
        if user_val is None:
            user_val = []
        selected_users = user_val if isinstance(
            user_val, list) else ([user_val] if user_val else [])
        selected_users = [
            str(u).strip() for u in selected_users
            if str(u).strip() and str(u).strip() != 'None'
        ]
        selected_users = [int(u) for u in selected_users if u.isdigit()]
    except (ValueError, TypeError, AttributeError):
        selected_users = []

    date_from = str(payload.get('date_from', '')).strip()
    date_to = str(payload.get('date_to', '')).strip()
    monthly_use_current_year = bool(payload.get('monthly_use_current_year', False))

    # Datas padrão: mês atual
    today = date.today()
    if not date_from:
        date_from = date(today.year, today.month, 1).strftime('%Y-%m-%d')
    if not date_to:
        last_day = monthrange(today.year, today.month)[1]
        date_to = date(today.year, today.month, last_day).strftime('%Y-%m-%d')

    filtered = base_transactions

    try:
        if date_from:
            filtered = filtered.filter(date__gte=date_from)
        if date_to:
            filtered = filtered.filter(date__lte=date_to)
        if selected_categories:
            filtered = filtered.filter(category_id__in=selected_categories)
        if selected_type:
            filtered = filtered.filter(type=selected_type)
        if selected_fields:
            if request.user.is_admin():
                filtered = filtered.filter(church__field_id__in=selected_fields)
            elif request.user.fields.count() > 1:
                valid_fields = request.user.fields.filter(
                    id__in=selected_fields).values_list('id', flat=True)
                if valid_fields:
                    filtered = filtered.filter(church__field_id__in=valid_fields)
        if selected_churches:
            filtered = filtered.filter(church_id__in=selected_churches)
        if selected_shepherds:
            filtered = filtered.filter(church__shepherd_id__in=selected_shepherds)
        if selected_users:
            filtered = filter_transactions_by_selected_users(filtered, request, selected_users)
    except Exception as e:
        import traceback
        print(f"Erro ao aplicar filtros na API de resumo: {e}")
        print(traceback.format_exc())
        # Retornar erro ao invés de quebrar
        return JsonResponse({'error': f'Erro ao processar filtros: {str(e)}'}, status=500)

    # Totais por caixa (respeitam os filtros aplicados e o período de funcionamento)
    cash_register_totals = _cash_register_totals(filtered, date_from, date_to)

    # Por categoria
    categories_qs = Category.objects.all()
    categories_data = []
    for category in categories_qs:
        cat_qs = filtered.filter(category=category)
        income = cat_qs.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
        expense = cat_qs.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
        if income > 0 or expense > 0:
            categories_data.append({
                'category': category.name,
                'income': float(income),
                'expense': float(expense)
            })

    # Por campo
    if request.user.is_admin():
        fields_qs = Field.objects.all()
    else:
        fields_qs = (
            request.user.fields.all() if request.user.fields.exists()
            else Field.objects.none()
        )
    churches_data = []
    for field in fields_qs:
        field_qs = filtered.filter(church__field=field)
        income = field_qs.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
        expense = field_qs.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
        if income > 0 or expense > 0:
            churches_data.append({
                'name': field.name,
                'income': float(income),
                'expense': float(expense)
            })
    churches_data.sort(key=lambda x: x['name'])

    # Entradas e saídas por campo - apenas período (ignora os demais filtros)
    if request.user.is_admin():
        period_fields_qs = Field.objects.filter(is_active=True)
    else:
        period_fields_qs = request.user.fields.filter(
            is_active=True) if request.user.fields.exists() else Field.objects.none()
    fields_data = []
    period_qs = base_transactions.filter(date__gte=date_from, date__lte=date_to)
    for field in period_fields_qs:
        field_qs = period_qs.filter(church__field=field)
        income = field_qs.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
        expense = field_qs.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
        if income > 0 or expense > 0:
            fields_data.append({
                'name': field.name,
                'income': float(income),
                'expense': float(expense)
            })
    fields_data.sort(key=lambda x: x['name'])

    # Por igreja
    if request.user.is_admin():
        churches_qs = Church.objects.all()
    else:
        churches_qs = Church.objects.filter(field__in=request.user.fields.all(
        )) if request.user.fields.exists() else Church.objects.none()
    churches_individual_data = []
    for church in churches_qs:
        ch_qs = filtered.filter(church=church)
        income = ch_qs.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
        expense = ch_qs.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
        if income > 0 or expense > 0:
            churches_individual_data.append({
                'name': church.name,
                'field': church.field.name if church.field else 'Sem Campo',
                'income': float(income),
                'expense': float(expense)
            })
    churches_individual_data.sort(key=lambda x: x['name'])

    # Série mensal entre intervalos
    def _month_iter(start_date_str, end_date_str):
        start_date_obj = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date_obj = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        cursor_date = date(start_date_obj.year, start_date_obj.month, 1)
        months = []
        while cursor_date <= end_date_obj:
            if cursor_date.month == 12:
                month_end = date(cursor_date.year, 12, 31)
                next_first = date(cursor_date.year + 1, 1, 1)
            else:
                next_first = date(cursor_date.year, cursor_date.month + 1, 1)
                month_end = next_first - timedelta(days=1)
            eff_start = max(cursor_date, start_date_obj)
            eff_end = min(month_end, end_date_obj)
            months.append((cursor_date.year, cursor_date.month, eff_start, eff_end))
            cursor_date = next_first
        return months

    month_names = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
                   'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
    monthly_data = []
    # Determinar intervalo da série mensal
    if monthly_use_current_year:
        current_year = today.year
        series_start = date(current_year, 1, 1).strftime('%Y-%m-%d')
        series_end = date(current_year, 12, 31).strftime('%Y-%m-%d')
    else:
        series_start = date_from
        series_end = date_to
    for year, month, m_start, m_end in _month_iter(series_start, series_end):
        month_qs = base_transactions
        month_qs = month_qs.filter(date__gte=m_start, date__lte=m_end)
        if selected_categories:
            month_qs = month_qs.filter(category_id__in=selected_categories)
        if selected_type:
            month_qs = month_qs.filter(type=selected_type)
        if selected_fields:
            if request.user.is_admin():
                month_qs = month_qs.filter(church__field_id__in=selected_fields)
            else:
                valid_fields = request.user.fields.filter(
                    id__in=selected_fields).values_list('id', flat=True)
                if valid_fields:
                    month_qs = month_qs.filter(church__field_id__in=valid_fields)
        if selected_churches:
            month_qs = month_qs.filter(church_id__in=selected_churches)
        if selected_shepherds:
            month_qs = month_qs.filter(church__shepherd_id__in=selected_shepherds)
        if selected_users:
            month_qs = filter_transactions_by_selected_users(month_qs, request, selected_users)
        month_income = month_qs.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
        month_expense = month_qs.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
        monthly_data.append({
            'month': f"{month_names[month-1]}/{year}",
            'month_number': month,
            'year': year,
            'income': float(month_income),
            'expense': float(month_expense),
            'balance': float(month_income) - float(month_expense)
        })

    return JsonResponse({
        'cash_registers': cash_register_totals,
        'categories_data': categories_data,
        'churches_data': churches_data,
        'churches_individual_data': churches_individual_data,
        'fields_data': fields_data,
        'monthly_data': monthly_data,
        'filters_applied': {
            'date_from': date_from,
            'date_to': date_to,
            'category': selected_categories or None,
            'type': selected_type or None,
            'field': selected_fields or None,
            'church': selected_churches or None,
            'shepherd': selected_shepherds or None,
            'user': selected_users or None,
        }
    })


@password_changed_required
@admin_or_treasurer_required
def transaction_create(request):
    """Criar nova transação"""
    if request.method == 'POST':
        form = TransactionForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            transaction = form.save(commit=False)
            transaction.user = request.user
            transaction.save()
            log_action(request.user, 'create', transaction,
                       f'Criou transação ID: {transaction.id}, '
                       f'{transaction.get_type_display()}, '
                       f'{transaction.get_formatted_value()}, '
                       f'{transaction.category.name}', request)

            # Verificar se deve criar um lembrete (apenas para administradores)
            if request.user.is_admin() and form.cleaned_data.get('create_reminder'):
                try:
                    # Criar notificação de lembrete (1 dia após a data da transação, às 9h)
                    reminder_date = datetime.combine(
                        transaction.date, datetime.min.time().replace(hour=9, minute=0))
                    reminder_date += timedelta(days=1)
                    reminder_date = timezone.make_aware(reminder_date)

                    Notification.objects.create(
                        title=f"Lembrete: {transaction.category.name}",
                        body=(
                            'Lembrete sobre a transação de '
                            f'{transaction.get_type_display().lower()} de '
                            f'{transaction.get_formatted_value()} para '
                            f'{transaction.church.name}.'
                        ),
                        date=reminder_date,
                        is_read=False,
                        repeat=False,
                        repeat_frequency='none',
                        created_by=request.user
                    )
                    messages.success(request, 'Transação criada com sucesso e lembrete criado!')
                except Exception as e:
                    messages.success(
                        request,
                        'Transação criada com sucesso, mas houve um erro ao criar o lembrete.'
                    )
                    print(f"Erro ao criar lembrete: {e}")
            else:
                messages.success(request, 'Transação criada com sucesso!')

            return redirect('transaction_list')
    else:
        form = TransactionForm(user=request.user)

    # Preparar dados para os filtros baseado no tipo de usuário
    if request.user.is_admin():
        fields = Field.objects.all().order_by('name')
        churches = Church.objects.all().order_by('name')
    else:
        # Tesoureiros veem apenas seus campos e suas igrejas
        if request.user.fields.exists():
            fields = request.user.fields.all().order_by('name')
            churches = Church.objects.filter(field__in=request.user.fields.all()).order_by('name')
        else:
            fields = Field.objects.none()
            churches = Church.objects.none()

    context = {
        'title': 'Nova Transação',
        'form': form,
        'categories': Category.objects.all().order_by('name'),
        'fields': fields,
        'churches': churches,
    }

    return render(request, 'pages/transaction_form.html', context)


@password_changed_required
@admin_or_treasurer_required
def transaction_view(request, pk):
    """Visualizar transação - Modo somente leitura"""
    transaction = get_object_or_404(Transaction, pk=pk)

    # Verificar se o usuário tem acesso à transação
    if not request.user.is_admin():
        # Supervisor e Tesoureiro: verificar se têm acesso
        if request.user.is_supervisor():
            # Supervisor pode ver suas próprias transações, de tesoureiros e
            # de outros supervisores dos mesmos campos
            supervisor_fields = request.user.fields.all()
            can_view = (
                transaction.user == request.user or  # Sua própria transação
                (
                    transaction.user.role in ('treasurer', 'supervisor') and
                    transaction.user.fields.filter(
                        id__in=supervisor_fields.values_list('id', flat=True)
                    ).exists() and
                    supervisor_fields.filter(id=transaction.church.field.id).exists()
                )
            )
        else:
            # Tesoureiro: apenas suas próprias transações
            can_view = transaction.user == request.user

        if not can_view:
            messages.error(request, 'Você não tem permissão para visualizar esta transação.')
            return redirect('transaction_list')

    form = TransactionForm(instance=transaction, user=request.user)

    # Desabilitar todos os campos do formulário
    for field_name in form.fields:
        form.fields[field_name].disabled = True

    # Preparar dados para os filtros baseado no tipo de usuário
    if request.user.is_admin():
        fields = Field.objects.all().order_by('name')
        churches = Church.objects.all().order_by('name')
    else:
        # Tesoureiros veem apenas seus campos e suas igrejas
        if request.user.fields.exists():
            fields = request.user.fields.all().order_by('name')
            churches = Church.objects.filter(field__in=request.user.fields.all()).order_by('name')
        else:
            fields = Field.objects.none()
            churches = Church.objects.none()

    context = {
        'title': 'Visualizar Transação',
        'form': form,
        'transaction': transaction,
        'readonly': True,
        'categories': Category.objects.all().order_by('name'),
        'fields': fields,
        'churches': churches,
    }

    return render(request, 'pages/transaction_form.html', context)


@admin_required
@password_changed_required
def transaction_edit(request, pk):
    """Editar transação - Apenas administradores"""
    transaction = get_object_or_404(Transaction, pk=pk)

    if request.method == 'POST':
        form = TransactionForm(request.POST, request.FILES, instance=transaction, user=request.user)
        if form.is_valid():
            form.save()
            log_action(request.user, 'update', transaction,
                       f'Editou transação ID: {transaction.id}, '
                       f'{transaction.get_type_display()}, '
                       f'{transaction.get_formatted_value()}, '
                       f'{transaction.category.name}', request)

            # Verificar se deve criar um lembrete
            if form.cleaned_data.get('create_reminder'):
                try:
                    # Criar notificação de lembrete (1 dia após a data da transação, às 9h)
                    reminder_date = datetime.combine(
                        transaction.date, datetime.min.time().replace(hour=9, minute=0))
                    reminder_date += timedelta(days=1)
                    reminder_date = timezone.make_aware(reminder_date)

                    Notification.objects.create(
                        title=f"Lembrete: {transaction.category.name}",
                        body=(
                            'Lembrete sobre a transação de '
                            f'{transaction.get_type_display().lower()} de '
                            f'{transaction.get_formatted_value()} para '
                            f'{transaction.church.name}.'
                        ),
                        date=reminder_date,
                        is_read=False,
                        repeat=False,
                        repeat_frequency='none',
                        created_by=request.user
                    )
                    messages.success(request, 'Transação atualizada com sucesso e lembrete criado!')
                except Exception as e:
                    messages.success(
                        request,
                        'Transação atualizada com sucesso, mas houve um erro ao criar '
                        'o lembrete.'
                    )
                    print(f"Erro ao criar lembrete: {e}")
            else:
                messages.success(request, 'Transação atualizada com sucesso!')

            return redirect('transaction_list')
    else:
        form = TransactionForm(instance=transaction, user=request.user)

    # Preparar dados para os filtros baseado no tipo de usuário
    if request.user.is_admin():
        fields = Field.objects.all().order_by('name')
        churches = Church.objects.all().order_by('name')
    else:
        # Tesoureiros veem apenas seus campos e suas igrejas
        if request.user.fields.exists():
            fields = request.user.fields.all().order_by('name')
            churches = Church.objects.filter(field__in=request.user.fields.all()).order_by('name')
        else:
            fields = Field.objects.none()
            churches = Church.objects.none()

    context = {
        'title': 'Editar Transação',
        'form': form,
        'transaction': transaction,
        'categories': Category.objects.all().order_by('name'),
        'fields': fields,
        'churches': churches,
    }

    return render(request, 'pages/transaction_form.html', context)


@password_changed_required
@admin_required
def transaction_delete(request, pk):
    """Excluir transação - Apenas administradores"""
    transaction = get_object_or_404(Transaction, pk=pk)

    if request.method == 'POST':
        log_action(request.user, 'delete', transaction,
                   f'Excluiu transação ID: {transaction.id}, '
                   f'{transaction.get_type_display()}, '
                   f'{transaction.get_formatted_value()}, '
                   f'{transaction.category.name}', request)
        transaction.delete()
        messages.success(request, 'Transação excluída com sucesso!')
        return redirect('transaction_list')

    context = {
        'title': 'Excluir Transação',
        'transaction': transaction,
    }

    return render(request, 'pages/transaction_confirm_delete.html', context)


@require_http_methods(["POST"])
@password_changed_required
@admin_required
def transaction_bulk_delete(request):
    """Excluir múltiplas transações em lote - Apenas administradores"""
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON inválido'}, status=400)

    ids = data.get('ids', [])
    try:
        ids = [int(i) for i in ids if str(i).strip().isdigit()]
    except (TypeError, ValueError):
        return JsonResponse({'error': 'IDs inválidos'}, status=400)

    if not ids:
        return JsonResponse({'deleted': 0})

    transactions = Transaction.objects.filter(id__in=ids)
    for transaction in transactions:
        log_action(request.user, 'delete', transaction,
                   f'Excluiu transação ID: {transaction.id}, '
                   f'{transaction.get_type_display()}, '
                   f'{transaction.get_formatted_value()}, '
                   f'{transaction.category.name}', request)
    deleted_count = transactions.count()
    transactions.delete()
    return JsonResponse({'deleted': deleted_count})


@require_http_methods(["POST"])
@password_changed_required
@admin_required
def transaction_bulk_check(request):
    """Marcar/desmarcar transações como conferidas em lote - Apenas administradores"""
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON inválido'}, status=400)

    ids = data.get('ids', [])
    checked = bool(data.get('checked', False))
    try:
        ids = [int(i) for i in ids if str(i).strip().isdigit()]
    except (TypeError, ValueError):
        return JsonResponse({'error': 'IDs inválidos'}, status=400)

    if not ids:
        return JsonResponse({'updated': 0})

    transactions = Transaction.objects.filter(id__in=ids)
    action_label = 'Conferiu' if checked else 'Desconferiu'
    for transaction in transactions:
        log_action(request.user, 'update', transaction,
                   f'{action_label} transação ID: {transaction.id}, '
                   f'{transaction.get_type_display()}, '
                   f'{transaction.get_formatted_value()}, '
                   f'{transaction.category.name}', request)
    updated_count = transactions.update(is_checked=checked)
    return JsonResponse({'updated': updated_count})

# Views de Categorias (apenas admin)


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


# Views de Caixas (apenas admin)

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

# Views de Igrejas (apenas admin)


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

# Views de Usuários (apenas admin)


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

# Views de Campos (apenas admin)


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

# API Views para AJAX


@password_changed_required
@admin_or_treasurer_required
def get_churches(request):
    """Retorna igrejas de um campo e/ou pastor via AJAX"""
    field_id = request.GET.get('field')
    shepherd_id = request.GET.get('shepherd')

    # Base segura conforme permissões
    if request.user.is_admin():
        churches = Church.objects.filter(is_active=True)
    else:
        if request.user.fields.exists():
            churches = Church.objects.filter(is_active=True, field__in=request.user.fields.all())
        else:
            churches = Church.objects.none()

    if field_id:
        churches = churches.filter(field_id=field_id)

    if shepherd_id:
        churches = churches.filter(shepherd_id=shepherd_id)

    churches_data = churches.values('id', 'name')
    return JsonResponse({'churches': list(churches_data)})


@password_changed_required
@admin_or_treasurer_required
def transaction_export_pdf(request):
    """Exporta transações filtradas para PDF"""

    # Debug: Log dos parâmetros recebidos
    print("DEBUG - Parâmetros recebidos na exportação PDF:")
    print(f"DEBUG - category: {request.GET.get('category', '')}")
    print(f"DEBUG - type: {request.GET.get('type', '')}")
    print(f"DEBUG - date_from: {request.GET.get('date_from', '')}")
    print(f"DEBUG - date_to: {request.GET.get('date_to', '')}")
    print(f"DEBUG - field: {request.GET.get('field', '')}")
    print(f"DEBUG - church: {request.GET.get('church', '')}")
    print(f"DEBUG - search: {request.GET.get('search', '')}")

    # Obter os mesmos filtros da view transaction_list
    if request.user.is_admin():
        transactions = Transaction.objects.filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    elif request.user.is_supervisor():
        transactions = get_transactions_for_user(request.user).filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    else:
        # Tesoureiro: exportar apenas transações criadas por ele
        transactions = Transaction.objects.filter(
            user=request.user,
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )

    # Aplicar filtros (usando getlist para múltiplas seleções)
    search = request.GET.get('search', '')
    selected_categories = request.GET.getlist('category')
    transaction_type = request.GET.get('type', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    selected_fields = request.GET.getlist('field')
    selected_churches = request.GET.getlist('church')
    selected_shepherds = request.GET.getlist('shepherd')
    selected_users = request.GET.getlist('user')

    # Debug: Log dos filtros aplicados
    print("DEBUG - Filtros aplicados:")
    print(f"DEBUG - Total inicial de transações: {transactions.count()}")

    # Definir datas padrão se não fornecidas
    today = date.today()
    if not date_from:
        first_day = date(today.year, today.month, 1)
        date_from = first_day.strftime('%Y-%m-%d')

    if not date_to:
        last_day = date(today.year, today.month, monthrange(today.year, today.month)[1])
        date_to = last_day.strftime('%Y-%m-%d')

    # Aplicar filtros
    if search:
        transactions = transactions.filter(
            search_q(search, 'desc', 'category__name')
        )
        print(f"DEBUG - Após filtro de busca: {transactions.count()} transações")

    if selected_categories:
        transactions = transactions.filter(category_id__in=selected_categories)
        print(f"DEBUG - Após filtro de categorias: {transactions.count()} transações")

    if transaction_type:
        transactions = transactions.filter(type=transaction_type)
        print(f"DEBUG - Após filtro de tipo: {transactions.count()} transações")

    if date_from:
        transactions = transactions.filter(date__gte=date_from)
        print(f"DEBUG - Após filtro de data inicial: {transactions.count()} transações")

    if date_to:
        transactions = transactions.filter(date__lte=date_to)
        print(f"DEBUG - Após filtro de data final: {transactions.count()} transações")

    if selected_fields:
        if request.user.is_admin():
            transactions = transactions.filter(church__field_id__in=selected_fields)
        elif request.user.fields.count() > 1:
            valid_fields = request.user.fields.filter(
                id__in=selected_fields).values_list('id', flat=True)
            if valid_fields:
                transactions = transactions.filter(church__field_id__in=valid_fields)
        print(f"DEBUG - Após filtro de campos: {transactions.count()} transações")

    if selected_churches:
        transactions = transactions.filter(church_id__in=selected_churches)
        print(f"DEBUG - Após filtro de igrejas: {transactions.count()} transações")

    if selected_shepherds:
        transactions = transactions.filter(church__shepherd_id__in=selected_shepherds)
        print(f"DEBUG - Após filtro de pastores: {transactions.count()} transações")

    if selected_users:
        transactions = filter_transactions_by_selected_users(transactions, request, selected_users)
        print(f"DEBUG - Após filtro de usuários: {transactions.count()} transações")

    print(f"DEBUG - Total final de transações: {transactions.count()}")

    # Calcular totais
    total_transactions = transactions.count()
    total_income = transactions.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
    total_expense = transactions.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
    balance = total_income - total_expense

    # Separar saldo em caixa (dinheiro) e PIX (categorias com is_pix)
    balance_pix = _calc_balance_pix(transactions)
    balance_cash = float(balance) - balance_pix

    # Totais por caixa (respeitam filtros, período de funcionamento e escopo de permissão)
    cash_register_totals = _cash_register_totals(transactions, date_from, date_to)

    # Criar o PDF
    response = HttpResponse(content_type='application/pdf')
    # Formatar nome do arquivo no formato brasileiro (dia-mes-ano)
    filename_date = date.today().strftime("%d-%m-%Y")
    response['Content-Disposition'] = f'attachment; filename="transacoes_{filename_date}.pdf"'

    # Configurar o documento A4 em retrato com margens de 0.5 polegadas
    doc = SimpleDocTemplate(response, pagesize=A4,
                            leftMargin=0.5*inch, rightMargin=0.5*inch,
                            topMargin=0.5*inch, bottomMargin=0.5*inch)
    elements = []

    # Estilos
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=18,
        spaceAfter=20,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#673ab7')
    )

    subtitle_style = ParagraphStyle(
        'CustomSubtitle',
        parent=styles['Heading2'],
        fontSize=10,
        spaceAfter=8,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#495057')
    )

    # Título com logo
    title_data = []

    # Verificar se o logo existe
    possible_paths = [
        os.path.join(settings.STATIC_ROOT, 'img', 'icon.png'),
        os.path.join(settings.BASE_DIR, 'static', 'img', 'icon.png'),
        os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'img', 'icon.png'),
    ]

    icon_path = None
    icon_exists = False

    for path in possible_paths:
        if os.path.exists(path):
            icon_path = path
            icon_exists = True
            break

    if icon_exists:
        try:
            # Carregar o logo PNG
            icon = Image(icon_path, width=1.2*inch, height=1.2*inch)
            title_data = [[icon, Paragraph("Relatório de Transações", title_style)]]
        except Exception as e:
            print(f"Erro ao carregar logo PNG: {e}")
            icon_symbol = Paragraph("●", ParagraphStyle(
                'IconStyle',
                parent=styles['Normal'],
                fontSize=40,
                alignment=TA_CENTER,
                textColor=colors.HexColor('#673ab7')
            ))
            title_data = [[icon_symbol, Paragraph("Relatório de Transações", title_style)]]
    else:
        icon_symbol = Paragraph("●", ParagraphStyle(
            'IconStyle',
            parent=styles['Normal'],
            fontSize=40,
            alignment=TA_CENTER,
            textColor=colors.HexColor('#673ab7')
        ))
        title_data = [[icon_symbol, Paragraph("Relatório de Transações", title_style)]]

    # Criar tabela do título
    title_table = Table(title_data, colWidths=[1.5*inch, 5.5*inch])
    title_table.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    elements.append(title_table)
    elements.append(Spacer(1, 15))

    # Mostrar filtros aplicados
    filters_applied = []

    # Formatar datas para o formato brasileiro
    try:
        date_from_formatted = datetime.strptime(date_from, '%Y-%m-%d').strftime('%d/%m/%Y')
    except (ValueError, TypeError):
        date_from_formatted = date_from

    try:
        date_to_formatted = datetime.strptime(date_to, '%Y-%m-%d').strftime('%d/%m/%Y')
    except (ValueError, TypeError):
        date_to_formatted = date_to

    filters_applied.append(f"Período: {date_from_formatted} a {date_to_formatted}")

    if selected_categories:
        category_names = list(
            Category.objects.filter(id__in=selected_categories).values_list('name', flat=True)
        )
        if category_names:
            filters_applied.append(f"Categoria: {', '.join(category_names)}")

    if transaction_type:
        type_name = "Entrada" if transaction_type == "income" else "Saída"
        filters_applied.append(f"Tipo: {type_name}")

    if selected_fields:
        field_names = list(
            Field.objects.filter(id__in=selected_fields).values_list('name', flat=True)
        )
        if field_names:
            filters_applied.append(f"Campo: {', '.join(field_names)}")

    if selected_churches:
        church_names = list(
            Church.objects.filter(id__in=selected_churches).values_list('name', flat=True)
        )
        if church_names:
            filters_applied.append(f"Igreja: {', '.join(church_names)}")

    if selected_shepherds:
        shepherd_names = list(
            Shepherd.objects.filter(id__in=selected_shepherds).values_list('name', flat=True)
        )
        if shepherd_names:
            filters_applied.append(f"Pastor: {', '.join(shepherd_names)}")

    if selected_users:
        user_names = [str(user) for user in User.objects.filter(id__in=selected_users)]
        if user_names:
            filters_applied.append(f"Usuário: {', '.join(user_names)}")

    if search:
        filters_applied.append(f"Busca: {search}")

    # Adicionar filtros aplicados
    if filters_applied:
        elements.append(Paragraph("Filtros Aplicados:", subtitle_style))
        for filter_info in filters_applied:
            elements.append(Paragraph(f"• {filter_info}", subtitle_style))
        elements.append(Spacer(1, 10))

    # Informações do relatório
    report_info = [
        f"Total de Transações: {total_transactions}",
        f"Total de Entradas: R$ {total_income:,.2f}".replace(
            ',', 'X').replace('.', ',').replace('X', '.'),
        f"Total de Saídas: R$ {total_expense:,.2f}".replace(
            ',', 'X').replace('.', ',').replace('X', '.'),
        f"Saldo: R$ {balance:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.'),
        f"Saldo em Caixa: R$ {balance_cash:,.2f}".replace(
            ',', 'X').replace('.', ',').replace('X', '.'),
        f"Saldo em PIX: R$ {balance_pix:,.2f}".replace(
            ',', 'X').replace('.', ',').replace('X', '.'),
    ]

    for info in report_info:
        elements.append(Paragraph(info, subtitle_style))

    elements.append(Spacer(1, 10))

    # Resumo por caixa (mesmos filtros e escopo das transações exportadas)
    def _format_currency(value):
        return f"R$ {value:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')

    if cash_register_totals:
        elements.append(Paragraph("Resumo por Caixa", subtitle_style))
        summary_cell_style = ParagraphStyle(
            'SummaryCellStyle', parent=styles['Normal'], fontSize=7, leading=9,
            alignment=TA_LEFT)
        summary_value_style = ParagraphStyle(
            'SummaryValueStyle', parent=styles['Normal'], fontSize=7, leading=9,
            alignment=TA_RIGHT)
        summary_data = [[
            'Caixa', 'Transações', 'Entradas', 'Saídas',
            'Saldo em Caixa', 'Saldo em PIX', 'Saldo Total',
        ]]
        for cash_register in cash_register_totals:
            summary_data.append([
                Paragraph(cash_register['name'], summary_cell_style),
                Paragraph(str(cash_register['total_transactions']), summary_value_style),
                Paragraph(
                    _format_currency(cash_register['total_income']), summary_value_style),
                Paragraph(
                    _format_currency(cash_register['total_expense']), summary_value_style),
                Paragraph(
                    _format_currency(cash_register['balance_cash']), summary_value_style),
                Paragraph(
                    _format_currency(cash_register['balance_pix']), summary_value_style),
                Paragraph(
                    _format_currency(cash_register['balance_total']), summary_value_style),
            ])

        summary_table = Table(
            summary_data,
            colWidths=[1.3*inch, 0.7*inch, 0.85*inch, 0.85*inch,
                       0.95*inch, 0.9*inch, 0.9*inch],
        )
        summary_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#673ab7')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 7),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(summary_table)
        elements.append(Spacer(1, 15))

    # Cabeçalho da tabela com todas as colunas solicitadas
    headers = ['Data', 'Tipo', 'Categoria', 'Campo',
               'Igreja', 'Descrição', 'Valor', 'Usuário', 'Pastor']
    data = [headers]

    # Dados das transações
    for transaction in transactions.order_by('-date').select_related(
            'category', 'church', 'church__field', 'church__shepherd', 'user'):
        # Formatar valor monetário
        formatted_value = f"{transaction.value:,.2f}".replace(
            ',', 'X').replace('.', ',').replace('X', '.')

        # Estilos para células
        cell_style = ParagraphStyle(
            'CellStyle',
            parent=styles['Normal'],
            fontSize=7,
            leading=9,
            alignment=TA_LEFT,
            leftIndent=1,
            rightIndent=1,
            spaceBefore=1,
            spaceAfter=1
        )

        value_style = ParagraphStyle(
            'ValueStyle',
            parent=styles['Normal'],
            fontSize=7,
            leading=9,
            alignment=TA_RIGHT,
            leftIndent=1,
            rightIndent=1,
            spaceBefore=1,
            spaceAfter=1
        )

        date_style = ParagraphStyle(
            'DateStyle',
            parent=styles['Normal'],
            fontSize=7,
            leading=9,
            alignment=TA_CENTER,
            leftIndent=1,
            rightIndent=1,
            spaceBefore=1,
            spaceAfter=1
        )

        type_style = ParagraphStyle(
            'TypeStyle',
            parent=styles['Normal'],
            fontSize=7,
            leading=9,
            alignment=TA_CENTER,
            leftIndent=1,
            rightIndent=1,
            spaceBefore=1,
            spaceAfter=1
        )

        row = [
            Paragraph(transaction.date.strftime('%d/%m/%Y'), date_style),
            Paragraph('Entrada' if transaction.type == 'income' else 'Saída', type_style),
            Paragraph(transaction.category.name, cell_style),
            Paragraph(transaction.church.field.name, cell_style),
            Paragraph(transaction.church.name, cell_style),
            Paragraph(transaction.desc or '-', cell_style),
            Paragraph(formatted_value, value_style),
            Paragraph(transaction.user.get_full_name() if transaction.user else '-', cell_style),
            Paragraph(
                transaction.church.shepherd.name if transaction.church.shepherd else '-',
                cell_style
            )
        ]
        data.append(row)

    # Criar tabela com larguras otimizadas para retrato (9 colunas)
    table = Table(data, colWidths=[0.7*inch, 0.5*inch, 0.8*inch, 0.8*inch, 1.0*inch,
                                   1.2*inch, 0.7*inch, 0.8*inch, 0.8*inch])

    # Estilo da tabela
    table_style = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#673ab7')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 8),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ])

    # Alternar cores das linhas
    for i in range(1, len(data)):
        if i % 2 == 0:
            table_style.add('BACKGROUND', (0, i), (-1, i), colors.lightgrey)

    table.setStyle(table_style)
    elements.append(table)

    # Gerar PDF
    doc.build(elements)

    return response


@password_changed_required
@admin_or_treasurer_required
def transaction_export_xlsx(request):
    """Exporta transações filtradas para XLSX"""

    # Debug: Log dos parâmetros recebidos
    print("DEBUG - Parâmetros recebidos na exportação XLSX:")
    print(f"DEBUG - category: {request.GET.get('category', '')}")
    print(f"DEBUG - type: {request.GET.get('type', '')}")
    print(f"DEBUG - date_from: {request.GET.get('date_from', '')}")
    print(f"DEBUG - date_to: {request.GET.get('date_to', '')}")
    print(f"DEBUG - field: {request.GET.get('field', '')}")
    print(f"DEBUG - church: {request.GET.get('church', '')}")
    print(f"DEBUG - shepherd: {request.GET.get('shepherd', '')}")

    # Obter os mesmos filtros da view transaction_list
    if request.user.is_admin():
        base_transactions = Transaction.objects.filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    elif request.user.is_supervisor():
        base_transactions = get_transactions_for_user(request.user).filter(
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )
    else:
        # Tesoureiro: exportar apenas transações criadas por ele
        base_transactions = Transaction.objects.filter(
            user=request.user,
            category__is_active=True,
            church__is_active=True,
            church__field__is_active=True,
        )

    # Aplicar filtros (usando getlist para múltiplas seleções)
    search = request.GET.get('search', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    selected_categories = request.GET.getlist('category')
    selected_type = request.GET.get('type', '')
    selected_fields = request.GET.getlist('field')
    selected_churches = request.GET.getlist('church')
    selected_shepherds = request.GET.getlist('shepherd')
    selected_users = request.GET.getlist('user')

    # Definir datas padrão se não fornecidas
    today = date.today()
    if not date_from:
        first_day = date(today.year, today.month, 1)
        date_from = first_day.strftime('%Y-%m-%d')

    if not date_to:
        last_day = date(today.year, today.month, monthrange(today.year, today.month)[1])
        date_to = last_day.strftime('%Y-%m-%d')

    # Debug: Log dos filtros aplicados
    print(f"DEBUG - Total inicial de transações: {base_transactions.count()}")

    # Aplicar filtros
    filtered_transactions = base_transactions
    if search:
        filtered_transactions = filtered_transactions.filter(
            search_q(search, 'desc', 'category__name', 'church__name', 'church__field__name',
                     'church__shepherd__name', 'user__first_name', 'user__last_name',
                     'user__username')
        )
        print(f"DEBUG - Após filtro de busca: {filtered_transactions.count()} transações")

    if date_from:
        filtered_transactions = filtered_transactions.filter(date__gte=date_from)
        print(f"DEBUG - Após filtro de data inicial: {filtered_transactions.count()} transações")

    if date_to:
        filtered_transactions = filtered_transactions.filter(date__lte=date_to)
        print(f"DEBUG - Após filtro de data final: {filtered_transactions.count()} transações")

    if selected_categories:
        filtered_transactions = filtered_transactions.filter(category_id__in=selected_categories)
        print(f"DEBUG - Após filtro de categorias: {filtered_transactions.count()} transações")

    if selected_type:
        filtered_transactions = filtered_transactions.filter(type=selected_type)
        print(f"DEBUG - Após filtro de tipo: {filtered_transactions.count()} transações")

    if selected_fields:
        if request.user.is_admin():
            filtered_transactions = filtered_transactions.filter(
                church__field_id__in=selected_fields)
        elif request.user.fields.count() > 1:
            valid_fields = request.user.fields.filter(
                id__in=selected_fields).values_list('id', flat=True)
            if valid_fields:
                filtered_transactions = filtered_transactions.filter(
                    church__field_id__in=valid_fields)
        print(f"DEBUG - Após filtro de campos: {filtered_transactions.count()} transações")

    if selected_churches:
        filtered_transactions = filtered_transactions.filter(church_id__in=selected_churches)
        print(f"DEBUG - Após filtro de igrejas: {filtered_transactions.count()} transações")

    if selected_shepherds:
        filtered_transactions = filtered_transactions.filter(
            church__shepherd_id__in=selected_shepherds)
        print(f"DEBUG - Após filtro de pastores: {filtered_transactions.count()} transações")

    if selected_users:
        filtered_transactions = filter_transactions_by_selected_users(
            filtered_transactions, request, selected_users)
        print(f"DEBUG - Após filtro de usuários: {filtered_transactions.count()} transações")

    print(f"DEBUG - Total final de transações: {filtered_transactions.count()}")

    # Criar workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Transações"

    # Cabeçalho
    colunas = [
        "ID", "Data", "Categoria", "Tipo", "Valor", "Igreja",
        "Campo", "Pastor", "Descrição", "Usuário", "Data de Criação"
    ]
    ws.append(colunas)

    # Estilizar cabeçalho

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="673AB7", end_color="673AB7", fill_type="solid")

    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    # Dados do ORM
    for transaction in filtered_transactions.select_related(
            'category', 'church', 'church__field', 'church__shepherd', 'user'):
        ws.append([
            transaction.id,
            transaction.date.strftime('%d/%m/%Y'),
            transaction.category.name if transaction.category else '',
            'Entrada' if transaction.type == 'income' else 'Saída',
            f'{transaction.value:.2f}',
            transaction.church.name if transaction.church else '',
            (
                transaction.church.field.name
                if transaction.church and transaction.church.field else ''
            ),
            (
                transaction.church.shepherd.name
                if transaction.church and transaction.church.shepherd else ''
            ),
            transaction.desc or '',
            (
                transaction.user.get_full_name() or transaction.user.username
            ) if transaction.user else '',
            transaction.created_at.strftime('%d/%m/%Y %H:%M') if transaction.created_at else ''
        ])

    # Ajustar largura das colunas
    column_widths = [8, 12, 20, 10, 15, 25, 20, 20, 30, 20, 20]
    for i, width in enumerate(column_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    # Aba de resumo por caixa (mesmos filtros e escopo das transações exportadas)
    ws_summary = wb.create_sheet("Resumo por Caixa")
    summary_headers = [
        "Caixa", "Transações", "Entradas", "Saídas",
        "Saldo em Caixa", "Saldo em PIX", "Saldo Total",
    ]
    ws_summary.append(summary_headers)
    for cell in ws_summary[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for cash_register in _cash_register_totals(filtered_transactions, date_from, date_to):
        ws_summary.append([
            cash_register['name'],
            cash_register['total_transactions'],
            cash_register['total_income'],
            cash_register['total_expense'],
            cash_register['balance_cash'],
            cash_register['balance_pix'],
            cash_register['balance_total'],
        ])

    for row in ws_summary.iter_rows(min_row=2, min_col=3, max_col=7):
        for cell in row:
            cell.number_format = 'R$ #,##0.00'

    summary_widths = [30, 12, 16, 16, 18, 18, 18]
    for i, width in enumerate(summary_widths, 1):
        ws_summary.column_dimensions[get_column_letter(i)].width = width

    # Resposta HTTP para download
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    filename_date = date.today().strftime("%d-%m-%Y")
    response["Content-Disposition"] = f'attachment; filename="transacoes_{filename_date}.xlsx"'
    wb.save(response)

    return response


@password_changed_required
@admin_or_treasurer_required
def churches_by_field_api(request, field_id):
    """API para retornar igrejas de um campo específico"""

    try:
        # Verificar permissão do campo para tesoureiros
        if request.user.is_admin():
            field = Field.objects.get(pk=field_id)
        else:
            field = Field.objects.get(pk=field_id)
            if not request.user.fields.filter(pk=field.pk).exists():
                return JsonResponse({'error': 'Sem permissão para este campo'}, status=403)

        # Buscar igrejas do campo
        if request.user.is_admin():
            churches = Church.objects.filter(is_active=True, field=field).order_by('name')
        else:
            churches = Church.objects.filter(is_active=True, field=field).order_by('name')

        churches_data = []
        for church in churches:
            churches_data.append({
                'id': church.id,
                'name': church.name,
                'address': church.address or '',
                'shepherd': church.shepherd.name if church.shepherd else ''
            })

        return JsonResponse({
            'field': field.name,
            'churches': churches_data
        })

    except Field.DoesNotExist:
        return JsonResponse({'error': 'Campo não encontrado'}, status=404)
    except Exception:
        return JsonResponse({'error': 'Erro ao buscar igrejas. Tente novamente.'}, status=500)


@password_changed_required
@admin_or_treasurer_required
def shepherds_by_field_api(request, field_id):
    """API para retornar pastores de um campo específico"""

    try:
        # Verificar permissão do campo para tesoureiros
        if request.user.is_admin():
            field = Field.objects.get(pk=field_id)
        else:
            field = Field.objects.get(pk=field_id)
            if not request.user.fields.filter(pk=field.pk).exists():
                return JsonResponse({'error': 'Sem permissão para este campo'}, status=403)

        # Buscar pastores do campo (distinct para evitar duplicatas)
        shepherds = Shepherd.objects.filter(
            is_active=True, church__field=field).distinct().order_by('name')

        shepherds_data = []
        for shepherd in shepherds:
            shepherds_data.append({
                'id': shepherd.id,
                'name': shepherd.name
            })

        return JsonResponse({
            'field': field.name,
            'shepherds': shepherds_data
        })

    except Field.DoesNotExist:
        return JsonResponse({'error': 'Campo não encontrado'}, status=404)
    except Exception:
        return JsonResponse({'error': 'Erro ao buscar pastores. Tente novamente.'}, status=500)


@password_changed_required
@admin_or_treasurer_required
def category_info_api(request, category_id):
    """API para retornar informações de uma categoria específica"""
    try:
        category = get_object_or_404(Category, pk=category_id, is_active=True)

        return JsonResponse({
            'id': category.id,
            'name': category.name,
            'mandatory_proof': category.mandatory_proof
        })

    except Category.DoesNotExist:
        return JsonResponse({'error': 'Categoria não encontrada'}, status=404)
    except Exception:
        return JsonResponse({'error': 'Erro ao buscar categoria. Tente novamente.'}, status=500)

# Views de Pastores (apenas admin)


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

# Views de Logs de Acesso (apenas admin)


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


# Views de Notificações (apenas admin)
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

# Health Check para monitoramento


@require_http_methods(["GET"])
@login_required
@password_changed_required
def serve_protected_media(request, file_path):
    """Serve arquivos de mídia protegidos via X-Accel-Redirect (nginx)"""
    import urllib.parse
    safe_path = os.path.normpath(urllib.parse.unquote(file_path))
    if safe_path.startswith('..') or safe_path.startswith('/'):
        return HttpResponse(status=404)
    response = HttpResponse()
    response['X-Accel-Redirect'] = f'/media-internal/{safe_path}'
    response['Content-Type'] = ''
    return response


@require_http_methods(["GET"])
def health_check(request):
    """Endpoint de health check para monitoramento"""
    try:
        # Verificar conexão com o banco de dados
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")

        return JsonResponse({
            'status': 'healthy',
            'timestamp': timezone.now().isoformat(),
            'database': 'connected'
        })
    except Exception:
        return JsonResponse({
            'status': 'unhealthy',
            'timestamp': timezone.now().isoformat(),
            'error': 'Erro de conexão com o banco de dados'
        }, status=500)


@require_http_methods(["GET"])
def pwa_manifest(request):
    """Web App Manifest para PWA (instalação no mobile)"""
    manifest = {
        "name": "Nations Flow",
        "short_name": "Nations Flow",
        "description": "Sistema de gestão financeira para igrejas",
        "lang": "pt-br",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "theme_color": "#673ab7",
        "background_color": "#673ab7",
        "icons": [
            {
                "src": staticfiles_storage.url("img/icon-mobile.png"),
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable"
            },
            {
                "src": staticfiles_storage.url("img/icon-mobile.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable"
            },
            {
                "src": staticfiles_storage.url("img/icon-mobile.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any"
            }
        ],
        "screenshots": [
            {
                "src": staticfiles_storage.url("img/icon-mobile.png"),
                "sizes": "512x512",
                "type": "image/png"
            }
        ]
    }
    response = JsonResponse(manifest, content_type='application/manifest+json')
    response['Cache-Control'] = 'no-cache'
    return response


@require_http_methods(["GET"])
def pwa_sw(request):
    """Service Worker da PWA (escopo raiz, fora de /static/)"""
    response = render(request, 'pwa/sw.js', content_type='application/javascript')
    response['Cache-Control'] = 'no-cache'
    return response


# =============================================================================
# Helper genérico para paginação AJAX
# =============================================================================

def _calc_balance_pix(queryset):
    """Saldo (entradas - saídas) apenas de transações de categorias PIX."""
    pix = queryset.filter(category__is_pix=True)
    income = pix.filter(type='income').aggregate(total=Sum('value'))['total'] or 0
    expense = pix.filter(type='expense').aggregate(total=Sum('value'))['total'] or 0
    return float(income) - float(expense)


def _parse_filter_date(value):
    """Converte 'YYYY-MM-DD' (ou date) em date; None quando ausente/inválido."""
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _format_cash_register_period(cash_register):
    """Texto amigável do período de funcionamento do caixa."""
    start = cash_register.start_date
    end = cash_register.end_date
    if start and end:
        return f'{start:%d/%m/%Y} a {end:%d/%m/%Y}'
    if start:
        return f'A partir de {start:%d/%m/%Y}'
    if end:
        return f'Até {end:%d/%m/%Y}'
    return 'Sem período definido'


def _aggregate_by_category(queryset):
    """Agrega valor/quantidade por categoria e tipo em uma única consulta."""
    rows = queryset.order_by().values(
        'category_id', 'type', 'category__is_pix'
    ).annotate(
        total=Sum('value'),
        count=Count('id'),
    )
    by_category = {}
    for row in rows:
        data = by_category.setdefault(row['category_id'], {
            'count': 0, 'income': 0.0, 'expense': 0.0,
            'pix_income': 0.0, 'pix_expense': 0.0,
        })
        total = float(row['total'] or 0)
        data['count'] += row['count']
        if row['type'] == 'income':
            data['income'] += total
            if row['category__is_pix']:
                data['pix_income'] += total
        else:
            data['expense'] += total
            if row['category__is_pix']:
                data['pix_expense'] += total
    return by_category


def _cash_register_totals(queryset, date_from=None, date_to=None, include_hidden=False):
    """Calcula os totais de cada caixa ativo sobre o queryset já filtrado.

    Os totais não são persistidos: dependem dos filtros aplicados na consulta.
    Transações de categorias fora do caixa não entram no cálculo daquele caixa.

    Caixas com período de funcionamento (`start_date`/`end_date`) só aparecem
    quando o filtro intersecta o período. Quando o filtro é mais amplo que o
    período do caixa, os totais consideram apenas a interseção entre ambos.
    Com `include_hidden=True`, caixas fora do período são retornados com
    `visible=False` e totais zerados (usado para manter os cards no DOM e
    alternar a visibilidade via AJAX).
    """
    date_from = _parse_filter_date(date_from)
    date_to = _parse_filter_date(date_to)

    registers = CashRegister.objects.filter(is_active=True).prefetch_related('categories')
    if not include_hidden:
        if date_to is not None:
            registers = registers.filter(Q(start_date__isnull=True) | Q(start_date__lte=date_to))
        if date_from is not None:
            registers = registers.filter(Q(end_date__isnull=True) | Q(end_date__gte=date_from))
    cash_registers = list(registers.order_by('created_at', 'id'))
    if not cash_registers:
        return []

    # Garante que o período do filtro esteja aplicado mesmo que o chamador não tenha feito
    if date_from is not None:
        queryset = queryset.filter(date__gte=date_from)
    if date_to is not None:
        queryset = queryset.filter(date__lte=date_to)

    base_by_category = _aggregate_by_category(queryset)

    totals = []
    for cash_register in cash_registers:
        visible = cash_register.is_visible_in_period(date_from, date_to)
        if not visible and not include_hidden:
            continue

        categories = list(cash_register.categories.all())
        register_data = {
            'count': 0, 'income': 0.0, 'expense': 0.0,
            'pix_income': 0.0, 'pix_expense': 0.0,
        }

        if visible:
            # Período efetivo = interseção entre o período do caixa e o filtro
            period_from = cash_register.start_date
            if date_from is not None and (period_from is None or date_from > period_from):
                period_from = date_from
            period_to = cash_register.end_date
            if date_to is not None and (period_to is None or date_to < period_to):
                period_to = date_to

            narrowed = (
                (period_from is not None and (date_from is None or period_from > date_from))
                or (period_to is not None and (date_to is None or period_to < date_to))
            )
            if narrowed:
                register_queryset = queryset
                if period_from is not None:
                    register_queryset = register_queryset.filter(date__gte=period_from)
                if period_to is not None:
                    register_queryset = register_queryset.filter(date__lte=period_to)
                by_category = _aggregate_by_category(register_queryset)
            else:
                by_category = base_by_category

            for category in categories:
                data = by_category.get(category.pk)
                if not data:
                    continue
                for key in register_data:
                    register_data[key] += data[key]

        balance = register_data['income'] - register_data['expense']
        balance_pix = register_data['pix_income'] - register_data['pix_expense']
        balance_cash = balance - balance_pix
        totals.append({
            'id': cash_register.pk,
            'name': cash_register.name,
            'visible': visible,
            'start_date': (
                cash_register.start_date.isoformat() if cash_register.start_date else None
            ),
            'end_date': (
                cash_register.end_date.isoformat() if cash_register.end_date else None
            ),
            'categories': [
                {'id': category.pk, 'name': category.name, 'is_pix': category.is_pix}
                for category in categories
            ],
            'total_transactions': register_data['count'],
            'total_income': float(register_data['income']),
            'total_expense': float(register_data['expense']),
            'balance': float(balance),
            'balance_pix': float(balance_pix),
            'balance_cash': float(balance_cash),
            'balance_total': float(balance_cash + balance_pix),
        })
    return totals


def _paginate_queryset(request, queryset, per_page_default=20):
    """Helper genérico para paginação. Retorna (page_items, pagination_dict)."""
    page = int(request.GET.get('page', 1))
    try:
        per_page = int(request.GET.get('per_page', per_page_default))
    except (TypeError, ValueError):
        per_page = per_page_default
    if per_page not in (10, 20, 50):
        per_page = per_page_default
    total_items = queryset.count()
    total_pages = max(1, (total_items + per_page - 1) // per_page)
    start = (page - 1) * per_page
    end = start + per_page
    pagination = {
        'current_page': page,
        'total_pages': total_pages,
        'per_page': per_page,
        'total_items': total_items,
        'has_previous': page > 1,
        'has_next': page < total_pages,
        'previous_page': page - 1 if page > 1 else None,
        'next_page': page + 1 if page < total_pages else None,
    }
    return queryset[start:end], pagination


# =============================================================================
# APIs de paginação AJAX para listas
# =============================================================================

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
