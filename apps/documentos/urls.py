from django.urls import path

from . import views

app_name = 'documentos'

urlpatterns = [
    path('proyecto/<int:pk>/srs/', views.srs_vista, name='srs'),
    path('proyecto/<int:pk>/srs/generar/', views.generar, name='generar'),
    path('proyecto/<int:pk>/srs/<int:version_pk>/firmar/', views.firmar, name='firmar'),
    path('proyecto/<int:pk>/srs/<int:version_pk>/firmar-certificado/', views.firmar_certificado,
         name='firmar_certificado'),
    path('verificar/', views.verificar, name='verificar_inicio'),
    path('verificar/<str:codigo>/', views.verificar, name='verificar'),
    path('proyecto/<int:pk>/srs/<int:version_pk>/<str:formato>/', views.descargar, name='descargar'),
    path('proyecto/<int:pk>/glosario/', views.agregar_termino, name='agregar_termino'),
    path('proyecto/<int:pk>/glosario/<int:termino_pk>/eliminar/', views.eliminar_termino, name='eliminar_termino'),
]
