"""
Formularios que se abren en un modal (atributo data-modal-remoto en el enlace, ver static/js/app.js).

El script pide la página del formulario por fetch con la cabecera X-Requested-With. La vista responde:
- el contenido del modal (una plantilla que extiende partials/modal_formulario.html) al abrir o con errores;
- {"url": ...} al guardar, y el script recarga esa página para mostrar el mensaje.
Sin JavaScript, el enlace lleva a la página completa de siempre.
"""

from django.http import JsonResponse


def es_modal(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def guardado(request, respuesta):
    """Devuelve la redirección normal o, si vino del modal, la URL a la que debe volver el script."""
    return JsonResponse({'url': respuesta.url}) if es_modal(request) else respuesta
