from datetime import date, datetime

from django.db.models import Count, Q, Sum

from ..models import CashRegister, Church, Transaction, User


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
