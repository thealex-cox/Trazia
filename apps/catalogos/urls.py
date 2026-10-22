from django.urls import path

from . import views

app_name = 'catalogos'

urlpatterns = [
    path('', views.index, name='index'),
    path('reglas/<int:pk>/alternar/', views.alternar_regla, name='alternar_regla'),
]
