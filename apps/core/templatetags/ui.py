from django import template

from apps.core.datos_demo import ESTADOS

register = template.Library()

PRIORIDADES = {'Must': 'danger', 'Should': 'warning', 'Could': 'info', "Won't": 'secondary'}
SEVERIDADES = {'Alta': 'danger', 'Media': 'warning', 'Baja': 'secondary'}


@register.filter
def color_estado(estado):
    return ESTADOS.get(estado, 'secondary')


@register.filter
def color_prioridad(prioridad):
    return PRIORIDADES.get(prioridad, 'secondary')


@register.filter
def color_severidad(severidad):
    return SEVERIDADES.get(severidad, 'secondary')


@register.filter
def porcentaje(parte, total):
    return round(parte * 100 / total) if total else 0
