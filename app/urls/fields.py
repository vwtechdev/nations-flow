from django.urls import path

from .. import views

urlpatterns = [
    path('fields/', views.field_list, name='field_list'),
    path('fields/api/', views.field_list_api, name='field_list_api'),
    path('fields/create/', views.field_create, name='field_create'),
    path('fields/<int:pk>/edit/', views.field_edit, name='field_edit'),
    path('fields/<int:pk>/delete/', views.field_delete, name='field_delete'),
]
