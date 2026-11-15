from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    path('', views.inicio, name='dashboard'),  # sin sesión: página de inicio pública
    path('ayuda/', views.ayuda, name='ayuda'),
    path('buscar/', views.buscar, name='buscar'),
    path('auditoria/', views.auditoria, name='auditoria'),
    path('auditoria/csv/', views.auditoria_csv, name='auditoria_csv'),
    path('avisos/vistos/', views.avisos_vistos, name='avisos_vistos'),
]
