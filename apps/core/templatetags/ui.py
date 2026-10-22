import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

# Se aceptan tanto el valor guardado en la BD ('en_revision') como la etiqueta ('En revisión')
ESTADOS = {
    'borrador': 'secondary', 'Borrador': 'secondary',
    'en_revision': 'info', 'En revisión': 'info',
    'observado': 'warning', 'Observado': 'warning',
    'aprobado': 'success', 'Aprobado': 'success',
    'completada': 'success', 'en_curso': 'primary', 'pendiente': 'secondary', 'fallida': 'danger',
}
PRIORIDADES = {'Must': 'danger', 'Should': 'warning', 'Could': 'info', "Won't": 'secondary',
               'must': 'danger', 'should': 'warning', 'could': 'info', 'wont': 'secondary'}
SEVERIDADES = {'Alta': 'danger', 'Media': 'warning', 'Baja': 'secondary',
               'alta': 'danger', 'media': 'warning', 'baja': 'secondary'}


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


@register.filter
def iniciales(usuario):
    """Iniciales para el avatar: 'Daniela Torres' -> 'DT'."""
    nombre = usuario.get_full_name() or usuario.get_username()
    return ''.join(p[0] for p in nombre.split()[:2]).upper()


@register.filter
def nombre_usuario(usuario):
    return usuario.get_full_name() or usuario.get_username()


@register.filter
def resaltar_marcadores(texto):
    """Resalta los [marcadores] que el analista debe completar. Escapa el resto del texto."""
    return mark_safe(re.sub(r'(\[[^\]]+\])', r'<mark class="defecto">\1</mark>', escape(texto or '')))
