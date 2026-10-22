from django.conf import settings
from django.db import models


class RegistroActividad(models.Model):
    """Historial de cambios: qué hizo cada usuario en un proyecto o requisito."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='actividades')
    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.CASCADE, related_name='actividades')
    requisito = models.ForeignKey(
        'requisitos.Requisito', on_delete=models.SET_NULL, null=True, blank=True, related_name='actividades')
    accion = models.CharField(max_length=60)
    descripcion = models.CharField(max_length=255)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'core_registro_actividad'
        verbose_name = 'registro de actividad'
        verbose_name_plural = 'registros de actividad'
        ordering = ['-creado_en']

    def __str__(self):
        return f'{self.usuario}: {self.descripcion}'
