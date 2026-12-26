from django.urls import path

from .. import views

urlpatterns = [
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
]
