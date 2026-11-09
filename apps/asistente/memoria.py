"""
Memoria del asistente: lo que aprende de cada usuario.

Claude no se reentrena. Cada cierto número de mensajes, se le pasa la conversación y las notas que ya hay, y
devuelve la lista actualizada (salida estructurada: siempre JSON válido). Esas notas se agregan al prompt en las
conversaciones siguientes (prompts.bloque_usuario). El usuario puede verlas y borrarlas desde "Mi perfil".
"""

import logging
import threading

from django.db import close_old_connections, transaction

from apps.nlp import claude

from .models import Conversacion, NotaMemoria, RolMensaje
from .prompts import PROMPT_MEMORIA

log = logging.getLogger(__name__)

CADA = 3  # se revisa la memoria cada 3 mensajes nuevos del usuario (y al empezar otra conversación)


def notas_de(usuario):
    return list(NotaMemoria.objects.filter(usuario=usuario).values_list('texto', flat=True))


def pendiente(conversacion, minimo=CADA):
    nuevos = conversacion.mensajes.filter(rol=RolMensaje.USUARIO).count() - conversacion.revisados_memoria
    return nuevos >= minimo


def actualizar(conversacion, configuracion):
    """Pide a Claude las notas actualizadas y las guarda. Devuelve la lista nueva (o None si no se pudo)."""
    usuario = conversacion.usuario
    mensajes = list(conversacion.mensajes.all())
    total_usuario = sum(1 for m in mensajes if m.rol == RolMensaje.USUARIO)
    if total_usuario <= conversacion.revisados_memoria:
        return None
    existentes = notas_de(usuario)
    transcripcion = '\n'.join(
        f'{"Usuario" if m.rol == RolMensaje.USUARIO else "Asistente"}: {m.texto[:1500]}' for m in mensajes[-30:])
    contenido = ('Notas existentes:\n' + ('\n'.join(f'- {n}' for n in existentes) or '(ninguna)')
                 + f'\n\nMáximo de notas: {configuracion.max_notas_memoria}.\n\nConversación:\n{transcripcion}')
    esquema = {
        'type': 'object',
        'properties': {'notas': {'type': 'array', 'items': {'type': 'string'}}},
        'required': ['notas'],
        'additionalProperties': False,
    }
    resultado = claude.pedir_json(configuracion.modelo.identificador_api, PROMPT_MEMORIA, contenido, esquema,
                                  esfuerzo='low', max_tokens=2000, clave=configuracion.modelo.clave())
    notas = [n.strip()[:200] for n in resultado.get('notas', []) if n and n.strip()]
    notas = list(dict.fromkeys(notas))[:configuracion.max_notas_memoria]  # sin repetidas y con límite
    with transaction.atomic():
        NotaMemoria.objects.filter(usuario=usuario).delete()
        NotaMemoria.objects.bulk_create([NotaMemoria(usuario=usuario, texto=n) for n in notas])
        Conversacion.objects.filter(pk=conversacion.pk).update(revisados_memoria=total_usuario)
    return notas


def actualizar_en_segundo_plano(conversacion_id, configuracion_id):
    """La memoria no debe demorar la respuesta: se actualiza en otro hilo."""
    def tarea():
        from .models import ConfiguracionAsistente
        try:
            conversacion = Conversacion.objects.select_related('usuario').get(pk=conversacion_id)
            configuracion = ConfiguracionAsistente.objects.select_related('modelo').get(pk=configuracion_id)
            actualizar(conversacion, configuracion)
        except Exception:  # la memoria es opcional: un fallo no debe afectar al chat
            log.exception('No se pudo actualizar la memoria del asistente')
        finally:
            close_old_connections()
    threading.Thread(target=tarea, daemon=True).start()
