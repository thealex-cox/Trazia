from django.urls import path

from . import views

app_name = 'revision'

urlpatterns = [
    path('', views.bandeja, name='bandeja'),
    # Revisor
    path('proyecto/<int:pk>/<str:codigo>/aprobar/', views.aprobar, name='aprobar'),
    path('proyecto/<int:pk>/<str:codigo>/observar/', views.observar, name='observar'),
    # Analista
    path('proyecto/<int:pk>/enviar/', views.enviar_listos, name='enviar_listos'),
    path('proyecto/<int:pk>/<str:codigo>/enviar/', views.enviar, name='enviar'),
    path('proyecto/<int:pk>/<str:codigo>/observaciones/<int:observacion_pk>/resolver/',
         views.resolver_observacion, name='resolver_observacion'),
]
