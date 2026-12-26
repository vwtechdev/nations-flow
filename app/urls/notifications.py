from django.urls import path

from .. import views

urlpatterns = [
    path('notifications/', views.notification_list, name='notification_list'),
    path('notifications/api/', views.notification_list_api, name='notification_list_api'),
    path('notifications/create/', views.notification_create, name='notification_create'),
    path('notifications/<int:pk>/edit/', views.notification_edit, name='notification_edit'),
    path('notifications/<int:pk>/delete/', views.notification_delete, name='notification_delete'),
    path('notifications/<int:pk>/mark-read/',
         views.notification_mark_read, name='notification_mark_read'),
    path('api/notifications/today/', views.get_today_notifications,
         name='get_today_notifications'),
]
