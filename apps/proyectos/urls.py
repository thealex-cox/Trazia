from django.urls import path

from . import views

app_name = 'proyectos'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/ingesta/', views.ingesta, name='ingesta'),
    path('<int:pk>/pipeline/', views.pipeline, name='pipeline'),
]
