from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods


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
