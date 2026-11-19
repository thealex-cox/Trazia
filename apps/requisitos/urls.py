from django.urls import path

from . import views

app_name = 'requisitos'

urlpatterns = [
    path('proyecto/<int:pk>/', views.lista, name='lista'),
    path('proyecto/<int:pk>/requisitos.xlsx', views.lista_xlsx, name='lista_xlsx'),
    path('proyecto/<int:pk>/trazabilidad/', views.trazabilidad, name='trazabilidad'),
    path('proyecto/<int:pk>/trazabilidad.csv', views.trazabilidad_csv, name='trazabilidad_csv'),
    path('proyecto/<int:pk>/<str:codigo>/', views.detalle, name='detalle'),
    path('proyecto/<int:pk>/<str:codigo>/historial/', views.historial_cambios, name='historial'),
    path('proyecto/<int:pk>/<str:codigo>/ears/', views.decision_ears, name='decision_ears'),
    path('proyecto/<int:pk>/<str:codigo>/atributos/', views.atributos, name='atributos'),
    path('proyecto/<int:pk>/<str:codigo>/organizacion/sugerir/', views.sugerir_organizacion,
         name='sugerir_organizacion'),
    path('proyecto/<int:pk>/<str:codigo>/valores/', views.proponer_valores, name='proponer_valores'),
    path('proyecto/<int:pk>/<str:codigo>/descartar/', views.descartar, name='descartar'),
    path('proyecto/<int:pk>/<str:codigo>/criterios/', views.guardar_criterio, name='nuevo_criterio'),
    path('proyecto/<int:pk>/<str:codigo>/criterios/sugerir/', views.sugerir_criterios, name='sugerir_criterios'),
    path('proyecto/<int:pk>/<str:codigo>/criterios/<int:criterio_pk>/', views.guardar_criterio,
         name='editar_criterio'),
    path('proyecto/<int:pk>/<str:codigo>/criterios/<int:criterio_pk>/eliminar/', views.eliminar_criterio,
         name='eliminar_criterio'),
]
