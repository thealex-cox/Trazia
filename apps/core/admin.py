from django.apps import apps
from django.contrib import admin

from .models import RegistroActividad


@admin.register(RegistroActividad)
class RegistroActividadAdmin(admin.ModelAdmin):
    """La bitácora de auditoría no se crea, edita ni borra a mano, ni siquiera desde /admin."""
    list_display = ['creado_en', 'usuario', 'accion', 'proyecto_codigo', 'descripcion', 'ip']
    list_filter = ['accion']
    search_fields = ['descripcion', 'usuario__username', 'proyecto_codigo']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register([m for m in apps.get_app_config('core').get_models() if m is not RegistroActividad])
