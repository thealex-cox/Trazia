"""
Revisión de requisitos por el interesado: dictámenes y observaciones.
"""

from django.conf import settings
from django.db import models

from apps.core.opciones import restriccion_opciones


class DecisionDictamen(models.TextChoices):
    APROBADO = 'aprobado', 'Aprobado'
    OBSERVADO = 'observado', 'Observado'
    CAMBIO_SOLICITADO = 'cambio_solicitado', 'Cambio solicitado'


class DictamenRequisito(models.Model):
    """Decisión del revisor sobre un requisito enviado a revisión."""

    requisito = models.ForeignKey('requisitos.Requisito', on_delete=models.CASCADE, related_name='dictamenes')
    revisor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='dictamenes')
    # Función con la que dictaminó (vacía = revisor general) y en qué ronda de revisión
    funcion_revision = models.ForeignKey(
        'catalogos.FuncionRevision', on_delete=models.PROTECT, null=True, blank=True, related_name='dictamenes')
    ronda = models.PositiveSmallIntegerField(default=0)
    decision = models.CharField(max_length=20, choices=DecisionDictamen.choices)
    # Copia de la lista de verificación en ese momento: [{"punto": "...", "cumple": true}, ...]
    verificacion = models.JSONField(default=list, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'revision_dictamen_requisito'
        verbose_name = 'dictamen de requisito'
        verbose_name_plural = 'dictámenes de requisito'
        ordering = ['-creado_en']
        constraints = [
            restriccion_opciones('revision_dictamen_requisito', 'decision', DecisionDictamen),
        ]

    def __str__(self):
        return f'{self.requisito}: {self.get_decision_display()}'

    @property
    def nombre_funcion(self):
        return self.funcion_revision.nombre if self.funcion_revision_id else 'General'

    @property
    def incumplidos(self):
        return [v['punto'] for v in self.verificacion if not v.get('cumple')]


class CategoriaObservacion(models.TextChoices):
    AMBIGUEDAD = 'ambiguedad', 'Ambigüedad'
    NO_VERIFICABLE = 'no_verificable', 'No verificable'
    INCOMPLETITUD = 'incompletitud', 'Incompletitud'
    ALCANCE = 'alcance', 'Alcance'
    OTRO = 'otro', 'Otro'


class EstadoObservacion(models.TextChoices):
    ABIERTA = 'abierta', 'Abierta'
    RESUELTA = 'resuelta', 'Resuelta'


class Observacion(models.Model):
    """Comentario del revisor sobre un requisito, que el analista debe resolver."""

    requisito = models.ForeignKey('requisitos.Requisito', on_delete=models.CASCADE, related_name='observaciones')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='observaciones')
    funcion_revision = models.ForeignKey(
        'catalogos.FuncionRevision', on_delete=models.PROTECT, null=True, blank=True, related_name='observaciones')
    categoria = models.CharField(
        max_length=15, choices=CategoriaObservacion.choices, default=CategoriaObservacion.OTRO)
    texto = models.TextField()
    estado = models.CharField(max_length=10, choices=EstadoObservacion.choices, default=EstadoObservacion.ABIERTA)
    creado_en = models.DateTimeField(auto_now_add=True)
    resuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name='observaciones_resueltas')
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'revision_observacion'
        verbose_name = 'observación'
        verbose_name_plural = 'observaciones'
        ordering = ['-creado_en']
        constraints = [
            restriccion_opciones('revision_observacion', 'categoria', CategoriaObservacion),
            restriccion_opciones('revision_observacion', 'estado', EstadoObservacion),
        ]

    def __str__(self):
        return f'Observación a {self.requisito}'
