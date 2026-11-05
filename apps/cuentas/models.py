"""
Solicitudes de cuenta (registro con aprobación).

Quien se registra desde la página de inicio queda con una cuenta inactiva y una SolicitudCuenta pendiente.
El administrador la aprueba (eligiendo el rol: la cuenta se activa) o la rechaza con un motivo.
Mientras tanto, la persona ve el estado de su solicitud (cuentas/solicitud_estado.html), también si intenta
iniciar sesión, en lugar de un error genérico.
"""

from django.conf import settings
from django.db import models


class EstadoSolicitud(models.TextChoices):
    PENDIENTE = 'pendiente', 'En revisión'
    APROBADA = 'aprobada', 'Aprobada'
    RECHAZADA = 'rechazada', 'Rechazada'


class RolSolicitado(models.TextChoices):
    # Valores iguales a los nombres de los grupos (apps/cuentas/roles.py); nadie puede pedir ser administrador
    ANALISTA = 'Analista de requisitos', 'Analista de requisitos (redacto y valido requisitos)'
    REVISOR = 'Revisor / Interesado', 'Revisor / Interesado (reviso y apruebo)'


class SolicitudCuenta(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='solicitud')
    organizacion = models.CharField('Organización o institución', max_length=120)
    rol_solicitado = models.CharField('¿Cómo usarás Trazia?', max_length=30, choices=RolSolicitado.choices)
    mensaje = models.TextField('Mensaje para el administrador', blank=True, max_length=500)
    estado = models.CharField(max_length=10, choices=EstadoSolicitud.choices, default=EstadoSolicitud.PENDIENTE)
    motivo_rechazo = models.CharField(max_length=255, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    resuelta_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='solicitudes_resueltas')
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cuentas_solicitud'
        verbose_name = 'solicitud de cuenta'
        verbose_name_plural = 'solicitudes de cuenta'
        ordering = ['-creada_en']

    def __str__(self):
        return f'{self.usuario} · {self.get_estado_display()}'
