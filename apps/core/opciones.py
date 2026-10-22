"""
Listas de valores cerrados compartidas por los modelos.

Son valores fijos del flujo de trabajo o de un estándar (MoSCoW), sin
atributos propios: se guardan como columna con restricción CHECK en lugar
de una tabla de catálogo.
"""

from django.db import models
from django.db.models import Q


class EstadoFlujo(models.TextChoices):
    """Estado de aprobación de un proyecto o de un requisito."""
    BORRADOR = 'borrador', 'Borrador'
    EN_REVISION = 'en_revision', 'En revisión'
    OBSERVADO = 'observado', 'Observado'
    APROBADO = 'aprobado', 'Aprobado'


class EstadoEjecucion(models.TextChoices):
    """Estado de una ejecución del pipeline o de una de sus fases."""
    PENDIENTE = 'pendiente', 'Pendiente'
    EN_CURSO = 'en_curso', 'En curso'
    COMPLETADA = 'completada', 'Completada'
    FALLIDA = 'fallida', 'Fallida'


def restriccion_opciones(tabla, campo, opciones, opcional=False):
    """CHECK que limita `campo` a los valores de `opciones` (y vacío si es opcional)."""
    valores = list(opciones.values) + ([''] if opcional else [])
    return models.CheckConstraint(
        condition=Q(**{f'{campo}__in': valores}),
        name=f'{tabla}_{campo}_valido',
    )
