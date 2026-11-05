from django.urls import path

from . import views

app_name = 'asistente'

urlpatterns = [
    path('enviar/', views.enviar, name='enviar'),
    path('conversaciones/', views.conversaciones, name='conversaciones'),
    path('conversaciones/<int:pk>/', views.conversacion, name='conversacion'),
    path('conversaciones/<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path('memoria/<int:pk>/borrar/', views.borrar_nota, name='borrar_nota'),
    path('memoria/borrar/', views.borrar_memoria, name='borrar_memoria'),
    path('configuracion/', views.configuracion, name='configuracion'),
    path('configuracion/probar/', views.probar, name='probar'),
]
