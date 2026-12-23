import json
from calendar import monthrange
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from ..decorators import admin_or_treasurer_required, admin_required, password_changed_required
from ..forms import TransactionForm
from ..models import Category, Church, Field, Notification, Shepherd, Transaction, User, log_action
from ..search import search_q
from .accounts import (_can_manage_user, access_log_list, access_log_list_api,  # noqa: F401
                       change_password, login_view, logout_view, user_activate, user_create,
                       user_delete, user_edit, user_list, user_list_api, user_reset_password)
from .api import (category_info_api, churches_by_field_api, get_churches,  # noqa: F401
                  shepherds_by_field_api)
from .cash_registers import (cash_register_create, cash_register_delete,  # noqa: F401
                             cash_register_edit, cash_register_list, cash_register_list_api)
from .categories import (category_create, category_delete, category_edit,  # noqa: F401
                         category_list, category_list_api)
from .churches import (church_create, church_delete, church_edit, church_list,  # noqa: F401
                       church_list_api)
from .dashboard import index  # noqa: F401
from .exports import transaction_export_pdf, transaction_export_xlsx  # noqa: F401
from .fields import field_create, field_delete, field_edit, field_list, field_list_api  # noqa: F401
from .health import health_check, serve_protected_media  # noqa: F401
from .helpers import (_aggregate_by_category, _calc_balance_pix, _cash_register_totals,
                      _format_cash_register_period, _paginate_queryset, _parse_filter_date,
                      filter_transactions_by_selected_users, get_transactions_for_user)
from .notifications import (get_today_notifications, notification_create,  # noqa: F401
                            notification_delete, notification_edit, notification_list,
                            notification_list_api, notification_mark_read)
from .pwa import pwa_manifest, pwa_sw  # noqa: F401
from .shepherds import (_shepherd_history_data, shepherd_create, shepherd_delete,  # noqa: F401
                        shepherd_edit, shepherd_history, shepherd_history_by_shepherd,
                        shepherd_list, shepherd_list_api)

# Função helper para obter transações baseado no role do usuário


# Views de Autenticação


# Views Principais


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


# Views de Caixas (apenas admin)


# Views de Igrejas (apenas admin)


# Views de Usuários (apenas admin)


# Views de Campos (apenas admin)


# API Views para AJAX


# Views de Pastores (apenas admin)


# Views de Logs de Acesso (apenas admin)


# Views de Notificações (apenas admin)


# Health Check para monitoramento


# =============================================================================
# Helper genérico para paginação AJAX
# =============================================================================


# =============================================================================
# APIs de paginação AJAX para listas
# =============================================================================


__all__ = [
    '_aggregate_by_category',
    '_calc_balance_pix',
    '_can_manage_user',
    '_cash_register_totals',
    '_format_cash_register_period',
    '_paginate_queryset',
    '_parse_filter_date',
    '_shepherd_history_data',
    'access_log_list',
    'access_log_list_api',
    'cash_register_create',
    'cash_register_delete',
    'cash_register_edit',
    'cash_register_list',
    'cash_register_list_api',
    'category_create',
    'category_delete',
    'category_edit',
    'category_info_api',
    'category_list',
    'category_list_api',
    'change_password',
    'church_create',
    'church_delete',
    'church_edit',
    'church_list',
    'church_list_api',
    'churches_by_field_api',
    'field_create',
    'field_delete',
    'field_edit',
    'field_list',
    'field_list_api',
    'filter_transactions_by_selected_users',
    'get_churches',
    'get_today_notifications',
    'get_transactions_for_user',
    'health_check',
    'index',
    'login_view',
    'logout_view',
    'notification_create',
    'notification_delete',
    'notification_edit',
    'notification_list',
    'notification_list_api',
    'notification_mark_read',
    'pwa_manifest',
    'pwa_sw',
    'serve_protected_media',
    'shepherd_create',
    'shepherd_delete',
    'shepherd_edit',
    'shepherd_history',
    'shepherd_history_by_shepherd',
    'shepherd_list',
    'shepherd_list_api',
    'shepherds_by_field_api',
    'transaction_bulk_check',
    'transaction_bulk_delete',
    'transaction_create',
    'transaction_delete',
    'transaction_edit',
    'transaction_export_pdf',
    'transaction_export_xlsx',
    'transaction_list',
    'transaction_list_api',
    'transaction_summary_api',
    'transaction_view',
    'user_activate',
    'user_create',
    'user_delete',
    'user_edit',
    'user_list',
    'user_list_api',
    'user_reset_password',
]
