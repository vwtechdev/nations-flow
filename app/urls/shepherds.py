from django.urls import path

from .. import views

urlpatterns = [
    path('shepherds/', views.shepherd_list, name='shepherd_list'),
    path('shepherds/api/', views.shepherd_list_api, name='shepherd_list_api'),
    path('shepherds/create/', views.shepherd_create, name='shepherd_create'),
    path('shepherds/<int:pk>/edit/', views.shepherd_edit, name='shepherd_edit'),
    path('shepherds/<int:pk>/delete/', views.shepherd_delete, name='shepherd_delete'),
    path('shepherds/<int:pk>/history/', views.shepherd_history_by_shepherd,
         name='shepherd_history_by_shepherd'),
]
