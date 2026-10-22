"""
Fases 2 y 4 con Claude (API de Anthropic).

Mismo contrato que las versiones simuladas, pero por LOTES (una sola llamada
para todos los enunciados de una ejecución):

    clasificar_lote(textos, ...)  -> [clasificador.Clasificacion]   (fase 2)
    proponer_lote(items, ...)     -> [ears.Propuesta]               (fase 4)

La respuesta se pide con "salida estructurada" (un esquema JSON): Claude solo
puede devolver categorías y patrones que existen en los catálogos, y el
resultado siempre es JSON válido.

Credenciales: el SDK lee ANTHROPIC_API_KEY (o ANTHROPIC_AUTH_TOKEN) del
entorno; settings.py ya carga el archivo .env.
"""

import json
import os
from functools import lru_cache

import anthropic

from . import ears
from .clasificador import FUNCIONAL, NO_FUNCIONAL, Clasificacion

MODELO_POR_DEFECTO = 'claude-opus-5-5'

# Si los filtros de seguridad de Claude rechazan una petición, la API la
# reintenta sola en el modelo alternativo recomendado ("fallback" del servidor).
BETA_FALLBACK = 'server-side-fallback-2026-07-01'


class ErrorClaude(Exception):
    """Error al usar Claude, con un mensaje apto para mostrar en pantalla."""


def disponible():
    """¿Hay credenciales configuradas? (no las valida: eso ocurre en la primera llamada)."""
    return bool(os.getenv('ANTHROPIC_API_KEY') or os.getenv('ANTHROPIC_AUTH_TOKEN'))


@lru_cache(maxsize=1)
def _cliente():
    return anthropic.Anthropic(max_retries=3)


def _pedir_json(modelo, sistema, contenido, esquema, esfuerzo, max_tokens=16000):
    """Una llamada a Claude que devuelve un objeto JSON conforme a `esquema`."""
    if not disponible():
        raise ErrorClaude('Falta la clave de la API de Anthropic: agrega ANTHROPIC_API_KEY al archivo .env.')
    try:
        respuesta = _cliente().beta.messages.create(
            model=modelo,
            max_tokens=max_tokens,
            betas=[BETA_FALLBACK],
            fallbacks='default',
            cache_control={'type': 'ephemeral'},  # el sistema (con los catálogos) se reutiliza entre llamadas
            system=sistema,
            messages=[{'role': 'user', 'content': contenido}],
            output_config={'effort': esfuerzo, 'format': {'type': 'json_schema', 'schema': esquema}},
        )
    except anthropic.AuthenticationError:
        raise ErrorClaude('La clave de la API de Anthropic no es válida. Revisa ANTHROPIC_API_KEY en el archivo .env.')
    except anthropic.PermissionDeniedError:
        raise ErrorClaude('La clave de la API no tiene permiso para usar este modelo.')
    except anthropic.NotFoundError:
        raise ErrorClaude(f'El modelo «{modelo}» no existe. Corrige el identificador en Catálogos.')
    except anthropic.RateLimitError:
        raise ErrorClaude('Se alcanzó el límite de uso de la API de Anthropic. Intenta de nuevo en unos minutos.')
    except anthropic.APIStatusError as error:
        raise ErrorClaude(f'La API de Anthropic respondió con un error ({error.status_code}).')
    except anthropic.APIConnectionError:
        raise ErrorClaude('No se pudo conectar con la API de Anthropic. Revisa la conexión a internet.')

    if respuesta.stop_reason == 'refusal':
        raise ErrorClaude('Claude no procesó el texto (rechazo de seguridad). Usa el modelo simulado para este texto.')
    if respuesta.stop_reason == 'max_tokens':
        raise ErrorClaude('La respuesta de Claude quedó incompleta. Procesa menos textos a la vez.')
    texto = next((b.text for b in respuesta.content if b.type == 'text'), '')
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        raise ErrorClaude('Claude devolvió una respuesta que no es JSON válido.')


def _por_indice(lista, total, nombre):
    """Ordena la lista de resultados por 'indice' y comprueba que estén todos."""
    resultados = {r['indice']: r for r in lista}
    faltan = [i for i in range(total) if i not in resultados]
    if faltan:
        raise ErrorClaude(f'Claude no devolvió {nombre} para {len(faltan)} enunciado(s).')
    return [resultados[i] for i in range(total)]


# --------------------------------------------------------------- Fase 2

SISTEMA_CLASIFICACION = """Eres un analista de requisitos de software experto en ISO/IEC 25010 e ISO/IEC/IEEE 29148.
Recibirás enunciados extraídos de minutas y entrevistas con interesados, en español.

Para cada enunciado decide:
- tipo: "funcional" si describe algo que el sistema o un usuario hace (una función, un dato que se registra o
  consulta, una notificación); "no_funcional" si describe una cualidad (rapidez, seguridad, facilidad de uso,
  disponibilidad, compatibilidad, portabilidad, mantenibilidad).
- caracteristica y subcaracteristica: elige SOLO de la taxonomía dada. Para los funcionales usa
  "Adecuación funcional" y la subcaracterística que mejor encaje (normalmente "Completitud funcional").
- justificacion: una frase breve en español que cite la palabra o idea del enunciado que motivó la decisión.

Taxonomía ISO/IEC 25010 (característica: subcaracterísticas):
{taxonomia}"""


def clasificar_lote(textos, modelo=MODELO_POR_DEFECTO, taxonomia=None):
    """
    Clasifica todos los enunciados en una llamada. `taxonomia` es
    {característica: [subcaracterísticas]} tomada del catálogo.
    """
    if not textos:
        return []
    subcaracteristicas = sorted({s for subs in taxonomia.values() for s in subs})
    esquema = {
        'type': 'object',
        'properties': {'clasificaciones': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'indice': {'type': 'integer'},
                'tipo': {'type': 'string', 'enum': [FUNCIONAL, NO_FUNCIONAL]},
                'caracteristica': {'type': 'string', 'enum': sorted(taxonomia)},
                'subcaracteristica': {'type': 'string', 'enum': subcaracteristicas},
                'justificacion': {'type': 'string'},
            },
            'required': ['indice', 'tipo', 'caracteristica', 'subcaracteristica', 'justificacion'],
            'additionalProperties': False,
        }}},
        'required': ['clasificaciones'],
        'additionalProperties': False,
    }
    sistema = SISTEMA_CLASIFICACION.format(
        taxonomia='\n'.join(f'- {c}: {", ".join(subs)}' for c, subs in taxonomia.items()))
    contenido = 'Clasifica estos enunciados (usa el mismo índice en la respuesta):\n\n' + '\n'.join(
        f'[{i}] {t}' for i, t in enumerate(textos))
    datos = _pedir_json(modelo, sistema, contenido, esquema, esfuerzo='low')

    padre = {s: c for c, subs in taxonomia.items() for s in subs}
    resultado = []
    for r in _por_indice(datos['clasificaciones'], len(textos), 'clasificación'):
        # La subcaracterística manda: si Claude combinó mal característica y sub, se corrige
        caracteristica = padre.get(r['subcaracteristica'], r['caracteristica'])
        resultado.append(Clasificacion(r['tipo'], caracteristica, r['subcaracteristica'], [r['justificacion']]))
    return resultado


# --------------------------------------------------------------- Fase 4

SISTEMA_EARS = """Eres un analista de requisitos de software. Reescribes enunciados informales en español
con la sintaxis EARS (Easy Approach to Requirements Syntax), conforme a ISO/IEC/IEEE 29148.

Patrones permitidos (nombre: plantilla):
{patrones}

Reglas:
1. Un solo requisito por enunciado, en español, con el verbo "deberá" y sujeto "el sistema".
2. Elige el patrón según el texto: "Cuando..." para eventos, "Si..., entonces..." para situaciones no
   deseadas, "Mientras..." para estados, "Donde..." para características opcionales; si no hay condición,
   "Ubicuo". Si se indica un patrón obligatorio, úsalo.
3. Quita la ambigüedad: reemplaza términos vagos (rápido, fácil, adecuado, mucho, etc., debería) por
   criterios verificables.
4. NO inventes cifras, umbrales ni mecanismos que el texto no menciona: escribe un marcador entre corchetes
   para que el analista lo complete, por ejemplo "[N] segundos", "[P] %", "[mecanismo de autenticación]".
5. Conserva al actor indicado: "el sistema deberá permitir al <actor> <acción>..." cuando el actor es una persona.
6. Usa como guía los datos ya extraídos (actor, acción, objeto, condición), pero corrígelos si el texto
   original dice otra cosa."""


def proponer_lote(items, modelo=MODELO_POR_DEFECTO, patrones=None):
    """
    Genera una sugerencia EARS por item. Cada item es (DatosRequisito, patron_obligatorio | None).
    `patrones` es {nombre: plantilla} del catálogo.
    """
    if not items:
        return []
    esquema = {
        'type': 'object',
        'properties': {'propuestas': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'indice': {'type': 'integer'},
                'patron': {'type': 'string', 'enum': sorted(patrones)},
                'texto': {'type': 'string'},
            },
            'required': ['indice', 'patron', 'texto'],
            'additionalProperties': False,
        }}},
        'required': ['propuestas'],
        'additionalProperties': False,
    }
    sistema = SISTEMA_EARS.format(patrones='\n'.join(f'- {n}: {p}' for n, p in patrones.items()))
    bloques = []
    for i, (d, patron) in enumerate(items):
        bloques.append(
            f'[{i}] Texto original: «{d.texto_origen or "(no disponible)"}»\n'
            f'    Tipo: {d.tipo} · ISO 25010: {d.subcaracteristica or "—"} · Actor: {d.actor or "—"} · '
            f'Acción: {d.accion or "—"} · Objeto: {d.objeto or "—"} · Condición: {d.condicion or "—"}'
            + (f'\n    Patrón obligatorio: {patron}' if patron else ''))
    contenido = 'Escribe la sugerencia EARS de cada requisito (usa el mismo índice):\n\n' + '\n\n'.join(bloques)
    datos = _pedir_json(modelo, sistema, contenido, esquema, esfuerzo='medium')

    resultado = []
    for (_, patron), r in zip(items, _por_indice(datos['propuestas'], len(items), 'sugerencia')):
        resultado.append(ears.Propuesta(patron or r['patron'], ' '.join(r['texto'].split())))
    return resultado
