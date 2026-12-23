import os

from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from ..decorators import password_changed_required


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
