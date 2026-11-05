"""
Orquesta una respuesta del asistente:

1. Guarda el mensaje del usuario (crea la conversación si es nueva y borra las más antiguas que pasen el límite).
2. Arma el contexto: prompt base + datos del usuario + su memoria + los últimos mensajes de la conversación.
3. Responde con Claude (y sus herramientas) o, si no hay IA disponible o falla, con las preguntas frecuentes.
4. Guarda la respuesta y, cada cierto número de mensajes, actualiza la memoria del usuario en segundo plano.
"""

from django.db import transaction

from apps.cuentas.roles import rol_de
from apps.nlp import claude, proveedores
from apps.nlp.claude import ErrorClaude

from . import claude_chat, herramientas, memoria, respuestas_fijas
from .models import ConfiguracionAsistente, Conversacion, Mensaje, RolMensaje
from .prompts import bloque_usuario

MAX_CARACTERES = 2000  # largo máximo de una pregunta


def ia_disponible(configuracion):
    """¿Se puede responder con Claude ahora mismo? Devuelve (sí/no, motivo si no)."""
    modelo = configuracion.modelo
    if modelo is None or not modelo.activo or not proveedores.es_claude(modelo):
        return False, 'El asistente está configurado sin IA (preguntas frecuentes).'
    if not claude.disponible():
        return False, 'Falta la clave de la API de Anthropic (ANTHROPIC_API_KEY en el archivo .env).'
    return True, ''


def _titulo(texto):
    texto = ' '.join(texto.split())
    return texto if len(texto) <= 60 else texto[:57].rstrip() + '…'


def _historial(conversacion, limite):
    """Últimos `limite` mensajes en el formato de la API. Debe empezar con un mensaje del usuario."""
    mensajes = list(conversacion.mensajes.order_by('-creado_en', '-pk')[:limite])[::-1]
    while mensajes and mensajes[0].rol != RolMensaje.USUARIO:
        mensajes.pop(0)
    return [{'role': m.rol, 'content': m.texto} for m in mensajes]


def _recortar_historial(usuario, maximo):
    """Deja solo las `maximo` conversaciones más recientes del usuario."""
    sobrantes = Conversacion.objects.filter(usuario=usuario).order_by('-actualizada_en', '-pk')[maximo:]
    Conversacion.objects.filter(pk__in=[c.pk for c in sobrantes]).delete()


def _nueva_conversacion(usuario, texto, configuracion, con_ia):
    # Antes de empezar otra, se aprende de la conversación anterior si quedó algo sin revisar
    anterior = Conversacion.objects.filter(usuario=usuario).first()
    if anterior and con_ia and configuracion.memoria_activa and memoria.pendiente(anterior, minimo=1):
        memoria.actualizar_en_segundo_plano(anterior.pk, configuracion.pk)
    conversacion = Conversacion.objects.create(usuario=usuario, titulo=_titulo(texto))
    _recortar_historial(usuario, configuracion.max_conversaciones)
    return conversacion


def enviar(usuario, texto, conversacion=None, proyecto_actual=None):
    """Devuelve (conversacion, mensaje_del_asistente, aviso). `aviso` explica por qué no se usó la IA."""
    texto = (texto or '').strip()[:MAX_CARACTERES]
    if not texto:
        raise ValueError('Escribe una pregunta.')
    configuracion = ConfiguracionAsistente.actual()
    con_ia, aviso = ia_disponible(configuracion)

    with transaction.atomic():
        if conversacion is None:
            conversacion = _nueva_conversacion(usuario, texto, configuracion, con_ia)
        Mensaje.objects.create(conversacion=conversacion, rol=RolMensaje.USUARIO, texto=texto)

    usadas = []
    if con_ia:
        notas = memoria.notas_de(usuario) if configuracion.memoria_activa else []
        contexto = bloque_usuario(usuario, rol_de(usuario), proyecto_actual, notas, configuracion.leer_proyectos)
        try:
            respuesta, usadas = claude_chat.conversar(
                usuario, configuracion.modelo.identificador_api, configuracion.prompt_sistema, contexto,
                _historial(conversacion, configuracion.max_mensajes_contexto),
                con_herramientas=configuracion.leer_proyectos, esfuerzo=configuracion.esfuerzo,
                max_tokens=configuracion.max_tokens)
        except ErrorClaude as error:
            con_ia, aviso = False, f'{error} Respondo con las preguntas frecuentes.'
    if not con_ia:
        respuesta = respuestas_fijas.responder(texto)

    mensaje = Mensaje.objects.create(
        conversacion=conversacion, rol=RolMensaje.ASISTENTE, texto=respuesta, con_ia=con_ia,
        consultas=list(dict.fromkeys(herramientas.ETIQUETAS.get(n, n) for n in usadas)))
    conversacion.save(update_fields=['actualizada_en'])

    if con_ia and configuracion.memoria_activa and memoria.pendiente(conversacion):
        memoria.actualizar_en_segundo_plano(conversacion.pk, configuracion.pk)
    return conversacion, mensaje, aviso
