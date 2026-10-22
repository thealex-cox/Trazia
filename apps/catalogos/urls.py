from django.urls import path

from . import views

app_name = 'catalogos'

urlpatterns = [
    path('', views.index, name='index'),
    path('<slug:tipo>/nuevo/', views.formulario, name='nuevo'),
    path('<slug:tipo>/<int:pk>/editar/', views.formulario, name='editar'),
    path('<slug:tipo>/<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path('<slug:tipo>/<int:pk>/alternar/', views.alternar, name='alternar'),
]
