from django.urls import path

from . import views

app_name = 'requisitos'

urlpatterns = [
    path('proyecto/<int:pk>/', views.lista, name='lista'),
    path('proyecto/<int:pk>/trazabilidad/', views.trazabilidad, name='trazabilidad'),
    path('proyecto/<int:pk>/<str:codigo>/', views.detalle, name='detalle'),
]
