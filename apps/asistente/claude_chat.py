"""
Conversación con Claude usando herramientas (tool use).

Claude recibe el historial y, si la pregunta lo necesita, pide ejecutar herramientas de herramientas.py.
Este ciclo las ejecuta y le devuelve los resultados hasta que responde con texto. Se reutilizan el cliente,
el "fallback" del servidor y los mensajes de error de apps/nlp/claude.py.
"""

import anthropic

from apps.nlp import claude
from apps.nlp.claude import ErrorClaude

from . import herramientas

MAX_VUELTAS = 6  # consultas seguidas como máximo antes de pedirle que responda con lo que tiene


def conversar(usuario, modelo, sistema, contexto_usuario, historial, con_herramientas=True,
              esfuerzo='low', max_tokens=4000):
    """
    `historial`: [{'role': 'user'|'assistant', 'content': str}] terminando en el mensaje del usuario.
    Devuelve (texto_de_la_respuesta, [nombres de herramientas usadas]).
    """
    if not claude.disponible():
        raise ErrorClaude('Falta la clave de la API de Anthropic: agrega ANTHROPIC_API_KEY al archivo .env.')

    mensajes = list(historial)
    usadas = []
    base = {
        'model': modelo,
        'max_tokens': max_tokens,
        'betas': [claude.BETA_FALLBACK],
        'fallbacks': 'default',
        # El prompt base (y las herramientas, que van antes) se cachean; el contexto del usuario va después
        'system': [{'type': 'text', 'text': sistema, 'cache_control': {'type': 'ephemeral'}},
                   {'type': 'text', 'text': contexto_usuario}],
        'output_config': {'effort': esfuerzo},
    }
    if con_herramientas:
        base['tools'] = herramientas.DEFINICIONES

    for vuelta in range(MAX_VUELTAS + 1):
        parametros = dict(base, messages=mensajes)
        if con_herramientas and vuelta == MAX_VUELTAS:
            parametros['tool_choice'] = {'type': 'none'}  # última vuelta: que responda con lo que ya consultó
        try:
            respuesta = claude._cliente().beta.messages.create(**parametros)
        except anthropic.APIError as error:
            raise ErrorClaude(claude.mensaje_de_error(error, modelo)) from error

        if respuesta.stop_reason == 'refusal':
            raise ErrorClaude('Claude no respondió esta pregunta (filtro de seguridad). Prueba a reformularla.')

        if respuesta.stop_reason in ('tool_use', 'pause_turn'):
            mensajes.append({'role': 'assistant', 'content': respuesta.content})
            resultados = []
            for bloque in respuesta.content:
                if bloque.type == 'tool_use':
                    texto, es_error = herramientas.ejecutar(usuario, bloque.name, bloque.input)
                    usadas.append(bloque.name)
                    resultados.append({'type': 'tool_result', 'tool_use_id': bloque.id,
                                       'content': texto, 'is_error': es_error})
            if resultados:
                mensajes.append({'role': 'user', 'content': resultados})
            continue

        texto = '\n\n'.join(b.text for b in respuesta.content if b.type == 'text').strip()
        if respuesta.stop_reason == 'max_tokens':
            texto += '\n\n_(La respuesta se cortó por su largo. Pide un resumen más corto.)_'
        return texto or 'No tengo una respuesta para eso.', usadas

    raise ErrorClaude('El asistente no terminó de responder. Intenta con una pregunta más concreta.')
