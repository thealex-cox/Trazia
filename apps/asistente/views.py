"""
Vistas del asistente.

- El chat (partials/chatbot.html + static/js/chatbot.js) usa las vistas JSON: enviar, lista y detalle de
  conversaciones, eliminar.
- El administrador configura el prompt, el modelo y los límites en /asistente/configuracion/.
- Cada usuario ve y borra su memoria en "Mi perfil".
"""

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.core.context_processors import _proyecto_actual
from apps.cuentas.roles import acceso
from apps.nlp import claude

from . import servicio
from .formato import a_html
from .forms import ConfiguracionForm
from .models import ConfiguracionAsistente, Conversacion, NotaMemoria
from .prompts import PROMPT_POR_DEFECTO


def _mensaje_json(m):
    return {'rol': m.rol, 'html': a_html(m.texto), 'consultas': m.consultas, 'con_ia': m.con_ia}


def _conversacion_json(c):
    return {'id': c.pk, 'titulo': c.titulo, 'fecha': f'{c.actualizada_en:%d/%m/%Y %H:%M}'}


@acceso('asistente')
@require_GET
def conversaciones(request):
    lista = Conversacion.objects.filter(usuario=request.user)
    return JsonResponse({
        'conversaciones': [_conversacion_json(c) for c in lista],
        'limite': ConfiguracionAsistente.actual().max_conversaciones,
    })


@acceso('asistente')
@require_GET
def conversacion(request, pk):
    c = get_object_or_404(Conversacion, pk=pk, usuario=request.user)  # solo las propias
    return JsonResponse({**_conversacion_json(c), 'mensajes': [_mensaje_json(m) for m in c.mensajes.all()]})


@acceso('asistente')
@require_POST
def enviar(request):
    pk = request.POST.get('conversacion')
    actual = get_object_or_404(Conversacion, pk=pk, usuario=request.user) if pk and pk.isdigit() else None
    try:
        c, mensaje, aviso = servicio.enviar(request.user, request.POST.get('texto', ''), actual,
                                            _proyecto_actual(request))
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({'conversacion': _conversacion_json(c), 'mensaje': _mensaje_json(mensaje), 'aviso': aviso})


@acceso('asistente')
@require_POST
def eliminar(request, pk):
    get_object_or_404(Conversacion, pk=pk, usuario=request.user).delete()
    return JsonResponse({'ok': True})


# --- Memoria (Mi perfil) ---

@acceso('asistente')
@require_POST
def borrar_nota(request, pk):
    get_object_or_404(NotaMemoria, pk=pk, usuario=request.user).delete()
    messages.success(request, 'Nota borrada de la memoria del asistente.')
    return redirect('cuentas:perfil')


@acceso('asistente')
@require_POST
def borrar_memoria(request):
    NotaMemoria.objects.filter(usuario=request.user).delete()
    messages.success(request, 'El asistente olvidó todo lo que había aprendido de ti.')
    return redirect('cuentas:perfil')


# --- Configuración (administrador) ---

@acceso('catalogos')
def configuracion(request):
    actual = ConfiguracionAsistente.actual()
    form = ConfiguracionForm(request.POST or None, instance=actual)
    if request.method == 'POST' and form.is_valid():
        guardada = form.save(commit=False)
        guardada.actualizado_por = request.user
        guardada.save()
        messages.success(request, 'Configuración del asistente guardada.')
        return redirect('asistente:configuracion')
    con_ia, motivo = servicio.ia_disponible(actual)
    return render(request, 'asistente/configuracion.html', {
        'form': form, 'configuracion': actual, 'con_ia': con_ia, 'motivo': motivo,
        'clave_configurada': claude.disponible(actual.modelo.clave() if actual.modelo else ''),
        'clave_propia': bool(actual.modelo and actual.modelo.tiene_clave), 'prompt_por_defecto': PROMPT_POR_DEFECTO,
        'totales': {'conversaciones': Conversacion.objects.count(), 'notas': NotaMemoria.objects.count()},
    })


@acceso('catalogos')
@require_POST
def probar(request):
    """Envía una pregunta corta con la configuración actual para comprobar la conexión."""
    actual = ConfiguracionAsistente.actual()
    con_ia, motivo = servicio.ia_disponible(actual)
    if not con_ia:
        messages.error(request, motivo)
        return redirect('asistente:configuracion')
    from .claude_chat import conversar
    try:
        texto, _ = conversar(request.user, actual.modelo.identificador_api, actual.prompt_sistema,
                             'Prueba de conexión desde la pantalla de configuración.',
                             [{'role': 'user', 'content': 'Responde solo: «Conexión correcta».'}],
                             con_herramientas=False, esfuerzo='low', max_tokens=200, clave=actual.modelo.clave())
        messages.success(request, f'Claude respondió: {texto[:120]}')
    except claude.ErrorClaude as error:
        messages.error(request, str(error))
    return redirect('asistente:configuracion')
