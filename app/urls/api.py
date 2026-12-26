from django.urls import path

from .. import views

urlpatterns = [
    # API para buscar igrejas por campo
    path('api/churches-by-field/<int:field_id>/',
         views.churches_by_field_api, name='churches_by_field_api'),
    # API para buscar pastores por campo
    path('api/shepherds-by-field/<int:field_id>/',
         views.shepherds_by_field_api, name='shepherds_by_field_api'),
    # API para buscar informações da categoria
    path('api/category/<int:category_id>/', views.category_info_api, name='category_info_api'),
    # API AJAX
    path('api/churches/', views.get_churches, name='get_churches'),
]
