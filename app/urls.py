from django.conf import settings
from django.urls import path

from . import views

urlpatterns = [
    # Views principais
    path('', views.index, name='index'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('change-password/', views.change_password, name='change_password'),

    # Transações
    path('transactions/', views.transaction_list, name='transaction_list'),
    path('transactions/api/', views.transaction_list_api, name='transaction_list_api'),
    path('transactions/summary/', views.transaction_summary_api, name='transaction_summary_api'),
    path('transactions/create/', views.transaction_create, name='transaction_create'),
    path('transactions/<int:pk>/view/', views.transaction_view, name='transaction_view'),
    path('transactions/<int:pk>/edit/', views.transaction_edit, name='transaction_edit'),
    path('transactions/<int:pk>/delete/', views.transaction_delete, name='transaction_delete'),
    path('transactions/bulk-delete/', views.transaction_bulk_delete,
         name='transaction_bulk_delete'),
    path('transactions/bulk-check/', views.transaction_bulk_check, name='transaction_bulk_check'),

    # API para buscar igrejas por campo
    path('api/churches-by-field/<int:field_id>/',
         views.churches_by_field_api, name='churches_by_field_api'),
    # API para buscar pastores por campo
    path('api/shepherds-by-field/<int:field_id>/',
         views.shepherds_by_field_api, name='shepherds_by_field_api'),
    # API para buscar informações da categoria
    path('api/category/<int:category_id>/', views.category_info_api, name='category_info_api'),
    path('transactions/export-pdf/', views.transaction_export_pdf, name='transaction_export_pdf'),
    path('transactions/export-xlsx/', views.transaction_export_xlsx,
         name='transaction_export_xlsx'),

    # Caixas
    path('cash-registers/', views.cash_register_list, name='cash_register_list'),
    path('cash-registers/api/', views.cash_register_list_api,
         name='cash_register_list_api'),
    path('cash-registers/create/', views.cash_register_create, name='cash_register_create'),
    path('cash-registers/<int:pk>/edit/', views.cash_register_edit,
         name='cash_register_edit'),
    path('cash-registers/<int:pk>/delete/', views.cash_register_delete,
         name='cash_register_delete'),

    # Categorias
    path('categories/', views.category_list, name='category_list'),
    path('categories/api/', views.category_list_api, name='category_list_api'),
    path('categories/create/', views.category_create, name='category_create'),
    path('categories/<int:pk>/edit/', views.category_edit, name='category_edit'),
    path('categories/<int:pk>/delete/', views.category_delete, name='category_delete'),

    # Igrejas
    path('churches/', views.church_list, name='church_list'),
    path('churches/api/', views.church_list_api, name='church_list_api'),
    path('churches/create/', views.church_create, name='church_create'),
    path('churches/<int:pk>/edit/', views.church_edit, name='church_edit'),
    path('churches/<int:pk>/delete/', views.church_delete, name='church_delete'),
    path('churches/<int:church_id>/shepherd-history/',
         views.shepherd_history, name='shepherd_history'),

    # Usuários
    path('users/', views.user_list, name='user_list'),
    path('users/api/', views.user_list_api, name='user_list_api'),
    path('users/create/', views.user_create, name='user_create'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/delete/', views.user_delete, name='user_delete'),
    path('users/<int:pk>/activate/', views.user_activate, name='user_activate'),
    path('users/<int:pk>/reset-password/', views.user_reset_password, name='user_reset_password'),

    # Logs de Acesso
    path('access-logs/', views.access_log_list, name='access_log_list'),
    path('access-logs/api/', views.access_log_list_api, name='access_log_list_api'),

    # Notificações
    path('notifications/', views.notification_list, name='notification_list'),
    path('notifications/api/', views.notification_list_api, name='notification_list_api'),
    path('notifications/create/', views.notification_create, name='notification_create'),
    path('notifications/<int:pk>/edit/', views.notification_edit, name='notification_edit'),
    path('notifications/<int:pk>/delete/', views.notification_delete, name='notification_delete'),
    path('notifications/<int:pk>/mark-read/',
         views.notification_mark_read, name='notification_mark_read'),
    path('api/notifications/today/', views.get_today_notifications, name='get_today_notifications'),

    # Campos
    path('fields/', views.field_list, name='field_list'),
    path('fields/api/', views.field_list_api, name='field_list_api'),
    path('fields/create/', views.field_create, name='field_create'),
    path('fields/<int:pk>/edit/', views.field_edit, name='field_edit'),
    path('fields/<int:pk>/delete/', views.field_delete, name='field_delete'),

    # Pastores
    path('shepherds/', views.shepherd_list, name='shepherd_list'),
    path('shepherds/api/', views.shepherd_list_api, name='shepherd_list_api'),
    path('shepherds/create/', views.shepherd_create, name='shepherd_create'),
    path('shepherds/<int:pk>/edit/', views.shepherd_edit, name='shepherd_edit'),
    path('shepherds/<int:pk>/delete/', views.shepherd_delete, name='shepherd_delete'),
    path('shepherds/<int:pk>/history/', views.shepherd_history_by_shepherd,
         name='shepherd_history_by_shepherd'),

    # API AJAX
    path('api/churches/', views.get_churches, name='get_churches'),

    # Health Check
    path('health/', views.health_check, name='health_check'),

    # PWA
    path('manifest.json', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_sw, name='pwa_sw'),
]

# Mídia protegida — apenas em produção (nginx X-Accel-Redirect)
if not settings.DEBUG:
    urlpatterns.append(
        path('media/<path:file_path>', views.serve_protected_media, name='serve_protected_media'),
    )
