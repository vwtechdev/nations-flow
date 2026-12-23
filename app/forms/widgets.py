from django import forms
from django.utils.html import format_html

from ..models import Field


class CheckboxTableWidget(forms.Widget):
    """Widget personalizado para exibir campos como uma tabela com checkboxes"""

    def __init__(self, attrs=None, choices=()):
        super().__init__(attrs)
        self.choices = choices

    def render(self, name, value, attrs=None, renderer=None):
        if value is None:
            value = []

        # Converter para lista se não for
        if not isinstance(value, (list, tuple)):
            value = [value]

        # Obter todos os campos disponíveis
        fields = Field.objects.all().order_by('name')

        # Converter para lista de IDs para comparação
        selected_ids = [str(v.id) if hasattr(v, 'id') else str(v) for v in value]

        output = ['<div class="checkbox-table-container">']
        output.append('<table class="table table-bordered table-hover">')
        output.append('<thead class="table-light">')
        output.append('<tr>')
        output.append('<th style="width: 50px; text-align: center;">Selecionar</th>')
        output.append('<th>Nome do Campo</th>')
        output.append('</tr>')
        output.append('</thead>')
        output.append('<tbody>')

        for field in fields:
            field_id = str(field.id)
            is_checked = field_id in selected_ids

            output.append('<tr>')
            output.append('<td style="text-align: center;">')
            output.append(f'<input type="checkbox" name="{name}" value="{field_id}"')
            if is_checked:
                output.append(' checked')
            output.append(' class="form-check-input">')
            output.append('</td>')
            output.append(f'<td>{field.name}</td>')
            output.append('</tr>')

        output.append('</tbody>')
        output.append('</table>')
        output.append('</div>')

        return format_html(''.join(output))

    def value_from_datadict(self, data, files, name):
        """Extrai os valores selecionados dos dados do formulário"""
        if hasattr(data, 'getlist'):
            values = data.getlist(name)
            # Converter para lista de IDs de campos
            if values:
                try:
                    return [int(v) for v in values if v.isdigit()]
                except (ValueError, TypeError):
                    return []
            return []
        elif isinstance(data, (list, tuple)):
            return data
        elif isinstance(data, dict):
            values = data.get(name, [])
            if isinstance(values, list):
                try:
                    return [int(v) for v in values if str(v).isdigit()]
                except (ValueError, TypeError):
                    return []
            return []
        return []

    def value_omitted_from_data(self, data, files, name):
        """Verifica se o campo foi omitido dos dados"""
        return name not in data


class CategoryCheckboxSelect(forms.CheckboxSelectMultiple):
    """CheckboxSelectMultiple com indicador visual para categorias PIX."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        category = getattr(value, 'instance', None)
        if category and category.is_pix:
            option['label'] = format_html(
                '{} <span class="badge bg-primary ms-1">PIX</span>', option['label']
            )
        return option
