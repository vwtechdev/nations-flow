from django.urls import path

from .. import views

urlpatterns = [
    path('transactions/export-pdf/', views.transaction_export_pdf, name='transaction_export_pdf'),
    path('transactions/export-xlsx/', views.transaction_export_xlsx,
         name='transaction_export_xlsx'),
]
