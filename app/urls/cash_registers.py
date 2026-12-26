from django.urls import path

from .. import views

urlpatterns = [
    path('cash-registers/', views.cash_register_list, name='cash_register_list'),
    path('cash-registers/api/', views.cash_register_list_api,
         name='cash_register_list_api'),
    path('cash-registers/create/', views.cash_register_create, name='cash_register_create'),
    path('cash-registers/<int:pk>/edit/', views.cash_register_edit,
         name='cash_register_edit'),
    path('cash-registers/<int:pk>/delete/', views.cash_register_delete,
         name='cash_register_delete'),
]
