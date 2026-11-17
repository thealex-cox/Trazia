from django.urls import path

from . import views

app_name = 'proyectos'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('nuevo/', views.crear, name='crear'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path('<int:pk>/equipo/agregar/', views.agregar_miembro, name='agregar_miembro'),
    path('<int:pk>/equipo/<int:miembro_pk>/quitar/', views.quitar_miembro, name='quitar_miembro'),
    path('<int:pk>/equipo/<int:miembro_pk>/lider/', views.hacer_lider, name='hacer_lider'),
    path('<int:pk>/equipo/<int:miembro_pk>/modulos/', views.modulos_miembro, name='modulos_miembro'),
    path('<int:pk>/ingesta/', views.ingesta, name='ingesta'),
    path('<int:pk>/fuentes/<int:fuente_pk>/', views.ver_fuente, name='ver_fuente'),
    path('<int:pk>/fuentes/<int:fuente_pk>/descargar/', views.descargar_fuente, name='descargar_fuente'),
    path('<int:pk>/fuentes/<int:fuente_pk>/eliminar/', views.eliminar_fuente, name='eliminar_fuente'),
    path('<int:pk>/pipeline/', views.pipeline, name='pipeline'),
    path('<int:pk>/pipeline/reprocesar/', views.reprocesar, name='reprocesar'),
    path('<int:pk>/pipeline/organizar/', views.organizar, name='organizar'),
]
