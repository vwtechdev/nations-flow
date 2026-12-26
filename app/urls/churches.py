from django.urls import path

from .. import views

urlpatterns = [
    path('churches/', views.church_list, name='church_list'),
    path('churches/api/', views.church_list_api, name='church_list_api'),
    path('churches/create/', views.church_create, name='church_create'),
    path('churches/<int:pk>/edit/', views.church_edit, name='church_edit'),
    path('churches/<int:pk>/delete/', views.church_delete, name='church_delete'),
    path('churches/<int:church_id>/shepherd-history/',
         views.shepherd_history, name='shepherd_history'),
]
