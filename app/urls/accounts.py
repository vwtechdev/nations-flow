from django.urls import path

from .. import views

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('change-password/', views.change_password, name='change_password'),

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
]
