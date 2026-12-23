import json
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db.models import Sum
from django.shortcuts import redirect, render

from ..decorators import password_changed_required
from ..models import AccessLog, Category, Church, Field, Shepherd, Transaction, User
from .helpers import (_cash_register_totals, filter_transactions_by_selected_users,
                      get_transactions_for_user)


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
