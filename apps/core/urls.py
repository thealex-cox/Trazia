from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('ayuda/', views.ayuda, name='ayuda'),
    path('buscar/', views.buscar, name='buscar'),
    path('avisos/vistos/', views.avisos_vistos, name='avisos_vistos'),
]
