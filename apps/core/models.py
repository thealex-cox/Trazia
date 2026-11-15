from django.conf import settings
from django.db import models


class RegistroActividad(models.Model):
    """
    Bitácora de auditoría: quién hizo qué, cuándo y desde dónde.

    Cubre lo que pasa dentro de un proyecto (requisitos, revisión, SRS) y fuera de él
    (sesiones, cuentas, catálogos: proyecto vacío). Es de solo escritura: nada en la
    plataforma la edita ni la borra. Si se elimina un proyecto, sus registros se
    conservan con el código en `proyecto_codigo`.
    """
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name='actividades')  # vacío: intento de ingreso fallido
    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='actividades')
    proyecto_codigo = models.CharField(max_length=30, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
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
        indexes = [models.Index(fields=['accion']), models.Index(fields=['creado_en'])]

    def __str__(self):
        return f'{self.usuario}: {self.descripcion}'


class AvisosVistos(models.Model):
    """Hasta cuándo vio cada usuario sus notificaciones (la campanita). Ver core/avisos.py."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='avisos_vistos')
    visto_hasta = models.DateTimeField()

    class Meta:
        db_table = 'core_avisos_vistos'
        verbose_name = 'avisos vistos'
        verbose_name_plural = 'avisos vistos'

    def __str__(self):
        return f'{self.usuario}: {self.visto_hasta:%d/%m/%Y %H:%M}'
