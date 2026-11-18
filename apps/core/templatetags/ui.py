import re

from django import template
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from apps.core.busqueda import buscar_en, patron

register = template.Library()

# Se aceptan tanto el valor guardado en la BD ('en_revision') como la etiqueta ('En revisión')
ESTADOS = {
    'borrador': 'secondary', 'Borrador': 'secondary',
    'en_revision': 'info', 'En revisión': 'info',
    'observado': 'warning', 'Observado': 'warning',
    'aprobado': 'success', 'Aprobado': 'success',
    'completada': 'success', 'en_curso': 'primary', 'pendiente': 'secondary', 'fallida': 'danger',
    # Situación del proyecto en el tiempo ('en_curso' ya está arriba)
    'planificado': 'info', 'atrasado': 'danger', 'finalizado': 'success',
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


@register.simple_tag
def avatar(usuario, tamano=''):
    """
    Avatar de un usuario: su foto de perfil o, si no tiene, sus iniciales.
    Uso: {% avatar m.usuario %}  ·  {% avatar o.autor 'sm' %}
    """
    from apps.cuentas.models import foto_url_de
    clases = 'avatar avatar-sm' if tamano == 'sm' else 'avatar'
    if usuario is None:
        return format_html('<span class="{}">?</span>', clases)
    url = foto_url_de(usuario)
    if url:
        return format_html('<img class="{} avatar-foto" src="{}" alt="{}">', clases, url, nombre_usuario(usuario))
    return format_html('<span class="{}">{}</span>', clases, iniciales(usuario))


@register.filter
def nombre_usuario(usuario):
    if usuario is None:
        return 'Desconocido'
    return usuario.get_full_name() or usuario.get_username()


@register.filter
def uso_patron(patron_ears):
    """Explicación sencilla de un patrón EARS ('' si el catálogo tiene uno que no se conoce)."""
    from apps.nlp.ears import USO_PATRON
    return USO_PATRON.get(str(patron_ears), '')


@register.filter
def resaltar_marcadores(texto):
    """Resalta los [marcadores] que el analista debe completar. Escapa el resto del texto."""
    return mark_safe(re.sub(r'(\[[^\]]+\])', r'<mark class="defecto">\1</mark>', escape(texto or '')))


@register.filter
def resaltar(texto, buscado):
    """Marca con <mark> cada aparición de lo buscado (sin distinguir mayúsculas ni tildes). Escapa el resto."""
    texto = str(texto or '')
    if not buscado:
        return escape(texto)
    partes = re.split(f'({patron(buscado)})', texto, flags=re.IGNORECASE)
    return mark_safe(''.join(f'<mark>{escape(p)}</mark>' if i % 2 else escape(p) for i, p in enumerate(partes)))


@register.filter
def recorte(texto, buscado, ancho=90):
    """Trozo del texto alrededor de la primera aparición de lo buscado (para los resultados de búsqueda)."""
    texto = ' '.join(str(texto or '').split())
    encontrado = buscar_en(texto, buscado)
    pos = encontrado.start() if encontrado else -1
    if pos < 0 or len(texto) <= ancho * 2:
        return texto[:ancho * 2] + ('…' if len(texto) > ancho * 2 else '')
    inicio = max(0, pos - ancho // 2)
    fin = min(len(texto), pos + len(buscado) + ancho)
    return ('…' if inicio else '') + texto[inicio:fin] + ('…' if fin < len(texto) else '')


@register.filter
def defectos_pendientes(requisito):
    """Defectos aún sin resolver (usa el prefetch de `defectos` si existe)."""
    return [d for d in requisito.defectos.all() if not d.resuelto]
