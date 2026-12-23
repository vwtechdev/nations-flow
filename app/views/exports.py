import os
from calendar import monthrange
from datetime import date, datetime

import openpyxl
from django.conf import settings
from django.http import HttpResponse
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..decorators import admin_or_treasurer_required, password_changed_required
from ..models import Category, Church, Field, Shepherd, Transaction, User
from ..search import search_q
from .helpers import (_cash_register_totals, filter_transactions_by_selected_users,
                      get_transactions_for_user)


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
