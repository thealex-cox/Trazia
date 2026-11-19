from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = 'cuentas'

urlpatterns = [
    path('login/', views.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('usuarios/', views.usuarios, name='usuarios'),
    path('usuarios/nuevo/', views.crear_usuario, name='crear_usuario'),
    path('usuarios/<int:pk>/editar/', views.editar_usuario, name='editar_usuario'),
    path('usuarios/<int:pk>/desbloquear/', views.desbloquear, name='desbloquear'),
    path('usuarios/<int:pk>/proyectos/', views.asignar_proyectos, name='asignar_proyectos'),
    path('clave/olvide/', views.OlvideClaveView.as_view(), name='clave_olvide'),
    path('clave/enviada/', views.ClaveEnviadaView.as_view(), name='clave_enviada'),
    path('clave/nueva/<uidb64>/<token>/', views.ClaveNuevaView.as_view(), name='clave_nueva'),
    path('clave/lista/', views.ClaveListaView.as_view(), name='clave_lista'),
    path('sesion/estado/', views.sesion_estado, name='sesion_estado'),
    path('sesion/renovar/', views.sesion_renovar, name='sesion_renovar'),
    path('perfil/', views.perfil, name='perfil'),
    path('foto/<int:pk>/', views.foto, name='foto'),
    path('registro/', views.registro, name='registro'),
    path('registro/estado/', views.solicitud_estado, name='solicitud_estado'),
    path('solicitudes/<int:pk>/', views.resolver_solicitud, name='resolver_solicitud'),
]
