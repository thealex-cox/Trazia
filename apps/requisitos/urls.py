from django.urls import path

from . import views

app_name = 'requisitos'

urlpatterns = [
    path('proyecto/<int:pk>/', views.lista, name='lista'),
    path('proyecto/<int:pk>/trazabilidad/', views.trazabilidad, name='trazabilidad'),
    path('proyecto/<int:pk>/<str:codigo>/', views.detalle, name='detalle'),
    path('proyecto/<int:pk>/<str:codigo>/ears/', views.decision_ears, name='decision_ears'),
    path('proyecto/<int:pk>/<str:codigo>/atributos/', views.atributos, name='atributos'),
    path('proyecto/<int:pk>/<str:codigo>/descartar/', views.descartar, name='descartar'),
]
