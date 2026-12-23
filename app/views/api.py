from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from ..decorators import admin_or_treasurer_required, password_changed_required
from ..models import Category, Church, Field, Shepherd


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
