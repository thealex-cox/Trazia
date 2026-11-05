from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('apps.core.urls')),
    path('cuentas/', include('apps.cuentas.urls')),
    path('proyectos/', include('apps.proyectos.urls')),
    path('requisitos/', include('apps.requisitos.urls')),
    path('revision/', include('apps.revision.urls')),
    path('documentos/', include('apps.documentos.urls')),
    path('catalogos/', include('apps.catalogos.urls')),
    path('asistente/', include('apps.asistente.urls')),
    path('portada/', include('apps.portada.urls')),
]
